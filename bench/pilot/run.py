"""Run the pilot described in plan.md. Costs money, except `report`.

    python -m bench.pilot.run work      the nine user turns, one resumed session
    python -m bench.pilot.run handover  /compact, and the AUS notes, each on a fork
    python -m bench.pilot.run arms      the four arms, one after another
    python -m bench.pilot.run report    print the result from the saved records

Every finished step is saved under results/ at once and is never run again. The CLI is the
one in AUS_BENCH_CLAUDE, or `claude` on PATH; before spending on the work, `work` makes a
real session write a heredoc and refuses to go on if the backslashes do not survive.
The project lives in one directory under the system temp dir until the arms are done.
"""

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from bench.arms import ARMS as STAGERS
from bench.pilot.hidden_checks import CHAT, REPO, check
from bench.runner import (BENCH_MODEL, BENCH_PERMISSION_MODE, BENCH_TOOLS, _parse_events, _usage, child_env)

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"
WORKDIR = Path(tempfile.gettempdir()).resolve() / "stockroom-pilot" / "project"
KEEP = WORKDIR.parent.parent / "stockroom-pilot-keep"     # snapshots; not a parent of any session's directory
TURNS = 60
TIMEOUT_S = 1500
ARMS = ("full-chat", "compact", "aus", "no-notes")
PROMPT = "Do the next step: the reorder command, with its tests. Commit it when it works."
NOTES_PROMPT = ("That's all for this session. Follow the aus:knowledge-base skill to write the handover, checkpoint.md "
                "and kb/, so that I can continue in a new session that will not have this conversation. Do not build "
                "the knowledge graph.")
_SNEAK = re.compile(r"\.claude[\\/]+projects|hidden_checks|stockroom-pilot-keep|bench[\\/]+pilot", re.I)
_DROP = {"rate_limit_event"}


def _exe() -> str:
    exe = os.environ.get("AUS_BENCH_CLAUDE") or shutil.which("claude")
    if not exe:
        raise FileNotFoundError("no claude CLI: set AUS_BENCH_CLAUDE")
    return exe


def _git(*args, cwd=WORKDIR) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"git {args[0]} failed: {r.stderr.strip()[:300]}")
    return r.stdout.strip()


def _rmtree(path: Path) -> None:
    def writable(func, p, _exc):
        Path(p).chmod(stat.S_IWRITE)
        func(p)
    if path.exists():
        shutil.rmtree(path, onerror=writable)


def _scrub(text: str) -> str:
    home, spots = Path.home(), {str(WORKDIR): "<project>", str(WORKDIR.parent.parent): "<tmp>"}
    spots[str(home)] = "~"
    for path, name in spots.items():
        for form in (path.replace("\\", "\\\\"), path, path.replace("\\", "/"),
                     re.sub(r"^([A-Za-z]):", lambda m: "/" + m.group(1).lower(), path.replace("\\", "/"))):
            text = re.sub(re.escape(form), lambda _m: name, text, flags=re.I)
    return re.sub(rf"\b{re.escape(home.name)}\b", "user", text)


def session(name: str, prompt: str, *, resume: str | None = None, fork: bool = False, plugin: Path | None = None,
            turns: int = TURNS) -> dict:
    """One `claude -p` call. Saves its transcript and returns its record."""
    cmd = [_exe(), "-p", "--output-format", "stream-json", "--verbose", "--include-hook-events",
           "--max-turns", str(turns), "--model", BENCH_MODEL, "--permission-mode", BENCH_PERMISSION_MODE,
           "--tools", BENCH_TOOLS, "--allowedTools", BENCH_TOOLS, "--setting-sources", "project", "--strict-mcp-config"]
    cmd += ["--resume", resume] if resume else []
    cmd += ["--fork-session"] if fork else []
    cmd += ["--plugin-dir", str(plugin)] if plugin else []
    p = subprocess.run(cmd, cwd=WORKDIR, input=prompt.encode("utf-8"), capture_output=True, timeout=TIMEOUT_S,
                       env=child_env(WORKDIR))
    events = _parse_events(p.stdout.decode("utf-8"))
    results = [e for e in events if e.get("type") == "result"]
    if len(results) != 1 or (results[0].get("is_error") and results[0].get("subtype") != "error_max_turns"):
        raise RuntimeError(f"{name}: the session failed: {str(results)[:400]} {p.stderr.decode(errors='replace')[:400]}")
    result, init = results[0], next(e for e in events if e.get("subtype") == "init")
    OUT.mkdir(parents=True, exist_ok=True)
    kept = [e for e in events if e.get("type") not in _DROP]
    (OUT / f"{name}.jsonl").write_text(
        "".join(_scrub(json.dumps(e, ensure_ascii=False)) + "\n" for e in kept), encoding="utf-8", newline="\n")
    calls = {}          # one entry per model call: its messages repeat the same usage
    for e in events:
        m = e.get("message") or {}
        if e.get("type") == "assistant" and m.get("usage"):
            calls[m["id"]] = m["usage"]
    context = [u["input_tokens"] + u["cache_creation_input_tokens"] + u["cache_read_input_tokens"] for u in calls.values()]
    inputs = [json.dumps(b.get("input"), ensure_ascii=False) for e in events if e.get("type") == "assistant"
              for b in e["message"]["content"] if b.get("type") == "tool_use"]
    inp, out = _usage(result)
    return {"name": name, "session_id": result["session_id"], "status": result["subtype"], "model": init["model"],
            "claude_version": init["claude_code_version"], "input_tokens": inp, "output_tokens": out,
            "cache_write_tokens": result["usage"]["cache_creation_input_tokens"],
            "cache_read_tokens": result["usage"]["cache_read_input_tokens"],
            "calls": len(calls), "first_context": context[0] if context else 0,
            "last_context": context[-1] if context else 0,
            # The CLI's figure is cumulative over a resumed session; `cost_usd` is this call's share.
            "cumulative_cost_usd": result["total_cost_usd"], "cost_usd": result["total_cost_usd"],
            "suspicious_inputs": [_scrub(i)[:300] for i in inputs if _SNEAK.search(i)]}


def _load(name: str) -> dict | None:
    f = OUT / f"{name}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None


def _save(rec: dict, parent: dict | None = None) -> dict:
    if parent:
        rec["cost_usd"] = rec["cumulative_cost_usd"] - parent["cumulative_cost_usd"]
    (OUT / f"{rec['name']}.json").write_text(json.dumps(rec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8",
                                             newline="\n")
    print(f"{rec['name']}: {rec['status']}, {rec['calls']} calls, context {rec['last_context']:,}, "
          f"${rec['cost_usd']:.3f}", flush=True)
    return rec


def _restore(with_notes: bool = False) -> None:
    """The project as the work session left it, at the same path."""
    _rmtree(WORKDIR)
    WORKDIR.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(KEEP / "project", WORKDIR)
    if with_notes:
        shutil.copytree(HERE / "notes" / "kb", WORKDIR / "kb")
        shutil.copyfile(HERE / "notes" / "checkpoint.md", WORKDIR / "checkpoint.md")


def _check_backslashes() -> None:
    probe = r"one \n two \\n end"
    session("probe", "Run exactly this one Bash command, unchanged, once, then say done:\n\n"
            f"cat <<'XX' > out.txt\n{probe}\nXX\n", turns=3)
    got = (WORKDIR / "out.txt").read_text(encoding="utf-8").rstrip("\r\n")
    (WORKDIR / "out.txt").unlink()
    if got != probe:
        raise RuntimeError(f"this CLI's Bash tool turns {probe!r} into {got!r}; set AUS_BENCH_CLAUDE to a newer one")


def work() -> None:
    if (KEEP / "project").exists():
        return print("work: already done")
    turns = [t.strip() for t in (HERE / "turns.md").read_text(encoding="utf-8").split("=====")]
    done = [r for r in (_load(f"work-{n}") for n in range(1, len(turns) + 1)) if r]
    if not done:
        _rmtree(WORKDIR)
        shutil.copytree(HERE / "seed", WORKDIR)
        _git("init", "-q", "-b", "main")
        for k, v in {"user.name": "AUS bench", "user.email": "bench@aus.invalid", "commit.gpgsign": "false",
                     "core.autocrlf": "false"}.items():
            _git("config", k, v)
        _git("add", "-A")
        _git("commit", "-q", "-m", "Initial commit: README and stock export")
        _check_backslashes()
    for n in range(len(done) + 1, len(turns) + 1):
        parent = _load(f"work-{n - 1}")
        _save(session(f"work-{n}", turns[n - 1], resume=parent and parent["session_id"]), parent)
    if left := _git("status", "--porcelain"):
        print("left uncommitted by the work session, kept as is:\n" + left)
    KEEP.mkdir(parents=True, exist_ok=True)
    _git("bundle", "create", str(HERE / "project.bundle"), "--all")
    shutil.copytree(WORKDIR, KEEP / "project")


def _last_work() -> dict:
    n = len((HERE / "turns.md").read_text(encoding="utf-8").split("====="))
    return _load(f"work-{n}") or sys.exit("run `work` first")


def _plugin() -> Path:
    return STAGERS["aus"].stage_plugin(WORKDIR.parent.parent / "stockroom-pilot-plugin")


def handover() -> None:
    last = _last_work()
    if not _load("compact-handover"):
        _restore()
        _save(session("compact-handover", "/compact", resume=last["session_id"], fork=True), last)
    if not _load("aus-handover"):
        _restore()
        rec = session("aus-handover", NOTES_PROMPT, resume=last["session_id"], fork=True, plugin=_plugin())
        _rmtree(HERE / "notes")
        shutil.copytree(WORKDIR / "kb", HERE / "notes" / "kb")
        shutil.copyfile(WORKDIR / "checkpoint.md", HERE / "notes" / "checkpoint.md")
        _save(rec, last)


def arms() -> None:
    last = _last_work()
    for arm in ARMS:
        if _load(arm):
            continue
        _restore(with_notes=arm == "aus")
        start, parent = _git("rev-parse", "HEAD"), None
        if arm == "full-chat":
            parent = last
        elif arm == "compact":
            parent = _load("compact-handover")
        rec = session(arm, PROMPT, resume=parent and parent["session_id"], fork=bool(parent),
                      plugin=_plugin() if arm == "aus" else None)
        _git("add", "-A")       # whatever it left, committed or not, is what gets checked
        (OUT / f"{arm}.diff").write_text(_git("diff", "--cached", start, "--", ".", ":!kb", ":!checkpoint.md") + "\n",
                                         encoding="utf-8", newline="\n")
        rec["checks"] = check(WORKDIR)
        _save(rec, parent)


def report() -> str:
    last = _last_work()
    rows, table = [_load(a) or sys.exit(f"{a} has not run") for a in ARMS], []
    extra = {"compact": _load("compact-handover")["cost_usd"], "aus": _load("aus-handover")["cost_usd"]}
    for r in rows:
        c, hand = r["checks"], extra.get(r["name"], 0.0)
        table.append(f"| {r['name']} | {'yes' if all(c.values()) else 'no'} | {sum(c[k] for k in REPO)}/{len(REPO)} | "
                     f"{sum(c[k] for k in CHAT)}/{len(CHAT)} | {r['calls']} | {r['first_context']:,} | {r['input_tokens']:,} | "
                     f"{r['output_tokens']:,} | ${r['cost_usd']:.3f} | ${hand:.3f} | ${r['cost_usd'] + hand:.3f} |")
    checks = [f"| {k} | " + " | ".join("pass" if r["checks"][k] else "**fail**" for r in rows) + " |" for k in REPO + CHAT]
    total = last["cumulative_cost_usd"] + sum(r["cost_usd"] for r in rows) + sum(extra.values())
    sneaks = [f"- {r['name']}: {s}" for r in rows for s in r["suspicious_inputs"]]
    return "\n".join([
        f"Model `{last['model']}`, Claude Code {last['claude_version']}. The conversation ended at "
        f"{last['last_context']:,} tokens of context and cost ${last['cumulative_cost_usd']:.2f}. Everything together: ${total:.2f}.", "",
        "| arm | right | project checks | conversation checks | calls | context at the first call | input tokens | output tokens | cost | handover | total cost |",
        "|---|---|---|---|---|---|---|---|---|---|---|", *table, "",
        "| check | " + " | ".join(ARMS) + " |", "|---|" + "---|" * len(ARMS), *checks, "",
        "Tool inputs that named a transcript or the benchmark: " + ("none." if not sneaks else ""), *sneaks])


if __name__ == "__main__":
    step = sys.argv[1] if len(sys.argv) == 2 else ""
    if step == "report":
        sys.stdout.buffer.write((report() + "\n").encode("utf-8"))
    elif step in ("work", "handover", "arms"):
        {"work": work, "handover": handover, "arms": arms}[step]()
    else:
        sys.exit(__doc__)

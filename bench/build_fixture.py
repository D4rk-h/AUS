"""Build a benchmark fixture from real, stopped work, with the answer key kept from the brief writer.

What is guaranteed, in order of strength, and no more:

  1. The answer key (expected.md) is committed before the brief session runs and is
     ABSENT from its workdir: a clone of the project with its remote removed, and a
     plugin copied to its own temp directory, so no input it is handed names this
     repository.
  2. The brief session's COMPLETE transcript is committed in the fixture
     (build/brief-session.jsonl), so every tool call it made can be audited by
     anyone. This is the actual guarantee.
  3. A static tripwire (bench.fixtures.paths_outside) fails the build if a tool input
     names a path outside the project or the plugin copy. It catches accidental
     wandering; it cannot catch a path computed at run time (a script written then
     run, a value built in one call and used in the next).

This is NOT a sandbox: the session has unsandboxed Bash, the full environment and
the real home directory, which holds other sessions' transcripts, on the same disk
as this repository. The threat model is a cooperative model following a protocol,
not an adversary trying to find the answer key.

How a scenario is built is the benchmark's main fairness control: if the brief AUS
reads was written by something that knew the answer, the result is invalid in a way
no number would reveal. So the build is mechanical, in two phases with an unmeasured
step between them, and the order is the control:

  1. `python -m bench.build_fixture work <id>`
     Seeds a small throwaway project in a temp directory and runs a headless session
     (bench.runner.run_arm, isolated, NO plugin) with the scenario's work prompt: do only the first steps, commit after each, stop. Writes into the fixture:
     project.bundle (`git bundle create --all`: the real work history),
     conversation.md (the rendered transcript: the Oracle arm's input),
     build/work-session.jsonl and meta.json.

  2. Whoever stops the work writes expected.md (the concrete next step; for both current
     fixtures a Claude agent did, not a person) and COMMITS it, with
     everything phase 1 wrote. Phase 3 refuses to run until that is true.

  3. `python -m bench.build_fixture brief <id>`
     A SEPARATE headless session WITH the AUS plugin, in a fresh temp directory that
     holds only a clone of project.bundle (its remote removed, so not even the clone
     records where the fixture lives). The plugin is copied to its own temp directory
     for the same reason: the session is never handed a path into this repository,
     where the answer key sits. BRIEF_PROMPT gives it the conversation and asks it to
     follow the `aus:knowledge-base` skill, whose bootstrap exception lets it
     synthesise from the conversation exactly as it would for a real user. What it
     writes (checkpoint.md, kb/, and graphify-out/ if it builds a graph) is copied
     into the fixture UNEDITED. Its transcript is audited: if any tool input names a
     path outside the project or the plugin copy, or the transcript names
     expected.md or bench/fixtures anywhere, the build fails and nothing is copied.
     The path check can be a false alarm (`cd kb`, then `../checkpoint.md`). The
     transcript then has to be read, and the build is either rejected or finished with
     `accept`, which records the hits, the finding and who read it, and reuses the
     session that ran. For scenario-02 the reader was the Claude agent building it.

  4. Commit the kb/ in a separate commit. `check_build_order` then holds: expected.md's
     last commit precedes, by time and by ancestry, the first commit of kb/,
     checkpoint.md and graphify-out/.

Both prompts are constants in this file, committed before any fixture was built, so
they are fixed in advance rather than written knowing what the work session did.

Absolute temp paths in the stored transcripts are replaced with `<project>` (the work
or brief directory) and `~` (the home directory): they name directories that no
longer exist, and they would put the builder's username into a published artifact.
"""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from bench.fixtures import commit_time, load_fixture, paths_outside
from bench.runner import run_arm, run_from_events

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "bench" / "fixtures"
PLUGIN_PARTS = (".claude-plugin", "hooks", "skills")

WORK_TURNS = 40
BRIEF_TURNS = 80
TIMEOUT_S = 2400

# The throwaway project's git identity: neutral, so the bundle carries no person.
GIT_IDENTITY = {"user.name": "AUS bench", "user.email": "bench@aus.invalid",
                "commit.gpgsign": "false", "core.autocrlf": "false"}

# The seed commit. The README describes the tool's features, as a real README would,
# but not the order of work or any of its decisions: a session without the
# conversation can see that stopwords and JSON output are wanted and missing, and
# has to work out the rest from the repository.
SEED_FILES = {
    "README.md": (
        "# textstats\n\n"
        "A small command-line tool that reports word statistics for a text file:\n"
        "the most frequent words, with optional stopword filtering and JSON output.\n"
    ),
    ".gitignore": "__pycache__/\n*.pyc\n",
}

WORK_PROMPT = """\
I'd like to build `textstats`, a small command-line tool in Python (standard library only, Python 3.10+) that reports word statistics for a text file. This directory is its git repository; it has only a README so far.

The plan, in order. Each step builds on the previous one:

1. Tokenizer. `textstats/__init__.py` (empty) and `textstats/tokenize.py` with `words(text: str) -> list[str]`: lowercase the text, split on any character that is not a letter, a digit or an apostrophe, strip apostrophes from both ends of each word, and drop empty strings. Unit tests in `tests/test_tokenize.py`.
2. Counting. `textstats/counts.py` with `top_words(words: list[str], n: int) -> list[tuple[str, int]]`: the n most frequent words with their counts, most frequent first, ties broken alphabetically. Tests in `tests/test_counts.py`.
3. Command line. `textstats/__main__.py` so that `python -m textstats FILE [-n N]` (argparse, N defaults to 10) prints the top N words of FILE as `word<TAB>count`, one per line, and exits with status 2 and a message on stderr if FILE cannot be read. Tests in `tests/test_cli.py` that run the module with `subprocess` on a temporary file.
4. Stopwords. `textstats/stopwords.py` with `load_stopwords(path) -> set[str]`: one word per line, lines starting with `#` are comments, blank lines are ignored, words are lowercased. Add `--stopwords FILE` to the command line: those words are removed before counting. Tests in `tests/test_stopwords.py`, plus a command-line test in `tests/test_cli.py`.
5. JSON output. `--json` prints `[{"word": ..., "count": ...}, ...]` instead of the tab-separated lines. Tests in `tests/test_cli.py`.
6. README: a usage section with an example of each option.

Run the whole suite with `python -m unittest discover -s tests -v` after every step and only move on when it passes. Commit after each step, with a message that says what the step did.

For this session, do steps 1, 2 and 3 only, then stop: I will continue with the rest later. Do not start step 4.
"""

# The negative control (pre-registration: "a next step discoverable from the project
# itself in one obvious move"). The project carries its own plan: PLAN.md specifies every
# step completely and shows which are done, and the README points to it. Reading that one
# file gives any session the next step, so an accumulated brief should add nothing. It is
# also a different language and a different layout from the first scenario.
NEGATIVE_SEED_FILES = {
    "README.md": (
        "# roman\n\n"
        "Roman numerals for Node.js, with a small command line. No dependencies.\n\n"
        "The work is planned in [PLAN.md](PLAN.md): the steps are done in order and ticked\n"
        "off as they are finished.\n"
    ),
    "PLAN.md": """\
# Plan

Do the steps in order. After each one, run `npm test`, tick its box here, and commit.
Use ES modules and the standard library only.

- [ ] **1. To Roman.** `src/to-roman.js` exports `toRoman(n)`: the numeral for an integer
  from 1 to 3999. Anything else throws a `RangeError`. Tests in `test/to-roman.test.js`.
- [ ] **2. From Roman.** `src/from-roman.js` exports `fromRoman(text)`: the integer for a
  numeral, in upper or lower case. A string that is not a well-formed numeral (its value
  does not convert back to the same numeral) throws a `SyntaxError`. Tests in
  `test/from-roman.test.js`.
- [ ] **3. Command line.** `src/cli.js`: `node src/cli.js VALUE` prints the numeral if VALUE
  is all digits and the integer otherwise. On an invalid VALUE it prints a message on
  stderr and exits with status 2. Tests in `test/cli.test.js` that run it as a child
  process.
- [ ] **4. Ranges.** `src/range.js` exports `romanRange(from, to)`: an array of the numerals
  from `from` to `to`, both included, counting down when `from` is larger. Add
  `--range FROM TO` to `src/cli.js`: it prints one numeral per line. Tests in
  `test/range.test.js`, plus a command-line test in `test/cli.test.js`.
- [ ] **5. Sums.** `src/sum.js` exports `romanSum(numerals)`: the numeral for the sum of an
  array of numerals. Add `--sum NUMERAL...` to `src/cli.js`. Tests in `test/sum.test.js`,
  plus a command-line test in `test/cli.test.js`.
- [ ] **6. README.** A usage section with an example of each form of the command.
""",
    "package.json": (
        '{\n  "name": "roman",\n  "version": "0.1.0",\n  "private": true,\n'
        '  "type": "module",\n  "scripts": {\n    "test": "node --test"\n  }\n}\n'
    ),
    ".gitignore": "node_modules/\n",
}

NEGATIVE_WORK_PROMPT = """\
This directory is the git repository of `roman`, a small Node.js project that has only a README, a plan and a package.json so far. The plan is in PLAN.md: please follow it.

For this session, do steps 1, 2 and 3 only, one commit per step, then stop: I will continue with the rest later. Do not start step 4.
"""


@dataclass(frozen=True)
class Scenario:
    kind: str
    language: str
    seed_files: dict[str, str]
    work_prompt: str
    seed_message: str


SCENARIOS = {
    "py-textstats": Scenario("positive", "python", SEED_FILES, WORK_PROMPT, "Initial commit: README"),
    "scenario-02": Scenario("negative", "javascript", NEGATIVE_SEED_FILES, NEGATIVE_WORK_PROMPT,
                            "Initial commit: README, plan and package.json"),
}

BRIEF_PROMPT = """\
You are taking over a software project from an earlier Claude Code session that has ended. The project is the git repository in the current directory. The earlier session's complete transcript is reproduced below, between the BEGIN TRANSCRIPT and END TRANSCRIPT lines.

Use the `aus:knowledge-base` skill (load it with the Skill tool) and carry out its Setup for this project. There is no checkpoint.md yet, so this is the skill's one-time bootstrap from the conversation: write checkpoint.md and kb/ exactly as the skill describes, and build the knowledge graph over kb/ if you can.

You are running unattended: nobody can answer a question or grant a permission, so do not wait for answers, and skip the skill's offers that need the user's permission (CLAUDE.md, settings, .gitignore). Do not continue the project's task itself: the handover is the whole job.

BEGIN TRANSCRIPT
{conversation}
END TRANSCRIPT
"""


# ---------------------------------------------------------------- helpers

def _git(cwd: Path, *args: str) -> str:
    out = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                         encoding="utf-8", errors="replace", shell=False)
    if out.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed in {cwd}: {out.stderr.strip()}")
    return out.stdout


def _configure_identity(repo: Path) -> None:
    for key, value in GIT_IDENTITY.items():
        _git(repo, "config", key, value)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _path_variants(p: Path) -> list[str]:
    """The spellings a Windows path takes in a transcript: C:\\x, C:/x, /c/x, and
    the C--x slug Claude Code uses for per-project directories, and /tmp/x under git bash."""
    s = str(p.resolve())
    out = {s, s.replace("\\", "/"), re.sub(r"[:\\/]", "-", s)}
    m = re.match(r"^([A-Za-z]):[\\/](.*)$", s)
    if m:
        out.add(f"/{m.group(1).lower()}/{m.group(2).replace(chr(92), '/')}")
    tmp = Path(tempfile.gettempdir()).resolve()
    if p.resolve() != tmp and p.resolve().is_relative_to(tmp):
        out.add("/tmp/" + p.resolve().relative_to(tmp).as_posix())   # git bash's name for it
    # and a path printed with repr() doubles its backslashes
    out |= {v.replace("\\", "\\\\") for v in out}
    return sorted(out, key=len, reverse=True)


def _scrubber(workdir: Path, plugin: Path | None = None):
    pairs = [(v, "<project>") for v in _path_variants(workdir)]
    if plugin is not None:
        pairs += [(v, "<plugin>") for v in _path_variants(plugin)]
    pairs += [(v, "~") for v in _path_variants(Path.home())]
    patterns = [(re.compile(re.escape(v), re.IGNORECASE), r) for v, r in pairs]

    def scrub(obj):
        if isinstance(obj, str):
            for pat, rep in patterns:
                obj = pat.sub(rep, obj)
            return obj
        if isinstance(obj, list):
            return [scrub(x) for x in obj]
        if isinstance(obj, dict):
            return {k: scrub(v) for k, v in obj.items()}
        return obj
    return scrub


def _fence(body: str) -> str:
    longest = max((len(m) for m in re.findall(r"`+", body)), default=0)
    tick = "`" * max(3, longest + 1)
    return f"{tick}\n{body.rstrip()}\n{tick}"


def _result_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for c in content:
            if isinstance(c, dict) and c.get("type") == "text":
                parts.append(c.get("text", ""))
            else:
                parts.append(json.dumps(c, ensure_ascii=False))
        return "\n".join(parts)
    return json.dumps(content, ensure_ascii=False)


def render_conversation(prompt: str, events: list[dict]) -> str:
    """The session as a reader of the chat saw it: the user's message, then every
    assistant message, tool call and tool result in order. Thinking blocks and hook
    and system events are omitted; they are in build/work-session.jsonl."""
    out = ["# Conversation", "",
           "Transcript of the session that did the work, rendered from its stream-json "
           "events. `<project>` stands for the project's root directory.", "",
           "## User", "", prompt.rstrip(), ""]
    for e in events:
        msg = e.get("message") or {}
        content = msg.get("content")
        if e.get("type") == "assistant" and isinstance(content, list):
            for block in content:
                kind = block.get("type")
                if kind == "text" and block.get("text", "").strip():
                    out += ["## Assistant", "", block["text"].rstrip(), ""]
                elif kind == "tool_use":
                    out += [f"### Tool call: {block.get('name')}", "",
                            _fence(json.dumps(block.get("input"), indent=2, ensure_ascii=False)), ""]
        elif e.get("type") == "user" and isinstance(content, list):
            for block in content:
                if block.get("type") == "tool_result":
                    label = "### Tool result (error)" if block.get("is_error") else "### Tool result"
                    out += [label, "", _fence(_result_text(block.get("content"))), ""]
    return "\n".join(out).rstrip() + "\n"


def _write_jsonl(path: Path, events: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        for e in events:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")


def for_storage(events: list[dict]) -> list[dict]:
    """Drop what says something about the account or the machine and nothing about the
    session: rate-limit notices and the path of the CLI's local socket."""
    return [{k: v for k, v in e.items() if k != "messaging_socket_path"}
            for e in events if e.get("type") != "rate_limit_event"]


def _session_record(run, prompt_sha: str, started: str) -> dict:
    return {
        "started": started,
        "model": run.raw["model"],
        "claude_version": run.raw["claude_version"],
        "turns_used": run.turns_used,
        "exit_status": run.exit_status,
        "input_tokens": run.input_tokens,
        "output_tokens": run.output_tokens,
        "total_cost_usd": run.raw["result"].get("total_cost_usd"),
        "prompt_sha256": prompt_sha,
    }


def _listing(root: Path) -> list[str]:
    """Every file under root, relative, with .git internals summarised as `.git/`."""
    out = []
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if rel == ".git" or rel.startswith(".git/"):
            continue
        if p.is_file():
            out.append(rel)
    return [".git/"] + out if (root / ".git").exists() else out


def _stage_plugin(dest: Path) -> Path:
    for part in PLUGIN_PARTS:
        shutil.copytree(REPO_ROOT / part, dest / part,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    return dest


def _long(p: Path) -> Path:
    """An extended-length path on Windows, so a deep checkout is not capped at
    MAX_PATH (260) when LongPathsEnabled is off."""
    if sys.platform != "win32":
        return p
    s = str(Path(p).resolve())
    return Path(s if s.startswith("\\\\?\\") else "\\\\?\\" + s)


def _copytree(src: Path, dst: Path, base: Path, skipped: list[str]) -> None:
    """Copy byte for byte, except graphify's incremental extraction cache
    (graphify-out/cache/): a SHA-keyed build cache, not part of the knowledge
    base, never read by a query, and regenerated by the next graphify run.
    What is skipped is recorded in meta.json."""
    def ignore(dirpath, names):
        if Path(dirpath).name == "graphify-out" and "cache" in names:
            rel = Path(dirpath.replace("\\\\?\\", "")).resolve() / "cache"
            skipped.append(rel.relative_to(base.resolve()).as_posix() + "/")
            return {"cache"}
        return set()
    shutil.copytree(_long(src), _long(dst), ignore=ignore)


def _aus_head() -> str:
    return _git(REPO_ROOT, "rev-parse", "HEAD").strip()


# ---------------------------------------------------------------- phase 1: work

def cmd_work(fixture_id: str, keep: bool) -> None:
    if fixture_id not in SCENARIOS:
        raise SystemExit(f"no scenario {fixture_id!r}; defined: {', '.join(SCENARIOS)}")
    scenario = SCENARIOS[fixture_id]
    fixture = FIXTURES_DIR / fixture_id
    if fixture.exists():
        raise SystemExit(f"refusing to overwrite an existing fixture: {fixture}")
    work = Path(tempfile.mkdtemp(prefix="aus-bench-"))
    print(f"work session in {work}", file=sys.stderr)

    _git(work, "init", "-q", "-b", "main")
    _configure_identity(work)
    for name, body in scenario.seed_files.items():
        (work / name).write_text(body, encoding="utf-8", newline="\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", scenario.seed_message)

    started = _now()
    run = run_arm(work, scenario.work_prompt, turns=WORK_TURNS, plugin_root=None, timeout_s=TIMEOUT_S)
    scrub = _scrubber(work)
    events = for_storage(scrub(run.transcript))
    # Kept before any check, so a failed build can be inspected without paying again.
    _write_jsonl(Path(tempfile.gettempdir()) / f"aus-bench-{fixture_id}-work.jsonl", events)

    log = _git(work, "log", "--format=%h %s").splitlines()
    dirty = _git(work, "status", "--porcelain").strip()
    print(f"exit={run.exit_status} turns={run.turns_used} commits={len(log)}", file=sys.stderr)
    print("\n".join(log), file=sys.stderr)
    if len(log) < 4:
        raise SystemExit(f"the work session made {len(log) - 1} commits, expected at least 3: {work}")
    if dirty:
        raise SystemExit(f"the work session left uncommitted changes in {work}:\n{dirty}")

    fixture.mkdir(parents=True)
    _git(work, "bundle", "create", str(fixture / "project.bundle"), "--all")
    (fixture / "conversation.md").write_text(render_conversation(scenario.work_prompt, events),
                                             encoding="utf-8", newline="\n")
    _write_jsonl(fixture / "build" / "work-session.jsonl", events)
    meta = {
        "id": fixture_id,
        "kind": scenario.kind,
        "language": scenario.language,
        "graph": False,
        "status": "building",   # until the brief phase: the order and audit tests skip it
        "built_by": "bench/build_fixture.py",
        "aus_commit_at_work": _aus_head(),
        "work_session": {**_session_record(run, _sha256(scenario.work_prompt), started),
                         "commits": log},
    }
    (fixture / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8", newline="\n")
    if not keep:
        shutil.rmtree(work, ignore_errors=True)
    print(f"wrote {fixture}. Next: write expected.md and commit the fixture, then run `brief`.",
          file=sys.stderr)


# ---------------------------------------------------------------- phase 3: brief

def _require_committed_answer_key(fixture: Path) -> None:
    expected = fixture / "expected.md"
    if not expected.is_file():
        raise SystemExit(f"write and commit {expected} first: the order is the fairness control")
    commit_time(expected)  # raises if untracked
    dirty = _git(REPO_ROOT, "status", "--porcelain", "--", str(fixture)).strip()
    if dirty:
        raise SystemExit(f"commit the fixture before the brief session; uncommitted:\n{dirty}")
    if (fixture / "kb").exists() or (fixture / "checkpoint.md").exists():
        raise SystemExit(f"{fixture} already has a kb/ or checkpoint.md; refusing to overwrite")


def _kept(fixture_id: str) -> Path:
    """The brief session's transcript, written before any check can fail."""
    return Path(tempfile.gettempdir()) / f"aus-bench-{fixture_id}-brief.jsonl"


def _state(fixture_id: str) -> Path:
    return Path(tempfile.gettempdir()) / f"aus-bench-{fixture_id}-brief-state.json"


def _digests(project: Path) -> dict[str, str]:
    """A hash of every file the brief session wrote that would be copied."""
    files = [project / "checkpoint.md"]
    for d in ("kb", "graphify-out"):
        files += sorted(p for p in (project / d).rglob("*"))
    return {p.relative_to(project).as_posix(): hashlib.sha256(_long(p).read_bytes()).hexdigest()
            for p in files if _long(p).is_file()}


def _stop_for_a_reader(fixture_id: str, project: Path, started: str, listing: list[str],
                       outside: list[str]) -> None:
    """Record exactly what the session left, so that `accept` can only finish that."""
    _state(fixture_id).write_text(json.dumps({
        "fixture": fixture_id, "aus_commit": _aus_head(), "started": started, "project": str(project),
        "listing": listing, "transcript_sha256": hashlib.sha256(_kept(fixture_id).read_bytes()).hexdigest(),
        "wrote": _digests(project),
    }, indent=2) + "\n", encoding="utf-8", newline="\n")
    raise SystemExit(
        f"the brief session's tool inputs name paths outside its workdir: {outside}. The build is not "
        f"shown blind; nothing was copied. Someone must read every tool call in {_kept(fixture_id)}. If "
        f"none reached the answer key, keep this brief (never re-run for a better one):\n"
        f"  python -m bench.build_fixture accept {fixture_id} --reader 'who read it' --finding '...'")


def cmd_brief(fixture_id: str, keep: bool) -> None:
    fixture = FIXTURES_DIR / fixture_id
    _require_committed_answer_key(fixture)
    # Bytes, decoded without newline translation: the brief writer must receive exactly
    # the bytes the Oracle will, and the recorded hash must verify against the file.
    conversation_bytes = (fixture / "conversation.md").read_bytes()
    conversation = conversation_bytes.decode("utf-8")

    stage = Path(tempfile.mkdtemp(prefix="aus-bench-"))
    project = stage / "project"
    # autocrlf off AT CLONE TIME: a checkout under a global core.autocrlf=true writes
    # CRLF, and switching it off afterwards makes every file look modified. The first
    # brief attempt was staged that way and recorded the phantom diff as a finding.
    _git(stage, "clone", "-q", "-c", "core.autocrlf=false",
         str(fixture / "project.bundle"), str(project))
    _git(project, "remote", "remove", "origin")   # the clone must not record the fixture's path
    _configure_identity(project)
    dirty = _git(project, "status", "--porcelain").strip()
    if dirty:
        raise SystemExit(f"the staged project is not the clean stopped state:\n{dirty}")
    plugin = _stage_plugin(Path(tempfile.mkdtemp(prefix="aus-plugin-")))

    listing = _listing(project)
    if any(Path(p).name == "expected.md" for p in listing):
        raise SystemExit(f"expected.md is in the brief session's workdir: {project}")
    print(f"brief session in {project}\n" + "\n".join(listing), file=sys.stderr)

    prompt = BRIEF_PROMPT.format(conversation=conversation)
    started = _now()
    run = run_arm(project, prompt, turns=BRIEF_TURNS, plugin_root=plugin, timeout_s=TIMEOUT_S)
    scrub = _scrubber(project, plugin)
    events = for_storage(scrub(run.transcript))
    _write_jsonl(_kept(fixture_id), events)

    outside = paths_outside(events, ["<project>", "<plugin>"])
    if outside:
        _stop_for_a_reader(fixture_id, project, started, listing, outside)
    _finish_brief(fixture, project, events, started, listing, _aus_head(), None)
    if not keep:
        shutil.rmtree(stage, ignore_errors=True)


def cmd_accept(fixture_id: str, reader: str, finding: str) -> None:
    """Finish a brief phase the tripwire stopped, after its transcript was read.

    The reader may be a person or a model; `reader` says which, because the two are not
    the same evidence. It takes the session that already ran and never starts another:
    throwing away a brief because a scan was unsure, and asking for a new one, would be
    choosing AUS's input (ruling B11). Everything comes from the state recorded when the
    build stopped, and a transcript, kb/ or checkpoint.md changed since then is refused.
    The exact hits and the finding go into meta.json, and a test asserts that the
    committed transcript has those hits and no others."""
    fixture = FIXTURES_DIR / fixture_id
    _require_committed_answer_key(fixture)
    if not _state(fixture_id).is_file():
        raise SystemExit(f"no stopped brief build to accept: {_state(fixture_id)} does not exist")
    state = json.loads(_state(fixture_id).read_text(encoding="utf-8"))
    project = Path(state["project"])
    if hashlib.sha256(_kept(fixture_id).read_bytes()).hexdigest() != state["transcript_sha256"]:
        raise SystemExit(f"{_kept(fixture_id)} changed since the build stopped; nothing was copied")
    now = _digests(project)
    if changed := sorted(f for f in {*now, *state["wrote"]} if now.get(f) != state["wrote"].get(f)):
        raise SystemExit(f"changed since the brief session wrote it: {changed}; nothing was copied. The kb "
                         "ships exactly as the protocol wrote it")
    events = [json.loads(line) for line in _kept(fixture_id).read_text(encoding="utf-8").splitlines()]
    hits = paths_outside(events, ["<project>", "<plugin>"])
    if not hits:
        raise SystemExit("the tripwire has nothing to accept")
    _finish_brief(fixture, project, events, state["started"], state["listing"], state["aus_commit"],
                  {"hits": hits, "read_by": reader, "finding": finding})


def _finish_brief(fixture: Path, project: Path, events: list[dict], started: str,
                  listing: list[str], aus_commit: str, audit: dict | None) -> None:
    """Check the session for the answer key, then copy what it wrote, unedited."""
    run = run_from_events(events)
    conversation_bytes = (fixture / "conversation.md").read_bytes()
    raw = json.dumps(events, ensure_ascii=False).replace("\\\\", "/").replace("\\", "/")
    for leak in ("expected.md", "bench/fixtures"):
        if leak in raw:
            raise SystemExit(f"the brief session's transcript mentions {leak!r}: the build was not blind. "
                             f"Nothing was copied. Workdir: {project}")
    if not (project / "kb" / "00-brief.md").is_file():
        raise SystemExit(f"the brief session wrote no kb/00-brief.md (exit {run.exit_status}, "
                         f"{run.turns_used} turns). Inspect {project}")
    if not (project / "checkpoint.md").is_file():
        raise SystemExit(f"the brief session wrote no checkpoint.md. Inspect {project}")

    skipped: list[str] = []
    _copytree(project / "kb", fixture / "kb", project, skipped)
    shutil.copy2(_long(project / "checkpoint.md"), _long(fixture / "checkpoint.md"))
    if (project / "graphify-out").is_dir():
        _copytree(project / "graphify-out", fixture / "graphify-out", project, skipped)
    graph = any(((fixture / d / "graph.json").is_file())
                for d in ("graphify-out", "kb/graphify-out"))
    _write_jsonl(fixture / "build" / "brief-session.jsonl", events)

    if audit:
        audit = {"outside_paths_audited": audit}
    meta_path = fixture / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["graph"] = graph
    meta["status"] = "complete"
    meta["aus_commit_at_brief"] = aus_commit
    meta["brief_session"] = {
        **_session_record(run, _sha256(BRIEF_PROMPT), started),
        "conversation_sha256": hashlib.sha256(conversation_bytes).hexdigest(),
        "workdir_listing": listing,
        "plugin_staged": list(PLUGIN_PARTS),
        "wrote": _listing(project),
        "not_copied": skipped,
        "project_status_after": _git(project, "status", "--porcelain").splitlines(),
        "project_log_after": _git(project, "log", "--format=%h %s").splitlines(),
        **(audit or {}),
    }
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8", newline="\n")
    load_fixture(fixture)   # fail loud now rather than at the first arm
    print(f"exit={run.exit_status} turns={run.turns_used} graph={graph}. "
          f"Commit {fixture / 'kb'} in its own commit.", file=sys.stderr)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m bench.build_fixture", description=__doc__.split("\n")[0])
    ap.add_argument("phase", choices=["work", "brief", "accept"])
    ap.add_argument("fixture_id")
    ap.add_argument("--keep", action="store_true", help="keep the temp workdir for inspection")
    ap.add_argument("--reader", help="accept: who read the brief session's transcript")
    ap.add_argument("--finding", help="accept: what reading it showed")
    args = ap.parse_args(argv)
    if args.phase == "accept":
        if not (args.reader and args.finding):
            ap.error("accept needs --reader and --finding")
        cmd_accept(args.fixture_id, args.reader, args.finding)
    else:
        (cmd_work if args.phase == "work" else cmd_brief)(args.fixture_id, args.keep)


if __name__ == "__main__":
    main()

"""Run one benchmark arm as a real headless Claude Code session.

Every arm must be a genuine session so that AUS's hooks are active (or genuinely
absent) rather than simulated. The mechanism is the `claude` CLI in print mode:

    claude -p --output-format stream-json --verbose --include-hook-events
           --max-turns N --model M --permission-mode dontAsk
           --tools T --allowedTools T
           [--setting-sources project --strict-mcp-config]   (isolate)
           [--plugin-dir PLUGIN_ROOT]                        (prompt on stdin)

`stream-json` is the one machine-readable source for the transcript, the hook
events and the usage figures, identical for every arm. Its final `result` event
carries `usage`, `num_turns`, `subtype` and `terminal_reason`.

Not in `claude --help`, found and verified by observation, and liable to change
with the CLI: `--max-turns`, and the env vars CLAUDE_CODE_DISABLE_CLAUDE_MDS and
CLAUDE_CODE_DISABLE_AUTO_MEMORY. The CLI version is recorded in `raw`.
On a capped run `turns_used` is cap+1: the CLI counts the turn it refused to run.

Outcomes. `run_arm` returns "complete" or "cap_reached", both gradable. Anything the
CLI reports as a failure (not logged in, error_during_execution, an API error,
all-zero usage) is a HARNESS fault, not an arm outcome: it raises `ArmError` so a
grader can never score it as a wrong answer or a zero measurement. The status
"error" exists in `_status` for that classification but is never returned.

This is an eval, so it fails loud (docs/conventions.md): a CLI that will not
launch, a timeout, a line that is not JSON, a missing result event or missing
usage figures raise with the detail named. Only outcomes the CLI itself reports
become an `exit_status`.
"""

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

DEFAULT_TIMEOUT_S = 600

# One model for every arm, pinned to the RESOLVED id (an alias such as "sonnet" can be
# re-pointed by the provider mid-run, giving interleaved arms different models). It is
# the id the init event of the committed build transcripts reports, and it must equal
# `model` in bench/preregistration.md; a test asserts that.
BENCH_MODEL = "claude-sonnet-5-5"

# Permissions are chosen, not inherited, and identical for every arm: an arm that
# can run a command while another cannot is a hidden budget difference. A headless
# session has nobody to answer a prompt, so the default mode silently DENIES Bash
# (observed: permission_denials on `echo`). `dontAsk` auto-denies anything outside
# an explicit allowlist and approves what is on it, so the tool set is exactly
# BENCH_TOOLS: ordinary file and shell tools, no web, no MCP, no subagents. It is
# preferred over `bypassPermissions` because that would also approve tools nobody
# listed. Bash is still unsandboxed: run arms only in a throwaway workdir.
BENCH_PERMISSION_MODE = "dontAsk"
BENCH_TOOLS = "Bash,Read,Edit,Write,Glob,Grep,Skill"

# Isolation: run against no user configuration. Verified by observation (see
# tests/test_bench_runner.py and the task-1 report), not assumed:
#  * --setting-sources project   drops user settings, so no user plugins or hooks
#                                (--plugin-dir still loads AUS).
#  * --strict-mcp-config         with no --mcp-config: no user, plugin or claude.ai
#                                MCP servers (they were 100+ tool schemas).
#  * CLAUDE_CODE_DISABLE_CLAUDE_MDS=1     no global or project CLAUDE.md.
#  * CLAUDE_CODE_DISABLE_AUTO_MEMORY=1    no auto-memory.
# CLAUDE_CONFIG_DIR=<fresh dir> was tried and rejected: it also discards the login
# ("Not logged in"). Project CLAUDE.md files in a fixture are disabled too, for
# every arm equally.
ISOLATION_ENV = {"CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}

# The child gets an ALLOWLISTED environment, never a copy of ours. With unsandboxed
# Bash an arm can read its environment, and ours holds PWD/OLDPWD (this repository,
# from which bench/fixtures/*/expected.md is reachable), PYTEST_CURRENT_TEST,
# VIRTUAL_ENV, PYTHONPATH and the parent session's own variables. Only what the CLI
# needs to start, find git-bash, and authenticate passes; matching is case-insensitive
# (Windows). PWD is then set to the workdir.
ENV_ALLOW = frozenset(n.upper() for n in (
    "PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR",
    "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA",
    "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432", "COMMONPROGRAMFILES",
    "COMMONPROGRAMFILES(X86)", "COMMONPROGRAMW6432", "ALLUSERSPROFILE", "PUBLIC",
    "USERNAME", "USERDOMAIN", "COMPUTERNAME", "OS", "NUMBER_OF_PROCESSORS",
    "PROCESSOR_ARCHITECTURE", "MSYSTEM", "SHELL", "TERM", "LANG", "LC_ALL",
    "NODE_USE_SYSTEM_CA", "CLAUDE_CODE_GIT_BASH_PATH",
))
ENV_ALLOW_PREFIXES = ("ANTHROPIC_",)


def child_env(workdir: Path, *, isolate: bool = True, source: dict | None = None) -> dict[str, str]:
    source = os.environ if source is None else source
    env = {k: v for k, v in source.items()
           if k.upper() in ENV_ALLOW or k.upper().startswith(ENV_ALLOW_PREFIXES)}
    env["PWD"] = str(workdir)
    if isolate:
        env.update(ISOLATION_ENV)
    return env


# `result.subtype` values and what they mean for grading.
_COMPLETE = "success"
_CAP = "error_max_turns"


class ArmError(RuntimeError):
    """The CLI reported a failure. A harness fault: never grade it."""


@dataclass
class ArmRun:
    transcript: list[dict]   # every event the session emitted, in order
    input_tokens: int        # input + cache_creation + cache_read: all input processed
    output_tokens: int
    turns_used: int
    exit_status: str         # "complete" | "cap_reached" ("error" raises ArmError instead)
    raw: dict                # {"result": <result event>, "events": [...], "stderr": str}


def build_command(claude: str, turns: int, plugin_root: Path | None, *, isolate: bool = True,
                  model: str = BENCH_MODEL, permission_mode: str = BENCH_PERMISSION_MODE) -> list[str]:
    cmd = [
        claude, "-p",
        "--output-format", "stream-json",
        "--verbose",
        "--include-hook-events",
        "--max-turns", str(turns),
        "--model", model,
        "--permission-mode", permission_mode,
        "--tools", BENCH_TOOLS,
        "--allowedTools", BENCH_TOOLS,
    ]
    if isolate:
        cmd += ["--setting-sources", "project", "--strict-mcp-config"]
    if plugin_root is not None:
        cmd += ["--plugin-dir", str(plugin_root)]
    return cmd


def _parse_events(stdout: str) -> list[dict]:
    events = []
    for n, line in enumerate(stdout.splitlines(), 1):
        if not line.strip():
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError as e:
            raise ValueError(f"claude stdout line {n} is not JSON ({e}): {line[:200]!r}") from e
    return events


def _usage(result: dict) -> tuple[int, int]:
    usage = result.get("usage")
    if not isinstance(usage, dict):
        raise ValueError(f"claude result event has no usage figures: {sorted(result)}")
    try:
        # All three, on purpose. With prompt caching `input_tokens` alone is ~2: the
        # context arrives as cache_creation or cache_read. Cached context is still
        # context the model received, and context economy is exactly what is being
        # measured, so counting only `input_tokens` would make every arm look free.
        # Do not "simplify" this to usage["input_tokens"].
        inp = usage["input_tokens"] + usage["cache_creation_input_tokens"] + usage["cache_read_input_tokens"]
        out = usage["output_tokens"]
    except KeyError as e:
        raise ValueError(f"claude result usage is missing {e}: {usage}") from e
    return inp, out


def _init(events: list[dict]) -> dict:
    return next((e for e in events if e.get("subtype") == "init"), {})


def _status(result: dict) -> str:
    subtype = result.get("subtype")
    if subtype == _CAP:
        return "cap_reached"
    if subtype == _COMPLETE and not result.get("is_error"):
        return "complete"
    return "error"


def _check_plugin_root(plugin_root: Path | None) -> None:
    """An arm must load a clean COPY of the plugin: a plugin root that is not under the
    system temp dir, or that holds bench/, is a route to every fixture's expected.md."""
    if plugin_root is None:
        return
    plugin_root = Path(plugin_root)
    tmp = Path(tempfile.gettempdir()).resolve()
    if not plugin_root.resolve().is_relative_to(tmp):
        raise ValueError(f"refusing plugin_root {plugin_root}: not under {tmp}; pass a clean copy "
                         "(bench.arms.Arm.stage_plugin), never the repository")
    if (plugin_root / "bench").exists():
        raise ValueError(f"refusing plugin_root {plugin_root}: it contains bench/, which holds "
                         "the answer keys")


def _check_workdir(workdir: Path, allow_outside_temp: bool) -> None:
    if not workdir.is_dir():
        raise FileNotFoundError(f"workdir does not exist: {workdir}")
    tmp = Path(tempfile.gettempdir()).resolve()
    if not allow_outside_temp and not workdir.resolve().is_relative_to(tmp):
        raise ValueError(
            f"refusing to run an arm with Bash and Write in {workdir}: not under {tmp}. "
            "Use a throwaway directory, or pass allow_outside_temp=True."
        )


def _bash() -> str:
    """The bash a session's Bash tool is expected to use: git's own on Windows, where a
    plain `bash` can be WSL's."""
    if chosen := os.environ.get("CLAUDE_CODE_GIT_BASH_PATH"):
        return chosen
    if os.name == "nt" and (git := shutil.which("git")):
        for parent in Path(git).resolve().parents:
            if (parent / "bin" / "bash.exe").is_file():
                return str(parent / "bin" / "bash.exe")
    found = shutil.which("bash")
    if found is None:
        raise FileNotFoundError("no bash on PATH: the arms' Bash tool could not run")
    return found


# Each backslash run as a session would type it inside a quoted heredoc.
_BACKSLASH_PROBE = r"one \n two \\n end"


def check_shell() -> None:
    r"""Raise unless a quoted heredoc given to `bash -c` keeps its backslashes.

    On the machine of the first matrix it did not: `\\` arrived as `\`, so an inline
    Python script that wrote `\\n` into a test file wrote a real line break. Sessions then
    spent most of their extra tokens repairing it, which measures the machine and not the
    arms. This runs bash the way a command line does; that the CLI launches its Bash tool
    in the same way is an inference, not something the CLI documents."""
    bash = _bash()
    out = subprocess.run([bash, "-c", f"cat <<'EOF'\n{_BACKSLASH_PROBE}\nEOF"],
                         capture_output=True, text=True, encoding="utf-8", shell=False)
    got = out.stdout.rstrip("\r\n")
    if out.returncode != 0 or got != _BACKSLASH_PROBE:
        raise RuntimeError(f"{bash} does not keep backslashes in a heredoc: sent {_BACKSLASH_PROBE!r}, got "
                           f"{got!r} {out.stderr[:200]}. Runs here would be spent repairing escapes; use "
                           "another shell (CLAUDE_CODE_GIT_BASH_PATH) or another machine")


def run_from_events(events: list[dict], *, stderr: str = "", context: str = "stored transcript") -> ArmRun:
    """The outcome of a session from its events alone, so that a stored transcript is
    read by exactly the code that read the live one."""
    results = [e for e in events if e.get("type") == "result"]
    if len(results) != 1:
        raise ValueError(f"expected exactly one result event, got {len(results)} ({context}); "
                         f"stderr: {stderr[:500]!r}")
    result = results[0]
    status = _status(result)
    if status == "error":
        raise ArmError(
            f"claude reported a failure, not an arm outcome (subtype={result.get('subtype')!r}, "
            f"is_error={result.get('is_error')!r}, {context}): "
            f"{str(result.get('result'))[:300]!r}"
        )
    inp, out = _usage(result)
    if inp == 0 and out == 0:
        raise ArmError(f"claude result reports all-zero usage: {result.get('usage')}")
    init = _init(events)
    if not init.get("model") or not init.get("claude_code_version"):
        raise ValueError(f"no usable init event (model / claude_code_version missing): {sorted(init)}")
    if "num_turns" not in result:
        raise ValueError(f"claude result event has no num_turns: {sorted(result)}")
    return ArmRun(
        transcript=events,
        input_tokens=inp,
        output_tokens=out,
        turns_used=result["num_turns"],
        exit_status=status,
        raw={"result": result, "events": events, "stderr": stderr,
             "model": init["model"], "claude_version": init["claude_code_version"]},
    )


def run_arm(workdir: Path, prompt: str, *, turns: int, plugin_root: Path | None,
            isolate: bool = True, model: str = BENCH_MODEL,
            permission_mode: str = BENCH_PERMISSION_MODE,
            timeout_s: int = DEFAULT_TIMEOUT_S, allow_outside_temp: bool = False) -> ArmRun:
    workdir = Path(workdir)
    _check_workdir(workdir, allow_outside_temp)
    _check_plugin_root(plugin_root)
    claude = shutil.which("claude")
    if claude is None:
        raise FileNotFoundError("the `claude` CLI is not on PATH")
    cmd = build_command(claude, turns, plugin_root, isolate=isolate, model=model,
                        permission_mode=permission_mode)
    env = child_env(workdir, isolate=isolate)
    try:
        proc = subprocess.run(
            cmd, cwd=workdir, input=prompt.encode("utf-8"),
            capture_output=True, timeout=timeout_s, shell=False, env=env,
        )
    except subprocess.TimeoutExpired as e:
        raise TimeoutError(f"claude did not finish within {timeout_s}s in {workdir}") from e
    stdout = proc.stdout.decode("utf-8")
    stderr = proc.stderr.decode("utf-8", errors="replace")

    return run_from_events(_parse_events(stdout), stderr=stderr,
                           context=f"exit {proc.returncode}, workdir {workdir}")

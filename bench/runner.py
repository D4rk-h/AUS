"""Run one benchmark arm as a real headless Claude Code session.

Every arm must be a genuine session so that AUS's hooks are active (or genuinely
absent) rather than simulated. The mechanism is the `claude` CLI in print mode:

    claude -p --output-format stream-json --verbose --include-hook-events
           --max-turns N [--plugin-dir PLUGIN_ROOT]        (prompt on stdin)

`stream-json` is the one machine-readable source for the transcript, the hook
events and the usage figures, identical for every arm. Its final `result` event
carries `usage`, `num_turns`, `subtype` and `terminal_reason`.

This is an eval, so it fails loud (docs/conventions.md): a CLI that will not
launch, a timeout, a line that is not JSON, a missing result event or missing
usage figures raise with the detail named. Only outcomes the CLI itself reports
become an `exit_status`.
"""

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

DEFAULT_TIMEOUT_S = 600

# `result.subtype` values and what they mean for grading.
_COMPLETE = "success"
_CAP = "error_max_turns"


@dataclass
class ArmRun:
    transcript: list[dict]   # every event the session emitted, in order
    input_tokens: int        # input + cache_creation + cache_read: all input processed
    output_tokens: int
    turns_used: int
    exit_status: str         # "complete" | "cap_reached" | "error"
    raw: dict                # {"result": <result event>, "events": [...], "stderr": str}


def build_command(claude: str, turns: int, plugin_root: Path | None) -> list[str]:
    cmd = [
        claude, "-p",
        "--output-format", "stream-json",
        "--verbose",
        "--include-hook-events",
        "--max-turns", str(turns),
    ]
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
        inp = usage["input_tokens"] + usage["cache_creation_input_tokens"] + usage["cache_read_input_tokens"]
        out = usage["output_tokens"]
    except KeyError as e:
        raise ValueError(f"claude result usage is missing {e}: {usage}") from e
    return inp, out


def _status(result: dict) -> str:
    subtype = result.get("subtype")
    if subtype == _COMPLETE and not result.get("is_error"):
        return "complete"
    if subtype == _CAP:
        return "cap_reached"
    return "error"


def run_arm(workdir: Path, prompt: str, *, turns: int, plugin_root: Path | None,
            timeout_s: int = DEFAULT_TIMEOUT_S) -> ArmRun:
    workdir = Path(workdir)
    if not workdir.is_dir():
        raise FileNotFoundError(f"workdir does not exist: {workdir}")
    claude = shutil.which("claude")
    if claude is None:
        raise FileNotFoundError("the `claude` CLI is not on PATH")
    cmd = build_command(claude, turns, plugin_root)
    try:
        proc = subprocess.run(
            cmd, cwd=workdir, input=prompt.encode("utf-8"),
            capture_output=True, timeout=timeout_s, shell=False,
        )
    except subprocess.TimeoutExpired as e:
        raise TimeoutError(f"claude did not finish within {timeout_s}s in {workdir}") from e
    stdout = proc.stdout.decode("utf-8")
    stderr = proc.stderr.decode("utf-8", errors="replace")

    events = _parse_events(stdout)
    results = [e for e in events if e.get("type") == "result"]
    if len(results) != 1:
        raise ValueError(
            f"expected exactly one result event, got {len(results)} "
            f"(exit {proc.returncode}, workdir {workdir}); stderr: {stderr[:500]!r}"
        )
    result = results[0]
    inp, out = _usage(result)
    if "num_turns" not in result:
        raise ValueError(f"claude result event has no num_turns: {sorted(result)}")
    return ArmRun(
        transcript=events,
        input_tokens=inp,
        output_tokens=out,
        turns_used=result["num_turns"],
        exit_status=_status(result),
        raw={"result": result, "events": events, "stderr": stderr},
    )

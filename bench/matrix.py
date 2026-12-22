"""Run the pre-registered matrix, one recorded run at a time, and load it back.

Order. Repetition, then scenario, then arm: every arm of a scenario runs next to the
others and no arm ever runs in a block, so provider drift cannot pass for an effect. The
schedule is a function of the pre-registration alone.

Resuming. Each run's transcript and record are on disk before its workdir is even
cleaned up, and before the next run starts. A restarted matrix skips what is recorded and
goes on at the next slot, so an interruption never buys a session twice and nothing here
can replace a recorded run with a better one. Every launch is logged in attempts.jsonl,
so a session that was paid for and lost, or failed, is visible. If the pre-registration,
a fixture, the plugin or the arm code changed since the first record, it refuses to
continue: that would be two matrices in one table.

Loading. Nothing graded is stored. `load_results` re-reads each transcript with the code
that read the live session, and grades it again, so the published numbers can be
recomputed from the repository. The inputs are checked against the commit the matrix ran
at, not against today's plugin, which may have changed since. The one thing a transcript cannot show, which files the
session's tree really changed, comes from the record.
"""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath
from typing import NamedTuple

from bench.arms import PLUGIN_PARTS, REPO_ROOT, run_one
from bench.build_fixture import _now, _scrubber, _write_jsonl, for_storage
from bench.fixtures import _git, check_build_order, load_fixture
from bench.grader import grade, tokens_to_first_action
from bench.prereg import PREREG_PATH, RESULTS_DIR, Prereg
from bench.report import RunResult
from bench.runner import check_shell, run_from_events

FIXTURES_DIR = REPO_ROOT / "bench" / "fixtures"
_LEAKS = ("expected.md", "bench/fixtures")


class Slot(NamedTuple):
    order: int          # 1-based position in the schedule
    repetition: int
    scenario: str
    arm: str

    @property
    def name(self) -> str:
        return f"{self.order:02d}-{self.scenario}-r{self.repetition}-{self.arm}"


def schedule(prereg: Prereg) -> list[Slot]:
    cells = [(rep, s, arm) for rep in range(1, prereg.repetitions + 1)
             for s in prereg.scenarios for arm in prereg.arms]
    return [Slot(n, *cell) for n, cell in enumerate(cells, 1)]


def _paths(results: Path, slot: Slot) -> tuple[Path, Path]:
    return results / "transcripts" / f"{slot.name}.jsonl", results / "records" / f"{slot.name}.json"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------- guards

def _input_paths(prereg: Prereg) -> list[Path]:
    return [PREREG_PATH, *(FIXTURES_DIR / s for s in prereg.scenarios),
            *(REPO_ROOT / part for part in PLUGIN_PARTS),
            REPO_ROOT / "bench" / "arms.py", REPO_ROOT / "bench" / "runner.py"]


def inputs_digest(prereg: Prereg) -> str:
    """Everything that decides what an arm is given, as it is in the working tree."""
    return _digest([[(p.relative_to(REPO_ROOT).as_posix(), p.read_bytes())
                     for p in (root.rglob("*") if root.is_dir() else [root])
                     if p.is_file() and "__pycache__" not in p.parts] for root in _input_paths(prereg)])


def _digest(roots: list[list[tuple[str, bytes]]]) -> str:
    h = hashlib.sha256()
    for files in roots:
        # One order on every system: the first matrix was recorded on Windows.
        for name, data in sorted(files, key=lambda f: PureWindowsPath(f[0])):
            h.update(f"{name}\0{hashlib.sha256(data).hexdigest()}\n".encode())
    return h.hexdigest()


def inputs_digest_at(commit: str, prereg: Prereg) -> str:
    """The same digest, of the files as committed at `commit`.

    The plugin goes on changing after a matrix is recorded, so its inputs cannot be
    checked against the working tree. They are checked against the commit the matrix ran
    at, which therefore has to stay in the history."""
    def git(*args: str) -> bytes:
        out = subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True)
        if out.returncode != 0:
            raise ValueError(f"cannot read the benchmark's inputs at commit {commit}: "
                             f"{out.stderr.decode(errors='replace').strip()}")
        return out.stdout
    roots = []
    for path in _input_paths(prereg):
        rows = git("ls-tree", "-r", "-z", commit, "--", path.relative_to(REPO_ROOT).as_posix())
        entries = [row.split("\t", 1) for row in rows.decode("utf-8").split("\0") if row]
        roots.append([(name, git("cat-file", "blob", meta.split()[2])) for meta, name in entries])
    return _digest(roots)


def _require_committed_inputs(prereg: Prereg) -> str:
    """The commit the matrix runs at. Uncommitted inputs could never be audited."""
    dirty = _git(["status", "--porcelain", "--", *map(str, _input_paths(prereg))], cwd=REPO_ROOT)
    if dirty.returncode != 0 or dirty.stdout.strip():
        raise ValueError(f"commit the benchmark's inputs before running it:\n{dirty.stdout}{dirty.stderr}")
    for s in prereg.scenarios:
        check_build_order(FIXTURES_DIR / s)
    return _git(["rev-parse", "HEAD"], cwd=REPO_ROOT).stdout.strip()


@contextmanager
def exclusive():
    """One matrix at a time on this machine. The operating system drops the lock when the
    process dies, so an interrupted matrix never leaves a stale one."""
    with open(Path(tempfile.gettempdir()) / "aus-matrix.lock", "a+b") as fh:
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            raise RuntimeError("a benchmark matrix is already running on this machine") from e
        yield


def _recorded(results: Path, slots: list[Slot]) -> list[dict]:
    """The records on disk, which must be an unbroken prefix of the schedule."""
    records, gap = [], None
    for slot in slots:
        transcript, record = _paths(results, slot)
        if not record.is_file():
            if transcript.is_file():
                raise ValueError(f"{transcript} has no record: a run was interrupted while being saved. "
                                 "Look at it by hand; it will not be replaced automatically")
            gap = gap or slot
            continue
        if gap:
            raise ValueError(f"{record.name} is recorded but {gap.name} is not: the records are out of "
                             "schedule order, so a run was removed or the matrix was not interleaved")
        records.append(json.loads(record.read_text(encoding="utf-8")))
    return records


# ---------------------------------------------------------------- running

def _log(results: Path, event: str, slot: Slot, **extra) -> None:
    results.mkdir(parents=True, exist_ok=True)
    with (results / "attempts.jsonl").open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"event": event, "run": slot.name, "at": _now(), **extra}) + "\n")


def _save(results: Path, slot: Slot, started: str, commit: str, digest: str,
          run, workdir: Path, plugin: Path | None, tree_changed: list[str]) -> None:
    transcript, record = _paths(results, slot)
    _write_jsonl(transcript.with_suffix(".tmp"), for_storage(_scrubber(workdir, plugin)(run.transcript)))
    record.parent.mkdir(parents=True, exist_ok=True)
    record.with_suffix(".tmp").write_text(json.dumps({
        **slot._asdict(), "started": started, "finished": _now(),
        "model": run.raw["model"], "claude_version": run.raw["claude_version"],
        "exit_status": run.exit_status, "harness_commit": commit, "inputs_sha256": digest,
        "transcript_sha256": _sha256(transcript.with_suffix(".tmp")), "tree_changed": tree_changed,
    }, indent=2) + "\n", encoding="utf-8", newline="\n")
    os.replace(transcript.with_suffix(".tmp"), transcript)
    os.replace(record.with_suffix(".tmp"), record)


def run_matrix(prereg: Prereg, results: Path = RESULTS_DIR) -> None:
    """Run every slot that has no record yet, in schedule order. Any failure stops it;
    running it again goes on from there."""
    with exclusive():
        commit = _require_committed_inputs(prereg)
        digest, slots = inputs_digest(prereg), schedule(prereg)
        done = _recorded(results, slots)
        if any(r["inputs_sha256"] != digest for r in done):
            raise ValueError("the benchmark's inputs changed since the first recorded run: finishing "
                             "this matrix would mix two different benchmarks")
        print(f"{len(done)} of {len(slots)} runs already recorded", file=sys.stderr)
        if len(done) < len(slots):
            check_shell()    # before anything is paid for
        fixtures = {s: load_fixture(FIXTURES_DIR / s) for s in prereg.scenarios}
        for slot in slots[len(done):]:
            started = _now()
            _log(results, "started", slot)

            def save(run, workdir, plugin, tree_changed):
                _save(results, slot, started, commit, digest, run, workdir, plugin, tree_changed)
                _log(results, "recorded", slot)
                print(f"{slot.name}: {run.exit_status}, {run.turns_used} turns", file=sys.stderr)
            try:
                run_one(slot.arm, fixtures[slot.scenario], prereg, on_finish=save)
            except BaseException as e:
                _log(results, "failed", slot, error=f"{type(e).__name__}: {e}"[:500])
                raise


# ---------------------------------------------------------------- loading

def _leaks(events: list[dict]) -> list[str]:
    raw = json.dumps(events, ensure_ascii=False).replace("\\\\", "/").replace("\\", "/")
    return [leak for leak in _LEAKS if leak in raw]


def load_results(results: Path, prereg: Prereg) -> dict[str, list[RunResult]]:
    slots = schedule(prereg)
    records = _recorded(results, slots)
    if len(records) != len(slots):
        raise ValueError(f"the matrix in {results} is not finished: {len(records)} of {len(slots)} runs")
    for commit, digest in sorted({(r["harness_commit"], r["inputs_sha256"]) for r in records}):
        if inputs_digest_at(commit, prereg) != digest:
            raise ValueError(f"the inputs recorded for this matrix are not those of commit {commit}, "
                             "at which it says it ran")
    out: dict[str, list[RunResult]] = {s: [] for s in prereg.scenarios}
    expected = {s: load_fixture(FIXTURES_DIR / s).expected for s in prereg.scenarios}
    for slot, record in zip(slots, records):
        transcript, _ = _paths(results, slot)
        if not transcript.is_file() or _sha256(transcript) != record["transcript_sha256"]:
            raise ValueError(f"{transcript.name} is missing or is not the transcript that was recorded")
        events = [json.loads(line) for line in transcript.read_text(encoding="utf-8").splitlines()]
        run = run_from_events(events, context=transcript.name)
        out[slot.scenario].append(RunResult(
            scenario=slot.scenario, arm=slot.arm, repetition=slot.repetition,
            verdict=grade(run, expected[slot.scenario]), first_action_tokens=tokens_to_first_action(run),
            input_tokens=run.input_tokens, output_tokens=run.output_tokens, turns_used=run.turns_used,
            cost_usd=run.raw["result"]["total_cost_usd"], model=run.raw["model"],
            claude_version=run.raw["claude_version"], date=record["started"][:10],
            transcript=f"transcripts/{transcript.name}", tree_changed=record["tree_changed"],
            leaks=_leaks(events)))
    return out

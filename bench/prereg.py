"""Load the pre-registration, and prove it predates every result.

bench/preregistration.md fixes scenarios, arms, budgets and thresholds before any
run. Its values are read from there and nowhere else (the grader takes its threshold
from `load_prereg`). The file is frontmatter in the shape eval/frontmatter.py reads;
that reader skips stray, indented and unknown lines and lets a duplicate key win, so
`_check_block` first insists every line is a distinct, known `key: value`.

This is an eval, so it fails loud (docs/conventions.md): a missing or malformed field
raises ValueError naming the file.
"""

import re
from dataclasses import dataclass
from pathlib import Path

from bench.fixtures import KINDS, _git, _history
from eval.frontmatter import parse_frontmatter

PREREG_PATH = Path(__file__).resolve().parent / "preregistration.md"
RESULTS_DIR = Path(__file__).resolve().parent / "results"

ARMS = ("oracle", "aus", "baseline")
FIELDS = ("scenarios", "arms", "repetitions", "turns", "model", "overlap_threshold",
          "resume_prompt", "negative_control_rule")
_LINE = re.compile(r"^([a-z_]+):\s*\S")
_SCENARIO = re.compile(r"^([a-z0-9][a-z0-9-]*) \((\w+)\)$")


@dataclass(frozen=True)
class Prereg:
    scenarios: list[str]
    kinds: dict[str, str]      # scenario id -> "positive" | "negative"
    arms: list[str]
    repetitions: int
    turns: int                 # identical for every arm
    model: str                 # a resolved model id, never an alias
    overlap_threshold: float
    resume_prompt: str
    negative_control_rule: str


def _check_block(path: Path) -> None:
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].rstrip() != "---":
        raise ValueError(f"{path}: no frontmatter block")
    seen = []
    for n, line in enumerate(lines[1:], 2):
        if line.rstrip() == "---":
            return
        if not line.strip():
            continue
        m = _LINE.match(line)
        if not m or m.group(1) not in FIELDS:
            raise ValueError(f"{path}:{n}: not a known `field: value` line: {line.strip()!r}")
        if m.group(1) in seen:
            raise ValueError(f"{path}:{n}: field {m.group(1)!r} is defined more than once")
        seen.append(m.group(1))
    raise ValueError(f"{path}: unterminated frontmatter block")


def _number(path: Path, raw: dict, key: str, cast, ok, what: str):
    try:
        value = cast(raw[key])
    except ValueError:
        raise ValueError(f"{path}: {key} must be {what}, got {raw[key]!r}") from None
    if not ok(value):
        raise ValueError(f"{path}: {key} must be {what}, got {raw[key]!r}")
    return value


def load_prereg(path: Path = PREREG_PATH) -> Prereg:
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"pre-registration missing: {path}")
    _check_block(path)
    raw = parse_frontmatter(path)
    for key in FIELDS:
        if not raw.get(key, "").strip():
            raise ValueError(f"{path}: field {key!r} is missing or empty")

    kinds: dict[str, str] = {}
    for item in raw["scenarios"].split(","):
        m = _SCENARIO.match(item.strip())
        if not m or m.group(2) not in KINDS:
            raise ValueError(f"{path}: scenarios entries must read `id (kind)` with kind in "
                             f"{KINDS}, got {item.strip()!r}")
        if m.group(1) in kinds:
            raise ValueError(f"{path}: scenario {m.group(1)!r} is declared twice")
        kinds[m.group(1)] = m.group(2)

    arms = [a.strip() for a in raw["arms"].split(",")]
    if sorted(arms) != sorted(ARMS):
        raise ValueError(f"{path}: arms must be exactly {', '.join(ARMS)} (each once), got {arms}")

    model = raw["model"].strip()
    if not model.startswith("claude-"):
        raise ValueError(f"{path}: model must be a resolved id such as claude-..., "
                         f"not an alias: {model!r}")

    return Prereg(
        scenarios=list(kinds), kinds=kinds, arms=arms,
        repetitions=_number(path, raw, "repetitions", int, lambda v: v >= 1, "an integer >= 1"),
        turns=_number(path, raw, "turns", int, lambda v: v >= 1, "an integer >= 1"),
        model=model,
        overlap_threshold=_number(path, raw, "overlap_threshold", float,
                                  lambda v: 0 < v <= 1, "a number in (0, 1]"),
        resume_prompt=raw["resume_prompt"].strip(),
        negative_control_rule=raw["negative_control_rule"].strip(),
    )


def results_files(root: Path = RESULTS_DIR) -> list[Path]:
    """Every file under the results directory, tracked or not; [] if it is absent."""
    root = Path(root)
    return sorted(p for p in root.rglob("*") if p.is_file()) if root.is_dir() else []


def check_predates(prereg: Path, results: list[Path]) -> None:
    """Raise unless every result file was first committed after the pre-registration's
    LAST commit, by time and by ancestry.

    First against last, as check_build_order does: comparing last against last would
    pass a result written before the pre-registration and touched again after it.
    Ancestry is checked as well because %ct can be set by hand. An uncommitted result
    raises (untracked), so it cannot pass by having no timestamp. Vacuous when there
    are no results."""
    prereg = Path(prereg)
    pre_sha, pre_t = _history(prereg)[0]
    for f in results:
        first_sha, first_t = _history(f)[-1]
        if not pre_t < first_t:
            raise ValueError(f"{f} was first committed at {first_t}, not after {prereg}'s last "
                             f"commit at {pre_t}: a result may predate the pre-registration, or "
                             f"the pre-registration was edited after it")
        cwd = Path(f).resolve().parent
        anc = _git(["merge-base", "--is-ancestor", pre_sha, first_sha], cwd=cwd)
        if first_sha == pre_sha or anc.returncode != 0:
            raise ValueError(f"{prereg}'s last commit {pre_sha[:10]} is not a strict ancestor of "
                             f"{f}'s first commit {first_sha[:10]}")

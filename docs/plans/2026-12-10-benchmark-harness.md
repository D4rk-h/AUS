# AUS Benchmark Harness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Measure whether a session resumed from `kb/` reaches the correct next step, against a session with the full conversation and a session with neither — and publish a number a sceptic can check and lose.

**Architecture:** Each scenario is a committed fixture: a frozen project tree, the `kb/` the shipped protocol produced, the expected next step written before any run, and the original conversation for the Oracle arm. Three arms run as real headless Claude Code sessions so AUS's hooks are genuinely active; a grader compares each arm's first substantive actions against the fixture's expected step; a report publishes the per-scenario table, the transcripts and the aggregate together.

**Tech Stack:** Python 3 standard library plus `pytest` (the foundation's existing dev dependency), and the `claude` CLI in headless print mode as the arm runner.

**Spec:** `docs/specs/2026-12-10-benchmark-design.md`

## Global Constraints

- **Correctness gates the token result.** Fewer tokens plus a wrong next step is a failure. No metric is reported without its correctness verdict attached.
- **Three arms.** Oracle (project + full conversation), AUS (project + `kb/` + hooks), Baseline (project, ordinary tools, **no** `kb/`). The Baseline gets the repository, `git log`, the README and normal tools — a session given nothing is a straw man and invalidates the result.
- **AUS pays for its injection.** The injected brief counts in AUS's token column, as does any `graphify query` output the session consumes.
- **Equal budgets.** Identical turn and tool-call caps across all three arms.
- **Blind brief construction.** The `kb/` is produced by the shipped `aus:knowledge-base` protocol from the stopped state only, never by anything that has seen the expected next step.
- **No hand-polishing.** The `kb/` ships exactly as the protocol wrote it.
- **Interleaved runs**, never arm-by-arm blocks, so provider drift cannot be read as an effect.
- **One model, stated**, identical settings across arms; model and date published with the result.
- **Pre-registration before the first run**, committed, its git timestamp the proof.
- **Transcripts published** for every run.
- **Negative controls:** scenarios where the brief should not help. If AUS wins those, **no result is published** until it is explained.
- Everything a sceptic needs ships in the repository. Characters and tokens are named as what they are, never interchanged.
- Not a CI job. It costs real money per run and is invoked deliberately.

## Review Focus

1. **Hooks may not fire in headless mode.** If `SessionStart` does not run under `claude -p`, every arm measures something other than AUS and the design needs rethinking. Expected: the harness proves the hook fired before any scenario is run. → Task 1.
2. **An arm that exhausts its turn cap is not the same as an arm that got the step wrong.** Expected: the grader reports `incomplete` distinctly from `incorrect`; a truncated run never counts as evidence against an arm. → Task 4.
3. **Token usage may be reported in units or scopes that differ per arm**, hiding AUS's injection. Expected: one accounting source, the same for all arms, and the injected brief visibly inside AUS's figure. → Task 3.
4. **The fixture's `kb/` may leak the expected next step**, because the same session wrote both. Expected: `expected.md` is committed before the `kb/` is generated, and the generating step is given only the stopped tree. → Task 2.
5. **A single run proves nothing if the arms are non-deterministic.** Expected: repetitions per arm, with run-to-run variance reported beside the aggregate, and a stated minimum before any claim is made. → Task 7.

---

### Task 1: Feasibility gate — one arm, headless, hooks active, usage captured

**This task is a gate. If it cannot be made to pass, stop and report; do not proceed to Task 2.**

**Files:**
- Create: `bench/runner.py`
- Test: `tests/test_bench_runner.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `run_arm(workdir: Path, prompt: str, *, turns: int, plugin_root: Path | None) -> ArmRun`, a dataclass with `transcript: list[dict]`, `input_tokens: int`, `output_tokens: int`, `turns_used: int`, `exit_status: str` (`"complete" | "cap_reached" | "error"`), and `raw: dict`.

- [ ] **Step 1: Write the failing tests**

```python
def test_run_arm_captures_usage_and_transcript(tmp_path):
    r = run_arm(tmp_path, "Reply with the word ready and nothing else.", turns=2, plugin_root=None)
    assert r.exit_status == "complete"
    assert r.input_tokens > 0 and r.output_tokens > 0
    assert r.transcript

def test_session_start_hook_fires_under_headless(tmp_path, aus_plugin_root):
    # the whole design rests on this
    (tmp_path / "kb").mkdir()
    (tmp_path / "kb" / "00-brief.md").write_text("MARKER-7f3a project brief\n", encoding="utf-8")
    r = run_arm(tmp_path, "Quote any project brief you were given, verbatim.", turns=2,
                plugin_root=aus_plugin_root)
    assert "MARKER-7f3a" in json.dumps(r.raw), "SessionStart hook did not reach the session"

def test_cap_reached_is_distinguished_from_error(tmp_path):
    r = run_arm(tmp_path, "Count slowly from 1 to 500, one number per message.", turns=1, plugin_root=None)
    assert r.exit_status == "cap_reached"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_bench_runner.py -v`
Expected: FAIL, `bench.runner` does not exist.

- [ ] **Step 3: Implement `run_arm` in `bench/runner.py`**

Invoke the `claude` CLI in headless print mode with a JSON output format so usage is machine-readable, in `workdir`, with the turn cap passed through, and the plugin made available when `plugin_root` is given. Use `subprocess.run` with an explicit timeout, no shell, and an explicit UTF-8 decode. Discover the CLI's exact flags with `claude --help` rather than assuming them, and record in your report the exact command line used — the next six tasks depend on it.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_bench_runner.py -v`
Expected: PASS (3 tests).

- [ ] **Step 5: Report the gate's result before committing**

State plainly whether the `SessionStart` hook fired. If it did not, stop here and report `BLOCKED` with what you observed — the design's central assumption is false and the controller must rule before anything else is built.

- [ ] **Step 6: Commit**

```bash
git add bench/runner.py tests/test_bench_runner.py
git commit -m "feat(bench): run one headless arm and capture its usage"
```

---

### Task 2: Fixture format, loader, and the first fixture

**Files:**
- Create: `bench/fixtures.py`
- Create: `bench/fixtures/<scenario-id>/` — `project/`, `kb/`, `expected.md`, `conversation.md`, `meta.json`
- Test: `tests/test_bench_fixtures.py`

**Interfaces:**
- Consumes: nothing from Task 1.
- Produces: `load_fixture(path: Path) -> Fixture`, a dataclass with `id: str`, `kind: str` (`"positive" | "negative"`), `language: str`, `project: Path`, `kb: Path`, `expected: Expected`, `conversation: str`. `Expected` carries `files: list[str]` and `commands: list[str]` — what a correct resumption must touch and, where it matters, run.

**How the first fixture is built, in this order.** The order is the fairness control, not a formality:

1. Do a real multi-step task in a small throwaway project and stop at a natural mid-task point.
2. Write `expected.md` — the next step, concretely — and **commit it**.
3. Only then let the shipped `aus:knowledge-base` protocol produce `checkpoint.md` and `kb/` from the stopped tree. Do not edit what it writes.
4. Save the conversation for the Oracle arm. Commit the fixture.

- [ ] **Step 1: Write the failing tests**

```python
def test_loader_reads_every_required_part(first_fixture):
    f = load_fixture(first_fixture)
    assert f.kind in {"positive", "negative"}
    assert f.expected.files
    assert f.project.is_dir() and (f.kb / "00-brief.md").is_file()
    assert f.conversation.strip()

def test_expected_was_committed_before_the_kb(first_fixture):
    # Review Focus 4: the brief must not have been written knowing the answer
    assert commit_time(first_fixture / "expected.md") < commit_time(first_fixture / "kb")

def test_malformed_fixture_raises_naming_the_path(tmp_path):
    with pytest.raises(ValueError, match=re.escape(str(tmp_path))):
        load_fixture(tmp_path)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_bench_fixtures.py -v`
Expected: FAIL, `bench.fixtures` does not exist.

- [ ] **Step 3: Build the first fixture following the four-step order above**

- [ ] **Step 4: Implement `load_fixture` and `commit_time(path) -> int`**

`commit_time` reads the authoring commit's timestamp via `git log -1 --format=%ct -- <path>`, subprocess without a shell, and raises if the path is untracked.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python -m pytest tests/test_bench_fixtures.py -v`
Expected: PASS (3 tests).

- [ ] **Step 6: Commit**

```bash
git add bench/fixtures.py bench/fixtures tests/test_bench_fixtures.py
git commit -m "feat(bench): fixture format and the first scenario"
```

---

### Task 3: The three arms

**Files:**
- Create: `bench/arms.py`
- Test: `tests/test_bench_arms.py`

**Interfaces:**
- Consumes: `run_arm` from Task 1, `Fixture` from Task 2.
- Produces: `ARMS: dict[str, Arm]` keyed `"oracle" | "aus" | "baseline"`, and `run_all(fixture: Fixture, *, turns: int, model: str) -> dict[str, ArmRun]`. Each `Arm` exposes `stage(fixture, dest) -> Path` and `plugin_root: Path | None`.

Staging rules, which are the fairness controls expressed in code: **oracle** gets `project/` plus the conversation in its prompt; **aus** gets `project/` plus `kb/` plus the plugin; **baseline** gets `project/` only, with no `kb/` directory present and no plugin. All three get the same `turns` and the same `model`.

- [ ] **Step 1: Write the failing tests**

```python
def test_baseline_has_no_kb_and_no_plugin(first_fixture, tmp_path):
    w = ARMS["baseline"].stage(load_fixture(first_fixture), tmp_path)
    assert not (w / "kb").exists()
    assert ARMS["baseline"].plugin_root is None

def test_baseline_still_gets_the_project_and_its_history(first_fixture, tmp_path):
    w = ARMS["baseline"].stage(load_fixture(first_fixture), tmp_path)
    assert (w / ".git").is_dir(), "a session with no git log is a straw man"

def test_aus_arm_token_count_includes_the_injected_brief(first_fixture):
    runs = run_all(load_fixture(first_fixture), turns=TURN_CAP, model=MODEL)
    assert runs["aus"].input_tokens >= injected_brief_tokens(first_fixture)

def test_every_arm_gets_the_same_budget_and_model(first_fixture):
    runs = run_all(load_fixture(first_fixture), turns=TURN_CAP, model=MODEL)
    assert len({r.raw["model"] for r in runs.values()}) == 1
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_bench_arms.py -v`
Expected: FAIL, `bench.arms` does not exist.

- [ ] **Step 3: Implement `bench/arms.py`**

Stage each arm into its own temporary directory, then `git init` and commit the project tree so `git log` exists for every arm equally. `injected_brief_tokens` may use a stated character-per-token proxy; name it as a proxy wherever it appears, per the foundation's rule that characters and tokens are never interchanged.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_bench_arms.py -v`
Expected: PASS (4 tests).

- [ ] **Step 5: Commit**

```bash
git add bench/arms.py tests/test_bench_arms.py
git commit -m "feat(bench): three arms with equal budgets and an honest AUS column"
```

---

### Task 4: The grader

**Files:**
- Create: `bench/grader.py`
- Test: `tests/test_bench_grader.py`

**Interfaces:**
- Consumes: `ArmRun` from Task 1, `Expected` from Task 2, `Prereg` from Task 5 for the threshold.
- Produces: `grade(run: ArmRun, expected: Expected) -> Verdict`, a dataclass with `outcome: str` (`"correct" | "incorrect" | "incomplete"`), `files_touched: list[str]`, `overlap: float`, and `reason: str`.

`"incomplete"` is returned when `run.exit_status == "cap_reached"` and the step was not yet reached — Review Focus 2. A truncated run is never scored as incorrect.

- [ ] **Step 1: Write the failing tests**

```python
def test_touching_every_expected_file_is_correct():
    assert grade(run_touching(["a.py", "b.py"]), Expected(files=["a.py", "b.py"], commands=[])).outcome == "correct"

def test_touching_none_of_them_is_incorrect():
    assert grade(run_touching(["z.py"]), Expected(files=["a.py"], commands=[])).outcome == "incorrect"

def test_a_capped_run_is_incomplete_not_incorrect():
    r = run_touching([], exit_status="cap_reached")
    assert grade(r, Expected(files=["a.py"], commands=[])).outcome == "incomplete"

def test_verdict_always_carries_a_reason_a_human_can_audit():
    v = grade(run_touching(["a.py"]), Expected(files=["a.py", "b.py"], commands=[]))
    assert v.reason and str(v.overlap) in v.reason
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_bench_grader.py -v`
Expected: FAIL, `bench.grader` does not exist.

- [ ] **Step 3: Implement `grade` in `bench/grader.py`**

Derive `files_touched` from the transcript's tool calls. Read the overlap threshold from the pre-registration (Task 5) rather than hard-coding it in a second place.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_bench_grader.py -v`
Expected: PASS (4 tests).

- [ ] **Step 5: Commit**

```bash
git add bench/grader.py tests/test_bench_grader.py
git commit -m "feat(bench): grade an arm against the fixture's expected next step"
```

---

### Task 5: Pre-registration

**Files:**
- Create: `bench/preregistration.md`
- Create: `bench/prereg.py`
- Test: `tests/test_bench_prereg.py`

**Interfaces:**
- Consumes: `commit_time` from Task 2, and `parse_frontmatter` from `eval/frontmatter.py` if the shape fits — do not write a second parser.
- Produces: `load_prereg() -> Prereg`, carrying `scenarios: list[str]`, `arms: list[str]`, `repetitions: int`, `model: str`, `overlap_threshold: float`, `negative_control_rule: str`.

`bench/preregistration.md` states, before any run: the scenario ids and their kinds, the three arms, the repetition count, the model, the overlap threshold, and the rule that AUS winning a negative control blocks publication.

- [ ] **Step 1: Write the failing tests**

```python
def test_prereg_declares_everything_a_rerunner_needs():
    p = load_prereg()
    assert p.arms == ["oracle", "aus", "baseline"]
    assert p.repetitions >= 3 and p.model and 0 < p.overlap_threshold <= 1
    assert "negative" in p.negative_control_rule.lower()

def test_prereg_predates_every_result_file():
    # G4: the git timestamp is the proof
    assert all(commit_time(f) > commit_time(PREREG) for f in results_files())
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_bench_prereg.py -v`
Expected: FAIL, `bench.prereg` does not exist.

- [ ] **Step 3: Write `bench/preregistration.md` and implement `load_prereg`**

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_bench_prereg.py -v`
Expected: PASS (2 tests).

- [ ] **Step 5: Commit — the timestamp of this commit is the evidence**

```bash
git add bench/preregistration.md bench/prereg.py tests/test_bench_prereg.py
git commit -m "docs(bench): pre-register scenarios, metrics and thresholds before any run"
```

---

### Task 6: The report, and its refusal to publish

**Files:**
- Create: `bench/report.py`
- Test: `tests/test_bench_report.py`

**Interfaces:**
- Consumes: `Verdict` from Task 4, `Prereg` from Task 5.
- Produces: `build_report(results: dict[str, list[Verdict]], prereg: Prereg) -> Report`, with `per_scenario: list[dict]`, `aggregate: dict`, `publishable: bool`, `blocked_reason: str | None`, and `render() -> str`.

`publishable` is `False` when AUS's correctness on any negative control exceeds the baseline's by more than the pre-registered margin. The rendered report then leads with the refusal, not with the aggregate.

- [ ] **Step 1: Write the failing tests**

```python
def test_aggregate_never_appears_without_its_correctness_column():
    out = build_report(sample_results(), load_prereg()).render()
    assert "tokens" in out and ("correct" in out or "correctness" in out)

def test_aus_winning_a_negative_control_blocks_publication():
    r = build_report(results_where_aus_wins_a_negative_control(), load_prereg())
    assert r.publishable is False and "negative control" in r.blocked_reason.lower()

def test_report_carries_every_scenario_and_a_transcript_path():
    r = build_report(sample_results(), load_prereg())
    assert len(r.per_scenario) == len(load_prereg().scenarios)
    assert all(row["transcript"] for row in r.per_scenario)

def test_variance_is_reported_beside_the_aggregate():
    assert "variance" in build_report(sample_results(), load_prereg()).aggregate
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_bench_report.py -v`
Expected: FAIL, `bench.report` does not exist.

- [ ] **Step 3: Implement `build_report` and `render` in `bench/report.py`**

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_bench_report.py -v`
Expected: PASS (4 tests).

- [ ] **Step 5: Commit**

```bash
git add bench/report.py tests/test_bench_report.py
git commit -m "feat(bench): report that refuses to publish when a negative control is won"
```

---

### Task 7: A negative control, and the first real run

**Files:**
- Create: `bench/fixtures/<negative-scenario-id>/`
- Create: `bench/results/<date>-first-run.md`
- Create: `bench/README.md`
- Create: `bench/__main__.py`
- Test: `tests/test_bench_results.py`

**Interfaces:**
- Consumes: everything above.
- Produces: the first published result, and `bench/README.md` documenting how to re-run it.

The negative control is built by the same four-step order as Task 2, choosing a task whose next step is discoverable from the project in one obvious move — so accumulated context should not help.

- [ ] **Step 1: Build the negative-control fixture**

- [ ] **Step 2: Write the failing test**

```python
def test_the_published_result_matches_what_the_harness_produces():
    rendered = build_report(load_results(), load_prereg()).render().strip()
    assert rendered in RESULT_FILE.read_text(encoding="utf-8")
```

- [ ] **Step 3: Implement `bench/__main__.py` and run the matrix interleaved**

Run: `python -m bench --prereg bench/preregistration.md`
Expected: every run completes or is recorded as `cap_reached`; transcripts written under `bench/results/transcripts/`.

- [ ] **Step 4: Write `bench/results/<date>-first-run.md` from the harness's own output**

Do not edit the numbers. If the report is not publishable, write that it is not and why — that is a valid and honest first result.

- [ ] **Step 5: Run the test to verify it passes**

Run: `python -m pytest tests/test_bench_results.py -v`
Expected: PASS.

- [ ] **Step 6: Write `bench/README.md`**

What the benchmark measures, what it does not, the model and date, the cost of a full run, and how a third party re-runs it from the fixtures.

- [ ] **Step 7: Commit**

```bash
git add bench tests/test_bench_results.py
git commit -m "feat(bench): negative control and the first measured result"
```

---

## Out of scope for this plan

More than two fixtures; language breadth beyond the first two; and any change to the foundation's README claiming the benchmark has validated AUS. Those disclaimers stay until a published result earns their removal.

# AUS Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship the smallest useful and measurable slice of AUS — the plugin skeleton that co-lists superpowers, the knowledge-base skill, the two context hooks that make it automatic, and the evals that prove the always-on budget and the token saving.

**Architecture:** A Claude Code plugin. One skill carries the knowledge-base protocol; two hooks make it fire without being invoked (a `SessionStart` hook injects `kb/00-brief.md`, a `PreToolUse` hook on Read/Glob/Grep redirects the first raw read of a session to `graphify query`). Hook *logic* lives in testable modules; hook *registration* is a thin shim, so a later port to another harness rewrites only the shim. Evals are static and deterministic — no live model runs in this plan.

**Tech Stack:** Claude Code plugin format (`.claude-plugin/plugin.json`, `hooks/hooks.json`); bash with builtins only for the `SessionStart` hook; Python 3 stdlib for the `PreToolUse` hook and the evals; `pytest` and bash as test runners, dev-only.

**Spec:** `docs/specs/2026-12-09-aus-design.md`

## Global Constraints

- **At most 3 skill descriptions always-on** (spec G1). This plan ships exactly one skill; the budget eval enforces the cap from Task 3 onward.
- **Claude Code is the only target** (spec §3, §7.6). No mirrored trees for other harnesses.
- **Hook logic sits outside the hook registration** (spec §7.6). Every rule is callable and testable without a harness.
- **No skill body may treat a hook as the mechanism of record** (spec §7.6, C7). The knowledge-base skill must read as complete advice when nothing enforces it.
- **No new runtime dependencies** (spec §11.5). Python hooks use the standard library only. `pytest` is dev-only, in `requirements-dev.txt`.
- **The `SessionStart` hook must survive a broken or empty `PATH`.** Claude Code can spawn `SessionStart:startup` hooks before `PATH` is usable (anthropics/claude-code#43127). That hook therefore uses bash builtins only: no `cat`, no `$(...)`, no pipes, no external command of any kind. This is why it is bash and not Python — Python would not launch.
- **The `SessionStart` hook must absorb `EPIPE` silently.** On Windows the harness can close hook stdout early; an unhandled write error becomes a startup diagnostic every session.
- **Hooks register in `hooks/hooks.json`**, not in `plugin.json`, using the `{"hooks": {"<Event>": [{"matcher": ..., "hooks": [{"type": "command", "command": ..., "powershell": ..., "shell": "bash"}]}]}}` shape.
- **Claude Code `SessionStart` output shape:** `{"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "<string>"}}`. Emit this and nothing else — Claude Code reads both `additional_context` and `hookSpecificOutput` without deduplication.
- **Brief cap: 60 lines** (matches the existing `checkpoint-kb` brief limit).
- **No secrets in `kb/`** (spec C8).
- **License on vendored files:** `hooks/run-hook.cmd` is taken from superpowers (MIT, Jesse Vincent). The file keeps its attribution header and `NOTICE` records it. It is the only vendored file in this plan.

## Review Focus

Five conditions the spec implies that no task's happy path exercises, most likely to bite first:

1. **No `kb/00-brief.md` in the project.** Expected: the hook emits nothing, exits 0, and prints no diagnostic. Most installs start here. → test in Task 4.
2. **A brief containing non-ASCII text, quotes, backslashes, or CRLF line endings.** The existing notes are Spanish with accents, authored on Windows. Expected: injected content is byte-faithful and the JSON stays valid. → test in Task 4.
3. **`SessionStart` runs with an empty `PATH`.** Expected: the brief is still injected, because no external command is involved. → test in Task 4.
4. **A Read or Grep aimed at `kb/` or `graphify-out/` itself.** Expected: the nudge never fires — telling someone to query the graph while they are reading the graph's own notes is the noise that gets the pack disabled (spec A3). → test in Task 5.
5. **A `PreToolUse` payload with no `session_id`, or an unwritable state directory.** Expected: the hook allows the call and exits 0 rather than raising. → test in Task 5.

---

### Task 1: Plugin scaffolding and marketplace co-listing

**Files:**
- Create: `.claude-plugin/plugin.json`
- Create: `.claude-plugin/marketplace.json`
- Create: `NOTICE`
- Create: `requirements-dev.txt`
- Test: `tests/test_manifests.py`

**Interfaces:**
- Consumes: nothing.
- Produces: a valid plugin named `aus` whose skills resolve as `aus:<skill>`; `MARKETPLACE_PATH` and `PLUGIN_PATH` constants used by later tests.

- [ ] **Step 1: Write the failing tests**

```python
def test_plugin_manifest_declares_required_fields():
    m = json.loads(PLUGIN_PATH.read_text(encoding="utf-8"))
    assert m["name"] == "aus"
    assert m["license"] in {"MIT", "Apache-2.0"}
    assert m["repository"] == "https://github.com/D4rk-h/AUS"

def test_marketplace_colists_superpowers_from_obra():
    entries = json.loads(MARKETPLACE_PATH.read_text(encoding="utf-8"))["plugins"]
    names = {e["name"] for e in entries}
    assert names == {"aus", "superpowers"}
    sp = next(e for e in entries if e["name"] == "superpowers")
    assert "obra/superpowers" in json.dumps(sp["source"])
    assert sp["author"]["name"] == "Jesse Vincent"

def test_notice_credits_every_upstream():
    text = NOTICE_PATH.read_text(encoding="utf-8")
    for who in ("Jesse Vincent", "Safi Shamsi", "Affaan Mustafa", "D4rk-h"):
        assert who in text
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_manifests.py -v`
Expected: FAIL, `FileNotFoundError` on the manifests.

- [ ] **Step 3: Write the manifests and NOTICE**

`plugin.json` carries `name`, `description`, `version` `0.1.0`, `author`, `homepage`, `repository`, `license`, `keywords`. `marketplace.json` carries `name`, `owner`, and two `plugins` entries: `aus` with `"source": "./"`, and `superpowers` with a source pointing at `https://github.com/obra/superpowers` and Jesse Vincent as author. `NOTICE` names the four upstreams from spec §8 with their licenses and URLs, including graphify's sponsorship link. `requirements-dev.txt` contains `pytest` only.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_manifests.py -v`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add .claude-plugin NOTICE requirements-dev.txt tests/test_manifests.py
git commit -m "feat: plugin scaffolding, marketplace co-listing superpowers, NOTICE"
```

---

### Task 2: The knowledge-base skill

**Files:**
- Create: `skills/knowledge-base/SKILL.md`
- Test: `tests/test_skills.py`

**Interfaces:**
- Consumes: Task 1's plugin, so the skill resolves as `aus:knowledge-base`.
- Produces: `parse_frontmatter(path) -> dict` in `tests/test_skills.py`, reused by Task 3's budget eval.

The body is the port of `~/.claude/skills/checkpoint-md/SKILL.md` and `~/.claude/skills/checkpoint-kb/SKILL.md`, merged, translated to English, and generalised. **Start by copying both files in verbatim, commit that, then translate in place** so the diff shows what changed rather than reinventing the protocol (spec §11.1). Carry over unchanged: the four-layer source hierarchy, the cold-start test, the escalation ladder, never deleting superseded notes, and the secret scan. Remove: the Spanish-only wording, the `checkpoint-md`/`checkpoint-kb` cross-references, and anything naming a specific project.

- [ ] **Step 1: Write the failing tests**

```python
def test_frontmatter_name_matches_directory():
    for skill_dir in SKILLS_DIR.iterdir():
        fm = parse_frontmatter(skill_dir / "SKILL.md")
        assert fm["name"] == skill_dir.name

def test_knowledge_base_states_the_protocol_it_needs_to_stand_alone():
    body = (SKILLS_DIR / "knowledge-base" / "SKILL.md").read_text(encoding="utf-8")
    for required in ("cold-start", "escalation", "superseded", "never the chat", "secret"):
        assert required.lower() in body.lower()

def test_no_skill_names_a_language_or_framework():  # spec G4
    banned = ("python", "javascript", "typescript", "java ", "rust", "golang",
              "react", "django", "spring", "hexagonal", "mvc")
    for skill_dir in SKILLS_DIR.iterdir():
        body = (skill_dir / "SKILL.md").read_text(encoding="utf-8").lower()
        assert not [w for w in banned if w in body]

def test_no_skill_claims_a_hook_enforces_it():
    # spec C7/§7.6: skills must read as complete advice with no hooks running
    for skill_dir in SKILLS_DIR.iterdir():
        body = (skill_dir / "SKILL.md").read_text(encoding="utf-8").lower()
        assert "the hook guarantees" not in body
        assert "the hook will" not in body
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_skills.py -v`
Expected: FAIL, `skills/` does not exist.

- [ ] **Step 3: Copy both source skills in verbatim and commit**

```bash
mkdir -p skills/knowledge-base
cat ~/.claude/skills/checkpoint-md/SKILL.md ~/.claude/skills/checkpoint-kb/SKILL.md > skills/knowledge-base/SKILL.md
git add skills && git commit -m "chore: vendor checkpoint-md and checkpoint-kb verbatim as the port's base"
```

- [ ] **Step 4: Translate, merge and generalise in place**

One `name: knowledge-base` frontmatter with a description short enough to leave room under the Task 3 budget, and the trigger prose naming the real triggers: session start, after compaction or `/clear`, and when asked about knowledge bases or saving tokens.

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_skills.py -v`
Expected: PASS (4 tests).

- [ ] **Step 6: Commit**

```bash
git add skills/knowledge-base/SKILL.md tests/test_skills.py
git commit -m "feat: aus:knowledge-base, ported from checkpoint-md and checkpoint-kb"
```

---

### Task 3: Always-on budget eval

**Files:**
- Create: `eval/budget.py`
- Create: `eval/baseline.json`
- Test: `tests/test_budget.py`

**Interfaces:**
- Consumes: `skills/` from Task 2.
- Produces: `measure_always_on(skills_dir: Path) -> BudgetReport`, a dataclass with fields `skill_count: int`, `total_description_chars: int`, `per_skill: dict[str, int]`. Task 7's README quotes these numbers.

Characters, not tokens: no tokenizer ships in the standard library, and an invented estimate would be worse than an honest proxy. The README must say "characters" (spec G1).

- [ ] **Step 1: Write the failing tests**

```python
def test_skill_count_within_cap():
    assert measure_always_on(SKILLS_DIR).skill_count <= 3  # spec G1, A1

def test_description_size_has_not_grown_since_baseline():
    base = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    assert measure_always_on(SKILLS_DIR).total_description_chars <= base["total_description_chars"]

def test_report_accounts_for_every_skill():
    r = measure_always_on(SKILLS_DIR)
    assert len(r.per_skill) == r.skill_count
    assert sum(r.per_skill.values()) == r.total_description_chars
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_budget.py -v`
Expected: FAIL, `ModuleNotFoundError: eval.budget`.

- [ ] **Step 3: Implement `measure_always_on(skills_dir: Path) -> BudgetReport` in `eval/budget.py`**

Parse each `SKILL.md`'s YAML frontmatter with the standard library only — read to the second `---` and take the `description` value, handling both quoted and plain scalars. Then write `eval/baseline.json` from the current measurement, with a comment field saying it is a ratchet and may only go down.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_budget.py -v`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add eval/budget.py eval/baseline.json tests/test_budget.py
git commit -m "feat: assert the always-on description budget as a build failure"
```

---

### Task 4: SessionStart brief injection

**Files:**
- Create: `hooks/run-hook.cmd` (vendored from superpowers, MIT, attribution header kept)
- Create: `hooks/session-start`
- Create: `hooks/hooks.json`
- Test: `tests/test_session_start.sh`

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces: the `hooks/hooks.json` file that Task 5 adds its `PreToolUse` entry to, and the `run-hook.cmd` shim Task 5 reuses.

Bash, builtins only, for the `PATH` reason in Global Constraints. The script reads `${CLAUDE_PROJECT_DIR:-.}/kb/00-brief.md`, takes at most 60 lines, JSON-escapes it with parameter substitution, and emits the Claude Code `SessionStart` shape. Matcher: `startup|resume|clear|compact`.

- [ ] **Step 1: Write the failing test script**

```bash
# tests/test_session_start.sh — asserts, each as a named case:
#  no_brief_emits_nothing            : no kb/ -> empty stdout, exit 0
#  brief_is_injected                 : stdout parses as JSON, additionalContext contains the brief's first line
#  brief_over_cap_is_truncated       : 200-line brief -> at most 60 lines injected, and the text says it was truncated
#  non_ascii_and_quotes_survive      : brief with "acentúa", a double quote, a backslash and CRLF -> valid JSON, text byte-faithful
#  empty_PATH_still_injects          : env -i PATH= bash hooks/session-start -> brief still injected, stderr empty
```

- [ ] **Step 2: Run the script to verify it fails**

Run: `bash tests/test_session_start.sh`
Expected: FAIL, `hooks/session-start` not found.

- [ ] **Step 3: Vendor the shim**

Copy `run-hook.cmd` from the installed superpowers plugin unchanged, keeping its comment header, and add one line naming AUS as a downstream user. Record it in `NOTICE`.

- [ ] **Step 4: Implement `hooks/session-start`**

Builtins only: `read -r` in a counted loop for the line cap, `${s//old/new}` chains for JSON escaping in the order backslash, quote, newline, carriage return, tab, and a `printf` wrapped so `EPIPE` is trapped and discarded. Exit 0 with no output when the brief is missing. When truncated, append one line to the injected text saying how many lines were omitted and that `kb/00-brief.md` holds the rest.

- [ ] **Step 5: Register the hook in `hooks/hooks.json`**

`SessionStart` with matcher `startup|resume|clear|compact`, one command entry carrying both `command` and `powershell` forms that call `run-hook.cmd session-start`, and `"shell": "bash"`, `"async": false`.

- [ ] **Step 6: Run the script to verify it passes**

Run: `bash tests/test_session_start.sh`
Expected: PASS, 5 cases.

- [ ] **Step 7: Commit**

```bash
git add hooks NOTICE tests/test_session_start.sh
git commit -m "feat: inject kb/00-brief.md at SessionStart, PATH- and EPIPE-safe"
```

---

### Task 5: PreToolUse graph nudge

**Files:**
- Create: `hooks/aus_hooks/__init__.py`
- Create: `hooks/aus_hooks/hookio.py`
- Create: `hooks/aus_hooks/sessionstate.py`
- Create: `hooks/aus_hooks/nudge.py`
- Create: `hooks/pre-tool-use`
- Modify: `hooks/hooks.json`
- Test: `tests/test_nudge.py`

**Interfaces:**
- Consumes: `hooks/hooks.json` and `run-hook.cmd` from Task 4.
- Produces:
  - `hookio.read_payload(stream) -> dict`
  - `hookio.pre_tool_use_output(decision: str, reason: str) -> str` where `decision` is one of `"allow" | "ask" | "deny"`
  - `sessionstate.state_path(session_id: str) -> Path`
  - `sessionstate.has_fired(session_id: str) -> bool` and `sessionstate.mark_fired(session_id: str) -> None`
  - `nudge.should_nudge(tool_name: str, tool_input: dict, graph_path: Path | None, already_fired: bool) -> bool`
  - `nudge.decide(payload: dict) -> dict`

The nudge denies **one** raw read per session with an instruction to run `graphify query` instead, which is the pattern that demonstrably changes model behaviour, and then stays silent for the rest of the session. It fires only when `graphify-out/graph.json` exists — with no graph there is nothing to query and the hook must never speak. Paths under `kb/` and `graphify-out/` are always exempt (Review Focus 4). State lives in one JSON file per session under the OS temp directory.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("tool", ["Read", "Glob", "Grep"])
def test_nudges_once_when_a_graph_exists(tool, graph):
    assert should_nudge(tool, {"file_path": "src/app.py"}, graph, already_fired=False) is True

def test_stays_silent_after_firing_once(graph):
    assert should_nudge("Read", {"file_path": "src/app.py"}, graph, already_fired=True) is False

def test_never_fires_without_a_graph():
    assert should_nudge("Read", {"file_path": "src/app.py"}, None, already_fired=False) is False

@pytest.mark.parametrize("path", ["kb/00-brief.md", "kb/decisions/D-001-x.md", "graphify-out/graph.json"])
def test_never_fires_on_the_knowledge_base_itself(path, graph):  # Review Focus 4
    assert should_nudge("Read", {"file_path": path}, graph, already_fired=False) is False

def test_decide_allows_and_does_not_raise_without_session_id(graph):  # Review Focus 5
    out = decide({"tool_name": "Read", "tool_input": {"file_path": "src/app.py"}})
    assert out["hookSpecificOutput"]["permissionDecision"] == "allow"

def test_decide_allows_when_the_state_directory_is_unwritable(graph, monkeypatch):  # Review Focus 5
    monkeypatch.setattr(sessionstate, "state_path", lambda _sid: Path("/nonexistent/x.json"))
    out = decide({"session_id": "s1", "tool_name": "Read", "tool_input": {"file_path": "src/app.py"}})
    assert out["hookSpecificOutput"]["permissionDecision"] == "allow"

def test_hook_modules_import_only_the_standard_library():  # spec §11.5
    roots = {n.split(".")[0] for m in HOOK_MODULES for n in imported_names(m)}
    assert roots <= set(sys.stdlib_module_names) | {"aus_hooks"}

def test_denial_reason_names_the_command_to_run_instead(graph):
    out = decide({"session_id": "s1", "tool_name": "Read", "tool_input": {"file_path": "src/app.py"}})
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "graphify query" in out["hookSpecificOutput"]["permissionDecisionReason"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_nudge.py -v`
Expected: FAIL, `ModuleNotFoundError: aus_hooks`.

- [ ] **Step 3: Implement the four modules**

`hookio` parses stdin JSON and builds the `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": ..., "permissionDecisionReason": ...}}` shape. `sessionstate` writes `{"fired": true}` to `<tempdir>/aus/<session_id>.json`, treating every `OSError` as "not fired" so an unwritable directory degrades to silence. `nudge.decide` wraps `should_nudge` and returns an allow decision on any missing field or exception.

- [ ] **Step 4: Implement `hooks/pre-tool-use`**

A bash wrapper that `exec`s `python -I` on `aus_hooks/nudge.py` so the hook cannot import from the working directory. `PATH` is reliable mid-session, so Python is safe here.

- [ ] **Step 5: Add the PreToolUse entry to `hooks/hooks.json`**

Matcher `Read|Glob|Grep`, calling `run-hook.cmd pre-tool-use`, same `command`/`powershell`/`shell` triple as Task 4.

- [ ] **Step 6: Run tests to verify they pass**

Run: `python -m pytest tests/test_nudge.py -v`
Expected: PASS (12 tests including parametrised cases).

- [ ] **Step 7: Commit**

```bash
git add hooks tests/test_nudge.py
git commit -m "feat: redirect the first raw read of a session to graphify query"
```

---

### Task 6: Context-economy eval

**Files:**
- Create: `eval/context_economy.py`
- Test: `tests/test_context_economy.py`

**Interfaces:**
- Consumes: `eval/budget.py` conventions from Task 3.
- Produces: `cold_start_cost(project: Path) -> CostReport`, a dataclass with `with_kb_chars: int`, `without_kb_chars: int`, and `ratio: float`.

Static and deterministic: the cost of resuming with a knowledge base is the brief plus up to three notes; without one it is the whole of `checkpoint.md`, or every tracked source file when there is no checkpoint either. No model is invoked. The live A/B arms belong to the next plan, where guard effectiveness needs them anyway.

- [ ] **Step 1: Write the failing tests**

```python
def test_with_kb_counts_brief_plus_three_notes(project_with_kb):
    r = cold_start_cost(project_with_kb)
    assert r.with_kb_chars == expected_brief_plus_three_notes(project_with_kb)

def test_without_kb_counts_the_whole_checkpoint(project_with_checkpoint_only):
    r = cold_start_cost(project_with_checkpoint_only)
    assert r.without_kb_chars == (project_with_checkpoint_only / "checkpoint.md").stat().st_size

def test_ratio_is_reported_and_below_one_for_a_realistic_project(project_with_kb):
    assert 0 < cold_start_cost(project_with_kb).ratio < 1

def test_bare_project_reports_zero_rather_than_dividing_by_zero(tmp_path):
    assert cold_start_cost(tmp_path).ratio == 0.0
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_context_economy.py -v`
Expected: FAIL, `ModuleNotFoundError: eval.context_economy`.

- [ ] **Step 3: Implement `cold_start_cost(project: Path) -> CostReport` in `eval/context_economy.py`**

Count characters, consistent with Task 3's proxy. "Up to three notes" means the three largest notes under `kb/`, which is the pessimistic case for the knowledge base rather than the flattering one.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_context_economy.py -v`
Expected: PASS (4 tests).

- [ ] **Step 5: Commit**

```bash
git add eval/context_economy.py tests/test_context_economy.py
git commit -m "feat: measure cold-start cost with and without a knowledge base"
```

---

### Task 7: README, test runner and measured numbers

**Files:**
- Modify: `README.md`
- Create: `scripts/run-tests`
- Test: `tests/test_readme.py`

**Interfaces:**
- Consumes: `measure_always_on` from Task 3 and `cold_start_cost` from Task 6.
- Produces: the published budget figure (spec G1).

- [ ] **Step 1: Write the failing tests**

```python
def test_readme_quotes_the_measured_budget():
    r = measure_always_on(SKILLS_DIR)
    text = README_PATH.read_text(encoding="utf-8")
    assert str(r.skill_count) in text
    assert str(r.total_description_chars) in text
    assert "character" in text.lower()  # the proxy is named, not dressed up as tokens

def test_readme_credits_every_upstream():
    text = README_PATH.read_text(encoding="utf-8")
    for who in ("obra/superpowers", "graphifyy", "affaan-m/ECC", "sponsors/safishamsi"):
        assert who in text
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_readme.py -v`
Expected: FAIL, the README still holds only the project title.

- [ ] **Step 3: Write `scripts/run-tests`**

Runs `python -m pytest tests -q` and then `bash tests/test_session_start.sh`, and exits non-zero if either fails.

- [ ] **Step 4: Write the README**

What AUS is, the always-on budget as measured, what it delegates to superpowers and why, install via `/plugin marketplace add D4rk-h/AUS`, the credits with links, and a short statement that the guard layer is not in this release.

- [ ] **Step 5: Run the full suite**

Run: `bash scripts/run-tests`
Expected: PASS, all pytest tests and 5 shell cases.

- [ ] **Step 6: Commit**

```bash
git add README.md scripts/run-tests tests/test_readme.py
git commit -m "docs: README with the measured always-on budget and upstream credits"
```

---

## Out of scope for this plan

Build-order steps 5 to 7 of the spec — the guard hook pack, `aus:using-aus`, `/aus-bootstrap`, `/aus-guard`, `/aus-sync`, and the live-arm eval harness — are a separate subsystem that depends on this plan's eval existing. They get their own plan once Tasks 1 to 7 pass.

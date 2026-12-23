"""PreToolUse graph nudge: every rule is callable without a harness."""

import ast
import sys
from pathlib import Path

import pytest

from aus_hooks import hookio, nudge, sessionstate
from aus_hooks.nudge import decide, should_nudge
from conftest import HOOK_MODULES, REPO_ROOT

# aus_hooks is importable because pyproject.toml puts "hooks" on pythonpath,
# like every other path this suite uses. It used to be inserted here by hand.


@pytest.fixture
def graph(tmp_path, monkeypatch):
    """A project with a graph, cwd inside it, and session state isolated."""
    out = tmp_path / "graphify-out"
    out.mkdir()
    g = out / "graph.json"
    g.write_text("{}", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sessionstate.tempfile, "gettempdir", lambda: str(tmp_path / "tmp"))
    return g


def imported_names(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module)
    return names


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


# --- One shared exempt set --------------------------------------------------------------
# The skill's own protocol reads these, and the graph does not contain them, so a
# deny would redirect the model to an index that cannot answer it.
@pytest.mark.parametrize("path", [
    "checkpoint.md",                             # Resuming step 4 and step 7 open this
    "./checkpoint.md",
    "Checkpoint.md",                             # Windows is case-insensitive
    ".kb-archive/old-2026/kb/00-brief.md",       # task-switching moves the base here
    ".kb-archive",
    "kb/.graphifyignore",                        # lives inside kb/, so kb/ covers it
])
def test_the_skills_own_protocol_paths_are_exempt(path, graph):
    assert should_nudge("Read", {"file_path": path}, graph, already_fired=False) is False


def test_a_root_level_graphifyignore_is_not_exempt(graph):
    """Not one of the four knowledge-base paths: the skill puts .graphifyignore in kb/.

    Pinned deliberately, so widening the exempt set to arbitrary dotfiles is a
    decision someone has to make rather than something that drifts in.
    """
    assert should_nudge("Read", {"file_path": ".graphifyignore"}, graph, already_fired=False) is True


def test_the_two_copies_of_the_exempt_set_agree():
    """nudge.py and eval/context_economy.py duplicate the literal; they must match.

    A single shared module would have to be importable from both hooks/ (only on
    sys.path through the hook wrapper) and eval/ (importable on its own, as the
    README tells users to import it), so the literal is duplicated with a comment
    in each naming the other, and this test is the thing that keeps them equal.
    """
    from eval.context_economy import KB_PATHS

    assert set(nudge.EXEMPT_PATHS) == KB_PATHS == {"kb", "graphify-out", ".kb-archive", "checkpoint.md"}
    for module, other in ((nudge, "eval/context_economy.py"),
                          (__import__("eval.context_economy", fromlist=["x"]), "hooks/aus_hooks/nudge.py")):
        source = Path(module.__file__).read_text(encoding="utf-8")
        assert other in source, f"{module.__file__} does not name its duplicate {other}"


def test_exempts_absolute_and_dotted_kb_paths_and_search_roots(graph):
    root = graph.parent.parent
    for tool, tool_input in (
        ("Read", {"file_path": str(root / "kb" / "00-brief.md")}),
        ("Read", {"file_path": "./kb/00-brief.md"}),
        ("Grep", {"pattern": "x", "path": "graphify-out"}),
        ("Glob", {"pattern": "kb/**/*.md"}),
    ):
        assert should_nudge(tool, tool_input, graph, already_fired=False) is False


def test_does_not_exempt_lookalike_directories(graph):
    assert should_nudge("Read", {"file_path": "kb-old/x.md"}, graph, already_fired=False) is True


def test_ignores_other_tools(graph):
    assert should_nudge("Bash", {"command": "ls"}, graph, already_fired=False) is False


def test_decide_allows_and_does_not_raise_without_session_id(graph):  # Review Focus 5
    out = decide({"tool_name": "Read", "tool_input": {"file_path": "src/app.py"}})
    assert out["hookSpecificOutput"]["permissionDecision"] == "allow"


@pytest.mark.parametrize("payload", [{}, {"session_id": "s1"}, {"session_id": 7, "tool_name": "Read"},
                                     {"session_id": "s1", "tool_name": "Read", "tool_input": "x"}])
def test_decide_allows_malformed_payloads(payload, graph):
    assert decide(payload)["hookSpecificOutput"]["permissionDecision"] == "allow"


def test_decide_allows_when_the_state_directory_is_unwritable(graph, monkeypatch):  # Review Focus 5
    blocker = graph.parent.parent / "blocker"
    blocker.write_text("a file, so nothing can be created beneath it", encoding="utf-8")
    monkeypatch.setattr(sessionstate, "state_path", lambda _sid: blocker / "x.json")
    out = decide({"session_id": "s1", "tool_name": "Read", "tool_input": {"file_path": "src/app.py"}})
    assert out["hookSpecificOutput"]["permissionDecision"] == "allow"


def test_hook_modules_import_only_the_standard_library():  # spec §11.5
    assert HOOK_MODULES, "no hook modules found"
    roots = {n.split(".")[0] for m in HOOK_MODULES for n in imported_names(m)}
    assert roots <= set(sys.stdlib_module_names) | {"aus_hooks"}


def test_denial_reason_names_the_command_to_run_instead(graph):
    out = decide({"session_id": "s1", "tool_name": "Read", "tool_input": {"file_path": "src/app.py"}})
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "graphify query" in out["hookSpecificOutput"]["permissionDecisionReason"]


def test_denial_reason_identifies_aus_and_points_at_the_off_switch(graph):
    """The deny is the only thing a user sees from this plugin (spec §11.3, A3)."""
    out = decide({"session_id": "s1", "tool_name": "Read", "tool_input": {"file_path": "src/app.py"}})
    reason = out["hookSpecificOutput"]["permissionDecisionReason"]
    assert reason.startswith("[AUS]")
    assert "docs/reference.md" in reason
    # The section the reason sends the reader to has to exist.
    readme = (REPO_ROOT / "docs" / "reference.md").read_text(encoding="utf-8")
    assert "## The three hooks" in readme
    assert "How to switch a hook off" in readme


def test_fires_exactly_once_per_session_and_independently_per_session(graph):
    p = {"session_id": "s1", "tool_name": "Read", "tool_input": {"file_path": "src/app.py"}}
    first = decide(p)["hookSpecificOutput"]["permissionDecision"]
    second = decide(p)["hookSpecificOutput"]["permissionDecision"]
    other = decide({**p, "session_id": "s2"})["hookSpecificOutput"]["permissionDecision"]
    assert (first, second, other) == ("deny", "allow", "deny")


def test_decide_allows_with_no_graph(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sessionstate.tempfile, "gettempdir", lambda: str(tmp_path / "tmp"))
    out = decide({"session_id": "s1", "tool_name": "Read", "tool_input": {"file_path": "a.py"}, "cwd": str(tmp_path)})
    assert out["hookSpecificOutput"]["permissionDecision"] == "allow"


def test_unsafe_session_ids_never_escape_the_state_directory(graph):
    with pytest.raises(ValueError):
        sessionstate.state_path("../evil")
    assert sessionstate.has_fired("../evil") is False


def test_pre_tool_use_output_shape_and_validation():
    import json
    out = json.loads(hookio.pre_tool_use_output("deny", "why"))
    assert out == {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                          "permissionDecision": "deny",
                                          "permissionDecisionReason": "why"}}
    with pytest.raises(ValueError):
        hookio.pre_tool_use_output("maybe", "x")


def test_read_payload_returns_empty_dict_on_garbage():
    import io
    assert hookio.read_payload(io.StringIO("not json")) == {}
    assert hookio.read_payload(io.StringIO("[1]")) == {}
    assert hookio.read_payload(io.StringIO('{"a": 1}')) == {"a": 1}


def test_wrapper_end_to_end_denies_then_allows(graph):
    import json, subprocess, shutil
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("bash not available")
    payload = json.dumps({"session_id": "e2e", "cwd": str(graph.parent.parent),
                          "tool_name": "Read", "tool_input": {"file_path": "src/app.py"}})
    env = {**__import__("os").environ, "TMPDIR": str(graph.parent.parent / "tmp"),
           "TMP": str(graph.parent.parent / "tmp"), "TEMP": str(graph.parent.parent / "tmp")}
    (graph.parent.parent / "tmp").mkdir(exist_ok=True)
    cmd = [bash, str(REPO_ROOT / "hooks" / "pre-tool-use")]
    run = lambda: subprocess.run(cmd, input=payload, capture_output=True, text=True, cwd=graph.parent.parent, env=env)
    a, b = run(), run()
    assert json.loads(a.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert b.stdout.strip() == ""  # allow is silence, never an explicit approval


# --- R31: false fires on the knowledge base -------------------------------------------------
@pytest.mark.parametrize("tool,tool_input", [
    ("Read", {"file_path": "src/../kb/00-brief.md"}),      # ".." traversal into kb
    ("Grep", {"pattern": "x", "glob": "kb/**"}),           # Grep glob filter
    ("Read", {"file_path": "KB/00-brief.md"}),             # Windows is case-insensitive
    ("Read", {"file_path": "Graphify-Out/graph.json"}),
])
def test_r31_false_fires_are_exempt(tool, tool_input, graph):
    assert should_nudge(tool, tool_input, graph, already_fired=False) is False


def test_r31_grep_regex_pattern_is_not_a_path(graph):
    assert should_nudge("Grep", {"pattern": "kb/foo"}, graph, already_fired=False) is True


# --- R32: project-root containment ---------------------------------------------------------
@pytest.mark.parametrize("raw", ["../outside.txt", "src/../../outside.txt"])
def test_r32_relative_paths_leaving_the_root_do_not_fire(raw, graph):
    assert should_nudge("Read", {"file_path": raw}, graph, already_fired=False) is False


def test_r32_absolute_path_outside_root_does_not_fire(graph, tmp_path_factory):
    other = tmp_path_factory.mktemp("elsewhere") / "notes.md"
    assert should_nudge("Read", {"file_path": str(other)}, graph, already_fired=False) is False


def test_r32_absolute_path_inside_root_still_fires(graph):
    inside = graph.parent.parent / "src" / "app.py"
    assert should_nudge("Read", {"file_path": str(inside)}, graph, already_fired=False) is True


# --- Important 1: the claim is atomic ------------------------------------------------------
def test_mark_fired_has_exactly_one_winner(graph):
    assert sessionstate.mark_fired("race") is True
    assert sessionstate.mark_fired("race") is False
    assert sessionstate.has_fired("race") is True


def test_racing_threads_produce_exactly_one_winner(graph):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(lambda _: sessionstate.mark_fired("threads"), range(64)))
    assert results.count(True) == 1


def test_parallel_first_reads_yield_a_single_denial(graph):
    from concurrent.futures import ThreadPoolExecutor
    p = {"session_id": "batch", "tool_name": "Read", "tool_input": {"file_path": "src/app.py"}}
    with ThreadPoolExecutor(max_workers=8) as pool:
        decisions = [o["hookSpecificOutput"]["permissionDecision"]
                     for o in pool.map(lambda _: decide(p), range(32))]
    assert decisions.count("deny") == 1


# --- Important 2: old interpreters ---------------------------------------------------------
@pytest.mark.parametrize("module", HOOK_MODULES, ids=lambda m: m.name)
def test_modules_defer_annotation_evaluation(module):
    tree = ast.parse(module.read_text(encoding="utf-8"))
    if not tree.body:
        return  # empty __init__.py
    assert any(isinstance(n, ast.ImportFrom) and n.module == "__future__"
               and any(a.name == "annotations" for a in n.names) for n in tree.body),         "annotations must be deferred so `X | None` does not need Python 3.10 (minimum is 3.7)"


# --- R33: UTF-8 stdin -----------------------------------------------------------------------
def test_read_payload_decodes_utf8_regardless_of_the_locale_codepage():
    import io
    raw = '{"cwd": "C:/Users/Andrés/proyecto"}'.encode("utf-8")
    stream = io.TextIOWrapper(io.BytesIO(raw), encoding="cp1252")  # what a Windows pipe gives
    assert hookio.read_payload(stream) == {"cwd": "C:/Users/Andrés/proyecto"}

"""PreToolUse graph nudge: every rule is callable without a harness."""

import ast
import sys
from pathlib import Path

import pytest

from conftest import HOOK_MODULES, REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "hooks"))

from aus_hooks import hookio, nudge, sessionstate  # noqa: E402
from aus_hooks.nudge import decide, should_nudge  # noqa: E402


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


def test_exempts_absolute_and_dotted_kb_paths_and_search_roots(graph):
    root = graph.parent.parent
    for tool_input in (
        {"file_path": str(root / "kb" / "00-brief.md")},
        {"file_path": "./kb/00-brief.md"},
        {"path": "graphify-out"},
        {"pattern": "kb/**/*.md"},
    ):
        assert should_nudge("Grep", tool_input, graph, already_fired=False) is False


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

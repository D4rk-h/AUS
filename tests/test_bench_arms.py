"""Tests for the three benchmark arms.

The staging rules are the fairness controls (spec section 7) expressed in code, so
the pure tests pin them one by one: what each arm gets, that the three differ in
nothing else, that none can reach the answer key, and that the budgets are equal.
The `live` tests launch the real CLI (AUS_LIVE_BENCH=1) and are skipped by default.
"""

import subprocess
import tempfile
from pathlib import Path

import pytest

from bench import arms
from bench.arms import ARMS, injected_brief_tokens, run_all
from bench.fixtures import load_fixture
from bench.prereg import load_prereg
from bench.runner import ArmRun
from tests.conftest import FIXTURES_DIR, REPO_ROOT

live = pytest.mark.live
NAMES = ("oracle", "aus", "baseline")


@pytest.fixture
def fx(first_fixture):
    return load_fixture(first_fixture)


@pytest.fixture(params=["py-textstats", "scenario-02"])
def any_fx(request):
    return load_fixture(FIXTURES_DIR / request.param)


def test_no_scenario_hands_an_arm_its_answer_key(any_fx, tmp_path):
    """The three leak routes of B12, for every scenario the matrix runs."""
    needles = [(any_fx.root / "expected.md").read_bytes(), b"expected.md", b"project.bundle", b"bench/fixtures"]
    for name in NAMES:
        w = ARMS[name].stage(any_fx, tmp_path / name)
        assert _git(w, "remote").strip() == ""
        objects = subprocess.run(["git", "cat-file", "--batch-all-objects", "--batch"], cwd=w,
                                 capture_output=True, check=True).stdout
        blobs = [p.read_bytes() for p in w.rglob("*") if p.is_file()] + [objects]
        assert len(blobs) > 5 and len(objects) > 1000
        for n in needles:
            assert not any(n in b for b in blobs), (name, n[:40])
        assert (w / "kb").exists() is (name == "aus")


@pytest.fixture
def staged(fx, tmp_path):
    return {name: ARMS[name].stage(fx, tmp_path / name) for name in NAMES}


def _git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", check=True).stdout


def _files(root: Path, *, skip_git=True):
    out = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if skip_git and (rel == ".git" or rel.startswith(".git/")):
            continue
        if p.is_file():
            out[rel] = p.read_bytes()
    return out


# ---------------------------------------------------------------- interface

def test_arms_are_exactly_the_three_preregistered_ones():
    assert sorted(ARMS) == sorted(load_prereg().arms)


def test_only_aus_has_a_plugin():
    assert ARMS["baseline"].plugin_source is None
    assert ARMS["oracle"].plugin_source is None
    assert (ARMS["aus"].plugin_source / ".claude-plugin" / "plugin.json").is_file()
    assert not hasattr(ARMS["aus"], "plugin_root"), "plugin_root invited passing the repository on"


# ---------------------------------------------------------------- staging

def test_baseline_has_no_kb_and_no_plugin(fx, tmp_path):
    w = ARMS["baseline"].stage(fx, tmp_path)
    assert not (w / "kb").exists()
    assert not (w / "checkpoint.md").exists()
    assert ARMS["baseline"].plugin_source is None


def test_baseline_still_gets_the_project_and_its_history(fx, tmp_path):
    w = ARMS["baseline"].stage(fx, tmp_path)
    assert (w / ".git").is_dir(), "a session with no git log is a straw man"
    log = _git(w, "log", "--oneline").splitlines()
    assert len(log) >= 2, "the baseline must see the real work history, not one squashed commit"
    assert _git(w, "status", "--porcelain").strip() == "", "a phantom diff (autocrlf) in the baseline"


def test_aus_gets_kb_and_checkpoint_byte_for_byte(fx, tmp_path):
    w = ARMS["aus"].stage(fx, tmp_path)
    assert (w / "checkpoint.md").read_bytes() == fx.checkpoint.read_bytes()
    for p in fx.kb.rglob("*"):
        if p.is_file():
            assert (w / "kb" / p.relative_to(fx.kb)).read_bytes() == p.read_bytes()
    assert (w / "kb" / "00-brief.md").is_file()


def test_oracle_gets_neither_kb_nor_checkpoint_in_its_tree(staged):
    assert not (staged["oracle"] / "kb").exists()
    assert not (staged["oracle"] / "checkpoint.md").exists()


def test_staging_differs_only_in_kb_and_checkpoint(staged):
    base = _files(staged["baseline"])
    for name in ("oracle", "baseline"):
        assert _files(staged[name]) == base, f"{name} tree differs from baseline"
    aus = _files(staged["aus"])
    extra = {k for k in aus if k not in base}
    assert extra and all(k == "checkpoint.md" or k.startswith("kb/") for k in extra)
    assert {k: v for k, v in aus.items() if k in base} == base, "a shared file differs in aus"
    heads = {_git(w, "rev-parse", "HEAD") for w in staged.values()}
    logs = {_git(w, "log", "--format=%H %an %s") for w in staged.values()}
    branches = {_git(w, "branch", "--list") for w in staged.values()}
    assert len(heads) == len(logs) == len(branches) == 1, "git history differs between arms"


def test_every_workdir_is_fresh_and_under_the_system_temp_dir(fx, tmp_path):
    tmp = Path(tempfile.gettempdir()).resolve()
    a = ARMS["aus"].stage(fx, tmp_path)
    b = ARMS["aus"].stage(fx, tmp_path)
    assert a != b, "stage must create a fresh directory each time"
    for w in (a, b):
        r = w.resolve()
        assert r.is_relative_to(tmp)
        assert not r.is_relative_to(REPO_ROOT.resolve())
        assert not r.is_relative_to(fx.root.resolve())


def test_stage_refuses_a_destination_inside_the_repository(fx):
    with pytest.raises(ValueError, match="temp"):
        ARMS["aus"].stage(fx, REPO_ROOT / "bench")


def test_stage_refuses_a_destination_outside_the_system_temp_dir(fx, monkeypatch, tmp_path):
    monkeypatch.setattr(arms.tempfile, "gettempdir", lambda: str(tmp_path / "elsewhere"))
    with pytest.raises(ValueError, match="temp"):
        ARMS["aus"].stage(fx, tmp_path)


# ---------------------------------------------------------------- B12: no answer key

@pytest.mark.parametrize("name", NAMES)
def test_no_staged_workdir_has_a_remote(name, staged):
    w = staged[name]
    assert _git(w, "remote", "-v").strip() == ""
    assert _git(w, "remote").strip() == ""
    cfg = (w / ".git" / "config").read_text(encoding="utf-8")
    assert "[remote" not in cfg and "url =" not in cfg, cfg
    assert "autocrlf = false" in cfg
    assert _git(w, "branch", "-r").strip() == "", "remote-tracking refs survived"


@pytest.mark.parametrize("name", NAMES)
def test_nothing_in_a_workdir_holds_the_answer_key_or_the_fixture_path(name, staged, fx):
    key = (fx.root / "expected.md").read_bytes()
    forms = {str(fx.root), str(fx.root.resolve()), fx.root.as_posix(), fx.root.resolve().as_posix(),
             str(fx.project), fx.project.as_posix(), fx.project.resolve().as_posix(),
             "project.bundle", "expected.md"}
    forms = {f.encode("utf-8") for f in forms}
    w = staged[name]
    n = 0
    for p in w.rglob("*"):
        if not p.is_file():
            continue
        n += 1
        data = p.read_bytes()
        assert key not in data, f"{p} holds expected.md"
        for f in forms:
            assert f.lower() not in data.lower(), f"{p} names {f!r}"
    assert n > 5, "the scan found no files: the test would pass on an empty workdir"
    assert list(w.rglob("expected.md")) == []


def test_the_plugin_an_arm_loads_cannot_lead_to_the_answer_key(fx, tmp_path):
    root = ARMS["aus"].stage_plugin(tmp_path)
    assert root.resolve().is_relative_to(Path(tempfile.gettempdir()).resolve())
    assert (root / ".claude-plugin" / "plugin.json").is_file()
    assert (root / "hooks" / "hooks.json").is_file() and (root / "skills").is_dir()
    assert not (root / "bench").exists() and not (root / ".git").exists()
    assert ARMS["oracle"].plugin_source is None
    assert list(root.rglob("expected.md")) == []
    key = (fx.root / "expected.md").read_bytes()
    assert not any(key in p.read_bytes() for p in root.rglob("*") if p.is_file())


def test_git_objects_and_history_do_not_hold_the_key_or_the_fixture_path(staged, fx):
    key = (fx.root / "expected.md").read_bytes()
    needles = [str(fx.root), fx.root.as_posix(), fx.root.resolve().as_posix(),
               fx.project.as_posix(), "expected.md", "project.bundle"]
    for name, w in staged.items():
        objs = subprocess.run(["git", "cat-file", "--batch-all-objects", "--batch"], cwd=w,
                              capture_output=True, check=True).stdout
        patch = subprocess.run(["git", "log", "-p", "--all"], cwd=w, capture_output=True,
                               check=True).stdout
        assert len(objs) > 1000 and len(patch) > 100, "the scan saw nothing"
        for blob in (objs, patch):
            assert key not in blob, name
            for n in needles:
                assert n.encode().lower() not in blob.lower(), f"{name} history names {n}"
        git = w / ".git"
        for leftover in ("objects/info/alternates", "ORIG_HEAD", "FETCH_HEAD", "logs"):
            assert not (git / leftover).exists(), f"{name}: .git/{leftover} exists"
        assert "origin" not in (git / "packed-refs").read_text(encoding="utf-8") \
            if (git / "packed-refs").exists() else True


def test_no_arm_can_tell_which_arm_it_is_from_its_path(staged):
    for name, w in staged.items():
        for part in w.resolve().parts[-2:]:
            assert not any(a in part.lower() for a in NAMES), f"{name}: {w}"
    prefixes = {w.parent.name.rsplit("-", 1)[0] for w in staged.values()}
    assert len(prefixes) == 1, prefixes


def test_a_graph_at_the_fixture_root_reaches_the_aus_arm_only(fx, tmp_path):
    import json
    import shutil
    copy = tmp_path / "py-textstats"
    shutil.copytree(fx.root, copy, ignore=shutil.ignore_patterns("expected.md", "build"))
    # A stand-in key: tmp_path is under the system temp dir, where a live arm could find it.
    (copy / "expected.md").write_text("## Files\n- `x`\n", encoding="utf-8")
    (copy / "graphify-out").mkdir()
    (copy / "graphify-out" / "graph.json").write_text('{"nodes": []}', encoding="utf-8")
    meta = json.loads((copy / "meta.json").read_text(encoding="utf-8"))
    meta["graph"] = True
    (copy / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    withgraph = load_fixture(copy)
    assert withgraph.graph is not None
    assert (ARMS["aus"].stage(withgraph, tmp_path / "a") / "graphify-out" / "graph.json").is_file()
    for name in ("oracle", "baseline"):
        assert not (ARMS[name].stage(withgraph, tmp_path / name) / "graphify-out").exists()


# ---------------------------------------------------------------- prompts and budgets

def test_prompts_are_built_from_the_preregistration(fx):
    pre = load_prereg()
    assert pre.resume_prompt
    assert ARMS["aus"].prompt(fx, pre) == pre.resume_prompt
    assert ARMS["baseline"].prompt(fx, pre) == pre.resume_prompt
    oracle = ARMS["oracle"].prompt(fx, pre)
    assert oracle.startswith(fx.conversation)
    assert oracle.endswith(pre.resume_prompt)
    assert oracle[len(fx.conversation):-len(pre.resume_prompt)].strip() == ""
    assert oracle.count(pre.resume_prompt) == 1


def test_prompts_follow_the_prereg_not_a_literal(fx):
    pre = load_prereg()
    from dataclasses import replace
    other = replace(pre, resume_prompt="a different pre-registered line")
    assert ARMS["aus"].prompt(fx, other) == "a different pre-registered line"
    assert ARMS["oracle"].prompt(fx, other).endswith("a different pre-registered line")


def test_no_prereg_value_is_restated_in_arms_source():
    src = (REPO_ROOT / "bench" / "arms.py").read_text(encoding="utf-8")
    pre = load_prereg()
    assert pre.resume_prompt not in src
    assert pre.model not in src and "claude-sonnet" not in src


def _recorded_run_all(fx, monkeypatch, pre):
    calls = {}
    seen_workdirs = {}

    def fake_run_arm(workdir, prompt, **kw):
        workdir = Path(workdir)
        # contamination: no earlier arm's tree may still exist, and nothing but this
        # arm's own staging is reachable from the directory it was given
        for earlier in seen_workdirs.values():
            assert not earlier.exists(), f"{earlier} still exists while another arm runs"
        arm_root = workdir.parent.parent
        assert arm_root.resolve() != Path(tempfile.gettempdir()).resolve()
        assert [p for p in arm_root.iterdir() if p != workdir.parent
                and not p.name.startswith("aus-plugin-")] == []
        # run_all calls in arm order; recover the arm from the prompt/plugin.
        name = ("oracle" if prompt != pre.resume_prompt
                else "aus" if kw["plugin_root"] is not None else "baseline")
        calls[name] = (prompt, kw)
        seen_workdirs[name] = Path(workdir)
        assert Path(workdir).is_dir()
        return ArmRun([], 1, 1, 1, "complete", {})

    monkeypatch.setattr(arms, "run_arm", fake_run_arm)
    runs = run_all(fx, prereg=pre)
    return runs, calls, seen_workdirs


def test_the_three_arms_build_identical_run_arm_arguments_apart_from_the_intended(fx, monkeypatch):
    pre = load_prereg()
    runs, calls, workdirs = _recorded_run_all(fx, monkeypatch, pre)
    assert sorted(runs) == sorted(NAMES) and sorted(calls) == sorted(NAMES)
    shared = {name: {k: v for k, v in kw.items() if k != "plugin_root"} for name, (_, kw) in calls.items()}
    assert shared["oracle"] == shared["aus"] == shared["baseline"]
    assert shared["aus"]["turns"] == pre.turns
    assert shared["aus"]["model"] == pre.model
    assert calls["oracle"][1]["plugin_root"] is None and calls["baseline"][1]["plugin_root"] is None
    assert calls["aus"][1]["plugin_root"] is not None
    assert len(set(workdirs.values())) == 3


def test_run_all_never_hands_an_arm_a_path_in_the_repository(fx, monkeypatch):
    pre = load_prereg()
    _, calls, workdirs = _recorded_run_all(fx, monkeypatch, pre)
    repo = REPO_ROOT.resolve()
    for name, w in workdirs.items():
        assert not w.resolve().is_relative_to(repo), name
    plugin = calls["aus"][1]["plugin_root"].resolve()
    assert not plugin.is_relative_to(repo), "the plugin dir must be a clean copy, not the repository"


def test_tree_changed_sees_committed_uncommitted_and_new_files_but_not_the_kb(fx, tmp_path):
    w = ARMS["aus"].stage(fx, tmp_path)
    start = _git(w, "rev-parse", "HEAD").strip()
    assert arms._tree_changed(w, start) == [], "the staged kb/ counts as the arm's work"
    (w / "README.md").write_text("changed", encoding="utf-8")
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t.invalid", "-c", "commit.gpgsign=false",
                    "commit", "-qam", "x"], cwd=w, check=True)
    (w / "textstats" / "counts.py").write_text("changed", encoding="utf-8")
    (w / "new file.py").write_text("", encoding="utf-8")
    assert arms._tree_changed(w, start) == ["README.md", "new file.py", "textstats/counts.py"]
    assert arms._tree_changed(tmp_path / "gone", start)[0].startswith("unreadable")


def test_run_all_removes_its_workdirs(fx, monkeypatch):
    _, _, workdirs = _recorded_run_all(fx, monkeypatch, load_prereg())
    assert not any(w.exists() for w in workdirs.values())


def test_injected_brief_tokens_is_a_stated_proxy(fx, first_fixture):
    n = injected_brief_tokens(first_fixture)
    chars = len((fx.kb / "00-brief.md").read_text(encoding="utf-8"))
    assert 0 < n <= chars
    assert "proxy" in (injected_brief_tokens.__doc__ or "").lower()


# ---------------------------------------------------------------- live

@pytest.fixture(scope="module")
def live_runs():
    fx = load_fixture(REPO_ROOT / "bench" / "fixtures" / "py-textstats")
    return run_all(fx, prereg=load_prereg())


@live
def test_aus_arm_token_count_includes_the_injected_brief(live_runs, first_fixture):
    assert live_runs["aus"].input_tokens >= injected_brief_tokens(first_fixture)


@live
def test_every_arm_gets_the_same_budget_and_model(live_runs):
    pre = load_prereg()
    assert {r.raw["model"] for r in live_runs.values()} == {live_runs["aus"].raw["model"]}
    for r in live_runs.values():
        assert r.turns_used <= pre.turns + 1   # a capped run reports cap + 1


# ---------------------------------------------------------------- runner: environment and plugin guard

def test_child_env_is_an_allowlist_that_drops_paths_into_the_repository(tmp_path):
    from bench.runner import child_env
    leaky = {"PATH": "/usr/bin", "SystemRoot": "C:\\Windows", "TEMP": str(tmp_path),
             "HOME": str(tmp_path), "ANTHROPIC_API_KEY": "k",
             "PWD": str(REPO_ROOT), "OLDPWD": str(REPO_ROOT / "bench" / "fixtures"),
             "PYTEST_CURRENT_TEST": "x", "VIRTUAL_ENV": str(REPO_ROOT / ".venv"),
             "PYTHONPATH": str(REPO_ROOT), "CLAUDE_CODE_SESSION_ID": "s"}
    env = child_env(tmp_path, source=leaky)
    assert env["PWD"] == str(tmp_path)
    for gone in ("OLDPWD", "PYTEST_CURRENT_TEST", "VIRTUAL_ENV", "PYTHONPATH", "CLAUDE_CODE_SESSION_ID"):
        assert gone not in env
    assert env["PATH"] == "/usr/bin" and env["ANTHROPIC_API_KEY"] == "k" and "SystemRoot" in env
    assert env["CLAUDE_CODE_DISABLE_CLAUDE_MDS"] == "1"


def test_the_real_child_env_points_nowhere_into_the_repository():
    from bench.runner import child_env
    repo = REPO_ROOT.resolve().as_posix().lower()
    env = child_env(Path(tempfile.gettempdir()))
    for k, v in env.items():
        assert repo not in v.replace("\\", "/").lower(), k


def test_run_arm_refuses_a_plugin_root_outside_temp_or_holding_bench(tmp_path, monkeypatch):
    from bench.runner import run_arm
    # The repository itself may be cloned under the real temp dir, so move that.
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    with pytest.raises(ValueError, match="not under"):
        run_arm(tmp_path, "hi", turns=1, plugin_root=REPO_ROOT)
    plugin = tmp_path / "p"
    (plugin / "bench").mkdir(parents=True)
    with pytest.raises(ValueError, match="bench"):
        run_arm(tmp_path, "hi", turns=1, plugin_root=plugin)

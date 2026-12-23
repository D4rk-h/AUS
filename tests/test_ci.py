"""The build docs/reference.md calls a build gate.

Before this existed, `.github/` did not, nothing ran `scripts/run-tests`
automatically, and spec §11.2 and §11.6 both said "fails the build" with no
build to fail -- which is the enforcement model C3 says does not work.
"""

import yaml

from conftest import REPO_ROOT

WORKFLOW = REPO_ROOT / ".github" / "workflows" / "tests.yml"


def _workflow():
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def test_the_workflow_exists_and_is_valid_yaml():
    assert WORKFLOW.is_file(), "no CI workflow: the build gate is a claim, not a build"
    assert isinstance(_workflow(), dict)


def test_it_triggers_on_push_and_pull_request():
    # PyYAML reads an unquoted `on:` key as the boolean True (the YAML 1.1 rule).
    doc = _workflow()
    triggers = doc.get("on", doc.get(True))
    assert set(triggers) == {"push", "pull_request"}


def test_the_job_has_a_timeout_so_a_hang_fails_rather_than_stalls():
    """Nothing in the suite configures a per-test timeout, so this is the net."""
    (job,) = _workflow()["jobs"].values()
    assert 0 < job["timeout-minutes"] <= 30


def test_it_runs_the_whole_suite_through_one_script():
    (job,) = _workflow()["jobs"].values()
    steps = job["steps"]
    uses = [s.get("uses", "").split("@")[0] for s in steps]
    runs = [s.get("run", "") for s in steps]
    assert "actions/checkout" in uses
    assert "actions/setup-python" in uses
    setup = next(s for s in steps if s.get("uses", "").startswith("actions/setup-python"))
    assert str(setup["with"]["python-version"]) == "3.12"
    assert "pip install -r requirements-dev.txt" in runs
    # The one entry point, so CI cannot drift away from what a developer runs.
    assert "bash scripts/run-tests" in runs


def test_the_readme_claim_of_a_build_gate_points_at_a_real_build():
    t = (REPO_ROOT / "docs" / "reference.md").read_text(encoding="utf-8")
    assert "build gate" in t
    assert ".github/workflows/tests.yml" in t, "the reference claims a gate without naming the build"


def test_ci_checks_out_the_full_history():
    """The benchmark's ordering guards read git history and fail on a shallow clone."""
    (job,) = _workflow()["jobs"].values()
    checkout = next(s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout"))
    assert checkout["with"]["fetch-depth"] == 0

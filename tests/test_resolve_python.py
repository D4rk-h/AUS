"""hooks/resolve-python picks an interpreter by path and never executes a candidate (R30)."""

import shutil
import subprocess

import pytest

from conftest import REPO_ROOT

BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(not BASH, reason="bash not available")
RESOLVER = (REPO_ROOT / "hooks" / "resolve-python").as_posix()


def resolve(search: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [BASH, "-c", f'. "{RESOLVER}"; aus_resolve_python "$1"', "x", search],
        capture_output=True, text=True,
    )


def posix(path) -> str:
    """MSYS form (/c/...): a drive colon would be split by the ':' PATH separator."""
    p = path.as_posix()
    return f"/{p[0].lower()}{p[2:]}" if len(p) > 2 and p[1] == ":" else p


def fake_python(directory, *names):
    directory.mkdir(parents=True, exist_ok=True)
    for n in names:
        f = directory / n
        f.write_text("#!/bin/sh\ntouch \"$0.was-run\"\n", encoding="utf-8")
        f.chmod(0o755)
    return posix(directory)


@pytest.mark.parametrize("alias", [
    "AppData/Local/Microsoft/WindowsApps",
    "appdata/local/microsoft/windowsapps",
    "System32",
])
def test_store_alias_and_wsl_directories_are_rejected(tmp_path, alias):
    d = fake_python(tmp_path / alias, "python.exe", "python3.exe", "python3", "python")
    r = resolve(d)
    assert r.returncode == 1 and r.stdout == ""


def test_alias_directory_is_skipped_in_favour_of_a_real_one(tmp_path):
    alias = fake_python(tmp_path / "Microsoft" / "WindowsApps", "python.exe", "python3", "python")
    real = fake_python(tmp_path / "real", "python.exe", "python3", "python")
    r = resolve(f"{alias}:{real}")
    assert r.returncode == 0 and r.stdout.strip().startswith(real)


def test_resolver_never_executes_a_candidate(tmp_path):
    d = fake_python(tmp_path / "bin", "python.exe", "python3", "python")
    r = resolve(d)
    assert r.returncode == 0
    assert not list((tmp_path / "bin").glob("*.was-run"))


def test_no_interpreter_returns_failure(tmp_path):
    (tmp_path / "empty").mkdir()
    assert resolve(posix(tmp_path / "empty")).returncode == 1

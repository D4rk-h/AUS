"""hooks/resolve-python picks an interpreter by path and never executes a candidate (R30)."""

import re
import shutil
import subprocess

import pytest

from conftest import REPO_ROOT

BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(not BASH, reason="bash not available")
RESOLVER = (REPO_ROOT / "hooks" / "resolve-python").as_posix()

# Which interpreter names can resolve HERE. The resolver tries platform-ordered
# names: the .exe ones only under a Windows bash, because they mean nothing on
# Linux. So the names a case may rely on depend on the platform, and a case that
# hardcodes all four passes on Windows and cannot pass on Linux -- which is how
# this file shipped red on the first CI run.
#
# Derived from the bash OSTYPE and the family list below, NOT from the
# resolver's own `case`: reading its name list back would make every assertion
# here self-fulfilling. Dropping a name the current platform should try still
# fails test_either_name_alone_is_enough.
_WINDOWS_FAMILIES = ("msys", "cygwin", "win32")
BASH_OSTYPE = subprocess.run(
    [BASH, "-c", 'printf %s "$OSTYPE"'], capture_output=True, text=True,
).stdout.strip() if BASH else ""
WINDOWS_BASH = BASH_OSTYPE.startswith(_WINDOWS_FAMILIES)
EXE_NAMES = ("python.exe", "python3.exe")
POSIX_NAMES = ("python3", "python")
NAMES_TRIED = (EXE_NAMES + POSIX_NAMES) if WINDOWS_BASH else POSIX_NAMES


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
    d = fake_python(tmp_path / alias, *NAMES_TRIED)
    r = resolve(d)
    assert r.returncode == 1 and r.stdout == ""


def test_alias_directory_is_skipped_in_favour_of_a_real_one(tmp_path):
    alias = fake_python(tmp_path / "Microsoft" / "WindowsApps", *NAMES_TRIED)
    real = fake_python(tmp_path / "real", *NAMES_TRIED)
    r = resolve(f"{alias}:{real}")
    assert r.returncode == 0 and r.stdout.strip().startswith(real)


def test_resolver_never_executes_a_candidate(tmp_path):
    d = fake_python(tmp_path / "bin", *NAMES_TRIED)
    r = resolve(d)
    assert r.returncode == 0
    assert not list((tmp_path / "bin").glob("*.was-run"))


def test_no_interpreter_returns_failure(tmp_path):
    (tmp_path / "empty").mkdir()
    assert resolve(posix(tmp_path / "empty")).returncode == 1


@pytest.mark.parametrize("only", NAMES_TRIED)
def test_either_name_alone_is_enough(tmp_path, only):
    """A stock Debian or Ubuntu runner has python3 and no python (finding :643).

    scripts/run-tests and tests/test_session_start.sh both go through this
    resolver instead of naming an interpreter, so the suite runs on a host that
    has only one of the names its platform tries. Parametrised over exactly
    those names, so python3 and python are required everywhere and the .exe
    names are required where they are looked for.
    """
    d = fake_python(tmp_path / only, only)
    r = resolve(d)
    assert r.returncode == 0, f"{only} alone did not resolve on OSTYPE={BASH_OSTYPE!r}"
    assert r.stdout.strip().endswith(only)


def _bare_name_stats_as_exe(tmp_path):
    """True where `[ -f foo ]` succeeds for a file called foo.exe.

    Cygwin and MSYS do this, which is the whole reason the resolver has .exe
    names at all -- but it also means the negative half of the test below cannot
    be observed on such a host, even with OSTYPE forced to a POSIX value.
    """
    d = tmp_path / "exeprobe"
    fake_python(d, "python3.exe")
    return subprocess.run([BASH, "-c", f'[ -f "{posix(d)}/python3" ]']).returncode == 0


def test_exe_names_are_tried_only_where_they_mean_something(tmp_path):
    """Pins the platform split itself, from both sides.

    A directory holding nothing but python.exe and python3.exe must resolve
    under a Windows bash, and must NOT resolve on a host that does not use .exe
    names: there they are ordinary files with a misleading name, and picking one
    would be a bug rather than a convenience.
    """
    d = fake_python(tmp_path / "exeonly", *EXE_NAMES)
    if WINDOWS_BASH:
        assert resolve(d).returncode == 0, ".exe names must resolve under a Windows bash"
    elif _bare_name_stats_as_exe(tmp_path):
        pytest.skip(f"OSTYPE={BASH_OSTYPE!r} but this filesystem stats a bare name as "
                    "its .exe, so the negative half is not observable here")
    else:
        assert resolve(d).returncode == 1, "a .exe was picked where .exe names are meaningless"
    # And the POSIX names resolve on every platform, Windows included.
    assert resolve(fake_python(tmp_path / "posixonly", *POSIX_NAMES)).returncode == 0


def test_the_suite_entry_points_do_not_hardcode_an_interpreter():
    for rel in ("scripts/run-tests", "tests/test_session_start.sh"):
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert "aus_resolve_python" in text, rel
        for line in text.splitlines():
            bare = line.strip()
            if bare.startswith("#"):
                continue
            # An invocation: the name followed by a flag, -c, -m or a `-` script.
            assert not re.search(r"(?<![-\w\"])python3?(?:\.exe)? -", bare), f"{rel}: {bare}"

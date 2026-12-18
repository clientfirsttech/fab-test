"""find_executable: PATH's absolute folders only, never the current folder (decision 4: no project file runs).

    pytest tests/test_executables.py
"""

import os
import subprocess
import sys
import time

import pytest

from fab_test.scripts._executables import find_executable, run_bounded

pytestmark = pytest.mark.fab_test

WINDOWS = sys.platform == "win32"
NAME = "fab-test-probe"


def _program(folder, name=NAME):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (f"{name}.cmd" if WINDOWS else name)
    path.write_text("@echo off\n" if WINDOWS else "#!/bin/sh\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def _environ(*folders):
    return {"PATH": os.pathsep.join(str(folder) for folder in folders), "PATHEXT": ".EXE;.CMD"}


def test_given_a_program_on_path_should_return_its_absolute_path(tmp_path):
    real = _program(tmp_path / "bin")

    assert os.path.normcase(find_executable(NAME, _environ(tmp_path / "bin"))) == os.path.normcase(real)


def test_given_a_planted_copy_in_the_current_folder_should_still_find_the_one_on_path(tmp_path, monkeypatch):
    real = _program(tmp_path / "bin")
    _program(tmp_path / "checkout")
    monkeypatch.chdir(tmp_path / "checkout")

    assert os.path.normcase(find_executable(NAME, _environ(tmp_path / "bin"))) == os.path.normcase(real)


@pytest.mark.parametrize("entry", [".", "", "checkout"])
def test_given_a_relative_path_entry_should_skip_it(tmp_path, monkeypatch, entry):
    _program(tmp_path / "checkout")
    monkeypatch.chdir(tmp_path if entry == "checkout" else tmp_path / "checkout")

    assert find_executable(NAME, {"PATH": entry, "PATHEXT": ".CMD"}) is None


def test_given_no_program_should_return_none(tmp_path):
    assert find_executable(NAME, _environ(tmp_path)) is None


def test_given_windows_should_try_each_pathext_extension_in_order(tmp_path):
    (tmp_path / f"{NAME}.CMD").write_text("", encoding="utf-8")
    (tmp_path / f"{NAME}.EXE").write_text("", encoding="utf-8")

    found = find_executable(NAME, {"PATH": str(tmp_path), "PATHEXT": ".EXE;.CMD"}, windows=True)

    assert found == str(tmp_path / f"{NAME}.EXE")


def test_given_a_name_with_its_extension_should_not_add_another(tmp_path):
    (tmp_path / "npm.cmd").write_text("", encoding="utf-8")

    assert find_executable("npm.cmd", {"PATH": str(tmp_path), "PATHEXT": ".CMD"}, windows=True) == str(
        tmp_path / "npm.cmd")


GRANDCHILD = """
import subprocess, sys, time
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])  # inherits stdout, as npm's node does
print("started", flush=True)
time.sleep(60)
"""


def test_given_a_timeout_should_stop_the_whole_tree_and_return_promptly(tmp_path):
    """npm.cmd starts node, which keeps the output pipe open after cmd.exe is killed; Python's own run() then waits
    on that pipe with no limit on Windows."""
    script = tmp_path / "tree.py"
    script.write_text(GRANDCHILD, encoding="utf-8")
    started = time.monotonic()

    with pytest.raises(subprocess.TimeoutExpired) as caught:
        run_bounded([sys.executable, str(script)], timeout=2)

    assert time.monotonic() - started < 20
    assert caught.value.timeout == 2


def test_given_a_program_that_finishes_should_return_its_output_and_code(tmp_path):
    done = run_bounded([sys.executable, "-c", "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)"],
                       timeout=30)

    assert (done.returncode, done.stdout.strip(), done.stderr.strip()) == (3, "out", "err")


def test_given_input_should_send_it_on_stdin(tmp_path):
    done = run_bounded([sys.executable, "-c", "import sys; print(sys.stdin.read().upper())"], timeout=30,
                       input="hello")

    assert done.stdout.strip() == "HELLO"

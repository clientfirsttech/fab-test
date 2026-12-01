"""Skips fail in CI (Test Quality epic, decision 4).

A live test that skips because its tool is missing passes in CI while
checking nothing: the slicer contract rules could go unverified for months
with the run green. Under `FAB_TEST_REQUIRE_TOOLS=1` (set by `live-ci.yml`,
whose runners install every tool) a skip fails, unless its reason is a
limit of the runner itself on `ALLOWED_SKIPS`. On a laptop nothing changes.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from ._skip_policy import REQUIRE_TOOLS, allowed

pytestmark = pytest.mark.fab_test

_ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("reason, expected", [
    ("Tabular Editor runs on Windows only", True),
    ("PBIR Inspector unavailable: runs on Windows only? no: not found", False),  # only at the end
    ("PBIR Inspector unavailable: not found", False),
    ("Pinned promptfoo is required", False),
    ("opt-in: set FAB_TEST_LIVE_WORKSPACE and a service principal", False),
])
def test_given_a_skip_reason_should_allow_only_a_limit_of_the_runner(reason, expected):
    assert allowed(reason) is expected


_SAMPLE = '''
import sys
import pytest

def test_tool_missing():
    pytest.skip("PBIR Inspector unavailable: not found")

@pytest.mark.skipif(True, reason="Tabular Editor runs on Windows only")
def test_platform():
    pass

@pytest.mark.xfail(reason="known")
def test_expected_failure():
    assert False

def test_passes():
    assert 1 + 1 == 2
'''


def _run_sample(tmp_path: Path, require: bool) -> subprocess.CompletedProcess:
    sample = tmp_path / "test_sample.py"
    sample.write_text(_SAMPLE, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != REQUIRE_TOOLS}
    if require:
        env[REQUIRE_TOOLS] = "1"
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rfs", "-p", "no:cacheprovider", "-p", "tests._skip_policy",
         "--rootdir", str(tmp_path), "-c", os.devnull, str(sample)],
        cwd=_ROOT, capture_output=True, text=True, env=env, check=False,
    )


def test_given_require_tools_should_fail_a_tool_skip_and_keep_a_platform_skip(tmp_path):
    proc = _run_sample(tmp_path, require=True)

    assert proc.returncode == 1, proc.stdout
    assert "1 failed, 1 passed, 1 skipped, 1 xfailed" in proc.stdout, proc.stdout
    assert "FAILED" in proc.stdout and "test_tool_missing" in proc.stdout
    assert f"{REQUIRE_TOOLS}=1" in proc.stdout


def test_given_a_module_skipped_whole_should_fail_too(tmp_path):
    sample = tmp_path / "test_module_skip.py"
    sample.write_text("import pytest\npytest.importorskip('no_such_module_here')\n\ndef test_a():\n    pass\n",
                      encoding="utf-8")
    env = {**os.environ, REQUIRE_TOOLS: "1"}

    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rfEs", "-p", "no:cacheprovider", "-p", "tests._skip_policy",
         "--rootdir", str(tmp_path), "-c", os.devnull, str(sample)],
        cwd=_ROOT, capture_output=True, text=True, env=env, check=False,
    )

    assert proc.returncode != 0, proc.stdout
    assert "no_such_module_here" in proc.stdout and "not a limit of this runner" in proc.stdout, proc.stdout


def test_given_no_require_tools_should_skip_as_before(tmp_path):
    proc = _run_sample(tmp_path, require=False)

    assert proc.returncode == 0, proc.stdout
    assert "1 passed, 2 skipped, 1 xfailed" in proc.stdout, proc.stdout

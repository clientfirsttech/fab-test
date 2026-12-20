"""What a person sees when the run's cloud is mistyped, or is one fab-test only knows from documentation.

Through the installed console script, because the first defect here was a traceback at exit 1 that no
function-level test saw (Cloud Endpoints epic).
"""

from __future__ import annotations

import os
import subprocess

import pytest

from fab_test.scripts import _clouds

GUID = "00000000-0000-0000-0000-000000000000"


def _fab_test(*args: str, cloud: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k not in ("PLAYWRIGHT_CLOUD", "FABRIC_WORKSPACE_ID", "CI",
                                                            "GITHUB_ACTIONS", "TF_BUILD")}
    env.update(FABRIC_CLOUD=cloud, FABRIC_TENANT_ID="t", FABRIC_CLIENT_ID="c", FABRIC_CLIENT_SECRET="s")
    return subprocess.run(["fab-test", *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=False, env=env, timeout=120)


@pytest.mark.fab_test
@pytest.mark.parametrize("args", [("bpa", "--workspace", GUID), ("playwright", "--workspace", GUID)])
def test_given_a_mistyped_cloud_should_exit_2_naming_the_variable_and_the_choices(args: tuple[str, ...]) -> None:
    result = _fab_test(*args, cloud="usgovv")
    assert result.returncode == 2, result.stderr
    assert "Traceback" not in result.stderr
    assert "unknown cloud 'usgovv'" in result.stderr
    assert "accepted: public, usgov, usgovhigh, usgovdod, china" in result.stderr
    assert "FABRIC_CLOUD" in result.stderr


@pytest.mark.fab_test
def test_given_a_mistyped_cloud_doctor_should_say_so_without_failing() -> None:
    result = _fab_test("doctor", cloud="usgovv")
    assert result.returncode == _fab_test("doctor", cloud="public").returncode, result.stderr
    assert "Traceback" not in result.stderr
    assert "unknown cloud 'usgovv'" in result.stdout


@pytest.mark.fab_test
def test_given_a_government_cloud_doctor_should_say_what_is_known_and_what_is_missing() -> None:
    out = _fab_test("doctor", cloud="usgov").stdout
    assert "cloud: usgov" in out
    assert "not yet confirmed against a live tenant" in out
    assert "no Fabric REST API" in out


@pytest.mark.fab_test
def test_given_the_public_cloud_doctor_should_add_no_cloud_clause() -> None:
    assert "cloud:" not in _fab_test("doctor", cloud="public").stdout


@pytest.mark.parametrize("cloud, expect, absent", [
    ("public", "", None),
    ("usgovhigh", "cloud: usgovhigh; hosts from Microsoft's documentation, not yet confirmed against a live tenant",
     "no Fabric"),
    ("usgov", "no Fabric REST API", None),
])
def test_given_a_cloud_the_note_should_name_only_what_is_true_of_it(
        cloud: str, expect: str, absent: str | None) -> None:
    note = _clouds.cloud_note({"FABRIC_CLOUD": cloud})
    assert expect in note
    if absent:
        assert absent not in note

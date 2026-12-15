"""The `fab-test skill` contract (CLI conventions C6.1.1, C1.2, C4), through the console script.

Twin of the skill contract tests in pql-test and pql-lint: the same forms, the
hidden `skills` alias, and exit 2 for an unknown NAME or HARNESS. Runs the
installed `fab-test` in an empty directory, so the packaged skill is the one
listed and installed.
"""

from __future__ import annotations

import json
import os
import subprocess

import pytest

from fab_test import __version__

pytestmark = pytest.mark.fab_test


def _fab_test(cwd, *args: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_WORKSPACE", "CI", "GITHUB_ACTIONS", "TF_BUILD")}
    return subprocess.run(
        ["fab-test", *args], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", check=False
    )


def _show_states(cwd) -> dict[str, str]:
    result = _fab_test(cwd, "skill", "--show", "--format", "json")
    assert result.returncode == 0, result.stderr
    return {row["harness"]: row["state"] for row in json.loads(result.stdout)["harnesses"]}


def test_given_the_shared_forms_should_behave_as_c6_1_1_says(tmp_path):
    listed = _fab_test(tmp_path, "skill", "--format", "json")
    assert listed.returncode == 0, listed.stderr
    names = [row["name"] for row in json.loads(listed.stdout)["skills"]]
    assert names[0] == "fab-test" and "flags" in names

    assert _fab_test(tmp_path, "skill", "--list").stdout.splitlines() == names
    assert _fab_test(tmp_path, "skill", "flags").stdout.startswith("# Flags")

    installed = _fab_test(tmp_path, "skill", "--install", "copilot", "--format", "json")
    assert installed.returncode == 0, installed.stderr
    assert {row["harness"] for row in json.loads(installed.stdout)["files"]} == {"agents"}
    assert _fab_test(tmp_path, "skill", "--install", "claude").returncode == 0
    assert _show_states(tmp_path) == {"claude": "current", "agents": "current"}

    one = _fab_test(tmp_path, "skill", "--uninstall", "--install", "claude")
    assert one.returncode == 0, one.stderr
    assert _show_states(tmp_path) == {"claude": "not-installed", "agents": "current"}

    every = _fab_test(tmp_path, "skill", "--uninstall", "--format", "json")
    assert every.returncode == 0, every.stderr
    assert json.loads(every.stdout)["version"] == __version__
    assert _show_states(tmp_path) == {"claude": "not-installed", "agents": "not-installed"}


def test_given_the_skills_alias_should_run_skill_and_stay_out_of_help(tmp_path):
    assert _fab_test(tmp_path, "skills", "--list").stdout == _fab_test(tmp_path, "skill", "--list").stdout

    help_text = _fab_test(tmp_path, "--help").stdout
    assert "    skill " in help_text
    assert "skills" not in help_text
    unknown = _fab_test(tmp_path, "skil")
    assert unknown.returncode == 2
    assert "did you mean 'fab-test skill'?" in unknown.stderr
    assert "skills" not in unknown.stderr


@pytest.mark.parametrize(
    ("args", "reason"),
    [
        (("skill", "nope"), "unknown skill 'nope' -- available: fab-test,"),
        (("skill", "--install", "vscode"), "unknown harness 'vscode' -- choose from claude, agents"),
    ],
)
def test_given_an_unknown_name_or_harness_should_exit_2_listing_the_valid_ones(tmp_path, args, reason):
    result = _fab_test(tmp_path, *args)

    assert result.returncode == 2
    assert reason in result.stdout + result.stderr

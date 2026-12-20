"""`fab-test doctor --analyzer fabric-app` (epic: Node helper and gitleaks toolchain).

Doctor reports each part fabric-app's checks need, one line each, and never
installs or downloads anything. The pure-Python rules always run, so a
missing part is a warning, never an error.

    pytest tests/test_fabric_app_doctor.py
"""

import json
import os
import shutil
import subprocess

import pytest

from fab_test.scripts._fabric_app_doctor import fabric_app_readiness
from fab_test.scripts._fabric_app_gitleaks import gitleaks_config, gitleaks_path, platform_key
from fab_test.scripts._fabric_app_helper import toolchain_dir

pytestmark = [pytest.mark.fabric_app]

NO_NODE = shutil.which("node") is None


def _parts(row):
    return [(detail["part"], detail["status"]) for detail in row["details"]]


def test_given_nothing_installed_should_warn_for_node_and_npm_and_install_the_rest_on_first_run(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))

    row = fabric_app_readiness(tmp_path)

    assert _parts(row) == [("Node.js", "warning"), ("npm", "warning"), ("Node helper", "info"), ("gitleaks", "info")]
    assert row["ready"] is True
    assert row["status"] == "warning"
    assert row["remediation"] == "Install Node.js 20 or later from https://nodejs.org; it includes npm."
    assert list(tmp_path.iterdir()) == []  # doctor installs nothing


@pytest.mark.skipif(NO_NODE, reason="Node.js isn't installed")
def test_given_everything_in_place_should_be_ready(tmp_path):
    helper = toolchain_dir(tmp_path)
    helper.mkdir(parents=True)
    (helper / ".fab-test-complete").write_text("", encoding="utf-8")
    gitleaks = gitleaks_path(tmp_path / "fabric-app-toolchain", gitleaks_config(), platform_key())
    gitleaks.parent.mkdir(parents=True)
    gitleaks.write_bytes(b"binary")

    row = fabric_app_readiness(tmp_path)

    assert _parts(row) == [("Node.js", "ready"), ("npm", "ready"), ("Node helper", "ready"), ("gitleaks", "ready")]
    assert row["status"] == "ready"
    assert row["remediation"] is None
    assert row["details"][3]["text"] == f"gitleaks 8.30.1 at {gitleaks}"


def test_given_a_first_run_still_to_come_should_say_what_it_will_fetch(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))

    texts = {detail["part"]: detail["text"] for detail in fabric_app_readiness(tmp_path)["details"]}

    assert texts["Node helper"] == ("not installed yet: the first fabric-app run installs it with npm ci from the npm "
                                    "registry")
    assert texts["gitleaks"] == ("8.30.1 not downloaded yet: the first fabric-app run downloads it from github.com "
                                 "and checks its sha256")


@pytest.mark.fab_test
def test_doctor_reports_each_part_and_never_downloads(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("FAB_TEST_ENABLE_", "GITHUB_"))}
    env.update(FAB_TEST_ENABLE_FABRIC_APP="1", CI="0")

    run = subprocess.run([shutil.which("fab-test"), "doctor", "--analyzer", "fabric-app", "--format", "json"],
                         cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", env=env, check=False,
                         timeout=120)

    row = json.loads(run.stdout)["analyzers"][0]
    assert run.returncode == 0, run.stderr
    assert row["analyzer"] == "fabric_app"
    assert [detail["part"] for detail in row["details"]] == ["Node.js", "npm", "Node helper", "gitleaks"]
    assert not (tmp_path / ".fab-test-tools").exists()

"""fabric-app under `all --workspace`: one APP.unapplied finding, never a silent local run.

fabric-app reads a project's files, so it can't check a deployed app until the Fabric App Service Mode epic.
`fabric-app --workspace` exits 2 (test_fabric_app_command.py); `all --workspace` must still run every other
analyzer, so fabric-app reports what it couldn't check instead (Analyzer registration requirement): a warning
locally, an error with CI set. These call `_run_analyzer`, the path `all` takes for each analyzer, because
resolving a real workspace needs Fabric; tests/test_fabric_app_live.py covers the CLI.
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import pytest

from fab_test.scripts import fab_test_execution
from fab_test.scripts._mode import ResolvedMode
from fab_test.scripts._run_manifest import RunManifest

pytestmark = [pytest.mark.fabric_app, pytest.mark.fab_test]

_WORKSPACE = "fab-test-working-area"
_FIXTURE = Path(__file__).resolve().parents[1] / "fabric-artifacts" / "rayfin-todo-app"


@pytest.fixture
def local_ci(monkeypatch):
    """Not in CI, with the analyzer's flag on (it is off until its epic releases)."""
    for name in ("CI", "GITHUB_ACTIONS", "TF_BUILD"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FAB_TEST_ENABLE_FABRIC_APP", "1")


def _args(artifact_dir: Path, *, checks=("rules", "secrets"), dry_run=False, output_format="text"):
    return argparse.Namespace(
        analyzer="all", mode="service", resolved_mode=ResolvedMode("service", _WORKSPACE, "flag"),
        artifact_dir=str(artifact_dir), fabric_app_checks=checks, dry_run=dry_run, output_format=output_format,
        quiet=False, verbose=False, debug=False, report=False, open_report=False,
    )


def _project_dir(tmp_path: Path) -> Path:
    """A folder holding a real Rayfin project, which a local run would analyze."""
    source = tmp_path / "source"
    shutil.copytree(_FIXTURE, source / _FIXTURE.name, ignore=shutil.ignore_patterns("node_modules"))
    return source


def _envelopes(output: Path) -> dict[str, dict]:
    return {path.parent.name: json.loads(path.read_text(encoding="utf-8-sig"))
            for path in (output / "fabric_app").glob("*/envelope.json")}


def test_given_all_workspace_should_report_one_unapplied_warning_and_no_local_project(tmp_path, local_ci):
    output = tmp_path / "out"

    code = fab_test_execution._run_analyzer("fabric_app", _args(_project_dir(tmp_path)), output)

    envelopes = _envelopes(output)
    assert list(envelopes) == [_WORKSPACE], "a local project was analyzed under --workspace"
    envelope = envelopes[_WORKSPACE]
    assert envelope["status"] == "warning"
    assert [(f["rule"], f["severity"], f["object"]) for f in envelope["findings"]] == [
        ("APP.unapplied", "warning", _WORKSPACE)]
    message = envelope["findings"][0]["message"]
    assert "rules and secrets" in message
    assert "deployed app" in message
    assert "fab-test fabric-app" in message, "the message should say what to run instead"
    assert envelope["checks"] == ["rules", "secrets"]
    assert code == 0


@pytest.mark.parametrize("variable", ["CI", "GITHUB_ACTIONS", "TF_BUILD"])
def test_given_ci_should_make_it_an_error_and_exit_1(tmp_path, local_ci, monkeypatch, variable):
    monkeypatch.setenv(variable, "true")
    output = tmp_path / "out"

    code = fab_test_execution._run_analyzer("fabric_app", _args(_project_dir(tmp_path)), output)

    envelope = _envelopes(output)[_WORKSPACE]
    assert envelope["status"] == "failed"
    assert envelope["findings"][0]["severity"] == "error"
    assert code == 1


def test_given_only_some_checks_selected_should_name_only_those(tmp_path, local_ci):
    output = tmp_path / "out"

    fab_test_execution._run_analyzer("fabric_app", _args(tmp_path, checks=("secrets",)), output)

    finding = _envelopes(output)[_WORKSPACE]["findings"][0]
    assert finding["message"].startswith("the secrets check wasn't applied")
    assert "rules" not in finding["message"].split(":")[0]


def test_given_a_run_manifest_should_record_the_workspace_outcome(tmp_path, local_ci):
    output = tmp_path / "out"
    manifest = RunManifest("test", ["fab-test", "all", "--workspace", _WORKSPACE])

    fab_test_execution._run_analyzer("fabric_app", _args(tmp_path), output, manifest)

    (entry,) = [row for row in manifest.artifacts if row["analyzer"] == "fabric_app"]
    assert (entry["artifact"], entry["status"], entry["errors"], entry["warnings"]) == (_WORKSPACE, "warning", 0, 1)
    assert Path(entry["envelope_path"]) == output / "fabric_app" / _WORKSPACE / "envelope.json"


def test_given_a_workspace_name_with_a_separator_should_stay_inside_the_output_folder(tmp_path, local_ci):
    output = tmp_path / "out"
    args = _args(tmp_path)
    args.resolved_mode = ResolvedMode("service", "../Sales/Team", "flag")

    fab_test_execution._run_analyzer("fabric_app", args, output)

    (written,) = (output / "fabric_app").glob("*/envelope.json")
    assert written.parent.parent == output / "fabric_app"
    assert json.loads(written.read_text(encoding="utf-8-sig"))["findings"][0]["object"] == "../Sales/Team"


def test_given_a_dry_run_should_say_so_and_write_nothing(tmp_path, local_ci, capsys):
    output = tmp_path / "out"

    code = fab_test_execution._run_analyzer("fabric_app", _args(_project_dir(tmp_path), dry_run=True), output)

    assert code == 0
    assert not (output / "fabric_app").exists()
    said = capsys.readouterr()
    assert "APP.unapplied" in said.out + said.err
    assert "rayfin-todo-app" not in said.out + said.err


def test_given_a_local_run_should_still_plan_the_projects(tmp_path, local_ci, capsys):
    """The change is service-only: a local `all` still discovers the projects (control for the dry run above)."""
    args = _args(_project_dir(tmp_path), dry_run=True)
    args.mode, args.resolved_mode = "local", ResolvedMode("local", None, "default", str(tmp_path / "source"))

    code = fab_test_execution._run_analyzer("fabric_app", args, tmp_path / "out")

    said = capsys.readouterr()
    assert code == 0
    assert "rayfin-todo-app" in said.out + said.err
    assert "APP.unapplied" not in said.out + said.err


def test_given_report_should_write_one_showing_the_finding(tmp_path, local_ci):
    output = tmp_path / "out"
    args = _args(tmp_path)
    args.report = True

    fab_test_execution._run_analyzer("fabric_app", args, output)

    envelope = _envelopes(output)[_WORKSPACE]
    report = Path(envelope["native_html_output_path"])
    assert report == output / "fabric_app" / _WORKSPACE / "report.html"
    assert "APP.unapplied" in report.read_text(encoding="utf-8")

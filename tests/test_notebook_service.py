"""`fab-test notebook` against a workspace (Notebook Hygiene epic, Service mode).

A deployed notebook is exported with getDefinition as Fabric Git source, into the
``<name>.Notebook`` folder a local run reads, so every check and overlay applies
the same way and the result pairs with the local item by display name. A fake
REST client hands the export seam the bytes of a committed fixture, which is
itself Fabric's export; ``tests/test_analyzers_live.py`` compares against the
real workspace.

    pytest tests/test_notebook_service.py
"""

import argparse
import base64
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from fab_test.scripts import _service_export as svc
from fab_test.scripts._command_builders import build_notebook_command
from fab_test.scripts._notebook_catalog import load_catalog
from fab_test.scripts._notebook_lint import analyze
from fab_test.scripts._notebook_source import load_notebook
from fab_test.scripts._target import parse_target
from fab_test.scripts.fab_test_registry import unsupported_scope_error
from fab_test.scripts.invoke_notebook import run_notebook

pytestmark = pytest.mark.notebook

_FIXTURES = Path(__file__).resolve().parent.parent / "fabric-artifacts" / "notebook"
_CI_VARIABLES = ("CI", "GITHUB_ACTIONS", "TF_BUILD")


class FakeRest:
    """Fabric's getDefinition for one deployed notebook: the committed export of ``fixture``."""

    def __init__(self, fixture: str) -> None:
        self.folder = _FIXTURES / f"{fixture}.Notebook"
        self.formats: list[str] = []

    def get_item_definition(self, workspace_id, item_id, *, definition_format=""):
        self.formats.append(definition_format)
        return [{"path": path.name, "payload": base64.b64encode(path.read_bytes()).decode()}
                for path in sorted(self.folder.iterdir())]


def _rules(notebook_path):
    return sorted((f.rule, f.cell, f.line) for f in analyze(load_notebook(notebook_path), load_catalog()).findings)


@pytest.mark.parametrize("target", ["Dev.Workspace/NB-06.Notebook", "local/NB-06"], ids=["workspace", "local-name"])
def test_given_a_workspace_or_local_name_target_should_be_in_notebooks_scope(target):
    assert unsupported_scope_error("notebook", parse_target(target, default_type="Notebook")) is None


@pytest.mark.parametrize("fixture", ["NB-10-Pass", "NB-07-Pass", "SPK-04"])
def test_given_a_deployed_notebook_should_export_git_source_and_find_what_the_local_run_finds(tmp_path, fixture):
    rest = FakeRest(fixture)
    args = argparse.Namespace(quiet=True, output_format="text")

    exported = svc._export_item(rest, {"id": "0123456789ab", "displayName": fixture}, "notebook", args, tmp_path, "ws")

    assert rest.formats == ["fabricGitSource"]
    assert exported.name == f"{fixture}.Notebook"
    assert _rules(exported) == _rules(rest.folder)


@pytest.mark.parametrize(("mode", "marked"), [("service", True), ("local", False)])
def test_given_a_service_run_should_tell_the_analyzer_its_input_is_an_export(tmp_path, mode, marked):
    args = argparse.Namespace(mode=mode, analyzer="notebook", file_config={})

    command = build_notebook_command(tmp_path / "NB-06.Notebook", args, tmp_path)

    assert ("--service-export" in command) is marked


def _unreadable(tmp_path):
    folder = tmp_path / "Broken.Notebook"
    folder.mkdir()
    (folder / "notebook-content.py").write_text("print('no cell marker')\n", encoding="utf-8")
    return folder


def _run(tmp_path, monkeypatch, *, service_export, ci):
    for name in _CI_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    if ci:
        monkeypatch.setenv("CI", "true")
    output = tmp_path / "out" / "envelope.json"
    args = argparse.Namespace(artifact_path=str(_unreadable(tmp_path)), rules_path="", output_path=str(output),
                              service_export=service_export)
    code = run_notebook(args)
    return code, json.loads(output.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("service_export", "ci", "severity", "status", "code"),
    [(True, False, "warning", "warning", 0), (True, True, "error", "error", 1), (False, False, "error", "error", 1)],
    ids=["export-locally", "export-under-ci", "local-file"],
)
def test_given_a_notebook_the_checker_cannot_read_should_report_it_never_pass(
    tmp_path, monkeypatch, service_export, ci, severity, status, code
):
    """An export Fabric shaped is a warning on a person's machine and an error under CI; a local file is
    the author's to fix, so it stays an error."""
    exit_code, envelope = _run(tmp_path, monkeypatch, service_export=service_export, ci=ci)

    [finding] = envelope["findings"]
    assert (finding["rule"], finding["severity"], envelope["status"], exit_code) == ("PARSE", severity, status, code)
    assert "unexpected content before the first cell" in finding["message"]


def test_given_an_unreadable_rules_file_in_a_service_run_should_stay_an_error(tmp_path, monkeypatch):
    monkeypatch.delenv("CI", raising=False)
    rules = tmp_path / "notebook-rules.json"
    rules.write_text("not json", encoding="utf-8")
    output = tmp_path / "out" / "envelope.json"
    args = argparse.Namespace(artifact_path=str(_FIXTURES / "NB-06.Notebook"), rules_path=str(rules),
                              output_path=str(output), service_export=True)

    assert run_notebook(args) == 1
    assert [f["rule"] for f in json.loads(output.read_text(encoding="utf-8"))["findings"]] == ["RULES"]


def test_given_ci_set_to_false_should_not_count_as_ci(tmp_path, monkeypatch):
    for name in _CI_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CI", "false")
    output = tmp_path / "out" / "envelope.json"
    args = argparse.Namespace(artifact_path=str(_unreadable(tmp_path)), rules_path="", output_path=str(output),
                              service_export=True)

    assert run_notebook(args) == 0


def _fab_test(cwd, *argv):
    executable = shutil.which("fab-test")
    assert executable, "the fab-test console script is not on PATH; put the venv's Scripts first"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("FAB_TEST_ENABLE_", "GITHUB_"))}
    env.update(FAB_TEST_ENABLE_NOTEBOOK="1", CI="1")
    return subprocess.run([executable, *argv], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env, check=False, timeout=120)


def test_given_a_typed_workspace_target_dry_run_should_list_it_without_signing_in(tmp_path):
    run = _fab_test(tmp_path, "notebook", "Dev.Workspace/NB-06.Notebook", "--dry-run", "--no-telemetry")

    assert run.returncode == 0, run.stdout + run.stderr
    assert "mode=service workspace=Dev source=target" in run.stderr
    assert "NB-06.Notebook" in run.stdout


def test_given_the_help_should_offer_the_service_flags(tmp_path):
    run = _fab_test(tmp_path, "notebook", "--help")

    assert all(flag in run.stdout for flag in ("--workspace", "--keep-export", "--all", "--interactive"))

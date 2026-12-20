"""The ``lint`` check: the project's own ESLint and Biome, each package from its own folder.

Stand-in linters (tests/_fabric_app_fake_tools.py) are real Node processes that record where they were
started; the real ESLint and Biome run in tests/test_fabric_app_live.py on `npm ci`-installed fixtures.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from fab_test.scripts._fabric_app_project_lint import lint_check
from tests._fabric_app_fake_tools import NO_NODE, answer, calls, install

pytestmark = [pytest.mark.fabric_app, pytest.mark.fab_test,
              pytest.mark.skipif(NO_NODE, reason="Node.js isn't installed")]


@pytest.fixture
def local(monkeypatch):
    for name in ("CI", "GITHUB_ACTIONS", "TF_BUILD"):
        monkeypatch.delenv(name, raising=False)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _flat(tmp_path: Path, config: str = "eslint.config.js") -> Path:
    app = tmp_path / "app"
    _write(app / "package.json", json.dumps({"name": "app"}))
    _write(app / config, "export default [];\n" if config.startswith("eslint") else "{}\n")
    return app


def _universal(tmp_path: Path) -> Path:
    """Rayfin's universal-app: the linter config sits in packages/frontend, the packages hoisted to the root."""
    app = tmp_path / "app"
    _write(app / "package.json", json.dumps({"name": "app", "workspaces": ["packages/*"]}))
    for name in ("frontend", "data"):
        _write(app / "packages" / name / "package.json", json.dumps({"name": f"@app/{name}"}))
    _write(app / "packages" / "frontend" / "eslint.config.js", "export default [];\n")
    install(app, "eslint")
    return app


def _eslint_report(folder: Path, *messages: dict) -> str:
    return json.dumps([{"filePath": str(folder / "src" / "App.tsx"), "messages": list(messages)}])


def test_given_an_eslint_error_and_warning_should_map_both_with_the_eslint_prefix(tmp_path, monkeypatch):
    app = _flat(tmp_path)
    install(app, "eslint")
    answer(monkeypatch, tmp_path, eslint={"exit": 1, "stdout": _eslint_report(
        app,
        {"ruleId": "no-undef", "severity": 2, "line": 3, "column": 5, "message": "'x' is not defined."},
        {"ruleId": "react-refresh/only-export-components", "severity": 1, "line": 9, "column": 1,
         "message": "Fast refresh only works when a file only exports components."})})

    result = lint_check(app)

    assert [(f["rule"], f["severity"], f["object"], f["check"]) for f in result.findings] == [
        ("eslint:no-undef", "error", "src/App.tsx:3:5", "lint"),
        ("eslint:react-refresh/only-export-components", "warning", "src/App.tsx:9:1", "lint")]
    assert [(r["rule"], r["object"], r["status"]) for r in result.rows] == [("eslint", ".", "error")]


def _sarif(folder: Path, *results: tuple[str, str, int]) -> str:
    return json.dumps({"version": "2.1.0", "runs": [{"tool": {"driver": {"name": "Biome"}}, "results": [
        {"ruleId": rule, "level": level, "message": {"text": f"{rule} text"},
         "locations": [{"physicalLocation": {"artifactLocation": {"uri": (folder / "src" / "a.tsx").as_posix()},
                                             "region": {"startLine": line, "startColumn": 2}}}]}
        for rule, level, line in results]}]})


def test_given_biome_sarif_should_map_levels_and_prefix_biome(tmp_path, monkeypatch):
    app = _flat(tmp_path, "biome.json")
    install(app, "biome")
    answer(monkeypatch, tmp_path, biome={"exit": 1, "stdout": _sarif(
        app, ("lint/a11y/useButtonType", "error", 30), ("lint/style/useConst", "warning", 4),
        ("lint/style/useNodejsImportProtocol", "note", 1))})

    result = lint_check(app)

    assert [(f["rule"], f["severity"], f["object"]) for f in result.findings] == [
        ("biome:lint/a11y/useButtonType", "error", "src/a.tsx:30:2"),
        ("biome:lint/style/useConst", "warning", "src/a.tsx:4:2"),
        ("biome:lint/style/useNodejsImportProtocol", "info", "src/a.tsx:1:2")]


def test_given_a_biome_parse_diagnostic_should_report_an_error_naming_the_file(tmp_path, monkeypatch):
    app = _flat(tmp_path, "biome.json")
    install(app, "biome")
    answer(monkeypatch, tmp_path, biome={"exit": 1, "stdout": _sarif(app, ("parse", "warning", 7))})

    (finding,) = lint_check(app).findings

    assert (finding["rule"], finding["severity"], finding["object"]) == ("biome:parse", "error", "src/a.tsx:7:2")


def test_given_a_universal_app_should_lint_its_package_from_its_own_folder(tmp_path, monkeypatch):
    app = _universal(tmp_path)
    log = answer(monkeypatch, tmp_path, eslint={"stdout": "[]"})

    result = lint_check(app)

    (call,) = calls(log)
    assert os.path.normcase(call["cwd"]) == os.path.normcase(str((app / "packages" / "frontend").resolve()))
    assert call["argv"] == ["--format", "json", "."]
    assert [(r["rule"], r["object"], r["status"]) for r in result.rows] == [("eslint", "packages/frontend", "pass")]


def test_given_both_linters_should_run_both(tmp_path, monkeypatch):
    app = _flat(tmp_path)
    _write(app / "biome.json", "{}\n")
    install(app, "eslint")
    install(app, "biome")
    log = answer(monkeypatch, tmp_path, eslint={"stdout": "[]"}, biome={"stdout": _sarif(app)})

    result = lint_check(app)

    assert sorted(call["tool"] for call in calls(log)) == ["biome", "eslint"]
    assert sorted(r["rule"] for r in result.rows) == ["biome", "eslint"]


def test_given_neither_linter_configured_should_skip_naming_both_configs(tmp_path):
    app = tmp_path / "app"
    _write(app / "package.json", json.dumps({"name": "app"}))

    result = lint_check(app)

    assert result.findings == []
    (row,) = result.rows
    assert (row["rule"], row["status"]) == ("lint", "skip")
    assert "eslint.config.*" in row["message"]
    assert "biome.json" in row["message"]


def test_given_a_linter_configured_but_not_installed_should_be_unapplied_naming_npm_ci(tmp_path, local):
    app = _flat(tmp_path)

    result = lint_check(app)

    (finding,) = result.findings
    assert (finding["rule"], finding["severity"], finding["check"]) == ("APP.unapplied", "warning", "lint")
    assert "eslint" in finding["message"]
    assert "npm ci" in finding["message"]
    assert [r["status"] for r in result.rows] == ["skip"]


def test_given_ci_an_uninstalled_linter_should_be_an_error(tmp_path, monkeypatch):
    monkeypatch.setenv("CI", "true")

    (finding,) = lint_check(_flat(tmp_path)).findings

    assert finding["severity"] == "error"


def test_given_an_eslint_config_that_throws_should_quote_it_in_one_error(tmp_path, monkeypatch):
    app = _flat(tmp_path)
    install(app, "eslint")
    answer(monkeypatch, tmp_path, eslint={"exit": 2, "stderr": (
        "Oops! Something went wrong! :(\n\nESLint: 9.17.0\n\nError: Cannot find package 'globals' imported from "
        "eslint.config.js\n")})

    result = lint_check(app)

    (finding,) = result.findings
    assert (finding["rule"], finding["severity"]) == ("eslint:config", "error")
    assert "Cannot find package 'globals'" in finding["message"]
    assert [r["status"] for r in result.rows] == ["error"]


@pytest.mark.skipif(sys.platform != "win32", reason="drive-letter case runs on Windows only")
def test_given_a_lowercase_drive_should_start_uppercase_and_strip_paths_without_case(tmp_path, monkeypatch):
    app = _flat(tmp_path)
    install(app, "eslint")
    real = str(app.resolve())
    lower = Path(real[0].lower() + real[1:])
    log = answer(monkeypatch, tmp_path, eslint={"stdout": _eslint_report(
        lower, {"ruleId": "no-undef", "severity": 2, "line": 1, "column": 1, "message": "x"})})

    result = lint_check(lower)

    assert calls(log)[0]["cwd"][0].isupper()
    assert [f["object"] for f in result.findings] == ["src/App.tsx:1:1"]

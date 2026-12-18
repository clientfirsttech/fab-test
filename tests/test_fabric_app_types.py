"""The ``types`` check: the project's own tsc, in a temporary copy when the project has references.

A stand-in tsc (tests/_fabric_app_fake_tools.py) is a real Node process that records how it was started;
the real tsc runs in tests/test_fabric_app_live.py on `npm ci`-installed fixtures.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from fab_test.scripts._fabric_app_node import upper_drive
from fab_test.scripts._fabric_app_types import type_check
from tests._fabric_app_fake_tools import NO_NODE, answer, calls, install, tree_hash

pytestmark = [pytest.mark.fabric_app, pytest.mark.fab_test,
              pytest.mark.skipif(NO_NODE, reason="Node.js isn't installed")]


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data) if not isinstance(data, str) else data, encoding="utf-8")


def _flat(tmp_path: Path) -> Path:
    """A project with no references: tsc runs in place."""
    app = tmp_path / "app"
    _write(app / "package.json", {"name": "app"})
    _write(app / "tsconfig.json", {"compilerOptions": {"noEmit": True}, "include": ["src"]})
    _write(app / "src" / "main.ts", "export const x: number = 1;\n")
    install(app, "tsc")
    return app


def _graph(tmp_path: Path) -> Path:
    """Rayfin's universal-app shape: a solution tsconfig referencing three packages, data needing shared."""
    app = tmp_path / "app"
    _write(app / "package.json", {"name": "app", "workspaces": ["packages/*"]})
    _write(app / "tsconfig.json", {"files": [], "references": [{"path": "./packages/shared"},
                                                               {"path": "./packages/data"}]})
    for name in ("shared", "data"):
        _write(app / "packages" / name / "package.json", {"name": f"@app/{name}"})
        _write(app / "packages" / name / "tsconfig.json", {"compilerOptions": {"composite": True}})
        _write(app / "packages" / name / "src" / "index.ts", "export const y = 1;\n")
    install(app, "tsc")
    return app


def test_given_a_type_error_should_report_file_line_column_and_code(tmp_path, monkeypatch):
    app = _flat(tmp_path)
    answer(monkeypatch, tmp_path, tsc={"exit": 2, "stdout": (
        "src/main.ts(1,14): error TS2322: Type 'string' is not assignable to type 'number'.\n")})

    result = type_check(app)

    assert [(f["rule"], f["severity"], f["object"], f["check"]) for f in result.findings] == [
        ("tsc:TS2322", "error", "src/main.ts:1:14", "types")]
    assert "not assignable" in result.findings[0]["message"]
    assert [(r["object"], r["status"]) for r in result.rows] == [(".", "error")]


def test_given_no_references_should_run_no_emit_in_place(tmp_path, monkeypatch):
    app = _flat(tmp_path)
    log = answer(monkeypatch, tmp_path, tsc={})

    result = type_check(app)

    (call,) = calls(log)
    assert call["argv"][:3] == ["--noEmit", "-p", "tsconfig.json"]
    assert os.path.normcase(call["cwd"]) == os.path.normcase(str(app.resolve()))
    assert [(r["rule"], r["object"], r["status"]) for r in result.rows] == [("tsc", ".", "pass")]


def test_given_references_should_build_in_a_copy_with_one_row_per_project(tmp_path, monkeypatch):
    app = _graph(tmp_path)
    log = answer(monkeypatch, tmp_path, tsc={"exit": 2, "stdout": (
        "packages/data/src/index.ts(3,7): error TS2304: Cannot find name 'z'.\n")})

    result = type_check(app)

    (call,) = calls(log)
    assert call["argv"][:1] == ["-b"]
    assert not os.path.normcase(call["cwd"]).startswith(os.path.normcase(str(app.resolve())))
    assert [f["object"] for f in result.findings] == ["packages/data/src/index.ts:3:7"]
    assert {r["object"]: r["status"] for r in result.rows} == {
        ".": "pass", "packages/shared": "pass", "packages/data": "error"}


def test_given_a_finding_from_the_copy_should_name_the_real_project_path(tmp_path, monkeypatch):
    """tsc may print an absolute path in the copy; the report names the file in the project."""
    app = _graph(tmp_path)
    script = (app / "node_modules" / "typescript" / "bin" / "tsc")
    script.write_text(script.read_text(encoding="utf-8").replace(
        'process.stdout.write(spec.stdout || "");',
        'process.stdout.write(path.join(process.cwd(), "packages", "shared", "src", "index.ts") '
        '+ "(1,1): error TS1005: \';\' expected.\\n");'), encoding="utf-8")
    answer(monkeypatch, tmp_path, tsc={"exit": 2})

    result = type_check(app)

    assert [f["object"] for f in result.findings] == ["packages/shared/src/index.ts:1:1"]


def test_given_a_clean_project_should_leave_it_byte_for_byte_unchanged(tmp_path, monkeypatch):
    """Build mode writes .tsbuildinfo and dist; in the copy, never the project."""
    app = _graph(tmp_path)
    answer(monkeypatch, tmp_path, tsc={"write": ["packages/data/.tsbuildinfo", "packages/data/dist/index.d.ts"]})
    before = tree_hash(app)

    type_check(app)

    assert tree_hash(app) == before
    assert (app / "node_modules" / "typescript" / "bin" / "tsc").is_file(), "cleanup reached the project's packages"


def test_the_hash_catches_a_planted_write(tmp_path, monkeypatch):
    """Control for the test above: the same write, in place, changes the hash."""
    app = _flat(tmp_path)
    answer(monkeypatch, tmp_path, tsc={"write": ["dist/main.js"]})
    before = tree_hash(app)

    type_check(app)

    assert tree_hash(app) != before


def test_given_a_workspace_package_link_should_resolve_it_inside_the_copy(tmp_path, monkeypatch):
    """npm links workspace packages by absolute path; in the copy they must point at the copied package."""
    app = _graph(tmp_path)
    scope = app / "node_modules" / "@app"
    scope.mkdir(parents=True)
    target = app / "packages" / "shared"
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(scope / "shared"))
    else:
        os.symlink(target, scope / "shared", target_is_directory=True)
    script = app / "node_modules" / "typescript" / "bin" / "tsc"
    script.write_text(script.read_text(encoding="utf-8").replace(
        'process.stdout.write(spec.stdout || "");',
        'fs.writeFileSync(process.env.FAKE_TOOLS_LOG + ".link", '
        'fs.realpathSync(path.join("node_modules", "@app", "shared")));'), encoding="utf-8")
    log = answer(monkeypatch, tmp_path, tsc={})

    type_check(app)

    (call,) = calls(log)
    resolved = Path(str(log) + ".link").read_text(encoding="utf-8")
    assert os.path.normcase(resolved).startswith(os.path.normcase(os.path.realpath(call["cwd"])))
    assert Path(resolved).parts[-2:] == ("packages", "shared")
    assert (scope / "shared").exists(), "cleanup removed the project's own link"
    assert (target / "src" / "index.ts").is_file(), "cleanup reached through the link"


def test_given_no_typescript_in_node_modules_should_be_unapplied_naming_npm_ci(tmp_path, monkeypatch):
    app = _flat(tmp_path)
    (app / "node_modules" / "typescript" / "bin" / "tsc").unlink()
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("TF_BUILD", raising=False)

    result = type_check(app)

    (finding,) = result.findings
    assert (finding["rule"], finding["severity"], finding["check"]) == ("APP.unapplied", "warning", "types")
    assert "npm ci" in finding["message"]
    assert [r["status"] for r in result.rows] == ["skip"]


def test_given_no_node_should_be_unapplied_naming_node(tmp_path, monkeypatch):
    app = _flat(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))

    (finding,) = type_check(app).findings

    assert finding["rule"] == "APP.unapplied"
    assert "install Node" in finding["message"]


def test_given_a_tool_error_should_claim_no_pass(tmp_path, monkeypatch):
    app = _graph(tmp_path)
    answer(monkeypatch, tmp_path, tsc={"exit": 1, "stderr": "Error: Cannot find module 'typescript/lib/tsc.js'"})

    result = type_check(app)

    (finding,) = result.findings
    assert (finding["rule"], finding["severity"]) == ("tsc", "error")
    assert "Cannot find module" in finding["message"]
    assert result.rows and all(r["status"] == "skip" for r in result.rows)


@pytest.mark.skipif(sys.platform != "win32", reason="drive-letter case runs on Windows only")
def test_given_a_lowercase_drive_should_start_tsc_with_an_uppercase_one(tmp_path, monkeypatch):
    app = _flat(tmp_path)
    log = answer(monkeypatch, tmp_path, tsc={})
    lower = Path(str(app.resolve())[0].lower() + str(app.resolve())[1:])

    type_check(lower)

    (call,) = calls(log)
    assert call["cwd"][0].isupper()
    assert upper_drive(lower) == Path(str(app.resolve())[0].upper() + str(app.resolve())[1:])

"""sqldb-test from `all`, `local`, `doctor` and fab-test.yml (sqldb-t-test epic, Aggregate Commands And Config).

`all` and `local` run through the console script with --dry-run, which pairs
local folders without calling Fabric. Readiness and settings are pure
functions. The live path is tests/test_sqldb_test_live.py (Live Test task).
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from fab_test.scripts import _sqldb_settings as settings
from fab_test.scripts._config import ConfigError, validate_config
from fab_test.scripts.fab_test_parser import build_parser

pytestmark = pytest.mark.sqldb_test

_WORKSPACE = "00000000-0000-0000-0000-000000000001"


def _cli(tmp_path, *argv):
    (tmp_path / "Orders.SQLDatabase").mkdir(exist_ok=True)
    cli = str(Path(sys.executable).with_name("fab-test.exe")) if sys.platform == "win32" else "fab-test"
    env = {key: value for key, value in os.environ.items() if key not in ("FABRIC_WORKSPACE_ID", "CI",
                                                                          "GITHUB_ACTIONS", "TF_BUILD")}
    return subprocess.run(
        [cli, *argv, "--artifact-dir", str(tmp_path), "--output-dir", str(tmp_path / "results"), "--dry-run",
         "--no-telemetry", "--format", "json"],
        env={**env, "FAB_TEST_ENABLE_SQLDB_TEST": "1"}, capture_output=True, text=True, encoding="utf-8",
        errors="replace", check=False, timeout=180, cwd=tmp_path)


def _rows(proc, analyzer="sqldb_test"):
    return [(row["artifact"], row["status"]) for row in json.loads(proc.stdout)["artifacts"]
            if row["analyzer"] == analyzer]


def test_given_all_with_a_workspace_should_include_sqldb_test(tmp_path):
    proc = _cli(tmp_path, "all", "--workspace", _WORKSPACE)

    assert proc.returncode == 0, proc.stderr
    assert _rows(proc) == [("Orders", "dry-run")]


def test_given_all_without_a_workspace_should_skip_sqldb_test_naming_the_flag(tmp_path):
    proc = _cli(tmp_path, "all")

    assert proc.returncode == 0, proc.stderr
    assert _rows(proc) == []
    assert ("fab-test all: skipping sqldb_test — it tests deployed databases; pass --workspace NAME_OR_ID or set "
            "FABRIC_WORKSPACE_ID") in proc.stderr


def test_given_local_should_never_run_sqldb_test(tmp_path):
    proc = _cli(tmp_path, "local")

    assert ("sqldb_test" in proc.stdout, "sqldb_test" in proc.stderr) == (False, False)


_CLOUD_ROW = {"ready": True, "status": "ready", "resolved_path": None,
              "reason": "workspace configured; credentials from the service principal", "remediation": None}


def test_given_no_sql_driver_should_report_an_error_naming_the_install():
    row = settings.sqldb_readiness(_CLOUD_ROW, driver_found=False)

    assert (row["ready"], row["status"], row["reason"], row["remediation"]) == (
        False, "error", "the SQL driver (mssql-python) is not installed", 'pip install "cft-fab-test[sqldb]"')


def test_given_a_ready_service_should_point_at_the_command_that_checks_each_database():
    row = settings.sqldb_readiness(_CLOUD_ROW, driver_found=True)

    # doctor prints no remediation for a ready row, so the pointer is in the reason.
    assert (row["ready"], row["remediation"]) == (True, None)
    assert row["reason"] == (f"{_CLOUD_ROW['reason']}. To check each database's connection and T-TEST, run "
                             "`fab-test sqldb-test procedures init --dry-run`")


def test_given_a_service_not_set_up_should_keep_the_cloud_rows_remediation():
    not_set_up = {**_CLOUD_ROW, "ready": None, "status": "info", "remediation": "Set FABRIC_WORKSPACE_ID"}

    assert settings.sqldb_readiness(not_set_up, driver_found=True) == not_set_up


@pytest.mark.parametrize("block, problem", [
    ({"schema": "tests"}, "unknown config key 'sqldb_test.schema' (did you mean 'schemas'?)"),
    ({"limit_failed": -1}, "config key 'sqldb_test.limit_failed' must be a whole number of 0 or more, got -1"),
    ({"limit_failed": "2"}, "config key 'sqldb_test.limit_failed' must be a whole number of 0 or more, got '2'"),
    ({"auth": "browser"}, "config key 'sqldb_test.auth' must be az or service-principal, got 'browser'"),
    ({"schemas": ["tests"]}, "config key 'sqldb_test.schemas' must be comma-separated text, such as tests,audit"),
])
def test_given_a_bad_sqldb_test_block_should_refuse_the_config_naming_the_key(block, problem):
    with pytest.raises(ConfigError) as exc:
        validate_config({"sqldb_test": block})

    assert str(exc.value) == problem


@pytest.mark.parametrize("limit_failed", [0, 3])  # 0, the boundary, runs every test
def test_given_a_good_sqldb_test_block_should_load(limit_failed):
    assert validate_config({"sqldb_test": {"schemas": "tests,audit", "limit_failed": limit_failed,
                                           "auth": "az"}}) is None


def _resolved(monkeypatch, argv=(), env=None, block=None):
    for name in settings.ENV_VARS.values():
        monkeypatch.delenv(name, raising=False)
    for name, value in (env or {}).items():
        monkeypatch.setenv(name, value)
    args = build_parser().parse_args(["sqldb-test", *argv])
    args.file_config = {"sqldb_test": block} if block is not None else {}
    settings.apply_settings(args)
    return args.sqldb_test_schemas, args.sqldb_test_limit_failed, args.sqldb_test_auth


@pytest.fixture
def _enabled(monkeypatch):
    monkeypatch.setenv("FAB_TEST_ENABLE_SQLDB_TEST", "1")


def test_given_nothing_set_should_use_the_packaged_defaults(_enabled, monkeypatch):
    assert _resolved(monkeypatch) == ("", 0, "")


def test_given_only_the_file_should_use_its_values(_enabled, monkeypatch):
    block = {"schemas": "audit", "limit_failed": 2, "auth": "service-principal"}

    assert _resolved(monkeypatch, block=block) == ("audit", 2, "service-principal")


def test_given_the_environment_should_win_over_the_file(_enabled, monkeypatch):
    env = {"FAB_TEST_SQLDB_TEST_SCHEMAS": "tests", "FAB_TEST_SQLDB_TEST_LIMIT_FAILED": "5",
           "FAB_TEST_SQLDB_TEST_AUTH": "az"}

    assert _resolved(monkeypatch, env=env, block={"schemas": "audit", "limit_failed": 2}) == ("tests", 5, "az")


def test_given_flags_should_win_over_the_environment_and_the_file(_enabled, monkeypatch):
    argv = ["--schemas", "flagged", "--limit-failed", "1", "--auth", "service-principal"]

    assert _resolved(monkeypatch, argv, {"FAB_TEST_SQLDB_TEST_AUTH": "az"}, {"limit_failed": 9}) == (
        "flagged", 1, "service-principal")


def test_given_a_bad_environment_value_should_stop_naming_the_variable(_enabled, monkeypatch):
    with pytest.raises(settings.SettingsError) as exc:
        _resolved(monkeypatch, env={"FAB_TEST_SQLDB_TEST_AUTH": "browser"})

    assert str(exc.value) == "FAB_TEST_SQLDB_TEST_AUTH must be az or service-principal, got 'browser'"


@pytest.mark.parametrize(("system", "found", "missing"), [
    ("linux", {"ltdl": "libltdl.so.7", "gssapi_krb5": "libgssapi_krb5.so.2"}, []),
    ("linux", {"gssapi_krb5": "libgssapi_krb5.so.2"}, ["ltdl"]),
    ("linux", {}, ["ltdl", "gssapi_krb5"]),
    ("win32", {}, []),  # the Windows wheel carries everything
])
def test_given_a_platform_should_name_the_drivers_missing_system_libraries(system, found, missing):
    assert settings.missing_system_libraries(system, found.get) == missing


def test_given_linux_without_the_drivers_libraries_should_make_the_doctor_row_an_error_naming_the_install():
    row = {"name": "sqldb_test", "ready": True, "status": "ok", "reason": "workspace set"}

    result = settings.sqldb_readiness(row, driver_found=True, missing_libraries=["ltdl"])

    assert (result["ready"], result["status"]) == (False, "error")
    assert result["reason"] == "the SQL driver's system libraries are missing: ltdl"
    assert "sudo apt-get install libltdl7 libkrb5-3 libgssapi-krb5-2" in result["remediation"]


def test_given_find_library_misses_a_library_in_a_lib_folder_should_still_find_it(tmp_path):
    # ctypes.util.find_library needs ldconfig, gcc or ld, which slim Alpine images lack.
    (tmp_path / "usr" / "lib").mkdir(parents=True)
    (tmp_path / "usr" / "lib" / "libltdl.so.7").write_bytes(b"")

    find = settings.system_library_finder(lambda name: None, roots=(tmp_path / "lib", tmp_path / "usr" / "lib"))

    assert (bool(find("ltdl")), bool(find("gssapi_krb5"))) == (True, False)

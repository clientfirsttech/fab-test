"""Live sqldb-test: the real CLI against the T-TEST databases in SQLDB_TEST_WORKSPACE.

The unit tests fake the connection (tests/test_sqldb_test_run.py); this runs
``fab-test`` through its own entry point with the real service principal,
against the green-field ``sql-fab-testbed`` and the brown-field
``sql-fab-test-brown-field``. One module-scoped sequence, in order:

1. Green field: uninstall T-TEST with upstream's uninstall.sql, then
   ``procedures init`` plans an install, installs, and reports unchanged.
   Objects outside T-TEST's schemas are unchanged.
2. Brown field: ``procedures init`` reports unchanged, and every object,
   definition and row count is unchanged.
3. Fixtures: a function and four tests in sql-fab-testbed (one passes, one
   fails on purpose, one errors on purpose, one leaves a transaction open,
   which T-TEST itself reports as an error and rolls back),
   dropped at the end even when a step fails.
4. The run in remote mode, in repository mode and in remote mode again:
   identical verdicts, equal to tests/fixtures/sqldb-test-live/verdicts.json.
   Re-record with FAB_TEST_LIVE_RECORD=1.

Opt-in: skips unless SQLDB_TEST_WORKSPACE is set and a service principal is
present. live-ci.yml's Windows job sets both. The principal needs db_owner in
both databases (it uninstalls and installs T-TEST).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from fab_test.scripts import _sqldb_run
from fab_test.scripts._fabric_get import get_text
from fab_test.scripts._sqldb_connect import connect, sql_identity
from fab_test.scripts._target import select_target
from fab_test.scripts._ttest_install import _execute, read_state
from fab_test.scripts._ttest_script import RAW_URL, REPO

from .test_playwright_generation_parity_live import _credentials_present

pytestmark = [pytest.mark.sqldb_test, pytest.mark.integration]

_WORKSPACE = os.environ.get("SQLDB_TEST_WORKSPACE", "")
_GREEN, _BROWN = "sql-fab-testbed", "sql-fab-test-brown-field"
_RECORDING = Path(__file__).parent / "fixtures" / "sqldb-test-live" / "verdicts.json"

pytestmark.append(pytest.mark.skipif(
    not (_WORKSPACE and _credentials_present()),
    reason="opt-in: set SQLDB_TEST_WORKSPACE and a service principal (FABRIC_TENANT_ID, FABRIC_CLIENT_ID, "
           "FABRIC_CLIENT_SECRET, or .fab-test/.env) with db_owner in both T-TEST databases",
))

_FIXTURES = [
    "CREATE OR ALTER FUNCTION dbo.fabtest_live_add_numbers(@a int, @b int) RETURNS int AS BEGIN RETURN @a + @b END",
    ("CREATE OR ALTER PROCEDURE [tests].[dbo.fabtest_live_add_numbers@sums] AS\n"
    "DECLARE @actual int = dbo.fabtest_live_add_numbers(1, 2);\n"
    "EXEC test.assert_equals @expected = 3, @actual = @actual, @message = N'1 + 2';"),
    ("CREATE OR ALTER PROCEDURE [tests].[dbo.fabtest_live_add_numbers@fails_on_purpose] AS\n"
    "DECLARE @actual int = dbo.fabtest_live_add_numbers(1, 2);\n"
    "EXEC test.assert_equals @expected = 4, @actual = @actual, @message = N'fails on purpose';"),
    ("CREATE OR ALTER PROCEDURE [tests].[dbo.fabtest_live_add_numbers@errors_on_purpose] AS\n"
    "DECLARE @x int = 1 / 0;"),
    ("CREATE OR ALTER PROCEDURE [tests].[dbo.fabtest_live_add_numbers@leaves_a_transaction] AS\n"
    "BEGIN TRAN;\nDECLARE @actual int = dbo.fabtest_live_add_numbers(2, 2);\n"
    "EXEC test.assert_equals @expected = 4, @actual = @actual, @message = N'2 + 2';"),
]
_DROP_FIXTURES = [
    "DROP PROCEDURE IF EXISTS [tests].[dbo.fabtest_live_add_numbers@sums]",
    "DROP PROCEDURE IF EXISTS [tests].[dbo.fabtest_live_add_numbers@fails_on_purpose]",
    "DROP PROCEDURE IF EXISTS [tests].[dbo.fabtest_live_add_numbers@errors_on_purpose]",
    "DROP PROCEDURE IF EXISTS [tests].[dbo.fabtest_live_add_numbers@leaves_a_transaction]",
    "DROP FUNCTION IF EXISTS dbo.fabtest_live_add_numbers",
]
_OBJECTS_SQL = (
    "SELECT s.name, o.name, o.type, CONVERT(varchar(64), HASHBYTES('SHA2_256', m.definition), 2) "
    "FROM sys.objects o JOIN sys.schemas s ON s.schema_id = o.schema_id "
    "LEFT JOIN sys.sql_modules m ON m.object_id = o.object_id "
    "WHERE o.is_ms_shipped = 0 AND o.parent_object_id = 0 ORDER BY s.name, o.name")
_ROWS_SQL = (
    "SELECT s.name, t.name, SUM(p.rows) FROM sys.tables t JOIN sys.schemas s ON s.schema_id = t.schema_id "
    "JOIN sys.partitions p ON p.object_id = t.object_id AND p.index_id IN (0, 1) "
    "WHERE t.is_ms_shipped = 0 GROUP BY s.name, t.name ORDER BY s.name, t.name")


def _fab_test(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "fab_test.scripts.fab_test", *args], cwd=cwd,
                          env={**os.environ, "FAB_TEST_ENABLE_SQLDB_TEST": "1"}, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=False, timeout=900)


def _tail(proc: subprocess.CompletedProcess) -> str:
    return f"exit {proc.returncode}\n{proc.stdout[-3000:]}\n{proc.stderr[-3000:]}"


def _databases(output: Path) -> dict[str, _sqldb_run.Database]:
    """Where each database in the workspace is, through fab-test's own discovery."""
    from fab_test.scripts.fab_test_parser import build_parser

    args = build_parser().parse_args(["sqldb-test", "--workspace", _WORKSPACE, "--output-dir", str(output)])
    args.analyzer = "sqldb_test"
    args.resolved_target = select_target(args.target, args.artifact, default_type="SQLDatabase")
    args.resolved_mode = _sqldb_run.resolve_sqldb_mode(args)
    paths = _sqldb_run.discover_sqldb_databases(args)
    return {args.sqldb_test_databases[path].name: args.sqldb_test_databases[path] for path in paths}


class _Sql:
    """One connection to one database, as the service principal the run uses."""

    def __init__(self, database: _sqldb_run.Database):
        identity = sql_identity("", env_file=None, interactive=False)
        self.connection = connect(database.server, database.database, identity, budget=120)

    def rows(self, sql: str) -> list[tuple]:
        cursor = self.connection.cursor()
        try:
            cursor.execute(sql)
            return [tuple(row) for row in cursor.fetchall()]
        finally:
            cursor.close()

    def run(self, sql: str) -> None:
        _execute(self.connection, sql)

    def snapshot(self, *, skip_schemas: tuple[str, ...] = ()) -> tuple[list[tuple], list[tuple]]:
        objects = [row for row in self.rows(_OBJECTS_SQL) if row[0] not in skip_schemas]
        counts = [row for row in self.rows(_ROWS_SQL) if row[0] not in skip_schemas]
        return objects, counts


def _verdicts(output: Path) -> dict[str, object]:
    """Each database's verdict: its status when no test ran, else each test's status by name."""
    verdicts: dict[str, object] = {}
    for envelope_path in sorted((output / "sqldb_test").glob("*/envelope.json")):
        envelope = json.loads(envelope_path.read_text(encoding="utf-8"))
        rows = envelope.get("test_results")
        name = envelope_path.parent.name
        verdicts[name] = ({row["test_name"]: row["status"] for row in rows} if rows else envelope["status"])
        verdicts[f"{name} findings"] = sorted({f["rule"] for f in envelope["findings"]})
    return verdicts


def _local_folders(root: Path, names: list[str]) -> Path:
    """Repository mode: one Git-layout folder per database, named and display-named as deployed.

    The green field's folder holds the fixture tests, as Git sync writes them: a local test the run can't
    match to the database is a TTEST-DRIFT finding, which the recording doesn't have.
    """
    for name in names:
        folder = root / f"{name}.SQLDatabase"
        folder.mkdir(parents=True)
        (folder / ".platform").write_text(json.dumps({"metadata": {"type": "SQLDatabase", "displayName": name}}),
                                          encoding="utf-8")
    procedures = root / f"{_GREEN}.SQLDatabase" / "tests" / "StoredProcedures"
    procedures.mkdir(parents=True)
    for number, statement in enumerate(sql for sql in _FIXTURES if "[tests]." in sql):
        (procedures / f"fixture{number}.sql").write_text(statement + "\n", encoding="utf-8")
    return root


def _green_field(work: Path, green: _Sql, target: str, steps: dict) -> None:
    before = green.snapshot(skip_schemas=("test", "tests"))
    commit = read_state(green.connection).commit
    uninstall = get_text(RAW_URL.format(repo=REPO, commit=commit).replace("install.sql", "uninstall.sql"),
                         budget=60)
    green.run(uninstall)
    steps["uninstalled"] = read_state(green.connection).ttest
    steps["plan"] = _fab_test(work, "sqldb-test", "procedures", "init", target, "--dry-run")
    steps["install"] = _fab_test(work, "sqldb-test", "procedures", "init", target)
    steps["again"] = _fab_test(work, "sqldb-test", "procedures", "init", target)
    steps["green unchanged"] = (before, green.snapshot(skip_schemas=("test", "tests")))


@pytest.fixture(scope="module")
def live(tmp_path_factory) -> dict:
    """The whole sequence, once: each request writes to a shared database, so it runs in one order only."""
    work = tmp_path_factory.mktemp("sqldb-live")
    with pytest.MonkeyPatch.context() as env:
        env.setenv("FAB_TEST_ENABLE_SQLDB_TEST", "1")  # the parser refuses sqldb-test without it
        databases = _databases(work / "discover")
    green, brown = _Sql(databases[_GREEN]), _Sql(databases[_BROWN])
    steps: dict = {}
    try:
        _green_field(work, green, f"{_WORKSPACE}.Workspace/{_GREEN}.SQLDatabase", steps)
        brown_before = brown.snapshot()
        steps["brown init"] = _fab_test(work, "sqldb-test", "procedures", "init",
                                        f"{_WORKSPACE}.Workspace/{_BROWN}.SQLDatabase")
        steps["brown unchanged"] = (brown_before, brown.snapshot())
        for statement in _FIXTURES:
            green.run(statement)
        for run, extra in (("remote", ()), ("repository", ("--artifact-dir", str(_local_folders(
                work / "repo", sorted(databases))))), ("remote again", ())):
            output = work / run.replace(" ", "-")
            steps[run] = (_fab_test(work, "sqldb-test", "--workspace", _WORKSPACE, *extra, "--output-dir",
                                    str(output)), _verdicts(output))
    finally:
        for statement in _DROP_FIXTURES:
            green.run(statement)
        green.connection.close()
        brown.connection.close()
    return steps


def test_green_field_uninstall_leaves_no_t_test(live):
    assert live["uninstalled"] is False


def test_green_field_init_plans_installs_then_reports_unchanged(live):
    for step, said in (("plan", "T-TEST would install"), ("install", "T-TEST installed"),
                       ("again", "T-TEST unchanged")):
        proc = live[step]
        assert proc.returncode == 0, _tail(proc)
        assert said in proc.stdout, _tail(proc)


def test_green_field_install_changes_no_object_outside_t_tests_schemas(live):
    before, after = live["green unchanged"]

    assert after == before


def test_brown_field_init_reports_unchanged_and_changes_nothing(live):
    proc = live["brown init"]
    assert (proc.returncode, "T-TEST unchanged" in proc.stdout) == (0, True), _tail(proc)
    before, after = live["brown unchanged"]
    assert after == before


@pytest.mark.parametrize("run", ["remote", "repository", "remote again"])
def test_each_run_matches_the_recording(live, run):
    proc, verdicts = live[run]
    if os.environ.get("FAB_TEST_LIVE_RECORD") == "1" and run == "remote":
        _RECORDING.parent.mkdir(parents=True, exist_ok=True)
        _RECORDING.write_text(json.dumps(verdicts, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    assert proc.returncode == 1, _tail(proc)  # a fixture fails on purpose
    assert verdicts == json.loads(_RECORDING.read_text(encoding="utf-8")), _tail(proc)

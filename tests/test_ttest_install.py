"""Install T-TEST idempotently (sqldb-t-test epic, Procedures Init).

A fake connection stands in for the database: it keeps the state the install
reads (the `test` schema, its objects, T-TEST's signature objects, fab-test's
marker) and records every statement. The real database is exercised by
tests/test_sqldb_test_live.py against sql-fab-testbed and
sql-fab-test-brown-field (Live Test task).
"""

import pytest

from fab_test.scripts import _ttest_install as install
from fab_test.scripts._ttest_script import InstallScript

pytestmark = pytest.mark.sqldb_test

_SCRIPT = InstallScript(
    text="IF SCHEMA_ID(N'test') IS NULL EXEC(N'CREATE SCHEMA [test]');\nGO\n"
         "CREATE OR ALTER proc [test].[run] AS SELECT 1\ngo  \n"
         "CREATE OR ALTER view [test].[test] AS SELECT 1 AS x\nGO\n"
         "PRINT N'Installation and tests complete.';\n",
    sha256="f" * 64, commit="c" * 40)


class _DriverError(Exception):
    def __init__(self, native_error, text):
        super().__init__(text)
        self.native_error, self.sqlstate, self.driver_error = native_error, "42000", text


class _Database:
    """The state ``read_state`` asks for; batches and marker writes change it like the real thing would."""

    def __init__(self, *, schema=False, objects=0, ttest=False, sha256=None, fail_on=None, later=None):
        self.schema, self.objects, self.ttest, self.sha256 = schema, objects, ttest, sha256
        self.fail_on, self.statements = fail_on, []
        self.later = later  # (text in the batch, error): the driver raises it only when the next result is read
        self.unread = 0  # results a batch returned that the caller never read

    def cursor(self):
        return _Cursor(self)


class _Cursor:
    def __init__(self, db):
        self.db, self.row, self.pending = db, None, []

    def execute(self, sql, params=()):
        self.db.statements.append((sql, tuple(params)))
        if self.db.later and sql != install.STATE_SQL and self.db.later[0] in sql:
            self.pending = [None, self.db.later[1]]  # a result first, then the error the batch ends with
        if self.db.fail_on and sql != install.STATE_SQL and self.db.fail_on[0] in sql:
            raise self.db.fail_on[1]
        if sql == install.STATE_SQL:
            self.row = (int(self.db.schema), self.db.objects, int(self.db.ttest), self.db.sha256, None)
        elif "CREATE SCHEMA" in sql:
            self.db.schema = True
        elif "[test].[test]" in sql:
            self.db.ttest = True
        elif sql == install.MARKER_SQL:
            self.db.sha256 = params[1] if params[0] == install.SHA_PROPERTY else self.db.sha256

    def fetchone(self):
        return self.row

    def nextset(self):
        if not self.pending:
            return None
        outcome = self.pending.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return True

    def close(self):
        self.db.unread += len(self.pending)


def _batches(db):
    return [sql for sql, _ in db.statements if sql not in (install.STATE_SQL, install.MARKER_SQL)]


def test_given_a_script_should_split_it_on_go_lines_whatever_their_case_or_trailing_space():
    assert install.split_batches(_SCRIPT.text) == [
        "IF SCHEMA_ID(N'test') IS NULL EXEC(N'CREATE SCHEMA [test]');",
        "CREATE OR ALTER proc [test].[run] AS SELECT 1",
        "CREATE OR ALTER view [test].[test] AS SELECT 1 AS x",
        "PRINT N'Installation and tests complete.';"]


def test_given_go_inside_a_line_should_not_split_there():
    assert install.split_batches("SELECT 'GO' AS GOAL\nGO\nGOTO done\n") == ["SELECT 'GO' AS GOAL", "GOTO done"]


@pytest.mark.parametrize(("state", "action"), [
    (install.TTestState(schema=False, objects=0, ttest=False, sha256=None, commit=None), "install"),
    (install.TTestState(schema=True, objects=0, ttest=False, sha256=None, commit=None), "install"),
    (install.TTestState(schema=True, objects=40, ttest=True, sha256=None, commit=None), "upgrade"),
    (install.TTestState(schema=True, objects=40, ttest=True, sha256="e" * 64, commit=None), "upgrade"),
    (install.TTestState(schema=True, objects=40, ttest=True, sha256="f" * 64, commit=None), "no-op"),
    (install.TTestState(schema=True, objects=40, ttest=False, sha256="f" * 64, commit=None), "install"),
])
def test_given_a_database_state_should_plan_the_least_that_brings_it_to_this_script(state, action):
    assert install.plan(state, _SCRIPT) == action


def test_given_someone_elses_test_schema_should_refuse_rather_than_alter_it():
    state = install.TTestState(schema=True, objects=3, ttest=False, sha256=None, commit=None)

    with pytest.raises(install.TTestInstallError) as exc:
        install.plan(state, _SCRIPT)

    assert str(exc.value) == (
        "the database already has a [test] schema with 3 objects that aren't T-TEST's (no [test].[run] or "
        "[test].[test]), so fab-test won't install over it. Rename that schema, or install T-TEST in another "
        "database.")


def test_given_an_empty_database_should_run_every_batch_then_write_the_marker(monkeypatch):
    db = _Database()

    assert install.install_ttest(db, _SCRIPT) == "install"
    assert _batches(db) == install.split_batches(_SCRIPT.text)
    assert [params for sql, params in db.statements if sql == install.MARKER_SQL] == [
        (install.SHA_PROPERTY, "f" * 64), (install.COMMIT_PROPERTY, "c" * 40)]


def test_given_the_same_script_twice_should_run_it_once_and_report_no_op_the_second_time():
    db = _Database()
    install.install_ttest(db, _SCRIPT)
    first = len(db.statements)

    assert install.install_ttest(db, _SCRIPT) == "no-op"
    assert db.statements[first:] == [(install.STATE_SQL, ())]


def test_given_dry_run_should_read_the_state_and_write_nothing():
    db = _Database(schema=True, objects=40, ttest=True, sha256="e" * 64)

    assert install.install_ttest(db, _SCRIPT, dry_run=True) == "upgrade"
    assert db.statements == [(install.STATE_SQL, ())]


def test_given_a_batch_that_fails_should_name_it_and_leave_the_marker_unwritten():
    db = _Database(fail_on=("[test].[run]", _DriverError(2714, "There is already an object named 'run'.")))

    with pytest.raises(install.TTestInstallError) as exc:
        install.install_ttest(db, _SCRIPT)

    assert str(exc.value) == ("T-TEST's install.sql failed at batch 2 of 4 (error 2714): There is already an object "
                              "named 'run'. Nothing was retried; the next procedures init starts again.")
    assert db.sha256 is None
    assert [sql for sql, _ in db.statements if sql == install.MARKER_SQL] == []


@pytest.mark.parametrize("native", [262, 229, 15247])
def test_given_no_permission_should_name_the_roles_that_can_install(native):
    db = _Database(fail_on=("CREATE SCHEMA", _DriverError(native, "CREATE SCHEMA permission denied in database.")))

    with pytest.raises(install.TTestInstallError, match=(
            r"^this identity may not install T-TEST \(error \d+: CREATE SCHEMA permission denied in database\.\)\. "
            r"Add it to db_owner, or to db_ddladmin plus db_datareader and db_datawriter\.$")):
        install.install_ttest(db, _SCRIPT)


def test_given_a_one_batch_script_whose_error_follows_its_first_result_should_raise_it_and_write_no_marker():
    # Upstream's install.sql since 710c884c is one guarded batch: its self-test THROWs after PRINTs and results,
    # and the driver reports that only when the caller reads past the first result.
    one_batch = InstallScript(text="PRINT N'installing'; EXEC test.run;", sha256="a" * 64, commit="b" * 40)
    db = _Database(later=("EXEC test.run", _DriverError(50000, "Unit-test fail: 1 of 25 tests failed.")))

    with pytest.raises(install.TTestInstallError) as exc:
        install.install_ttest(db, one_batch)

    assert str(exc.value) == ("T-TEST's install.sql failed at batch 1 of 1 (error 50000): Unit-test fail: 1 of 25 "
                              "tests failed. Nothing was retried; the next procedures init starts again.")
    assert db.sha256 is None


def test_given_a_batch_with_several_results_should_read_them_all_before_closing_the_cursor():
    # Closing a cursor with results unread lets the driver cancel the rest of the batch.
    db = _Database(later=("[test].[run]", None))  # None: a second result, not an error

    assert install.install_ttest(db, _SCRIPT) == "install"
    assert db.unread == 0

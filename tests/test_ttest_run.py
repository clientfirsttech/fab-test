"""Run T-TEST tests one at a time and classify each (sqldb-t-test epic, Run Tests).

The fake connection replays what a live Fabric SQL database returned on
2026-12-19 for upstream 5abb096b: a passing test returns info messages, and a
failing or erroring one raises error 70000 whose text is
``<test> | FAILED | Line: n | <message>`` (or ``| ERROR |``), with
``expected: <x>`` and ``but was : <y>`` lines from ``test.assert_equals``.
"""

import pytest

from fab_test.scripts import _ttest_run as run

pytestmark = pytest.mark.sqldb_test

_ODBC = "[Microsoft][ODBC Driver 18 for SQL Server][SQL Server]"


class _DriverError(Exception):
    def __init__(self, text, native_error=70000, sqlstate="42000"):
        super().__init__(text)
        self.native_error, self.sqlstate, self.driver_error = native_error, sqlstate, "Syntax error"


def _failed(name, line, message):
    return _DriverError(f"Driver Error: Syntax error; DDBC Error: [Microsoft][SQL Server]{name} | FAILED | "
                        f"Line: {line:>5} |  {message}\n<Procedure:> [test].[run]")


def _errored(name, message):
    return _DriverError(f"Driver Error: Syntax error; DDBC Error: [Microsoft][SQL Server]{name} | ERROR  | "
                        f"Line:     1 | {message}\n<Procedure:> [test].[run]")


_ROWS = [
    ("[tests].[sales.add_order@inserts]", "tests", "sales.add_order@inserts", "sales"),
    ("[tests].[sales.total@sums]", "tests", "sales.total@sums", "sales"),
    ("[tests].[stdev@basic]", "tests", "stdev@basic", None),
    ("[tests].[test.assert_equals]", "tests", "test.assert_equals", "test"),
    ("[audit].[log@writes]", "audit", "log@writes", "dbo"),
]
_SHIPPED_SCRIPT = (
    "EXEC sys.sp_executesql N''CREATE OR ALTER PROC [tests].[stdev@basic] AS BEGIN SELECT 1 END'';\n"
    "EXEC sys.sp_executesql N''CREATE OR ALTER procedure [tests].[test.assert_equals] AS SELECT 1'';\n"
    "CREATE OR ALTER PROCEDURE [test].[run] AS SELECT 1\n"
)


class _Database:
    """``outcomes`` maps a test name to an exception it raises, ``"open"`` (leaves a transaction) or ``"slow"``."""

    def __init__(self, outcomes=None, rows=_ROWS):
        self.outcomes, self.rows, self.ran, self.trancount, self.timeouts = outcomes or {}, rows, [], 0, []
        self.timeout, self.rolled_back = 0, 0

    def cursor(self):
        return _Cursor(self)


class _Cursor:
    def __init__(self, db):
        self.db, self.result, self.messages = db, [], []

    def execute(self, sql, params=()):
        if sql == run.LIST_SQL:
            self.result = list(self.db.rows)
        elif sql == run.TRANCOUNT_SQL:
            self.result = [(self.db.trancount,)]
        elif sql == run.ROLLBACK_SQL:
            self.db.trancount, self.db.rolled_back = 0, self.db.rolled_back + 1
        elif sql == run.RUN_SQL:
            name = params[0]
            self.db.ran.append(name)
            self.db.timeouts.append(self.db.timeout)
            outcome = self.db.outcomes.get(name)
            if outcome == "open":
                self.db.trancount = 1
            elif outcome == "slow":
                raise _DriverError("Driver Error: Query timeout expired", native_error=0, sqlstate="HYT00")
            elif isinstance(outcome, Exception):
                raise outcome
            self.messages = [("[01000] (0)", f"{_ODBC}Running {name}"),
                             ("[01000] (50000)", f"{_ODBC}[PASS] Duration 0.0sec")]
        else:
            raise AssertionError(f"unexpected SQL: {sql}")

    def fetchall(self):
        return self.result

    def fetchone(self):
        return self.result[0]

    def nextset(self):
        return None

    def close(self):
        pass


@pytest.fixture
def db():
    return _Database()


def test_given_upstream_install_script_should_name_every_test_procedure_it_creates_in_schema_tests():
    assert run.shipped_tests(_SHIPPED_SCRIPT) == frozenset({"[tests].[stdev@basic]", "[tests].[test.assert_equals]"})


def test_given_the_default_selection_should_list_user_tests_in_schema_tests_without_upstreams(db):
    cases = run.list_tests(db)

    selected, unmatched = run.select_tests(cases, run.Selection(), run.shipped_tests(_SHIPPED_SCRIPT))

    assert [case.name for case in selected] == ["[tests].[sales.add_order@inserts]", "[tests].[sales.total@sums]"]
    assert unmatched == []


@pytest.mark.parametrize("selection, expected", [
    (run.Selection(test_names="[tests].[sales.total@sums]"), ["[tests].[sales.total@sums]"]),
    (run.Selection(test_names="tests.sales.add%"), ["[tests].[sales.add_order@inserts]"]),
    (run.Selection(test_names="[tests].sales.add%"), ["[tests].[sales.add_order@inserts]"]),
    (run.Selection(test_names="%@writes"), ["[audit].[log@writes]"]),
    (run.Selection(exclude_test_names="%total%"), ["[tests].[sales.add_order@inserts]"]),
    (run.Selection(schemas="audit"), ["[audit].[log@writes]"]),
    (run.Selection(schemas="tests, audit", exclude_schemas="tests"), ["[audit].[log@writes]"]),
    (run.Selection(test_names="TESTS.SALES.TOTAL@SUMS"), ["[tests].[sales.total@sums]"]),
])
def test_given_a_selection_should_pick_tests_as_test_run_would(db, selection, expected):
    selected, _ = run.select_tests(run.list_tests(db), selection, run.shipped_tests(_SHIPPED_SCRIPT))

    assert [case.name for case in selected] == expected


def test_given_a_test_name_that_matches_nothing_should_return_it_as_unmatched(db):
    _, unmatched = run.select_tests(run.list_tests(db), run.Selection(test_names="tests.sales.total@sums|nothing%"),
                                    frozenset())

    assert unmatched == ["nothing%"]


def test_given_upstreams_tests_named_explicitly_should_still_leave_them_out(db):
    selected, _ = run.select_tests(run.list_tests(db), run.Selection(test_names="tests.stdev%"),
                                   run.shipped_tests(_SHIPPED_SCRIPT))

    assert selected == []


@pytest.mark.parametrize(("pattern", "name", "matches"), [
    ("tests.sales.[a-u]%", "sales.total@sums", True),    # a range, as LIKE reads it
    ("tests.sales.[a-c]%", "sales.total@sums", False),
    ("tests.sales.[a-c]%", "sales.-x", False),           # the dash is not a literal inside a range
    ("tests.sales.[^a-c]%", "sales.total@sums", True),
    ("tests.sales.[^t]%", "sales.total@sums", False),
    ("tests.sales.[-a]%", "sales.-x", True),             # a leading dash is literal
])
def test_given_a_like_bracket_should_read_a_range_as_sql_server_does(pattern, name, matches):
    case = run.TestCase(f"[tests].[{name}]", "tests", name, None)

    assert run.select_tests([case], run.Selection(test_names=pattern), frozenset())[0] == ([case] if matches else [])


def _cases(db, *names):
    return [case for case in run.list_tests(db) if case.name in names]


def test_given_a_passing_test_should_run_it_alone_and_record_its_info_messages(db):
    [result] = run.run_tests(db, _cases(db, "[tests].[sales.total@sums]"))

    assert db.ran == ["[tests].[sales.total@sums]"]
    assert (result.outcome, result.message) == ("passed", "")
    assert result.messages == ("Running [tests].[sales.total@sums]", "[PASS] Duration 0.0sec")


def test_given_a_failed_assertion_should_record_its_message_line_and_expected_and_actual_values():
    name = "[tests].[sales.total@sums]"
    db = _Database({name: _failed(name, 24, "total\r\nexpected: <10>\r\nbut was : <12>")})

    [result] = run.run_tests(db, _cases(db, name))

    assert (result.outcome, result.line, result.expected, result.actual) == ("failed", 24, "10", "12")
    assert result.message == "total\nexpected: <10>\nbut was : <12>"


def test_given_a_test_that_errors_should_record_an_error_with_the_database_message():
    name = "[tests].[sales.total@sums]"
    db = _Database({name: _errored(name, "Divide by zero error encountered.")})

    [result] = run.run_tests(db, _cases(db, name))

    assert (result.outcome, result.message, result.expected) == ("error", "Divide by zero error encountered.", None)


def test_given_a_driver_error_outside_test_run_should_record_it_as_an_error_in_one_line():
    name = "[tests].[sales.total@sums]"
    db = _Database({name: _DriverError("Communication link failure\n  (10054)", native_error=10054,
                                       sqlstate="08S01")})

    [result] = run.run_tests(db, _cases(db, name))

    assert (result.outcome, result.message) == ("error", "Communication link failure (10054)")


def test_given_tests_that_fail_should_run_each_once_and_continue_with_the_rest():
    first, second = "[tests].[sales.add_order@inserts]", "[tests].[sales.total@sums]"
    db = _Database({first: _failed(first, 3, "no row")})

    results = run.run_tests(db, _cases(db, first, second))

    assert db.ran == [first, second]
    assert [result.outcome for result in results] == ["failed", "passed"]


def test_given_limit_failed_should_stop_after_that_many_failures_and_skip_the_rest():
    first, second = "[tests].[sales.add_order@inserts]", "[tests].[sales.total@sums]"
    db = _Database({first: _errored(first, "boom")})

    results = run.run_tests(db, _cases(db, first, second), limit_failed=1)

    assert db.ran == [first]
    assert [(r.outcome, r.message) for r in results][1] == ("skipped", "not run: --limit-failed 1 was reached")


def test_given_a_test_that_leaves_a_transaction_open_should_roll_it_back_and_flag_it():
    name = "[tests].[sales.total@sums]"
    db = _Database({name: "open"})

    [result] = run.run_tests(db, _cases(db, name))

    assert (result.outcome, result.open_transaction, db.rolled_back, db.trancount) == ("passed", True, 1, 0)


def test_given_a_budget_should_give_each_test_the_time_left_and_record_a_timeout_as_an_error():
    first, second = "[tests].[sales.add_order@inserts]", "[tests].[sales.total@sums]"
    db = _Database({first: "slow"})
    times = iter([0.0, 0.0, 40.0, 40.0, 41.0, 41.0])

    results = run.run_tests(db, _cases(db, first, second), budget=100.0, clock=lambda: next(times))

    assert db.timeouts == [100, 60]
    assert (results[0].outcome, results[0].message) == ("error", "timed out after 40 s and was cancelled")
    assert results[1].outcome == "passed"


def test_given_the_budget_spent_should_skip_the_tests_left_without_running_them():
    first, second = "[tests].[sales.add_order@inserts]", "[tests].[sales.total@sums]"
    db = _Database()
    times = iter([0.0, 0.0, 100.0, 100.0])

    results = run.run_tests(db, _cases(db, first, second), budget=100.0, clock=lambda: next(times))

    assert db.ran == [first]
    assert (results[1].outcome, results[1].message) == ("skipped", "not run: the run's --timeout of 100 s ran out")


def test_given_a_local_folder_should_name_the_test_procedures_it_defines(tmp_path):
    folder = tmp_path / "Sales.SQLDatabase" / "tests" / "StoredProcedures"
    folder.mkdir(parents=True)
    (folder / "a.sql").write_text("CREATE PROCEDURE [tests].[sales.total@sums]\nAS\nSELECT 1", encoding="utf-8")
    (folder / "b.sql").write_text("create or alter proc tests.[sales.new@case] as select 1", encoding="utf-8")
    (tmp_path / "Sales.SQLDatabase" / "dbo.sql").write_text("CREATE PROCEDURE [dbo].[x] AS SELECT 1",
                                                            encoding="utf-8")
    # Upstream's test.test creates procedures in dynamic SQL; a string is not a definition.
    (folder / "c.sql").write_text("CREATE PROCEDURE [tests].[test.test] AS\nBEGIN\n"
                                  "\texec(N'create proc [tests].[temp-t-test.p1] as return 0;')\nEND", encoding="utf-8")

    assert run.local_tests(tmp_path / "Sales.SQLDatabase", run.Selection()) == frozenset(
        {"[tests].[sales.total@sums]", "[tests].[sales.new@case]", "[tests].[test.test]"})


def test_given_local_tests_missing_from_the_database_should_name_each_as_drift(db, tmp_path):
    local = frozenset({"[tests].[sales.total@sums]", "[tests].[sales.new@case]"})

    assert run.drift(local, run.list_tests(db)) == ["[tests].[sales.new@case]"]


def test_given_a_failed_test_should_keep_the_drivers_text_as_its_raw_messages():
    name = "[tests].[sales.total@sums]"
    db = _Database({name: _failed(name, 24, "total\r\nexpected: <10>\r\nbut was : <12>")})

    [result] = run.run_tests(db, _cases(db, name))

    assert result.messages == (f"{name} | FAILED | Line:    24 |  total", "expected: <10>", "but was : <12>",
                               "<Procedure:> [test].[run]")

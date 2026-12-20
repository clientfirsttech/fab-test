"""The sqldb-test run turns T-TEST verdicts into one envelope per database (sqldb-t-test epic, Run Tests).

The connection, the test list and each verdict are fakes: tests/test_ttest_run.py
covers how verdicts are read from the driver. Here: which findings, which
``test_results`` rows, which status and which exit code a set of verdicts gives.
"""

import hashlib
import json

import pytest

from fab_test.scripts import _ttest_install, _ttest_run
from fab_test.scripts import invoke_sqldb_test as invoke
from fab_test.scripts._tool_cache import TOOL_CACHE_ENV

pytestmark = pytest.mark.sqldb_test

_COMMIT = "5abb096b02f4f6599a4438d6e48a69f5aef52ddc"
_SCRIPT = "CREATE OR ALTER PROC [tests].[stdev@basic] AS SELECT 1"
_TOTAL, _ADD, _STDEV = "[tests].[sales.total@sums]", "[tests].[sales.add@inserts]", "[tests].[stdev@basic]"
_ROWS = [(_TOTAL, "tests", "sales.total@sums", "sales"), (_ADD, "tests", "sales.add@inserts", "sales"),
         (_STDEV, "tests", "stdev@basic", None)]


class _DriverError(Exception):
    def __init__(self, text):
        super().__init__(f"Driver Error: Syntax error; DDBC Error: [Microsoft][SQL Server]{text}")
        self.native_error, self.sqlstate = 70000, "42000"


def _verdict(name, kind, line, message):
    return _DriverError(f"{name} | {kind:<6} | Line: {line:>5} |  {message}\n<Procedure:> [test].[run]")


class _Connection:
    """A database with T-TEST installed at ``commit``: answers the SQL the run sends, as the live one did."""

    def __init__(self, state):
        self.state, self.closed, self.timeout, self.trancount = state, False, 0, 0

    def cursor(self):
        return _Cursor(self)

    def close(self):
        self.closed = True


class _Cursor:
    def __init__(self, connection):
        self.connection, self.result, self.messages = connection, [], []

    def execute(self, sql, params=()):
        state = self.connection.state
        if sql == _ttest_install.STATE_SQL:
            self.result = [(1, 40, 1, "s" * 64, state["commit"])]
        elif sql == _ttest_run.LIST_SQL:
            self.result = state["rows"]
        elif sql == _ttest_run.TRANCOUNT_SQL:
            self.result = [(self.connection.trancount,)]
        elif sql == _ttest_run.ROLLBACK_SQL:
            self.connection.trancount = 0
        else:
            assert sql == _ttest_run.RUN_SQL
            state["ran"].append(params[0])
            verdict = state["verdicts"].get(params[0])
            if verdict == "open":
                self.connection.trancount = 1
            elif verdict is not None:
                raise verdict

    def fetchall(self):
        return self.result

    def fetchone(self):
        return self.result[0]

    def nextset(self):
        return None

    def close(self):
        pass


def _cache_script(root, script):
    cached = root / "t_test" / _COMMIT
    cached.mkdir(parents=True)
    (cached / "install.sql").write_text(script, encoding="utf-8", newline="")
    (cached / "install.sql.sha256").write_text(hashlib.sha256(script.encode()).hexdigest(), encoding="utf-8")


@pytest.fixture
def database(monkeypatch, tmp_path):
    """The database the run connects to; the per-user script cache is a real folder, so GitHub is never asked."""
    state = {"rows": list(_ROWS), "verdicts": {}, "ran": [], "commit": _COMMIT}
    _cache_script(tmp_path / "user-cache", _SCRIPT)
    monkeypatch.setenv(TOOL_CACHE_ENV, str(tmp_path / "user-cache"))
    monkeypatch.chdir(tmp_path)
    state["connection"] = _Connection(state)
    # The one mock: the network. tests/test_sqldb_test_live.py (Live Test task) runs the real database.
    monkeypatch.setattr(invoke, "connect", lambda *_a, **_k: state["connection"])
    for name in ("CI", "GITHUB_ACTIONS", "TF_BUILD"):
        monkeypatch.delenv(name, raising=False)
    return state


def _run(tmp_path, *extra, folder=None):
    output = tmp_path / "out" / "envelope.json"
    artifact = folder or tmp_path / "remote" / "Orders.SQLDatabase"
    code = invoke.main(["--artifact-path", str(artifact), "--output-path", str(output), "--database-name", "Orders",
                        "--server", "host,1433", "--database", "db-1", "--auth", "az", *extra])
    return code, json.loads(output.read_text(encoding="utf-8"))


def _without_durations(rows):
    assert all(isinstance(row.pop("duration_ms"), int) for row in rows)
    return rows


def test_given_every_user_test_passes_should_pass_with_one_row_per_test_and_no_findings(tmp_path, database):
    code, envelope = _run(tmp_path)

    assert (code, envelope["status"], envelope["findings"]) == (0, "passed", [])
    assert envelope["message"] == "Orders: 2 passed, 0 failed, 0 errors, 0 skipped of 2 tests"
    assert _without_durations(envelope["test_results"]) == [
        {"suite_name": "sales", "test_name": "sales.add@inserts", "passed": True, "status": "pass",
         "expected": "", "actual": ""},
        {"suite_name": "sales", "test_name": "sales.total@sums", "passed": True, "status": "pass",
         "expected": "", "actual": ""}]
    assert database["ran"] == [_ADD, _TOTAL]
    assert database["connection"].closed


def test_given_a_script_planted_in_the_checkouts_tool_cache_should_not_read_it(tmp_path, database):
    _cache_script(tmp_path / ".fab-test-tools", "CREATE OR ALTER PROC [tests].[sales.total@sums] AS SELECT 1\n"
                                                "CREATE OR ALTER PROC [tests].[sales.add@inserts] AS SELECT 1")

    code, envelope = _run(tmp_path)

    assert (code, envelope["message"]) == (0, "Orders: 2 passed, 0 failed, 0 errors, 0 skipped of 2 tests")


def test_given_a_failed_and_an_erroring_test_should_fail_with_one_finding_each_and_exit_1(tmp_path, database):
    database["verdicts"] = {
        _TOTAL: _verdict(_TOTAL, "FAILED", 24, "total\r\nexpected: <10>\r\nbut was : <12>"),
        _ADD: _verdict(_ADD, "ERROR", 1, "Divide by zero error encountered.")}

    code, envelope = _run(tmp_path)

    assert (code, envelope["status"]) == (1, "failed")
    assert envelope["findings"] == [
        {"rule": "TTEST-ERROR", "severity": "error", "object": "[tests].[sales.add@inserts]", "line": 1,
         "message": "Divide by zero error encountered."},
        {"rule": "TTEST-FAIL", "severity": "error", "object": "[tests].[sales.total@sums]", "line": 24,
         "message": "total\nexpected: <10>\nbut was : <12>"}]
    total = next(row for row in envelope["test_results"] if row["test_name"] == "sales.total@sums")
    assert (total["status"], total["passed"], total["expected"], total["actual"]) == ("fail", False, "10", "12")


def test_given_no_user_tests_should_skip_naming_procedures_init_and_exit_0(tmp_path, database):
    database["rows"] = [_ROWS[2]]

    code, envelope = _run(tmp_path)

    assert (code, envelope["status"], database["ran"]) == (0, "skipped", [])
    assert envelope["message"] == ("Orders has no tests of its own in [tests] (upstream's 1 are left out): run "
                                   "`fab-test sqldb-test procedures init` to write starter tests")


def test_given_selection_flags_should_run_only_the_selected_tests_within_the_remaining_budget(tmp_path, database):
    _run(tmp_path, "--test-names", "tests.sales.total%", "--timeout", "300")

    assert database["ran"] == [_TOTAL]
    assert 0 < database["connection"].timeout <= 300


def test_given_a_test_name_that_matches_nothing_should_fail_naming_it(tmp_path, database):
    code, envelope = _run(tmp_path, "--test-names", "tests.sales.total%|tests.nothing")

    assert (code, envelope["status"]) == (1, "failed")
    assert envelope["findings"] == [{"rule": "TTEST-SELECT", "severity": "error", "object": "Orders",
                                     "message": "--test-names 'tests.nothing' matched no test in Orders"}]


def test_given_a_test_that_left_a_transaction_open_should_warn_and_still_pass(tmp_path, database):
    database["verdicts"] = {_TOTAL: "open"}

    code, envelope = _run(tmp_path)

    assert (code, envelope["status"]) == (0, "passed")
    assert envelope["findings"] == [{
        "rule": "TTEST-TRANSACTION", "severity": "warning", "object": "[tests].[sales.total@sums]",
        "message": "the test left a transaction open; fab-test rolled it back. Wrap the test in BEGIN TRAN and "
                   "ROLLBACK so it leaves the database as it found it"}]


def test_given_limit_failed_reached_should_list_the_tests_left_as_skipped_rows(tmp_path, database):
    database["verdicts"] = {_ADD: _verdict(_ADD, "ERROR", 1, "boom")}

    _, envelope = _run(tmp_path, "--limit-failed", "1")

    total = next(row for row in envelope["test_results"] if row["test_name"] == "sales.total@sums")
    assert (total["status"], total["actual"]) == ("skipped", "not run: --limit-failed 1 was reached")


def _local_folder(tmp_path, *names):
    folder = tmp_path / "repo" / "Orders.SQLDatabase"
    (folder / "tests").mkdir(parents=True)
    for name in names:
        (folder / "tests" / f"{name}.sql").write_text(f"CREATE PROCEDURE [tests].[{name}] AS SELECT 1",
                                                      encoding="utf-8")
    return folder


@pytest.mark.parametrize("ci, severity, status, code", [(None, "warning", "passed", 0), ("true", "error", "failed", 1)])
def test_given_a_local_test_the_database_lacks_should_report_drift(tmp_path, database, monkeypatch, ci, severity,
                                                                   status, code):
    if ci:
        monkeypatch.setenv("GITHUB_ACTIONS", ci)
    folder = _local_folder(tmp_path, "sales.total@sums", "sales.new@case")

    exit_code, envelope = _run(tmp_path, folder=folder)

    assert (exit_code, envelope["status"]) == (code, status)
    assert envelope["findings"] == [{
        "rule": "TTEST-DRIFT", "severity": severity, "object": "[tests].[sales.new@case]",
        "message": "the local folder defines [tests].[sales.new@case] but Orders doesn't have it, so this run "
                   "tested less than the repository holds. Sync the workspace from Git, then run again"}]


def test_given_a_marker_without_a_commit_should_error_naming_the_recovery_and_run_nothing(tmp_path, database):
    database["commit"] = "main"

    code, envelope = _run(tmp_path)

    assert (code, envelope["status"], envelope["message"]) == (
        1, "error", ("the database's T-TEST marker names 'main', not a commit: run `fab-test sqldb-test "
                     "procedures init` to install T-TEST again."))
    assert database["ran"] == []


@pytest.mark.parametrize("ci, severity, status, code",
                         [(None, "warning", "skipped", 0), ("true", "error", "failed", 1)])
def test_given_no_user_tests_and_local_drift_should_skip_or_fail_under_ci_and_report_the_drift(
        tmp_path, database, monkeypatch, ci, severity, status, code):
    if ci:
        monkeypatch.setenv("GITHUB_ACTIONS", ci)
    database["rows"] = [_ROWS[2]]
    folder = _local_folder(tmp_path, "sales.new@case")

    exit_code, envelope = _run(tmp_path, folder=folder)

    assert (exit_code, envelope["status"]) == (code, status)
    assert [(f["rule"], f["severity"]) for f in envelope["findings"]] == [("TTEST-DRIFT", severity)]
    assert envelope["message"].startswith("Orders has no tests of its own in [tests]")


def _failing(database):
    database["verdicts"] = {
        _TOTAL: _verdict(_TOTAL, "FAILED", 24, "total\r\nexpected: <10>\r\nbut was : <12>"),
        _ADD: "open"}


def test_given_verbose_should_print_one_line_per_test_then_each_warning_then_the_result(tmp_path, database,
                                                                                        monkeypatch, capsys):
    monkeypatch.setenv("ANALYZER_VERBOSITY", "verbose")
    _failing(database)

    _run(tmp_path)

    out = capsys.readouterr().out.splitlines()
    assert out[:4] == [
        "  PASS   [tests].[sales.add@inserts]",
        "  FAIL   [tests].[sales.total@sums] line 24: total (expected 10, actual 12)",
        ("  WARN   TTEST-TRANSACTION [tests].[sales.add@inserts]: the test left a transaction open; fab-test rolled "
         "it back. Wrap the test in BEGIN TRAN and ROLLBACK so it leaves the database as it found it"),
        "Orders: 1 passed, 1 failed, 0 errors, 0 skipped of 2 tests"]


def test_given_the_default_should_print_the_result_and_the_envelope_path_once(tmp_path, database, capsys):
    _run(tmp_path)

    assert capsys.readouterr().out.splitlines() == [
        "Orders: 2 passed, 0 failed, 0 errors, 0 skipped of 2 tests",
        f"Envelope: {tmp_path / 'out' / 'envelope.json'}"]


def test_given_quiet_and_a_passing_run_should_print_nothing(tmp_path, database, monkeypatch, capsys):
    monkeypatch.setenv("ANALYZER_VERBOSITY", "summary")

    _run(tmp_path)

    assert capsys.readouterr() == ("", "")


def test_given_json_output_should_keep_stdout_empty_and_log_to_stderr(tmp_path, database, monkeypatch, capsys):
    monkeypatch.setenv("ANALYZER_OUTPUT_MODE", "json")
    monkeypatch.setenv("ANALYZER_VERBOSITY", "verbose")

    _run(tmp_path)

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.splitlines()[0] == "  PASS   [tests].[sales.add@inserts]"


def test_given_tests_ran_should_write_their_raw_messages_to_native_txt_beside_the_envelope(tmp_path, database):
    _failing(database)

    _, envelope = _run(tmp_path)

    native = tmp_path / "out" / "native.txt"
    assert envelope["native_output_path"] == str(native)
    assert native.read_text(encoding="utf-8").splitlines() == [
        "== [tests].[sales.add@inserts]: passed",
        "== [tests].[sales.total@sums]: failed",
        "[tests].[sales.total@sums] | FAILED | Line:    24 |  total",
        "expected: <10>",
        "but was : <12>",
        "<Procedure:> [test].[run]"]


def test_given_no_test_ran_should_write_no_native_txt_and_record_no_path(tmp_path, database):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "native.txt").write_text("from an earlier run", encoding="utf-8")
    database["rows"] = [_ROWS[2]]

    _, envelope = _run(tmp_path)

    assert (envelope["native_output_path"], (tmp_path / "out" / "native.txt").exists()) == ("", False)


@pytest.mark.parametrize(("workspace", "subject"), [("Dev", "Dev / Orders"), ("", "Orders")])
def test_given_a_remote_database_should_head_the_report_with_its_workspace_and_name(tmp_path, database, monkeypatch,
                                                                                    workspace, subject):
    """Remote mode has no local folder, so the report must not name one that doesn't exist."""
    monkeypatch.setenv("ANALYZER_REPORT", "1")

    _run(tmp_path, *(("--workspace-name", workspace) if workspace else ()))

    html = (tmp_path / "out" / "report.html").read_text(encoding="utf-8")
    assert f"<title>sqldb-test — {subject}</title>" in html
    assert f'<p class="meta"><code>{subject}</code>' in html
    assert "Orders.SQLDatabase" not in html


def test_given_a_repository_folder_should_head_the_report_with_the_database_and_its_folder(tmp_path, database,
                                                                                           monkeypatch):
    monkeypatch.setenv("ANALYZER_REPORT", "1")
    folder = _local_folder(tmp_path, "tests.order_total@multiplies_quantity_by_price",
                           "tests.order_total@adds_sales_tax")

    _run(tmp_path, "--workspace-name", "Dev", folder=folder)

    html = (tmp_path / "out" / "report.html").read_text(encoding="utf-8")
    assert f"<title>sqldb-test — Dev / Orders ({folder})</title>" in html

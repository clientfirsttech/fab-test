"""sqldb-test telemetry: its table and type, each test's verdict, and no connection detail (sqldb-t-test epic).

The envelope comes from the real wrapper over the fake connection in
tests/test_sqldb_test_run.py, so the test sees what a run would ship.
"""

import json

import pytest

from fab_test.scripts.fab_test_telemetry import _send_telemetry, _telemetry_table
from tests.test_sqldb_test_run import _ADD, _TOTAL, _run, _verdict, database  # noqa: F401 -- fixture

pytestmark = [pytest.mark.sqldb_test, pytest.mark.telemetry]


class _Sink:
    def __init__(self):
        self.records: list[tuple[str, dict]] = []

    def add(self, table, payload):
        self.records.append((table, payload))


class _EnabledArgs:
    def __init__(self):
        self.telemetry, self.mode, self.output_format, self.environment = True, "service", "text", ""
        self.file_config = {"telemetry": {"eventhouse": {"uri": "https://trd-x.z9.kusto.fabric.microsoft.com",
                                                         "database": "fabric_ops"}}}


def _shipped(tmp_path, database):  # noqa: F811 -- the fixture, by name
    database["verdicts"] = {_TOTAL: _verdict(_TOTAL, "FAILED", 24, "total\r\nexpected: <10>\r\nbut was : <12>")}
    _, envelope = _run(tmp_path)
    sink = _Sink()
    _send_telemetry("sqldb_test", tmp_path / "Orders.SQLDatabase", {**envelope, "mode": "service"}, _EnabledArgs(),
                    sink=sink)
    [(table, payload)] = sink.records
    return table, payload


def test_given_a_sqldb_test_run_should_ship_to_the_dynamic_table_typed_and_moded(tmp_path, database):  # noqa: F811
    table, payload = _shipped(tmp_path, database)

    assert table == _telemetry_table("sqldb_test") == "fabric_dynamic_analysis"
    assert (payload["artifact_type"], payload["analyzer"], payload["mode"], payload["status"]) == (
        "SQLDatabase", "sqldb_test", "service", "failed")


def test_given_a_sqldb_test_run_should_ship_each_tests_verdict_and_duration(tmp_path, database):  # noqa: F811
    _, payload = _shipped(tmp_path, database)

    rows = payload["results"]["test_results"]
    assert sorted((row["test_name"], row["status"]) for row in rows) == [
        (_ADD.split("].[")[1].rstrip("]"), "pass"), (_TOTAL.split("].[")[1].rstrip("]"), "fail")]
    assert (payload["error_count"], isinstance(payload["results"]["duration_ms"], int)) == (1, True)


def test_given_a_sqldb_test_run_should_ship_no_server_or_database_connection_detail(tmp_path, database):  # noqa: F811
    _, shipped = _shipped(tmp_path, database)

    text = json.dumps(shipped)
    assert ("host,1433" in text, "db-1" in text, "Server=" in text) == (False, False, False)

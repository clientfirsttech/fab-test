"""Registration of the sqldb-test analyzer behind its feature flag (tasks/sqldb-t-test-epic.md).

Scope
-----
While ``FAB_TEST_ENABLE_SQLDB_TEST`` is off, test_feature_flags.py covers the
stub. Here the flag is on: the real subcommand parses its flags, routes the
``SQLDatabase`` type, and builds a command that writes the standard envelope
path. test_analyzer_contract_parity.py checks the remaining touch points.

No database or credential is touched; the live path is
tests/test_sqldb_test_live.py (Live Test task, blocked on the example repository).

    pytest -m sqldb_test tests/test_sqldb_test_registration.py
"""

import argparse
import itertools
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from fab_test.scripts import _feature_flags as flags
from fab_test.scripts import fab_test_registry as registry
from fab_test.scripts._command_builders import build_command
from fab_test.scripts._target import parse_target
from fab_test.scripts.fab_test_parser import build_parser

pytestmark = pytest.mark.sqldb_test


@pytest.fixture
def _enabled(monkeypatch):
    monkeypatch.setenv(flags.env_var("sqldb_test"), "1")


def _subcommand(name: str) -> argparse.ArgumentParser:
    subs = next(a for a in build_parser()._actions if isinstance(a, argparse._SubParsersAction))
    return subs.choices[name]


@pytest.mark.parametrize("spelling", ["sqldb-test", "t-test", "sqldb_test"])
def test_given_the_flag_on_should_register_a_real_parser_under_every_spelling(_enabled, spelling):
    assert not isinstance(_subcommand(spelling), flags._DisabledFeatureParser)


def test_given_the_flag_off_should_answer_t_test_with_the_flag_to_set(monkeypatch, capsys):
    monkeypatch.setenv(flags.env_var("sqldb_test"), "0")

    with pytest.raises(SystemExit) as exc:
        build_parser().parse_args(["t-test"])

    assert exc.value.code == 2
    assert "sqldb-test is not enabled in this release. Set FAB_TEST_ENABLE_SQLDB_TEST=1" in capsys.readouterr().err


def test_given_service_flags_should_parse_workspace_auth_interactive_and_all(_enabled):
    args = build_parser().parse_args(
        ["sqldb-test", "--workspace", "Dev", "--auth", "az", "--interactive", "--all"]
    )

    assert (args.workspace_id, args.sqldb_test_auth, args.interactive, args.all_items) == ("Dev", "az", True, True)


def test_given_no_auth_flag_should_leave_the_choice_to_the_credential_chain(_enabled):
    assert build_parser().parse_args(["sqldb-test"]).sqldb_test_auth == ""


def test_given_an_unknown_auth_choice_should_exit_2_naming_the_choices(_enabled, capsys):
    with pytest.raises(SystemExit) as exc:
        build_parser().parse_args(["sqldb-test", "--auth", "browser"])

    assert exc.value.code == 2
    # Python 3.12.8+ prints argparse's choices without quotes; older versions quote them.
    assert re.search(r"invalid choice: 'browser' \(choose from '?az'?, '?service-principal'?\)",
                     capsys.readouterr().err)


def test_given_no_export_should_not_offer_keep_export(_enabled, capsys):
    """A SQL database is tested in place; --keep-export would promise an export that never happens."""
    with pytest.raises(SystemExit) as exc:
        build_parser().parse_args(["sqldb-test", "--keep-export"])

    assert exc.value.code == 2
    assert "unrecognized arguments: --keep-export" in capsys.readouterr().err


def test_given_a_workspace_target_should_resolve_the_sqldatabase_type():
    target = parse_target("Dev.Workspace/Orders.SQLDatabase")

    assert (target.scope, target.type, target.name) == ("workspace", "SQLDatabase", "Orders")


@pytest.mark.parametrize(("enabled", "expected"), [("1", ("sqldb_test",)), ("0", ())])
def test_given_a_sqldatabase_folder_should_route_to_sqldb_test_only_when_enabled(monkeypatch, enabled, expected):
    monkeypatch.setenv(flags.env_var("sqldb_test"), enabled)

    assert registry.applicable_analyzers(Path("Orders.SQLDatabase")) == expected


def test_given_a_report_target_should_refuse_it_naming_what_sqldb_test_reads(_enabled):
    message = registry.unsupported_type_error("sqldb_test", parse_target("Sales.Report"))

    assert message.startswith("sqldb_test reads SQLDatabase artifacts; 'Sales.Report' is a Report.")


def test_given_an_artifact_should_build_a_command_writing_the_standard_envelope_path(_enabled, tmp_path):
    artifact = tmp_path / "Orders.SQLDatabase"

    command = build_command("sqldb_test", artifact, build_parser().parse_args(["sqldb-test"]), tmp_path / "out")

    expected = tmp_path / "out" / "sqldb_test" / "Orders" / "envelope.json"
    assert command[command.index("--output-path") + 1] == str(expected)
    assert command[command.index("--artifact-path") + 1] == str(artifact)


def test_given_a_database_that_could_not_be_resolved_should_report_why_as_an_error_finding(tmp_path):
    output = tmp_path / "envelope.json"

    result = subprocess.run(
        [sys.executable, "-m", "fab_test.scripts.invoke_sqldb_test",
         "--artifact-path", str(tmp_path / "Ledger.SQLDatabase"), "--output-path", str(output),
         "--database-name", "Ledger", "--problem", "No SQL database named 'Ledger' in workspace w."],
        capture_output=True, text=True, check=False,
    )

    envelope = json.loads(output.read_text(encoding="utf-8"))
    assert result.returncode == 1
    assert (envelope["status"], envelope["message"]) == ("failed", "No SQL database named 'Ledger' in workspace w.")
    assert envelope["findings"] == [{"rule": "TTEST-TARGET", "severity": "error", "object": "Ledger",
                                     "message": "No SQL database named 'Ledger' in workspace w."}]


def test_given_a_resolved_database_should_pass_where_to_connect_to_the_wrapper(_enabled, tmp_path):
    from fab_test.scripts._sqldb_run import Database

    artifact = tmp_path / "Orders.SQLDatabase"
    args = build_parser().parse_args(["sqldb-test"])
    args.sqldb_test_databases = {artifact: Database("Orders", "id-1", "srv.fabric", "db-1", workspace="Dev")}

    command = build_command("sqldb_test", artifact, args, tmp_path / "out")

    assert command[command.index("--database-name"):] == [
        "--database-name", "Orders", "--item-id", "id-1", "--server", "srv.fabric", "--database", "db-1",
        "--workspace-name", "Dev"]


def test_given_no_resolved_server_should_write_an_error_envelope_and_exit_1(tmp_path):
    """Run alone, the wrapper has nothing to connect to; it never passes having tested nothing."""
    output = tmp_path / "envelope.json"

    result = subprocess.run(
        [sys.executable, "-m", "fab_test.scripts.invoke_sqldb_test",
         "--artifact-path", str(tmp_path / "Orders.SQLDatabase"), "--output-path", str(output)],
        capture_output=True, text=True, check=False,
    )

    envelope = json.loads(output.read_text(encoding="utf-8"))
    assert result.returncode == 1
    assert (envelope["analyzer"], envelope["status"]) == ("sqldb_test", "error")
    assert envelope["message"] == ("no server or database for Orders: run `fab-test sqldb-test`, "
                                   "which resolves them from Fabric")
    assert envelope["started_at"]


def test_given_test_selection_flags_should_parse_them_and_pass_them_to_the_runner(_enabled, tmp_path):
    from fab_test.scripts._sqldb_run import Database

    args = build_parser().parse_args(
        ["sqldb-test", "--test-names", "tests.sales%", "--exclude-test-names", "%slow%", "--schemas", "tests,audit",
         "--exclude-schemas", "audit", "--limit-failed", "3"])
    folder = tmp_path / "Sales.SQLDatabase"
    args.sqldb_test_databases = {folder: Database("Sales", "id-1", "host,1433", "db-1")}

    command = build_command("sqldb_test", folder, args, tmp_path / "out")

    flags_passed = dict(itertools.pairwise(command))
    assert [flags_passed[flag] for flag in ("--test-names", "--exclude-test-names", "--schemas", "--exclude-schemas",
                                            "--limit-failed")] == ["tests.sales%", "%slow%", "tests,audit", "audit",
                                                                   "3"]


def test_given_no_limit_failed_flag_should_leave_it_unset_so_the_config_can_fill_it(_enabled):
    """None, not 0: an explicit --limit-failed 0 must win over fab-test.yml (test_sqldb_test_aggregate.py)."""
    assert build_parser().parse_args(["sqldb-test"]).sqldb_test_limit_failed is None

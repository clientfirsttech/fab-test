"""`fab-test sqldb-test procedures init` (sqldb-t-test epic, Procedures Init; aidd-command-grammar).

The SQL project is a real folder under tmp_path. Discovery, the connection,
the script fetch and the install are stubbed; the install engine has its own
tests (test_ttest_install.py) and the live path is tests/test_sqldb_test_live.py.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from fab_test.scripts import _feature_flags as flags
from fab_test.scripts import _sqldb_procedures as procedures
from fab_test.scripts._sqldb_run import Database
from fab_test.scripts._tool_cache import user_tool_cache
from fab_test.scripts._ttest_install import TTestInstallError
from fab_test.scripts._ttest_script import InstallScript
from fab_test.scripts.fab_test_parser import build_parser

pytestmark = pytest.mark.sqldb_test

_STARTER = """CREATE PROCEDURE [tests].[dbo.Orders@exists]
AS
BEGIN
    SET NOCOUNT ON;
    -- Starter written by fab-test sqldb-test procedures init: replace it with real assertions.
    -- How to write T-TEST tests: https://github.com/uratol/t-test/blob/master/.github/skills/t-test/SKILL.md
    EXEC test.assert_object_exists @message = N'dbo.Orders exists', @object_name = N'[dbo].[Orders]';
END
"""


def _project(root: Path, name: str = "Sales") -> Path:
    folder = root / f"{name}.SQLDatabase"
    (folder / "dbo" / "Tables").mkdir(parents=True)
    (folder / "dbo" / "Tables" / "Orders.sql").write_text("CREATE TABLE [dbo].[Orders] (id int);\n", encoding="utf-8")
    (folder / "dbo" / "Views").mkdir()
    (folder / "dbo" / "Views" / "Totals.sql").write_text("create view dbo.Totals as select 1 as x\n", encoding="utf-8")
    (folder / "test" / "StoredProcedures").mkdir(parents=True)
    (folder / "test" / "StoredProcedures" / "run.sql").write_text("CREATE PROCEDURE [test].[run] AS SELECT 1\n",
                                                                  encoding="utf-8")
    (folder / "tests" / "StoredProcedures").mkdir(parents=True)
    (folder / "tests" / "StoredProcedures" / "dbo.Totals@sums.sql").write_text(
        "CREATE PROCEDURE [tests].[dbo.Totals@sums] AS SELECT 1\n", encoding="utf-8")
    return folder


def test_given_a_project_should_write_a_starter_only_for_untested_user_objects(tmp_path):
    folder = _project(tmp_path)

    assert procedures.starter_files(folder) == {
        folder / "tests" / "StoredProcedures" / "dbo.Orders@exists.sql": _STARTER}


def test_given_every_object_tested_should_write_nothing(tmp_path):
    folder = _project(tmp_path)
    (folder / "tests" / "StoredProcedures" / "orders.sql").write_text(
        "CREATE   PROC [tests].[dbo.Orders@totals]\nAS SELECT 1\n", encoding="utf-8")

    assert procedures.starter_files(folder) == {}


@pytest.fixture
def stubs(monkeypatch, tmp_path):
    """One database, Sales, resolved and reachable; records connects, installs and closes."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(flags.env_var("sqldb_test"), "1")
    for var in ("CI", "GITHUB_ACTIONS", "TF_BUILD", "ANALYZER_VERBOSITY"):
        monkeypatch.delenv(var, raising=False)
    folder = _project(tmp_path)
    state = {"databases": {folder: Database("Sales", "id-1", "srv,1433", "db-1")}, "installs": [], "action": "install"}

    class _Connection:
        def close(self):
            state["closed"] = True

    def _install(connection, script, *, dry_run=False):
        state["installs"].append((script.commit, dry_run))
        if isinstance(state["action"], Exception):
            raise state["action"]
        return state["action"]

    monkeypatch.setattr(procedures, "_databases", lambda args: state["databases"])
    monkeypatch.setattr(procedures, "sql_identity", lambda *a, **k: "identity")
    monkeypatch.setattr(procedures, "connect", lambda *a, **k: _Connection())
    state["cache_roots"] = []
    monkeypatch.setattr(procedures, "fetch_install_script",
                        lambda root: state["cache_roots"].append(root)
                        or InstallScript(state.get("script", "GO"), "s" * 64, "c" * 40))
    monkeypatch.setattr(procedures, "install_ttest", _install)
    state["folder"] = folder
    return state


def _init(*argv: str) -> int:
    args, unknown = build_parser().parse_known_args(["sqldb-test", "procedures", "init", "--workspace", "Dev", *argv])
    return procedures.procedures_main(args, unknown)



@pytest.mark.parametrize("install", ["yes", "no"])
def test_given_t_tests_own_tests_in_the_folder_should_not_count_them_as_kept(stubs, capsys, tmp_path, install):
    """A synced Git folder holds the tests T-TEST ships; only the user's own tests are kept."""
    (stubs["folder"] / "tests" / "StoredProcedures" / "test.assert_equals@passes.sql").write_text(
        "CREATE OR ALTER PROCEDURE [tests].[test.assert_equals@passes] AS SELECT 1\n", encoding="utf-8")
    stubs["script"] = "CREATE OR ALTER PROCEDURE [tests].[test.assert_equals@passes] AS SELECT 1\nGO"
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({"Sales.install": install}), encoding="utf-8")

    code = _init("--answers", str(answers))

    assert code == 0
    assert "1 starter test written, 1 kept" in capsys.readouterr().out

def test_given_init_should_install_write_starters_and_name_the_next_step(stubs, capsys):
    code = _init()

    out = capsys.readouterr().out
    assert (code, stubs["installs"], stubs.get("closed")) == (0, [("c" * 40, False)], True)
    assert (stubs["folder"] / "tests" / "StoredProcedures" / "dbo.Orders@exists.sql").read_text(
        encoding="utf-8") == _STARTER
    assert "Sales: T-TEST installed (commit cccccccccccc); 1 starter test written, 1 kept" in out
    assert "Commit T-TEST's objects from Fabric Source control" in out
    assert out.rstrip().endswith("Next: fab-test sqldb-test procedures lint")


def test_given_init_should_fetch_install_sql_into_the_per_user_cache_never_the_checkout(stubs):
    assert _init() == 0

    assert stubs["cache_roots"] == [user_tool_cache()]


def test_given_quiet_should_print_one_result_line_per_database(stubs, capsys):
    assert _init("-q") == 0
    assert capsys.readouterr().out == f"procedures installed added=1 kept=1 {stubs['folder']}\n"


def test_given_json_should_print_one_document_with_next(stubs, capsys):
    assert _init("--format", "json") == 0

    document = json.loads(capsys.readouterr().out)
    assert document["databases"] == [{"database": "Sales", "folder": str(stubs["folder"]), "install": "install",
                                      "added": [str(stubs["folder"] / "tests" / "StoredProcedures" /
                                                    "dbo.Orders@exists.sql")], "kept": 1, "problem": None}]
    assert document["next"] == "fab-test sqldb-test procedures lint"


def test_given_dry_run_should_plan_the_install_and_write_no_file(stubs, capsys):
    stubs["action"] = "upgrade"

    assert _init("--dry-run", "-q") == 0
    assert stubs["installs"] == [("c" * 40, True)]
    assert not (stubs["folder"] / "tests" / "StoredProcedures" / "dbo.Orders@exists.sql").exists()
    assert capsys.readouterr().out == f"procedures would-upgrade added=1 kept=1 {stubs['folder']}\n"


def test_given_an_existing_starter_should_keep_it_unless_forced(stubs):
    starter = stubs["folder"] / "tests" / "StoredProcedures" / "dbo.Orders@exists.sql"
    starter.write_text("CREATE PROCEDURE [tests].[dbo.Orders@exists] AS SELECT 2\n", encoding="utf-8")

    _init()
    assert starter.read_text(encoding="utf-8").endswith("AS SELECT 2\n")


def test_given_a_database_that_could_not_be_resolved_should_exit_1_without_connecting(stubs, capsys):
    stubs["databases"] = {stubs["folder"]: Database("Sales", problem="No SQL database named 'Sales' in workspace w.")}

    assert _init() == 1
    assert stubs["installs"] == []
    assert "✗ Sales: No SQL database named 'Sales' in workspace w." in capsys.readouterr().err


def test_given_an_install_that_fails_should_exit_1_with_its_sentence_and_write_no_starter(stubs, capsys):
    stubs["action"] = TTestInstallError("this identity may not install T-TEST (error 262: denied). Add it to db_owner.")

    assert _init() == 1
    assert "✗ Sales: this identity may not install T-TEST (error 262: denied)." in capsys.readouterr().err
    assert not (stubs["folder"] / "tests" / "StoredProcedures" / "dbo.Orders@exists.sql").exists()


def test_given_questions_should_print_them_without_connecting(stubs, capsys):
    assert _init("--questions", "--format", "json") == 0

    document = json.loads(capsys.readouterr().out)
    assert document["questions"] == [
        {"id": "Sales.install", "question": "Install or upgrade T-TEST in Sales?", "suggested": "yes",
         "needs_human": False},
        {"id": "Sales.starters", "question": "Write starter tests for these untested objects?",
         "suggested": ["dbo.Orders"], "needs_human": False}]
    assert stubs["installs"] == []


def test_given_answers_that_decline_should_skip_that_step(stubs, tmp_path):
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({"Sales.install": "no", "Sales.starters": []}), encoding="utf-8")

    assert _init("--answers", str(answers), "-q") == 0
    assert stubs["installs"] == []
    assert not (stubs["folder"] / "tests" / "StoredProcedures" / "dbo.Orders@exists.sql").exists()


def test_given_a_flag_of_the_run_should_refuse_naming_the_run(tmp_path):
    env = {**os.environ, flags.env_var("sqldb_test"): "1"}

    result = subprocess.run([sys.executable, "-m", "fab_test.scripts.fab_test", "sqldb-test", "procedures", "init",
                             "--report"], capture_output=True, text=True, env=env, cwd=tmp_path, check=False)

    assert result.returncode == 2
    assert ("--report: procedures init doesn't take it; it's a flag of the run: fab-test sqldb-test --report"
            in result.stderr)

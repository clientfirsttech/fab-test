"""``fab-test sqldb-test procedures lint``: offline checks of the local T-TEST procedures (sqldb-t-test epic).

Real folders under tmp_path and the real CLI parser; no database and no Fabric
call. Upstream's own tests are named by install.sql at the reviewed commit,
read from a real per-user cache folder, so GitHub is never asked here.
"""

import hashlib
import json

import pytest

from fab_test.scripts import _feature_flags as flags
from fab_test.scripts import _sqldb_procedures as procedures
from fab_test.scripts._sqldb_lint import reviewed_commit
from fab_test.scripts._tool_cache import TOOL_CACHE_ENV
from fab_test.scripts.fab_test_parser import build_parser

pytestmark = pytest.mark.sqldb_test

_SHIPPED = ("CREATE OR ALTER PROCEDURE [tests].[stdev@basic] AS SELECT 1\n"
            "CREATE OR ALTER PROCEDURE [tests].[test.assert_equals] AS SELECT 1\n")
_GOOD = "CREATE PROCEDURE [tests].[dbo.Orders@totals]\nAS\nBEGIN\n    EXEC test.assert_equals 1, 1;\nEND\n"


@pytest.fixture
def project(tmp_path, monkeypatch):
    """One database folder, Sales, with a dbo.Orders table, plus a cached install.sql naming upstream's tests."""
    monkeypatch.setenv(flags.env_var("sqldb_test"), "1")
    for var in ("CI", "GITHUB_ACTIONS", "TF_BUILD", "ANALYZER_VERBOSITY"):
        monkeypatch.delenv(var, raising=False)
    cache = tmp_path / "cache" / "t_test" / reviewed_commit()
    cache.mkdir(parents=True)
    (cache / "install.sql").write_text(_SHIPPED, encoding="utf-8", newline="")
    (cache / "install.sql.sha256").write_text(hashlib.sha256(_SHIPPED.encode()).hexdigest(), encoding="utf-8")
    monkeypatch.setenv(TOOL_CACHE_ENV, str(tmp_path / "cache"))
    folder = tmp_path / "src" / "Sales.SQLDatabase"
    (folder / "dbo" / "Tables").mkdir(parents=True)
    (folder / "dbo" / "Tables" / "Orders.sql").write_text("CREATE TABLE [dbo].[Orders] (Id int)\n", encoding="utf-8")
    (folder / ".platform").write_text(json.dumps({"metadata": {"type": "SQLDatabase", "displayName": "Sales"}}),
                                      encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return folder


def _write(folder, name, text):
    path = folder / "tests" / "StoredProcedures" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _lint(*argv):
    args, unknown = build_parser().parse_known_args(["sqldb-test", "procedures", "lint", "--artifact-dir", "src",
                                                      *argv])
    return procedures.procedures_main(args, unknown)


def _payload(capsys, *argv):
    code = _lint("--format", "json", *argv)
    return code, json.loads(capsys.readouterr().out)


def test_given_good_tests_and_upstreams_own_should_pass_and_name_the_run_next(project, capsys):
    _write(project, "dbo.Orders@totals.sql", _GOOD)
    _write(project, "stdev@basic.sql", "CREATE PROCEDURE [tests].[stdev@basic] AS SELECT 1\n")
    _write(project, "test.assert_equals.sql", "CREATE PROCEDURE [tests].[test.assert_equals] AS SELECT 1\n")

    code, payload = _payload(capsys)

    assert (code, payload["ok"], payload["next"]) == (0, True, 'fab-test sqldb-test --artifact-dir src')
    assert [(p["database"], p["ok"], p["checked"], p["problems"]) for p in payload["procedures"]] == [
        ("Sales", True, 1, [])]


@pytest.mark.parametrize(("name", "text", "rule", "message"), [
    ("Orders.sql", "CREATE PROCEDURE [tests].[Orders] AS SELECT 1\n", "PROC-NAME",
     ("[tests].[Orders] isn't named [tests].[<schema>.<object>@<case>], so T-TEST can't tell which object it "
     "tests: rename it, e.g. [tests].[dbo.Orders@<case>]")),
    ("dbo.Orders.sql", "CREATE PROCEDURE [tests].[dbo.Orders] AS SELECT 1\n", "PROC-NAME",
     ("[tests].[dbo.Orders] isn't named [tests].[<schema>.<object>@<case>], so T-TEST can't tell which object it "
     "tests: rename it, e.g. [tests].[dbo.Orders@<case>]")),
    ("dbo.Missing@totals.sql", "CREATE PROCEDURE [tests].[dbo.Missing@totals] AS SELECT 1\n", "PROC-OBJECT",
     ("[tests].[dbo.Missing@totals] tests dbo.Missing, which the project doesn't define, so it fails once "
     "deployed: fix the name, or add the object")),
    ("two.sql", _GOOD + "GO\nCREATE PROCEDURE [tests].[dbo.Orders@other] AS SELECT 1\n", "PROC-PARSE",
     "the file holds 2 CREATE statements; Fabric's Git layout keeps one object per file, so split it"),
    ("empty.sql", "-- nothing here\n", "PROC-PARSE",
     ("the file holds no CREATE PROCEDURE; Fabric's Git layout keeps one object per file, so add it or delete "
     "the file")),
])
def test_given_a_bad_test_file_should_fail_with_one_finding_naming_the_fix(project, capsys, name, text, rule,
                                                                           message):
    _write(project, "dbo.Orders@totals.sql", _GOOD)
    _write(project, name, text)

    code, payload = _payload(capsys)

    assert (code, payload["ok"], payload["next"]) == (1, False, None)
    assert payload["procedures"][0]["problems"] == [
        {"rule": rule, "file": f"tests/StoredProcedures/{name}", "message": message}]


def test_given_a_test_of_a_view_function_or_procedure_should_find_its_object(project, capsys):
    definitions = (("Views", "CREATE VIEW dbo.v AS SELECT 1"),
                   ("Functions", "CREATE FUNCTION [dbo].[f]() RETURNS int AS BEGIN RETURN 1 END"),
                   ("StoredProcedures", "CREATE PROCEDURE dbo.p AS SELECT 1"))
    for kind, text in definitions:
        (project / "dbo" / kind).mkdir(parents=True, exist_ok=True)
        (project / "dbo" / kind / "x.sql").write_text(text + "\n", encoding="utf-8")
    for tested in ("dbo.v", "dbo.f", "dbo.p"):
        _write(project, f"{tested}@case.sql", f"CREATE PROCEDURE [tests].[{tested}@case] AS SELECT 1\n")

    code, payload = _payload(capsys)

    assert (code, payload["procedures"][0]["checked"], payload["procedures"][0]["problems"]) == (0, 3, [])


def test_given_quiet_should_print_one_line_per_database_and_the_findings_on_stderr(project, capsys):
    _write(project, "Orders.sql", "CREATE PROCEDURE [tests].[Orders] AS SELECT 1\n")

    code = _lint("-q")

    out, err = capsys.readouterr()
    assert (code, out.strip()) == (1, f"procedures failed e=1 {project}")
    assert err.strip().startswith("Sales: PROC-NAME tests/StoredProcedures/Orders.sql: [tests].[Orders] isn't named")


def test_given_default_output_should_list_each_finding_under_its_database(project, capsys):
    _write(project, "Orders.sql", "CREATE PROCEDURE [tests].[Orders] AS SELECT 1\n")

    _lint()

    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == f"procedures failed e=1 {project}"
    assert lines[1].startswith("  PROC-NAME tests/StoredProcedures/Orders.sql: [tests].[Orders] isn't named")


def test_given_a_target_should_lint_only_that_database(project, capsys):
    other = project.parent / "Other.SQLDatabase"
    _write(other, "Orders.sql", "CREATE PROCEDURE [tests].[Orders] AS SELECT 1\n")
    _write(project, "dbo.Orders@totals.sql", _GOOD)

    code, payload = _payload(capsys, "Sales")

    assert (code, [p["database"] for p in payload["procedures"]]) == (0, ["Sales"])


def test_given_no_database_folder_should_exit_2_naming_where_it_looked(project, capsys, tmp_path):
    code = _lint("--artifact-dir", str(tmp_path / "cache"))

    assert code == 2
    assert "no .SQLDatabase folder under" in capsys.readouterr().err


def test_given_upstreams_script_cannot_be_had_should_exit_127_naming_the_network(project, capsys, tmp_path,
                                                                                  monkeypatch):
    monkeypatch.setenv(TOOL_CACHE_ENV, str(tmp_path / "empty-cache"))
    monkeypatch.setattr("fab_test.scripts._ttest_script.get_text", _no_network)  # the one mock: GitHub

    code = _lint()

    assert code == 127
    assert "could not download T-TEST's install.sql" in capsys.readouterr().err


def _no_network(*_args, **_kwargs):
    from fab_test.scripts._fabric_get import FabricGetError

    raise FabricGetError("github.com is unreachable.")


def test_given_lint_should_write_nothing(project, capsys):
    _write(project, "dbo.Orders@totals.sql", _GOOD)
    before = sorted(path for path in project.parent.parent.rglob("*") if "cache" not in path.parts)

    _lint()

    assert sorted(path for path in project.parent.parent.rglob("*") if "cache" not in path.parts) == before

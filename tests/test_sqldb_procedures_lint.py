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
    ("@totals.sql", "CREATE PROCEDURE [tests].[@totals] AS SELECT 1\n", "PROC-NAME",
     ("[tests].[@totals] names no object before '@', so T-TEST can't tell which object it tests: rename it, "
      "e.g. [tests].[dbo.<object>@totals]")),
    ("Missing@x.sql", "CREATE PROCEDURE [tests].[Missing@x] AS SELECT 1\n", "PROC-OBJECT",
     ("[tests].[Missing@x] tests Missing, which the project doesn't define, so it fails once deployed: fix the "
      "name, or add the object")),
    ("helper.sql", "CREATE PROCEDURE [test].[dbo.Orders@x] AS SELECT 1\n", "PROC-NAME",
     ("the file is under tests/ but its procedure [test].[dbo.Orders@x] isn't in schema [tests], so T-TEST never "
      "runs it: move it to [tests], or move the file out of tests/")),
    ("bare.sql", "CREATE PROCEDURE helper AS SELECT 1\n", "PROC-NAME",
     ("the file is under tests/ but its procedure [dbo].[helper] isn't in schema [tests], so T-TEST never runs "
      "it: move it to [tests], or move the file out of tests/")),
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
    _write(project, "@totals.sql", "CREATE PROCEDURE [tests].[@totals] AS SELECT 1\n")

    code = _lint("-q")

    out, err = capsys.readouterr()
    assert (code, out.strip()) == (1, f"procedures failed e=1 {project}")
    assert err.strip().startswith(
        "Sales: PROC-NAME tests/StoredProcedures/@totals.sql: [tests].[@totals] names no object")


def test_given_default_output_should_list_each_finding_under_its_database(project, capsys):
    _write(project, "@totals.sql", "CREATE PROCEDURE [tests].[@totals] AS SELECT 1\n")

    _lint()

    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == f"procedures failed e=1 {project}"
    assert lines[1].startswith("  PROC-NAME tests/StoredProcedures/@totals.sql: [tests].[@totals] names no object")


def test_given_a_target_should_lint_only_that_database(project, capsys):
    other = project.parent / "Other.SQLDatabase"
    _write(other, "@totals.sql", "CREATE PROCEDURE [tests].[@totals] AS SELECT 1\n")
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


@pytest.mark.parametrize("name", ["Orders@totals", "dbo.Orders", "Orders", "dbo.Orders@a@b"])
def test_given_a_name_t_test_accepts_without_a_schema_or_case_should_pass(project, capsys, name):
    # T-TEST's test.test_procedures view makes the schema and the @case parts optional.
    _write(project, f"{name}.sql", f"CREATE PROCEDURE [tests].[{name}] AS SELECT 1\n")

    code, payload = _payload(capsys)

    assert (code, payload["procedures"][0]["checked"], payload["procedures"][0]["problems"]) == (0, 1, [])


@pytest.mark.parametrize("encoding", ["utf-16", "utf-8-sig", "utf-8"])
def test_given_a_file_saved_as_utf16_or_with_a_bom_should_read_it(project, capsys, encoding):
    # SSMS saves UTF-16 LE with a BOM; Fabric's Git layout writes UTF-8.
    (project / "dbo" / "Tables" / "Orders.sql").write_text("CREATE TABLE [dbo].[Orders] (Id int)\n",
                                                          encoding=encoding)
    _write(project, "dbo.Orders@totals.sql", _GOOD).write_text(_GOOD, encoding=encoding)

    code, payload = _payload(capsys)

    assert (code, payload["procedures"][0]["checked"], payload["procedures"][0]["problems"]) == (0, 1, [])


def test_given_creates_in_comments_strings_or_the_body_should_count_only_the_files_object(project, capsys):
    _write(project, "dbo.Orders@scratch.sql",
           "/* CREATE PROCEDURE [tests].[dbo.Orders@old] AS SELECT 1 */\n"
           "-- CREATE PROCEDURE [tests].[dbo.Orders@older]\n"
           "CREATE PROCEDURE [tests].[dbo.Orders@scratch]\nAS\nBEGIN\n"
           "    CREATE TABLE #work (Id int);\n"
           "    CREATE TABLE dbo.scratch (Id int);\n"
           "    EXEC ('CREATE VIEW dbo.later AS SELECT 1');\n"
           "END\n")

    code, payload = _payload(capsys)

    assert (code, payload["procedures"][0]["checked"], payload["procedures"][0]["problems"]) == (0, 1, [])


@pytest.mark.parametrize("definition", ["CREATE SYNONYM [dbo].[Orders] FOR [other].[dbo].[Orders]",
                                        "CREATE TYPE dbo.Orders AS TABLE (Id int)",
                                        "CREATE SEQUENCE dbo.Orders START WITH 1"])
def test_given_a_test_of_a_synonym_type_or_sequence_should_find_its_object(project, capsys, definition):
    (project / "dbo" / "Tables" / "Orders.sql").write_text(definition + "\n", encoding="utf-8")
    _write(project, "dbo.Orders@totals.sql", _GOOD)

    code, payload = _payload(capsys)

    assert (code, payload["procedures"][0]["problems"]) == (0, [])


@pytest.mark.parametrize(("text", "tested"), [
    ('CREATE PROCEDURE "tests"."dbo.Gone@q" AS SELECT 1\n', "dbo.Gone"),
    ("CREATE PROCEDURE [tests].[dbo.Gone]]x@a]]b] AS SELECT 1\n", "dbo.Gone]x"),
])
def test_given_quoted_or_escaped_identifiers_should_read_the_whole_name(project, capsys, text, tested):
    _write(project, "odd.sql", text)

    code, payload = _payload(capsys)

    assert code == 1
    assert [p["message"].split(" tests ")[1].split(",")[0] for p in payload["procedures"][0]["problems"]] == [
        f"{tested}"]

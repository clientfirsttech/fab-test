"""``fab-test sqldb-test procedures init|lint`` (sqldb-t-test epic, decisions 14-17; aidd-command-grammar).

init installs or upgrades T-TEST in each deployed database (the only command
that writes to a service) and writes a starter test procedure into the local
``.SQLDatabase`` folder for each user object with no test yet. Nothing in
init needs a person, so a pipeline runs it without ``--answers``.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from ._authoring_output import next_command, print_payload, resolve_inputs, run_flag
from ._config import ConfigError
from ._mode import ModeError
from ._service_export import ServiceExportError
from ._sqldb_connect import SqlConnectError, connect, sql_identity
from ._sqldb_run import Database, discover_sqldb_databases, resolve_sqldb_mode
from ._target import TargetError, select_target
from ._tool_cache import user_tool_cache
from ._ttest_install import TTestInstallError, install_ttest
from ._ttest_run import shipped_tests
from ._ttest_script import InstallScript, TTestScriptError, fetch_install_script

_NAME = r"(\[[^\]]+\]|\w+)"
_CREATE = re.compile(rf"^\s*CREATE\s+(?:OR\s+ALTER\s+)?(?:TABLE|VIEW|PROC(?:EDURE)?|FUNCTION)\s+{_NAME}\.{_NAME}",
                     re.IGNORECASE | re.MULTILINE)
_FRAMEWORK_SCHEMAS = frozenset({"test", "tests"})
_STARTER_CASE = "exists"
_SKILL = "https://github.com/uratol/t-test/blob/master/.github/skills/t-test/SKILL.md"
_DONE = {"install": "installed", "upgrade": "upgraded", "no-op": "unchanged", "skipped": "skipped"}
_PLANNED = {"install": "would-install", "upgrade": "would-upgrade", "no-op": "unchanged", "skipped": "skipped"}
_CONNECT_BUDGET_SECONDS = 120.0
_STARTER = """CREATE PROCEDURE [tests].[{schema}.{name}@{case}]
AS
BEGIN
    SET NOCOUNT ON;
    -- Starter written by fab-test sqldb-test procedures init: replace it with real assertions.
    -- How to write T-TEST tests: {skill}
    EXEC test.assert_object_exists @message = N'{schema}.{name} exists', @object_name = N'[{schema}].[{name}]';
END
"""


@dataclass
class _Result:
    database: Database
    folder: Path
    install: str = "skipped"
    added: list[Path] = field(default_factory=list)
    kept: int = 0
    problem: str = ""


def _unbracket(part: str) -> str:
    return part[1:-1] if part.startswith("[") else part


def _definitions(folder: Path) -> list[tuple[str, str, Path]]:
    """(schema, name, file) for every object a ``.sql`` file in the project creates."""
    found = []
    for path in sorted(folder.rglob("*.sql")):
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        found += [(_unbracket(schema), _unbracket(name), path) for schema, name in _CREATE.findall(text)]
    return found


def _tested(definitions: list[tuple[str, str, Path]], *, force: bool) -> set[str]:
    """``schema.object`` names with a test; under ``force``, fab-test's own starters don't count."""
    return {name.split("@", 1)[0].lower() for schema, name, path in definitions
            if schema.lower() == "tests" and not (force and path.name.endswith(f"@{_STARTER_CASE}.sql"))}


def untested_objects(folder: Path, *, force: bool = False) -> list[tuple[str, str]]:
    definitions = _definitions(folder)
    tested = _tested(definitions, force=force)
    return sorted({(schema, name) for schema, name, _ in definitions
                   if schema.lower() not in _FRAMEWORK_SCHEMAS and f"{schema}.{name}".lower() not in tested})


def starter_files(folder: Path, *, force: bool = False) -> dict[Path, str]:
    """A starter test per user object with none, where Fabric's Git layout keeps stored procedures."""
    return {folder / "tests" / "StoredProcedures" / f"{schema}.{name}@{_STARTER_CASE}.sql":
            _STARTER.format(schema=schema, name=name, case=_STARTER_CASE, skill=_SKILL)
            for schema, name in untested_objects(folder, force=force)}


def _kept(folder: Path, shipped: frozenset[str]) -> int:
    """The user's own tests in the folder: a synced Git folder also holds the ones T-TEST ships."""
    return sum(1 for schema, name, _path in _definitions(folder)
               if schema.lower() == "tests" and f"[tests].[{name}]".lower() not in shipped)


def _databases(args: argparse.Namespace) -> dict[Path, Database]:
    """The run's own discovery: the same pairing, lookups and refusals as ``fab-test sqldb-test``."""
    run = argparse.Namespace(**vars(args))
    run.analyzer, run.dry_run = "sqldb_test", False  # lookups are read-only; init's --dry-run is about writes
    run.output_dir = str(Path(args.artifact_dir) / "fab-test-results")
    run.artifact_dir_explicit = args.artifact_dir_given
    run.resolved_target = select_target(args.target, args.artifact, default_type="SQLDatabase")
    run.resolved_mode = resolve_sqldb_mode(run)
    discover_sqldb_databases(run)
    return run.sqldb_test_databases


def _questions(databases: dict[Path, Database]) -> list[dict]:
    return [question for folder, database in databases.items() for question in (
        {"id": f"{database.name}.install", "question": f"Install or upgrade T-TEST in {database.name}?",
         "suggested": "yes", "needs_human": False},
        {"id": f"{database.name}.starters", "question": "Write starter tests for these untested objects?",
         "suggested": [f"{s}.{n}" for s, n in (untested_objects(folder) if folder.is_dir() else [])],
         "needs_human": False})]


def _answers(path: str | None) -> dict:
    if not path:
        return {}
    try:
        answers = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"--answers {path}: {exc}") from None
    if not isinstance(answers, dict):
        raise ConfigError(f'--answers {path}: expected an object by question id, e.g. {{"Sales.install": "no"}}')
    return answers


class _Installer:
    """Fetches the script once per run and installs it database by database."""

    def __init__(self, args: argparse.Namespace) -> None:
        self.args, self.script = args, None

    def shipped(self) -> frozenset[str]:
        """The tests T-TEST ships, from the script this run installs."""
        self.script = self.script or fetch_install_script(user_tool_cache())
        return shipped_tests(self.script.text)

    def __call__(self, database: Database) -> tuple[str, InstallScript]:
        self.script = self.script or fetch_install_script(user_tool_cache())
        identity = sql_identity(self.args.sqldb_test_auth, env_file=self.args.playwright_env_file,
                                interactive=self.args.interactive)
        connection = connect(database.server, database.database, identity, budget=_CONNECT_BUDGET_SECONDS)
        try:
            return install_ttest(connection, self.script, dry_run=self.args.dry_run), self.script
        finally:
            connection.close()


def _init_one(args: argparse.Namespace, folder: Path, database: Database, answers: dict,
              installer: _Installer) -> tuple[_Result, int]:
    result = _Result(database, folder)
    if database.problem:
        result.problem = database.problem
        return result, 1
    try:
        if str(answers.get(f"{database.name}.install", "yes")).lower() != "no":
            result.install, _script = installer(database)
        result.kept = _kept(folder, installer.shipped()) if folder.is_dir() else 0
    except (SqlConnectError, TTestScriptError, TTestInstallError) as exc:
        result.problem = str(exc)
        return result, getattr(exc, "code", 1)
    wanted = answers.get(f"{database.name}.starters")
    starters = starter_files(folder, force=args.force) if folder.is_dir() else {}
    if wanted is not None:
        names = {str(name).lower() for name in wanted}
        starters = {path: text for path, text in starters.items() if path.stem.split("@")[0].lower() in names}
    for path, text in starters.items():
        if not args.dry_run:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    result.added = list(starters)
    return result, 0


def _payload(args: argparse.Namespace, results: list[_Result]) -> dict:
    return {"databases": [{"database": r.database.name, "folder": str(r.folder), "install": r.install,
                           "added": [str(p) for p in r.added], "kept": r.kept, "problem": r.problem or None}
                          for r in results],
            "next": None if any(r.problem for r in results) else next_command(args,
                                                                              "fab-test sqldb-test procedures lint")}


def _line(args: argparse.Namespace, result: _Result) -> str:
    words = _PLANNED if args.dry_run else _DONE
    return f"procedures {words[result.install]} added={len(result.added)} kept={result.kept} {result.folder}"


def _text(args: argparse.Namespace, results: list[_Result], commit: str) -> str:
    lines = []
    for r in results:
        if r.problem:
            continue
        did = (_PLANNED if args.dry_run else _DONE)[r.install].replace("-", " ")
        lines.append(f"  ✓ {r.database.name}: T-TEST {did} (commit {commit[:12]}); "
                     f"{len(r.added)} starter test{'' if len(r.added) == 1 else 's'} "
                     f"{'to write' if args.dry_run else 'written'}, {r.kept} kept")
        lines += [f"      {path}" for path in r.added] if args.verbose else []
        if r.install in ("install", "upgrade") and not args.dry_run:
            lines.append("    Commit T-TEST's objects from Fabric Source control, so Git sync keeps them in "
                         f"{r.database.name}.")
    payload = _payload(args, results)
    return "\n".join([*lines, *([f"\nNext: {payload['next']}"] if payload["next"] else [])])


def init_main(args: argparse.Namespace) -> int:
    try:
        databases = _databases(args)
    except (ModeError, TargetError) as exc:
        print(f"  ✗ fab-test sqldb-test procedures init: {exc}", file=sys.stderr)
        return 2
    except ServiceExportError as exc:
        print(f"  ✗ fab-test sqldb-test procedures init: {exc}", file=sys.stderr)
        return exc.code
    if not databases:
        print("  ✗ fab-test sqldb-test procedures init: no SQL database to set up; name one, or pass "
              "--workspace or --artifact-dir", file=sys.stderr)
        return 2
    if args.questions:
        print_payload(args, {"questions": _questions(databases)},
                      lambda p: "\n".join(f"  {q['id']}: {q['question']} [{q['suggested']}]" for q in p["questions"]),
                      asked_for=True)
        return 0
    answers, installer = _answers(args.answers), _Installer(args)
    outcomes = [_init_one(args, folder, database, answers, installer) for folder, database in databases.items()]
    results = [result for result, _code in outcomes]
    for result in results:
        if result.problem:
            print(f"  ✗ {result.database.name}: {result.problem}", file=sys.stderr)
    commit = installer.script.commit if installer.script else ""
    print_payload(args, _payload(args, results), lambda _p: _text(args, results, commit),
                  as_line=lambda _p: "\n".join(_line(args, r) for r in results if not r.problem))
    return max((code for _result, code in outcomes), default=0)


def lint_main(args: argparse.Namespace) -> int:
    from ._sqldb_lint import lint_main as lint

    return lint(args, select_target(args.target, args.artifact, default_type="SQLDatabase"))


def procedures_main(args: argparse.Namespace, unknown: list[str]) -> int:
    """Dispatch a procedures verb after refusing flags that belong to the run."""
    flag = run_flag("sqldb-test", unknown)
    if flag:
        print(f"  ✗ {flag}: procedures {args.action} doesn't take it; it's a flag of the run: "
              f"fab-test sqldb-test {flag} ...", file=sys.stderr)
        return 2
    if unknown:
        print(f"  ✗ fab-test sqldb-test procedures {args.action}: unrecognized arguments: {' '.join(unknown)}",
              file=sys.stderr)
        return 2
    try:
        resolve_inputs(args)
        return init_main(args) if args.action == "init" else lint_main(args)
    except ConfigError as exc:
        print(f"  ✗ fab-test sqldb-test procedures: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n  ✗ fab-test sqldb-test procedures: interrupted", file=sys.stderr)
        return 130

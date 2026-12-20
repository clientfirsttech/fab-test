#!/usr/bin/env python3
"""Capture the sqldb-test report screenshots the README and QUICK-VALIDATION show.

Runs the real ``fab-test sqldb-test --report`` on every Fabric SQL database in
a workspace (the run index needs two or more). One database, ``--database``,
must already have T-TEST (``fab-test sqldb-test procedures init``); the script
creates three demo tests there first and drops them at the end, also when a
step fails: one passes, one fails on purpose, one errors on purpose. Then it
opens that database's ``report.html`` and the run's ``index.html`` in headless
Chromium and saves a PNG of each, plus the run's ``-v`` output as text.

The run is in remote mode. A line that names the run's local folder (under
the report's heading, and the index's paths) holds your user name, so the
picture masks that line with a solid box; so does a line with an email
address (the index names who ran it). Before any picture is saved, the script
refuses one whose visible text holds a server name, the workspace or a
database id, your home folder, user name or Git name, or an email address:
the PNGs go into the repo.

Needs: the ``dev`` extra (mssql-python, playwright) and Chromium
(``python -m playwright install chromium``); an identity with db_owner in the
database (the service principal from FABRIC_* variables or ``--env-file``, or
``--auth az`` for your ``az login``).

    python tools/capture_sqldb_report_screenshots.py --workspace <workspace id or name>
    python tools/capture_sqldb_report_screenshots.py --workspace Dev --database sql-fab-testbed --auth az

Writes docs/images/sqldb-test-report.png, docs/images/sqldb-test-run-index.png
and docs/images/sqldb-test-verbose.txt (``--out`` to change the folder).
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
_DEMO = "dbo.fabtest_demo_order_total"
_FIXTURES = [
    (f"CREATE OR ALTER FUNCTION {_DEMO}(@quantity int, @price decimal(9, 2)) RETURNS decimal(9, 2) AS "
     "BEGIN RETURN @quantity * @price END"),
    (f"CREATE OR ALTER PROCEDURE [tests].[{_DEMO}@multiplies_quantity_by_price] AS\n"
     f"DECLARE @actual decimal(9, 2) = {_DEMO}(3, 2.50);\n"
     "EXEC test.assert_equals @expected = 7.50, @actual = @actual, @message = N'3 x 2.50';"),
    (f"CREATE OR ALTER PROCEDURE [tests].[{_DEMO}@adds_sales_tax] AS\n"
     f"DECLARE @actual decimal(9, 2) = {_DEMO}(2, 10.00);\n"
     "EXEC test.assert_equals @expected = 21.60, @actual = @actual, @message = N'order total with 8% tax';"),
    (f"CREATE OR ALTER PROCEDURE [tests].[{_DEMO}@handles_an_empty_order] AS\n"
     f"DECLARE @per_item decimal(9, 2) = {_DEMO}(0, 5.00) / 0;"),
]
_DROP = [
    f"DROP PROCEDURE IF EXISTS [tests].[{_DEMO}@multiplies_quantity_by_price]",
    f"DROP PROCEDURE IF EXISTS [tests].[{_DEMO}@adds_sales_tax]",
    f"DROP PROCEDURE IF EXISTS [tests].[{_DEMO}@handles_an_empty_order]",
    f"DROP FUNCTION IF EXISTS {_DEMO}",
]


def _parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--workspace", default=os.environ.get("SQLDB_TEST_WORKSPACE", ""),
                        help="workspace id or name (default: SQLDB_TEST_WORKSPACE)")
    parser.add_argument("--database", default="sql-fab-testbed", help="the SQL database that gets the demo tests")
    parser.add_argument("--auth", default="", choices=["", "az", "service-principal"],
                        help="as fab-test sqldb-test --auth (default: the service principal, else "
                             "DefaultAzureCredential)")
    parser.add_argument("--env-file", default=None, help="a .env with the service principal, as fab-test --env-file")
    parser.add_argument("--out", type=Path, default=REPO / "docs" / "images", help="where the PNGs go")
    parser.add_argument("--width", type=int, default=1280, help="browser width in pixels")
    args = parser.parse_args(argv)
    if not args.workspace:
        parser.error("pass --workspace or set SQLDB_TEST_WORKSPACE")
    return args


def _cli_flags(args: argparse.Namespace) -> list[str]:
    return [*(["--auth", args.auth] if args.auth else []), *(["--env-file", args.env_file] if args.env_file else [])]


def _fab_test(cwd: Path, *argv: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "fab_test.scripts.fab_test", *argv], cwd=cwd,
                          env={**os.environ, "FAB_TEST_ENABLE_SQLDB_TEST": "1", "PYTHONIOENCODING": "utf-8"},
                          capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=False, timeout=900)


def _databases(args: argparse.Namespace, work: Path) -> dict:
    """Each database in the workspace, by display name, through fab-test's own discovery."""
    os.environ["FAB_TEST_ENABLE_SQLDB_TEST"] = "1"  # the parser refuses sqldb-test without it
    from fab_test.scripts import _sqldb_run
    from fab_test.scripts._target import select_target
    from fab_test.scripts.fab_test_parser import build_parser

    parsed = build_parser().parse_args(["sqldb-test", "--workspace", args.workspace, "--output-dir", str(work),
                                        *_cli_flags(args)])
    parsed.analyzer = "sqldb_test"
    parsed.resolved_target = select_target(parsed.target, parsed.artifact, default_type="SQLDatabase")
    parsed.resolved_mode = _sqldb_run.resolve_sqldb_mode(parsed)
    paths = _sqldb_run.discover_sqldb_databases(parsed)
    found = {parsed.sqldb_test_databases[path].name: parsed.sqldb_test_databases[path] for path in paths}
    if args.database not in found or len(found) < 2:
        raise SystemExit(f"need {args.database} and at least one other SQL database in the workspace (the run index "
                         f"lists two or more); found: {', '.join(sorted(found)) or 'none'}")
    return found


def _private(args: argparse.Namespace, databases: dict) -> list[tuple[str, str]]:
    """What must never be in a picture that goes into the repo, each with what it is."""
    values = [("your home folder", str(Path.home())), ("your home folder", Path.home().as_posix()),
              ("the temp folder", tempfile.gettempdir()), ("your user name", Path.home().name),
              ("your git name", _git("config", "user.name"))]
    for name, database in databases.items():
        values += [(f"{name}'s server name", database.server.split(",")[0]), (f"{name}'s id", database.database)]
    if re.fullmatch(r"[0-9a-fA-F-]{36}", args.workspace):
        values.append(("the workspace id", args.workspace))
    return [(label, value) for label, value in values if value]


_RUN_LINES = ("Envelope:", "Report:", "Index:", "mode=")  # local paths and the workspace id: not for the docs


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def _git(*argv: str) -> str:
    try:
        return subprocess.run(["git", *argv], capture_output=True, text=True, check=False, timeout=30).stdout.strip()
    except OSError:
        return ""


def _leaks(text: str, private: list[tuple[str, str]]) -> list[str]:
    found = {label for label, value in private if value.lower() in text.lower()}
    return sorted(found | ({"an email address"} if _EMAIL.search(text) else set()))


def _check(name: str, text: str, private: list[tuple[str, str]]) -> None:
    leaked = _leaks(text, private)
    if leaked:
        starts = [text.lower().find(value.lower()) for label, value in private if label in leaked]
        starts += [match.start() for match in _EMAIL.finditer(text)]
        where = [text[max(0, i - 60):i + 60].replace("\n", " ") for i in starts if i >= 0][:3]
        raise SystemExit(f"{name} holds {', '.join(leaked)}: nothing saved. Seen in (your terminal only):\n  "
                         + "\n  ".join(where))


# A line that names the run's local folder (the report's line under its heading, the
# index's file paths) holds your user name: the picture shows a solid box there instead.
_LINES = "p, li, pre, h2, h3"


def _screenshots(pages: dict[Path, Path], width: int, private: list[tuple[str, str]]) -> dict[Path, bytes]:
    """Each page's PNG, taken only when the text the picture shows holds no private value."""
    from playwright.sync_api import sync_playwright

    shots = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": width, "height": 800}, device_scale_factor=1)
            for source, target in pages.items():
                page.goto(source.as_uri())
                page.wait_for_load_state("networkidle")
                lines = page.locator(_LINES)
                masked = [lines.nth(i) for i in range(lines.count()) if _leaks(lines.nth(i).inner_text(), private)]
                shown = page.inner_text("body")
                for line in masked:
                    shown = shown.replace(line.inner_text(), "")
                _check(source.name, shown, private)
                shots[target] = page.screenshot(full_page=True, mask=masked, mask_color="#d0d7de")
        finally:
            browser.close()
    return shots


def main(argv: list[str] | None = None) -> int:
    args = _parse(argv)
    from fab_test.scripts._sqldb_connect import connect, sql_identity
    from fab_test.scripts._ttest_install import _execute

    with tempfile.TemporaryDirectory(prefix="sqldb-shots-") as temp:
        work = Path(temp)
        databases = _databases(args, work / "discover")
        database = databases[args.database]
        connection = connect(database.server, database.database,
                             sql_identity(args.auth, env_file=args.env_file, interactive=False), budget=120)
        output = work / "fab-test-results"
        try:
            for statement in _FIXTURES:
                _execute(connection, statement)
            run = _fab_test(work, "sqldb-test", "--workspace", args.workspace, "-v", "--report", "--output-dir",
                            str(output), *_cli_flags(args))
        finally:
            for statement in _DROP:
                _execute(connection, statement)
            connection.close()
        report, index = output / "sqldb_test" / args.database / "report.html", output / "index.html"
        if run.returncode != 1 or not report.is_file() or not index.is_file():  # one demo test fails on purpose
            raise SystemExit(f"the run didn't give the expected report (exit {run.returncode}):\n"
                             f"{run.stdout[-2000:]}\n{run.stderr[-2000:]}")
        private = _private(args, databases)
        verbose = "\n".join(line for line in run.stdout.splitlines() if not line.strip().startswith(_RUN_LINES))
        _check("the -v output", verbose, private)
        shots = _screenshots({report: args.out / "sqldb-test-report.png",
                              index: args.out / "sqldb-test-run-index.png"}, args.width, private)
        args.out.mkdir(parents=True, exist_ok=True)
        for target, png in shots.items():
            target.write_bytes(png)
            print(f"wrote {target}")
        (args.out / "sqldb-test-verbose.txt").write_text(verbose.rstrip() + "\n", encoding="utf-8")
        print(f"wrote {args.out / 'sqldb-test-verbose.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

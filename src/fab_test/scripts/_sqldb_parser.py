"""The ``sqldb-test`` subcommand and its ``procedures`` noun (tasks/sqldb-t-test-epic.md).

Its own module because ``fab_test_parser.py`` sits at its module-budget
ceiling. Registered only while ``FAB_TEST_ENABLE_SQLDB_TEST`` is on;
otherwise the feature-flag stub answers for every spelling.
"""

import argparse

from ._authoring_output import add_input_flags
from ._service_flags import add_service_flags, add_workspace_flag

AUTH_HELP = (
    "Who connects to the database: az (your az login, even when a service principal is set) or "
    "service-principal (never fall back). Default: the service principal if set, else az login"
)
ENV_FILE_HELP = "Path to .env file with service principal credentials"
TARGET_HELP = "SQL database item (Sales.SQLDatabase, ./src/Sales.SQLDatabase or WS.Workspace/Sales.SQLDatabase)"


def _add_identity_flags(parser: argparse.ArgumentParser) -> None:
    """Where the database is and who connects: the same flags, and meanings, on the run and on init."""
    add_workspace_flag(parser)
    add_service_flags(parser, keep_export=False)
    parser.add_argument("--env-file", default=None, dest="playwright_env_file", metavar="PATH", help=ENV_FILE_HELP)
    parser.add_argument("--auth", default="", dest="sqldb_test_auth", choices=("az", "service-principal"),
                        help=AUTH_HELP)


def _add_selection_flags(parser: argparse.ArgumentParser) -> None:
    """T-TEST's own test.run filters, with its meanings; upstream's own tests are never run."""
    parser.add_argument("--test-names", default="", dest="sqldb_test_names", metavar="NAMES",
                        help="Run only these tests: |-separated names or LIKE patterns on schema.procedure")
    parser.add_argument("--exclude-test-names", default="", dest="sqldb_test_exclude_names", metavar="NAMES",
                        help="Leave out these tests: |-separated names or LIKE patterns")
    parser.add_argument("--schemas", default="", dest="sqldb_test_schemas", metavar="SCHEMAS",
                        help="Comma-separated test-procedure schemas [default: sqldb_test.schemas in fab-test.yml, "
                             "else tests]")
    parser.add_argument("--exclude-schemas", default="", dest="sqldb_test_exclude_schemas", metavar="SCHEMAS",
                        help="Comma-separated test-procedure schemas to leave out")
    parser.add_argument("--limit-failed", type=int, default=None, dest="sqldb_test_limit_failed", metavar="N",
                        help="Stop after N failed or erroring tests and skip the rest [default: "
                             "sqldb_test.limit_failed in fab-test.yml, else 0: run all]")


def _add_verbosity(parser: argparse.ArgumentParser, quiet_help: str, verbose_help: str) -> None:
    group = parser.add_mutually_exclusive_group()
    group.add_argument("-q", "--quiet", action="store_true", help=quiet_help)
    group.add_argument("-v", "--verbose", action="count", default=0, help=verbose_help)


def procedures_parser() -> argparse.ArgumentParser:
    """The procedures noun: init installs T-TEST and writes starter tests; lint checks them offline."""
    parser = argparse.ArgumentParser(prog="fab-test sqldb-test procedures")
    verbs = parser.add_subparsers(dest="action", required=True, metavar="{init,lint}")
    init = verbs.add_parser("init", help="Install or upgrade T-TEST in the database and write starter tests")
    add_input_flags(init, TARGET_HELP, tests_dir=False)
    _add_identity_flags(init)
    init.add_argument("--questions", action="store_true",
                      help="Print the questions and suggested answers; change nothing")
    init.add_argument("--answers", default=None, metavar="FILE",
                      help='JSON answers by question id, e.g. {"Sales.install": "no"}; --questions shows the ids')
    init.add_argument("--force", action="store_true", help="Rewrite starter tests fab-test wrote before")
    init.add_argument("--dry-run", action="store_true", help="Show the install plan and starter files; change nothing")
    _add_verbosity(init, "Print one result line per database", "List each starter file")
    lint = verbs.add_parser("lint", help="Check the local test procedures without contacting Fabric")
    add_input_flags(lint, TARGET_HELP + "; omit to check every database folder", tests_dir=False)
    _add_verbosity(lint, "Print one result line per database folder", "Show each finding")
    return parser


def add_sqldb_test_parser(subs: argparse._SubParsersAction, add_common_flags) -> None:
    """Register the sqldb-test run and its procedures init|lint verbs."""
    from ._authoring_parser import add_authoring_noun

    sqldb = subs.add_parser(
        "sqldb-test",
        aliases=["t-test", "sqldb_test"],
        help="Run T-TEST unit tests in deployed Fabric SQL databases; setup: sqldb-test procedures init|lint",
    )
    add_common_flags(sqldb, track_artifact_dir_explicit=True)
    _add_identity_flags(sqldb)
    _add_selection_flags(sqldb)
    add_authoring_noun(sqldb, "procedures", procedures_parser())

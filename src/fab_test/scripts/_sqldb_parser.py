"""The ``sqldb-test`` subcommand (tasks/sqldb-t-test-epic.md).

Its own module because ``fab_test_parser.py`` sits at its module-budget
ceiling. Registered only while ``FAB_TEST_ENABLE_SQLDB_TEST`` is on;
otherwise the feature-flag stub answers for every spelling.
"""

import argparse

from ._service_flags import add_service_flags, add_workspace_flag

AUTH_HELP = (
    "Who connects to the database: az (your az login, even when a service principal is set) or "
    "service-principal (never fall back). Default: the service principal if set, else az login"
)


def add_sqldb_test_parser(subs: argparse._SubParsersAction, add_common_flags) -> None:
    """Register the sqldb-test run."""
    sqldb = subs.add_parser(
        "sqldb-test",
        aliases=["t-test", "sqldb_test"],
        help="Run T-TEST unit tests in deployed Fabric SQL databases",
    )
    add_common_flags(sqldb, track_artifact_dir_explicit=True)
    add_workspace_flag(sqldb)
    add_service_flags(sqldb, keep_export=False)
    sqldb.add_argument("--env-file", default=None, dest="playwright_env_file", metavar="PATH",
                       help="Path to .env file with service principal credentials")
    sqldb.add_argument("--auth", default="", dest="sqldb_test_auth", choices=("az", "service-principal"),
                       help=AUTH_HELP)

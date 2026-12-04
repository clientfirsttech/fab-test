"""Run T-TEST unit tests in a Fabric SQL database (tasks/sqldb-t-test-epic.md).

Discovery (``_sqldb_run``) passes where the database is, or why it couldn't
be found; either way this writes one envelope. Installing T-TEST and running
tests arrive in the epic's later tasks; until then a connected database is
reported as not tested yet, so a run never passes having tested nothing.
"""

import argparse
import sys
from pathlib import Path

from ._analyzer_envelope import EnvelopeIdentity, Timer, build_envelope, write_envelope
from ._report_html import attach_report
from ._sqldb_connect import SqlConnectError, connect, sql_identity
from ._ttest_install import read_state

NOT_BUILT = "sqldb-test can't run tests yet: the T-TEST runner is still being built"
_CONNECT_BUDGET_SECONDS = 120.0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--artifact-path", required=True, help="Path to the .SQLDatabase folder")
    parser.add_argument("--output-path", required=True, help="Path to write the envelope JSON")
    parser.add_argument("--database-name", default="", help="The deployed database's display name")
    parser.add_argument("--item-id", default="", help="The deployed database's Fabric item id")
    parser.add_argument("--server", default="", help="properties.serverFqdn from Fabric")
    parser.add_argument("--database", default="", help="properties.databaseName from Fabric")
    parser.add_argument("--problem", default="", help="Why discovery couldn't resolve the database")
    parser.add_argument("--auth", default="", choices=("", "az", "service-principal"), help="Who connects")
    parser.add_argument("--env-file", default=None, help="Path to .env file with service principal credentials")
    parser.add_argument("--interactive", action="store_true", help="Sign in through the browser, in memory only")
    parser.add_argument("--timeout", type=float, default=None, help="Seconds this database's run may take")
    return parser


def _outcome(args: argparse.Namespace, name: str) -> tuple[str, str, list[dict], int]:
    """(status, message, findings, exit code) for one database."""
    if args.problem:
        return "failed", args.problem, [_finding("TTEST-TARGET", name, args.problem)], 1
    if not (args.server and args.database):
        message = f"no server or database for {name}: run `fab-test sqldb-test`, which resolves them from Fabric"
        return "error", message, [], 1
    budget = min(_CONNECT_BUDGET_SECONDS, args.timeout / 2) if args.timeout else _CONNECT_BUDGET_SECONDS
    try:
        identity = sql_identity(args.auth, env_file=args.env_file, interactive=args.interactive)
        connection = connect(args.server, args.database, identity, budget=budget)
    except SqlConnectError as exc:
        return "error", str(exc), [_finding("TTEST-CONNECT", name, str(exc))], exc.code
    try:
        installed = read_state(connection).ttest
    finally:
        connection.close()
    if not installed:
        message = (f"T-TEST isn't installed in {name}: run `fab-test sqldb-test procedures init` first, "
                   "then commit its objects from Fabric Source control")
        return "error", message, [], 2
    return "error", f"connected to {name} as {identity.label}; {NOT_BUILT}", [], 1


def _finding(rule: str, name: str, message: str) -> dict:
    return {"rule": rule, "severity": "error", "object": name, "message": message}


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    output = Path(args.output_path)
    name = args.database_name or Path(args.artifact_path).name.removesuffix(".SQLDatabase")
    with Timer() as timer:
        status, message, findings, code = _outcome(args, name)
    envelope = build_envelope(EnvelopeIdentity("sqldb_test", args.artifact_path), status=status, message=message,
                              findings=findings, started_at=timer.started_at, duration_ms=timer.elapsed_ms)
    attach_report(envelope, output)
    write_envelope(output, envelope)
    print(f"::error::{message}", file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())

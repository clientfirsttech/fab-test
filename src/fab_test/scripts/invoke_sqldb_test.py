"""Run T-TEST unit tests in a Fabric SQL database (tasks/sqldb-t-test-epic.md).

Discovery (``_sqldb_run``) passes where the database is, or why it couldn't
be found. A database that couldn't be found is an error finding naming why.
Connecting, installing T-TEST and running tests arrive in the epic's later
tasks; until then a found database is reported as not tested yet, so a run
never passes having tested nothing.
"""

import argparse
import sys
from pathlib import Path

from ._analyzer_envelope import EnvelopeIdentity, Timer, build_envelope, write_envelope
from ._report_html import attach_report

NOT_BUILT = "sqldb-test can't run tests yet: the T-TEST runner is still being built"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--artifact-path", required=True, help="Path to the .SQLDatabase folder")
    parser.add_argument("--output-path", required=True, help="Path to write the envelope JSON")
    parser.add_argument("--database-name", default="", help="The deployed database's display name")
    parser.add_argument("--item-id", default="", help="The deployed database's Fabric item id")
    parser.add_argument("--server", default="", help="properties.serverFqdn from Fabric")
    parser.add_argument("--database", default="", help="properties.databaseName from Fabric")
    parser.add_argument("--problem", default="", help="Why discovery couldn't resolve the database")
    return parser


def main() -> int:
    args = _parser().parse_args()
    output = Path(args.output_path)
    name = args.database_name or Path(args.artifact_path).name.removesuffix(".SQLDatabase")
    with Timer() as timer:
        if args.problem:
            finding = {"rule": "TTEST-TARGET", "severity": "error", "object": name, "message": args.problem}
            status, message, findings = "failed", args.problem, [finding]
        else:
            status, message, findings = "error", NOT_BUILT, []
    envelope = build_envelope(EnvelopeIdentity("sqldb_test", args.artifact_path), status=status, message=message,
                              findings=findings, started_at=timer.started_at, duration_ms=timer.elapsed_ms)
    attach_report(envelope, output)
    write_envelope(output, envelope)
    print(f"::error::{message}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

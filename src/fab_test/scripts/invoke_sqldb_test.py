"""Run T-TEST unit tests in a Fabric SQL database (tasks/sqldb-t-test-epic.md).

Discovery (``_sqldb_run``) passes where the database is, or why it couldn't
be found; either way this writes one envelope. Each user test runs once, alone
(``_ttest_run``); upstream's own tests, named by the install script at the
database's marker commit, are always left out. In repository mode a local test
the database lacks is drift: a warning, an error under CI.
"""

import argparse
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from ._analyzer_envelope import EnvelopeIdentity, Timer, build_envelope, write_envelope
from ._ci import under_ci
from ._report_html import attach_report
from ._sqldb_connect import SqlConnectError, connect, sql_identity
from ._tool_cache import user_tool_cache
from ._ttest_install import read_state
from ._ttest_run import Selection, TestResult, drift, list_tests, local_tests, run_tests, select_tests, shipped_tests
from ._ttest_script import TTestScriptError, install_script_at

_CONNECT_BUDGET_SECONDS = 120.0
_ROW_STATUS = {"passed": "pass", "failed": "fail", "error": "error", "skipped": "skipped"}
_RULE = {"failed": "TTEST-FAIL", "error": "TTEST-ERROR"}
_TRANSACTION = ("the test left a transaction open; fab-test rolled it back. Wrap the test in BEGIN TRAN and "
                "ROLLBACK so it leaves the database as it found it")


@dataclass
class Outcome:
    status: str
    message: str
    code: int
    findings: list[dict] = field(default_factory=list)
    ran: list[TestResult] = field(default_factory=list)

    @property
    def results(self) -> list[dict] | None:
        return [_row(result) for result in self.ran] if self.ran or self.status in ("passed", "failed") else None


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--artifact-path", required=True, help="Path to the .SQLDatabase folder")
    parser.add_argument("--output-path", required=True, help="Path to write the envelope JSON")
    parser.add_argument("--database-name", default="", help="The deployed database's display name")
    parser.add_argument("--item-id", default="", help="The deployed database's Fabric item id")
    parser.add_argument("--workspace-name", default="", help="The workspace's display name, or its GUID")
    parser.add_argument("--server", default="", help="properties.serverFqdn from Fabric")
    parser.add_argument("--database", default="", help="properties.databaseName from Fabric")
    parser.add_argument("--problem", default="", help="Why discovery couldn't resolve the database")
    parser.add_argument("--auth", default="", choices=("", "az", "service-principal"), help="Who connects")
    parser.add_argument("--env-file", default=None, help="Path to .env file with service principal credentials")
    parser.add_argument("--interactive", action="store_true", help="Sign in through the browser, in memory only")
    parser.add_argument("--timeout", type=float, default=None, help="Seconds this database's run may take")
    parser.add_argument("--test-names", default="", help="|-separated test names or LIKE patterns")
    parser.add_argument("--exclude-test-names", default="", help="|-separated test names or LIKE patterns")
    parser.add_argument("--schemas", default="", help="Comma-separated test-procedure schemas")
    parser.add_argument("--exclude-schemas", default="", help="Comma-separated test-procedure schemas")
    parser.add_argument("--limit-failed", type=int, default=0, help="Stop after N failed or erroring tests")
    return parser


def _finding(rule: str, name: str, message: str, severity: str = "error", **extra) -> dict:
    return {"rule": rule, "severity": severity, "object": name, "message": message, **extra}


def _row(result: TestResult) -> dict:
    case = result.case
    actual = result.actual if result.actual is not None else ("" if result.outcome == "passed" else result.message)
    return {"suite_name": case.tested_schema or case.schema, "test_name": case.procedure,
            "passed": result.outcome == "passed", "status": _ROW_STATUS[result.outcome],
            "expected": result.expected or "", "actual": actual, "duration_ms": result.duration_ms}


def _result_findings(results: list[TestResult]) -> list[dict]:
    findings = []
    for result in results:
        if result.outcome in _RULE:
            line = {"line": result.line} if result.line is not None else {}
            findings.append(_finding(_RULE[result.outcome], result.case.name, result.message, **line))
        if result.open_transaction:
            findings.append(_finding("TTEST-TRANSACTION", result.case.name, _TRANSACTION, "warning"))
    return findings


def _drift_findings(args: argparse.Namespace, name: str, selection: Selection, deployed) -> list[dict]:
    folder = Path(args.artifact_path)
    if not folder.is_dir():  # remote mode: no local definition to compare with
        return []
    severity = "error" if under_ci() else "warning"
    return [_finding("TTEST-DRIFT", missing, f"the local folder defines {missing} but {name} doesn't have it, so "
                     "this run tested less than the repository holds. Sync the workspace from Git, then run again",
                     severity) for missing in drift(local_tests(folder, selection), deployed)]


def _test(connection, args: argparse.Namespace, name: str, commit: str, deadline: float | None) -> Outcome:
    selection = Selection(args.test_names, args.exclude_test_names, args.schemas, args.exclude_schemas)
    try:
        shipped = shipped_tests(install_script_at(user_tool_cache(), commit).text)
    except TTestScriptError as exc:
        return Outcome("error", str(exc), 1)
    deployed = list_tests(connection)
    selected, unmatched = select_tests(deployed, selection, shipped)
    findings = [_finding("TTEST-SELECT", name, f"--test-names '{token}' matched no test in {name}")
                for token in unmatched] + _drift_findings(args, name, selection, deployed)
    if not selected and not unmatched:  # decision 4; drift still says what the repository holds
        upstream = sum(case.name.lower() in shipped for case in deployed)
        failed = any(f["severity"] == "error" for f in findings)
        return Outcome("failed" if failed else "skipped",
                       f"{name} has no tests of its own in [tests] (upstream's {upstream} are left out): run "
                       "`fab-test sqldb-test procedures init` to write starter tests", int(failed), findings)
    budget = deadline - time.monotonic() if deadline is not None else None
    results = run_tests(connection, sorted(selected, key=lambda case: case.name.lower()),
                        limit_failed=args.limit_failed, budget=budget)
    findings = sorted(findings + _result_findings(results), key=lambda f: (f["object"].lower(), f["rule"]))
    counts = {outcome: sum(r.outcome == outcome for r in results) for outcome in _ROW_STATUS}
    message = (f"{name}: {counts['passed']} passed, {counts['failed']} failed, {counts['error']} errors, "
               f"{counts['skipped']} skipped of {len(results)} tests")
    failed = any(f["severity"] == "error" for f in findings)
    return Outcome("failed" if failed else "passed", message, int(failed), findings, results)


def _outcome(args: argparse.Namespace, name: str) -> Outcome:
    """The verdict for one database: resolve, connect, check T-TEST, run the selected tests."""
    if args.problem:
        return Outcome("failed", args.problem, 1, [_finding("TTEST-TARGET", name, args.problem)])
    if not (args.server and args.database):
        return Outcome("error", f"no server or database for {name}: run `fab-test sqldb-test`, which resolves them "
                                "from Fabric", 1)
    deadline = time.monotonic() + args.timeout if args.timeout else None
    budget = min(_CONNECT_BUDGET_SECONDS, args.timeout / 2) if args.timeout else _CONNECT_BUDGET_SECONDS
    try:
        identity = sql_identity(args.auth, env_file=args.env_file, interactive=args.interactive)
        connection = connect(args.server, args.database, identity, budget=budget)
    except SqlConnectError as exc:
        return Outcome("error", str(exc), exc.code, [_finding("TTEST-CONNECT", name, str(exc))])
    try:
        state = read_state(connection)
        if not state.ttest:
            return Outcome("error", f"T-TEST isn't installed in {name}: run `fab-test sqldb-test procedures init` "
                                    "first, then commit its objects from Fabric Source control", 2)
        return _test(connection, args, name, state.commit or "", deadline)
    finally:
        connection.close()


def _summary(result: TestResult) -> str:
    if result.outcome == "skipped":
        return f": {result.message}"
    line = f" line {result.line}" if result.line is not None else ""
    first = result.message.split("\n", 1)[0].strip()
    values = f" (expected {result.expected}, actual {result.actual})" if result.expected is not None else ""
    return f"{line}: {first}{values}" if result.outcome != "passed" else ""


_LABEL = {"passed": "PASS", "failed": "FAIL", "error": "ERROR", "skipped": "SKIP"}


def _detail_lines(outcome: Outcome) -> list[str]:
    """``-v``: one line per test, then each finding no test line already says."""
    lines = [f"  {_LABEL[r.outcome]:<6} {r.case.name}{_summary(r)}" for r in outcome.ran]
    label = {"warning": "WARN", "error": "ERROR"}
    return lines + [f"  {label.get(f['severity'], 'INFO'):<6} {f['rule']} {f['object']}: {f['message']}"
                    for f in outcome.findings if f["rule"] not in _RULE.values()]


def _write_native(outcome: Outcome, output: Path) -> str:
    """native.txt: each test's raw messages, as SSMS would show them; none when no test ran."""
    native = output.parent / "native.txt"
    native.unlink(missing_ok=True)
    if not outcome.ran:
        return ""
    lines = [line for r in outcome.ran for line in (f"== {r.case.name}: {r.outcome}", *r.messages)]
    native.parent.mkdir(parents=True, exist_ok=True)
    native.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(native)


def _print(outcome: Outcome, output: Path) -> None:
    level = os.getenv("ANALYZER_VERBOSITY", "default")
    stream = sys.stderr if os.getenv("ANALYZER_OUTPUT_MODE") == "json" else sys.stdout
    if level in ("verbose", "debug"):
        print("\n".join(_detail_lines(outcome)), file=stream)
    if level != "summary":
        print(f"{outcome.message}\nEnvelope: {output}", file=stream)
    if outcome.code:
        print(f"::error::{outcome.message}", file=sys.stderr)


def _subject(args: argparse.Namespace, name: str) -> str:
    """What the report heading names: the deployed database, and the local folder only when one exists."""
    deployed = " / ".join(part for part in (args.workspace_name, name) if part)
    folder = Path(args.artifact_path)
    return f"{deployed} ({folder})" if folder.is_dir() else deployed


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    output = Path(args.output_path)
    name = args.database_name or Path(args.artifact_path).name.removesuffix(".SQLDatabase")
    with Timer() as timer:
        outcome = _outcome(args, name)
    envelope = build_envelope(EnvelopeIdentity("sqldb_test", args.artifact_path), status=outcome.status,
                              message=outcome.message, findings=outcome.findings, started_at=timer.started_at,
                              duration_ms=timer.elapsed_ms, native_output_path_str=_write_native(outcome, output))
    if outcome.results is not None:
        envelope["test_results"] = outcome.results
    attach_report(envelope, output, subject=_subject(args, name))
    write_envelope(output, envelope)
    _print(outcome, output)
    return outcome.code


if __name__ == "__main__":
    sys.exit(main())

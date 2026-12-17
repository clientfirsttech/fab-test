#!/usr/bin/env python3
"""Invoke fab-test's own Fabric notebook static analyzer.

Pure Python, no external tool: reads a ``.Notebook`` folder, a Git-source
``notebook-content.*`` file or an ``.ipynb`` without running it, and applies
the rules in ``notebook-rules.json`` (Notebook Hygiene epic; what each rule
checks is in plan/notebook-rule-set.md). A notebook that can't be read is an
error envelope naming why, never a crash or a silent pass.
"""

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

from ._analyzer_envelope import (
    EnvelopeIdentity,
    Timer,
    WrapperResult,
    build_envelope,
    envelope_path,
    native_output_path,
    severity_counts,
    write_envelope,
)
from ._metadata import NOTEBOOK_RULES, default_repo_root, metadata_path
from ._notebook_catalog import load_catalog
from ._notebook_lint import Finding, analyze, build_test_results
from ._notebook_source import Notebook, NotebookParseError, load_notebook
from ._report_html import attach_report
from ._table_style import findings_table

_VERBOSITY_LEVELS = {"summary": 0, "default": 1, "verbose": 2, "debug": 3}
_CI_VARIABLES = ("CI", "GITHUB_ACTIONS", "TF_BUILD")


def _verbosity() -> int:
    raw = os.environ.get("ANALYZER_VERBOSITY", "default").lower().strip()
    return _VERBOSITY_LEVELS.get(raw, 1)


def log(message: str) -> None:
    """Print to stdout, or to stderr under ``ANALYZER_OUTPUT_MODE=json`` like every wrapper."""
    print(message, file=sys.stderr if os.environ.get("ANALYZER_OUTPUT_MODE", "").lower() == "json" else sys.stdout)


def _where(notebook: Notebook, finding: Finding) -> str:
    """``cell 2, line 1``, plus the file line for Git-source, where a cell's lines are file lines."""
    where = f"cell {finding.cell}, line {finding.line}"
    first_line = notebook["cells"][finding.cell - 1].get("first_line")
    if first_line is None:
        return where
    return f"{where} ({notebook['path'].name}:{first_line + finding.line - 1})"


def _analyze(artifact: Path, rules_path: Path) -> tuple[list[dict], list[dict], tuple[str, str, str] | None]:
    """``(findings, test_results, failure)``; ``failure`` is ``(rule, object, message)``."""
    try:
        catalog = load_catalog(rules_path)
    except (OSError, ValueError) as exc:
        return [], [], ("RULES", rules_path.name, f"could not load rules file {rules_path}: {exc}")
    try:
        notebook = load_notebook(artifact)
    except NotebookParseError as exc:
        return [], [], ("PARSE", artifact.name, str(exc))
    report = analyze(notebook, catalog)
    urls = {rule["id"]: rule["source_urls"] for rule in catalog if rule.get("source_urls")}
    findings = [{"rule": f.rule, "severity": f.severity, "object": _where(notebook, f), "message": f.message,
                 **({"source_urls": urls[f.rule]} if f.rule in urls else {})}
                for f in report.findings]
    return findings, build_test_results(catalog, report, findings), None


def _outcome(findings: list[dict], test_results: list[dict]) -> tuple[str, str, int, int]:
    """``(status, message, error_count, warning_count)`` for a finished run."""
    errors, warnings = severity_counts(findings)
    if not findings:
        checked = sum(1 for row in test_results if row["status"] == "pass")
        return "passed", f"notebook lint passed with no findings ({checked} rule(s) checked)", 0, 0
    status = "failed" if errors else "warning"
    return status, f"notebook lint found {len(findings)} finding(s) (errors: {errors}, warnings: {warnings})", \
        errors, warnings


def _write(result: WrapperResult, rules_path: Path) -> None:
    env = build_envelope(
        EnvelopeIdentity("notebook", str(result.artifact_path)),
        status=result.status,
        message=result.message,
        findings=result.findings,
        native_output_path_str=str(result.native_out) if result.native_out else "",
        duration_ms=result.duration_ms,
        started_at=result.started_at,
    )
    env["rules_file"] = str(rules_path)
    env["test_results"] = result.test_results or []
    attach_report(env, result.output_path)
    write_envelope(result.output_path, env)


def _log_findings(level: int, findings: list[dict]) -> None:
    if not findings or level < _VERBOSITY_LEVELS["verbose"]:
        return
    try:
        width = max(shutil.get_terminal_size().columns, 80)
    except OSError:
        width = 120
    log(findings_table(findings, width))


def _under_ci() -> bool:
    """A CI variable that is on: ``CI=false`` and ``CI=0`` are not CI."""
    return any(os.environ.get(name, "").strip().lower() not in ("", "0", "false", "no") for name in _CI_VARIABLES)


def _failure_severity(rule: str, service_export: bool) -> str:
    """An export Fabric shaped that the checker can't read: a warning, an error under CI, never a pass.

    A local notebook or a rules file that can't be read is its author's to fix, so it stays an error.
    """
    return "warning" if rule == "PARSE" and service_export and not _under_ci() else "error"


def run_notebook(args: argparse.Namespace) -> int:
    """Run the notebook analyzer on ``args.artifact_path`` and return an exit code."""
    artifact = Path(args.artifact_path).resolve()
    if not artifact.exists():
        print(f"::error::Notebook artifact path not found: {artifact}", file=sys.stderr)
        return 1
    rules_path = Path(getattr(args, "rules_path", "") or metadata_path(NOTEBOOK_RULES, default_repo_root())).resolve()
    stem = artifact.stem
    output_path = Path(args.output_path) if getattr(args, "output_path", "") else envelope_path("notebook", stem)
    native_out = native_output_path("notebook", stem, "json", beside=output_path)
    native_out.parent.mkdir(parents=True, exist_ok=True)

    level = _verbosity()
    if level >= _VERBOSITY_LEVELS["default"]:
        rule = "=" * 32
        log(f"{rule}\nNotebook Static Analysis  →  {stem}\n{rule}")
        log(f"📋 Artifact: {artifact}")
        if level >= _VERBOSITY_LEVELS["verbose"]:
            log(f"📏 Rules:    {rules_path}")
        log(f"📊 Envelope: {output_path}\n📄 Native JSON: {native_out}\n")

    with Timer() as timer:
        findings, test_results, failure = _analyze(artifact, rules_path)
    if failure is not None:
        rule, obj, message = failure
        severity = _failure_severity(rule, getattr(args, "service_export", False))
        findings = [{"rule": rule, "severity": severity, "object": obj, "message": message}]
        status, error_count, warning_count = ("error", 1, 0) if severity == "error" else ("warning", 0, 1)
    else:
        status, message, error_count, warning_count = _outcome(findings, test_results)
    native_out.write_text(json.dumps(findings, indent=2), encoding="utf-8")
    _write(WrapperResult(output_path, status, findings, artifact, message=message, native_out=native_out,
                         duration_ms=timer.elapsed_ms, started_at=timer.started_at, test_results=test_results),
           rules_path)

    if level >= _VERBOSITY_LEVELS["default"]:
        log(f"{'✅' if status == 'passed' else '⚠️' if status == 'warning' else '❌'} {message}")
        _log_findings(level, findings)
    if error_count:
        print(f"::error::{message}", file=sys.stderr)
        return 1
    if warning_count:
        print(f"::warning::{message}", file=sys.stderr)
    return 0


def main() -> int:
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Run fab-test's Fabric notebook static analyzer")
    parser.add_argument("--artifact-path", required=True, help="A .Notebook folder, notebook-content.* file or .ipynb")
    parser.add_argument("--rules-path", default="", help="Notebook rules JSON (default: packaged notebook-rules.json)")
    parser.add_argument("--output-path", default="", help="Path to write the envelope JSON")
    parser.add_argument("--verbose", "--v", action="store_true", default=False, help="Enable verbose output")
    parser.add_argument("--service-export", action="store_true", default=False,
                        help="The notebook is a workspace export: unreadable is a warning, an error under CI")
    args = parser.parse_args()
    if args.verbose:
        os.environ["ANALYZER_VERBOSITY"] = "verbose"
    raise SystemExit(run_notebook(args))


if __name__ == "__main__":
    main()

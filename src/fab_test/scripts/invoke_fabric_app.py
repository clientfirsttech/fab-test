#!/usr/bin/env python3
"""Invoke fab-test's own Fabric App (Rayfin) static analyzer.

Reads a Rayfin source project (``rayfin/rayfin.yml`` beside ``package.json``)
or a deployed item's ``NAME.AppBackend`` folder, and applies the rules in
``fabric-app-rules.json`` (Fabric App Static Analysis epic). Pure Python: it
reads files only, and never runs the app's code or contacts a service.
"""

from __future__ import annotations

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
from ._fabric_app_checks import DEFAULT_CHECKS, CheckError, parse_checks
from ._fabric_app_lint import analyze
from ._fabric_app_project import app_stem, is_fabric_app, rayfin_version
from ._metadata import FABRIC_APP_RULES, default_repo_root, metadata_path
from ._notebook_catalog import load_catalog
from ._report_html import attach_report
from ._table_style import findings_table

ANALYZER = "fabric_app"
_VERBOSITY_LEVELS = {"summary": 0, "default": 1, "verbose": 2, "debug": 3}
_ICONS = {"passed": "✅", "warning": "⚠️"}


def _verbosity() -> int:
    return _VERBOSITY_LEVELS.get(os.environ.get("ANALYZER_VERBOSITY", "default").lower().strip(), 1)


def log(message: str) -> None:
    """Print to stdout, or to stderr under ``ANALYZER_OUTPUT_MODE=json`` like every wrapper."""
    print(message, file=sys.stderr if os.environ.get("ANALYZER_OUTPUT_MODE", "").lower() == "json" else sys.stdout)


def _run_checks(artifact: Path, rules_path: Path, base_ref: str | None,
                checks: tuple[str, ...]) -> tuple[list[dict], list[dict]]:
    """``(findings, test_results)``; a folder or rules file that can't be used is a finding."""
    if not is_fabric_app(artifact):
        return [{"rule": "PARSE", "severity": "error", "object": artifact.name, "check": "rules",
                 "message": f"{artifact} is neither a Rayfin project (rayfin/rayfin.yml beside package.json) "
                            "nor a .AppBackend folder"}], []
    try:
        catalog = load_catalog(rules_path)
    except (OSError, ValueError) as exc:
        return [{"rule": "RULES", "severity": "error", "object": rules_path.name, "check": "rules",
                 "message": f"could not load rules file {rules_path}: {exc}"}], []
    return analyze(artifact, catalog, base_ref=base_ref, checks=frozenset(checks))


def _outcome(findings: list[dict], test_results: list[dict]) -> tuple[str, str]:
    """``(status, message)`` for a finished run. Info findings alone still pass."""
    errors, warnings = severity_counts(findings)
    checked = sum(1 for row in test_results if row["status"] != "skip" and row["rule"] != "APP.unapplied")
    if not findings:
        return "passed", f"fabric-app found nothing to fix ({checked} rule(s) checked)"
    status = "failed" if errors else "warning" if warnings else "passed"
    return status, f"fabric-app has {len(findings)} finding(s) (errors: {errors}, warnings: {warnings})"


def _log_findings(level: int, findings: list[dict]) -> None:
    if not findings or level < _VERBOSITY_LEVELS["verbose"]:
        return
    try:
        width = max(shutil.get_terminal_size().columns, 80)
    except OSError:
        width = 120
    log(findings_table(findings, width))


def run_fabric_app(args: argparse.Namespace) -> int:
    """Check the app at ``args.artifact_path`` and return an exit code."""
    artifact = Path(args.artifact_path).resolve()
    rules_path = Path(args.rules_path or metadata_path(FABRIC_APP_RULES, default_repo_root())).resolve()
    stem = app_stem(artifact)
    output_path = Path(args.output_path) if args.output_path else envelope_path(ANALYZER, stem)
    native_out = native_output_path(ANALYZER, stem, "json", beside=output_path)
    native_out.parent.mkdir(parents=True, exist_ok=True)
    version = rayfin_version(artifact)
    checks = tuple(args.check)

    level = _verbosity()
    if level >= _VERBOSITY_LEVELS["default"]:
        rule = "=" * 32
        log(f"{rule}\nFabric App Static Analysis  →  {stem}\n{rule}")
        log(f"📋 Artifact: {artifact}\n📦 Rayfin:   {version or 'version unknown (no lockfile)'}")
        if level >= _VERBOSITY_LEVELS["verbose"]:
            log(f"📏 Rules:    {rules_path}")
        log(f"📊 Envelope: {output_path}\n📄 Native JSON: {native_out}\n")

    with Timer() as timer:
        findings, test_results = _run_checks(artifact, rules_path, getattr(args, "base_ref", None), checks)
    status, message = _outcome(findings, test_results)
    native_out.write_text(json.dumps(findings, indent=2), encoding="utf-8")
    _write(WrapperResult(output_path, status, findings, artifact, message=message, native_out=native_out,
                         duration_ms=timer.elapsed_ms, started_at=timer.started_at, test_results=test_results),
           rules_path, version, checks)

    if level >= _VERBOSITY_LEVELS["default"]:
        log(f"{_ICONS.get(status, '❌')} {message}")
        _log_findings(level, findings)
    if status == "failed":
        print(f"::error::{message}", file=sys.stderr)
        return 1
    if status == "warning":
        print(f"::warning::{message}", file=sys.stderr)
    return 0


def _write(result: WrapperResult, rules_path: Path, version: str | None, checks: tuple[str, ...]) -> None:
    env = build_envelope(
        EnvelopeIdentity(ANALYZER, str(result.artifact_path)),
        status=result.status,
        message=result.message,
        findings=result.findings,
        native_output_path_str=str(result.native_out),
        duration_ms=result.duration_ms,
        started_at=result.started_at,
    )
    env["rules_file"] = str(rules_path)
    env["rayfin_version"] = version
    env["checks"] = list(checks)
    env["test_results"] = result.test_results or []
    attach_report(env, result.output_path)
    write_envelope(result.output_path, env)


def main() -> None:
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Run fab-test's Fabric App (Rayfin) static analyzer")
    parser.add_argument("--artifact-path", required=True, help="A Rayfin project folder or a .AppBackend folder")
    parser.add_argument("--rules-path", default="", help="Rules JSON (default: packaged fabric-app-rules.json)")
    parser.add_argument("--output-path", default="", help="Path to write the envelope JSON")
    parser.add_argument("--check", default=None, help="Comma list of checks (default: every check)")
    parser.add_argument("--base-ref", default=None, help="Git ref whose package.json version VER-03 compares with")
    parser.add_argument("--verbose", "--v", action="store_true", default=False, help="Enable verbose output")
    args = parser.parse_args()
    try:
        args.check = DEFAULT_CHECKS if args.check is None else parse_checks(args.check, "--check")
    except CheckError as exc:
        parser.error(str(exc))  # exit 2, as fab-test itself refuses it
    if args.verbose:
        os.environ["ANALYZER_VERBOSITY"] = "verbose"
    raise SystemExit(run_fabric_app(args))


if __name__ == "__main__":
    main()

"""fabric-app under `all --workspace`: report what it couldn't check, never run local projects instead.

fabric-app reads a project's files; checking a deployed app is the Fabric App Service Mode epic. Until then
`fabric-app --workspace` exits 2 (``_fabric_app_parser.py``), but `all --workspace` must still run every
other analyzer, so fabric-app writes one envelope for the workspace with one ``APP.unapplied`` finding
naming every check it couldn't apply: a warning locally and an error under CI (decision 12), so a pipeline
can't go green believing its apps were checked.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from ._analyzer_envelope import EnvelopeIdentity, build_envelope, write_envelope
from ._ci import under_ci
from ._cli_utils import narrate
from ._fabric_app_checks import DEFAULT_CHECKS, listed
from ._fabric_app_lint import UNAPPLIED
from ._report_html import render_report
from ._service_export import _safe

ANALYZER = "fabric_app"


def _checks(args: argparse.Namespace) -> tuple[str, ...]:
    return tuple(getattr(args, "fabric_app_checks", None) or DEFAULT_CHECKS)


def unapplied_finding(workspace: str, checks: tuple[str, ...]) -> dict[str, Any]:
    """The one finding: every selected check, why none ran, and what to run instead."""
    named = f"the {listed(list(checks))} check{'s' if len(checks) > 1 else ''}"
    verb = "weren't" if len(checks) > 1 else "wasn't"
    return {
        "rule": UNAPPLIED,
        "severity": "error" if under_ci() else "warning",
        "object": workspace,
        "check": ",".join(checks),
        "message": (f"{named} {verb} applied: fabric-app reads a project's files, not a deployed app, so it "
                    f"can't check workspace {workspace}. Run `fab-test fabric-app` on the Rayfin source "
                    "project or the .AppBackend folder Git integration commits"),
    }


def _write_report(envelope: dict[str, Any], path: Path) -> None:
    target = path.parent / "report.html"
    target.write_text(render_report(envelope, base_dir=target.parent), encoding="utf-8")
    envelope["native_html_output_path"] = str(target)


def workspace_unapplied(args: argparse.Namespace, output_dir: Path, manifest: Any = None, *,
                        report: bool = False) -> tuple[str, int] | None:
    """Write the workspace's envelope and return ``(stem, exit code)``; None for a dry run, which writes nothing."""
    workspace = str(args.resolved_mode.workspace)
    checks = _checks(args)
    finding = unapplied_finding(workspace, checks)
    output_format = getattr(args, "output_format", "text")
    if getattr(args, "dry_run", False):
        narrate(f"\nfab-test {ANALYZER} — dry run: can't check deployed apps yet, so workspace {workspace} gets one "
                f"{UNAPPLIED} {finding['severity']} ({', '.join(checks)})", output_format=output_format)
        return None
    stem = _safe(workspace)
    path = output_dir / ANALYZER / stem / "envelope.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    failed = finding["severity"] == "error"
    status = "failed" if failed else "warning"
    envelope = build_envelope(EnvelopeIdentity(ANALYZER, workspace), status=status, message=finding["message"],
                              findings=[finding])
    envelope.update({"checks": list(checks), "rayfin_version": None, "test_results": []})
    if report:
        _write_report(envelope, path)
    write_envelope(path, envelope)
    if manifest is not None:
        manifest.record_artifact(ANALYZER, stem, status, str(path), int(failed), int(not failed),
                                 detail=finding["message"], duration_ms=0)
    return stem, int(failed)

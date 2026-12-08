"""The notebook analyzer: checks, applicability and the rule catalog together.

Notebook Hygiene epic. ``analyze`` runs every check on a notebook from
``load_notebook`` and keeps what the catalog (``_notebook_catalog``) switches
on: an active, enabled rule's hits become findings with the catalog's
severity, and it gets an applicability entry, in catalog order. Disabled and planned rules
leave no trace. See plan/notebook-rule-set.md for what each rule checks.
"""

from __future__ import annotations

from typing import Any, NamedTuple

from ._notebook_applicability import RuleApplicability, applicability
from ._notebook_catalog import is_active
from ._notebook_checks import scan
from ._notebook_source import Notebook


class Finding(NamedTuple):
    rule: str
    severity: str
    cell: int
    line: int
    message: str


class AnalysisReport(NamedTuple):
    findings: list[Finding]
    applicability: list[RuleApplicability]


def analyze(notebook: Notebook, catalog: list[dict[str, Any]]) -> AnalysisReport:
    """Findings and applicability for every active, enabled catalog rule."""
    rules = [rule for rule in catalog if is_active(rule) and not rule.get("disabled")]
    severity = {rule["id"]: rule.get("severity", "error") for rule in rules}
    hits, facts = scan(notebook)
    findings = [Finding(hit.rule, severity[hit.rule], hit.cell, hit.line, hit.message)
                for hit in hits if hit.rule in severity]
    return AnalysisReport(findings, [applicability(rule["id"], facts) for rule in rules])


def build_test_results(
    catalog: list[dict[str, Any]], report: AnalysisReport, findings: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """One row per active catalog rule for the HTML report, in catalog order.

    A rule that fired has a row per finding with its severity as status; one
    that applied cleanly is ``pass``; one that was ``not_applicable`` or
    ``unknown`` is ``skip`` with the reason, never ``pass``; a disabled rule is
    ``skip`` with the reason ``rules.notebook.disable`` gave, if any.
    """
    status = {entry.rule: entry for entry in report.applicability}
    rows = []
    for rule in filter(is_active, catalog):
        base = {"rule": rule["id"], "severity": rule.get("severity", "error"), "object": ""}
        if "source_urls" in rule:
            base["source_urls"] = rule["source_urls"]
        hits = [f for f in findings if f["rule"] == rule["id"]]
        if hits:
            rows += [{**base, "object": f["object"], "message": f["message"], "status": f["severity"]} for f in hits]
        elif rule.get("disabled"):
            reason = rule.get("disabled_reason")
            rows.append({**base, "message": f"disabled: {reason}" if reason else rule.get("description", ""),
                         "status": "skip"})
        elif status[rule["id"]].status == "applicable":
            rows.append({**base, "message": rule.get("description", ""), "status": "pass"})
        else:
            rows.append({**base, "message": status[rule["id"]].reason, "status": "skip"})
    return rows

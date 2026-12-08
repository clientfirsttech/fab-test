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

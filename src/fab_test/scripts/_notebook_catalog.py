"""The notebook rule catalog: ``metadata/rules/notebook-rules.json`` (Notebook Hygiene epic).

A catalog is ``{"rules": [...]}``. Each rule has a unique string ``id`` and may
set ``severity`` (``error``, ``warning`` or ``info``), ``status`` (``active``,
or ``planned`` to keep it out of a run), ``disabled``, and ``ruff`` (the codes of
Ruff rules that make the same check, for reference only). A catalog that breaks
any of these is refused with a message naming the rule and the problem.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ._metadata import NOTEBOOK_RULES, PACKAGED_METADATA

SEVERITIES = ("error", "warning", "info")
_STATUSES = ("active", "planned")


class NotebookCatalogError(ValueError):
    """The catalog can't be used; the message says which rule and why."""


def load_catalog(path: Path | None = None) -> list[dict[str, Any]]:
    """The ``"rules"`` list of the catalog at ``path``, or of the packaged one."""
    path = path if path is not None else PACKAGED_METADATA / NOTEBOOK_RULES
    data = json.loads(path.read_text(encoding="utf-8"))
    rules = data.get("rules") if isinstance(data, dict) else None
    if not isinstance(rules, list):
        raise NotebookCatalogError("a rules file is an object with a 'rules' list")
    seen: set[str] = set()
    for rule in rules:
        if not isinstance(rule, dict) or not isinstance(rule.get("id"), str):
            raise NotebookCatalogError("every rule is an object with a string 'id'")
        if rule["id"] in seen:
            raise NotebookCatalogError(f"duplicate rule id {rule['id']}")
        seen.add(rule["id"])
        if rule.get("status", "active") not in _STATUSES:
            raise NotebookCatalogError(f"rule {rule['id']} has status {rule['status']!r}; use 'active' or 'planned'")
        if rule.get("severity", "error") not in SEVERITIES:
            raise NotebookCatalogError(
                f"rule {rule['id']} has severity {rule['severity']!r}; use 'error', 'warning' or 'info'"
            )
        ruff = rule.get("ruff", [])
        if not (isinstance(ruff, list) and all(isinstance(code, str) for code in ruff)):
            raise NotebookCatalogError(f"rule {rule['id']} has ruff {ruff!r}; use a list of Ruff rule codes")
    return rules


def is_active(rule: dict[str, Any]) -> bool:
    """Whether a rule runs: ``planned`` rules stay in the catalog but out of every run."""
    return rule.get("status", "active") == "active"


_MAX_REASON_LENGTH = 200


def _reasons(disable: Any, section: str) -> dict[str, str]:
    """``{rule ID: reason}`` from ``rules.<section>.disable``; empty for the plain list form."""
    if not isinstance(disable, dict):
        return {}
    for rule_id, reason in disable.items():
        one_line = isinstance(reason, str) and reason.strip() and reason.isprintable()
        if not one_line or len(reason) > _MAX_REASON_LENGTH:
            raise NotebookCatalogError(
                f"rules.{section}.disable.{rule_id}: the reason must be one line of at most "
                f"{_MAX_REASON_LENGTH} printable characters, got {reason!r:.60}"
            )
    return {rule_id: reason.strip() for rule_id, reason in disable.items()}


def apply_overlay(catalog_path: Path, overlay: dict[str, Any], section: str = "notebook") -> dict[str, Any]:
    """The catalog document at ``catalog_path`` with ``rules.<section>`` from fab-test.yml applied.

    ``disable`` lists rule IDs, or maps each to a reason the report shows in its
    skip row; ``severity`` maps an ID to ``error``, ``warning`` or ``info``. An
    unknown rule ID or severity is refused. The file itself is never changed.
    """
    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    rules = [dict(rule) for rule in data.get("rules", [])]
    disable, severity = overlay.get("disable", []), overlay.get("severity", {})
    unknown = sorted((set(disable) | set(severity)) - {rule["id"] for rule in rules})
    if unknown:
        raise NotebookCatalogError(f"rules.{section} names rule ID(s) not in {catalog_path.name}: {', '.join(unknown)}")
    bad = {rule_id: label for rule_id, label in severity.items() if label not in SEVERITIES}
    if bad:
        rule_id, label = next(iter(bad.items()))
        raise NotebookCatalogError(
            f"rules.{section}.severity.{rule_id}: unknown severity {label!r}; use {', '.join(SEVERITIES)}"
        )
    reasons = _reasons(disable, section)
    for rule in rules:
        if rule["id"] in disable:
            rule["disabled"] = True
            if rule["id"] in reasons:
                rule["disabled_reason"] = reasons[rule["id"]]
        if rule["id"] in severity:
            rule["severity"] = severity[rule["id"]]
    return {**data, "rules": rules}

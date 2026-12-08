"""The notebook rule catalog: ``metadata/rules/notebook-rules.json`` (Notebook Hygiene epic).

A catalog is ``{"rules": [...]}``. Each rule has a unique string ``id`` and may
set ``severity`` (``error``, ``warning`` or ``info``), ``status`` (``active``,
or ``planned`` to keep it out of a run) and ``disabled``. A catalog that breaks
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
        raise NotebookCatalogError("a notebook rules file is an object with a 'rules' list")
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
    return rules


def is_active(rule: dict[str, Any]) -> bool:
    """Whether a rule runs: ``planned`` rules stay in the catalog but out of every run."""
    return rule.get("status", "active") == "active"

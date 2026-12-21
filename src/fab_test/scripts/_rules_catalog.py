"""Every packaged rule as this project's config leaves it (Rules Catalog epic).

`fab-test rules` lists what a run would check. It applies the same overlays a
run applies (`_rule_overlay`), so a bad rule ID fails here exactly as it would
fail a run. One difference is deliberate: a rule config turns off is marked
``off (config)`` instead of being dropped (BPA's overlay removes it), because
a list that silently omits a disabled rule can't say what will not run.

Pure apart from reading the rule files it is handed: no tool, no artifact.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ._rule_overlay import (
    RuleOverlayError,
    apply_fabric_app_overlay,
    apply_notebook_overlay,
    apply_overlay,
    apply_pbir_overlay,
    apply_rdl_overlay,
)

PACKAGED = "packaged"
ON, OFF_CONFIG, OFF_PACKAGED, PLANNED = "on", "off (config)", "off (packaged)", "planned"

ARTIFACT_TYPES = {"bpa": "Semantic model", "pbir": "Report", "rdl": "Paginated report", "notebook": "Notebook",
                  "fabric_app": "Fabric App"}

# Where each analyzer command's rules come from. Every key of
# ANALYZER_REGISTRY must appear here (tests/test_rules_catalog.py), so a new
# analyzer can't ship without deciding whether `fab-test rules` lists it.
CATALOG, TOOL, NONE = "catalog", "tool", "none"


@dataclass(frozen=True)
class RuleSource:
    kind: str
    note: str = ""


RULE_SOURCES: dict[str, RuleSource] = {
    "bpa": RuleSource(CATALOG),
    "pbir": RuleSource(CATALOG),
    "rdl": RuleSource(CATALOG),
    "notebook": RuleSource(CATALOG),
    "fabric_app": RuleSource(CATALOG),
    "a11y": RuleSource(TOOL, "pbir-a11y lists its checks with `explain`"),
    # pqlint keeps its rules and has no way to list them; NONE keeps it out of the list without a warning.
    "pql_lint": RuleSource(NONE, "runs pqlint, which keeps its rules to itself"),
    "pql_test": RuleSource(NONE, "runs DAX tests the user writes"),
    "playwright": RuleSource(NONE, "renders the test cases the user writes"),
    "data_agent": RuleSource(NONE, "runs prompt tests the user writes"),
    "sqldb_test": RuleSource(NONE, "runs T-SQL unit tests the user writes"),
    "dependencies": RuleSource(NONE, "maps report dependencies; it checks no rules"),
}


@dataclass(frozen=True)
class CatalogRule:
    """One rule as the next run would treat it."""

    analyzer: str
    artifact_type: str
    id: str
    name: str
    category: str
    severity: str
    packaged_severity: str
    state: str
    origin: str
    description: str
    learn_more: tuple[str, ...] = ()
    disabled_reason: str = ""


def _bpa_severity(value: Any) -> str:
    """Tabular Editor's scale: 3 and above fails a run, 2 warns, below that informs."""
    level = value if isinstance(value, (int, float)) and not isinstance(value, bool) else 1
    return "error" if level >= 3 else "warning" if level == 2 else "info"


@dataclass(frozen=True)
class _Shape:
    """How one analyzer's rule file spells the fields the catalog needs."""

    apply: Callable[[Path, dict[str, Any]], Any]
    id_key: str
    severity: Callable[[dict[str, Any]], str]
    name_key: str = "name"
    description_key: str = "description"
    category_key: str = ""


_SHAPES = {
    "bpa": _Shape(apply_overlay, "ID", lambda r: _bpa_severity(r.get("Severity")), "Name", "Description", "Category"),
    "pbir": _Shape(apply_pbir_overlay, "id", lambda r: str(r.get("logType") or "warning")),
    "rdl": _Shape(apply_rdl_overlay, "id", lambda r: str(r.get("severity") or "warning")),
    "notebook": _Shape(apply_notebook_overlay, "id", lambda r: str(r.get("severity") or "warning")),
    "fabric_app": _Shape(apply_fabric_app_overlay, "id", lambda r: str(r.get("severity") or "warning")),
}


def _rules_of(document: Any) -> list[dict[str, Any]]:
    return document if isinstance(document, list) else list(document.get("rules", []))


def _state(packaged: dict[str, Any], resolved: dict[str, Any] | None) -> str:
    if packaged.get("status") == PLANNED:
        return PLANNED
    if packaged.get("disabled"):
        return OFF_PACKAGED
    if resolved is None or resolved.get("disabled"):
        return OFF_CONFIG
    return ON


def _urls(value: Any) -> tuple[str, ...]:
    """``source_urls`` as a tuple; one string is one link, not one entry per character."""
    if isinstance(value, str):
        return (value,) if value else ()
    return tuple(str(url) for url in value) if isinstance(value, (list, tuple)) else ()


def _extend_state(rule: dict[str, Any]) -> str:
    """An extend file is the project's own: a rule it turns off is off by config, never by the package."""
    if rule.get("status") == PLANNED:
        return PLANNED
    return OFF_CONFIG if rule.get("disabled") else ON


def _entry(analyzer: str, shape: _Shape, rule: dict[str, Any], **values: Any) -> CatalogRule:
    return CatalogRule(
        analyzer=analyzer,
        artifact_type=ARTIFACT_TYPES[analyzer],
        id=str(rule[shape.id_key]),
        name=str(rule.get(shape.name_key) or ""),
        category=str(rule.get(shape.category_key) or "") if shape.category_key else "",
        description=str(rule.get(shape.description_key) or ""),
        learn_more=_urls(rule.get("source_urls")),
        disabled_reason=str(rule.get("disabled_reason") or ""),
        **values,
    )


def _analyzer_rules(analyzer: str, overlay: dict[str, Any], rule_file: Path) -> list[CatalogRule]:
    shape = _SHAPES[analyzer]
    packaged = _rules_of(json.loads(rule_file.read_text(encoding="utf-8")))
    try:
        resolved = _rules_of(shape.apply(rule_file, overlay))
    except (OSError, ValueError) as exc:
        raise RuleOverlayError(f"rules.{analyzer}.extend could not be read: {exc}") from exc
    packaged_ids = {rule[shape.id_key] for rule in packaged}
    # Overlays append extend rules after the packaged ones; BPA's also drops
    # the disabled ones, so position can't tell them apart -- the ID can.
    kept = {rule[shape.id_key]: rule for rule in resolved if rule[shape.id_key] in packaged_ids}
    extended = [rule for rule in resolved if rule[shape.id_key] not in packaged_ids]
    entries = []
    for rule in packaged:
        current = kept.get(rule[shape.id_key])
        shown = current or rule
        entries.append(_entry(analyzer, shape, shown, severity=shape.severity(shown),
                              packaged_severity=shape.severity(rule), state=_state(rule, current), origin=PACKAGED))
    extend_origin = str(overlay.get("extend") or "")
    entries.extend(
        _entry(analyzer, shape, rule, severity=shape.severity(rule), packaged_severity=shape.severity(rule),
               state=_extend_state(rule), origin=extend_origin)
        for rule in extended
    )
    return entries


def effective_catalog(rules_config: dict[str, Any], rule_files: dict[str, Path]) -> list[CatalogRule]:
    """Every rule in ``rule_files`` (keyed bpa/pbir/rdl/notebook/fabric_app) with ``rules_config``
    -- the config's ``rules`` section -- applied, sorted by analyzer then ID.

    Raises RuleOverlayError for an overlay a run would refuse.
    """
    catalog = [
        rule
        for analyzer in _SHAPES
        if analyzer in rule_files
        for rule in _analyzer_rules(analyzer, rules_config.get(analyzer) or {}, rule_files[analyzer])
    ]
    return sorted(catalog, key=lambda rule: (rule.analyzer, rule.id.lower()))

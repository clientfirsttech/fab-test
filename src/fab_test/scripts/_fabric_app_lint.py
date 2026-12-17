"""The fabric-app analyzer: the rule catalog applied to one Fabric App.

A rule that fired has a row per finding; one that was checked and didn't is
``pass``; one that couldn't be checked is ``skip`` with the reason, never
``pass``. Planned rules leave no trace.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, NamedTuple

from . import _fabric_app_helper
from ._ci import under_ci
from ._fabric_app_budgets import Measure, budget_hits
from ._fabric_app_config_rules import Hit, config_hits, quoted
from ._fabric_app_connectors import TYPE_DEPENDENT, connector_hits, is_connector_name, load_connector_table
from ._fabric_app_package_rules import package_hits, rayfin_specs, read_packages
from ._fabric_app_project import config_file, is_source_project
from ._fabric_app_secret_rules import secret_hits
from ._fabric_app_supply_chain import supply_chain_hits
from ._fabric_app_tsconfig import tsconfig_hits
from ._fabric_app_yaml import RayfinYamlError, load_rayfin_yaml
from ._metadata import default_repo_root
from ._notebook_catalog import is_active

UNAPPLIED, UNSUPPORTED, PARSE = "APP.unapplied", "APP.unsupported", "PARSE"
# Rules that read rayfin.yml; the rest read the project's other files.
_CONFIG_FAMILIES = ("CFG-", "CON-")


class _Checked(NamedTuple):
    hits: list[Hit]
    extra: list[dict[str, Any]]  # findings that aren't catalog rules
    skipped: dict[str, str]  # rule ID -> why it wasn't checked


def _unapplied(folder: Path) -> dict[str, Any]:
    """A deployed item holds no source: a warning, and an error under CI, never a silent pass."""
    return {"rule": UNAPPLIED, "severity": "error" if under_ci() else "warning", "object": folder.name,
            "message": "this is a deployed app, so only its rayfin.yml was checked: it holds no source code, packages "
                       "or lockfile. Run fab-test fabric-app on the source project (the folder with rayfin/rayfin.yml)"}


def _check(path: Path, deployed: bool) -> _Checked:
    config = load_rayfin_yaml(path)
    for key, first, line in config.duplicates:
        if not is_connector_name(key):
            raise RayfinYamlError(f"line {line}: {'.'.join(map(str, key))} is already set on line {first}; keep one")
    table = load_connector_table()
    hits, unknown, declared = connector_hits(config, table)
    skipped = {} if declared else dict.fromkeys((*TYPE_DEPENDENT, "CON-05"), "the app declares no connectors")
    extra = []
    for connector in unknown:
        reason = (f"fab-test doesn't know connector type {quoted(connector.type)} "
                  f"(its table is from Rayfin {table['rayfin_version']})")
        skipped.update(dict.fromkeys(TYPE_DEPENDENT, reason))
        extra.append({"rule": UNSUPPORTED, "severity": "info", "object": f"{path.name}:{config.line(*connector.path)}",
                      "message": f"{connector.label}: {reason}; check its auth, operations and fields by hand"})
    return _Checked([*config_hits(config, deployed=deployed), *hits], extra, skipped)


def _helper_unapplied(reason: str) -> dict[str, Any]:
    """The Node helper can't run here (decision 12): a warning, and an error under CI."""
    return {"rule": UNAPPLIED, "severity": "error" if under_ci() else "warning", "object": "Node helper",
            "message": f"BUD-03 wasn't checked: {reason}"}


def _measure_with_helper(files: list[Path]) -> dict[Path, dict[str, Any]]:
    return _fabric_app_helper.measure(files, default_repo_root() / ".fab-test-tools")


def _source(folder: Path, enabled: dict[str, Any], measure: Measure) -> _Checked:
    """The rules over package.json, the lockfile, tsconfig and source, which a deployed item doesn't hold."""
    if not is_source_project(folder):
        return _Checked([], [], {rule: "a deployed app holds no package.json, lockfile or tsconfig"
                                 for rule in enabled if not rule.startswith(_CONFIG_FAMILIES)})
    packages = read_packages(folder)
    package, skipped = package_hits(folder, packages)
    uses_core = any(name == "@microsoft/rayfin-core" for _file, name, _spec in rayfin_specs(packages))
    compiler, compiler_skipped = tsconfig_hits(folder, uses_rayfin_core=uses_core)
    settings = {rule: spec.get("settings", {}) for rule, spec in enabled.items()}
    supply = supply_chain_hits(folder, packages, settings)
    notices = [{"rule": UNSUPPORTED, "severity": "info", "object": "package.json", "message": notice}
               for notice in supply.notices]
    secrets, secrets_skipped = secret_hits(folder)
    budgets = budget_hits(folder, settings, measure if "BUD-03" in enabled else None)
    notices += [{"rule": UNSUPPORTED, "severity": "info", "object": "source", "message": notice}
                for notice in budgets.notices]
    notices += [_helper_unapplied(budgets.unapplied)] if budgets.unapplied else []
    return _Checked([*package, *compiler, *supply.hits, *secrets, *budgets.hits], notices,
                    {**skipped, **compiler_skipped, **supply.skipped, **secrets_skipped, **budgets.skipped})


def _links(rule: dict[str, Any]) -> dict[str, Any]:
    return {"source_urls": rule["source_urls"]} if rule.get("source_urls") else {}


def analyze(folder: Path, catalog: list[dict[str, Any]],
            measure: Measure | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """``(findings, test_results)`` for the app in ``folder``; ``measure`` scores functions for BUD-03, by
    default with fab-test's Node helper."""
    active = [rule for rule in catalog if is_active(rule)]
    enabled = {rule["id"]: rule for rule in active if not rule.get("disabled")}
    path = config_file(folder)
    deployed = not is_source_project(folder)
    try:
        config = _check(path, deployed)
    except RayfinYamlError as exc:
        failure = {"rule": PARSE, "severity": "error", "object": path.name, "message": f"{path.name} {exc}"}
        reason = f"{path.name} could not be read"
        config = _Checked([], [failure], {rule: reason for rule in enabled if rule.startswith(_CONFIG_FAMILIES)})
    source = _source(folder, enabled, measure or _measure_with_helper)
    findings = ([_unapplied(folder)] if deployed else []) + config.extra + source.extra
    findings += [
        {"rule": hit.rule, "severity": enabled[hit.rule]["severity"], "object": f"{hit.file or path.name}:{hit.line}",
         "message": hit.message, **_links(enabled[hit.rule])}
        for hit in [*config.hits, *source.hits] if hit.rule in enabled
    ]
    findings = [{**finding, "check": "rules"} for finding in findings]
    return findings, _rows(active, findings, {**config.skipped, **source.skipped})


def _rows(active: list[dict], findings: list[dict], skipped: dict[str, str]) -> list[dict[str, Any]]:
    catalog_ids = {rule["id"] for rule in active}
    rows = [{**f, "status": f["severity"]} for f in findings if f["rule"] not in catalog_ids]
    for rule in active:
        hits = [f for f in findings if f["rule"] == rule["id"]]
        if hits:
            rows += [{**f, "status": f["severity"]} for f in hits]
            continue
        base = {"rule": rule["id"], "severity": rule["severity"], "object": "", **_links(rule)}
        reason = skipped.get(rule["id"])
        if rule.get("disabled"):
            why = rule.get("disabled_reason")
            rows.append({**base, "message": f"disabled: {why}" if why else rule["description"], "status": "skip"})
        elif reason:
            rows.append({**base, "message": reason, "status": "skip"})
        else:
            rows.append({**base, "message": rule["description"], "status": "pass"})
    return rows

"""The fabric-app analyzer: the rule catalog applied to one Fabric App.

A rule that fired has a row per finding; one that was checked and didn't is
``pass``; one that couldn't be checked is ``skip`` with the reason, never
``pass``. Planned rules leave no trace.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

from . import _fabric_app_helper, _fabric_app_secret_scan
from ._ci import under_ci
from ._fabric_app_auth import AUTH_RULES, Auth, auth_hits
from ._fabric_app_base_ref import Ver03, ver03_hits
from ._fabric_app_budgets import Measure, budget_hits
from ._fabric_app_checks import CHECKS, check_of, listed
from ._fabric_app_config_rules import Hit, config_hits, quoted
from ._fabric_app_connector_source import SOURCE_CON_RULES, ConnectorSource, connector_source_hits
from ._fabric_app_connectors import (
    TYPE_DEPENDENT,
    connector_hits,
    is_connector_name,
    load_connector_table,
    read_connectors,
)
from ._fabric_app_gitleaks import GitleaksUnavailableError, ensure_gitleaks, gitleaks_config, platform_key
from ._fabric_app_helper import HelperUnavailableError
from ._fabric_app_node import ToolCheck, skip_rows, tool_unapplied
from ._fabric_app_package_rules import package_hits, rayfin_specs, read_packages
from ._fabric_app_project import config_file, is_source_project
from ._fabric_app_project_lint import lint_check
from ._fabric_app_secret_rules import secret_hits
from ._fabric_app_supply_chain import supply_chain_hits
from ._fabric_app_tsconfig import tsconfig_hits
from ._fabric_app_types import type_check
from ._fabric_app_yaml import RayfinYamlError, load_rayfin_yaml
from ._notebook_catalog import is_active
from ._tool_cache import user_tool_cache

UNAPPLIED, UNSUPPORTED, PARSE = "APP.unapplied", "APP.unsupported", "PARSE"
Scan = Callable[[Path], list[dict[str, Any]]]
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


def _tool_unapplied(rules: list[str], tool: str, reason: str, check: str) -> dict[str, Any]:
    """A tool can't run here (decision 12): one finding naming every rule it stopped."""
    return tool_unapplied(rules, tool, reason, check)


def _tools_root() -> Path:
    """Per user, never the checkout's ``.fab-test-tools``: a project must not supply the tools that check it."""
    return user_tool_cache()


def _measure_with_helper(files: list[Path]) -> dict[Path, dict[str, Any]]:
    return _fabric_app_helper.measure(files, _tools_root())


def _once(measure: Measure) -> Measure:
    """``measure`` run at most once per file list, so BUD-03 and the AUTH rules share one Node run."""
    seen: dict[tuple[Path, ...], dict[Path, dict[str, Any]] | HelperUnavailableError] = {}

    def run(files: list[Path]) -> dict[Path, dict[str, Any]]:
        key = tuple(files)
        if key not in seen:
            try:
                seen[key] = measure(files)
            except HelperUnavailableError as exc:
                seen[key] = exc
        answer = seen[key]
        if isinstance(answer, HelperUnavailableError):
            raise answer
        return answer

    return run


def _scan_with_gitleaks(folder: Path) -> list[dict[str, Any]]:
    gitleaks = ensure_gitleaks(_tools_root() / "fabric-app-toolchain", gitleaks_config(), platform_key())
    return _fabric_app_secret_scan.scan(folder, gitleaks)


def _gitleaks_findings(folder: Path, enabled: dict[str, Any], scan: Scan) -> tuple[list[dict[str, Any]], dict]:
    """SEC-03's findings, or why it couldn't run; gitleaks isn't fetched when SEC-03 is off."""
    if "SEC-03" not in enabled:
        return [], {}
    try:
        leaks = scan(folder)
    except GitleaksUnavailableError as exc:
        return [_tool_unapplied(["SEC-03"], "gitleaks", str(exc), "secrets")], {"SEC-03": str(exc)}
    rule = enabled["SEC-03"]
    return [{**_fabric_app_secret_scan.finding(leak, rule["severity"]), **_links(rule)} for leak in leaks], {}


def _connector_source(folder: Path, enabled: dict[str, Any], measure: Measure) -> ConnectorSource:
    """CON-04, 07 and 08, which compare rayfin.yml's connectors with the code; skipped when rayfin.yml can't be read."""
    if not any(rule in enabled for rule in SOURCE_CON_RULES):
        return ConnectorSource([], {}, "")
    path = config_file(folder)
    try:
        config = load_rayfin_yaml(path)
    except RayfinYamlError:
        return ConnectorSource([], dict.fromkeys(SOURCE_CON_RULES, f"{path.name} could not be read"), "")
    connectors, _ = read_connectors(config)
    return connector_source_hits(folder, config, connectors, load_connector_table(), measure)


def _source(folder: Path, enabled: dict[str, Any], measure: Measure, scan: Scan, base_ref: str | None) -> _Checked:
    """The rules over package.json, the lockfile, tsconfig and source, which a deployed item doesn't hold."""
    if not is_source_project(folder):
        return _Checked([], [], {rule: "a deployed app holds no package.json, lockfile or tsconfig"
                                 for rule in enabled
                                 if not rule.startswith(_CONFIG_FAMILIES) or rule in SOURCE_CON_RULES})
    leaks, leaks_skipped = _gitleaks_findings(folder, enabled, scan)
    if not any(check_of(rule) == "rules" for rule in enabled):
        return _Checked([], leaks, leaks_skipped)  # rules not selected: no Node helper, no git
    packages = read_packages(folder)
    package, skipped = package_hits(folder, packages)
    bumped = ver03_hits(folder, packages.root, base_ref) if "VER-03" in enabled else Ver03([], {}, "")
    notices = [_tool_unapplied(["VER-03"], "git", bumped.unapplied, "rules")] if bumped.unapplied else []
    uses_core = any(name == "@microsoft/rayfin-core" for _file, name, _spec in rayfin_specs(packages))
    compiler, compiler_skipped = tsconfig_hits(folder, uses_rayfin_core=uses_core)
    settings = {rule: spec.get("settings", {}) for rule, spec in enabled.items()}
    supply = supply_chain_hits(folder, packages, settings)
    notices += [{"rule": UNSUPPORTED, "severity": "info", "object": "package.json", "message": notice}
                for notice in supply.notices]
    secrets, secrets_skipped = secret_hits(folder)
    measure = _once(measure)
    budgets = budget_hits(folder, settings, measure if "BUD-03" in enabled else None)
    auth = auth_hits(folder, measure) if any(rule in enabled for rule in AUTH_RULES) else Auth([], {}, [], "")
    connectors = _connector_source(folder, enabled, measure)
    unparsed = list(dict.fromkeys([*budgets.notices, *auth.notices]))
    notices += [{"rule": UNSUPPORTED, "severity": "info", "object": "source", "message": notice} for notice in unparsed]
    stopped = [*(["BUD-03"] if budgets.unapplied else []),
               *(rule for rule in AUTH_RULES if auth.unapplied and rule in enabled),
               *(rule for rule in SOURCE_CON_RULES if connectors.unapplied and rule in enabled)]
    if stopped:
        reason = budgets.unapplied or auth.unapplied or connectors.unapplied
        notices.append(_tool_unapplied(stopped, "Node helper", reason, "rules"))
    return _Checked([*package, *bumped.hits, *compiler, *supply.hits, *secrets, *budgets.hits, *auth.hits,
                     *connectors.hits],
                    [*notices, *leaks],
                    {**_unparsed_skips(unparsed, enabled), **skipped, **bumped.skipped, **compiler_skipped,
                     **supply.skipped, **secrets_skipped,
                     **budgets.skipped, **auth.skipped, **connectors.skipped, **leaks_skipped})


def _unparsed_skips(unparsed: list[str], enabled: dict[str, Any]) -> dict[str, str]:
    """Decision 12: a file fab-test couldn't parse is its gap, so the rules that read source show ``skip``, never a
    pass for what wasn't read; a finding elsewhere still wins."""
    if not unparsed:
        return {}
    count = len(unparsed)
    why = (f"{count} source file{'s' if count > 1 else ''} couldn't be parsed, so {'they' if count > 1 else 'it'} "
           f"{'weren' if count > 1 else 'wasn'}'t checked there (see the {UNSUPPORTED} finding)")
    return {rule: why for rule in ("BUD-03", *AUTH_RULES, *SOURCE_CON_RULES) if rule in enabled}


def _links(rule: dict[str, Any]) -> dict[str, Any]:
    return {"source_urls": rule["source_urls"]} if rule.get("source_urls") else {}


def analyze(folder: Path, catalog: list[dict[str, Any]], measure: Measure | None = None,
            scan: Scan | None = None, base_ref: str | None = None, checks: frozenset[str] = frozenset(CHECKS)
            ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """``(findings, test_results)`` for the app in ``folder``. ``measure`` scores functions for BUD-03 and ``scan``
    finds secrets for SEC-03; by default, fab-test's Node helper and its pinned gitleaks. VER-03 compares the
    version with ``base_ref``'s, and is skipped without one. A rule whose check isn't in ``checks`` is skipped,
    and its tool never starts."""
    active = [rule for rule in catalog if is_active(rule)]
    chosen = {rule["id"]: rule for rule in active if not rule.get("disabled")}
    enabled = {rule: spec for rule, spec in chosen.items() if check_of(rule) in checks}
    ordered = [check for check in CHECKS if check in checks]
    unselected = dict.fromkeys(chosen.keys() - enabled.keys(), f"not selected: this run's checks are {listed(ordered)}")
    path = config_file(folder)
    deployed = not is_source_project(folder)
    try:
        config = _check(path, deployed) if "rules" in checks else _Checked([], [], {})
    except RayfinYamlError as exc:
        failure = {"rule": PARSE, "severity": "error", "object": path.name, "message": f"{path.name} {exc}"}
        reason = f"{path.name} could not be read"
        config = _Checked([], [failure], {rule: reason for rule in enabled if rule.startswith(_CONFIG_FAMILIES)})
    source = _source(folder, enabled, measure or _measure_with_helper, scan or _scan_with_gitleaks, base_ref)
    findings = ([_unapplied(folder)] if deployed else []) + config.extra + source.extra
    findings += [
        {"rule": hit.rule, "severity": enabled[hit.rule]["severity"], "object": f"{hit.file or path.name}:{hit.line}",
         "message": hit.message, **_links(enabled[hit.rule])}
        for hit in [*config.hits, *source.hits] if hit.rule in enabled
    ]
    tools = _tool_checks(folder, checks, deployed)
    findings = [{"check": "rules", **finding} for finding in [*findings, *tools.findings]]
    return findings, _rows(active, findings, {**config.skipped, **source.skipped, **unselected}) + tools.rows


_TOOL_CHECKS = {"types": ("tsc", type_check), "lint": ("lint", lint_check)}


def _tool_checks(folder: Path, checks: frozenset[str], deployed: bool) -> ToolCheck:
    """The project's own tsc and linters, for the checks selected; a deployed app has no source to give them."""
    findings: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for check, (rule, run) in _TOOL_CHECKS.items():
        if check not in checks:
            continue
        if deployed:
            rows += skip_rows(rule, ["."], "a deployed app holds no source to check", check)
            continue
        result = run(folder)
        findings += result.findings
        rows += result.rows
    return ToolCheck(findings, rows)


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

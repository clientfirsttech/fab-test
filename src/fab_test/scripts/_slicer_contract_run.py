"""Pair slicer contracts with reports for `fab-test pbir` (PBIR Slicer Default State epic).

Before any analyzer starts, every `*.odcs.yaml` under the artifact root that
carries `engine: fab-test` rules (and any `--contract FILE`) is read and its
calendar values resolved for `--as-of` (default: today), so a bad contract is
one exit-2 message rather than a failure mid-run. A report pairs with the
contract whose `fabTestReport` equals its `.platform` logicalId; an explicit
`--contract` applies to every report in the run. A deployed report exported
for `--workspace` carries a zeroed logicalId (Fabric's getDefinition), so it
pairs by display name with the contract of the local report of that name
(Service Mode Parity decision 2). When that can't decide, the contract is not
applied and the run says so as a finding, never silently (decision 1). The
paired rules are appended to that report's own copy of the PBIR ruleset, and a
summary goes into its envelope.
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from ._bookmark_navigators import compile_navigator_rules, read_bookmarks
from ._navigator_contract import NAVIGATORS_PROPERTY, NavigatorExpectation
from ._results_stem import results_stem
from ._scan import find_files_by_suffix
from ._slicer_calendar import CalendarError, resolve_contract, today
from ._slicer_contract import ENGINE, ContractError, SlicerExpectation, load_contract
from ._slicer_rules import compile_rules
from ._tests_dir import add_tests_dir_flag, search_roots

_ANALYZERS = ("pbir", "all", "local")
AS_OF_HELP = "Date calendar-driven slicer defaults resolve against [default: today]"
CONTRACT_SUFFIX = ".odcs.yaml"
UNASSIGNED_LOGICAL_ID = "00000000-0000-0000-0000-000000000000"  # what getDefinition exports
CONTRACT_FILE_HELP = (f"Slicer contract to use instead of the *{CONTRACT_SUFFIX} that pairs with each report "
                      "by its logicalId (a deployed report: by the display name of the local report that has it)")


@dataclass(frozen=True)
class ResolvedContract:
    path: Path
    report_logical_id: str
    as_of: datetime.date
    expectations: list[SlicerExpectation]
    navigators: list[NavigatorExpectation]


def add_contract_flags(parser: argparse.ArgumentParser) -> None:
    parser.epilog = ("Slicer defaults: a report pairs with the *.odcs.yaml naming its logicalId, in fab-tests/pbir/ "
                     "or under --artifact-dir; a deployed report (--workspace) pairs by display name through the "
                     "local report. Build one with `fab-test pbir contract init TARGET`, check it with "
                     "`fab-test pbir contract lint TARGET`.")
    add_tests_dir_flag(parser)
    parser.add_argument("--contract", default=None, metavar="FILE", help=CONTRACT_FILE_HELP)
    parser.add_argument("--as-of", default=None, dest="as_of", metavar="YYYY-MM-DD",
                        type=datetime.date.fromisoformat,
                        help=AS_OF_HELP)


def prepare_contracts(args: argparse.Namespace) -> int | None:
    """Read and resolve every contract the run will use, or return exit code 2."""
    args.slicer_contracts, args.explicit_contract = {}, None
    explaining = args.analyzer == "explain" and getattr(args, "analyzer_name", None) == "pbir"
    if args.analyzer not in _ANALYZERS and not explaining:
        return None
    as_of = getattr(args, "as_of", None) or today()
    args.contracts_by_name, args.contracts_applied = {}, set()
    try:
        if getattr(args, "contract", None):
            args.explicit_contract = _resolve(Path(args.contract), as_of)
        for path in _contract_files(args):
            _pair(args.slicer_contracts, _resolve(path, as_of))
        args.contracts_by_name = _by_display_name(args)
    except (ContractError, CalendarError) as exc:
        print(f"  ✗ fab-test: {exc}", file=sys.stderr)
        if getattr(args, "artifact", None):  # a broken contract for another report still stops the run
            print(f"    every *{CONTRACT_SUFFIX} under --artifact-dir and fab-tests/ is read before any report runs, "
                  "including ones for reports --artifact doesn't select; fix it, or narrow --artifact-dir",
                  file=sys.stderr)
        return 2
    return None


def _pair(paired: dict[str, ResolvedContract], contract: ResolvedContract) -> None:
    other = paired.get(contract.report_logical_id)
    if other:
        raise ContractError(f"{other.path} and {contract.path} both pair with report {contract.report_logical_id}")
    paired[contract.report_logical_id] = contract


def _excluded(args: argparse.Namespace) -> list[Path]:
    return [Path(args.output_dir)] if getattr(args, "output_dir", None) else []


def _contract_files(args: argparse.Namespace) -> list[Path]:
    return contract_files(search_roots(args), _excluded(args))


def _by_display_name(args: argparse.Namespace) -> dict[str, dict[str, list[Path]]]:
    """{display name, folded for case: {local logicalId: its report folders}}, for names a contract pairs with.

    Every local report of the name is kept, with or without a contract, so a deployed report whose name two
    local reports share is never given one of their contracts by guess. Exports under --output-dir are not
    local reports, so they are never read here.
    """
    if not args.slicer_contracts:
        return {}
    named: dict[str, dict[str, list[Path]]] = {}
    reports = {platform.parent.resolve() for root in search_roots(args)
               for platform in find_files_by_suffix(root, ".platform", excluded_paths=_excluded(args))
               if platform.parent.name.endswith(".Report")}
    for report in sorted(reports):
        logical_id = report_logical_id(report)
        if logical_id:
            named.setdefault(report_display_name(report).casefold(), {}).setdefault(logical_id, []).append(report)
    return {name: ids for name, ids in named.items() if any(i in args.slicer_contracts for i in ids)}


def contract_files(roots: Path | list[Path], excluded: list[Path] | None = None) -> list[Path]:
    """Every contract the run reads, under --artifact-dir and fab-tests/; `contract lint` finds them the same way."""
    roots = [roots] if isinstance(roots, Path) else roots
    found = {p.resolve() for root in roots
             for p in find_files_by_suffix(root, CONTRACT_SUFFIX, excluded_paths=excluded or [])}
    return sorted(p for p in found if _has_slicer_rules(p))


def _has_slicer_rules(path: Path) -> bool:
    """True for a contract fab-test should read: one carrying an engine: fab-test rule."""
    try:
        text = path.read_text(encoding="utf-8")
        document = yaml.safe_load(text)
    except (OSError, UnicodeDecodeError):
        return True  # let load_contract report it
    except yaml.YAMLError:
        if ENGINE in text:
            return True  # ours, so a broken one is an error load_contract reports
        print(f"  ⚠ fab-test: skipped {path}: not valid YAML, and no {ENGINE} rules in it", file=sys.stderr)
        return False
    if not isinstance(document, dict):
        return False
    properties = document.get("customProperties")
    if isinstance(properties, list) and any(isinstance(p, dict) and p.get("property") == NAVIGATORS_PROPERTY
                                            for p in properties):
        return True
    tables = document.get("schema")
    return any(
        isinstance(rule, dict) and str(rule.get("engine", "")).lower() == ENGINE
        for table in tables or [] if isinstance(table, dict)
        for column in table.get("properties") or [] if isinstance(column, dict)
        for rule in column.get("quality") or []
    )


def _resolve(path: Path, as_of: datetime.date) -> ResolvedContract:
    contract = load_contract(path)
    return ResolvedContract(path, contract.report_logical_id, as_of, resolve_contract(contract, as_of),
                            contract.navigators)


def _platform(report: Path) -> dict[str, Any]:
    try:
        document = json.loads((report / ".platform").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return document if isinstance(document, dict) else {}


def report_logical_id(report: Path) -> str | None:
    """The report's logicalId, or None when it has none or only the zeroed one an export carries."""
    try:
        logical_id = _platform(report)["config"]["logicalId"]
    except (KeyError, TypeError):
        return None
    if not isinstance(logical_id, str) or logical_id in ("", UNASSIGNED_LOGICAL_ID):
        return None
    return logical_id


def is_service_export(report: Path) -> bool:
    """True for a report exported from the service: its `.platform` carries the zeroed logicalId."""
    config = _platform(report).get("config")
    return isinstance(config, dict) and config.get("logicalId") == UNASSIGNED_LOGICAL_ID


def report_display_name(report: Path) -> str:
    """`.platform`'s displayName, else the folder's name without `.Report`."""
    metadata = _platform(report).get("metadata")
    name = metadata.get("displayName") if isinstance(metadata, dict) else None
    return name if isinstance(name, str) and name else report.name.removesuffix(".Report")


def contract_for(report: Path, args: argparse.Namespace) -> tuple[ResolvedContract | None, str]:
    """(the contract ``report`` pairs with, or None; why one exists for it but can't apply, or "")."""
    explicit = getattr(args, "explicit_contract", None)
    if explicit is not None:
        return explicit, ""
    logical_id = report_logical_id(report)
    if logical_id:
        return getattr(args, "slicer_contracts", {}).get(logical_id), ""
    name = report_display_name(report)
    local = getattr(args, "contracts_by_name", {}).get(name.casefold(), {})
    if len(local) > 1:
        folders = ", ".join(str(folder) for folders in local.values() for folder in folders)
        return None, (f"{len(local)} local reports are named '{name}' ({folders}), so this deployed report, "
                      "which pairs by display name, can't be told apart; give them different display names, or "
                      f"test this one alone with WORKSPACE.Workspace/{name} and --contract FILE")
    logical_id = next(iter(local), None)
    return getattr(args, "slicer_contracts", {}).get(logical_id) if logical_id else None, ""


def unused_contract_notices(args: argparse.Namespace) -> list[str]:
    """One line per contract no report in this run paired with, for a run over every report.

    A run narrowed to one report (`--artifact`, a target, `--contract`) leaves the rest unused on purpose.
    """
    if any(getattr(args, flag, None) for flag in ("artifact", "resolved_target", "explicit_contract")):
        return []
    applied = getattr(args, "contracts_applied", set())
    return [f"  ⚠ fab-test pbir: slicer contract {c.path} paired with no report in this run: no report tested "
            f"has logicalId {c.report_logical_id} (fabTestReport), nor, against the workspace, the display name of "
            "the local report that has it; check fabTestReport, or that the report is deployed"
            for c in getattr(args, "slicer_contracts", {}).values() if c.path not in applied]


def apply_slicer_contract(report: Path, args: argparse.Namespace, output_dir: Path,
                          rules_path: Path) -> tuple[Path, Path | None, str]:
    """(rules file, contract summary file, why a contract couldn't apply) for ``report``.

    The rules file is unchanged and the summary None when no contract pairs with it.
    """
    contract, unapplied = contract_for(report, args)
    if contract is None:
        return rules_path, None, unapplied
    getattr(args, "contracts_applied", set()).add(contract.path)
    folder = output_dir / "pbir" / results_stem(report)
    folder.mkdir(parents=True, exist_ok=True)
    ruleset = json.loads(rules_path.read_text(encoding="utf-8-sig"))
    bookmarks = read_bookmarks(report) if contract.navigators else {}
    rules = [*compile_rules(contract.expectations, tuple(n.page for n in contract.navigators)),
             *compile_navigator_rules(contract.navigators, bookmarks)]
    ruleset = {**ruleset, "rules": [*ruleset.get("rules", []), *rules]}
    resolved = folder / "_resolved-rules.json"
    resolved.write_text(json.dumps(ruleset, indent=2), encoding="utf-8")
    summary = folder / "_contract.json"
    summary.write_text(json.dumps(_summary(contract, bookmarks), indent=2, default=str), encoding="utf-8")
    return resolved, summary, ""


def _summary(contract: ResolvedContract, bookmarks: dict[str, str]) -> dict[str, Any]:
    return {
        "file": str(contract.path),
        "as_of": contract.as_of.isoformat(),
        "report_logical_id": contract.report_logical_id,
        "rules": [{"id": e.rule_id, "page": e.page, "field": f"'{e.table}'[{e.column}]", "check": e.check,
                   "expected": e.expected, "severity": e.severity} for e in contract.expectations],
        "navigators": [{"id": n.rule_id, "page": n.page, "expected": n.selected, "severity": n.severity,
                        "bookmarks": sorted(k for k, v in bookmarks.items() if v == n.selected)}
                       for n in contract.navigators],
    }


"""Find the deployed SQL databases a sqldb-test run tests (sqldb-t-test epic, Resolve Targets).

A database is always tested where it is deployed. Local ``.SQLDatabase``
folders only name the denominator (repository mode): each pairs with its
deployed database by display name, since an exported item carries no stable
identity. ``--workspace`` alone tests every deployed SQL database instead.
A database that can't be paired or looked up is kept, with the reason, so
the run reports it rather than silently testing fewer.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from azure.core.exceptions import AzureError

from ._clouds import fabric_api_root, run_cloud
from ._credentials import AzureCliSignInError, IncompleteServicePrincipalError, azure_cli_token, data_agent_auth
from ._fabric_get import FabricGetError, get_json
from ._mode import ModeError, ResolvedMode, resolve_service_only_mode
from ._results_stem import register_stems
from ._scan import find_artifact_dirs
from ._service_export import ENUMERATION_LIMIT, ServiceExportError, build_service_client
from ._sqldb_settings import SettingsError, apply_settings
from .fab_test_registry import discover_artifacts
from .playwright_validation.fabric_service_client import FabricServiceClientError
from .playwright_validation.resolver import ServiceResolutionError, list_inventory, resolve_workspace_id

__all__ = ["Database", "ModeError", "discover_sqldb_databases", "resolve_sqldb_mode"]

ITEM_TYPE = "SQLDatabase"
_LOOKUP_BUDGET_SECONDS = 60.0
_LISTED_CANDIDATES = 10
_GUID = re.compile(r"^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$")
_UNSAFE = re.compile(r"[^\w.\- ]")


@dataclass(frozen=True)
class Database:
    """One database to test, or why it can't be: ``problem`` becomes that database's error finding."""

    name: str
    item_id: str = ""
    server: str = ""
    database: str = ""
    problem: str = ""
    workspace: str = ""


def resolve_sqldb_mode(args: argparse.Namespace) -> ResolvedMode:
    """sqldb-test always runs against the workspace; local folders only name what to test."""
    return resolve_service_only_mode(args, "sqldb-test")


def _display_name(folder: Path) -> str:
    """The deployed name from ``.platform``, or the folder's own name when it has none."""
    try:
        name = json.loads((folder / ".platform").read_text(encoding="utf-8-sig"))["metadata"]["displayName"]
    except (OSError, UnicodeError, ValueError, KeyError, TypeError):
        name = ""
    return name if isinstance(name, str) and name.strip() else folder.name.removesuffix(f".{ITEM_TYPE}")


def _client(args: argparse.Namespace) -> Any:  # the seam tests replace
    """The Fabric client, signed in as the identity that will connect to the databases."""
    requested = getattr(args, "sqldb_test_auth", "") or ""
    if requested and data_agent_auth(requested, getattr(args, "playwright_env_file", None)) == "az":
        from .playwright_validation.fabric_service_client import FabricServiceClient

        token, _expires = azure_cli_token(run_cloud().powerbi_scope)  # what FabricServiceClient signs in for
        return FabricServiceClient.from_access_token(token, credential_source="azure-cli")
    return build_service_client(args)


def _pair(wanted: str, deployed: list[dict[str, Any]], workspace: str) -> Database:
    key = "id" if _GUID.match(wanted) else "displayName"
    hits = [item for item in deployed if str(item.get(key, "")).lower() == wanted.lower()]
    if len(hits) == 1:
        return Database(hits[0]["displayName"], hits[0]["id"])
    if hits:
        ids = ", ".join(item["id"] for item in hits)
        return Database(wanted, problem=f"{len(hits)} SQL databases are named '{wanted}' in workspace {workspace}: "
                                        f"{ids}. Pass the database's GUID as the target.")
    names = [item["displayName"] for item in deployed]
    shown = f"Closest candidates: {', '.join(names[:_LISTED_CANDIDATES])}." if names else "It has no SQL databases."
    return Database(wanted, problem=f"No SQL database named '{wanted}' in workspace {workspace}. {shown}")


def _workspace_label(client: Any, asked: str, workspace: str) -> str:
    """The workspace's display name for the report heading; its GUID when Fabric can't say."""
    if not _GUID.match(asked.strip()):
        return asked.strip()
    try:
        listed = client.list_workspaces()
    except (FabricServiceClientError, AzureError):
        return workspace
    return next((w["displayName"] for w in listed if str(w.get("id", "")).lower() == workspace.lower()
                 and w.get("displayName")), workspace)


def _connection(database: Database, workspace: str, token: str) -> Database:
    """Where to connect: ``properties.serverFqdn`` and ``databaseName`` from Fabric."""
    url = f"{fabric_api_root(run_cloud())}/v1/workspaces/{workspace}/sqlDatabases/{database.item_id}"
    try:
        data = get_json(url, token, budget=_LOOKUP_BUDGET_SECONDS)
    except FabricGetError as exc:
        return replace(database, problem=str(exc))
    properties = data.get("properties") if isinstance(data.get("properties"), dict) else {}
    for key in ("serverFqdn", "databaseName"):
        if not properties.get(key):
            return replace(database, problem=(
                f"Fabric answered without properties.{key} for SQL database '{database.name}' "
                f"(it sent: {', '.join(sorted(data)) or 'nothing'}); its API may have changed."))
    return replace(database, server=properties["serverFqdn"], database=properties["databaseName"])


def _local_twins(wanted: dict[Path, str]) -> dict[Path, str]:
    """A problem for each local folder whose display name another folder shares."""
    counts = Counter(name.lower() for name in wanted.values())
    return {path: f"{counts[name.lower()]} local folders are named '{name}': neither can be paired with a deployed "
                  "database. Rename one, or name the database's GUID as the target."
            for path, name in wanted.items() if counts[name.lower()] > 1}


def _named(path: Path, database: Database) -> Path:
    """A remote target given by GUID takes its display name, so results and the summary name the database."""
    if path.is_dir() or not _GUID.match(path.name.removesuffix(f".{ITEM_TYPE}")):
        return path
    return path.with_name(f"{_UNSAFE.sub('_', database.name)}.{ITEM_TYPE}")


def _requested(args: argparse.Namespace, root: Path, output: Path, enumerating: bool) -> dict[Path, str]:
    """Each folder to test and the deployed name or GUID it asks for; empty when enumerating."""
    target = getattr(args, "resolved_target", None)
    if enumerating:
        return {}
    if target is not None and target.scope == "workspace":
        return {root / f"{_UNSAFE.sub('_', target.name)}.{ITEM_TYPE}": target.name}
    selected = (discover_artifacts(root, f"*.{ITEM_TYPE}", target, output_dir=output) if target is not None
                else find_artifact_dirs(root, (f".{ITEM_TYPE}",), excluded_paths=[output]))
    if target is not None and not selected:
        raise ServiceExportError(f"No .{ITEM_TYPE} folder matches '{target.raw}' under {root}.", 2)
    return {path: _display_name(path) for path in selected}


def _enumerate(args: argparse.Namespace, root: Path, deployed: list[dict[str, Any]],
               workspace: str) -> dict[Path, str]:
    if len(deployed) > ENUMERATION_LIMIT and not getattr(args, "all_items", False):
        raise ServiceExportError(f"Workspace {workspace} has {len(deployed)} SQL databases; pass --all to test "
                                 "every one, or name one as the target.", 2)
    return {root / f"{_UNSAFE.sub('_', item['displayName'])}.{ITEM_TYPE}": item["id"] for item in deployed}


def _discover(args: argparse.Namespace) -> list[Path]:
    root, output = Path(args.artifact_dir), Path(args.output_dir)
    mode = args.resolved_mode if getattr(args, "analyzer", None) == "sqldb_test" else resolve_sqldb_mode(args)
    args.sqldb_test_mode = mode
    enumerating = (getattr(args, "resolved_target", None) is None and mode.source == "flag"
                   and not getattr(args, "artifact_dir_explicit", False))
    wanted = _requested(args, root, output, enumerating)
    problems = _local_twins(wanted)
    if args.dry_run and not enumerating:  # a dry run names what it would test from local facts alone
        databases = {path: Database(name, problem=problems.get(path, "")) for path, name in wanted.items()}
    else:
        client = _client(args)
        workspace = resolve_workspace_id(client, mode.workspace)
        deployed = list_inventory(client, workspace, ITEM_TYPE)
        wanted = _enumerate(args, root, deployed, workspace) if enumerating else wanted
        args.sqldb_test_listed_workspace = workspace if enumerating else ""
        databases = {path: Database(name, problem=problems[path]) if path in problems
                     else _pair(name, deployed, workspace) for path, name in wanted.items()}
        label = _workspace_label(client, str(mode.workspace), workspace)
        databases = {_named(path, db): replace(db, workspace=label) for path, db in databases.items()}
        if not args.dry_run:
            databases = {path: db if db.problem else _connection(db, workspace, client.access_token)
                         for path, db in databases.items()}
    register_stems(list(databases), root)
    args.sqldb_test_databases = databases
    return list(databases)


def discover_sqldb_databases(args: argparse.Namespace) -> list[Path]:
    """Every database the run tests, each paired and looked up; failures that stop the whole run raise."""
    try:
        apply_settings(args)
    except SettingsError as exc:
        raise ServiceExportError(str(exc), 2) from exc
    try:
        return _discover(args)
    except (IncompleteServicePrincipalError, AzureCliSignInError) as exc:
        raise ServiceExportError(str(exc), 127) from exc
    except (ServiceResolutionError, FabricServiceClientError) as exc:
        raise ServiceExportError(str(exc), 1) from exc
    except AzureError as exc:
        raise ServiceExportError(f"sqldb-test could not sign in: {exc}. Run `fab-test auth status`.", 127) from exc

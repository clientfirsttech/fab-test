"""CON-01, 02, 03, 05 and 09 over ``connectors:`` in ``rayfin.yml``.

Rayfin makes most of these checks itself, but only inside ``rayfin up``, which
needs a sign-in and a workspace. A source project lists connectors; a deployed
item maps them by name. `read_connectors` turns both into the same records, so
one set of checks serves both. What each type allows is data:
``metadata/rayfin-connectors.json``, generated from Rayfin's own catalog.
"""

from __future__ import annotations

import difflib
import json
import re
from collections.abc import Iterator
from typing import Any, NamedTuple

from ._fabric_app_config_rules import Hit, quoted
from ._fabric_app_yaml import KeyPath, RayfinYaml
from ._metadata import PACKAGED_METADATA, RAYFIN_CONNECTORS

_NAME = re.compile(r"[A-Za-z0-9_-]{1,256}")
_GUID = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
_ID = re.compile(rf"{_GUID}|\$\{{[A-Za-z_]\w*(?::?-(?:{_GUID})?)?\}}")
_VERSION = re.compile(r"[1-9][0-9]*|\$\{[A-Za-z_]\w*\}")
_WRITES = ("create", "update", "delete")
TYPE_DEPENDENT = ("CON-01", "CON-02", "CON-03", "CON-09")


class Connector(NamedTuple):
    name: Any
    type: Any
    fields: dict[str, Any]
    path: KeyPath
    deployed: bool

    @property
    def label(self) -> str:
        return f"connector {quoted(self.name)}" if self.name else "a connector with no name"


def load_connector_table() -> dict[str, Any]:
    """``{"rayfin_version": ..., "types": {type: what it allows}}``."""
    return json.loads((PACKAGED_METADATA / RAYFIN_CONNECTORS).read_text(encoding="utf-8"))


def read_connectors(config: RayfinYaml) -> tuple[list[Connector], list[Hit]]:
    """The connectors as records, and a CON-03 hit for each entry that isn't one."""
    declared = config.data.get("connectors")
    if declared is None:
        return [], []
    if isinstance(declared, list):
        entries = [(entry, None, ("connectors", index), False) for index, entry in enumerate(declared)]
    elif isinstance(declared, dict):
        entries = [(entry, name, ("connectors", name), True) for name, entry in declared.items()]
    else:
        return [], [Hit("CON-03", config.line("connectors"), "connectors isn't a list of connectors")]
    connectors, hits = [], []
    for entry, name, path, deployed in entries:
        if not isinstance(entry, dict):
            hits.append(Hit("CON-03", config.line(*path), "a connector isn't a set of fields, such as name and type"))
        elif deployed:
            connectors.append(Connector(name, entry.get("connector"), entry, path, deployed))
        else:
            connectors.append(Connector(entry.get("name"), entry.get("type"), entry, path, deployed))
    return connectors, hits


def _auth(config: RayfinYaml, connector: Connector, allows: dict[str, Any]) -> Iterator[Hit]:
    auth = connector.fields.get("auth")
    value = auth.get("type") if isinstance(auth, dict) else None
    if value not in allows["auth"]:
        state = "has no auth.type" if value is None else f"has auth.type {quoted(value)}"
        yield Hit("CON-01", config.line(*connector.path, "auth", "type"),
                  f"{connector.label} {state}; {connector.type} allows {' or '.join(allows['auth'])}")


def _operation_problem(operation: Any, seen: set[str], allowed: list[str]) -> str | None:
    if isinstance(operation, str):
        return f"lists operation {quoted(operation)} as text instead of a '- name: X' entry"
    name = operation.get("name") if isinstance(operation, dict) else None
    if not isinstance(name, str) or not name:
        return "has an operation with no name"
    if name in seen:
        return f"lists operation {quoted(name)} twice"
    seen.add(name)
    if name in allowed:
        return None
    close = difflib.get_close_matches(name, allowed, n=1)
    return f"lists operation {quoted(name)}" + (f" (did you mean {quoted(close[0])}?)" if close else "")


def _operations(config: RayfinYaml, connector: Connector, allows: dict[str, Any]) -> Iterator[Hit]:
    operations, allowed = connector.fields.get("operations"), allows["operations"]
    if operations is None:
        return
    path = (*connector.path, "operations")
    seen: set[str] = set()
    suffix = f"; {connector.type} allows {', '.join(allowed)}"
    if not isinstance(operations, list):
        yield Hit("CON-02", config.line(*path), f"{connector.label} has operations that aren't a list{suffix}")
        return
    for index, operation in enumerate(operations):
        problem = _operation_problem(operation, seen, allowed)
        if problem:
            yield Hit("CON-02", config.line(*path, index), f"{connector.label} {problem}{suffix}")


def _identity(config: RayfinYaml, connector: Connector) -> Iterator[Hit]:
    if connector.name in (None, ""):
        yield Hit("CON-03", config.line(*connector.path), "a connector has no name")
    elif not isinstance(connector.name, str) or not _NAME.fullmatch(connector.name):
        yield Hit("CON-03", config.line(*connector.path, "name"),
                  f"{connector.label}: use only letters, digits, hyphens and underscores in the name")
    if not isinstance(connector.type, str) or not connector.type:
        yield Hit("CON-03", config.line(*connector.path), f"{connector.label} has no type")


def _version_problem(value: Any, deployed: bool) -> str | None:
    if value in (None, ""):
        return "has no version"
    if deployed and isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return None
    if not isinstance(value, str):
        return f'has version {quoted(value)} without quotes; write version: "1"'
    return None if _VERSION.fullmatch(value) else f"has version {quoted(value)}, which isn't a whole number"


def _required_fields(config: RayfinYaml, connector: Connector, allows: dict[str, Any]) -> Iterator[Hit]:
    settings = connector.fields.get("config")
    for key in allows["required_config"]:
        value = settings.get(key) if isinstance(settings, dict) else None
        line = config.line(*connector.path, "config", key)
        if value in (None, ""):
            yield Hit("CON-03", line, f"{connector.label} has no config.{key}, which {connector.type} needs")
        elif not isinstance(value, str) or not _ID.fullmatch(value):
            yield Hit("CON-03", line, f"{connector.label} has config.{key} {quoted(value)}; use a GUID or ${{NAME}}")
    if allows["requires_version"]:
        problem = _version_problem(connector.fields.get("version"), connector.deployed)
        if problem:
            yield Hit("CON-03", config.line(*connector.path, "version"), f"{connector.label} {problem}")


def _writes(config: RayfinYaml, connector: Connector, allows: dict[str, Any]) -> Iterator[Hit]:
    if not set(_WRITES) & set(allows["operations"]):
        return
    operations, line = connector.fields.get("operations"), config.line(*connector.path, "operations")
    if not operations:
        yield Hit("CON-09", line, f"{connector.label} lists no operations; list only what the app needs, such as read")
        return
    listed = operations if isinstance(operations, list) else []
    names = [op.get("name") if isinstance(op, dict) else op for op in listed]
    granted = [name for name in _WRITES if name in names]
    if granted:
        yield Hit("CON-09", line, f"{connector.label} can {', '.join(granted)} rows in {connector.type}; "
                                  "remove what the app doesn't need")


def _duplicates(config: RayfinYaml, connectors: list[Connector]) -> Iterator[Hit]:
    first: dict[str, tuple[str, int]] = {}
    for connector in (c for c in connectors if isinstance(c.name, str) and c.name):
        line = config.line(*connector.path)
        name, first_line = first.setdefault(connector.name.lower(), (connector.name, line))
        if first_line != line:
            yield Hit("CON-05", line, f"{connector.label} has the same name as {quoted(name)} on line {first_line}; "
                                      "names ignore case, so rename one")
    for path, first_line, line in config.duplicates:
        if is_connector_name(path):
            yield Hit("CON-05", line, f"connector {quoted(path[1])} is also declared on line {first_line}; rename one")


def is_connector_name(path: KeyPath) -> bool:
    """Whether ``path`` is a connector's key in a deployed item's ``connectors`` map."""
    return len(path) == 2 and path[0] == "connectors"


def connector_hits(config: RayfinYaml, table: dict[str, Any]) -> tuple[list[Hit], list[Connector], int]:
    """``(hits, connectors of a type the table doesn't know, number of connectors declared)``."""
    connectors, hits = read_connectors(config)
    declared = len(connectors) + len(hits)
    unknown = []
    for connector in connectors:
        hits += _identity(config, connector)
        if not isinstance(connector.type, str) or not connector.type:
            continue
        allows = table["types"].get(connector.type)
        if allows is None:
            unknown.append(connector)
            continue
        for check in (_auth, _operations, _required_fields, _writes):
            hits += check(config, connector, allows)
    hits += _duplicates(config, connectors)
    return sorted(hits, key=lambda hit: (hit.rule, hit.line)), unknown, declared

"""CON-04, CON-07 and CON-08: whether the code matches the connectors ``rayfin.yml`` declares.

Each fails after a clean deployment: a connector the client isn't wired to,
or a connection name nobody declared, leaves a page with no data; an itemId
copied into code goes stale when the model moves. The pinned Node helper
reports the facts (the wiring's keys, GUID literals, connection names) and
this module judges them against the declared connectors. CON-04 reads
Rayfin's ``@generated`` wiring, since that's the file under test; CON-07
skips generated files, which Rayfin writes, not the app.
"""

from __future__ import annotations

import difflib
import re
from pathlib import Path
from typing import Any, NamedTuple

from ._fabric_app_budgets import SOURCE_SUFFIXES, Measure, generated, source_files
from ._fabric_app_config_rules import Hit, quoted
from ._fabric_app_connectors import Connector
from ._fabric_app_helper import HelperUnavailableError
from ._fabric_app_yaml import RayfinYaml

SOURCE_CON_RULES = ("CON-04", "CON-07", "CON-08")
_WIRING = ("AppConnectorsSchema", "connectorConfigs", "connectorRuntimes")
_GUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_ALIAS = "@/"  # Rayfin's templates map @/ to the package's src/


class ConnectorSource(NamedTuple):
    hits: list[Hit]
    skipped: dict[str, str]
    unapplied: str  # why these rules couldn't run here, or ""


class _Fact(NamedTuple):
    file: str
    path: Path
    fact: dict[str, Any]


def _named(connectors: list[Connector]) -> list[Connector]:
    return [c for c in connectors if isinstance(c.name, str) and c.name]


# --------------------------------------------------------------------------- #
# CON-04
# --------------------------------------------------------------------------- #


def _wiring(facts: list[_Fact]) -> tuple[dict[str, tuple[set[str], list[str]]], str]:
    """``{name: (keys, files that define it)}``, and the first file whose wiring can't be read, or ""."""
    wiring: dict[str, tuple[set[str], list[str]]] = {}
    for item in (f for f in facts if f.fact["kind"] == "wiring"):
        if not item.fact["resolved"]:
            return {}, f"{item.file}:{item.fact['line']}"
        keys, files = wiring.setdefault(item.fact["name"], (set(), []))
        keys.update(item.fact["keys"])
        files.append(item.file)
    return wiring, ""


def _wired(config: RayfinYaml, root: Path, connectors: list[Connector], facts: list[_Fact],
           table: dict[str, Any]) -> tuple[list[Hit], dict[str, str]]:
    hits = [Hit("CON-04", config.line(*connector.path),
                f"{connector.label} has no rayfin/connectors/{connector.name}/schema.ts, so the client has no type for "
                "it; run `rayfin connector add` for it again")
            for connector in _named(connectors)
            if not (root / "rayfin" / "connectors" / connector.name / "schema.ts").is_file()]
    if not _named(connectors):
        return hits, {}  # no connector needs a key, whatever the wiring holds
    if any("connectors/" in f.fact["pattern"] for f in facts if f.fact["kind"] == "glob"):
        return hits, {}  # names are found when the app is built
    wiring, unreadable = _wiring(facts)
    if unreadable:
        return hits, {"CON-04": f"fab-test couldn't read the connector wiring at {unreadable}; check it by hand"}
    for connector in _named(connectors):
        needs_runtime = table["types"].get(connector.type, {}).get("needs_runtime", False)
        for name in _WIRING[:2] + ((_WIRING[2],) if needs_runtime else ()):
            keys, files = wiring.get(name, (set(), []))
            if connector.name in keys:
                continue
            where = f"{name} ({', '.join(files)})" if files else f"{name}, which no source file defines"
            symptom = ", so its queries never return data" if name == "connectorRuntimes" else ""
            hits.append(Hit("CON-04", config.line(*connector.path),
                            f"{connector.label} has no key in {where}{symptom}; run `rayfin connector add` for it "
                            "again, or add the key by hand"))
    return hits, {}


# --------------------------------------------------------------------------- #
# CON-07
# --------------------------------------------------------------------------- #


def _repeated_ids(connectors: list[Connector], facts: list[_Fact]) -> list[Hit]:
    owners: dict[str, Connector] = {}
    for connector in _named(connectors):
        config = connector.fields.get("config")
        item_id = config.get("itemId") if isinstance(config, dict) else None
        if isinstance(item_id, str) and _GUID.match(item_id.strip()):
            owners.setdefault(item_id.strip().lower(), connector)
    hits = []
    for item in (f for f in facts if f.fact["kind"] == "guid" and f.fact["property"] != "semanticModelId"):
        owner = owners.get(item.fact["value"])
        if owner is not None:
            hits.append(Hit("CON-07", item.fact["line"],
                            f"repeats the itemId of {owner.label} from rayfin.yml, so the two drift apart when the "
                            "item moves; query it through the connector by name instead", item.file))
    return hits


# --------------------------------------------------------------------------- #
# CON-08
# --------------------------------------------------------------------------- #


def _package_root(path: Path, root: Path) -> Path:
    for folder in path.parents:
        if (folder / "package.json").is_file() or folder == root:
            return folder
    return root


def _module_file(path: Path, root: Path, module: str) -> Path | None:
    """The project file an import specifier names: relative, or Rayfin's ``@/`` alias for the package's ``src/``."""
    if module.startswith("."):
        base = path.parent / module
    elif module.startswith(_ALIAS):
        base = _package_root(path, root) / "src" / module[len(_ALIAS):]
    else:
        return None
    candidates = [base, *(base.with_name(base.name + suffix) for suffix in sorted(SOURCE_SUFFIXES)),
                  *(base / f"index{suffix}" for suffix in sorted(SOURCE_SUFFIXES))]
    return next((candidate.resolve() for candidate in candidates if candidate.is_file()), None)


def _connection_name(item: _Fact, root: Path, exports: dict[Path, dict[str, str]]) -> str | None:
    """The name a connection fact queries, or None when the code doesn't fix it (a prop, a call, a package)."""
    if "value" in item.fact:
        return item.fact["value"]
    imported = item.fact.get("import")
    if not imported:
        return None
    source = _module_file(item.path, root, imported["module"])
    return exports.get(source, {}).get(imported["name"]) if source else None


def _unknown_connections(root: Path, connectors: list[Connector], facts: list[_Fact]) -> list[Hit]:
    declared = [c.name for c in _named(connectors)]
    lowered = {name.lower() for name in declared}
    exports: dict[Path, dict[str, str]] = {}
    for item in (f for f in facts if f.fact["kind"] == "const-export"):
        exports.setdefault(item.path.resolve(), {})[item.fact["name"]] = item.fact["value"]
    hits = []
    for item in (f for f in facts if f.fact["kind"] == "connection"):
        name = _connection_name(item, root, exports)
        if name is None or name.lower() in lowered:
            continue
        close = difflib.get_close_matches(name, declared, n=1)
        hint = (f" (did you mean {quoted(close[0])}?)" if close
                else "; it declares no connectors" if not declared else "")
        hits.append(Hit("CON-08", item.fact["line"],
                        f"queries connection {quoted(name)}, which rayfin.yml doesn't declare{hint}, so the query "
                        "never returns data", item.file))
    return hits


def connector_source_hits(root: Path, config: RayfinYaml, connectors: list[Connector], table: dict[str, Any],
                          measure: Measure) -> ConnectorSource:
    """CON-04, 07 and 08 for the project at ``root``; ``measure`` is the Node helper, shared with BUD-03 and AUTH."""
    files = source_files(root)
    if not files:
        hits = [] if not _named(connectors) else _wired(config, root, connectors, [], table)[0]
        return ConnectorSource(hits, {}, "")
    try:
        measured = measure(list(files))
    except HelperUnavailableError as exc:
        return ConnectorSource([], dict.fromkeys(SOURCE_CON_RULES, str(exc)), str(exc))
    facts = [_Fact(path.relative_to(root).as_posix(), path, fact)
             for path, result in sorted(measured.items()) for fact in result.get("facts", [])]
    own = [f for f in facts if not generated(files[f.path])]
    wired, skipped = _wired(config, root, connectors, facts, table)
    return ConnectorSource([*wired, *_repeated_ids(connectors, own), *_unknown_connections(root, connectors, facts)],
                           skipped, "")

"""AUTH-01 to AUTH-06: how the app signs users in and reaches Rayfin, from its own source.

The pinned Node helper parses each file with the TypeScript compiler and
reports facts (an import, a call and where it sits, an ``import.meta.env``
read); this module decides which of them break a rule. Names in comments
and strings are never facts. The files are BUD-03's: the app's own JS and
TS, never tests, ``.d.ts`` or ``@generated`` code.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, NamedTuple

from ._fabric_app_budgets import Measure, generated, parse_notices, source_files
from ._fabric_app_config_rules import Hit
from ._fabric_app_helper import HelperUnavailableError

AUTH_RULES = ("AUTH-01", "AUTH-02", "AUTH-03", "AUTH-04", "AUTH-05", "AUTH-06")
_VITE_CONFIG = re.compile(r"^vite\.config\.[cm]?[jt]s$")
_JSX = (".tsx", ".jsx")
_FUNCTIONS_SDK = "@microsoft/fabric-user-data-functions"
# Rayfin's replacement for each superseded API; getToken and getSecret only matter in a functions package.
_REPLACEMENTS = {"onAuthStateChange": "client.auth.onSessionChange()", "findByPk": "findById()",
                 "getToken": "ctx.Tokens", "getSecret": "ctx.Secrets"}
_FUNCTIONS_ONLY = frozenset({"getToken", "getSecret"})
_WHERE = {"top-level": "at module top level", "effect": "inside a useEffect", "render": "in a component's render body"}


class Auth(NamedTuple):
    hits: list[Hit]
    skipped: dict[str, str]
    notices: list[str]  # files the helper couldn't parse
    unapplied: str  # why the AUTH rules couldn't run here, or ""


class _Fact(NamedTuple):
    file: str
    path: Path
    fact: dict[str, Any]


def _local_dev(facts: list[_Fact]) -> list[Hit]:
    hits = []
    for item in (f for f in facts if f.fact["kind"] == "local-dev"):
        fact, module = item.fact, item.fact["module"]
        if _VITE_CONFIG.match(item.path.name) or fact["how"] == "type" or fact["dev_guarded"]:
            continue
        if module.endswith("/vite"):
            message = f"imports {module}, Vite's dev-server plugin, outside vite.config: import it only there"
        else:
            message = (f"imports {module} outside an `if (import.meta.env.DEV)` branch, so local sign-in code ships "
                       "in the production build; import it with `await import(…)` inside that branch")
        hits.append(Hit("AUTH-01", fact["line"], message, item.file))
    return hits


def _gate(files: dict[Path, str], facts: list[_Fact]) -> tuple[list[Hit], dict[str, str]]:
    if not any(path.suffix in _JSX for path in files):
        return [], {"AUTH-02": "the app has no .tsx or .jsx files, so it has no component to wrap in AuthGate"}
    imports = [f for f in facts if f.fact["kind"] == "auth-import"]
    if not imports or any(f.fact["kind"] == "gate" for f in facts):
        return [], {}
    first = imports[0]
    return [Hit("AUTH-02", first.fact["line"],
                f"imports {first.fact['module']}, but no component renders <AuthGate> (or another …Gate or …Guard): "
                "wrap the routes that need a signed-in user in it. A gate built from a hook "
                "(`if (!isAuthenticated) return …`) isn't recognised; disable AUTH-02 if the app uses one",
                first.file)], {}


def _sign_in(facts: list[_Fact]) -> list[Hit]:
    return [Hit("AUTH-03", f.fact["line"],
                f"calls ensureSignedInWithFabric() {_WHERE[f.fact['where']]}: it opens a sign-in pop-up, which "
                "browsers block unless a click starts it; call it from a button's onClick handler, and use "
                "initEmbeddedAuth() on page load", f.file)
            for f in facts if f.fact["kind"] == "sign-in" and f.fact["where"] in _WHERE]


def _in_functions_package(root: Path, path: Path) -> bool:
    """The nearest package.json depends on Fabric's user data functions SDK."""
    for folder in path.parents:
        manifest = folder / "package.json"
        if manifest.is_file():
            try:
                package = json.loads(manifest.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return False
            sections = [package.get(key) for key in ("dependencies", "devDependencies", "peerDependencies")]
            return any(isinstance(deps, dict) and _FUNCTIONS_SDK in deps for deps in sections)
        if folder == root:
            break
    return False


def _superseded(root: Path, facts: list[_Fact]) -> list[Hit]:
    hits = []
    for item in (f for f in facts if f.fact["kind"] == "call"):
        name = item.fact["name"]
        if name in _FUNCTIONS_ONLY and not _in_functions_package(root, item.path):
            continue
        hits.append(Hit("AUTH-04", item.fact["line"],
                        f"calls {name}(), which Rayfin superseded: use {_REPLACEMENTS[name]}", item.file))
    return hits


def _settings(facts: list[_Fact]) -> list[Hit]:
    """One finding per file, at its first raw read, naming every variable it reads."""
    by_file: dict[str, list[dict[str, Any]]] = {}
    for item in facts:
        if item.fact["kind"] == "env" and not item.fact["in_resolve"]:
            by_file.setdefault(item.file, []).append(item.fact)
    return [Hit("AUTH-05", reads[0]["line"],
                f"reads {', '.join(dict.fromkeys(r['name'] for r in reads))} from import.meta.env outside "
                "resolveRayfinConfig(): Vite fixes each value when the app is built, so it's wrong once the app is "
                "promoted to another workspace; pass them to resolveRayfinConfig()", file)
            for file, reads in by_file.items()]


def _graphql(facts: list[_Fact]) -> list[Hit]:
    return [Hit("AUTH-06", f.fact["line"], "calls fetch() on a /graphql URL: query data through the Rayfin client, "
                                           "which sends the user's session and the app's settings", f.file)
            for f in facts if f.fact["kind"] == "graphql-fetch"]


def auth_hits(root: Path, measure: Measure) -> Auth:
    """The AUTH findings for the project at ``root``; ``measure`` is the Node helper (shared with BUD-03)."""
    files = source_files(root)
    if not files:
        return Auth([], {}, [], "")
    try:
        measured = measure(list(files))
    except HelperUnavailableError as exc:
        return Auth([], dict.fromkeys(AUTH_RULES, str(exc)), [], str(exc))
    own = {path: text for path, text in files.items() if not generated(text)}
    facts = [_Fact(path.relative_to(root).as_posix(), path, fact)
             for path, result in sorted(measured.items()) if path in own for fact in result.get("facts", [])]
    gate, skipped = _gate(own, facts)
    hits = [*_local_dev(facts), *gate, *_sign_in(facts), *_superseded(root, facts), *_settings(facts),
            *_graphql(facts)]
    return Auth(hits, skipped, parse_notices(root, measured), "")

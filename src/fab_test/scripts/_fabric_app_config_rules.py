"""CFG-01 to CFG-08 over ``rayfin.yml`` (Fabric App Static Analysis epic).

Each check yields hits for the catalog to turn into findings. ``deployed`` says
the file is the service's copy (a ``*.AppBackend`` item), whose static hosting
key differs from the source project's. A message never holds a secret's value.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any, NamedTuple
from urllib.parse import urlsplit

from ._fabric_app_yaml import KeyPath, RayfinYaml

_DIALECTS = ("mssql", "postgresql")
_LOOPBACK = {"localhost", "127.0.0.1", "::1"}
_SECRET_WORDS = {"password", "passwd", "pwd", "secret", "token", "key", "apikey"}
_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
# A default (${VAR:-value}) would put the secret in the file, so only an empty one is a reference.
_SECRET_REFERENCE = re.compile(r"\$\{[A-Za-z_]\w*(:?-)?\}")


class Hit(NamedTuple):
    rule: str
    line: int
    message: str
    file: str = ""  # relative to the project, with forward slashes; "" is rayfin.yml


def quoted(value: Any) -> str:
    """A config value as repr, cut short; repr escapes control characters. A container is only named."""
    if isinstance(value, (dict, list)):
        return "a list" if isinstance(value, list) else "a mapping"
    text = repr(value)
    return text if len(text) <= 60 else text[:57] + "..."


def _auth(config: RayfinYaml) -> Iterator[Hit]:
    if config.get("services", "auth", "password", "enabled") is True:
        yield Hit("CFG-01", config.line("services", "auth", "password", "enabled"),
                  "password sign-in is on, but it works only against a local backend; "
                  "set services.auth.password.enabled to false")
    auth_on = config.get("services", "auth", "enabled") is True
    if auth_on and config.get("services", "auth", "fabric", "enabled") is not True:
        yield Hit("CFG-02", config.line("services", "auth", "fabric", "enabled"),
                  "auth is on without Fabric sign-in, which a deployed app needs; "
                  "set services.auth.fabric.enabled to true")


def _hosting(config: RayfinYaml, deployed: bool) -> Iterator[Hit]:
    if config.get("services", "staticHosting", "enabled") is not True:
        return
    key = "anonymousAccess" if deployed else "assetAccess"
    value = config.get("services", "staticHosting", key)
    if (value is False) if deployed else (value == "protected"):
        return
    if deployed:
        state = "public" if value is True else "not set"
        fix = "set assetAccess: protected in the source project and run rayfin up"
    else:
        state = "not set" if value is None else quoted(value)
        fix = "set services.staticHosting.assetAccess to protected"
    yield Hit("CFG-03", config.line("services", "staticHosting", key),
              f"access to the app's static files is {state}; {fix}. Data APIs keep their own permissions either way")


def _uri_problem(uri: Any) -> str | None:
    if not isinstance(uri, str):
        return "isn't text"
    if "*" in uri:
        return "has a wildcard, so a sign-in could be sent to another site"
    try:
        parts = urlsplit(uri)
        host = parts.hostname
    except ValueError:
        return "isn't a valid URI"
    if parts.scheme.lower() == "http" and host not in _LOOPBACK:
        return "uses http, which is allowed only for localhost, 127.0.0.1 and [::1]"
    return None


def _redirects(config: RayfinYaml) -> Iterator[Hit]:
    path = ("services", "auth", "allowedRedirectUris")
    uris = config.get(*path)
    if uris is None:
        return
    for index, uri in enumerate(uris if isinstance(uris, list) else [uris]):
        problem = _uri_problem(uri)
        if problem:
            yield Hit("CFG-04", config.line(*path, index), f"redirect URI {quoted(uri)} {problem}; list the exact URI")


def _is_secret_name(key: str) -> bool:
    words = [word.lower() for word in _WORD.findall(key)]
    return bool(words) and words[-1] in _SECRET_WORDS and not {"public", "publishable"} & set(words)


def _is_literal(value: Any) -> bool:
    """A value that puts the secret itself in the file; a flag, an empty value or ``${NAME}`` doesn't."""
    if value in (None, "") or isinstance(value, bool):
        return False
    return not _SECRET_REFERENCE.fullmatch(str(value))


def _secrets(config: RayfinYaml) -> Iterator[Hit]:
    """Each container is read once: YAML aliases can make one reachable by billions of paths."""
    seen: set[int] = set()
    waiting: list[tuple[KeyPath, Any]] = [((), config.data)]
    while waiting:
        path, value = waiting.pop()
        if id(value) in seen:
            continue
        seen.add(id(value))
        for key, child in value.items() if isinstance(value, dict) else enumerate(value):
            here = (*path, key)
            if isinstance(child, (dict, list)):
                waiting.append((here, child))
            elif isinstance(key, str) and _is_secret_name(key) and _is_literal(child):
                yield Hit("CFG-05", config.line(*here),
                          f"{'.'.join(map(str, here))} holds a literal value; write it as ${{NAME}} with "
                          "no default, put the value in rayfin/.env.secrets, and replace the exposed one")


def _services(config: RayfinYaml) -> Iterator[Hit]:
    for name in ("auth", "data"):
        if not isinstance(config.get("services", name), dict):
            yield Hit("CFG-06", config.line("services"),
                      f"services.{name} isn't declared; add it with enabled: true or false")
    dialect = config.get("services", "data", "dialect")
    if config.get("services", "data", "enabled") is True and dialect not in _DIALECTS:
        yield Hit("CFG-06", config.line("services", "data", "dialect"),
                  f"data is on with dialect {quoted(dialect)}; use {' or '.join(_DIALECTS)}")
    auth_type = config.get("services", "functions", "auth", "type")
    if config.get("services", "functions", "enabled") is True and auth_type != "application":
        yield Hit("CFG-07", config.line("services", "functions", "auth", "type"),
                  f"functions are on with auth.type {quoted(auth_type)}; "
                  "set services.functions.auth.type to application")


def _deprecated(config: RayfinYaml) -> Iterator[Hit]:
    for path in (("services", "connectors", "enabled"), ("frontend",), ("publishable_key",)):
        if path in config.lines:
            yield Hit("CFG-08", config.line(*path), f"{'.'.join(path)} is deprecated; remove it")


def config_hits(config: RayfinYaml, *, deployed: bool) -> list[Hit]:
    """Every CFG hit in ``config``, in rule order."""
    hits = [*_auth(config), *_hosting(config, deployed), *_redirects(config), *_secrets(config),
            *_services(config), *_deprecated(config)]
    return sorted(hits, key=lambda hit: (hit.rule, hit.line))

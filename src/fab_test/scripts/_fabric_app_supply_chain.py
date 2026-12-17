"""DEP-01 to DEP-07: the app's dependencies, from package.json and the lockfile (decision 8).

npm's ``package-lock.json`` (v2 and v3) gets every rule. ``pnpm-lock.yaml``
gets DEP-01, 02 and 05; any other lockfile, DEP-01 and 05. A rule fab-test
can't apply to a lockfile is a ``skip`` row plus one ``info`` finding,
since the gap is fab-test's, not the app's (decision 12).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import urlsplit

import yaml

from ._fabric_app_config_rules import Hit, quoted
from ._fabric_app_package_rules import PackageFile, Packages
from ._npm_semver import NpmRangeError, parse_range

_SECTIONS = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies")
_PINNED_SECTIONS = _SECTIONS[:3]  # a peer range names what the app works with, so "*" is fine there
_NPM_LOCKS = ("package-lock.json", "npm-shrinkwrap.json")
_OTHER_LOCKS = ("yarn.lock", "bun.lock", "bun.lockb")
_NPM_ONLY = ("DEP-03", "DEP-04", "DEP-06", "DEP-07")
_LOCK_RULES = ("DEP-02", *_NPM_ONLY)
_REMOTE = ("git:", "git+", "github:", "gitlab:", "bitbucket:", "gist:", "http:", "https:")
_EXAMPLES = 3


class Supply(NamedTuple):
    hits: list[Hit]
    skipped: dict[str, str]
    notices: list[str]  # info findings: what fab-test couldn't read


class _Lock(NamedTuple):
    name: str
    importers: dict[str, dict[str, dict[str, Any]]]  # folder ("" is the root) -> section -> name -> spec
    packages: dict[str, dict[str, Any]]  # npm's installed packages, by path; empty for pnpm
    text: str

    def line(self, key: str) -> int:
        position = self.text.find(f'"{key}"')
        return self.text.count("\n", 0, position) + 1 if position >= 0 else 1


class LockfileError(ValueError):
    """The lockfile is there but can't be read."""


def _examples(names: list[str]) -> str:
    shown = ", ".join(names[:_EXAMPLES])
    return f"{shown}, and {len(names) - _EXAMPLES} more" if len(names) > _EXAMPLES else shown


def _read_npm(path: Path) -> _Lock:
    text = path.read_text(encoding="utf-8-sig")
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise LockfileError(f"{path.name} isn't valid JSON") from exc
    if not isinstance(data, dict):
        raise LockfileError(f"{path.name} isn't a lockfile object")
    packages = data.get("packages")
    if not isinstance(packages, dict):
        raise LockfileError(f"{path.name} is lockfile v1, which fab-test doesn't read; run npm install with npm 7+")
    importers = {key: {s: v for s in _SECTIONS if isinstance(v := entry.get(s), dict)}
                 for key, entry in packages.items() if "node_modules/" not in key and isinstance(entry, dict)}
    installed = {key: entry for key, entry in packages.items() if "node_modules/" in key and isinstance(entry, dict)}
    return _Lock(path.name, importers, installed, text)


def _read_pnpm(path: Path) -> _Lock:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except yaml.YAMLError as exc:
        raise LockfileError(f"{path.name} isn't valid YAML") from exc
    if not isinstance(data, dict):
        raise LockfileError(f"{path.name} isn't a lockfile mapping")
    importers = data.get("importers") if isinstance(data.get("importers"), dict) else {".": data}
    specs: dict[str, dict[str, dict[str, Any]]] = {}
    for folder, importer in importers.items():
        if not isinstance(importer, dict):
            continue
        legacy = importer.get("specifiers") if isinstance(importer.get("specifiers"), dict) else {}
        specs["" if folder == "." else str(folder)] = {
            section: {name: dep.get("specifier") if isinstance(dep, dict) else legacy.get(name)
                      for name, dep in deps.items()}
            for section in _SECTIONS if isinstance(deps := importer.get(section), dict)
        }
    return _Lock(path.name, specs, {}, "")


def _lockfile(root: Path) -> tuple[_Lock | None, str]:
    """The lockfile and, when fab-test can't read one, why. ``(None, "")`` is no lockfile at all."""
    for name in _NPM_LOCKS:
        if (root / name).is_file():
            return _read_npm(root / name), ""
    if (root / "pnpm-lock.yaml").is_file():
        return _read_pnpm(root / "pnpm-lock.yaml"), ""
    other = next((name for name in _OTHER_LOCKS if (root / name).is_file()), "")
    return None, other


def _in_step(packages: Packages, lock: _Lock) -> list[Hit]:
    hits = []
    for file in packages.files:
        folder = file.relative.rpartition("/")[0]
        recorded = lock.importers.get(folder)
        if recorded is None:
            hits.append(Hit("DEP-02", 1, f"{lock.name} has no entry for this package; run npm install", file.relative))
            continue
        hits += _differences(file, recorded, lock.name)
    return hits


def _differences(file: PackageFile, recorded: dict[str, dict[str, Any]], lock_name: str) -> list[Hit]:
    hits = []
    for section in _SECTIONS:
        wanted = file.data.get(section) if isinstance(file.data.get(section), dict) else {}
        locked = recorded.get(section, {})
        hits += [
            Hit("DEP-02", file.line(name), f"{section}.{name} is {quoted(wanted.get(name))} in {file.relative} but "
                f"{quoted(locked.get(name))} in {lock_name}; run npm install and commit {lock_name}", file.relative)
            for name in sorted(set(wanted) | set(locked)) if wanted.get(name) != locked.get(name)
        ]
    return hits


def _spec_problem(spec: Any, root: Path, file: PackageFile) -> str | None:
    """Why a dependency spec can change what's installed without a commit here, or None."""
    if not isinstance(spec, str):
        return "isn't text"
    spec = spec.strip()
    if spec.startswith("npm:"):  # npm:name@range, the range being what matters
        alias = spec[4:]
        _name, at, inner = alias[1:].rpartition("@") if alias.startswith("@") else alias.rpartition("@")
        return _spec_problem(inner if at else "", root, file)
    if spec.startswith(("file:", "link:")):
        target = (root / file.relative).parent / spec.partition(":")[2]
        return None if target.resolve().is_relative_to(root.resolve()) else "points outside the project"
    return None if spec.startswith("workspace:") else _range_problem(spec)


def _range_problem(spec: str) -> str | None:
    if spec.startswith(_REMOTE) or "/" in spec:
        return "is fetched from git or a URL, so it can change with no commit here"
    if spec in ("", "*", "x", "X", "latest"):
        return "accepts any version"
    try:
        parse_range(spec)
    except NpmRangeError:
        return "is a dist-tag, which the registry can move to another version"
    return None


def _pinned(root: Path, packages: Packages) -> list[Hit]:
    # npm links a dependency named like one of the project's own workspaces, whatever its spec ("*" is usual).
    own = {name for file in packages.files[1:] if isinstance(name := file.data.get("name"), str)}
    return [
        Hit("DEP-05", file.line(name), f"{section}.{name} {quoted(spec)} {problem}; use a version range", file.relative)
        for file in packages.files
        for section in _PINNED_SECTIONS
        if isinstance(deps := file.data.get(section), dict)
        for name, spec in deps.items()
        if name not in own and (problem := _spec_problem(spec, root, file))
    ]


def _name(key: str) -> str:
    return key.rpartition("node_modules/")[2]


def _registries(lock: _Lock, allowed: list[str]) -> list[Hit]:
    bad: dict[str, list[str]] = {}
    for key, entry in lock.packages.items():
        resolved = entry.get("resolved")
        if entry.get("link") or entry.get("inBundle") or not isinstance(resolved, str):
            continue
        parts = urlsplit(resolved)
        if parts.scheme != "https" or parts.hostname not in allowed:
            bad.setdefault(f"{parts.scheme}://{parts.hostname}" if parts.hostname else f"{parts.scheme}:", []).append(
                _name(key))
    return [Hit("DEP-03", 1, f"{len(names)} package{'s' if len(names) > 1 else ''} resolve from {source} "
                             f"({_examples(names)}); allowed are https and {', '.join(allowed)}", lock.name)
            for source, names in bad.items()]


def _hashes(lock: _Lock) -> list[Hit]:
    missing = [_name(key) for key, entry in lock.packages.items()
               if str(entry.get("resolved", "")).startswith(("https:", "http:")) and not entry.get("integrity")]
    if not missing:
        return []
    return [Hit("DEP-04", 1, f"{len(missing)} registry package(s) have no integrity hash ({_examples(missing)}), so a "
                             f"changed download goes unnoticed; delete {lock.name} and run npm install", lock.name)]


def _scripts(lock: _Lock, allowed: list[str]) -> list[Hit]:
    return [Hit("DEP-06", lock.line(key), f"{key} runs an install script and isn't on the allow-list; remove it, "
                                          "or add it to rules.fabric_app settings once reviewed", lock.name)
            for key, entry in lock.packages.items() if entry.get("hasInstallScript") and _name(key) not in allowed]


def license_allowed(expression: str, allowed: set[str]) -> bool:
    """Whether an SPDX expression can be satisfied by allowed licenses; False when it can't be read."""
    tokens = re.findall(r"\(|\)|[^\s()]+", expression)
    position = 0

    def term() -> bool:
        nonlocal position
        token = tokens[position] if position < len(tokens) else ")"
        position += 1
        if token == "(":  # noqa: S105 -- an SPDX token, not a password
            value = either()
            if position >= len(tokens) or tokens[position] != ")":
                raise ValueError("unbalanced")
            position += 1
            return value
        if token.upper() in ("AND", "OR", "WITH", ")"):
            raise ValueError(token)
        if position < len(tokens) and tokens[position].upper() == "WITH":  # an exception only adds permissions
            position += 2
        return token.removesuffix("+") in allowed

    def both() -> bool:
        nonlocal position
        value = term()
        while position < len(tokens) and tokens[position].upper() == "AND":
            position += 1
            value = term() and value
        return value

    def either() -> bool:
        nonlocal position
        value = both()
        while position < len(tokens) and tokens[position].upper() == "OR":
            position += 1
            value = both() or value
        return value

    try:
        return either() and position == len(tokens)
    except (ValueError, IndexError):
        return False


def _licenses(lock: _Lock, allowed: list[str]) -> list[Hit]:
    bad: dict[str, list[str]] = {}
    for key, entry in lock.packages.items():
        if entry.get("link") or entry.get("inBundle"):  # npm records no license for a bundled package
            continue
        found = entry.get("license")
        found = found.get("type") if isinstance(found, dict) else found
        if not isinstance(found, str) or not license_allowed(found, set(allowed)):
            bad.setdefault(quoted(found) if found else "no license", []).append(_name(key))
    return [Hit("DEP-07", 1, f"{len(names)} package(s) use {license_} ({_examples(names)}), which isn't on the "
                             "license allow-list; replace them, or allow the license once reviewed", lock.name)
            for license_, names in bad.items()]


def supply_chain_hits(root: Path, packages: Packages, settings: dict[str, dict[str, Any]]) -> Supply:
    """DEP-01 to DEP-07. ``settings`` maps a rule ID to its catalog settings (allow-lists)."""
    if packages.root is None:
        return Supply([], dict.fromkeys((f"DEP-0{n}" for n in range(1, 8)), packages.problem), [])
    pinned = _pinned(root, packages)
    try:
        lock, other = _lockfile(root)
    except (LockfileError, OSError) as exc:
        reason = str(exc) if isinstance(exc, LockfileError) else "the lockfile could not be read"
        return Supply(pinned, dict.fromkeys(_LOCK_RULES, reason), [])
    if lock is None and not other:
        return Supply([Hit("DEP-01", 1, "the project has no lockfile, so each install can resolve different "
                                        "packages; run npm install and commit package-lock.json", "package.json"),
                       *pinned], dict.fromkeys(_LOCK_RULES, "the project has no lockfile (DEP-01)"), [])
    if lock is None:
        gap = f"fab-test doesn't read {other} yet"
        return Supply(pinned, dict.fromkeys(_LOCK_RULES, gap), [f"{gap}, so DEP-02, 03, 04, 06 and 07 weren't checked"])
    hits = [*pinned, *_in_step(packages, lock)]
    if not lock.packages and lock.name == "pnpm-lock.yaml":
        gap = "fab-test reads pnpm-lock.yaml for DEP-01, 02 and 05 only"
        return Supply(hits, dict.fromkeys(_NPM_ONLY, gap), [f"{gap}, so DEP-03, 04, 06 and 07 weren't checked"])
    hits += _registries(lock, settings.get("DEP-03", {}).get("registries", ["registry.npmjs.org"]))
    hits += _hashes(lock)
    hits += _scripts(lock, settings.get("DEP-06", {}).get("allowed", []))
    hits += _licenses(lock, settings.get("DEP-07", {}).get("allowed", []))
    return Supply(hits, {}, [])

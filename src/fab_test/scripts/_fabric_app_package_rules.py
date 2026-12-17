"""VER-01, 02, 04 and 05 over ``package.json`` files and ``package-lock.json``.

The root ``package.json`` holds the app's version and Node range. Rayfin's
packages may sit in any npm workspace (the 2.1.0 template keeps most in
``packages/frontend``), so VER-02 reads every workspace's ``package.json`` too.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, NamedTuple

from ._fabric_app_config_rules import Hit, quoted
from ._npm_semver import NpmRangeError, first_allowed_outside, parse_range

CLI = "@microsoft/rayfin-cli"
_RAYFIN = "@microsoft/rayfin-"
_SECTIONS = ("dependencies", "devDependencies", "optionalDependencies")
# semver.org's own pattern for a version.
_SEMVER = re.compile(
    r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-((?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?"
    r"(?:\+([0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?"
)
_EXACT = re.compile(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?")
_LISTED = 5  # specs named in a VER-02 message


class PackageFile(NamedTuple):
    relative: str  # forward slashes, from the project root
    data: dict[str, Any]
    text: str

    def line(self, key: str) -> int:
        """The line of the first ``"key":``, or 1."""
        match = re.search(rf'"{re.escape(key)}"\s*:', self.text)
        return self.text.count("\n", 0, match.start()) + 1 if match else 1


class Packages(NamedTuple):
    root: PackageFile | None
    files: list[PackageFile]  # the root first, then each workspace
    problem: str  # why the root can't be read; "" when it can


def _read(root: Path, path: Path) -> PackageFile | None:
    try:
        text = path.read_text(encoding="utf-8-sig")
        data = json.loads(text)
    except (OSError, ValueError):
        return None
    return PackageFile(path.relative_to(root).as_posix(), data, text) if isinstance(data, dict) else None


def _workspace_patterns(data: dict[str, Any]) -> list[str]:
    workspaces = data.get("workspaces")
    if isinstance(workspaces, dict):
        workspaces = workspaces.get("packages")
    if not isinstance(workspaces, list):
        return []
    return [p for p in workspaces if isinstance(p, str) and p and not p.startswith("!")]


def _workspaces(root: Path, data: dict[str, Any]) -> list[Path]:
    found: set[Path] = set()
    for pattern in _workspace_patterns(data):
        try:
            matches = list(root.glob(pattern))
        except (ValueError, NotImplementedError):  # an absolute or malformed pattern
            continue
        for folder in matches:
            inside = folder.resolve().is_relative_to(root.resolve())
            if inside and "node_modules" not in folder.parts and (folder / "package.json").is_file():
                found.add(folder / "package.json")
    return sorted(found)


def read_packages(root: Path) -> Packages:
    """The root ``package.json`` and every workspace's that can be read."""
    if not (root / "package.json").is_file():
        return Packages(None, [], "the project has no package.json")
    package = _read(root, root / "package.json")
    if package is None:
        return Packages(None, [], "package.json isn't a valid JSON object")
    workspaces = [f for path in _workspaces(root, package.data) if (f := _read(root, path))]
    return Packages(package, [package, *workspaces], "")


def rayfin_specs(packages: Packages) -> list[tuple[PackageFile, str, Any]]:
    """Every ``@microsoft/rayfin-*`` dependency as (file, name, spec)."""
    return [
        (file, name, spec)
        for file in packages.files
        for section in _SECTIONS
        if isinstance(deps := file.data.get(section), dict)
        for name, spec in deps.items()
        if name.startswith(_RAYFIN)
    ]


def _version(root: PackageFile) -> list[Hit]:
    version = root.data.get("version")
    if isinstance(version, str) and _SEMVER.fullmatch(version):
        return []
    state = "has no version" if version is None else f"has version {quoted(version)}, which isn't semver"
    return [Hit("VER-01", root.line("version"), f"package.json {state}; use MAJOR.MINOR.PATCH, such as 1.0.0",
                "package.json")]


def _one_version(packages: Packages, locked_cli: str | None) -> list[Hit]:
    specs = rayfin_specs(packages)
    exact = [spec for _file, _name, spec in specs if isinstance(spec, str) and _EXACT.fullmatch(spec)]
    if len(exact) == len(specs) and len(set(exact)) <= 1:
        return []
    by_spec: dict[str, list[tuple[PackageFile, str]]] = {}
    for file, name, spec in specs:
        by_spec.setdefault(quoted(spec), []).append((file, name))
    groups = [f"{spec} ({len(uses)}, such as {uses[0][1]} in {uses[0][0].relative})"
              for spec, uses in list(by_spec.items())[:_LISTED]]
    return [Hit("VER-02", 1, f"Rayfin's {len(specs)} packages aren't pinned to one exact version: {', '.join(groups)}. "
                             f"Rayfin releases them together, so pin each to {locked_cli or 'one exact version'}",
                "package.json")]


def locked_cli(root: Path) -> tuple[dict[str, Any] | None, str]:
    """The lockfile's entry for the Rayfin CLI, or None and why not."""
    try:
        lock = json.loads((root / "package-lock.json").read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return None, "the project has no package-lock.json"
    except (OSError, ValueError):
        return None, "package-lock.json isn't valid JSON"
    entry = lock.get("packages", {}).get(f"node_modules/{CLI}") if isinstance(lock, dict) else None
    if not isinstance(entry, dict):
        return None, f"package-lock.json doesn't lock {CLI}"
    return entry, ""


def _node_range(root: Path, package: PackageFile, skipped: dict[str, str]) -> list[Hit]:
    engines = package.data.get("engines")
    wanted = engines.get("node") if isinstance(engines, dict) else None
    if not wanted:
        skipped["VER-05"] = "package.json declares no engines.node (VER-04)"
        return [Hit("VER-04", package.line("engines"), "package.json declares no engines.node; "
                                                       "add the Node versions the app supports", "package.json")]
    cli, why = locked_cli(root)
    supported = cli.get("engines", {}).get("node") if cli else None
    if cli and not isinstance(supported, str):
        why = f"the locked {CLI} records no Node range"
    if why:
        skipped["VER-05"] = why
        return []
    try:
        gap = first_allowed_outside(parse_range(wanted), parse_range(supported))
    except NpmRangeError:
        skipped["VER-05"] = f"fab-test can't read the Node range {quoted(wanted)} or {quoted(supported)}"
        return []
    if gap is None:
        return []
    return [Hit("VER-05", package.line("engines"),
                f"engines.node {quoted(wanted)} allows Node {'.'.join(map(str, gap))}, which {CLI} "
                f"{cli.get('version', '')} doesn't support ({supported}); narrow it to fit that range", "package.json")]


def package_hits(root: Path, packages: Packages) -> tuple[list[Hit], dict[str, str]]:
    """``(hits, {rule: why it was skipped})`` for VER-01, 02, 04 and 05."""
    if packages.root is None:
        return [], dict.fromkeys(("VER-01", "VER-02", "VER-04", "VER-05"), packages.problem)
    skipped: dict[str, str] = {}
    cli, _why = locked_cli(root)
    version = cli.get("version") if cli else None
    hits = [*_version(packages.root), *_one_version(packages, version if isinstance(version, str) else None),
            *_node_range(root, packages.root, skipped)]
    return hits, skipped

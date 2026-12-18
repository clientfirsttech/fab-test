"""What a Fabric App looks like on disk: a Rayfin source project, or a deployed item's folder.

A source project is a folder holding ``rayfin/rayfin.yml`` and ``package.json``;
its name carries no Fabric type. A deployed item, as Git integration commits it,
is a ``NAME.AppBackend`` folder with its own ``rayfin.yml`` and no source.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ITEM_SUFFIX = ".AppBackend"
# Folders no rule reads: dependencies, build output, caches and Rayfin's agent kits (decision 2).
SKIPPED_DIRS = frozenset({"node_modules", "dist", "build", ".agents", ".git", ".output", "coverage", ".temp", ".vite"})
MAX_SOURCE_BYTES = 2_000_000  # a larger file is built or vendored code, not the app's own: never read
# The package itself, not a package nested in its own node_modules.
_RAYFIN_PACKAGE = re.compile(r"(?:^|/)node_modules/@microsoft/rayfin-[^/]+$")
_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")


def is_source_project(folder: Path) -> bool:
    """Whether ``folder`` is the root of a Rayfin source project."""
    return (folder / "rayfin" / "rayfin.yml").is_file() and (folder / "package.json").is_file()


def is_fabric_app(folder: Path) -> bool:
    """A source project, or a deployed item's folder."""
    return (folder.name.endswith(ITEM_SUFFIX) and folder.is_dir()) or is_source_project(folder)


def app_stem(folder: Path) -> str:
    """The app's name: a source folder's whole name (``my.app``), an item's without its type."""
    return folder.name.removesuffix(ITEM_SUFFIX)


def config_file(folder: Path) -> Path:
    """The ``rayfin.yml`` the checks read."""
    return folder / "rayfin" / "rayfin.yml" if is_source_project(folder) else folder / "rayfin.yml"


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _locked_versions(folder: Path) -> set[str]:
    packages = _read_json(folder / "package-lock.json").get("packages")
    if not isinstance(packages, dict):
        return set()
    return {
        str(entry.get("version")) for name, entry in packages.items()
        if _RAYFIN_PACKAGE.search(name) and isinstance(entry, dict)
    }


def _deployed_versions(folder: Path) -> set[str]:
    versions = _read_json(folder / ".fabric-app-metadata.json").get("packageVersions")
    return set(map(str, versions.values())) if isinstance(versions, dict) else set()


def rayfin_version(folder: Path) -> str | None:
    """The highest locked ``@microsoft/rayfin-*`` version, or the one a deployed item records."""
    found = _locked_versions(folder) if is_source_project(folder) else _deployed_versions(folder)
    known = [(tuple(map(int, match.groups())), version) for version in found if (match := _VERSION.match(version))]
    return max(known)[1] if known else None


def file_size(path: Path) -> int | None:
    """``path``'s size, or None when it can't be read: a broken link, or a file deleted while the run walks."""
    try:
        return path.stat().st_size
    except OSError:
        return None

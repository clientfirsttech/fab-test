"""Fetch T-TEST's install.sql (sqldb-t-test epic, decision 5).

fab-test tracks the latest upstream script rather than a pin: it asks GitHub
which commit last touched ``install.sql``, downloads the script at that exact
commit (so the bytes can't change under a known commit), and caches it by
commit beside its sha256. The sha256 is what the database's marker records, so
a later run can tell "already installed" from "upgrade". When GitHub can't be
reached, the newest cached copy is used with a warning.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, replace
from pathlib import Path

from ._fabric_get import FabricGetError, get_text

REPO = "uratol/t-test"
COMMITS_URL = f"https://api.github.com/repos/{REPO}/commits?path=install.sql&per_page=1"
RAW_URL = "https://raw.githubusercontent.com/{repo}/{commit}/install.sql"
_BUDGET_SECONDS = 60.0
_COMMIT = re.compile(r"^[0-9a-f]{40}$")
_SCRIPT, _DIGEST = "install.sql", "install.sql.sha256"


class TTestScriptError(Exception):
    """No install script this run can use: one sentence naming how to recover."""


@dataclass(frozen=True)
class InstallScript:
    text: str
    sha256: str
    commit: str
    warning: str = ""


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _latest_commit() -> str:
    payload = get_text(COMMITS_URL, os.environ.get("GITHUB_TOKEN", ""), budget=_BUDGET_SECONDS)
    try:
        commits = json.loads(payload)
    except ValueError:
        commits = None
    first = commits[0] if isinstance(commits, list) and commits and isinstance(commits[0], dict) else {}
    commit = str(first.get("sha", ""))
    if not _COMMIT.match(commit):
        raise FabricGetError("api.github.com answered without a commit sha for install.sql; its API may have changed.")
    return commit


def _cached(folder: Path) -> InstallScript | None:
    """The cached script, only if it still matches the sha256 recorded beside it."""
    try:
        with (folder / _SCRIPT).open(encoding="utf-8", newline="") as handle:
            text = handle.read()
        recorded = (folder / _DIGEST).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return InstallScript(text, recorded, folder.name) if _digest(text) == recorded else None


def _download(cache: Path, commit: str) -> InstallScript:
    text = get_text(RAW_URL.format(repo=REPO, commit=commit), budget=_BUDGET_SECONDS)
    folder = cache / commit
    try:  # the cache only saves the next download: a folder that can't be written must not stop the command
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / _SCRIPT).open("w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        (folder / _DIGEST).write_text(_digest(text), encoding="utf-8")
    except OSError:
        pass
    return InstallScript(text, _digest(text), commit)


def _newest_cached(cache: Path) -> InstallScript | None:
    folders = sorted((p for p in cache.glob("*") if p.is_dir()), key=lambda p: p.stat().st_mtime, reverse=True)
    return next((script for script in map(_cached, folders) if script is not None), None)


def fetch_install_script(cache_root: Path) -> InstallScript:
    """The latest install.sql, from the cache when its commit is already there."""
    cache = cache_root / "t_test"
    try:
        commit = _latest_commit()
        return _cached(cache / commit) or _download(cache, commit)
    except FabricGetError as exc:
        fallback = _newest_cached(cache)
        if fallback is None:
            raise TTestScriptError(
                f"could not download T-TEST's install.sql and none is cached: {exc} Rerun with network access to "
                "github.com, or set GITHUB_TOKEN if the API is rate-limited.") from None
        return replace(fallback, warning=f"using the cached T-TEST install.sql from commit {fallback.commit[:12]}: "
                                         f"could not get the latest: {exc}")


def install_script_at(cache_root: Path, commit: str) -> InstallScript:
    """install.sql at ``commit``, the one a database's marker names: from the cache when it is there."""
    if not _COMMIT.match(commit or ""):
        raise TTestScriptError(f"the database's T-TEST marker names '{commit}', not a commit: run "
                               "`fab-test sqldb-test procedures init` to install T-TEST again.")
    cache = cache_root / "t_test"
    try:
        return _cached(cache / commit) or _download(cache, commit)
    except FabricGetError as exc:
        raise TTestScriptError(f"could not download T-TEST's install.sql at commit {commit[:12]}, which names "
                               f"upstream's own tests: {exc} Rerun with network access to github.com.") from None

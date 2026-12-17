"""VER-03 and ``--base-ref``: when the app's source changed since a git ref, its version went up.

Git runs only when ``--base-ref`` is given. It reads the repository and never
the network: a ref CI hasn't fetched is reported, not fetched. A project file
counts as source unless it is Markdown, a test (``*.test.*``, ``*.spec.*``,
``__tests__/``) or in a folder fab-test never scans; uncommitted and untracked
files count, so a local run sees what the pull request will hold.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

from ._fabric_app_config_rules import Hit, quoted
from ._fabric_app_package_rules import SEMVER, PackageFile
from ._fabric_app_project import SKIPPED_DIRS
from ._feature_flags import is_enabled

RULE = "VER-03"
FABRIC_APP_ONLY = ("--base-ref",)  # flags no other command takes (decision 3)
_TIMEOUT = 60
_NAMED = 3  # changed files named in a message
_NOT_SOURCE_DIRS = SKIPPED_DIRS | {"__tests__"}
_NOT_SOURCE_NAME = re.compile(r"\.(?:test|spec)\.[^./]+$|\.mdx?$", re.IGNORECASE)


class BaseRefError(ValueError):
    """The ref can't be compared with: exit 2 at the CLI, ``APP.unapplied`` in a run."""


class Ver03(NamedTuple):
    hits: list[Hit]
    skipped: dict[str, str]
    unapplied: str  # why git couldn't answer, or ""


def _git(folder: Path, *argv: str) -> subprocess.CompletedProcess[str]:
    """Run git in ``folder``; no prompt, no fsmonitor hook, no optional lock taken on the user's index."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"}
    return subprocess.run(["git", "-c", "core.fsmonitor=false", *argv], cwd=folder, env=env, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", check=False, timeout=_TIMEOUT)


def resolve_base_ref(folder: Path, ref: str) -> str:
    """The commit ``ref`` names in ``folder``'s repository, or :class:`BaseRefError` saying why not."""
    if not ref.strip() or ref.startswith("-"):
        raise BaseRefError(f"{quoted(ref)} isn't a git ref")
    try:
        inside = _git(folder, "rev-parse", "--show-toplevel")
    except (OSError, subprocess.SubprocessError) as exc:
        raise BaseRefError(f"git couldn't run ({exc}); install git, or leave --base-ref out") from exc
    if inside.returncode:
        raise BaseRefError(f"{folder} isn't in a git repository")
    found = _git(folder, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    if found.returncode:
        raise BaseRefError(f"git doesn't know {quoted(ref)} here; fetch it first, such as git fetch origin {ref}, "
                           "since CI checkouts are often shallow")
    return found.stdout.strip()


def _paths(run: subprocess.CompletedProcess[str]) -> set[str]:
    if run.returncode:
        raise BaseRefError(f"git failed: {run.stderr.strip() or run.returncode}")
    return {path for path in run.stdout.split("\0") if path}


def _is_source(relative: str) -> bool:
    *folders, name = relative.split("/")
    return not (_NOT_SOURCE_NAME.search(name)
                or any(part in _NOT_SOURCE_DIRS or part.startswith(".fab-test") for part in folders))


def changed_source(folder: Path, commit: str) -> list[str]:
    """Project files, relative to ``folder``, that differ from ``commit``: committed, staged, unstaged or new."""
    tracked = _git(folder, "diff", "--relative", "--name-only", "--no-renames", "--no-ext-diff", "-z", commit,
                   "--", ".")
    untracked = _git(folder, "ls-files", "--others", "--exclude-standard", "-z", "--", ".")
    return sorted(path for path in _paths(tracked) | _paths(untracked) if _is_source(path))


def _precedence(version: str) -> tuple:
    """semver.org's precedence: build metadata ignored, a prerelease below its release."""
    match = SEMVER.fullmatch(version)
    if not match:
        raise ValueError(version)
    core = tuple(int(part) for part in match.group(1, 2, 3))
    if match.group(4) is None:
        return (*core, 1, ())
    ids = tuple((0, int(part), "") if part.isdigit() else (1, 0, part) for part in match.group(4).split("."))
    return (*core, 0, ids)


def _version_at(folder: Path, commit: str) -> str | None:
    """``version`` from ``package.json`` at ``commit``; None when it has none fab-test can read."""
    shown = _git(folder, "show", f"{commit}:./package.json")
    if shown.returncode:
        raise FileNotFoundError
    try:
        version = json.loads(shown.stdout).get("version")
    except (ValueError, AttributeError):
        return None
    return version if isinstance(version, str) and SEMVER.fullmatch(version) else None


def _listed(paths: list[str]) -> str:
    count = f"{len(paths)} file{'s' if len(paths) > 1 else ''}"
    named = paths[:_NAMED]
    if len(paths) > _NAMED:
        return f"{count}: {', '.join(named)} and {len(paths) - _NAMED} more"
    return f"{count}: {named[0]}" if len(named) == 1 else f"{count}: {', '.join(named[:-1])} and {named[-1]}"


def _next_patch(version: str) -> str:
    match = SEMVER.fullmatch(version)
    if match is None or match.group(4) is not None:
        return ""
    major, minor, patch = (int(part) for part in match.group(1, 2, 3))
    return f", for example to {major}.{minor}.{patch + 1}"


def _compare(folder: Path, package: PackageFile, ref: str, current: str) -> Ver03:
    commit = resolve_base_ref(folder, ref)
    try:
        before = _version_at(folder, commit)
    except FileNotFoundError:
        why = f"the project has no package.json at {ref}, so there's no earlier version to compare with"
        return Ver03([], {RULE: why}, "")
    if before is None or _precedence(current) > _precedence(before):
        return Ver03([], {}, "")
    line = package.line("version")
    if _precedence(current) < _precedence(before):
        message = (f"package.json's version {current} is lower than {before} at {ref}; "
                   f"a version only goes up, so use one above {before}")
        return Ver03([Hit(RULE, line, message, "package.json")], {}, "")
    changed = changed_source(folder, commit)
    if not changed:
        return Ver03([], {}, "")
    message = (f"source changed since {ref} ({_listed(changed)}), but package.json's version is still {current}; "
               f"bump it{_next_patch(current)}")
    return Ver03([Hit(RULE, line, message, "package.json")], {}, "")


def ver03_hits(folder: Path, package: PackageFile | None, ref: str | None) -> Ver03:
    """VER-03 for the project in ``folder``; git runs only when ``ref`` is given."""
    if ref is None:
        return Ver03([], {RULE: "no --base-ref was given, so there's no earlier version to compare with"}, "")
    if package is None:
        return Ver03([], {RULE: "package.json could not be read"}, "")
    current = package.data.get("version")
    if not (isinstance(current, str) and SEMVER.fullmatch(current)):
        return Ver03([], {RULE: "package.json's version isn't semver, so fab-test can't compare it (VER-01)"}, "")
    try:
        return _compare(folder, package, ref, current)
    except (BaseRefError, OSError, subprocess.SubprocessError) as exc:
        return Ver03([], {RULE: str(exc)}, str(exc))


# --------------------------------------------------------------------------- #
# The CLI's side
# --------------------------------------------------------------------------- #


def refused_flag(unknown: list[str]) -> str | None:
    """Why another command can't take a ``fabric-app`` flag, or None: argparse's own message stays for the rest."""
    if not is_enabled("fabric_app"):
        return None
    for token in unknown:
        flag = token.split("=", 1)[0]
        if flag in FABRIC_APP_ONLY:
            return f"{flag} belongs to fab-test fabric-app alone; run fab-test fabric-app {flag} REF"
    return None


def prepare_base_ref(args: argparse.Namespace) -> int | None:
    """Exit 2 before any check runs when ``--base-ref`` names nothing git can compare with."""
    ref = getattr(args, "base_ref", None)
    if ref is None:
        return None
    target = getattr(args, "resolved_target", None)
    where = target.path if target is not None and target.path is not None else Path(args.artifact_dir)
    if not where.is_dir():
        where = where.parent if where.parent.is_dir() else Path(args.artifact_dir)
    try:
        resolve_base_ref(where, ref)
    except BaseRefError as exc:
        print(f"  ✗ fab-test: --base-ref: {exc}", file=sys.stderr)
        return 2
    return None

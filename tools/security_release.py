#!/usr/bin/env python3
"""Decide whether a security sweep fix needs a PyPI release, and prepare it (Security Release Automation epic).

    python tools/security_release.py extras pyproject.toml          # non-dev extras, one per line
    python tools/security_release.py release report.json --pyproject pyproject.toml \\
        --init src/fab_test/__init__.py --exports DIR --published published.txt
    python tools/security_release.py publish-check --version V --since vX \\
        --published published.txt --tags tags.txt --commits commits.txt   # JSON verdict

A PyPI install never reads uv.lock, so a locked fix reaches users only when
pyproject.toml requires the fixed version and a release carries it. `release`
finds which fixed packages an install pulls in (DIR/base.txt and
DIR/extra-<name>.txt are `uv export` output), raises their floors, moves
__version__ to the next one when PyPI already has the current one, and adds
the verdict to report.json. A fix that only reaches the `dev` extra changes
nothing. `publish-check` lets a version publish itself only when every
commit since the last tag is the sweep's.

Maintainer tooling outside ``src/``, never packaged. Its callers are
``.github/workflows/security-sweep.yml`` and ``security-release.yml``.

Exit codes: 0 done, 2 an input isn't what it should be.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

DEV_EXTRAS = {"dev"}
TRANSITIVE_NOTE = "  # security floor (transitive), set by the security sweep"
_HEADER = re.compile(r"^\[[^\[\]]+\]\s*$")
_ENTRY = re.compile(r'^(\s*)"([^"]+)"(,?)(.*)$')
_EXPORT_NAME = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)")
_VERSION_LINE = re.compile(r'^__version__ = "([^"]*)"$', re.MULTILINE)
# A floor replaces these; it keeps upper bounds, exclusions and `~=`.
_LOWER_BOUNDS = {">=", ">", "==", "==="}


class ReleaseError(Exception):
    pass


@dataclass(frozen=True)
class Floor:
    name: str
    vulnerable: str
    fixed: str
    group: str  # "dependencies" or an extra's name
    marker: str | None = None  # where the lock installs it; a transitive floor must not install it anywhere else


# --- decide what ships ----------------------------------------------------

def _either(markers: list[str | None]) -> str | None:
    """One marker covering every line the export locked a package on; None when one line has none."""
    if None in markers:
        return None
    unique = list(dict.fromkeys(markers))
    return unique[0] if len(unique) == 1 else " or ".join(f"({m})" for m in unique)


def read_export(text: str) -> dict[str, str | None]:
    """{canonical name: environment marker or None} from `uv export` requirements output."""
    seen: dict[str, list[str | None]] = {}
    for line in text.splitlines():
        if match := _EXPORT_NAME.match(line):
            _, _, marker = line.rstrip(" \\").partition(";")
            seen.setdefault(canonicalize_name(match.group(1)), []).append(marker.strip() or None)
    return {name: _either(markers) for name, markers in seen.items()}


def shipped_extras(pyproject: str) -> list[str]:
    extras = tomllib.loads(pyproject).get("project", {}).get("optional-dependencies", {})
    return sorted(set(extras) - DEV_EXTRAS)


def placement(fixed: list[dict], base: dict[str, str | None], extras: dict[str, dict[str, str | None]]) -> list[Floor]:
    """A floor per group a fixed package is installed from: the base dependencies win over any extra."""
    floors = []
    for fix in fixed:
        name = canonicalize_name(fix["name"])
        if fix["to"] == "removed":
            continue
        groups = ({"dependencies": base} if name in base
                  else {extra: names for extra, names in sorted(extras.items()) if name in names})
        floors += [Floor(name, fix["from"], fix["to"], group, names[name]) for group, names in groups.items()]
    return floors


# --- raise the floor ------------------------------------------------------

def _array(lines: list[str], group: str) -> tuple[int, int]:
    """(opening line, closing line) of the group's multi-line array in pyproject.toml."""
    table = "[project]" if group == "dependencies" else "[project.optional-dependencies]"
    in_table, start = False, None
    for i, line in enumerate(lines):
        if _HEADER.match(line):
            in_table = line.strip() == table
        elif in_table and start is None and re.match(rf"^{re.escape(group)}\s*=\s*\[\s*$", line):
            start = i
        elif start is not None and line.strip() == "]":
            return start, i
    raise ReleaseError(f"pyproject.toml has no multi-line `{group} = [` array under {table}")


def _requirement_text(req: Requirement, specs: list[str]) -> str:
    extras = f"[{','.join(sorted(req.extras))}]" if req.extras else ""
    marker = f"; {str(req.marker).replace(chr(34), chr(39))}" if req.marker else ""
    return f"{req.name}{extras}{','.join(specs)}{marker}"


def _floored(req: Requirement, floor: Floor) -> str | None:
    """The requirement with the fixed floor, or None when it already excludes the vulnerable version."""
    if req.specifier and not req.specifier.contains(floor.vulnerable, prereleases=True):
        return None
    kept = sorted(str(s) for s in req.specifier if s.operator not in _LOWER_BOUNDS)
    return _requirement_text(req, [*kept, f">={floor.fixed}"])


def _parsed(entry: str) -> Requirement | None:
    try:
        return Requirement(entry)
    except InvalidRequirement:
        return None


def _raise_one(lines: list[str], floor: Floor) -> list[str]:
    start, end = _array(lines, floor.group)
    for i in range(start + 1, end):
        match = _ENTRY.match(lines[i])
        req = _parsed(match.group(2)) if match else None
        if req and canonicalize_name(req.name) == floor.name:
            text = _floored(req, floor)
            if text is None:
                return lines
            indent, comma, rest = match.group(1), match.group(3), match.group(4)
            return [*lines[:i], f'{indent}"{text}"{comma}{rest}', *lines[i + 1:]]
    indent = next((m.group(1) for line in lines[start + 1:end] if (m := _ENTRY.match(line))), "    ")
    marker = f"; {floor.marker.replace(chr(34), chr(39))}" if floor.marker else ""
    entry = f'{indent}"{floor.name}>={floor.fixed}{marker}",{TRANSITIVE_NOTE}'
    return [*lines[:end], entry, *lines[end:]]


def raise_floors(pyproject: str, floors: list[Floor]) -> str:
    lines = pyproject.splitlines()
    for floor in floors:
        lines = _raise_one(lines, floor)
    return "\n".join(lines) + ("\n" if pyproject.endswith("\n") else "")


# --- bump the version -----------------------------------------------------

def _version(text: str) -> Version | None:
    try:
        return Version(text)
    except InvalidVersion:
        return None


def next_version(current: str, published: list[str]) -> str | None:
    """The version a shipped fix needs: None while PyPI doesn't have `current` yet (it ships in it)."""
    version = Version(current)
    if version.is_devrelease:
        raise ReleaseError(f"{current} is a dev release; set a beta or final __version__ by hand (docs/RELEASE.md)")
    if version not in {v for v in map(_version, published) if v is not None}:
        return None
    if version.pre:
        letter, number = version.pre
        return f"{version.base_version}{letter}{number + 1}"
    return f"{version.major}.{version.minor}.{version.micro + 1}"


def read_version(init: str) -> str:
    match = _VERSION_LINE.search(init)
    if not match:
        raise ReleaseError('the init file has no `__version__ = "..."` line')
    return match.group(1)


def set_version(init: str, version: str) -> str:
    read_version(init)
    return _VERSION_LINE.sub(f'__version__ = "{version}"', init, count=1)


# --- the verdict ----------------------------------------------------------

def _names(names: list[str]) -> str:
    return ", ".join(f"`{n}`" for n in names)


def release_note(fixed: list[str], shipped: list[str], current: str, version: str | None) -> str:
    if not shipped:
        verb = "reaches" if len(fixed) == 1 else "reach"
        return (f"**Release:** none needed. {_names(fixed)} {verb} only the dev tools, "
                "and a PyPI install never reads `uv.lock`.")
    verb = "is" if len(shipped) == 1 else "are"
    head = (f"**Release:** {_names(shipped)} {verb} installed with the package, "
            "so `pyproject.toml` now requires the fixed version")
    moved = (f" and `__version__` moves to {version} (PyPI already has {current})." if version != current
             else f". PyPI doesn't have {current} yet, so the fix ships with it.")
    return (head + moved + " Once this reaches `main` it publishes itself, unless something other than "
            "security sweep fixes changed since the last release; then it waits for a release by hand.")


def _read_lines(path: Path) -> list[str]:
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _read_published(path: Path) -> list[str]:
    """PyPI's versions; none means the fetch failed, since the package is already on PyPI."""
    published = _read_lines(path)
    if not published:
        raise ReleaseError(f"{path} lists no PyPI versions; a release decision needs them")
    return published


# --- publish from main ----------------------------------------------------

# The sweep's commit title (security_sweep.py report); `promote` matches the same.
_SWEEP_TITLE = re.compile(r"^fix\(deps\): patch \d+ known vulnerabilit")


def read_commits(text: str) -> list[tuple[str, str, str]]:
    """(sha, author, subject) per line of `git log --format=%H%x09%an%x09%s`."""
    return [tuple(line.split("\t", 2)) for line in text.splitlines() if line.strip()]


def _is_sweep(author: str, subject: str) -> bool:
    return author.endswith("[bot]") and bool(_SWEEP_TITLE.match(subject))


def publish_verdict(version: str, published: list[str], tags: list[str], since: str,
                    commits: list[tuple[str, str, str]]) -> tuple[bool, str]:
    """Whether `version` publishes itself: unreleased, untagged, and nothing but sweep fixes since `since`."""
    if Version(version) in {v for v in map(_version, published) if v is not None}:
        return False, f"PyPI already has {version}."
    if f"v{version}" in tags:
        return False, f"v{version} is already tagged; publish.yml publishes that tag."
    if not commits:
        return False, f"Nothing has changed since {since}."
    for sha, author, subject in commits:
        if not _is_sweep(author, subject):
            return False, (f'{sha[:8]} "{subject}" isn\'t a security sweep fix, '
                           f"so {version} waits for a release by hand (docs/RELEASE.md).")
    return True, f"Only security sweep fixes since {since}, so {version} publishes itself."


def release(report_path: Path, pyproject_path: Path, init_path: Path, exports: Path, published_path: Path) -> None:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    pyproject = pyproject_path.read_text(encoding="utf-8")
    init = init_path.read_text(encoding="utf-8")
    published = _read_published(published_path)
    base = read_export((exports / "base.txt").read_text(encoding="utf-8"))
    extras = {e: read_export((exports / f"extra-{e}.txt").read_text(encoding="utf-8"))
              for e in shipped_extras(pyproject)}
    floors = placement(report["fixed"], base, extras)
    shipped = sorted({f.name for f in floors})
    current = read_version(init)
    version = None
    if floors:
        pyproject_path.write_text(raise_floors(pyproject, floors), encoding="utf-8")
        bumped = next_version(current, published)
        if bumped:
            init_path.write_text(set_version(init, bumped), encoding="utf-8")
        version = bumped or current
    fixed = [canonicalize_name(f["name"]) for f in report["fixed"]]
    report["release"] = {"version": version, "shipped": shipped}
    report["pr_body"] += "\n\n" + release_note(fixed, shipped, current, version)
    report_path.write_text(json.dumps(report, indent=1), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("extras", help="print the extras a PyPI install can ask for").add_argument("pyproject", type=Path)
    rel = sub.add_parser("release", help="floor, bump and record the verdict in report.json")
    rel.add_argument("report", type=Path)
    for flag in ("--pyproject", "--init", "--exports", "--published"):
        rel.add_argument(flag, type=Path, required=True)
    pub = sub.add_parser("publish-check", help="print whether the version publishes itself, as JSON")
    pub.add_argument("--version", required=True)
    pub.add_argument("--since", required=True, help="the last v* tag")
    for flag in ("--published", "--tags", "--commits"):
        pub.add_argument(flag, type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "extras":
            print("\n".join(shipped_extras(args.pyproject.read_text(encoding="utf-8"))))
        elif args.command == "release":
            release(args.report, args.pyproject, args.init, args.exports, args.published)
        else:
            commits = read_commits(args.commits.read_text(encoding="utf-8"))
            publish, reason = publish_verdict(args.version, _read_published(args.published), _read_lines(args.tags),
                                              args.since, commits)
            print(json.dumps({"publish": publish, "version": args.version, "reason": reason}))
    except (ReleaseError, OSError, ValueError) as exc:
        print(f"security_release: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

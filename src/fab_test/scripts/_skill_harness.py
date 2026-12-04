"""Where `fab-test skill --install` writes, and how it tells its own files apart.

The shared CLI conventions' C6.1 (`cli-command-review/references/conventions.md`):
two harnesses, each a flat `<dir>/fab-test/` folder holding SKILL.md and
references/*.md, every file marked `<!-- Installed by fab-test skill vX -->`.
Nothing here prints; `fab_test_skill` reports what these return.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from fab_test import __version__

HARNESSES: dict[str, Path] = {
    "claude": Path(".claude") / "skills" / "fab-test",
    # Read by GitHub Copilot, Cursor and Devin (formerly Windsurf).
    "agents": Path(".agents") / "skills" / "fab-test",
}
# Accepted for --install and never listed, so an existing `--install copilot` keeps working.
HARNESS_ALIASES = {"copilot": "agents", "cursor": "agents", "windsurf": "agents", "devin": "agents"}

# Where fab-test before 1.10.0b6 installed for Copilot: an instructions file, not a skill.
LEGACY_DIR = Path(".github") / "instructions" / "fab-test"
_LEGACY_MAIN = "fab-test.instructions.md"

MARKER = f"<!-- Installed by fab-test skill v{__version__} -->"
_MARKER_RE = re.compile(r"<!-- Installed by fab-test skill v(\S+) -->")
# Before the marker, ownership was the description text and the version sat inside it.
_PRE_MARKER_TEXT = "fab-test CLI reference for running Fabric artifact analyzers locally"
_PRE_MARKER = "pre-marker"
_DESCRIPTION_VERSION_RE = re.compile(r" ?\(fab-test [^)\s]+\)")


def harness_name(value: str) -> str:
    """argparse `type=` for --install: a harness or a hidden alias, as its harness."""
    name = HARNESS_ALIASES.get(value, value)
    if name not in HARNESSES:
        raise argparse.ArgumentTypeError(f"unknown harness '{value}' -- choose from {', '.join(HARNESSES)}")
    return name


def _read(path: Path) -> str:
    # A person's own file may be in any encoding; the marker is ASCII, so it still reads as unmarked.
    return path.read_text(encoding="utf-8", errors="replace")


def _installed_by(content: str) -> str | None:
    """The fab-test version that wrote *content*, `pre-marker` for an old install, or None."""
    match = _MARKER_RE.search(content)
    if match:
        return match.group(1)
    return _PRE_MARKER if _PRE_MARKER_TEXT in content else None


def _marked_main(content: str) -> str:
    """SKILL.md with the version out of its description and the marker after the frontmatter."""
    if content.startswith("---\n"):
        end = content.find("\n---\n", 4)
        if end != -1:
            split = end + len("\n---\n")
            frontmatter = _DESCRIPTION_VERSION_RE.sub("", content[:split])
            return f"{frontmatter}{MARKER}\n{content[split:]}"
    return f"{MARKER}\n{content}"


def expected_files(resolved_dir: Path) -> dict[Path, str]:
    """What an install writes, by path relative to the harness folder."""
    files = {Path("SKILL.md"): _marked_main((resolved_dir / "SKILL.md").read_text(encoding="utf-8"))}
    for reference in sorted((resolved_dir / "references").glob("*.md")):
        files[reference.relative_to(resolved_dir)] = f"{MARKER}\n{reference.read_text(encoding='utf-8')}"
    return files


def legacy_install(repo_root: Path) -> Path | None:
    """The old Copilot instructions folder, when fab-test wrote it."""
    folder = repo_root / LEGACY_DIR
    main = folder / _LEGACY_MAIN
    return folder if main.is_file() and _installed_by(_read(main)) else None


def _state(base: Path, expected: dict[Path, str]) -> str:
    main = base / "SKILL.md"
    if not main.is_file():
        return "not-installed"
    if _installed_by(_read(main)) is None:
        return "foreign"
    current = all((base / rel).is_file() and _read(base / rel) == content for rel, content in expected.items())
    return "current" if current else "outdated"


def show_rows(repo_root: Path, expected: dict[Path, str]) -> list[dict]:
    rows = [
        {"harness": harness, "path": str(repo_root / folder), "state": _state(repo_root / folder, expected)}
        for harness, folder in HARNESSES.items()
    ]
    legacy = legacy_install(repo_root)
    if legacy:
        rows.append({"harness": "agents", "path": str(legacy), "state": "legacy"})
    return rows


def _install_action(target: Path, content: str, *, older_owner: bool, force: bool) -> str:
    if not target.is_file():
        return "create"
    if _read(target) == content:
        return "unchanged"
    return "update" if force or older_owner else "preserve"


def install_rows(repo_root: Path, harness: str, expected: dict[Path, str], *, dry_run: bool, force: bool) -> list[dict]:
    """Install one harness. An older fab-test's files are updated; anything else that differs is preserved."""
    base = repo_root / HARNESSES[harness]
    main = base / "SKILL.md"
    owner = _installed_by(_read(main)) if main.is_file() else None
    older_owner = owner is not None and owner != __version__
    rows = []
    for relative, content in expected.items():
        target = base / relative
        action = _install_action(target, content, older_owner=older_owner, force=force)
        if action in ("create", "update") and not dry_run:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        rows.append({"harness": harness, "path": str(target), "action": action})
    return rows


def _prune_empty(base: Path, repo_root: Path) -> None:
    """Remove *base*'s empty folders, then its parents up to the repository root while they're empty."""
    for folder in sorted((p for p in base.rglob("*") if p.is_dir()), reverse=True):
        if not any(folder.iterdir()):
            folder.rmdir()
    folder = base
    while folder != repo_root and folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()
        folder = folder.parent


def _remove_owned(harness: str, base: Path, main_name: str, *, repo_root: Path, dry_run: bool) -> list[dict]:
    main = base / main_name
    if not main.is_file():
        return []
    if _installed_by(_read(main)) is None:
        return [{"harness": harness, "path": str(main), "action": "refuse"}]
    files = sorted(base.rglob("*.md"))
    if not dry_run:
        for path in files:
            path.unlink()
        _prune_empty(base, repo_root)
    return [{"harness": harness, "path": str(path), "action": "remove"} for path in files]


def uninstall_rows(repo_root: Path, harnesses: list[str], *, dry_run: bool) -> list[dict]:
    """Remove fab-test's installs for *harnesses*; the old Copilot folder goes with `agents`."""
    rows = []
    for harness in harnesses:
        base = repo_root / HARNESSES[harness]
        rows += _remove_owned(harness, base, "SKILL.md", repo_root=repo_root, dry_run=dry_run)
    legacy = legacy_install(repo_root)
    if legacy and "agents" in harnesses:
        rows += _remove_owned("agents", legacy, _LEGACY_MAIN, repo_root=repo_root, dry_run=dry_run)
    return rows

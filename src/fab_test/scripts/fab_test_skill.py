"""`fab-test skill`: list, print and install fab-test's own agent skill.

Ships the skill inside the wheel (fab-test Skill Distribution epic) so an
installed copy can't drift from the CLI that wrote it. The resource is a
main `SKILL.md` plus `references/*.md` topics. The command follows the
shared CLI conventions' C6.1 (`cli-command-review/references/conventions.md`),
the same contract as `pql-test skill` and `pql-lint skill`; where it writes
and what it owns is `_skill_harness`.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from fab_test import __version__ as _FAB_TEST_VERSION

from . import _skill_harness as harness
from ._cli_utils import narrate
from ._fab_test_context import REPO_ROOT
from ._metadata import resolve_skill_dir

_REFERENCE_TABLE_ROW = re.compile(
    r"^\|\s*\[references/([\w-]+)\.md\]\(references/[\w-]+\.md\)\s*\|\s*(.+?)\s*\|\s*$",
    re.MULTILINE,
)
_ACTION_NOTES = {
    "preserve": " (differs from what this version writes; --force overwrites it)",
    "refuse": " (not installed by fab-test; left in place)",
}


def _print_json(payload: dict) -> None:
    print(json.dumps(payload, indent=2))


def _usage_error(message: str) -> int:
    print(f"fab-test skill: {message}", file=sys.stderr)
    return 2


def _frontmatter_description(main_content: str) -> str:
    for line in main_content.splitlines():
        if line.startswith("description:"):
            return line.split(":", 1)[1].strip()
    return ""


def _reference_topics(main_content: str) -> list[tuple[str, str]]:
    """SKILL.md's own "## Reference files" table, (name, description) per row,
    rather than a second hand-kept list that would drift from it."""
    return _REFERENCE_TABLE_ROW.findall(main_content)


def _skill_rows(resolved_dir: Path) -> list[dict]:
    main_content = (resolved_dir / "SKILL.md").read_text(encoding="utf-8")
    rows = [{
        "name": "fab-test",
        "description": _frontmatter_description(main_content),
        "source_path": str(resolved_dir / "SKILL.md"),
    }]
    rows += [
        {"name": name, "description": description, "source_path": str(resolved_dir / "references" / f"{name}.md")}
        for name, description in _reference_topics(main_content)
    ]
    return rows


def _skill_list(output_format: str, resolved_dir: Path, *, names_only: bool) -> int:
    rows = _skill_rows(resolved_dir)
    if output_format == "json":
        _print_json({"version": _FAB_TEST_VERSION, "skills": rows})
    elif names_only:
        for row in rows:
            print(row["name"])
    else:
        for row in rows:
            print(f"  {row['name']}: {row['description']}")
    return 0


def _skill_print(name: str, output_format: str, resolved_dir: Path) -> int:
    rows = {row["name"]: row for row in _skill_rows(resolved_dir)}
    if name not in rows:
        return _usage_error(f"unknown skill '{name}' -- available: {', '.join(rows)}")
    source = Path(rows[name]["source_path"])
    content = source.read_text(encoding="utf-8")
    if output_format != "json":
        print(content)
        return 0
    payload = {"version": _FAB_TEST_VERSION, "name": name, "source_path": str(source), "content": content}
    if name == "fab-test":
        payload["reference_paths"] = [str(p) for p in sorted((resolved_dir / "references").glob("*.md"))]
    _print_json(payload)
    return 0


def _legacy_hint(output_format: str) -> None:
    legacy = harness.legacy_install(REPO_ROOT)
    if legacy:
        narrate(
            f"  legacy: {legacy} -- an older fab-test installed it for Copilot; "
            "`fab-test skill --uninstall --install agents` removes it",
            output_format=output_format,
        )


def _skill_show(output_format: str, resolved_dir: Path) -> int:
    rows = harness.show_rows(REPO_ROOT, harness.expected_files(resolved_dir))
    if output_format == "json":
        _print_json({"version": _FAB_TEST_VERSION, "harnesses": rows})
        return 0
    for row in rows:
        hint = " -- `fab-test skill --uninstall --install agents` removes it" if row["state"] == "legacy" else ""
        print(f"  {row['harness']}: {row['state']} ({row['path']}){hint}")
    return 0


def _report_files(command: str, rows: list[dict], *, output_format: str, dry_run: bool) -> int:
    """Print an install or uninstall report (C6.1.3, C6.1.5); exit 1 on a preserved or refused file."""
    if output_format == "json":
        _print_json({"version": _FAB_TEST_VERSION, "dry_run": dry_run, "files": rows})
        return _report_exit_code(rows)
    if dry_run:
        print(f"  fab-test skill {command} --dry-run: nothing changed")
    if not rows:
        print(f"  fab-test skill {command}: nothing to remove")
    for row in rows:
        print(f"  {row['harness']}: {row['action']} {row['path']}{_ACTION_NOTES.get(row['action'], '')}")
    return _report_exit_code(rows)


def _report_exit_code(rows: list[dict]) -> int:
    return 1 if any(row["action"] in _ACTION_NOTES for row in rows) else 0


def _usage_conflict(args: argparse.Namespace) -> str | None:
    """Why these flags don't go together, or None; each refusal names the fix."""
    name, install, uninstall = args.name, args.install, args.uninstall
    others = [
        flag for flag, given in (("--list", args.list), ("--install", install), ("--uninstall", uninstall)) if given
    ]
    if args.show and (others or name or args.dry_run or args.force):
        return "--show takes no other flag"
    if name and others:
        return f"a NAME prints one skill; drop {others[0]}"
    if args.list and (install or uninstall):
        return "--list prints names; drop --install/--uninstall"
    if (args.dry_run or args.force) and not (install or uninstall):
        return "--dry-run and --force need --install or --uninstall"
    return None


def _skill(args: argparse.Namespace) -> int:
    """`fab-test skill`: the C6.1.1 forms.

    Bare, lists the main "fab-test" skill and each reference topic (parsed
    from SKILL.md's "## Reference files" table); `--list` prints the names
    only; `NAME` prints one. `--install HARNESS` writes the marked component
    set for `claude` or `agents`; `--show` reports each harness's state;
    `--uninstall` removes marked installs, for every harness or the one
    `--install` names. A repo override (`.fab-test/skill/`,
    `.github/skills/fab-test/`) is resolved ahead of the packaged copy.
    """
    output_format = getattr(args, "output_format", "text")
    conflict = _usage_conflict(args)
    if conflict:
        return _usage_error(conflict)

    if args.uninstall:
        harnesses = [args.install] if args.install else list(harness.HARNESSES)
        rows = harness.uninstall_rows(REPO_ROOT, harnesses, dry_run=args.dry_run)
        return _report_files("--uninstall", rows, output_format=output_format, dry_run=args.dry_run)

    resolved_dir = resolve_skill_dir(REPO_ROOT).path
    if not (resolved_dir / "SKILL.md").is_file():
        print(f"fab-test skill: resource missing at {resolved_dir} -- reinstall cft-fab-test", file=sys.stderr)
        return 1
    return _skill_from_resource(args, output_format, resolved_dir)


def _skill_from_resource(args: argparse.Namespace, output_format: str, resolved_dir: Path) -> int:
    if args.show:
        return _skill_show(output_format, resolved_dir)
    if args.install:
        expected = harness.expected_files(resolved_dir)
        rows = harness.install_rows(REPO_ROOT, args.install, expected, dry_run=args.dry_run, force=args.force)
        exit_code = _report_files("--install", rows, output_format=output_format, dry_run=args.dry_run)
        _legacy_hint(output_format)
        return exit_code
    if args.name:
        return _skill_print(args.name, output_format, resolved_dir)
    return _skill_list(output_format, resolved_dir, names_only=args.list)

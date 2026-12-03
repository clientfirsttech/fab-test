"""The `fab-test skill` sub-parser, and its hidden `skills` alias (CLI conventions C1.2, C6.1.1)."""

from __future__ import annotations

import argparse

from ._fab_test_context import _PYPROJECT_CONFIG
from ._skill_harness import HARNESSES, harness_name


def _add_skill_flags(skill_p: argparse.ArgumentParser) -> None:
    skill_p.add_argument(
        "name",
        nargs="?",
        default=None,
        help="'fab-test' or a reference topic (e.g. 'flags') to print; omit to list them",
    )
    skill_p.add_argument("--list", action="store_true", help="Print the skill and topic names only, one per line")
    skill_p.add_argument(
        "--install",
        type=harness_name,
        default=None,
        metavar="HARNESS",
        help=f"Install the skill for one harness: {' or '.join(HARNESSES)} (Copilot, Cursor, Devin)",
    )
    skill_p.add_argument(
        "--show",
        action="store_true",
        help="Report each harness's install: not-installed, current, outdated, foreign or legacy",
    )
    skill_p.add_argument(
        "--uninstall",
        action="store_true",
        help="Remove what fab-test installed, for every harness, or the one --install names",
    )
    skill_p.add_argument(
        "--dry-run",
        action="store_true",
        help="With --install or --uninstall, report what would change without changing anything",
    )
    skill_p.add_argument(
        "--force",
        action="store_true",
        help="With --install, overwrite a file that differs from what this version writes",
    )
    skill_p.add_argument(
        "--format",
        choices=["text", "json"],
        default=_PYPROJECT_CONFIG.get("format", "text"),
        dest="output_format",
        help="Output format for the printed content or report (default: text)",
    )


def add_skill_parser(subs: argparse._SubParsersAction) -> None:
    help_text = "List fab-test's own skill resource, print one by name, or install it into an agent harness"
    _add_skill_flags(subs.add_parser("skill", help=help_text, description=help_text))
    # A parser added without help= stays out of --help; `skills` maps to `skill` in _SUBCOMMAND_ALIASES.
    _add_skill_flags(subs.add_parser("skills", description=help_text))

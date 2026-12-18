"""a11y's checks for `fab-test rules`, read from the installed pbir-a11y (Rules Catalog epic, decision 2).

pbir-a11y keeps its categories in the tool (`explain`'s static table), so
fab-test has no file to read them from. This asks the installed tool:
`explain` for the names, then `explain <category>` for each summary and WCAG
reference. It never installs it: `locate_installed` uses `probe_executable`,
the no-download resolution `fab-test doctor` uses.

All or nothing: if any call fails or any answer can't be read, no a11y row is
listed and ``problem`` says why, so the list never shows part of a tool's
checks as if it were all of them. `explain --json` is requested upstream
(Juls-BI/pbir-a11y#3); switch to it once a pinned release has it.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from ._rules_catalog import ON, CatalogRule

TOOL_URL = "https://github.com/Juls-BI/pbir-a11y"
PER_FINDING = "per finding"
_TIMEOUT_SECONDS = 15
# Each call loads pbir-a11y in a fresh Node (1-1.7 s measured on Windows,
# 2026-12-17); 11 one after another took 17 s, all at once about 4 s.
_MAX_WORKERS = 16
_NAME_LINE = re.compile(r"^  ([A-Za-z][A-Za-z0-9]*)$")
_LIST_HEADER = "Available rule categories:"
_REFERENCE = "Reference: "

Installed = tuple[str, str, str]  # (node, cli.js, version)


@dataclass(frozen=True)
class ToolRules:
    """Rules an installed tool reported, or why there are none."""

    rules: list[CatalogRule] = field(default_factory=list)
    problem: str = ""


def parse_category_names(text: str) -> list[str]:
    """The names `pbir-a11y explain` lists, in its order. Raises ValueError when there is no list."""
    lines = text.splitlines()
    if _LIST_HEADER not in (line.strip() for line in lines):
        raise ValueError("no category list in pbir-a11y explain's output")
    names = [match.group(1) for line in lines if (match := _NAME_LINE.match(line))]
    if not names:
        raise ValueError("pbir-a11y explain's category list is empty")
    return names


def parse_category(name: str, text: str) -> tuple[str, str]:
    """``(summary, WCAG reference or "")`` from `pbir-a11y explain <name>`. Raises ValueError otherwise."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) < 2 or lines[0] != name:
        raise ValueError(f"pbir-a11y explain {name} didn't describe {name}")
    reference = next((line[len(_REFERENCE):] for line in lines[2:] if line.startswith(_REFERENCE)), "")
    return lines[1], reference


def locate_installed() -> Installed | None:
    """Node and the pinned pbir-a11y if both are already here; None otherwise. Never downloads."""
    from ._analyzer_tool_bootstrap import probe_executable
    from .fab_test_registry import ANALYZERS_JSON, REPO_ROOT

    node = shutil.which("node")
    probe = probe_executable("pbir_a11y", ANALYZERS_JSON, REPO_ROOT)
    if node is None or not probe.get("ready") or not probe.get("resolved_path"):
        return None
    return node, str(probe["resolved_path"]), str(probe.get("version") or "")


def _run_explain(argv: list[str]) -> str:
    return subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", timeout=_TIMEOUT_SECONDS,
                          check=True, stdin=subprocess.DEVNULL).stdout


def _first_sentence(summary: str) -> str:
    head, separator, _rest = summary.partition(". ")
    return head + "." if separator else summary


def _rule(category: str, summary: str, wcag: str, origin: str) -> CatalogRule:
    return CatalogRule(
        analyzer="a11y", artifact_type="Report", id=category, name=_first_sentence(summary), category=wcag,
        severity=PER_FINDING, packaged_severity=PER_FINDING, state=ON, origin=origin, description=summary,
    )


def a11y_rules(
    locate: Callable[[], Installed | None] = locate_installed,
    run: Callable[[list[str]], str] = _run_explain,
) -> ToolRules:
    """One rule per pbir-a11y category, or no rules and the reason."""
    installed = locate()
    if installed is None:
        return ToolRules(problem=(
            "a11y: pbir-a11y isn't installed, so its checks aren't listed. "
            f"`fab-test doctor` says how to install it ({TOOL_URL})."
        ))
    node, cli, version = installed
    origin = f"pbir-a11y {version}".strip()
    try:
        names = parse_category_names(run([node, cli, "explain"]))
        with ThreadPoolExecutor(max_workers=min(len(names), _MAX_WORKERS)) as pool:
            texts = list(pool.map(lambda name: run([node, cli, "explain", name]), names))
        rules = [_rule(name, *parse_category(name, text), origin) for name, text in zip(names, texts)]
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return ToolRules(
            problem=f"a11y: couldn't read pbir-a11y's checks ({exc}). `fab-test doctor` checks the install."
        )
    return ToolRules(rules=rules)

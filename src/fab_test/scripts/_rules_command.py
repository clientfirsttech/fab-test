"""`fab-test rules`: every rule fab-test checks, as this project's config leaves them (Rules Catalog epic).

Packaged catalogs come from `_rules_catalog`; a tool that keeps its rules
itself (pbir-a11y) is asked only when the list includes it, and never
installed to ask. A tool that can't answer adds a line to ``problems``
instead of rows, so the command still exits 0 with everything else listed.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import shutil
import sys
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from tabulate import tabulate

from ._a11y_rules import ToolRules, a11y_rules
from ._rules_catalog import (
    CATALOG,
    NONE,
    OFF_CONFIG,
    OFF_PACKAGED,
    ON,
    PLANNED,
    RULE_SOURCES,
    CatalogRule,
    effective_catalog,
)
from ._table_style import TABLE_FORMAT, table_padding, wrap

Reader = Callable[[], ToolRules]
TOOL_READERS: dict[str, Reader] = {"a11y": a11y_rules}

_HEADERS = ("Analyzer", "ID", "Name", "Severity", "State")
# tabulate pads every header by two, so a column is never narrower than that.
_CAPS = {"Analyzer": 10, "ID": 28, "Severity": 22, "State": 16}
_MIN_NAME = 20
# The page gives its ID column the same floor.
_MIN_ID = 16


def _display(analyzer: str) -> str:
    from .fab_test_parser import _canonical_name

    return _canonical_name(analyzer)


def gather_rules(
    analyzer: str | None,
    rules_config: dict[str, Any],
    readers: dict[str, Reader] | None = None,
    rule_files: dict[str, Path] | None = None,
) -> tuple[list[CatalogRule], list[str]]:
    """Every rule for ``analyzer`` (all when None) and a line per tool that couldn't list its own."""
    from .fab_test_registry import PACKAGED_RULE_FILES

    readers = TOOL_READERS if readers is None else readers
    files = PACKAGED_RULE_FILES if rule_files is None else rule_files
    wanted = [name for name in RULE_SOURCES if analyzer in (None, name)]
    catalogs = {name: files[name] for name in wanted if RULE_SOURCES[name].kind == CATALOG}
    rules = effective_catalog(rules_config, catalogs) if catalogs else []
    problems = []
    for name in (n for n in wanted if RULE_SOURCES[n].kind not in (CATALOG, NONE)):
        listed = readers[name]()  # every TOOL source has a reader (tests/test_rules_command.py)
        rules.extend(listed.rules)
        if listed.problem:
            problems.append(listed.problem)
    return sorted(rules, key=lambda rule: (rule.analyzer, rule.id.lower())), problems


def select_rules(
    catalog: list[CatalogRule],
    analyzer: str | None = None,
    search: str = "",
    severity: str | None = None,
    include_all: bool = False,
) -> list[CatalogRule]:
    """The rules to show: those that will run unless ``include_all``, narrowed by each filter given."""
    needle = search.casefold()
    return [
        rule
        for rule in catalog
        if (include_all or rule.state == ON)
        and analyzer in (None, rule.analyzer)
        and severity in (None, rule.severity)
        and (not needle or any(needle in text.casefold() for text in (rule.id, rule.name, rule.description)))
    ]


def count_line(catalog: list[CatalogRule], shown: int) -> str:
    """``Showing N of M rules: x on, y off, z planned.`` -- counts over the whole catalog."""
    on = sum(rule.state == ON for rule in catalog)
    off = sum(rule.state in (OFF_CONFIG, OFF_PACKAGED) for rule in catalog)
    planned = sum(rule.state == PLANNED for rule in catalog)
    return f"Showing {shown} of {len(catalog)} rules: {on} on, {off} off, {planned} planned."


def _severity_text(rule: CatalogRule) -> str:
    changed = rule.packaged_severity != rule.severity
    return f"{rule.severity} (was {rule.packaged_severity})" if changed else rule.severity


def rules_table(rules: list[CatalogRule], width: int) -> str:
    """The console table: Name takes the width the other columns leave, and wraps rather than being cut.

    The analyzer is named once, on the first row of its group. A long ID breaks only after ``_`` or ``-``,
    as on the page, and gives up width (down to ``_MIN_ID``) before Name drops below ``_MIN_NAME``.
    """
    rows = [(_display(rule.analyzer), rule.id, rule.name, _severity_text(rule), rule.state) for rule in rules]
    widths = {
        header: min(_CAPS[header], max(len(header) + 2, *(len(row[index]) for row in rows)))
        for index, header in enumerate(_HEADERS)
        if header != "Name"
    }
    left = width - table_padding(len(_HEADERS)) - sum(size for header, size in widths.items() if header != "ID")
    widths["ID"] = min(widths["ID"], max(_MIN_ID, left - _MIN_NAME))
    widths["Name"] = max(_MIN_NAME, left - widths["ID"])
    ordered = [widths[header] for header in _HEADERS]
    shown = [("" if index and row[0] == rows[index - 1][0] else row[0], *row[1:]) for index, row in enumerate(rows)]
    return tabulate(
        [tuple(wrap(cell, column, breaks="_-") for cell, column in zip(row, ordered)) for row in shown],
        headers=_HEADERS,
        tablefmt=TABLE_FORMAT,
        stralign="left",
        disable_numparse=True,
    )


def _config_line(explicit: str | None) -> str:
    from ._config import discover_config_path, load_pyproject_config
    from ._fab_test_context import REPO_ROOT

    sources = []
    yaml_path = discover_config_path(REPO_ROOT, explicit)
    if yaml_path is not None and yaml_path.exists():
        sources.append(str(yaml_path))
    if load_pyproject_config(REPO_ROOT / "pyproject.toml"):
        sources.append("pyproject.toml [tool.fab-test]")
    return "Config: " + ("; ".join(sources) if sources else "none, so rules are as packaged")


def _resolve_analyzer(name: str | None) -> tuple[str | None, str]:
    """``(registry name or None, refusal)``; a refusal means exit 2."""
    from .fab_test_parser import _SUBCOMMAND_ALIASES

    if name is None:
        return None, ""
    analyzer = _SUBCOMMAND_ALIASES.get(name, name)
    source = RULE_SOURCES.get(analyzer)
    if source is None:
        listed = ", ".join(sorted(_display(n) for n, s in RULE_SOURCES.items() if s.kind != NONE))
        return None, f"unknown analyzer '{name}'. Rules are listed for: {listed}"
    if source.kind == NONE:
        return None, f"{_display(analyzer)} has no rules to list: it {source.note}"
    return analyzer, ""


def _terminal_width() -> int:
    return max(shutil.get_terminal_size(fallback=(120, 24)).columns, 80)


def _write_page(args: argparse.Namespace, catalog: list[CatalogRule], problems: list[str]) -> tuple[str, int]:
    """``(page path or "", exit code)``: the page holds every rule in scope, whatever the console filters show."""
    from ._report_html import resolve_report
    from ._rules_page import write_rules_page

    if not resolve_report(args):
        return "", 0
    page = write_rules_page(Path(args.output_dir), catalog, problems, count_line(catalog, len(catalog)),
                            _config_line(args.config))
    return (str(page), 0) if page else ("", 2)


def _announce_page(args: argparse.Namespace, page: str) -> None:
    """Print the page's path once. Under --open-report, `open_report_in_browser` prints it itself whenever it
    can't open a browser (CI included), so this prints nothing more. Under --format json the path is already
    in the document, so any such line goes to stderr and stdout stays one JSON document."""
    from ._report_html import open_report_in_browser, resolve_open_report

    if not page:
        return
    if not resolve_open_report(args):
        if args.output_format != "json":
            print(f"Report: {page}")
        return
    if args.output_format == "json":
        with contextlib.redirect_stdout(sys.stderr):
            open_report_in_browser(page)
    else:
        open_report_in_browser(page)


def run_rules(args: argparse.Namespace) -> int:
    """`fab-test rules [ANALYZER] [--search TEXT] [--severity S] [--all] [--format json] [-q] [--open-report]`."""
    analyzer, refusal = _resolve_analyzer(getattr(args, "rules_analyzer", None))
    if refusal:
        print(f"  ✗ fab-test rules: {refusal}", file=sys.stderr)
        return 2
    catalog, problems = gather_rules(analyzer, (getattr(args, "file_config", None) or {}).get("rules", {}))
    shown = select_rules(catalog, search=args.search or "", severity=args.severity, include_all=args.include_all)
    page, code = _write_page(args, catalog, problems)
    if code:
        return code
    if args.output_format == "json":
        document = {"config": _config_line(args.config), "rules": [asdict(rule) for rule in shown],
                    "problems": problems, **({"report": page} if page else {})}
        print(json.dumps(document, indent=2))
        _announce_page(args, page)
        return 0
    print(count_line(catalog, len(shown)))
    if not args.quiet:
        print(_config_line(args.config))
        if shown:
            print(rules_table(shown, _terminal_width()))
    for problem in problems:
        print(f"  ⚠ {problem}", file=sys.stderr)
    _announce_page(args, page)
    return 0

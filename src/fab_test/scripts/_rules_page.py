"""rules.html: every rule fab-test checks, as a searchable, filterable page (Rules Catalog epic).

Built on the reports' own filterable table (`report_table`), so search and
column sort are the same inline script and the page is self-contained the
same way: no stylesheet, script, font or fetch from anywhere else. Only the
filter differs: All, Errors, Warnings, Info and Off, where Off holds every
rule that won't run (turned off, or planned).
"""

from __future__ import annotations

import sys
from html import escape
from pathlib import Path

from ._report_cells import guidance_cell
from ._report_html import _STYLE, TableFilters, report_table
from ._rules_catalog import ON, CatalogRule

RULES_PAGE = "rules.html"

_HEADERS = ("Analyzer", "Artifact type", "ID", "Name", "Category", "Severity", "State", "Origin", "Description")
_FILTERS = (("all", "All"), ("error", "Errors"), ("warning", "Warnings"), ("info", "Info"), ("off", "Off"))
_ID_COLUMN, _SEVERITY_COLUMN, _DESCRIPTION_COLUMN = 2, 5, 8
# BPA IDs run long with no spaces; without a break point the longest one sets the column's width.
# Lines break only at the <wbr> after _ and -, never mid-word, and the column keeps room for a
# whole segment such as "RELATIONSHIPS" -- breaking anywhere let the browser squeeze it to one letter.
_STYLE_EXTRA = "span.rule-id { display: inline-block; min-width: 16ch; }\n"


def _id_cell(rule_id: object) -> str:
    """The ID with a line-break opportunity after each _ and -; <wbr> adds no text, so search and sort are unchanged."""
    text = escape(str(rule_id))
    return f'<span class="rule-id">{text.replace("_", "_<wbr>").replace("-", "-<wbr>")}</span>'


def _bucket(rule: CatalogRule) -> str:
    """The filter button a rule sits under: Off when it won't run, else its severity; a11y's are under All only."""
    if rule.state != ON:
        return "off"
    return rule.severity if rule.severity in ("error", "warning", "info") else "other"


def _row(rule: CatalogRule, with_links: bool) -> tuple:
    from ._rules_command import _display, _severity_text

    row = (_display(rule.analyzer), rule.artifact_type, rule.id, rule.name, rule.category, _severity_text(rule),
           rule.state, rule.origin, rule.description)
    return (*row, rule.learn_more) if with_links else row


def render_rules_page(rules: list[CatalogRule], problems: list[str], heading: str, config: str) -> str:
    """The whole page. Learn more appears only when some rule carries a guidance link."""
    with_links = any(rule.learn_more for rule in rules)
    headers = (*_HEADERS, "Learn more") if with_links else _HEADERS
    table = report_table(
        headers,
        [_row(rule, with_links) for rule in rules],
        class_index=_SEVERITY_COLUMN,
        status_index=_SEVERITY_COLUMN,
        msg_index=_DESCRIPTION_COLUMN,
        renderers={_ID_COLUMN: _id_cell, **({len(_HEADERS): guidance_cell} if with_links else {})},
        filters=TableFilters(_FILTERS, [_bucket(rule) for rule in rules], columns=(0, 1)),  # Analyzer, Artifact type
    )
    notes = "".join(f'<p class="meta">⚠ {escape(problem)}</p>\n' for problem in problems)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "<title>fab-test rules</title>\n"
        f"<style>{_STYLE}{_STYLE_EXTRA}</style>\n</head>\n<body>\n"
        "<h1>fab-test rules</h1>\n"
        f'<p class="meta">{escape(heading)}<br>{escape(config)}</p>\n'
        f"{notes}{table}\n"
        "</body>\n</html>\n"
    )


def write_rules_page(output_dir: Path, rules: list[CatalogRule], problems: list[str], heading: str,
                     config: str) -> Path | None:
    """Write ``output_dir/rules.html``; on failure say where and return None (the command exits 2)."""
    target = Path(output_dir) / RULES_PAGE
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(render_rules_page(rules, problems, heading, config), encoding="utf-8")
    except OSError as exc:
        print(f"  ✗ fab-test rules: could not write {target}: {exc}", file=sys.stderr)
        return None
    return target

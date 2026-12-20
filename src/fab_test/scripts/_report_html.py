"""Render an analyzer envelope as a readable HTML report (Human-Readable Reports §3).

One renderer for every analyzer. Tabular Editor emits TRX and `pql-test`
emits JSON, so neither can produce a report a person would want to open;
PBIR Inspector can, and keeps its own. What makes a single renderer
possible is that the envelope already normalizes findings — see
``normalize_findings``, which is the same normalization the terminal
summary uses, so a finding never reads differently in the two places.

The renderer **computes no finding of its own**. Every value on the page
traces to a field it was handed. That is the line that keeps this a
presentation layer rather than a second analyzer, and it is what "facade,
not fork" means here.

Output is a single self-contained file: no external stylesheet, script,
or font -- it opens from disk and survives being uploaded as a CI
artifact where nothing can be fetched. The full test-results table also
carries a small inline script (search and column sort); "self-contained"
is the invariant that holds, not "no script" -- the script never fetches,
links, or references anything outside the page itself.
"""

from __future__ import annotations

import os
import sys
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from typing import Any

from ._analyzer_envelope import normalize_findings, normalize_test_results
from ._git_context import git_context
from ._report_cells import evidence_cell, guidance_cell, report_link_cell
from ._run_timing import format_duration

# Inlined rather than linked, deliberately — see the module docstring.
# prefers-color-scheme rather than a toggle: no script, and it follows
# whatever the reader's machine already does.
_STYLE = """
:root { color-scheme: light dark; }
body {
  font-family: ui-sans-serif, -apple-system, "Segoe UI", system-ui, sans-serif;
  margin: 2rem auto; max-width: 70rem; padding: 0 1rem; line-height: 1.5;
}
h1 { font-size: 1.4rem; margin-bottom: 0.25rem; }
.meta { color: #666; font-size: 0.9rem; margin-bottom: 1.5rem; }
.meta code { font-size: 0.9em; }
table { border-collapse: collapse; width: 100%; font-size: 0.9rem; }
th, td { text-align: left; padding: 0.45rem 0.6rem; border-bottom: 1px solid #8883; }
th { font-weight: 600; border-bottom: 2px solid #8886; }
td.sev { white-space: nowrap; font-variant: small-caps; }
tr.error td.sev { color: #b3261e; font-weight: 600; }
tr.warning td.sev { color: #8a6100; }
td.msg, div.msg { color: #444; }
div.msg { font-size: 0.85em; }
.none { color: #666; font-style: italic; }
@media (prefers-color-scheme: dark) {
  body { background: #111; color: #ddd; }
  .meta, td.msg, div.msg, .none { color: #aaa; }
  tr.error td.sev { color: #f2b8b5; }
  tr.warning td.sev { color: #e8c37a; }
}
/* Filter-by-status control (HTML Report Format §4): pure CSS.
   Hidden radios drive tab-styled labels; each label's :checked state hides
   every table row whose data-status disagrees, via a sibling selector.
   Search and column sort (Search and Sort epic) are the one exception to
   "no script" -- see .search-box and _SEARCH_SORT_SCRIPT in
   _filterable_table; they only ever touch elements inside .filter-bar. */
.filter-bar input[type=radio] { position: absolute; opacity: 0; pointer-events: none; }
.filter-bar label {
  display: inline-block; padding: 0.3rem 0.9rem; margin: 0 0.3rem 1rem 0;
  border: 1px solid #8886; border-radius: 999px; cursor: pointer; font-size: 0.85rem;
}
.filter-bar input:checked + label { background: #8882; font-weight: 600; }
#f-error:checked ~ table tr[data-status]:not([data-status="error"]) { display: none; }
#f-warning:checked ~ table tr[data-status]:not([data-status="warning"]) { display: none; }
#f-pass:checked ~ table tr[data-status]:not([data-status="pass"]) { display: none; }
#f-info:checked ~ table tr[data-status]:not([data-status="info"]) { display: none; }
#f-off:checked ~ table tr[data-status]:not([data-status="off"]) { display: none; }
.search-box {
  display: block; width: 100%; max-width: 20rem; margin-bottom: 0.75rem;
  padding: 0.35rem 0.6rem; font-size: 0.85rem;
  border: 1px solid #8886; border-radius: 0.4rem; background: transparent; color: inherit;
}
.column-filter-label { display: inline-block; margin: 0 0.9rem 0.75rem 0; font-size: 0.85rem; }
.column-filter { margin-left: 0.35rem; padding: 0.25rem 0.4rem; border: 1px solid #8886; border-radius: 0.4rem;
  background: transparent; color: inherit; font-size: 0.85rem; }
.filter-bar table th { cursor: pointer; user-select: none; }
.filter-bar table th:hover { background: #8882; }
.sort-arrow { font-size: 0.85em; }
.empty-msg { color: #666; font-style: italic; }
@media (prefers-color-scheme: dark) {
  .empty-msg { color: #aaa; }
}
"""

# An envelope's `analyzer` names the wrapped tool (telemetry and CI
# annotations read it, so it stays as it is); a report's title names the
# command a person typed. Only the names that differ are listed.
_COMMAND_NAMES = {
    "pbir_a11y": "a11y",
    "tabular_editor_bpa": "bpa",
    "pbir_inspector": "pbir",
    "pql_test": "pql-test",
    "pqlint": "pql-lint",
    "data_agent": "data-agent",
    "sqldb_test": "sqldb-test",
}

_RULE_HEADERS = ("Rule", "Severity", "Object", "Message")
_RULE_STATUS_HEADERS = (*_RULE_HEADERS, "Status")
_TEST_HEADERS = ("Test Suite", "Test", "Expected", "Actual", "Result")

# Row classes drive severity colouring in CSS rather than inline styles, so
# the markup stays readable and a finding's text is never mixed with markup.
_SEVERITY_CLASSES = {
    "error": "error",
    "3": "error",
    "warning": "warning",
    "2": "warning",
    "fail": "error",
    "skipped": "warning",
}

# The filter's four buckets. A row whose status maps to none of these
# (an unrecognized label) still gets "skip" -- visible under All, hidden
# under every specific filter, rather than dropped or crashing.
_STATUS_BUCKETS = {
    "pass": "pass",
    "passed": "pass",
    "error": "error",
    "fail": "error",
    "failed": "error",
    "warning": "warning",
    "warn": "warning",
    "skip": "skip",
    "skipped": "skip",
}

_STATUS_FILTERS = (("all", "All"), ("error", "Errors"), ("warning", "Warnings"), ("pass", "Passed"))

# Search and sort for the full test-results table (Search and Sort epic).
# Scoped entirely to one .filter-bar's own elements -- no global listener,
# no external reference (no src=, fetch, or http(s)://) -- so it stays
# within the self-contained-report guarantee the module docstring states.
# Search sets each row's own inline `display`; leaving it empty (rather
# than "") when a row matches lets the status-filter CSS rule above keep
# deciding that row's visibility, so the two filters compose instead of
# fighting over the same property.
# Each header gets its own `.sort-arrow` child span at setup time (Sort
# Direction Indicator epic) rather than concatenating text into the header
# itself, so clearing a previous column's arrow is one targeted textContent
# reset instead of string surgery on whatever label the header started with.
_SEARCH_SORT_SCRIPT = """<script>
(function () {
  document.querySelectorAll(".filter-bar").forEach(function (bar) {
    var table = bar.querySelector("table");
    var tbody = table && table.querySelector("tbody");
    if (!tbody) return;
    var rows = Array.prototype.slice.call(tbody.rows);
    var emptyMsg = bar.querySelector(".empty-msg");

    function refreshEmptyMessage() {
      if (!emptyMsg) return;
      var anyVisible = rows.some(function (row) {
        return row.style.display !== "none" && getComputedStyle(row).display !== "none";
      });
      emptyMsg.hidden = anyVisible;
    }

    // Search and any column dropdowns decide a row together, in one pass, so neither undoes the other.
    var search = bar.querySelector(".search-box");
    var pickers = Array.prototype.slice.call(bar.querySelectorAll("select.column-filter"));
    function applyFilters() {
      var query = search ? search.value.toLowerCase() : "";
      rows.forEach(function (row) {
        var shown = row.textContent.toLowerCase().indexOf(query) !== -1 && pickers.every(function (picker) {
          return !picker.value || row.cells[Number(picker.dataset.column)].textContent.trim() === picker.value;
        });
        row.style.display = shown ? "" : "none";
      });
      refreshEmptyMessage();
    }
    if (search) search.addEventListener("input", applyFilters);
    pickers.forEach(function (picker) { picker.addEventListener("change", applyFilters); });
    bar.querySelectorAll('input[name="statusFilter"]').forEach(function (radio) {
      radio.addEventListener("change", refreshEmptyMessage);
    });

    var headers = Array.prototype.slice.call(table.querySelectorAll("th"));
    headers.forEach(function (th, index) {
      var ascending = true;
      var arrow = document.createElement("span");
      arrow.className = "sort-arrow";
      th.appendChild(arrow);
      th.addEventListener("click", function () {
        var sorted = rows.slice().sort(function (a, b) {
          var left = a.cells[index].textContent.trim();
          var right = b.cells[index].textContent.trim();
          var result = left.localeCompare(right, undefined, { numeric: true });
          return ascending ? result : -result;
        });
        sorted.forEach(function (row) { tbody.appendChild(row); });
        headers.forEach(function (h) { h.querySelector(".sort-arrow").textContent = ""; });
        arrow.textContent = ascending ? " ▲" : " ▼";
        ascending = !ascending;
      });
    });

    refreshEmptyMessage();
  });
})();
</script>"""


def _row_class(marker: Any) -> str:
    return _SEVERITY_CLASSES.get(str(marker).strip().lower(), "")


def _status_bucket(marker: Any) -> str:
    return _STATUS_BUCKETS.get(str(marker).strip().lower(), "skip")


def _table(
    headers: tuple[str, ...],
    rows: list[tuple],
    class_index: int,
    status_index: int | None = None,
    msg_index: int | None = None,
    renderers: dict[int, Callable[[Any], str]] | None = None,
    buckets: list[str] | None = None,
) -> str:
    """Render one findings table. ``class_index`` selects the severity cell.

    ``status_index``, when given, additionally drives row colouring (over
    ``class_index``) and tags each row with ``data-status`` for the CSS
    filter -- used only by the full-list view, so existing findings-only
    callers render exactly as before. ``renderers`` maps a column index to
    the function that renders its value as HTML instead of escaped text: an
    evidence ``{label: path}`` dict, a ``{label, href}`` report deep link or a
    rule's ``source_urls`` (``_report_cells``), each given only when some row
    carries one. ``buckets``, one per row, sets ``data-status`` directly for
    a page whose filter isn't a row's status (`fab-test rules`).
    """
    renderers = renderers or {}
    head = "".join(f"<th>{escape(h)}</th>" for h in headers)
    body = []
    for row_number, row in enumerate(rows):
        row_msg_index = msg_index if msg_index is not None else len(row) - 1
        cells = []
        for index, value in enumerate(row):
            if index in renderers:
                cells.append(f"<td>{renderers[index](value)}</td>")
                continue
            css = "sev" if index == class_index else ("msg" if index == row_msg_index else "")
            attr = f' class="{css}"' if css else ""
            cells.append(f"<td{attr}>{escape(str(value))}</td>")
        marker = row[status_index] if status_index is not None else row[class_index]
        css_class = _row_class(marker)
        class_attr = f' class="{css_class}"' if css_class else ""
        bucket = buckets[row_number] if buckets is not None else _status_bucket(marker)
        data_attr = f' data-status="{bucket}"' if status_index is not None else ""
        body.append(f"<tr{class_attr}{data_attr}>{''.join(cells)}</tr>")
    return (
        f"<table><thead><tr>{head}</tr></thead>"
        f"<tbody>{''.join(body)}</tbody></table>"
    )


def report_table(headers: tuple[str, ...], rows: list[tuple], *, class_index: int, status_index: int,
                 msg_index: int, **options: Any) -> str:
    """The filterable table every fab-test report uses, for a page that builds its own rows (PBIR's two rule sets,
    `fab-test rules`). ``options`` are `_filterable_table`'s renderers and filters (a `TableFilters`)."""
    return _filterable_table(headers, rows, class_index=class_index, status_index=status_index, msg_index=msg_index,
                             **options)


def _filter_controls(filters: tuple[tuple[str, str], ...] = _STATUS_FILTERS) -> str:
    """One radio-input tab per filter, checked state driving the CSS in ``_STYLE``."""
    parts = []
    for key, label in filters:
        checked = " checked" if key == "all" else ""
        parts.append(
            f'<input type="radio" name="statusFilter" id="f-{key}"{checked}>'
            f'<label for="f-{key}">{escape(label)}</label>'
        )
    return "".join(parts)


@dataclass(frozen=True)
class TableFilters:
    """A page's own filter: its buttons, each row's button (``buckets``), and columns given a dropdown."""

    buttons: tuple[tuple[str, str], ...] = _STATUS_FILTERS
    buckets: list[str] | None = None
    columns: tuple[int, ...] = ()


def _column_filters(headers: tuple[str, ...], rows: list[tuple], columns: tuple[int, ...]) -> str:
    """A dropdown per column in ``columns``, starting on All and listing each value in that column once."""
    pickers = []
    for column in columns:
        values = sorted({str(row[column]) for row in rows}, key=str.lower)
        options = "".join(f'<option value="{escape(v)}">{escape(v)}</option>' for v in values)
        pickers.append(f'<label class="column-filter-label">{escape(headers[column])}<select class="column-filter" '
                       f'data-column="{column}"><option value="">All</option>{options}</select></label>')
    return "".join(pickers)


def _filterable_table(
    headers: tuple[str, ...],
    rows: list[tuple],
    class_index: int,
    status_index: int,
    msg_index: int | None = None,
    renderers: dict[int, Callable[[Any], str]] | None = None,
    filters: TableFilters = TableFilters(),
) -> str:
    """A full test-result table with a status filter, search box, and column sort.

    The status filter is pure CSS; search and sort are the small inline
    script in ``_SEARCH_SORT_SCRIPT`` -- see its docstring for how the two
    compose without one undoing the other.
    """
    table = _table(
        headers,
        rows,
        class_index=class_index,
        status_index=status_index,
        msg_index=msg_index,
        renderers=renderers,
        buckets=filters.buckets,
    )
    return (
        '<div class="filter-bar">'
        f"{_filter_controls(filters.buttons)}{_column_filters(headers, rows, filters.columns)}"
        '<input type="search" class="search-box" placeholder="Search…" aria-label="Search results">'
        f"{table}"
        '<p class="empty-msg" hidden>No matching rows.</p>'
        f"{_SEARCH_SORT_SCRIPT}"
        "</div>"
    )


# (row index, header) for the test table's additive columns, in display order.
_OPTIONAL_TEST_COLUMNS = ((5, "Evidence"), (6, "Report Page"), (7, "Duration"))


def _render_test_results_table(rows: list[tuple], base_dir: Path | None) -> str:
    """Render the full test-results table, with Evidence, Report Page, and
    Duration as independent additive columns (row index 5, 6, and 7).

    Split out of ``render_report`` to keep that function under its branch
    budget. Each row always carries all three fields (see
    ``normalize_test_results``); only their presence across the whole table
    decides which columns show, so an analyzer with none of them (pql-test
    today) renders exactly as it did before any existed.
    """
    present = [(index, header) for index, header in _OPTIONAL_TEST_COLUMNS if any(row[index] for row in rows)]
    if not present:
        return _filterable_table(_TEST_HEADERS, [row[:5] for row in rows], class_index=4, status_index=4)
    positions = {index: 5 + offset for offset, (index, _header) in enumerate(present)}
    renderers = {positions[index]: render for index, render in
                 ((5, lambda value: evidence_cell(value, base_dir)), (6, report_link_cell)) if index in positions}

    def cell(row: tuple, index: int) -> Any:
        # Always seconds with one decimal (never "1m05s"), so the numeric column sort orders them;
        # blank for a case that never ran.
        if index == 7:
            return f"{row[index] / 1000:.1f}s" if isinstance(row[index], (int, float)) else ""
        return row[index]

    return _filterable_table(
        _TEST_HEADERS + tuple(header for _index, header in present),
        [row[:5] + tuple(cell(row, index) for index, _header in present) for row in rows],
        class_index=4,
        status_index=4,
        msg_index=3,
        renderers=renderers,
    )


_PHASE_LABELS = (("discovery_ms", "Discovery"), ("token_ms", "Embed tokens"), ("render_ms", "Render"))
_SLOWEST_SHOWN = 3


def _timing_section(envelope: dict[str, Any]) -> str:
    """Where a report's time went (Run Timing epic, task 3); empty for an envelope without ``timings``.

    The phase line comes first and the slowest cases after it, above the
    table, which keeps sorting failures first.
    """
    timings = envelope.get("timings")
    if not isinstance(timings, dict):
        return ""
    parts = [f"{label} {format_duration(timings[key])}" for key, label in _PHASE_LABELS if key in timings]
    if "total_ms" in timings:
        parts.append(f"Total {format_duration(timings['total_ms'])}")
    if "browser_setup_ms" in timings:
        parts.append(f"browser setup {format_duration(timings['browser_setup_ms'])} (summed across cases)")
    if timings.get("backend"):
        parts.append(f"{timings['backend']}, workers {timings.get('workers', '?')}")
    section = f'<p class="meta run-timing">⏱ {escape(" · ".join(parts))}</p>\n'
    timed = [row for row in envelope.get("test_results") or [] if isinstance(row.get("duration_ms"), int)]
    slowest = sorted(timed, key=lambda row: row["duration_ms"], reverse=True)[:_SLOWEST_SHOWN]
    if slowest:
        names = ", ".join(
            f"<code>{escape(str(row.get('test_name', '?')))}</code> {format_duration(row['duration_ms'])}"
            for row in slowest
        )
        section += f'<p class="meta">Slowest: {names}</p>\n'
    return section


def _body(envelope: dict[str, Any], base_dir: Path | None) -> str:
    """The results table: every test conducted when the envelope lists them, else its findings."""
    test_results = envelope.get("test_results") or []
    if test_results:
        # Every test conducted, filterable by status -- an analyzer opts in
        # simply by populating this field; no new HTML to write. Supersedes
        # the findings-only table below, since findings is a subset of this.
        kind, rows = normalize_test_results(test_results, with_links=True)
        if kind == "tests":
            # Evidence (index 5) and report_link (index 6) are both additive
            # columns -- present only when some row actually carries one, so
            # an analyzer with neither (pql-test today) renders exactly as
            # it did before either column existed. See
            # `_render_test_results_table` for the four combinations.
            return _render_test_results_table(rows, base_dir)
        if any(row[5] for row in rows):  # RDL's and notebook's guidance links; other analyzers carry none
            return _filterable_table((*_RULE_STATUS_HEADERS, "Learn more"), rows, class_index=1, status_index=4,
                                     msg_index=3, renderers={5: guidance_cell})
        return _filterable_table(_RULE_STATUS_HEADERS, [row[:5] for row in rows], class_index=1, status_index=4,
                                 msg_index=3)
    kind, rows = normalize_findings(envelope.get("findings") or [])
    if not rows:
        return '<p class="none">No findings.</p>'
    if kind == "tests":
        return _table(_TEST_HEADERS, rows, class_index=4)
    return _table(_RULE_HEADERS, rows, class_index=1)


def render_report(
    envelope: dict[str, Any], base_dir: Path | None = None, *, before: str = "", after: str = "", style: str = "",
    table: str | None = None, subject: str = "",
) -> str:
    """Return a complete, self-contained HTML report for ``envelope``.

    Deterministic given the same ``base_dir``: the same envelope always
    renders the same bytes. No timestamp is stamped into the page — the
    envelope already records ``duration_ms``, and a generation time would
    make two reports for the same run differ for no reason a reader
    benefits from. ``base_dir`` is the directory the report itself will
    live in -- the one piece of filesystem context this otherwise-pure
    function needs, so evidence links (Playwright's screenshots/logs) can
    resolve relative to the report the same way `render_index`'s links
    resolve relative to the index; omit it and a `test_results` row that
    happens to carry evidence links with an absolute path instead.
    ``before``/``after`` wrap the results table, ``style`` extends the
    stylesheet and ``table`` replaces the one rendered from the envelope,
    for an analyzer whose page builds its own rows (PBIR). ``subject``
    names what was tested in place of ``artifact_path``, for a deployed
    item whose envelope path is a results folder, not a source folder.
    """
    analyzer = str(envelope.get("analyzer", "analyzer"))
    analyzer = _COMMAND_NAMES.get(analyzer, analyzer)
    artifact = subject or str(envelope.get("artifact_path", ""))
    status = str(envelope.get("status", ""))
    message = str(envelope.get("message", ""))
    body = table if table is not None else _body(envelope, base_dir)

    meta = f"<code>{escape(artifact)}</code> — status: {escape(status)}"
    # Run time comes from the envelope, never from render time: a report
    # regenerated from a stored envelope must not claim a different moment
    # than the original. Labelled UTC because a bare timestamp invites the
    # reader to assume local.
    started_at = str(envelope.get("started_at", ""))
    if started_at:
        meta += f" — run {escape(started_at)} UTC"
    duration_ms = envelope.get("duration_ms")
    if isinstance(duration_ms, (int, float)) and duration_ms:
        meta += f" in {duration_ms / 1000:.1f}s"
    if message:
        meta += f" — {escape(message)}"

    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(analyzer)} — {escape(artifact)}</title>\n"
        f"<style>{_STYLE}{style}</style>\n</head>\n<body>\n"
        f"<h1>fab-test {escape(analyzer)}</h1>\n"
        f'<p class="meta">{meta}</p>\n'
        f"{_timing_section(envelope)}"
        f"{before}{body}\n{after}"
        "</body>\n</html>\n"
    )


def write_report(envelope: dict[str, Any], path: Path | str) -> Path:
    """Render ``envelope`` and write it to ``path``, creating parent directories."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_report(envelope, base_dir=target.parent), encoding="utf-8")
    return target


INDEX_FILENAME = "index.html"

_TRUTHY = {"1", "true", "yes", "on"}


def resolve_report(args: Any, file_config: dict[str, Any] | None = None) -> bool:
    """Resolve whether reports are on, via the centralized precedence chain.

    ``--report`` / ``--no-report`` > ``ANALYZER_REPORT`` > config file >
    default. Lives here rather than in `fab_test.py` so the summary module
    can ask the same question without importing the CLI, which would be a
    cycle. Default False: generation is opt-in.

    ``--open-report`` auto-enables this (Open Report Flag epic) so passing
    it alone is never a silent no-op; the explicit ``--no-report
    --open-report`` conflict is refused earlier, by `open_report_conflict`,
    so this never has to choose between them.
    """
    from ._config import resolve_setting

    config = file_config if file_config is not None else getattr(args, "file_config", None)
    value, _origin = resolve_setting(
        "report",
        cli_value=getattr(args, "report", None),
        env_var="ANALYZER_REPORT",
        file_config=config or {},
        packaged_default=False,
    )
    resolved = value.strip().lower() in _TRUTHY if isinstance(value, str) else bool(value)
    return resolved or resolve_open_report(args, config)


def resolve_open_report(args: Any, file_config: dict[str, Any] | None = None) -> bool:
    """Resolve whether to open the produced report in the browser.

    ``--open-report`` > ``ANALYZER_OPEN_REPORT`` > config file > default,
    mirroring `resolve_report`'s own precedence chain. Default False:
    opening is opt-in, same as report generation itself.
    """
    from ._config import resolve_setting

    config = file_config if file_config is not None else getattr(args, "file_config", None)
    value, _origin = resolve_setting(
        "open_report",
        cli_value=getattr(args, "open_report", None),
        env_var="ANALYZER_OPEN_REPORT",
        file_config=config or {},
        packaged_default=False,
    )
    if isinstance(value, str):
        return value.strip().lower() in _TRUTHY
    return bool(value)


def open_report_conflict(args: Any) -> str | None:
    """Return a refusal message when `--no-report` and `--open-report` both apply.

    `--open-report` implies `--report` (see `resolve_report`), so an
    explicit `--no-report` alongside it is a real contradiction rather than
    something to silently resolve one way or the other.
    """
    if getattr(args, "open_report", None) and getattr(args, "report", None) is False:
        return (
            "--no-report and --open-report conflict: --open-report requires "
            "a report to open. Drop --no-report or --open-report."
        )
    return None


def _is_ci() -> bool:
    """Same check `fab_test_execution.py`/`_analyzer_tool_bootstrap.py` already use.

    Not imported from either -- both import `_report_html` already, and
    this module has no reason to import the CLI layer back. Consolidating
    the (now four) copies is a real but separate cleanup (see the Open
    Report Flag epic's overview).
    """
    return bool(os.environ.get("GITHUB_ACTIONS") or os.environ.get("CI"))


def open_report_in_browser(path: Path | str) -> bool:
    """Open ``path`` in the default browser, or print it when that's not possible.

    Never raises: a convenience failing must not fail the run, matching
    `attach_report`'s own contract. Skips opening a path that doesn't exist
    on disk (report generation failed upstream -- the caller already prints
    that failure) and CI, where nothing has a display to open onto; in both
    the CI case and a browser that fails to open, falls back to printing
    the path so it is never silently lost. Returns whether a browser was
    actually launched.
    """
    target = Path(path)
    if not target.exists():
        return False
    if _is_ci():
        print(f"  Report: {target}")
        return False
    try:
        opened = webbrowser.open(target.resolve().as_uri())
    except Exception:  # noqa: BLE001 -- a convenience failing must not fail the run
        opened = False
    if not opened:
        print(f"  Report: {target}")
    return opened


def _format_run_metadata(metadata: dict[str, str]) -> str:
    """Return the escaped 'who/when/where' line for the index header.

    Absent fields (no git checkout, no CI env vars) render as an em-dash
    rather than an empty cell -- a blank reads as a bug, a placeholder
    reads as "not available here".
    """
    generated_at = metadata.get("generated_at") or ""
    actor = escape(metadata.get("actor") or "—")
    branch = escape(metadata.get("branch") or "—")
    commit = metadata.get("commit") or ""
    commit_short = escape(commit[:7]) if commit else "—"
    when = f"Generated {escape(generated_at)} UTC — " if generated_at else ""
    return f"{when}{actor} on {branch} @ {commit_short}"


def render_index(
    rows: list[dict[str, Any]],
    base_dir: Path,
    metadata: dict[str, str] | None = None,
    run_summary: str = "",
) -> str:
    """Render the per-run index linking every report and envelope.

    Takes the same rows the aggregate summary prints, so the two cannot
    report different counts for one run -- there is no second pass over
    the envelopes to disagree with.

    Links are relative to ``base_dir`` (where the index is written) so the
    page keeps working when the results directory is moved or downloaded
    as a CI artifact.

    ``metadata`` (generated_at/actor/branch/commit) is optional and
    rendered verbatim -- gathering it is `write_index`'s job, not this
    function's, so the same input here always renders the same bytes.
    """

    def _link(path: str | None) -> str:
        if not path:
            return '<span class="none">—</span>'
        try:
            href = Path(path).resolve().relative_to(base_dir.resolve()).as_posix()
        except ValueError:
            href = Path(path).as_posix()
        return f'<a href="{escape(href)}">{escape(Path(path).name)}</a>'

    def _detail(text: str | None) -> str:
        return f'<div class="msg">{escape(text)}</div>' if text else ""

    # Duration and the run line come from the rows and ``run_summary`` (the
    # run manifest's timing), never from the clock here, so this stays pure.
    has_duration = any(r.get("duration_ms") is not None for r in rows)
    body = []
    for r in rows:
        css = _row_class(r.get("status"))
        attr = f' class="{css}"' if css else ""
        body.append(
            f"<tr{attr}>"
            f"<td>{escape(str(r.get('analyzer', '')))}</td>"
            f"<td>{escape(str(r.get('artifact', '')))}{_detail(r.get('detail'))}</td>"
            f"<td class=\"sev\">{escape(str(r.get('status', '')))}</td>"
            f"<td>{escape(str(r.get('errors', 0)))}</td>"
            f"<td>{escape(str(r.get('warnings', 0)))}</td>"
            f"<td>{_link(r.get('report_path'))}</td>"
            f"<td>{_link(r.get('output_path'))}</td>"
            + (f'<td class="num">{escape(format_duration(r.get("duration_ms")))}</td>' if has_duration else "")
            + "</tr>"
        )
    headers = ("Analyzer", "Artifact", "Status", "Errors", "Warnings", "Report", "Envelope") + (
        ("Duration",) if has_duration else ()
    )
    head = "".join(f"<th>{escape(h)}</th>" for h in headers)
    totals_errors = sum(int(r.get("errors", 0) or 0) for r in rows)
    totals_warnings = sum(int(r.get("warnings", 0) or 0) for r in rows)
    run_meta_line = (
        f'<p class="meta run-meta">{_format_run_metadata(metadata)}</p>\n' if metadata else ""
    )
    run_timing_line = f'<p class="meta run-timing">⏱ {escape(run_summary)}</p>\n' if run_summary else ""

    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "<title>fab-test run</title>\n"
        f"<style>{_STYLE}</style>\n</head>\n<body>\n"
        "<h1>fab-test run</h1>\n"
        f"{run_meta_line}"
        f'<p class="meta">{totals_errors} error(s), {totals_warnings} warning(s) '
        f"across {len(rows)} artifact(s)</p>\n"
        f"{run_timing_line}"
        f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>\n"
        "</body>\n</html>\n"
    )


def _collect_run_metadata() -> dict[str, str]:
    """Gather the index's 'who/when/where' -- the IO half `render_index` avoids.

    ``git_context()`` already degrades to empty strings outside a git
    checkout and with no CI env vars set, so this never raises; the empty
    strings become the index's "—" placeholders.
    """
    ctx = git_context()
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "actor": ctx.get("actor", ""),
        "branch": ctx.get("branch", ""),
        "commit": ctx.get("commit", ""),
    }


def write_index(
    rows: list[dict[str, Any]],
    output_dir: Path | str,
    metadata: dict[str, str] | None = None,
    run_summary: str = "",
) -> Path | None:
    """Write the per-run index under ``output_dir``. Never raises.

    Gathers run metadata (timestamp, git identity) itself when ``metadata``
    is not supplied -- the one call site that needs the real clock and the
    real repository, so `render_index` can stay a pure function of its
    arguments.
    """
    base = Path(output_dir)
    target = base / INDEX_FILENAME
    run_metadata = metadata if metadata is not None else _collect_run_metadata()
    try:
        base.mkdir(parents=True, exist_ok=True)
        target.write_text(render_index(rows, base, metadata=run_metadata, run_summary=run_summary), encoding="utf-8")
    except (OSError, ValueError, TypeError) as exc:
        print(f"::warning::could not write {target}: {exc}", file=sys.stderr)
        return None
    return target


def report_enabled() -> bool:
    """Whether report generation is switched on for this run.

    Reads ``ANALYZER_REPORT``, set by `fab-test` when ``--report`` resolves
    true — the same channel as ``ANALYZER_VERBOSITY`` and
    ``ANALYZER_OUTPUT_MODE``, so no command builder needs a new argument.

    Off by default, deliberately: generation is opt-in so no existing run
    gets slower and no pipeline starts collecting artifacts it did not ask
    for.
    """
    return os.environ.get("ANALYZER_REPORT", "").strip().lower() in _TRUTHY


def attach_report(envelope: dict[str, Any], envelope_path: Path | str, *, subject: str = "") -> None:
    """Render a report beside ``envelope_path`` and record it on the envelope.

    A no-op unless generation is enabled, and a no-op when the envelope
    already carries ``native_html_output_path`` — that means the wrapper
    wrote its own page (PBIR's, which frames PBIR Inspector's ``TestRun.html``),
    which is richer than anything rendered from the envelope and must not
    be overwritten. ``subject`` is passed to `render_report`.

    Never raises. A report is a convenience, so a failure to render one is
    reported and swallowed rather than turned into a failed build: exit
    codes belong to findings, not to presentation.
    """
    if not report_enabled() or envelope.get("native_html_output_path"):
        return
    target = Path(envelope_path).parent / "report.html"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(render_report(envelope, base_dir=target.parent, subject=subject), encoding="utf-8")
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
        print(f"::warning::could not render report for {target}: {exc}", file=sys.stderr)
        return
    envelope["native_html_output_path"] = str(target)

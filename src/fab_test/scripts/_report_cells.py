"""Link cells for the HTML report: Playwright evidence, report deep links and rule guidance links.

Split out of ``_report_html`` (module budget). Each function renders one
table cell's inner HTML from one row value, escaping everything it shows.
"""

from __future__ import annotations

import os
from html import escape
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


def _evidence_link(label: str, path_str: str, base_dir: Path | None) -> str:
    """One evidence link, relative to ``base_dir`` (the report's own directory).

    Evidence (Playwright's screenshot/console/network files) lives under a
    sibling directory of the report, not a descendant of it, so this uses
    ``os.path.relpath`` rather than ``Path.relative_to`` (which only
    resolves an ancestor relationship) -- the same distinction that would
    make `render_index`'s `_link` fail here too if it were reused as-is.
    """
    try:
        href = (
            Path(os.path.relpath(str(Path(path_str).resolve()), start=str(base_dir.resolve()))).as_posix()
            if base_dir is not None
            else Path(path_str).as_posix()
        )
    except ValueError:
        href = Path(path_str).as_posix()
    return f'<a href="{escape(href)}">{escape(label)}</a>'


def report_link_cell(link: Any) -> str:
    """Render a row's ``{label, href}`` deep link to the live report page/bookmark.

    Unlike evidence (a sibling file on disk), ``href`` is an external,
    already-absolute URL -- no ``base_dir``-relative resolution applies.
    """
    if not link or not link.get("href"):
        return ""
    href = escape(link["href"])
    label = escape(link.get("label") or link["href"])
    return f'<a href="{href}" target="_blank" rel="noopener noreferrer">{label}</a>'


# Slug words shown in capitals or respelled when a guidance link's label is built from its URL.
_LABEL_WORDS = {
    **{word: word.upper() for word in ("akv", "api", "bi", "dax", "ds", "ide", "json", "oom", "pdf", "rdl", "rls",
                                       "sql", "ssrs", "udf", "xml")},
    **{word: word.capitalize() for word in ("azure", "builder", "fabric", "git", "power", "server", "services",
                                            "spark")},
    "donts": "don'ts", "i": "I", "intellisense": "IntelliSense", "notebookutils": "NotebookUtils",
    "rscustomdaxfilter": "RSCustomDaxFilter",
}
_LABEL_PHRASES = {"report Builder": "Report Builder", "reporting Services": "Reporting Services",
                  "key vault": "Key Vault", "built in": "built-in"}
# Hosts whose links are labeled with the tool they document, so a reader knows the link leaves Learn.
_LABEL_HOSTS = {"docs.astral.sh": "Ruff: "}


def _guidance_label(url: str) -> str:
    """A readable label for a guidance link: its section anchor, else its page slug (``#udf-best-practices``
    reads ``UDF best practices``)."""
    parts = urlsplit(url)
    slug = parts.fragment or parts.path.rstrip("/").rsplit("/", 1)[-1]
    text = " ".join(_LABEL_WORDS.get(word, word) for word in slug.lower().split("-") if word)
    for phrase, spelled in _LABEL_PHRASES.items():
        text = text.replace(phrase, spelled)
    if not text:
        return url
    tool = _LABEL_HOSTS.get(parts.hostname or "")
    return tool + text if tool else text[:1].upper() + text[1:]


def guidance_cell(urls: Any) -> str:
    """A rule's ``source_urls`` as links, one per line; anything that isn't http(s) stays plain text."""
    cells = []
    for url in urls or ():
        if urlsplit(str(url)).scheme in {"http", "https"}:
            cells.append(f'<a href="{escape(str(url))}" target="_blank" rel="noopener noreferrer">'
                         f"{escape(_guidance_label(str(url)))}</a>")
        else:
            cells.append(escape(str(url)))
    return "<br>".join(cells)


def evidence_cell(evidence: Any, base_dir: Path | None) -> str:
    """Render a row's evidence dict (``{label: path}``) as space-joined links."""
    if not evidence:
        return ""
    return " ".join(
        _evidence_link(label, path_str, base_dir)
        for label, path_str in evidence.items()
        if path_str
    )

"""The `fab-test rules` sub-parser (Rules Catalog epic).

Its own module because fab_test_parser.py sits at its size ceiling, whose
note asks the next addition to extract a builder instead.
"""

from __future__ import annotations

import argparse

from ._fab_test_context import _PYPROJECT_CONFIG, RESULTS_ROOT


def add_rules_parser(subs: argparse._SubParsersAction) -> None:
    help_text = "List every rule fab-test checks, as this project's config leaves them"
    rules_p = subs.add_parser("rules", help=help_text, description=help_text)
    rules_p.add_argument(
        "rules_analyzer",
        nargs="?",
        default=None,
        metavar="ANALYZER",
        help="Only this analyzer's rules (e.g. rdl, bpa, a11y); omit for all",
    )
    rules_p.add_argument("--search", default="", metavar="TEXT", help="Only rules whose ID, name or description "
                         "contains TEXT, ignoring case")
    rules_p.add_argument("--severity", choices=["error", "warning", "info"], default=None,
                         help="Only rules at this severity, after config")
    rules_p.add_argument("--all", action="store_true", dest="include_all",
                         help="Also list rules that won't run: turned off, or planned")
    rules_p.add_argument("-q", "--quiet", action="store_true", help="Print only the count line")
    rules_p.add_argument(
        "--format",
        choices=["text", "json"],
        default=_PYPROJECT_CONFIG.get("format", "text"),
        dest="output_format",
        help="Output format (default: text)",
    )
    page = rules_p.add_mutually_exclusive_group()
    page.add_argument("--report", action="store_true", dest="report", default=None,
                      help="Also write every rule to a searchable, filterable page, OUTPUT_DIR/rules.html")
    page.add_argument("--no-report", action="store_false", dest="report", help="Don't write the page (the default)")
    rules_p.add_argument("--open-report", action="store_true", dest="open_report", default=None,
                         help="Write the page and open it in the default browser; prints its path under CI "
                         "[env: ANALYZER_OPEN_REPORT]")
    rules_p.add_argument(
        "--output-dir",
        default=str(_PYPROJECT_CONFIG.get("output_dir", RESULTS_ROOT)),
        metavar="DIR",
        help=f"Where --report writes rules.html (default: {RESULTS_ROOT})",
    )
    # apply_verbosity_default reads -v beside -q; `rules` has no more detail to give.
    rules_p.set_defaults(verbose=0)

"""Whether each notebook rule could be checked, from what the scan saw.

Ported from the user's standalone checker (Notebook Hygiene epic). A rule is
``applicable`` when its target was found and read, ``not_applicable`` when the
target is absent, and ``unknown`` when unparsed, unanalyzed or dynamic code
may hide it. The report turns ``applicable`` with no finding into ``passed``
and the other two into ``skipped`` with the reason, never ``passed``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

from ._notebook_checks import Facts

APPLICABLE, NOT_APPLICABLE, UNKNOWN = "applicable", "not_applicable", "unknown"
_NO_CODE = (NOT_APPLICABLE, "No executable code cells were found.")


class RuleApplicability(NamedTuple):
    rule: str
    status: str
    reason: str


def _configure(facts: Facts) -> tuple[str, str]:
    if facts.configure_seen:
        return APPLICABLE, "A %%configure cell was found."
    if facts.incomplete:
        return UNKNOWN, "Unanalyzed code may contain a %%configure cell."
    return NOT_APPLICABLE, "No %%configure cell was found."


def _syntax(facts: Facts) -> tuple[str, str]:
    if not facts.code_seen:
        return _NO_CODE
    if facts.unanalyzed:
        return UNKNOWN, "Some code was not analyzed as Python."
    return APPLICABLE, "Code cells were checked for Python syntax."


def _coverage(facts: Facts) -> tuple[str, str]:
    return (APPLICABLE, "Executable code was checked for analysis limitations.") if facts.code_seen else _NO_CODE


def _markdown(facts: Facts) -> tuple[str, str]:
    if facts.markdown_seen:
        return APPLICABLE, "Markdown cells were found."
    return NOT_APPLICABLE, "No Markdown cells were found."


def _git_markdown(facts: Facts) -> tuple[str, str]:
    if facts.git_markdown:
        return APPLICABLE, "Fabric Git-source Markdown cells were found."
    return NOT_APPLICABLE, "No Fabric Git-source Markdown cells were found."


def _python(facts: Facts) -> tuple[str, str]:
    if not facts.code_seen:
        return _NO_CODE
    if facts.incomplete:
        return UNKNOWN, "Some code was not fully analyzed."
    return APPLICABLE, "Python code was inspected for this pattern."


def _spark(facts: Facts) -> tuple[str, str]:
    if facts.spark_used:
        return APPLICABLE, "Recognizable Spark usage was found; analysis may be incomplete."
    if facts.incomplete:
        return UNKNOWN, "Unanalyzed or dynamic code may contain Spark usage."
    return NOT_APPLICABLE, "No recognizable Spark usage was found; aliases may be missed."


_DECIDERS: dict[str, Callable[[Facts], tuple[str, str]]] = {
    "NB-01": _configure,
    "NB-02": _syntax,
    "NB-03": _coverage,
    "NB-04": _markdown,
    "NB-05": _git_markdown,
    "NB-06": _python,
    "NB-07": _python,
    "SPK-01": _spark,
    "SPK-02": _spark,
    "SPK-03": _spark,
    "SPK-04": _spark,
}


def applicability(rule: str, facts: Facts) -> RuleApplicability:
    """``rule``'s status and reason; ``unknown`` for a catalog rule fab-test has no check for."""
    decide = _DECIDERS.get(rule)
    if decide is None:
        return RuleApplicability(rule, UNKNOWN, "fab-test has no check for this rule.")
    return RuleApplicability(rule, *decide(facts))

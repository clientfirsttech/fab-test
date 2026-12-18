"""a11y's checks in `fab-test rules`, read from the installed pbir-a11y (Rules Catalog epic, decision 2).

pbir-a11y keeps its categories inside the tool, so `fab-test rules` asks it
with `explain`. It never installs the tool to ask: when pbir-a11y isn't
already here, the list says so in one line instead. The text below was
recorded from the real v0.6.0 (`tests/fixtures/a11y-explain-0.6.0/`).

    pytest tests/test_a11y_rules.py
"""

import subprocess
from pathlib import Path

import pytest

from fab_test.scripts._a11y_rules import a11y_rules, parse_category, parse_category_names

pytestmark = pytest.mark.a11y

RECORDED = Path(__file__).parent / "fixtures" / "a11y-explain-0.6.0"


def _recorded(name):
    return (RECORDED / f"{name}.txt").read_text(encoding="utf-8")


def _recorded_tool(argv):
    """Answer an `explain` call the way v0.6.0 did."""
    category = argv[3] if len(argv) > 3 else "_list"
    return _recorded(category)


def _installed():
    return ("node", "cli.js", "0.6.0")


def test_given_the_category_list_should_return_every_name_in_order():
    names = parse_category_names(_recorded("_list"))

    assert names == ["contrast", "colourblind", "altText", "clutter", "pageTitles", "visualTitles",
                     "axisTitles", "fontScaling", "tabOrder", "targetSize", "customVisuals"]


def test_given_text_with_no_category_list_should_refuse_it():
    with pytest.raises(ValueError, match="category list"):
        parse_category_names("pbir-a11y 0.7.0\nUsage: pbir-a11y [options]\n")


def test_given_a_category_with_a_wcag_reference_should_return_summary_and_reference():
    summary, wcag = parse_category("contrast", _recorded("contrast"))

    assert summary.startswith("Text and non-text contrast against its background.")
    assert wcag == "WCAG 1.4.3, 1.4.11"


def test_given_a_category_without_a_reference_should_return_an_empty_reference():
    summary, wcag = parse_category("clutter", _recorded("clutter"))

    assert summary.startswith("Estimates visual density per page.") and wcag == ""


def test_given_text_about_another_category_should_refuse_it():
    with pytest.raises(ValueError, match="contrast"):
        parse_category("contrast", _recorded("clutter"))


def test_given_the_installed_tool_should_list_one_rule_per_category():
    result = a11y_rules(locate=_installed, run=_recorded_tool)

    assert result.problem == ""
    assert [rule.id for rule in result.rules] == parse_category_names(_recorded("_list"))


def test_given_a_category_row_should_describe_it_as_a_report_check_with_per_finding_severity():
    rule = {rule.id: rule for rule in a11y_rules(locate=_installed, run=_recorded_tool).rules}["contrast"]

    assert (rule.analyzer, rule.artifact_type, rule.severity, rule.state, rule.origin) == (
        "a11y", "Report", "per finding", "on", "pbir-a11y 0.6.0")
    assert rule.category == "WCAG 1.4.3, 1.4.11"
    assert rule.description.startswith("Text and non-text contrast")
    assert rule.name == "Text and non-text contrast against its background."


def test_given_the_tool_is_not_installed_should_never_run_it_and_say_so_once():
    calls = []

    result = a11y_rules(locate=lambda: None, run=lambda argv: calls.append(argv) or "")

    assert (result.rules, calls) == ([], [])
    assert "isn't installed" in result.problem and "fab-test doctor" in result.problem


@pytest.mark.parametrize(
    "failure",
    [OSError("node vanished"), subprocess.TimeoutExpired(["node"], 15),
     subprocess.CalledProcessError(2, ["node"])],
    ids=["os-error", "timeout", "non-zero-exit"],
)
def test_given_explain_failing_should_list_nothing_from_it_and_say_why(failure):
    def run(argv):
        raise failure

    result = a11y_rules(locate=_installed, run=run)

    assert result.rules == [] and "couldn't read pbir-a11y's checks" in result.problem


def test_given_one_category_that_cannot_be_parsed_should_list_none_rather_than_part():
    def run(argv):
        return "unexpected\n" if argv[3:] == ["tabOrder"] else _recorded_tool(argv)

    result = a11y_rules(locate=_installed, run=run)

    assert result.rules == [] and "tabOrder" in result.problem


@pytest.mark.integration
def test_given_the_real_pinned_tool_installed_should_list_its_categories():
    from fab_test.scripts._a11y_rules import locate_installed

    if locate_installed() is None:
        pytest.skip("pbir-a11y or Node isn't installed here")

    result = a11y_rules()

    assert result.problem == "" and len(result.rules) == len(parse_category_names(_recorded("_list")))

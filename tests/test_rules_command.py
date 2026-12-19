"""`fab-test rules`: every rule fab-test checks, in the console (Rules Catalog epic, task "fab-test rules command").

The selection, count line and table are tested as functions on synthetic
rules; the command's exit codes, -q, --format json and help are tested
through the installed console script. CLI tests name `rdl` where they can,
so they never wait on pbir-a11y.

    pytest tests/test_rules_command.py
"""

import json
import subprocess

import pytest

from fab_test.scripts._a11y_rules import ToolRules
from fab_test.scripts._rules_catalog import CatalogRule
from fab_test.scripts._rules_command import count_line, gather_rules, rules_table, select_rules

pytestmark = pytest.mark.fab_test


def _rule(rule_id, analyzer="rdl", severity="warning", state="on", name=None, description="", packaged=None):
    return CatalogRule(
        analyzer=analyzer, artifact_type="Paginated report", id=rule_id, name=name or f"{rule_id} name",
        category="", severity=severity, packaged_severity=packaged or severity, state=state, origin="packaged",
        description=description,
    )


def _cli(*argv, env=None):
    return subprocess.run(["fab-test", *argv], capture_output=True, text=True, encoding="utf-8", env=env,
                          check=False)


# -- selection ---------------------------------------------------------------


def test_given_no_filters_should_keep_only_rules_that_will_run():
    catalog = [_rule("ON"), _rule("OFF", state="off (config)"), _rule("PLAN", state="planned")]

    assert [rule.id for rule in select_rules(catalog)] == ["ON"]


def test_given_all_should_keep_off_and_planned_rules_too():
    catalog = [_rule("ON"), _rule("OFF", state="off (packaged)"), _rule("PLAN", state="planned")]

    assert [rule.id for rule in select_rules(catalog, include_all=True)] == ["ON", "OFF", "PLAN"]


def test_given_an_analyzer_should_keep_only_its_rules():
    catalog = [_rule("R1"), _rule("B1", analyzer="bpa")]

    assert [rule.id for rule in select_rules(catalog, analyzer="bpa")] == ["B1"]


def test_given_a_search_should_match_id_name_or_description_ignoring_case():
    catalog = [_rule("VISUAL-01"), _rule("X2", name="Hidden Visual check"), _rule("X3", description="every VISUAL"),
               _rule("X4", name="Parameters")]

    assert [rule.id for rule in select_rules(catalog, search="visual")] == ["VISUAL-01", "X2", "X3"]


def test_given_a_severity_should_keep_only_rules_at_that_severity_now():
    catalog = [_rule("E1", severity="error"), _rule("W1", severity="warning", packaged="error"),
               _rule("A1", analyzer="a11y", severity="per finding")]

    assert [rule.id for rule in select_rules(catalog, severity="error")] == ["E1"]


# -- count line and table ----------------------------------------------------


def test_given_a_catalog_should_count_rules_by_state_whatever_is_shown():
    catalog = [_rule("A"), _rule("B"), _rule("C", state="off (config)"), _rule("D", state="off (packaged)"),
               _rule("E", state="planned")]

    assert count_line(catalog, shown=2) == "Showing 2 of 5 rules: 2 on, 2 off, 1 planned."


def test_given_a_rule_whose_severity_config_changed_should_show_the_packaged_one_beside_it():
    table = rules_table([_rule("R1", severity="error", packaged="warning")], width=100)

    assert "error (was warning)" in table


def test_given_a_long_name_on_a_narrow_terminal_should_wrap_it_without_losing_words():
    name = "Every subreport passes each mandatory parameter its child report declares, named as the child names it"

    table = rules_table([_rule("SUB-03", name=name)], width=80)

    assert all(len(line) <= 80 for line in table.splitlines())
    assert " ".join(table.split()).count("mandatory") == 1 and "declares" in table


def test_given_the_table_should_have_the_console_columns_in_order():
    header = rules_table([_rule("R1")], width=100).splitlines()[1]

    assert [cell.strip() for cell in header.strip("│").split("│")] == ["Analyzer", "ID", "Name", "Severity", "State"]


def _column(table, index):
    """The cell text of one column, a list per table line below the header rule (borders dropped)."""
    body = [line for line in table.splitlines()[3:] if line.startswith("│")]
    return [line.strip("│").split("│")[index].strip() for line in body]


_LONG_ID = "AVOID_BI-DIRECTIONAL_RELATIONSHIPS_AGAINST_HIGH-CARDINALITY_COLUMNS"


def test_given_a_long_rule_id_should_break_it_only_after_an_underscore_or_hyphen():
    table = rules_table([_rule(_LONG_ID, analyzer="bpa")], width=120)

    pieces = [piece for piece in _column(table, 1) if piece]
    assert "".join(pieces) == _LONG_ID
    assert len(pieces) > 1 and all(piece[-1] in "_-" for piece in pieces[:-1])


def test_given_an_80_column_terminal_should_fit_the_table_within_it():
    rules = [_rule(_LONG_ID, analyzer="bpa", name="[Performance] Avoid bi-directional relationships"),
             _rule("ACC-01", analyzer="fabric_app")]

    table = rules_table(rules, width=80)

    assert max(len(line) for line in table.splitlines()) <= 80


def test_given_rules_of_one_analyzer_should_name_it_on_the_first_row_of_its_group_only():
    rules = [_rule("A1", analyzer="bpa"), _rule("A2", analyzer="bpa"), _rule("R1"), _rule("R2")]

    assert _column(rules_table(rules, width=120), 0) == ["bpa", "", "rdl", ""]


# -- gathering ---------------------------------------------------------------


def test_given_a_catalog_analyzer_should_not_ask_any_tool():
    asked = []

    catalog, problems = gather_rules("rdl", {}, readers={"a11y": lambda: asked.append(1) or ToolRules()})

    assert asked == [] and problems == [] and {rule.analyzer for rule in catalog} == {"rdl"}


def test_given_no_analyzer_should_add_tool_rules_and_their_problems():
    a11y = ToolRules(rules=[_rule("contrast", analyzer="a11y", severity="per finding")])

    catalog, problems = gather_rules(None, {}, readers={"a11y": lambda: a11y})

    assert "contrast" in {rule.id for rule in catalog if rule.analyzer == "a11y"}
    assert problems == []


def test_given_every_tool_that_keeps_its_own_rules_should_have_a_reader():
    """A TOOL source with no reader would fail every `fab-test rules`; classify it NONE until one is written."""
    from fab_test.scripts._rules_catalog import RULE_SOURCES, TOOL
    from fab_test.scripts._rules_command import TOOL_READERS

    assert {name for name, source in RULE_SOURCES.items() if source.kind == TOOL} == set(TOOL_READERS)


def test_given_a_tool_that_cannot_list_should_pass_on_its_problem():
    catalog, problems = gather_rules("a11y", {}, readers={"a11y": lambda: ToolRules(problem="a11y: not here")})

    assert (catalog, problems) == ([], ["a11y: not here"])


# -- the command -------------------------------------------------------------


def test_given_fab_test_rules_for_one_analyzer_should_print_a_count_line_then_a_table():
    result = _cli("rules", "rdl")

    assert result.returncode == 0, result.stderr
    first = result.stdout.splitlines()[0]
    assert first.startswith("Showing ") and " rules: " in first
    assert "ACC-01" in result.stdout and "Analyzer" in result.stdout


def test_given_quiet_should_print_only_the_count_line():
    result = _cli("rules", "rdl", "-q")

    assert result.returncode == 0 and len(result.stdout.strip().splitlines()) == 1


def test_given_format_json_should_print_every_field_of_every_rule_and_nothing_else():
    result = _cli("rules", "rdl", "--all", "--format", "json")

    document = json.loads(result.stdout)
    assert {"analyzer", "artifact_type", "id", "name", "category", "severity", "packaged_severity", "state",
            "origin", "description", "learn_more", "disabled_reason"} <= set(document["rules"][0])
    assert "planned" in {rule["state"] for rule in document["rules"]}
    assert document["problems"] == []


def test_given_an_unknown_analyzer_should_exit_2_naming_the_valid_ones():
    result = _cli("rules", "rld")

    assert result.returncode == 2
    assert "rld" in result.stderr and "rdl" in result.stderr and "notebook" in result.stderr


def test_given_an_analyzer_with_no_rules_to_list_should_exit_2_saying_why():
    result = _cli("rules", "playwright")

    assert result.returncode == 2 and "test cases the user writes" in result.stderr


def test_given_pql_lint_in_either_spelling_should_exit_2_saying_pqlint_keeps_its_rules():
    hyphen, underscore = _cli("rules", "pql-lint"), _cli("rules", "pql_lint")

    assert (hyphen.returncode, underscore.returncode) == (2, 2) and hyphen.stderr == underscore.stderr
    assert "pql-lint has no rules to list: it runs pqlint, which keeps its rules to itself" in hyphen.stderr


def test_given_a_config_that_disables_a_rule_should_show_it_off_with_all(tmp_path):
    config = tmp_path / "fab-test.yml"
    config.write_text("rules:\n  rdl:\n    disable: {ACC-01: covered by our template}\n", encoding="utf-8")

    result = _cli("--config", str(config), "rules", "rdl", "--all", "--format", "json")

    states = {rule["id"]: rule["state"] for rule in json.loads(result.stdout)["rules"]}
    assert states["ACC-01"] == "off (config)"


def test_given_an_overlay_a_run_would_refuse_should_exit_2_with_the_same_message(tmp_path):
    config = tmp_path / "fab-test.yml"
    config.write_text("rules:\n  rdl:\n    disable: [NOPE-99]\n", encoding="utf-8")

    result = _cli("--config", str(config), "rules", "rdl")

    assert result.returncode == 2 and "NOPE-99" in result.stderr


def test_given_fab_test_help_should_list_the_rules_command_with_its_summary():
    help_text = " ".join(_cli("--help").stdout.split())  # argparse wraps the line at the terminal width

    assert "rules List every rule fab-test checks, as this project's config leaves them" in help_text

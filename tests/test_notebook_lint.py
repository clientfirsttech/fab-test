"""Rule applicability and the notebook rule catalog (Notebook Hygiene epic).

Applicability is the handoff's: each rule says whether it ``applicable``,
``not_applicable`` (its target was absent) or ``unknown`` (unparsed, unanalyzed
or dynamic code hides the answer). It is computed from what the checks saw, so
disabling one rule never changes another rule's status. The catalog supplies
every severity, the former ``FAB###`` ID and the source.

    pytest tests/test_notebook_lint.py
"""

import json

import pytest

from fab_test.scripts._metadata import NOTEBOOK_RULES, PACKAGED_METADATA
from fab_test.scripts._notebook_catalog import load_catalog
from fab_test.scripts._notebook_lint import analyze
from fab_test.scripts._notebook_source import load_notebook

pytestmark = pytest.mark.notebook

STARS = "*" * 20
SPARK = ("SPK-01", "SPK-02", "SPK-03", "SPK-04")

# The rule set's table (plan/notebook-rule-set.md): ID -> (former ID, severity).
RULE_SET = {
    "NB-01": ("FAB001", "error"),
    "NB-02": ("FAB002", "error"),
    "NB-03": ("FAB003", "warning"),
    "NB-04": ("FAB004", "warning"),
    "NB-05": ("FAB005", "warning"),
    "NB-06": ("FAB105", "warning"),
    "NB-07": ("FAB106", "warning"),
    "SPK-01": ("FAB101", "warning"),
    "SPK-02": ("FAB102", "warning"),
    "SPK-03": ("FAB103", "warning"),
    "SPK-04": ("FAB104", "warning"),
}


def _ipynb(tmp_path, *cells, metadata=None):
    data = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": metadata or {},
        "cells": [{"cell_type": kind, "metadata": {}, "source": source.splitlines(keepends=True)}
                  for kind, source in cells],
    }
    path = tmp_path / "sample.ipynb"
    path.write_text(json.dumps(data), encoding="utf-8")
    return load_notebook(path)


def _statuses(notebook, catalog=None):
    report = analyze(notebook, catalog if catalog is not None else load_catalog())
    return {entry.rule: entry.status for entry in report.applicability}


def _catalog_file(tmp_path, rules):
    path = tmp_path / "notebook-rules.json"
    path.write_text(json.dumps({"rules": rules}), encoding="utf-8")
    return path


# --- the catalog --------------------------------------------------------------------------------


def test_given_the_packaged_catalog_should_hold_the_rule_sets_eleven_rules_with_former_ids_and_severities():
    catalog = load_catalog()

    assert {rule["id"]: (rule["former"], rule["severity"]) for rule in catalog} == RULE_SET
    assert all(rule["status"] == "active" and rule["name"] and rule["source"] for rule in catalog)


def test_given_no_path_should_read_the_packaged_catalog():
    assert load_catalog() == load_catalog(PACKAGED_METADATA / NOTEBOOK_RULES)


# The Learn page and section that backs each rule's claim, checked by hand against the page. Fabric's Spark
# best practices series (spark-best-practices-overview) comes first wherever it covers a rule.
_LEARN = "https://learn.microsoft.com/en-us/"
_SOURCES = {
    "NB-01": ["fabric/data-engineering/spark-best-practices-development-monitoring#notebook-session-configuration",
              "fabric/data-engineering/author-execute-notebook#spark-session-configuration-magic-command"],
    "NB-02": ["fabric/data-engineering/author-execute-notebook#ide-style-intellisense",
              "fabric/data-engineering/troubleshoot-spark-code-runtime-errors#application-code-errors"],
    "NB-03": ["fabric/data-engineering/author-execute-notebook#magic-commands-in-a-notebook",
              "fabric/data-engineering/author-execute-notebook#use-multiple-languages"],
    "NB-04": ["fabric/data-engineering/author-execute-notebook#notebook-contents"],
    "NB-05": ["fabric/data-engineering/notebook-source-control-deployment#notebook-representation-in-git"],
    "NB-06": ["fabric/data-engineering/author-execute-notebook#designate-a-parameters-cell",
              "security/benchmark/azure/mcsb-v2-devops-security#ds-4"],
    "NB-07": ["fabric/data-engineering/spark-best-practices-development-monitoring#cicd-flow",
              "fabric/data-engineering/notebookutils/notebookutils-variable-library"],
    "SPK-01": ["fabric/data-engineering/spark-best-practices-basics#out-of-memory-oom-errors"],
    "SPK-02": ["fabric/data-engineering/spark-best-practices-basics#general-dos-and-donts"],
    "SPK-03": ["fabric/data-engineering/spark-best-practices-basics#udf-best-practices"],
    "SPK-04": ["fabric/data-engineering/spark-best-practices-basics#general-dos-and-donts"],
}


def test_given_every_rule_should_cite_the_microsoft_learn_section_behind_it():
    catalog = load_catalog()

    assert {rule["id"]: rule["source_urls"] for rule in catalog} == {
        rule_id: [_LEARN + path for path in paths] for rule_id, paths in _SOURCES.items()}
    assert all(rule["source"].startswith("MS Learn: ") for rule in catalog)


@pytest.mark.parametrize(
    ("rules", "problem"),
    [
        ([{"id": "NB-01"}, {"id": "NB-01"}], "duplicate"),
        ([{"id": "NB-01", "severity": "fatal"}], "severity"),
        ([{"id": "NB-01", "status": "draft"}], "status"),
        ([{"name": "no id"}], "string 'id'"),
        ("not a list", "'rules' list"),
    ],
)
def test_given_an_invalid_catalog_should_refuse_it_naming_the_problem(tmp_path, rules, problem):
    with pytest.raises(ValueError, match=problem):
        load_catalog(_catalog_file(tmp_path, rules))


def test_given_a_catalog_severity_should_be_the_findings_severity(tmp_path):
    catalog = [{"id": "NB-06", "severity": "error"}]

    findings = analyze(_ipynb(tmp_path, ("code", "eval(code)\n")), catalog).findings

    assert [(f.rule, f.severity) for f in findings] == [("NB-06", "error")]


@pytest.mark.parametrize("switch", [{"disabled": True}, {"status": "planned"}])
def test_given_a_disabled_or_planned_rule_should_drop_its_findings_and_its_applicability(tmp_path, switch):
    catalog = [{"id": "NB-06", "severity": "warning", **switch}, {"id": "NB-02", "severity": "error"}]

    report = analyze(_ipynb(tmp_path, ("code", "eval(code)\n")), catalog)

    assert report.findings == []
    assert [entry.rule for entry in report.applicability] == ["NB-02"]


def test_given_a_rule_disabled_should_leave_other_rules_status_as_it_was(tmp_path):
    """NB-03's hit still makes Spark `unknown` when NB-03 itself is switched off."""
    notebook = _ipynb(tmp_path, ("code", "%%sql\nSELECT 1\n"))
    catalog = [{**rule, "disabled": rule["id"] == "NB-03"} for rule in load_catalog()]

    assert _statuses(notebook, catalog)["SPK-01"] == _statuses(notebook)["SPK-01"] == "unknown"


def test_given_a_catalog_rule_with_no_check_should_report_it_unknown_not_applicable(tmp_path):
    report = analyze(_ipynb(tmp_path, ("code", "pass\n")), [{"id": "NB-99", "severity": "warning"}])

    assert [(e.rule, e.status) for e in report.applicability] == [("NB-99", "unknown")]
    assert report.applicability[0].reason


def test_given_the_catalog_order_should_list_applicability_in_it(tmp_path):
    report = analyze(_ipynb(tmp_path, ("code", "pass\n")), load_catalog())

    assert [entry.rule for entry in report.applicability] == list(RULE_SET)


# --- applicability ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("cells", "expected"),
    [
        ([("code", "value = 1\n")], "not_applicable"),
        ([("code", "spark.range(1)\n")], "applicable"),
        ([("code", "spark.range(1)\n"), ("code", "%%sql\nSELECT 1\n")], "applicable"),
        ([("code", "%%sql\nSELECT 1\n")], "unknown"),
        ([("code", "exec(code)\n")], "unknown"),
        ([("code", "def broken(:\n")], "unknown"),
    ],
    ids=["absent", "spark", "spark-and-sql", "sql-only", "dynamic", "broken"],
)
def test_given_spark_usage_absent_present_or_hidden_should_set_every_spark_rules_status(tmp_path, cells, expected):
    statuses = _statuses(_ipynb(tmp_path, *cells))

    assert [statuses[rule] for rule in SPARK] == [expected] * 4


@pytest.mark.parametrize("metadata", [{"language_info": {"name": "scala"}}, {"kernelspec": {"name": "scala"}}])
def test_given_a_non_python_kernel_should_not_claim_spark_rules_were_checked(tmp_path, metadata):
    statuses = _statuses(_ipynb(tmp_path, ("code", "val x = 1\n"), metadata=metadata))

    assert {statuses[rule] for rule in SPARK} == {"unknown"}


def test_given_plain_python_should_apply_the_code_rules_and_not_the_markdown_or_configure_rules(tmp_path):
    statuses = _statuses(_ipynb(tmp_path, ("code", "pass\n")))

    assert [statuses[r] for r in ("NB-01", "NB-04", "NB-05")] == ["not_applicable"] * 3
    assert [statuses[r] for r in ("NB-02", "NB-03", "NB-06", "NB-07")] == ["applicable"] * 4


def test_given_only_unanalyzed_code_should_leave_configure_syntax_and_dynamic_rules_unknown(tmp_path):
    statuses = _statuses(_ipynb(tmp_path, ("code", "%%sql\nSELECT 1\n")))

    assert [statuses[r] for r in ("NB-01", "NB-02", "NB-06", "NB-07")] == ["unknown"] * 4


def test_given_dynamic_code_that_parses_should_apply_nb02_but_leave_nb06_unknown(tmp_path):
    """Only code not read as Python (NB-03) makes syntax unknown; `exec` hides other patterns, not syntax."""
    statuses = _statuses(_ipynb(tmp_path, ("code", "exec(code)\n")))

    assert (statuses["NB-02"], statuses["NB-06"]) == ("applicable", "unknown")


def test_given_only_markdown_should_apply_nb04_alone(tmp_path):
    statuses = _statuses(_ipynb(tmp_path, ("markdown", "# Notes\n")))

    assert statuses["NB-04"] == "applicable"
    assert {statuses[r] for r in ("NB-02", "NB-03", "NB-05", "NB-06", "NB-07")} == {"not_applicable"}


def test_given_git_source_markdown_should_apply_nb05_and_ipynb_markdown_should_not(tmp_path):
    path = tmp_path / "notebook-content.py"
    path.write_text(f"# MARKDOWN {STARS}\n# # Notes\n", encoding="utf-8")

    assert _statuses(load_notebook(path))["NB-05"] == "applicable"
    assert _statuses(_ipynb(tmp_path, ("markdown", "# Notes\n")))["NB-05"] == "not_applicable"


def test_given_a_configure_cell_should_apply_nb01(tmp_path):
    assert _statuses(_ipynb(tmp_path, ("code", "%%configure\n{}\n")))["NB-01"] == "applicable"


def test_given_every_status_should_carry_a_reason(tmp_path):
    report = analyze(_ipynb(tmp_path, ("code", "spark.range(1)\n"), ("markdown", "\n")), load_catalog())

    assert len(report.applicability) == len(RULE_SET)
    assert all(entry.reason.endswith(".") for entry in report.applicability)

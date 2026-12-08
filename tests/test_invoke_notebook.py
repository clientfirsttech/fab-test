"""The notebook wrapper: envelope, test_results, exit codes (Notebook Hygiene epic).

Every notebook is a real ``.Notebook`` folder under tmp_path and every run is
the real wrapper, so the envelope is the one the CLI reads.

    pytest tests/test_invoke_notebook.py
"""

import argparse
import json

import pytest

from fab_test.scripts._notebook_catalog import load_catalog
from fab_test.scripts.invoke_notebook import run_notebook

pytestmark = [pytest.mark.notebook, pytest.mark.analyzers]

STARS = "*" * 20
CLEAN = f"# Fabric notebook source\n\n# CELL {STARS}\n\nvalue = 1\n"
LATE_CONFIGURE = (
    "# Fabric notebook source\n\n"
    f"# CELL {STARS}\n\nvalue = 1\n\n"
    f"# CELL {STARS}\n\n# MAGIC %%configure\n# MAGIC {{}}\n"
)


def _notebook(tmp_path, text, suffix=".py", name="Sales"):
    folder = tmp_path / f"{name}.Notebook"
    folder.mkdir()
    (folder / f"notebook-content{suffix}").write_text(text, encoding="utf-8")
    return folder


def _run(tmp_path, artifact, rules_path=""):
    output = tmp_path / "results" / "notebook" / "Sales" / "envelope.json"
    args = argparse.Namespace(artifact_path=str(artifact), rules_path=str(rules_path), output_path=str(output))
    code = run_notebook(args)
    return code, json.loads(output.read_text(encoding="utf-8"))


def _rows(envelope):
    return {row["rule"]: row for row in envelope["test_results"]}


def test_given_a_clean_notebook_should_pass_and_list_every_catalog_rule_once(tmp_path):
    code, envelope = _run(tmp_path, _notebook(tmp_path, CLEAN))

    assert code == 0
    assert (envelope["analyzer"], envelope["status"], envelope["findings"]) == ("notebook", "passed", [])
    assert [row["rule"] for row in envelope["test_results"]] == [rule["id"] for rule in load_catalog()]
    assert envelope["started_at"] and envelope["rules_file"].endswith("notebook-rules.json")


def test_given_a_rule_that_could_not_be_checked_should_skip_it_with_its_reason_never_pass_it(tmp_path):
    _, envelope = _run(tmp_path, _notebook(tmp_path, CLEAN))
    rows = _rows(envelope)

    assert (rows["NB-02"]["status"], rows["NB-06"]["status"]) == ("pass", "pass")
    assert rows["SPK-01"]["status"] == "skip"
    assert rows["SPK-01"]["message"] == "No recognizable Spark usage was found; aliases may be missed."
    assert rows["NB-04"]["message"] == "No Markdown cells were found."


def test_given_an_error_finding_should_fail_and_locate_it_by_cell_and_file_line(tmp_path, capsys):
    code, envelope = _run(tmp_path, _notebook(tmp_path, LATE_CONFIGURE))

    assert code == 1
    assert envelope["status"] == "failed"
    errors = [f for f in envelope["findings"] if f["severity"] == "error"]
    nb01 = next(rule for rule in load_catalog() if rule["id"] == "NB-01")
    assert errors == [{"rule": "NB-01", "severity": "error", "object": "cell 2, line 1 (notebook-content.py:9)",
                       "message": "%%configure comes after other code -- it applies only as the first cell a session "
                                  "runs, and a pipeline run fails; move it to the top",
                       "source_urls": nb01["source_urls"]}]
    assert _rows(envelope)["NB-01"]["status"] == "error"
    assert "::error::" in capsys.readouterr().err


def test_given_an_ipynb_finding_should_locate_it_by_cell_alone(tmp_path):
    path = tmp_path / "Sales.ipynb"
    cells = [{"cell_type": "code", "metadata": {}, "source": ["eval(x)\n"]}]
    path.write_text(json.dumps({"nbformat": 4, "metadata": {}, "cells": cells}), encoding="utf-8")

    _, envelope = _run(tmp_path, path)

    assert [f["object"] for f in envelope["findings"]] == ["cell 1, line 1"]


def test_given_a_sql_notebook_should_warn_that_it_was_not_analyzed_and_exit_0(tmp_path, capsys):
    code, envelope = _run(tmp_path, _notebook(tmp_path, f"-- CELL {STARS}\nSELECT 1\n", ".sql"))

    assert code == 0
    assert envelope["status"] == "warning"
    assert [(f["rule"], f["severity"]) for f in envelope["findings"]] == [("NB-03", "warning")]
    assert "::warning::" in capsys.readouterr().err
    unknown = _rows(envelope)["SPK-01"]
    assert (unknown["status"], unknown["message"]) == ("skip", "Unanalyzed or dynamic code may contain Spark usage.")


@pytest.mark.parametrize(
    ("text", "expected"),
    [(f"# CELL {STARS}\nx = 1\n# METADATA {STARS}\n# META {{oops\n", "is not valid JSON"),
     ("# Fabric notebook source\n", "has no cells")],
    ids=["bad-metadata", "no-cells"],
)
def test_given_a_notebook_that_cannot_be_read_should_write_an_error_envelope_naming_why(tmp_path, text, expected):
    code, envelope = _run(tmp_path, _notebook(tmp_path, text))

    assert code == 1
    assert envelope["status"] == "error"
    assert [(f["rule"], f["severity"]) for f in envelope["findings"]] == [("PARSE", "error")]
    assert expected in envelope["findings"][0]["message"] and expected in envelope["message"]
    assert envelope["test_results"] == []


def test_given_a_folder_without_a_content_file_should_write_an_error_envelope(tmp_path):
    folder = tmp_path / "Empty.Notebook"
    folder.mkdir()

    code, envelope = _run(tmp_path, folder)

    assert (code, envelope["status"]) == (1, "error")
    assert "has no notebook-content.py" in envelope["message"]


def test_given_an_unreadable_rules_file_should_write_an_error_envelope_naming_it(tmp_path):
    rules = tmp_path / "rules.json"
    rules.write_text('{"rules": [{"id": "NB-01"}, {"id": "NB-01"}]}', encoding="utf-8")

    code, envelope = _run(tmp_path, _notebook(tmp_path, CLEAN), rules)

    assert (code, envelope["findings"][0]["rule"]) == (1, "RULES")
    assert "duplicate rule id NB-01" in envelope["message"]


def test_given_a_rule_disabled_with_a_reason_should_skip_it_with_that_reason_and_drop_its_finding(tmp_path):
    rules = load_catalog()
    for rule in rules:
        if rule["id"] == "NB-01":
            rule.update(disabled=True, disabled_reason="configured by the pipeline")
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({"rules": rules}), encoding="utf-8")

    code, envelope = _run(tmp_path, _notebook(tmp_path, LATE_CONFIGURE), path)

    assert code == 0
    assert _rows(envelope)["NB-01"] == {**_rows(envelope)["NB-01"], "status": "skip",
                                        "message": "disabled: configured by the pipeline"}
    assert "NB-01" not in {f["rule"] for f in envelope["findings"]}


def test_given_a_run_should_record_telemetry_as_a_static_notebook_record(tmp_path):
    from fab_test.scripts.fab_test_telemetry import _build_telemetry_payload, _telemetry_table

    folder = _notebook(tmp_path, LATE_CONFIGURE)
    _, envelope = _run(tmp_path, folder)

    payload = _build_telemetry_payload("notebook", folder, envelope, "local")

    assert (payload["artifact_type"], payload["artifact_name"]) == ("Notebook", "Sales")
    assert _telemetry_table("notebook") == "fabric_static_analysis"


def test_given_report_generation_should_write_a_report_beside_the_envelope(tmp_path, monkeypatch):
    monkeypatch.setenv("ANALYZER_REPORT", "1")

    _, envelope = _run(tmp_path, _notebook(tmp_path, CLEAN))

    report = tmp_path / "results" / "notebook" / "Sales" / "report.html"
    assert envelope["native_html_output_path"] == str(report)
    assert "fab-test notebook" in report.read_text(encoding="utf-8")

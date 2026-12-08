"""`fab-test notebook` through the installed console script (Notebook Hygiene epic).

Each test runs the real `fab-test` executable in a tmp_path checkout holding
real ``.Notebook`` folders, with ``FAB_TEST_ENABLE_NOTEBOOK`` set as the test
says; the disabled stub itself is covered for every flag by test_feature_flags.py.

    pytest tests/test_notebook_command.py
"""

import json
import os
import shutil
import subprocess

import pytest

pytestmark = [pytest.mark.notebook, pytest.mark.fab_test]

STARS = "*" * 20
CLEAN = f"# Fabric notebook source\n\n# CELL {STARS}\n\nvalue = 1\n"
LATE_CONFIGURE = f"# CELL {STARS}\nvalue = 1\n# CELL {STARS}\n# MAGIC %%configure\n# MAGIC {{}}\n"


@pytest.fixture
def checkout(tmp_path):
    """A repository root with a clean notebook and one whose %%configure runs late."""
    for name, text in (("Clean", CLEAN), ("Late", LATE_CONFIGURE)):
        folder = tmp_path / "src" / f"{name}.Notebook"
        folder.mkdir(parents=True)
        (folder / "notebook-content.py").write_text(text, encoding="utf-8")
    return tmp_path


def _fab_test(checkout, *argv, enabled=True):
    executable = shutil.which("fab-test")
    assert executable, "the fab-test console script is not on PATH; put the venv's Scripts first"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("FAB_TEST_ENABLE_", "GITHUB_"))}
    env.update(CI="1", **({} if enabled is None else {"FAB_TEST_ENABLE_NOTEBOOK": "1" if enabled else "0"}))
    runs = argv[0] not in {"list", "explain", "doctor", "config"}  # only a run takes --no-telemetry
    return subprocess.run([executable, *argv, *(["--no-telemetry"] if runs else [])], cwd=checkout,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, check=False,
                          timeout=120)


def _envelope(checkout, stem):
    return json.loads((checkout / "fab-test-results" / "notebook" / stem / "envelope.json").read_text(encoding="utf-8"))


def test_given_the_flag_on_should_check_every_notebook_and_fail_on_the_error(checkout):
    run = _fab_test(checkout, "notebook")

    assert run.returncode == 1, run.stdout + run.stderr
    assert _envelope(checkout, "Clean")["status"] == "passed"
    late = _envelope(checkout, "Late")
    assert (late["analyzer"], late["status"]) == ("notebook", "failed")
    assert "NB-01" in {f["rule"] for f in late["findings"]}


def test_given_no_flag_variable_should_run_notebook_by_default(checkout):
    run = _fab_test(checkout, "notebook", "--artifact", "Clean", enabled=None)

    assert run.returncode == 0, run.stdout + run.stderr
    assert _envelope(checkout, "Clean")["status"] == "passed"


def test_given_verbose_should_print_the_findings_table_once(checkout):
    run = _fab_test(checkout, "notebook", "-v", "--artifact", "Late")

    assert run.stdout.count("%%configure comes after other") == 1, run.stdout


def test_given_json_output_should_print_one_document_naming_each_notebook(checkout):
    run = _fab_test(checkout, "notebook", "--format", "json", "--artifact", "Clean")

    assert run.returncode == 0, run.stderr
    document = json.loads(run.stdout)
    assert "Clean" in json.dumps(document) and "Late" not in json.dumps(document)


def test_given_a_rules_notebook_overlay_should_disable_the_rule_with_its_reason(checkout):
    (checkout / "fab-test.yml").write_text(
        'rules:\n  notebook:\n    disable: {NB-01: "the pipeline sets the session"}\n', encoding="utf-8"
    )

    run = _fab_test(checkout, "notebook", "--artifact", "Late")

    assert run.returncode == 0, run.stdout + run.stderr
    rows = {row["rule"]: row for row in _envelope(checkout, "Late")["test_results"]}
    assert (rows["NB-01"]["status"], rows["NB-01"]["message"]) == ("skip", "disabled: the pipeline sets the session")


def test_given_an_overlay_naming_an_unknown_rule_should_refuse_to_run(checkout):
    (checkout / "fab-test.yml").write_text("rules:\n  notebook:\n    disable: [NB-99]\n", encoding="utf-8")

    run = _fab_test(checkout, "notebook")

    assert run.returncode == 2
    assert "NB-99" in run.stdout + run.stderr
    assert not (checkout / "fab-test-results" / "notebook").exists()


def test_given_report_should_render_the_rule_list_with_skips_and_their_reasons(checkout):
    run = _fab_test(checkout, "notebook", "--artifact", "Clean", "--report")

    assert run.returncode == 0, run.stderr
    page = (checkout / "fab-test-results" / "notebook" / "Clean" / "report.html").read_text(encoding="utf-8")
    assert "fab-test notebook" in page and "SPK-01" in page
    assert "No recognizable Spark usage was found" in page


def test_given_all_or_local_should_include_notebook_only_while_the_flag_is_on(checkout):
    assert _fab_test(checkout, "all").returncode == 1
    assert _envelope(checkout, "Late")["status"] == "failed"
    shutil.rmtree(checkout / "fab-test-results")

    off = _fab_test(checkout, "local", "--dry-run", "--format", "json", enabled=False)
    on = _fab_test(checkout, "local", "--dry-run", "--format", "json")

    assert "notebook" not in {entry["analyzer"] for entry in json.loads(off.stdout)["analyzers"]}
    planned = {entry["analyzer"]: entry for entry in json.loads(on.stdout)["analyzers"]}
    assert sorted(planned["notebook"]["projects"]) == ["Clean.Notebook", "Late.Notebook"]


def test_given_list_explain_and_doctor_should_show_notebook_ready_with_no_install(checkout):
    listed = _fab_test(checkout, "list", "--format", "json")
    explained = _fab_test(checkout, "explain", "notebook", "--artifact", "Clean")
    doctor = _fab_test(checkout, "doctor", "--analyzer", "notebook", "--format", "json")

    assert "notebook" in listed.stdout
    assert explained.returncode == 0, explained.stderr
    assert "invoke_notebook" in explained.stdout and "notebook-rules.json" in explained.stdout
    assert doctor.returncode == 0, doctor.stdout + doctor.stderr
    assert '"ready": true' in doctor.stdout


@pytest.mark.parametrize("enabled", [True, False])
def test_given_config_show_should_name_the_notebook_catalog_only_while_the_flag_is_on(checkout, enabled):
    shown = _fab_test(checkout, "config", "--show", enabled=enabled)

    assert ("rules.notebook" in shown.stdout) is enabled, shown.stdout


def test_given_the_flag_off_should_keep_notebook_out_of_list_and_all(checkout):
    listed = _fab_test(checkout, "list", "--format", "json", enabled=False)
    _fab_test(checkout, "all", enabled=False)

    assert "notebook" not in listed.stdout
    assert not (checkout / "fab-test-results" / "notebook").exists()

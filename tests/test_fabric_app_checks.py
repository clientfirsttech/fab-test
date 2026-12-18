"""``--check``: which of fabric-app's checks run (Fabric App Static Analysis epic, decision 3).

The analyzer tests write small projects to tmp_path and pass recording
callables for the Node helper and gitleaks, so a test can see that a check it
didn't select never started its tool.

    pytest tests/test_fabric_app_checks.py
"""

import json
import subprocess
import sys

import pytest

from fab_test.scripts._config import ConfigError, validate_config
from fab_test.scripts._fabric_app_checks import (
    CHECKS,
    TOOL_CHECKS,
    CheckError,
    check_of,
    parse_checks,
    resolve_checks,
)
from fab_test.scripts._fabric_app_lint import analyze
from fab_test.scripts._metadata import FABRIC_APP_RULES, PACKAGED_METADATA
from fab_test.scripts._notebook_catalog import is_active, load_catalog

pytestmark = [pytest.mark.fabric_app]

CATALOG = load_catalog(PACKAGED_METADATA / FABRIC_APP_RULES)
ACTIVE = {rule["id"] for rule in CATALOG if is_active(rule)}
CONFIG = "services:\n  auth: {}\n  data: {}\n"


class Recorder:
    """A tool stand-in that remembers it was started and finds nothing."""

    def __init__(self):
        self.calls = 0

    def __call__(self, _arg):
        self.calls += 1
        return {} if isinstance(_arg, list) else []


def _project(root, config=CONFIG):
    (root / "rayfin").mkdir(parents=True)
    (root / "rayfin" / "rayfin.yml").write_text(config, encoding="utf-8")
    (root / "package.json").write_text('{"version": "1.0.0", "engines": {"node": "22.x"}}', encoding="utf-8")
    (root / "package-lock.json").write_text('{"lockfileVersion": 3, "packages": {"": {}}}', encoding="utf-8")
    (root / "src").mkdir()
    (root / "src" / "main.ts").write_text("export const x = 1;\n", encoding="utf-8")
    return root


def _run(folder, checks):
    measure, scan = Recorder(), Recorder()
    findings, rows = analyze(folder, CATALOG, measure=measure, scan=scan, checks=checks)
    return findings, rows, measure, scan


def _statuses(rows, rule_ids):
    return {row["status"] for row in rows if row["rule"] in rule_ids}


# --------------------------------------------------------------------------- #
# Which rules each check owns
# --------------------------------------------------------------------------- #


def test_given_the_catalog_should_give_every_active_rule_to_exactly_one_check():
    owners = {rule: check_of(rule) for rule in ACTIVE}

    assert set(owners.values()) == set(CHECKS) - set(TOOL_CHECKS)  # types and lint run the project's tools
    assert {rule for rule, check in owners.items() if check == "secrets"} == {"SEC-03"}


# --------------------------------------------------------------------------- #
# The analyzer
# --------------------------------------------------------------------------- #


def test_given_rules_alone_should_skip_sec_03_and_never_start_gitleaks(tmp_path):
    findings, rows, measure, scan = _run(_project(tmp_path / "app"), frozenset({"rules"}))

    assert scan.calls == 0 and measure.calls == 1
    assert {(row["status"], row["message"]) for row in rows if row["rule"] == "SEC-03"} == {
        ("skip", "not selected: this run's checks are rules")}
    assert [f for f in findings if f["rule"] == "APP.unapplied"] == []


def test_given_secrets_alone_should_skip_every_rule_and_never_start_the_node_helper(tmp_path):
    folder = _project(tmp_path / "app", config="services: [not, a, mapping\n")  # rules would report PARSE

    findings, rows, measure, scan = _run(folder, frozenset({"secrets"}))

    assert measure.calls == 0 and scan.calls == 1
    assert findings == []
    assert _statuses(rows, ACTIVE - {"SEC-03"}) == {"skip"}
    assert {row["message"] for row in rows if row["rule"] == "CFG-01"} == {
        "not selected: this run's checks are secrets"}
    assert _statuses(rows, {"SEC-03"}) == {"pass"}


def test_given_every_check_should_run_both_tools(tmp_path):
    _findings, rows, measure, scan = _run(_project(tmp_path / "app"), frozenset(CHECKS))

    assert (measure.calls, scan.calls) == (1, 1)
    assert not any(row["message"].startswith("not selected") for row in rows)


def test_given_a_disabled_rule_outside_the_selection_should_still_say_why_it_was_disabled(tmp_path):
    catalog = [{**rule, "disabled": True, "disabled_reason": "scanned elsewhere"} if rule["id"] == "SEC-03" else rule
               for rule in CATALOG]

    _findings, rows = analyze(_project(tmp_path / "app"), catalog, measure=Recorder(), scan=Recorder(),
                              checks=frozenset({"rules"}))

    assert {row["message"] for row in rows if row["rule"] == "SEC-03"} == {"disabled: scanned elsewhere"}


# --------------------------------------------------------------------------- #
# parse_checks: the flag and FAB_TEST_FABRIC_APP_CHECK
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(("text", "checks"), [
    ("rules", ("rules",)),
    ("rules,secrets", ("rules", "secrets")),
    (" secrets , rules ", ("secrets", "rules")),
    ("rules,rules", ("rules",)),
])
def test_given_a_comma_list_should_name_those_checks_in_order(text, checks):
    assert parse_checks(text, "--check") == checks


@pytest.mark.parametrize(("text", "says"), [
    ("rule", "--check: unknown check 'rule' (did you mean 'rules'?); the checks are rules, types, lint and secrets"),
    ("rules,lnit",
     "--check: unknown check 'lnit' (did you mean 'lint'?); the checks are rules, types, lint and secrets"),
    ("", "--check: name at least one check; the checks are rules, types, lint and secrets"),
    (" , ", "--check: name at least one check; the checks are rules, types, lint and secrets"),
])
def test_given_a_name_that_is_not_a_check_should_refuse_naming_the_checks(text, says):
    with pytest.raises(CheckError) as caught:
        parse_checks(text, "--check")

    assert str(caught.value) == says


# --------------------------------------------------------------------------- #
# fab-test.yml's fabric_app.check
# --------------------------------------------------------------------------- #


def test_given_a_list_of_checks_in_fab_test_yml_should_accept_it_and_run_them_in_its_order():
    config = {"fabric_app": {"check": ["secrets", "rules"]}}

    validate_config(config)

    assert resolve_checks(None, {}, config["fabric_app"]) == ("secrets", "rules")


@pytest.mark.parametrize(("block", "says"), [
    ({"check": "rules"}, "config key 'fabric_app.check' must be a list of checks, such as [rules], got str"),
    ({"check": ["rules", "audit"]},
     "fabric_app.check: unknown check 'audit'; the checks are rules, types, lint and secrets"),
    ({"check": []}, "fabric_app.check: name at least one check; the checks are rules, types, lint and secrets"),
    ({"check": [1]}, "config key 'fabric_app.check' must be a list of checks, such as [rules], got list"),
    ({"chek": ["rules"]}, "unknown config key 'fabric_app.chek' (did you mean 'check'?)"),
])
def test_given_a_fabric_app_block_that_is_wrong_should_refuse_naming_the_key(block, says):
    with pytest.raises(ConfigError) as caught:
        validate_config({"fabric_app": block})

    assert str(caught.value) == says


def test_given_fabric_app_that_is_not_a_mapping_should_refuse():
    with pytest.raises(ConfigError, match="config key 'fabric_app' must be of type dict, got list"):
        validate_config({"fabric_app": ["rules"]})


def test_given_the_schema_should_list_exactly_the_checks():
    schema = json.loads((PACKAGED_METADATA.parent / "schemas" / "fab-test.schema.json").read_text(encoding="utf-8"))

    assert tuple(schema["properties"]["fabric_app"]["properties"]["check"]["items"]["enum"]) == CHECKS


@pytest.mark.parametrize(("check", "says"), [
    ("bogus", "--check: unknown check 'bogus'"),
    ("", "--check: name at least one check"),
], ids=["unknown", "empty"])
def test_given_the_analyzer_script_run_directly_with_a_bad_check_should_exit_2_without_a_traceback(tmp_path, check,
                                                                                                   says):
    _project(tmp_path)

    run = subprocess.run([sys.executable, "-m", "fab_test.scripts.invoke_fabric_app", "--artifact-path",
                          str(tmp_path), "--output-path", str(tmp_path / "out" / "envelope.json"), "--check", check],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, check=False)

    assert run.returncode == 2, run.stdout + run.stderr
    assert says in run.stderr
    assert "Traceback" not in run.stderr

"""The effective rules catalog behind `fab-test rules` (Rules Catalog epic, task "Effective catalog").

Every packaged rule, for every analyzer with a catalog, as this project's
config leaves it: the same overlays a run applies, but a rule turned off is
marked Off rather than dropped, so the list says what will not run as well
as what will. Synthetic catalogs except where the packaged files are the point.

    pytest tests/test_rules_catalog.py
"""

import json

import pytest

from fab_test.scripts._rule_overlay import RuleOverlayError
from fab_test.scripts._rules_catalog import effective_catalog
from fab_test.scripts.fab_test_registry import PACKAGED_RULE_FILES

pytestmark = pytest.mark.fab_test


def _bpa_rule(rule_id, severity=2, **extra):
    return {"ID": rule_id, "Name": f"{rule_id} name", "Category": "Performance",
            "Description": f"{rule_id} description", "Severity": severity, **extra}


def _pbir_rule(rule_id, log_type="warning", disabled=False):
    return {"id": rule_id, "name": f"{rule_id} name", "description": f"{rule_id} description",
            "logType": log_type, "disabled": disabled}


def _catalog_rule(rule_id, severity="warning", status="active", disabled=False, urls=()):
    return {"id": rule_id, "name": f"{rule_id} name", "description": f"{rule_id} description",
            "severity": severity, "disabled": disabled, "status": status, "source_urls": list(urls)}


def _rule_files(tmp_path, bpa=(), pbir=(), rdl=(), notebook=()):
    """Write one synthetic catalog per analyzer, each in its own shape."""
    documents = {"bpa": list(bpa), "pbir": {"rules": list(pbir)}, "rdl": {"rules": list(rdl)},
                 "notebook": {"notes": [], "rules": list(notebook)}}
    files = {}
    for analyzer, document in documents.items():
        files[analyzer] = tmp_path / f"{analyzer}-rules.json"
        files[analyzer].write_text(json.dumps(document), encoding="utf-8")
    return files


def _by_id(catalog):
    return {rule.id: rule for rule in catalog}


def test_given_the_packaged_catalogs_and_no_config_should_list_every_rule_once_as_packaged():
    expected = {
        "bpa": len(json.loads(PACKAGED_RULE_FILES["bpa"].read_text(encoding="utf-8"))),
        **{analyzer: len(json.loads(PACKAGED_RULE_FILES[analyzer].read_text(encoding="utf-8"))["rules"])
           for analyzer in ("pbir", "rdl", "notebook")},
    }

    catalog = effective_catalog({}, PACKAGED_RULE_FILES)

    actual = {analyzer: sum(rule.analyzer == analyzer for rule in catalog) for analyzer in expected}
    assert actual == expected
    assert {rule.origin for rule in catalog} == {"packaged"}
    assert all(rule.severity in {"error", "warning", "info"} for rule in catalog)


def test_given_each_analyzer_should_name_the_artifact_type_its_rules_check(tmp_path):
    files = _rule_files(tmp_path, bpa=[_bpa_rule("B1")], pbir=[_pbir_rule("P1")],
                        rdl=[_catalog_rule("R1")], notebook=[_catalog_rule("N1")])

    rules = _by_id(effective_catalog({}, files))

    assert {rule_id: rule.artifact_type for rule_id, rule in rules.items()} == {
        "B1": "Semantic model", "P1": "Report", "R1": "Paginated report", "N1": "Notebook"}


def test_given_bpa_numeric_severities_should_report_the_labels_config_uses(tmp_path):
    files = _rule_files(tmp_path, bpa=[_bpa_rule("INFO", 1), _bpa_rule("WARN", 2), _bpa_rule("ERR", 3)])

    rules = _by_id(effective_catalog({}, files))

    assert {rule_id: rule.severity for rule_id, rule in rules.items()} == {
        "INFO": "info", "WARN": "warning", "ERR": "error"}


def test_given_pbir_log_types_should_report_them_as_severities(tmp_path):
    files = _rule_files(tmp_path, pbir=[_pbir_rule("P_ERR", "error"), _pbir_rule("P_WARN", "warning")])

    rules = _by_id(effective_catalog({}, files))

    assert (rules["P_ERR"].severity, rules["P_WARN"].severity) == ("error", "warning")


def test_given_a_rule_each_catalog_describes_should_carry_its_name_category_and_description(tmp_path):
    files = _rule_files(tmp_path, bpa=[_bpa_rule("B1")],
                        rdl=[_catalog_rule("R1", urls=["https://learn.microsoft.com/a"])])

    rules = _by_id(effective_catalog({}, files))

    assert (rules["B1"].name, rules["B1"].category, rules["B1"].description) == (
        "B1 name", "Performance", "B1 description")
    assert (rules["R1"].category, rules["R1"].learn_more) == ("", ("https://learn.microsoft.com/a",))


def test_given_bpa_disable_in_config_should_mark_the_rule_off_rather_than_drop_it(tmp_path):
    files = _rule_files(tmp_path, bpa=[_bpa_rule("KEEP"), _bpa_rule("DROP")])

    rules = _by_id(effective_catalog({"bpa": {"disable": ["DROP"]}}, files))

    assert (rules["DROP"].state, rules["KEEP"].state) == ("off (config)", "on")


@pytest.mark.parametrize("analyzer", ["pbir", "rdl", "notebook"])
def test_given_disable_in_config_for_a_catalog_that_flags_rules_should_mark_it_off(tmp_path, analyzer):
    rule = _pbir_rule("X1") if analyzer == "pbir" else _catalog_rule("X1")
    files = _rule_files(tmp_path, **{analyzer: [rule]})

    rules = _by_id(effective_catalog({analyzer: {"disable": ["X1"]}}, files))

    assert rules["X1"].state == "off (config)"


def test_given_disable_with_a_reason_should_keep_the_reason(tmp_path):
    files = _rule_files(tmp_path, rdl=[_catalog_rule("R1")])

    rules = _by_id(effective_catalog({"rdl": {"disable": {"R1": "no subreports here"}}}, files))

    assert (rules["R1"].state, rules["R1"].disabled_reason) == ("off (config)", "no subreports here")


def test_given_a_rule_the_package_ships_disabled_should_mark_it_off_packaged(tmp_path):
    files = _rule_files(tmp_path, pbir=[_pbir_rule("P1", disabled=True)], rdl=[_catalog_rule("R1", disabled=True)])

    rules = _by_id(effective_catalog({}, files))

    assert (rules["P1"].state, rules["R1"].state) == ("off (packaged)", "off (packaged)")


def test_given_a_planned_rule_should_mark_it_planned_even_when_config_disables_it(tmp_path):
    files = _rule_files(tmp_path, rdl=[_catalog_rule("R1", status="planned")])

    plain = _by_id(effective_catalog({}, files))
    disabled = _by_id(effective_catalog({"rdl": {"disable": ["R1"]}}, files))

    assert (plain["R1"].state, disabled["R1"].state) == ("planned", "planned")


@pytest.mark.parametrize(
    ("analyzer", "rule", "label"),
    [("bpa", _bpa_rule("X1", 2), "error"), ("pbir", _pbir_rule("X1", "warning"), "error"),
     ("rdl", _catalog_rule("X1", "warning"), "info"), ("notebook", _catalog_rule("X1", "warning"), "error")],
    ids=["bpa", "pbir", "rdl", "notebook"],
)
def test_given_a_severity_override_should_show_the_new_severity_and_the_packaged_one(tmp_path, analyzer, rule, label):
    files = _rule_files(tmp_path, **{analyzer: [rule]})

    rules = _by_id(effective_catalog({analyzer: {"severity": {"X1": label}}}, files))

    assert (rules["X1"].severity, rules["X1"].packaged_severity) == (label, "warning")


def test_given_no_override_should_leave_the_packaged_severity_equal_to_the_severity(tmp_path):
    files = _rule_files(tmp_path, bpa=[_bpa_rule("B1", 3)])

    rule = _by_id(effective_catalog({}, files))["B1"]

    assert rule.packaged_severity == rule.severity == "error"


def test_given_a_bpa_extend_file_should_add_its_rules_with_the_file_as_origin(tmp_path):
    files = _rule_files(tmp_path, bpa=[_bpa_rule("B1"), _bpa_rule("B2")])
    extra = tmp_path / "team-bpa.json"
    extra.write_text(json.dumps([_bpa_rule("TEAM_1", 3)]), encoding="utf-8")

    rules = _by_id(effective_catalog({"bpa": {"disable": ["B1"], "extend": str(extra)}}, files))

    assert (rules["TEAM_1"].origin, rules["TEAM_1"].severity, rules["TEAM_1"].state) == (str(extra), "error", "on")
    assert (rules["B1"].origin, rules["B2"].origin) == ("packaged", "packaged")


def test_given_a_pbir_extend_file_should_add_its_rules_with_the_file_as_origin(tmp_path):
    files = _rule_files(tmp_path, pbir=[_pbir_rule("P1")])
    extra = tmp_path / "team-pbir.json"
    extra.write_text(json.dumps({"rules": [_pbir_rule("TEAM_P", "error")]}), encoding="utf-8")

    rules = _by_id(effective_catalog({"pbir": {"extend": str(extra)}}, files))

    assert (rules["TEAM_P"].origin, rules["P1"].origin) == (str(extra), "packaged")


def test_given_an_extend_rule_marked_disabled_should_be_off_by_config_not_by_the_package(tmp_path):
    files = _rule_files(tmp_path, pbir=[_pbir_rule("P1")])
    extra = tmp_path / "team-pbir.json"
    extra.write_text(json.dumps({"rules": [_pbir_rule("TEAM_OFF", disabled=True)]}), encoding="utf-8")

    rules = _by_id(effective_catalog({"pbir": {"extend": str(extra)}}, files))

    assert rules["TEAM_OFF"].state == "off (config)"


def test_given_source_urls_as_one_string_should_keep_it_as_one_link(tmp_path):
    rule = {**_catalog_rule("N1"), "source_urls": "https://learn.microsoft.com/one"}
    files = _rule_files(tmp_path, notebook=[rule])

    assert _by_id(effective_catalog({}, files))["N1"].learn_more == ("https://learn.microsoft.com/one",)


def test_given_an_overlay_naming_an_unknown_rule_should_raise_the_error_a_run_raises(tmp_path):
    files = _rule_files(tmp_path, bpa=[_bpa_rule("B1")])

    with pytest.raises(RuleOverlayError, match="NOPE"):
        effective_catalog({"bpa": {"disable": ["NOPE"]}}, files)


def test_given_an_extend_file_that_cannot_be_read_should_raise_a_rule_overlay_error(tmp_path):
    files = _rule_files(tmp_path, bpa=[_bpa_rule("B1")])

    with pytest.raises(RuleOverlayError, match=r"rules\.bpa\.extend"):
        effective_catalog({"bpa": {"extend": str(tmp_path / "missing.json")}}, files)


def test_given_rules_from_several_analyzers_should_sort_by_analyzer_then_id(tmp_path):
    files = _rule_files(tmp_path, bpa=[_bpa_rule("Z_B"), _bpa_rule("A_B")], pbir=[_pbir_rule("M_P")],
                        rdl=[_catalog_rule("C_R")], notebook=[_catalog_rule("D_N")])

    catalog = effective_catalog({}, files)

    assert [(rule.analyzer, rule.id) for rule in catalog] == [
        ("bpa", "A_B"), ("bpa", "Z_B"), ("notebook", "D_N"), ("pbir", "M_P"), ("rdl", "C_R")]


def test_given_every_analyzer_command_should_say_where_its_rules_come_from():
    """A new analyzer fails here until RULE_SOURCES says whether `fab-test rules` lists it, and how."""
    from fab_test.scripts._rules_catalog import RULE_SOURCES
    from fab_test.scripts.fab_test_registry import ANALYZER_REGISTRY

    assert set(RULE_SOURCES) == set(ANALYZER_REGISTRY)


def test_given_every_rule_file_a_run_overlays_should_list_it_from_its_catalog():
    """A new packaged catalog, or a new `rules.<section>` overlay, fails here until the catalog reads it."""
    from fab_test.scripts._rule_overlay import _APPLY
    from fab_test.scripts._rules_catalog import CATALOG, RULE_SOURCES

    catalog_analyzers = {name for name, source in RULE_SOURCES.items() if source.kind == CATALOG}
    assert catalog_analyzers == set(PACKAGED_RULE_FILES) == set(_APPLY)


def test_given_an_analyzer_with_no_rules_to_list_should_say_why():
    from fab_test.scripts._rules_catalog import NONE, RULE_SOURCES

    assert all(source.note for source in RULE_SOURCES.values() if source.kind == NONE)

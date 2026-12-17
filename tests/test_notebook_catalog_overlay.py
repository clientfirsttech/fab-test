"""`rules.notebook` in fab-test.yml, applied to the notebook catalog (Notebook Hygiene epic).

    pytest tests/test_notebook_catalog_overlay.py
"""

import json

import pytest

from fab_test.scripts._metadata import NOTEBOOK_RULES, PACKAGED_METADATA
from fab_test.scripts._notebook_catalog import NotebookCatalogError, apply_overlay
from fab_test.scripts._rule_overlay import RuleOverlayError, validate_rule_overlays

pytestmark = pytest.mark.notebook

CATALOG = PACKAGED_METADATA / NOTEBOOK_RULES


def _rules(document):
    return {rule["id"]: rule for rule in document["rules"]}


def test_given_a_disable_list_and_a_severity_should_apply_both_and_leave_the_file_alone():
    before = CATALOG.read_text(encoding="utf-8")

    rules = _rules(apply_overlay(CATALOG, {"disable": ["SPK-08"], "severity": {"SPK-01": "error"}}))

    assert rules["SPK-08"]["disabled"] is True and "disabled_reason" not in rules["SPK-08"]
    assert rules["SPK-01"]["severity"] == "error"
    assert rules["NB-01"]["severity"] == "error" and not rules["NB-01"].get("disabled")
    assert CATALOG.read_text(encoding="utf-8") == before


def test_given_disable_with_a_reason_should_record_it_trimmed():
    rules = _rules(apply_overlay(CATALOG, {"disable": {"SPK-06": "  the CSV is an export another system reads "}}))

    assert (rules["SPK-06"]["disabled"], rules["SPK-06"]["disabled_reason"]) == (
        True, "the CSV is an export another system reads")


@pytest.mark.parametrize(
    ("overlay", "problem"),
    [
        ({"disable": ["NB-99"]}, "NB-99"),
        ({"severity": {"SPK-09": "info"}}, "SPK-09"),
        ({"severity": {"NB-01": "fatal"}}, "rules.notebook.severity.NB-01"),
        ({"disable": {"NB-01": ""}}, "rules.notebook.disable.NB-01"),
        ({"disable": {"NB-01": "two\nlines"}}, "rules.notebook.disable.NB-01"),
        ({"disable": {"NB-01": "x" * 201}}, "rules.notebook.disable.NB-01"),
    ],
    ids=["unknown-disable", "unknown-severity-id", "bad-label", "empty-reason", "two-lines", "too-long"],
)
def test_given_a_bad_overlay_should_refuse_it_naming_the_key(overlay, problem):
    with pytest.raises(NotebookCatalogError, match=problem.replace(".", r"\.")):
        apply_overlay(CATALOG, overlay)


def test_given_a_bad_overlay_in_fab_test_yml_should_stop_the_run_with_a_rule_overlay_error():
    with pytest.raises(RuleOverlayError) as refused:
        validate_rule_overlays({"notebook": {"disable": ["NB-99"]}}, {"notebook": CATALOG})

    assert str(refused.value) == "rules.notebook names rule ID(s) not in notebook-rules.json: NB-99"


def test_given_the_packaged_catalog_with_no_overlay_should_come_back_unchanged():
    assert apply_overlay(CATALOG, {}) == json.loads(CATALOG.read_text(encoding="utf-8"))


def _uncommented_notebook_block(template: str) -> dict:
    """The template's `rules.notebook` block with its `# ` prefixes removed, parsed."""
    import yaml

    lines = template.splitlines()
    start = lines.index("#   notebook:")
    block = []
    for line in lines[start:]:
        if not line.startswith("#   "):
            break
        block.append(line[2:])
    return yaml.safe_load("rules:\n" + "\n".join(block))


def test_given_init_should_write_a_commented_notebook_overlay_that_is_valid_once_uncommented():
    from fab_test.scripts._config import validate_config
    from fab_test.scripts.fab_test_init import _FAB_TEST_YML_TEMPLATE
    from fab_test.scripts.fab_test_registry import PACKAGED_RULE_FILES

    config = _uncommented_notebook_block(_FAB_TEST_YML_TEMPLATE)
    validate_config(config)
    validate_rule_overlays(config["rules"], PACKAGED_RULE_FILES)
    overlay = config["rules"]["notebook"]
    rules = _rules(apply_overlay(CATALOG, overlay))

    assert set(overlay) == {"disable", "severity"}
    assert isinstance(overlay["disable"], dict)
    assert all(rules[rule_id]["disabled_reason"] for rule_id in overlay["disable"])
    assert all(rules[rule_id]["severity"] == label for rule_id, label in overlay["severity"].items())

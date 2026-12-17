"""Documentation for all three callers (Notebook Hygiene epic, Documentation task).

Mirrors tests/test_rdl_documentation.py: a human reads README.md and docs/, a
pipeline author reads docs/QUICK-VALIDATION.md, and an agent reads the fab-test
skill. A fact missing from one of them is documented for only part of the audience.

    pytest tests/test_notebook_documentation.py
"""

import importlib.util
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.notebook

_ROOT = Path(__file__).resolve().parent.parent
_README = _ROOT / "README.md"
_QUICK_VALIDATION = _ROOT / "docs" / "QUICK-VALIDATION.md"
_RULES_DOC = _ROOT / "docs" / "NOTEBOOK-RULES.md"
_SKILL_DIR = _ROOT / ".github" / "skills" / "fab-test"
_CATALOG = _ROOT / "src" / "fab_test" / "metadata" / "rules" / "notebook-rules.json"
_RULE_IDS = [rule["id"] for rule in json.loads(_CATALOG.read_text(encoding="utf-8"))["rules"]]


def _skill_text() -> str:
    """The whole skill: the main file and every reference file."""
    parts = [(_SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")]
    parts.extend(p.read_text(encoding="utf-8") for p in sorted((_SKILL_DIR / "references").glob("*.md")))
    return "\n".join(parts)


def _caller_docs() -> list[tuple[str, str]]:
    return [
        ("README.md", _README.read_text(encoding="utf-8")),
        ("QUICK-VALIDATION.md", _QUICK_VALIDATION.read_text(encoding="utf-8")),
        ("skill", _skill_text()),
    ]


def _generator():
    spec = importlib.util.spec_from_file_location("gen", _ROOT / "tools" / "generate_notebook_rules_doc.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("doc", _caller_docs(), ids=lambda d: d[0])
def test_every_caller_knows_the_command_its_quiet_form_and_the_rule_reference(doc):
    _name, text = doc
    assert "fab-test notebook" in text
    assert "fab-test notebook -q" in text
    assert "docs/NOTEBOOK-RULES.md" in text


@pytest.mark.parametrize("doc", _caller_docs(), ids=lambda d: d[0])
def test_every_caller_is_told_no_external_tool_is_needed(doc):
    assert "no external tool" in doc[1].lower()


def test_the_rule_reference_is_generated_from_the_catalog():
    """docs/NOTEBOOK-RULES.md is generated; a hand edit or a catalog change without
    regenerating fails here (python tools/generate_notebook_rules_doc.py)."""
    assert _RULES_DOC.read_text(encoding="utf-8") == _generator().render()


def test_the_rule_reference_lists_every_rule_with_its_ruff_rule_and_links():
    text = _RULES_DOC.read_text(encoding="utf-8")
    rows = {line.split(" | ")[0].strip("| "): line for line in text.splitlines() if line.startswith("| ")}

    assert [rule for rule in rows if rule in _RULE_IDS] == _RULE_IDS
    assert "S307, S102" in rows["NB-06"]
    assert "(https://docs.astral.sh/ruff/rules/suspicious-eval-usage/)" in rows["NB-06"]
    assert "[Fabric Spark best practices, out of memory errors](https://learn.microsoft.com/" in rows["SPK-01"]
    assert "[MS Learn]" not in text


def test_the_rule_reference_says_what_is_not_checked_and_why_the_retired_rules_went():
    text = _RULES_DOC.read_text(encoding="utf-8")
    not_checked = text.split("## What isn't checked")[1].split("\n## ")[0]

    assert "Ruff" in not_checked and "AQE" not in not_checked
    assert "NB-04" in text and "NB-05" in text


@pytest.mark.parametrize("doc", [("rules doc", _RULES_DOC), ("README.md", _README),
                                 ("QUICK-VALIDATION.md", _QUICK_VALIDATION)], ids=lambda d: d[0])
def test_no_doc_cites_databricks_or_palantir_for_notebook_guidance(doc):
    """Fabric's own guidance is the standard (user decision, 2026-12-09)."""
    text = doc[1].read_text(encoding="utf-8").lower()
    assert "databricks.com" not in text and "palantir" not in text


def test_the_pipeline_author_finds_a_snippet_that_annotates_findings():
    text = _QUICK_VALIDATION.read_text(encoding="utf-8")
    section = text.split("### Pipeline snippet: notebook static analysis")[1].split("\n### ")[0]

    assert "fab-test notebook --format json" in section
    assert "::error::" in section and "::warning::" in section
    assert "rules.notebook" in section


def test_the_agent_finds_the_rule_ids_flags_exit_codes_and_overlay():
    text = _skill_text()

    assert all(rule in text for rule in _RULE_IDS)
    for fact in ("--rules-path", "rules.notebook", "FAB_TEST_ENABLE_NOTEBOOK=0", "NotebookLint {"):
        assert fact in text, fact


def test_the_agent_sees_notebook_in_the_default_all_list():
    assert '"rdl", "notebook"' in _skill_text()

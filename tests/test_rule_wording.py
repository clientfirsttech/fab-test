"""Every rule fab-test writes reads the same way (aidd-analyzer-contract, its Rules constraints).

A name is an instruction in ESLint's terms (Disallow, Require, Enforce), so a failing row never reads as a
pass; a description says why the practice helps before the fix, as Tabular Editor's BPA rules do; and no
rule, nor any rule reference page, names AIDD, which is how fab-test is built, not something its users
need to know (user, 2026-12-18). BPA's and PBIR Inspector's catalogs are the tools' own and keep their wording.

    pytest -m fab_test tests/test_rule_wording.py
"""

import json
import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_RULES = _ROOT / "src" / "fab_test" / "metadata" / "rules"
_CATALOGS = ("fabric-app-rules.json", "notebook-rules.json", "rdl-rules.json")
_DOCS = ("FABRIC-APP-RULES.md", "NOTEBOOK-RULES.md", "RDL-RULES.md")
_VERBS = {"Disallow", "Require", "Enforce"}
# The words a description starts with when it leads with the fix rather than the reason.
_FIXES = {"Disallow", "Require", "Enforce", "Set", "Use", "Declare", "Remove", "Write", "List", "Run", "Keep",
          "Pin", "Add", "Call", "Commit", "Give", "Turn", "Read", "Render", "Bump", "Allow", "No", "Prefer",
          "Avoid", "Move", "Put"}
_ROW = re.compile(r"^\| ([A-Z]+-\d+) \| ([^|]+) \|")

pytestmark = pytest.mark.fab_test


def _rules() -> list[tuple[str, dict]]:
    return [(name, rule) for name in _CATALOGS
            for rule in json.loads((_RULES / name).read_text(encoding="utf-8-sig"))["rules"]]


def _rows() -> list[tuple[str, str, str]]:
    """(doc, rule id, name) for every rule row in every reference page, planned rows included."""
    return [(doc, match[1], match[2].strip()) for doc in _DOCS
            for line in (_ROOT / "docs" / doc).read_text(encoding="utf-8").splitlines()
            if (match := _ROW.match(line))]


@pytest.mark.parametrize(("catalog", "rule"), _rules(), ids=lambda v: v["id"] if isinstance(v, dict) else v)
def test_every_rule_name_is_an_instruction_in_eslints_terms(catalog, rule):
    """A name that states the result ("A lockfile exists") reads as a pass even on a failing row."""
    assert rule["name"].split()[0] in _VERBS, f"{catalog}: {rule['name']}"


@pytest.mark.parametrize(("catalog", "rule"), _rules(), ids=lambda v: v["id"] if isinstance(v, dict) else v)
def test_every_rule_description_opens_with_why_not_with_the_fix(catalog, rule):
    assert rule["description"].split()[0] not in _FIXES, f"{catalog}: {rule['description']}"


@pytest.mark.parametrize(("catalog", "rule"), _rules(), ids=lambda v: v["id"] if isinstance(v, dict) else v)
def test_no_rule_name_or_description_mentions_aidd(catalog, rule):
    assert "aidd" not in f"{rule['name']} {rule['description']}".lower(), catalog


@pytest.mark.parametrize(("doc", "rule_id", "name"), _rows(), ids=lambda v: v if isinstance(v, str) else "")
def test_every_row_of_every_reference_names_its_rule_as_an_instruction(doc, rule_id, name):
    """Planned rows too: RDL-RULES.md takes the names of rules not yet in the catalog from plan/rdl-rule-set.md."""
    assert name.split()[0] in _VERBS, f"{doc} {rule_id}: {name}"


def test_each_reference_has_rule_rows_to_check():
    """Control: a table whose layout changed would otherwise leave the row test with nothing to judge."""
    assert {doc for doc, _, _ in _rows()} == set(_DOCS)


@pytest.mark.parametrize("doc", _DOCS)
def test_no_reference_mentions_aidd(doc):
    assert "aidd" not in (_ROOT / "docs" / doc).read_text(encoding="utf-8").lower()

"""Every fabric-artifacts ``<RULE-ID>.Notebook`` trips the rule it is named for (Notebook Hygiene epic).

The folder name is the contract: ``NB-06.Notebook`` exists to trip NB-06, and
``NB-06-Pass.Notebook`` is its nearest clean twin. Each one is Fabric's own
Git-source export, written by ``tools/deploy_notebook_fixtures.py`` from the cells
in its ``FIXTURES`` table into ``fabric-artifacts/notebook/`` (the workspace's
``notebook`` folder), so these tests also hold the table and the committed files
to each other. Other notebooks the workspace syncs into that folder aren't fixtures.

    pytest tests/test_notebook_fixtures.py
"""

import importlib.util
import json
from pathlib import Path

import pytest

from fab_test.scripts._notebook_catalog import load_catalog
from fab_test.scripts._notebook_lint import analyze
from fab_test.scripts._notebook_source import CONTENT_FILES, load_notebook

pytestmark = pytest.mark.notebook

_REPO = Path(__file__).resolve().parent.parent
_ARTIFACTS = _REPO / "fabric-artifacts"
_CATALOG = load_catalog()
_RULE_IDS = {rule["id"] for rule in _CATALOG}


def _load_tool():
    spec = importlib.util.spec_from_file_location(
        "deploy_notebook_fixtures", _REPO / "tools" / "deploy_notebook_fixtures.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_TOOL = _load_tool()
_FOLDERS = sorted(
    folder for folder in (_ARTIFACTS / "notebook").glob("*.Notebook")
    if folder.stem.removesuffix("-Pass") in _RULE_IDS
)
_FAILING = [folder for folder in _FOLDERS if folder.stem in _RULE_IDS]
_PASSING = [folder for folder in _FOLDERS if folder.stem.endswith("-Pass")]

# Rules a fixture can't avoid beyond its own. A cell starting with %%html, or an
# R cell, isn't Python, so fab-test notes it as unread (NB-03, info). %%configure
# stopped being NB-03 on 2026-12-09, which took both NB-01 entries out. Shrink
# this; never grow it.
_KNOWN_EXTRA = {"NB-08": {"NB-03"}, "SPK-07": {"NB-03"}}


def _fired(folder: Path) -> set[str]:
    return {finding.rule for finding in analyze(load_notebook(folder), _CATALOG).findings}


def _ids(folders):
    return [pytest.param(folder, id=folder.stem) for folder in folders]


def test_given_the_catalog_should_have_a_failing_and_a_passing_fixture_for_every_rule():
    assert {folder.stem for folder in _FOLDERS} == _RULE_IDS | {f"{rule}-Pass" for rule in _RULE_IDS}


def test_given_the_fixture_table_should_have_a_committed_export_for_each_entry_and_no_other():
    assert {folder.stem for folder in _FOLDERS} == set(_TOOL.FIXTURES)


@pytest.mark.parametrize("folder", _ids(_FAILING))
def test_given_a_rules_fixture_should_report_that_rule_and_no_unrelated_one(folder):
    assert _fired(folder) == {folder.stem} | _KNOWN_EXTRA.get(folder.stem, set())


@pytest.mark.parametrize("folder", _ids(_PASSING))
def test_given_a_pass_fixture_should_not_report_its_rule(folder):
    assert _fired(folder) == _KNOWN_EXTRA.get(folder.stem, set())


@pytest.mark.parametrize("folder", _ids(_FOLDERS))
def test_given_a_fixture_should_be_fabrics_git_source_export_of_its_table_entry(folder):
    content = [path for path in folder.iterdir() if path.name in CONTENT_FILES]
    platform = json.loads((folder / ".platform").read_text(encoding="utf-8"))

    assert len(content) == 1
    assert content[0].read_text(encoding="utf-8").startswith("# Fabric notebook source\n")
    assert platform["metadata"] == {"type": "Notebook", "displayName": folder.stem}
    assert _TOOL.cells_of(content[0]) == _TOOL.expected_cells(folder.stem)

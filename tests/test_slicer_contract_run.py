"""Pairing slicer contracts with reports (PBIR Slicer Default State epic, Contract To JSON Logic).

In-process and tool-free: which contract a report gets, and what happens to
its ruleset. `test_slicer_rules_live.py` covers the same path end to end.
"""

import argparse
import datetime
import json
from pathlib import Path

import pytest
import yaml

from fab_test.scripts._slicer_contract_run import apply_slicer_contract, prepare_contracts, unused_contract_notices

LOGICAL_ID = "3a4f0bd3-6174-4bb8-a99c-175836b6b9eb"


def _contract(logical_id=LOGICAL_ID, selected=("Bad",), engine="fab-test"):
    rule = {"id": "r1", "type": "custom", "engine": engine,
            "implementation": {"page": "Overview", "selected": list(selected)}}
    return {"apiVersion": "v3.1.0", "kind": "DataContract", "id": "c", "version": "1", "status": "active",
            "customProperties": [{"property": "fabTestReport", "value": logical_id}],
            "schema": [{"name": "T", "properties": [{"name": "C", "quality": [rule]}]}]}


def _write(path: Path, document) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(document) if not isinstance(document, str) else document, encoding="utf-8")
    return path


def _report(root: Path, logical_id=LOGICAL_ID) -> Path:
    report = root / "Sales.Report"
    _write(report / ".platform", json.dumps({"config": {"logicalId": logical_id}}))
    return report


def _args(root: Path, analyzer="pbir", **extra) -> argparse.Namespace:
    settings = {"analyzer": analyzer, "artifact_dir": str(root), "output_dir": str(root / "out"),
                "as_of": datetime.date(2026, 11, 14), "contract": None}
    return argparse.Namespace(**{**settings, **extra})


def _base_rules(root: Path) -> Path:
    return _write(root / "base.json", json.dumps({"rules": [{"id": "PACKAGED"}]}))


@pytest.mark.pbir
def test_given_a_paired_contract_should_append_its_rules_to_that_reports_own_ruleset(tmp_path):
    report = _report(tmp_path)
    _write(tmp_path / "Sales.Report.odcs.yaml", _contract())
    args = _args(tmp_path)

    assert prepare_contracts(args) is None
    rules_path, summary, _unapplied = apply_slicer_contract(report, args, tmp_path / "out", _base_rules(tmp_path))

    ids = [r["id"] for r in json.loads(rules_path.read_text(encoding="utf-8"))["rules"]]
    assert ids[0] == "PACKAGED" and "CONTRACT.r1" in ids
    assert rules_path.parent == tmp_path / "out" / "pbir" / "Sales"
    assert json.loads(summary.read_text(encoding="utf-8"))["as_of"] == "2026-11-14"


@pytest.mark.pbir
def test_given_a_report_with_another_logical_id_should_leave_its_ruleset_alone(tmp_path):
    report = _report(tmp_path, logical_id="00000000-0000-0000-0000-000000000000")
    _write(tmp_path / "Sales.Report.odcs.yaml", _contract())
    args = _args(tmp_path)
    prepare_contracts(args)
    base = _base_rules(tmp_path)

    assert apply_slicer_contract(report, args, tmp_path / "out", base) == (base, None, "")


@pytest.mark.pbir
def test_given_an_explicit_contract_should_apply_it_whatever_the_logical_id(tmp_path):
    report = _report(tmp_path, logical_id="00000000-0000-0000-0000-000000000000")
    explicit = _write(tmp_path / "elsewhere" / "contract.yaml", _contract())
    args = _args(tmp_path / "empty", contract=str(explicit))
    (tmp_path / "empty").mkdir()

    prepare_contracts(args)
    _rules_path, summary, _unapplied = apply_slicer_contract(report, args, tmp_path / "out", _base_rules(tmp_path))

    assert summary is not None
    assert json.loads(summary.read_text(encoding="utf-8"))["file"] == str(explicit.resolve())


@pytest.mark.pbir
def test_given_a_pql_test_only_contract_should_not_read_it(tmp_path):
    _write(tmp_path / "Model.odcs.yaml", {"apiVersion": "v3.1.0", "schema": [
        {"name": "T", "properties": [{"name": "C", "quality": [{"type": "custom", "engine": "pql-test"}]}]}]})
    args = _args(tmp_path)

    assert prepare_contracts(args) is None
    assert args.slicer_contracts == {}


@pytest.mark.pbir
@pytest.mark.parametrize("files, message", [
    ({"a.odcs.yaml": _contract(), "b.odcs.yaml": _contract()}, "both pair with report"),
    ({"a.odcs.yaml": _contract(selected=["{nope}"])}, "'nope'"),
    ({"a.odcs.yaml": "engine: fab-test schema: [unclosed"}, "a.odcs.yaml"),
])
def test_given_a_contract_problem_should_exit_2_naming_it(tmp_path, capsys, files, message):
    for name, document in files.items():
        _write(tmp_path / name, document)

    assert prepare_contracts(_args(tmp_path)) == 2
    assert message in capsys.readouterr().err


@pytest.mark.pbir
def test_given_an_analyzer_that_never_runs_pbir_should_not_read_contracts(tmp_path):
    _write(tmp_path / "a.odcs.yaml", "schema: [unclosed")

    assert prepare_contracts(_args(tmp_path, analyzer="bpa")) is None


@pytest.mark.pbir
def test_given_broken_yaml_with_no_fab_test_rules_should_warn_and_skip_it(tmp_path, capsys):
    _write(tmp_path / "Model.odcs.yaml", "schema: [unclosed")
    args = _args(tmp_path)

    assert prepare_contracts(args) is None
    assert args.slicer_contracts == {} and "skipped" in capsys.readouterr().err


@pytest.mark.pbir
def test_given_a_broken_contract_for_another_report_should_say_every_contract_is_read(tmp_path, capsys):
    _write(tmp_path / "Other.Report.odcs.yaml", _contract(selected=["{nope}"]))

    assert prepare_contracts(_args(tmp_path, artifact="Sales")) == 2
    assert ("every *.odcs.yaml under --artifact-dir and fab-tests/ is read before any report runs, "
            "including ones for reports --artifact doesn't select") in capsys.readouterr().err


# Deployed reports pair by display name: getDefinition exports `.platform` with a zeroed logicalId,
# so a deployed report pairs with the contract of the local report carrying its display name.
UNASSIGNED = "00000000-0000-0000-0000-000000000000"


def _named_report(folder: Path, name: str, logical_id: str) -> Path:
    report = folder / f"{name}.Report"
    _write(report / ".platform", json.dumps({"metadata": {"type": "Report", "displayName": name},
                                             "config": {"logicalId": logical_id}}))
    return report


def _exported(root: Path, name="Sales") -> Path:
    return _named_report(root / "out" / "export" / "1234abcd", name, UNASSIGNED)


@pytest.mark.pbir
def test_given_an_exported_report_should_pair_by_the_local_reports_display_name(tmp_path):
    _named_report(tmp_path / "repo", "Sales", LOGICAL_ID)
    _write(tmp_path / "repo" / "Sales.Report.odcs.yaml", _contract())
    args = _args(tmp_path / "repo", output_dir=str(tmp_path / "out"))
    prepare_contracts(args)

    _rules, summary, unapplied = apply_slicer_contract(_exported(tmp_path, "SALES"), args, tmp_path / "out",
                                                       _base_rules(tmp_path))

    assert summary is not None and unapplied == ""
    assert json.loads(summary.read_text(encoding="utf-8"))["report_logical_id"] == LOGICAL_ID


@pytest.mark.pbir
def test_given_an_exported_report_no_local_report_names_should_run_only_the_pbir_rules(tmp_path):
    _named_report(tmp_path / "repo", "Sales", LOGICAL_ID)
    _write(tmp_path / "repo" / "Sales.Report.odcs.yaml", _contract())
    args = _args(tmp_path / "repo", output_dir=str(tmp_path / "out"))
    prepare_contracts(args)
    base = _base_rules(tmp_path)

    assert apply_slicer_contract(_exported(tmp_path, "Finance"), args, tmp_path / "out", base) == (base, None, "")


@pytest.mark.pbir
def test_given_a_local_report_with_no_contract_should_not_pair_by_its_name(tmp_path):
    other = "11111111-2222-3333-4444-555555555555"
    _named_report(tmp_path / "repo", "Sales", other)
    _named_report(tmp_path / "repo" / "elsewhere", "Finance", LOGICAL_ID)
    _write(tmp_path / "repo" / "Finance.Report.odcs.yaml", _contract())
    args = _args(tmp_path / "repo", output_dir=str(tmp_path / "out"))
    prepare_contracts(args)
    base = _base_rules(tmp_path)

    assert apply_slicer_contract(_exported(tmp_path, "Sales"), args, tmp_path / "out", base) == (base, None, "")


@pytest.mark.pbir
def test_given_two_local_reports_with_contracts_and_one_name_should_say_which_and_what_to_do(tmp_path):
    other = "11111111-2222-3333-4444-555555555555"
    _named_report(tmp_path / "repo" / "a", "Sales", LOGICAL_ID)
    _named_report(tmp_path / "repo" / "b", "Sales", other)
    _write(tmp_path / "repo" / "a.odcs.yaml", _contract())
    _write(tmp_path / "repo" / "b.odcs.yaml", _contract(logical_id=other))
    args = _args(tmp_path / "repo", output_dir=str(tmp_path / "out"))
    prepare_contracts(args)
    base = _base_rules(tmp_path)

    rules, summary, unapplied = apply_slicer_contract(_exported(tmp_path), args, tmp_path / "out", base)

    assert (rules, summary) == (base, None)
    assert unapplied.startswith("2 local reports are named 'Sales' (")
    assert str((tmp_path / "repo" / "a" / "Sales.Report").resolve()) in unapplied
    assert "WORKSPACE.Workspace/Sales and --contract FILE" in unapplied


@pytest.mark.pbir
def test_given_a_whole_run_should_name_each_contract_no_report_used_once(tmp_path):
    _named_report(tmp_path / "repo", "Sales", LOGICAL_ID)
    _write(tmp_path / "repo" / "Sales.Report.odcs.yaml", _contract())
    _write(tmp_path / "repo" / "Gone.Report.odcs.yaml", _contract(logical_id="99999999-2222-3333-4444-555555555555"))
    args = _args(tmp_path / "repo", output_dir=str(tmp_path / "out"))
    prepare_contracts(args)
    apply_slicer_contract(_exported(tmp_path), args, tmp_path / "out", _base_rules(tmp_path))

    notices = unused_contract_notices(args)

    assert len(notices) == 1 and "Gone.Report.odcs.yaml" in notices[0]
    assert "99999999-2222-3333-4444-555555555555" in notices[0]


@pytest.mark.pbir
@pytest.mark.parametrize("narrowing", [{"artifact": "Sales"}, {"resolved_target": object()}, {"contract": "x"}])
def test_given_a_run_narrowed_to_one_report_should_not_name_unused_contracts(tmp_path, narrowing):
    gone = _write(tmp_path / "Gone.Report.odcs.yaml", _contract())
    args = _args(tmp_path, **{k: str(gone) if k == "contract" else v for k, v in narrowing.items()})
    prepare_contracts(args)

    assert unused_contract_notices(args) == []


@pytest.mark.pbir
def test_given_a_pbir_run_should_print_each_unused_contract_once(tmp_path, monkeypatch, capsys):
    from fab_test.scripts import fab_test_execution
    from tests.conftest import _RunAnalyzerArgs

    _named_report(tmp_path / "repo", "Sales", LOGICAL_ID)
    _write(tmp_path / "repo" / "Gone.Report.odcs.yaml", _contract(logical_id="99999999-2222-3333-4444-555555555555"))
    args = _RunAnalyzerArgs(tmp_path / "repo", tmp_path / "out", output_format="text")
    args.analyzer, args.as_of, args.contract = "pbir", datetime.date(2026, 11, 14), None
    prepare_contracts(args)
    # Only the notice's wiring through _run_analyzer is under test; the real inspector run with
    # contracts is tests/test_analyzers_live.py (pbir, local and --workspace).
    monkeypatch.setattr(fab_test_execution, "_preflight", lambda *a, **k: None)
    monkeypatch.setattr(fab_test_execution, "_run_one_artifact", lambda name, artifact, *a: (artifact.stem, 0))

    fab_test_execution._run_analyzer("pbir", args, tmp_path / "out")

    printed = capsys.readouterr()
    assert (printed.out + printed.err).count("Gone.Report.odcs.yaml paired with no report in this run") == 1


@pytest.mark.pbir
def test_given_a_second_local_report_of_the_name_without_a_contract_should_not_guess(tmp_path):
    """dev/ has the contract, prod/ doesn't: the deployed one may be prod's, so it must not get dev's checks."""
    _named_report(tmp_path / "repo" / "dev", "Sales", LOGICAL_ID)
    _named_report(tmp_path / "repo" / "prod", "Sales", "11111111-2222-3333-4444-555555555555")
    _write(tmp_path / "repo" / "Sales.Report.odcs.yaml", _contract())
    args = _args(tmp_path / "repo", output_dir=str(tmp_path / "out"))
    prepare_contracts(args)
    base = _base_rules(tmp_path)

    rules, summary, unapplied = apply_slicer_contract(_exported(tmp_path), args, tmp_path / "out", base)

    assert (rules, summary) == (base, None) and unapplied.startswith("2 local reports are named 'Sales'")


@pytest.mark.pbir
def test_given_one_report_in_two_folders_should_pair_once(tmp_path):
    """The same report (one logicalId) found twice, as in a worktree copy, is not ambiguous."""
    _named_report(tmp_path / "repo", "Sales", LOGICAL_ID)
    _named_report(tmp_path / "repo" / "copy", "Sales", LOGICAL_ID)
    _write(tmp_path / "repo" / "Sales.Report.odcs.yaml", _contract())
    args = _args(tmp_path / "repo", output_dir=str(tmp_path / "out"))
    prepare_contracts(args)

    _rules, summary, unapplied = apply_slicer_contract(_exported(tmp_path), args, tmp_path / "out",
                                                       _base_rules(tmp_path))

    assert summary is not None and unapplied == ""


@pytest.mark.pbir
def test_given_an_ambiguous_name_should_pass_the_reason_to_the_wrapper(tmp_path):
    from fab_test.scripts._command_builders import build_pbir_command

    _named_report(tmp_path / "repo" / "a", "Sales", LOGICAL_ID)
    _named_report(tmp_path / "repo" / "b", "Sales", "11111111-2222-3333-4444-555555555555")
    _write(tmp_path / "repo" / "a.odcs.yaml", _contract())
    args = _args(tmp_path / "repo", output_dir=str(tmp_path / "out"), file_config={})
    prepare_contracts(args)

    command = build_pbir_command(_exported(tmp_path), args, tmp_path / "out")

    assert command[command.index("--contract-unapplied") + 1].startswith("2 local reports are named 'Sales'")

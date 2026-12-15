"""Contract tests for tools/security_sweep.py (Security Sweep epic).

The daily sweep (`.github/workflows/security-sweep.yml`) audits `dev`'s
uv.lock with pip-audit, asks this script which `uv lock -P` arguments fix
what it found with the smallest move, locks, audits again, and asks it for
the PR and issue text. The workflow is the script's only caller.

The fixture is real `pip-audit --format json` output for old pins of
requests, urllib3 and idna (descriptions trimmed), plus a package pip-audit
skipped and one with no advisories. The live proof is the workflow's dry run
on a PR that changes the sweep, and its scheduled run (epic, Live Proof).
"""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.fab_test

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPT = _ROOT / "tools" / "security_sweep.py"
_FIXTURE = _ROOT / "tests" / "fixtures" / "security-sweep" / "audit-before.json"


def _load():
    spec = importlib.util.spec_from_file_location("security_sweep", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up there
    spec.loader.exec_module(module)
    return module


tool = _load()


def _cli(*args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(_SCRIPT), *map(str, args)], capture_output=True, text=True, check=False)


def _before() -> dict:
    return json.loads(_FIXTURE.read_text(encoding="utf-8"))


def _audit(*deps) -> dict:
    """pip-audit JSON for (name, version, [(id, [fix versions])...]) tuples."""
    return {"dependencies": [{"name": n, "version": v, "vulns": [
        {"id": i, "fix_versions": f, "aliases": [], "description": ""} for i, f in vulns]}
        for n, v, vulns in deps], "fixes": []}


# --- plan ---------------------------------------------------------------

def test_given_the_real_audit_should_move_each_package_to_the_lowest_version_fixing_all_its_advisories():
    plan = tool.plan(_before())

    assert plan.upgrades == {"requests": ("2.25.0", "2.33.0"), "urllib3": ("1.26.4", "2.8.0"), "idna": ("3.7", "3.15")}
    assert tool.upgrade_args(plan) == ["--upgrade-package=idna==3.15", "--upgrade-package=requests==2.33.0",
                                       "--upgrade-package=urllib3==2.8.0"]


@pytest.mark.parametrize(("fixes", "expected"), [
    # one advisory, fixes on two lines: stay on the installed major
    ([("A", ["1.26.17", "2.0.6"])], "1.26.17"),
    # the highest needed wins, still on the installed line
    ([("A", ["1.26.5"]), ("B", ["1.26.18", "2.0.7"])], "1.26.18"),
    # an advisory fixed only on the next major forces the move
    ([("A", ["1.26.18", "2.0.7"]), ("B", ["2.6.0"])], "2.6.0"),
    # a fix at or below the installed version is no fix for it
    ([("A", ["1.26.4", "2.0.1"])], "2.0.1"),
    # versions compare as versions, not strings ("1.26.10" > "1.26.9")
    ([("A", ["1.26.9"]), ("B", ["1.26.10"])], "1.26.10"),
    # near-miss: B's 2.0.3 is on A's 2.0 line, where A is fixed only at 2.0.7
    ([("A", ["1.26.18", "2.0.7"]), ("B", ["2.0.3"])], "2.0.7"),
])
def test_given_fix_versions_should_pick_the_smallest_move(fixes, expected):
    assert tool.plan(_audit(("urllib3", "1.26.4", fixes))).upgrades == {"urllib3": ("1.26.4", expected)}


def test_given_a_fix_on_a_later_minor_line_should_pick_that_lines_fix_not_the_other_advisorys():
    # A is fixed on 4.2 only at 4.2.7, so B's 4.2.5 would leave A open
    fixes = [("A", ["4.1.13", "4.2.7"]), ("B", ["4.2.5"])]

    assert tool.plan(_audit(("django", "4.1.5", fixes))).upgrades == {"django": ("4.1.5", "4.2.7")}


@pytest.mark.parametrize(("version", "fixes", "expected"), [
    ("2.0.3", ["1.26.18", "2.0.7"], False),  # on the 2.0 line, below its fix
    ("2.0.7", ["1.26.18", "2.0.7"], True),
    ("1.26.20", ["1.26.18", "2.0.7"], True),  # past its own line's fix
    ("1.26.17", ["1.26.18", "2.0.7"], False),
    ("2.1.0", ["1.26.18", "2.0.7"], True),  # past every fix
])
def test_given_a_version_should_say_whether_it_is_past_an_advisorys_fix(version, fixes, expected):
    assert tool.fixes(tool.Version(version), [tool.Version(f) for f in fixes]) is expected


def test_given_an_advisory_with_no_fixed_version_should_list_it_unfixable_and_leave_the_package_alone():
    plan = tool.plan(_audit(("pkg", "1.0", [("A", ["1.1"]), ("B", [])]), ("other", "2.0", [("C", ["2.1"])])))

    assert plan.upgrades == {"other": ("2.0", "2.1")}
    assert plan.unfixable == [("pkg", "1.0", "B")]


def test_given_no_vulnerabilities_should_print_no_arguments(tmp_path):
    clean = tmp_path / "audit.json"
    clean.write_text(json.dumps(_audit(("tabulate", "0.9.0", []))), encoding="utf-8")

    proc = _cli("plan", clean)

    assert (proc.returncode, proc.stdout) == (0, "")


def test_given_the_cli_should_print_one_argument_per_line():
    proc = _cli("plan", _FIXTURE)

    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.splitlines() == tool.upgrade_args(tool.plan(_before()))


@pytest.mark.parametrize("content", ["", "not json", "[]", '{"fixes": []}', '{"dependencies": {}}'])
def test_given_output_that_isnt_pip_audit_json_should_exit_2_naming_the_file(tmp_path, content):
    bad = tmp_path / "audit.json"
    bad.write_text(content, encoding="utf-8")

    proc = _cli("plan", bad)

    assert (proc.returncode, proc.stdout) == (2, "")
    assert f"{bad} is not pip-audit JSON (--format json)" in proc.stderr


# --- report -------------------------------------------------------------

def _after_partial_fix() -> dict:
    """requests and idna fixed; urllib3's lock failed to move."""
    after = _before()
    for dep in after["dependencies"]:
        if dep["name"] == "requests":
            dep.update(version="2.33.0", vulns=[])
        if dep["name"] == "idna":
            dep.update(version="3.15", vulns=[])
    return after


def test_given_fixed_packages_should_list_each_with_its_versions_and_closed_advisories():
    report = tool.report(_before(), _after_partial_fix())

    assert report["fixed"] == [
        {"name": "idna", "from": "3.7", "to": "3.15", "closes": ["PYSEC-2026-215"]},
        {"name": "requests", "from": "2.25.0", "to": "2.33.0",
         "closes": ["PYSEC-2023-74", "PYSEC-2026-1872", "PYSEC-2026-1873", "PYSEC-2026-2275"]},
    ]
    assert report["pr_title"] == "fix(deps): patch 5 known vulnerabilities in idna, requests"
    assert "| `requests` | 2.25.0 | 2.33.0 | PYSEC-2023-74 (GHSA-j8r2-6x86-q33q, CVE-2023-32681)" in report["pr_body"]


def test_given_a_move_to_a_new_major_version_should_flag_it_for_review():
    before = _audit(("urllib3", "1.26.4", [("A", ["2.6.0"])]))
    after = _audit(("urllib3", "2.6.0", []))

    body = tool.report(before, after)["pr_body"]

    assert "| `urllib3` | 1.26.4 | 2.6.0 **(new major version)** | A |" in body


def test_given_vulnerabilities_left_after_the_lock_should_name_them_in_a_stably_titled_issue():
    report = tool.report(_before(), _after_partial_fix())

    assert report["issue_title"] == "Security sweep: known vulnerabilities without an automatic fix"
    assert "| `urllib3` | 1.26.4 | PYSEC-2023-192 | 1.26.17, 2.0.6 |" in report["issue_body"]
    assert "| `requests`" not in report["issue_body"]


def test_given_an_advisory_with_no_fix_should_say_so_in_the_issue():
    before = _audit(("pkg", "1.0", [("A", [])]))

    assert "| `pkg` | 1.0 | A | none yet |" in tool.report(before, before)["issue_body"]


def test_given_everything_fixed_should_write_no_issue():
    before = _audit(("idna", "3.7", [("A", ["3.15"])]))
    report = tool.report(before, _audit(("idna", "3.15", [])))

    assert (report["remaining"], report["issue_body"]) == ([], None)
    assert report["pr_title"] == "fix(deps): patch 1 known vulnerability in idna"


def test_given_a_package_the_lock_removed_should_count_it_fixed():
    before = _audit(("idna", "3.7", [("A", ["3.15"])]), ("tabulate", "0.9.0", []))

    report = tool.report(before, _audit(("tabulate", "0.9.0", [])))

    assert report["fixed"] == [{"name": "idna", "from": "3.7", "to": "removed", "closes": ["A"]}]
    assert "| `idna` | 3.7 | removed | A |" in report["pr_body"]
    assert report["pr_title"] == "fix(deps): patch 1 known vulnerability in idna"


def test_given_a_package_pip_audit_skipped_should_say_it_was_not_audited():
    report = tool.report(_before(), _after_partial_fix())

    assert "Not audited: `fab-test` (Dependency not found on PyPI" in report["pr_body"]


def test_given_the_report_cli_should_write_json(tmp_path):
    after = tmp_path / "after.json"
    after.write_text(json.dumps(_after_partial_fix()), encoding="utf-8")
    out = tmp_path / "report.json"

    proc = _cli("report", _FIXTURE, after, "--out", out)

    assert proc.returncode == 0, proc.stderr
    assert json.loads(out.read_text(encoding="utf-8")) == tool.report(_before(), _after_partial_fix())


# --- auto-merge ---------------------------------------------------------

@pytest.mark.parametrize(("rules", "expected"), [
    ([], False),
    ([{"type": "deletion"}, {"type": "pull_request"}], False),
    ([{"type": "deletion"}, {"type": "required_status_checks", "parameters": {}}], True),
])
def test_given_devs_branch_rules_should_allow_auto_merge_only_when_checks_are_required(rules, expected):
    assert tool.auto_merge_allowed(rules) is expected


def test_given_the_auto_merge_cli_should_print_true_or_false(tmp_path):
    rules = tmp_path / "rules.json"
    rules.write_text('[{"type": "required_status_checks"}]', encoding="utf-8")

    proc = _cli("auto-merge", rules)

    assert (proc.returncode, proc.stdout) == (0, "true\n")

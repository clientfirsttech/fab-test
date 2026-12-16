"""The R and Python visual rules name exactly the script visuals, measured with PBIR Inspector.

Both visual types stop working in the Power BI service in May 2027 (PBIR R and
Python Visuals epic). These run a plain `fab-test pbir`, no `--rules-path`, so
they also prove the packaged ruleset carries the rules. `R and Python Visuals`
was saved by Power BI Desktop and has one visual of each kind on one page;
`ThinReport` has none, and one AppSource custom visual. The deployed copy is
checked by `tests/test_analyzers_live.py`.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.pbir]

ARTIFACTS = Path(__file__).resolve().parents[1] / "fabric-artifacts"
PYTHON, R = "NO_PYTHON_VISUALS", "NO_R_VISUALS"


@pytest.fixture(scope="module", autouse=True)
def inspector() -> None:
    from fab_test.scripts._readiness import resolve_tool

    try:
        resolve_tool("pbir", argparse.Namespace())
    except (RuntimeError, OSError) as exc:  # UnsupportedPlatformError is a RuntimeError
        pytest.skip(f"PBIR Inspector unavailable: {exc}")


def _flagged(report: Path, tmp_path: Path) -> dict[str, list[tuple[str, list[str]]]]:
    """Run `fab-test pbir`; return each rule's failures as (page folder, visual names)."""
    out = tmp_path / "out"
    proc = subprocess.run(
        [sys.executable, "-m", "fab_test.scripts.fab_test", "pbir", str(report), "--output-dir", str(out)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONIOENCODING": "utf-8", "GITHUB_ACTIONS": "", "CI": ""},
        check=False,
    )
    [native] = list(out.glob("pbir/*/native.json/*.json"))
    results = json.loads(native.read_text(encoding="utf-8-sig"))["Results"]
    assert {PYTHON, R} <= {r["RuleId"] for r in results}, f"the packaged rules did not run\n{proc.stdout[-2000:]}"
    return {
        rule: sorted(
            (Path(r["ItemPath"].replace("\\", "/")).parent.name, sorted(r["Actual"]))
            for r in results
            if r["RuleId"] == rule and not r["Pass"]
        )
        for rule in (PYTHON, R)
    }


def test_given_a_desktop_saved_report_should_name_each_visual_under_its_own_rule(tmp_path):
    assert _flagged(ARTIFACTS / "R and Python Visuals.Report", tmp_path) == {
        PYTHON: [("70fa44c437e702893d3e", ["0aab07bb2d80031115cc"])],
        R: [("70fa44c437e702893d3e", ["357357b4176c2d8354e4"])],
    }


def test_given_no_script_visuals_should_pass_even_with_a_custom_visual(tmp_path):
    assert _flagged(ARTIFACTS / "ThinReport.Report", tmp_path) == {PYTHON: [], R: []}


def test_given_script_visuals_across_pages_should_report_per_page_and_include_hidden_ones(tmp_path):
    report = tmp_path / "Pages.Report"
    shutil.copytree(ARTIFACTS / "ThinReport.Report", report)
    changes = {
        "2524761709751832a270": ("pythonVisual", False),
        "bce4d7a0c0826ba2b322": ("pythonVisual", True),
        "df89a190bca70b12b743": ("scriptVisual", True),
    }
    for name, (visual_type, hidden) in changes.items():
        [path] = report.glob(f"definition/pages/*/visuals/{name}/visual.json")
        data = json.loads(path.read_text(encoding="utf-8"))
        data["visual"]["visualType"] = visual_type
        data["isHidden"] = hidden
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    assert _flagged(report, tmp_path) == {
        PYTHON: [
            ("1ec0220db4a1a120db19", ["bce4d7a0c0826ba2b322"]),
            ("6c8284d4d466918cdb1c", ["2524761709751832a270"]),
        ],
        R: [("6c8284d4d466918cdb1c", ["df89a190bca70b12b743"])],
    }

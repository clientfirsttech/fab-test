"""`fab-test rules a11y` against the real, pinned pbir-a11y (Rules Catalog epic, decision 2).

`tests/test_a11y_rules.py` parses output recorded from v0.6.0; this runs the
tool itself, so a pbir-a11y release that changes `explain`'s text fails here
before users see an "a11y: couldn't read" line. The fixture installs the pin
the way a run does (`fab-test rules` itself never installs it). Live CI runs
this file in the job that sets up Node.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.a11y]

RECORDED = Path(__file__).parent / "fixtures" / "a11y-explain-0.6.0" / "_list.txt"


@pytest.fixture(scope="module", autouse=True)
def pbir_a11y() -> None:
    from fab_test.scripts._readiness import resolve_tool

    if shutil.which("node") is None:
        pytest.skip("Node isn't installed, so pbir-a11y can't run here")
    try:
        resolve_tool("a11y", argparse.Namespace())
    except (RuntimeError, OSError) as exc:
        pytest.skip(f"pbir-a11y unavailable: {exc}")


def test_given_the_pinned_pbir_a11y_should_list_every_category_it_explains():
    from fab_test.scripts._a11y_rules import parse_category_names

    proc = subprocess.run(
        [sys.executable, "-m", "fab_test.scripts.fab_test", "rules", "a11y", "--format", "json"],
        capture_output=True, text=True, encoding="utf-8", check=False,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )

    document = json.loads(proc.stdout)
    expected = parse_category_names(RECORDED.read_text(encoding="utf-8"))
    assert (proc.returncode, document["problems"]) == (0, [])
    assert [rule["id"] for rule in document["rules"]] == sorted(expected, key=str.lower)  # listed by ID
    assert all(rule["description"] and rule["origin"].startswith("pbir-a11y ") for rule in document["rules"])

"""Contract tests for tools/changed_branch_coverage.py (Test Quality epic, Branch Coverage On Changed Lines).

80% line coverage over the package says nothing about the error branch a PR
just added. The script reads `coverage json` (run with branch coverage) and
the PR's `git diff`, and lists the changed lines that never ran and the
branches out of changed lines that were never taken. It reports; it doesn't
gate (decided after a week of reports).
"""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.fab_test

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPT = _ROOT / "tools" / "changed_branch_coverage.py"


def _load():
    spec = importlib.util.spec_from_file_location("changed_branch_coverage", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tool = _load()

DIFF = """diff --git a/src/fab_test/scripts/a.py b/src/fab_test/scripts/a.py
index 1..2 100644
--- a/src/fab_test/scripts/a.py
+++ b/src/fab_test/scripts/a.py
@@ -10,0 +11,3 @@ def f():
+    if x:
+        return 1
+    return 2
@@ -40 +43 @@ def g():
-    old
+    new
diff --git a/tests/test_a.py b/tests/test_a.py
--- a/tests/test_a.py
+++ b/tests/test_a.py
@@ -1,0 +2 @@
+def test_a(): pass
diff --git a/src/fab_test/scripts/gone.py b/src/fab_test/scripts/gone.py
deleted file mode 100644
--- a/src/fab_test/scripts/gone.py
+++ /dev/null
@@ -1,2 +0,0 @@
-x = 1
-y = 2
"""


def test_given_a_diff_should_list_each_files_added_lines():
    assert tool.changed_lines(DIFF) == {
        "src/fab_test/scripts/a.py": {11, 12, 13, 43},
        "tests/test_a.py": {2},
    }


def _coverage(missing_lines, missing_branches):
    return {"files": {"src\\fab_test\\scripts\\a.py": {"missing_lines": missing_lines,
                                                      "missing_branches": missing_branches}}}


def test_given_coverage_should_report_only_what_is_on_changed_lines():
    report = tool.gaps(_coverage([12, 99], [[11, 12], [12, 13], [50, 51]]), tool.changed_lines(DIFF))

    # 12->13 is out of a line that never ran: the line already says it
    assert report == {"src/fab_test/scripts/a.py": {"lines": [12], "branches": [(11, 12)]}}


def test_given_everything_changed_ran_should_report_nothing():
    assert tool.gaps(_coverage([99], [[50, 51]]), tool.changed_lines(DIFF)) == {}


def test_given_a_branch_to_the_exit_should_show_it_as_exit():
    report = tool.gaps(_coverage([], [[13, -10]]), tool.changed_lines(DIFF))

    assert tool.markdown(report) == (
        "| File | Changed lines never run | Branches never taken |\n|---|---|---|\n"
        "| `src/fab_test/scripts/a.py` |  | 13->exit |\n")


def test_given_no_gaps_should_say_so_in_one_line():
    assert tool.markdown({}) == "Every measured changed line ran, and every branch out of one was taken.\n"


def test_given_changed_files_coverage_doesnt_measure_should_name_them():
    not_measured = tool.unmeasured(_coverage([], []), tool.changed_lines(DIFF))

    assert not_measured == ["tests/test_a.py"]
    assert tool.markdown({}, not_measured).endswith("\nNot measured (outside `src/fab_test`): `tests/test_a.py`\n")


def test_given_an_added_line_that_starts_with_plus_plus_should_stay_in_its_file():
    diff = ("--- a/src/x.py\n+++ b/src/x.py\n@@ -1,0 +2,2 @@\n+++ counter\n+y = 1\n"
            "@@ -9,0 +11 @@\n+z = 2\n")

    assert tool.changed_lines(diff) == {"src/x.py": {2, 3, 11}}


def test_given_the_cli_should_write_the_markdown_report(tmp_path):
    coverage = tmp_path / "coverage.json"
    coverage.write_text('{"files": {}}', encoding="utf-8")
    diff = tmp_path / "pr.diff"
    diff.write_text(DIFF, encoding="utf-8")

    proc = subprocess.run([sys.executable, str(_SCRIPT), str(coverage), "--diff-file", str(diff)],
                          capture_output=True, text=True, check=False)

    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.startswith("Every measured changed line ran")
    assert "`tests/test_a.py`" in proc.stdout

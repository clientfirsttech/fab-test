"""Report the changed lines a PR's tests never ran, and the branches out of them never taken.

    coverage json -o coverage.json          # after a run with --cov-branch
    python tools/changed_branch_coverage.py coverage.json --base origin/dev

Prints a Markdown table (for `$GITHUB_STEP_SUMMARY`) and always exits 0: a
report, not a gate, until a week of reports says where the bar belongs
(Test Quality epic). `--diff-file` reads a saved `git diff -U0` instead.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

_FILE = re.compile(r"^\+\+\+ (?:b/)?(.+)$")
_HUNK = re.compile(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@")


def changed_lines(diff: str) -> dict[str, set[int]]:
    """{path: added or changed line numbers in the new file}, from a unified diff."""
    found: dict[str, set[int]] = {}
    path = None
    for line in diff.splitlines():
        if line.startswith("+++ "):
            match = _FILE.match(line)
            path = None if not match or match.group(1) == "/dev/null" else match.group(1)
            continue
        hunk = _HUNK.match(line)
        if hunk and path:
            start, count = int(hunk.group(1)), int(hunk.group(2) or 1)
            if count:
                found.setdefault(path, set()).update(range(start, start + count))
    return found


def gaps(coverage: dict, changed: dict[str, set[int]]) -> dict[str, dict[str, list]]:
    """Per changed file, its changed lines never run and branches (from a changed line) never taken."""
    report = {}
    for name, data in coverage.get("files", {}).items():
        path = name.replace("\\", "/")
        lines = changed.get(path, set())
        missing = sorted(n for n in data.get("missing_lines", []) if n in lines)
        branches = sorted((a, b) for a, b in data.get("missing_branches", []) if a in lines)
        if missing or branches:
            report[path] = {"lines": missing, "branches": branches}
    return report


def markdown(report: dict[str, dict[str, list]]) -> str:
    if not report:
        return "Every changed line ran, and every branch out of one was taken.\n"
    rows = ["| File | Changed lines never run | Branches never taken |", "|---|---|---|"]
    for path, gap in sorted(report.items()):
        branches = ", ".join(f"{a}→{'exit' if b < 0 else b}" for a, b in gap["branches"])
        rows.append(f"| `{path}` | {', '.join(map(str, gap['lines']))} | {branches} |")
    return "\n".join(rows) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("coverage_json", type=Path)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--base", default="origin/dev", help="Branch the PR merges into [default: origin/dev]")
    source.add_argument("--diff-file", type=Path, help="A saved `git diff -U0` to read instead")
    args = parser.parse_args(argv)
    if args.diff_file:
        diff = args.diff_file.read_text(encoding="utf-8")
    else:
        diff = subprocess.run(["git", "diff", "-U0", f"{args.base}...HEAD"], capture_output=True, text=True,
                              encoding="utf-8", check=True).stdout
    coverage = json.loads(args.coverage_json.read_text(encoding="utf-8"))
    sys.stdout.write(markdown(gaps(coverage, changed_lines(diff))))
    return 0


if __name__ == "__main__":
    sys.exit(main())

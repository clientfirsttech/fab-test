"""BUD-01 to BUD-03: AIDD's module budgets over the app's own source (decision 6).

Lines are counted as ``aidd churn`` counts them (``text.split("\\n").length``),
so CRLF and LF agree and a trailing newline counts, and need no Node.
Complexity is the pinned helper's per-function score, which equals
``aidd churn``'s per-file maximum (tests/fixtures/fabric_app_churn_golden.json).
Tests, ``.d.ts``, ``*.gen.*`` and ``@generated`` files are never measured;
``@generated`` files still go to the helper, since CON-04 reads Rayfin's
generated connector wiring from the same run.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

from ._fabric_app_config_rules import Hit
from ._fabric_app_helper import HelperUnavailableError
from ._fabric_app_project import MAX_SOURCE_BYTES, SKIPPED_DIRS, file_size

Measure = Callable[[list[Path]], dict[Path, dict[str, Any]]]

SOURCE_SUFFIXES = frozenset({".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"})  # aidd's jsTsExtensions
_SKIPPED_NAME = re.compile(r"\.(?:test|spec)\.[^.]+$|\.d\.[cm]?ts$|\.gen\.[^.]+$")
# A comment line carrying the marker, anywhere: Rayfin's wiring banner sits below an app-owned import region.
_GENERATED = re.compile(r"^\s*(?://|/\*|\*).*@generated\b", re.MULTILINE)
_JSX = (".tsx", ".jsx")
_SKIPPED = SKIPPED_DIRS | {"__tests__"}
_REACT_NOTE = ("; a React component is one function to the complexity counter, so each JSX conditional counts: "
               "move branches into smaller components or helpers (https://github.com/clientfirsttech/fab-test/blob/"
               "main/docs/FABRIC-APP-RULES.md#react-components-and-bud-03)")


class Budgets(NamedTuple):
    hits: list[Hit]
    skipped: dict[str, str]
    notices: list[str]  # files the helper couldn't parse: fab-test's gap, not the app's
    unapplied: str  # why BUD-03 couldn't run here, or ""


def count_lines(text: str) -> int:
    return text.count("\n") + 1


def generated(text: str) -> bool:
    """A ``@generated`` comment line: a tool wrote the file (``@generated`` in a string doesn't count)."""
    return _GENERATED.search(text) is not None


def budget_files(root: Path) -> dict[Path, str]:
    """The app's own JS and TS files and their text, never tests, declarations or generated code."""
    return {path: text for path, text in source_files(root).items() if not generated(text)}


def source_files(root: Path) -> dict[Path, str]:
    """The project's JS and TS files and their text, generated ones included; never tests or declarations. Every
    rule that reads source sends the helper this list, so one Node run serves them all. A file over
    ``MAX_SOURCE_BYTES`` is built or vendored code, and is never read."""
    found = {}
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in _SKIPPED and not d.startswith(".fab-test"))
        for name in sorted(names):
            path = Path(folder) / name
            if path.suffix not in SOURCE_SUFFIXES or _SKIPPED_NAME.search(name):
                continue
            size = file_size(path)
            if size is None or size > MAX_SOURCE_BYTES:
                continue
            try:
                text = path.read_bytes().decode("utf-8", errors="replace")  # no newline translation, as aidd
            except OSError:
                continue
            found[path] = text
    return found


def _sizes(root: Path, files: dict[Path, str], soft: int, hard: int) -> list[Hit]:
    hits = []
    for path, text in files.items():
        lines = count_lines(text)
        name = path.relative_to(root).as_posix()
        if lines > hard:
            hits.append(Hit("BUD-02", 1, f"{lines} lines, over the hard budget of {hard}; split it into smaller "
                                         "modules", name))
        elif lines > soft:
            hits.append(Hit("BUD-01", 1, f"{lines} lines, over the budget of {soft}; split it before it reaches "
                                         f"{hard}", name))
    return hits


def parse_notices(root: Path, measured: dict[Path, dict[str, Any]]) -> list[str]:
    """Files the helper couldn't parse: fab-test's gap, not the app's, so a notice and never a finding."""
    return [f"{path.relative_to(root).as_posix()} couldn't be parsed ({result['error']}), so the rules that read "
            "source code skipped it" for path, result in sorted(measured.items()) if "error" in result]


def _complexity(root: Path, measured: dict[Path, dict[str, Any]], limit: int) -> list[Hit]:
    hits, noted = [], False
    for path, result in sorted(measured.items()):
        name = path.relative_to(root).as_posix()
        if "error" in result:
            continue
        for function in result.get("functions", []):
            if function["complexity"] <= limit:
                continue
            note = _REACT_NOTE if path.suffix in _JSX and not noted else ""
            noted = noted or bool(note)
            hits.append(Hit("BUD-03", function["line"], f"a function with complexity {function['complexity']}, over "
                                                        f"the budget of {limit}; split it into smaller functions{note}",
                            name))
    return hits


def _setting(settings: dict[str, dict[str, Any]], rule: str, key: str, default: int) -> int:
    return int(settings.get(rule, {}).get(key, default))


def budget_hits(root: Path, settings: dict[str, dict[str, Any]], measure: Measure | None) -> Budgets:
    """BUD-01 and 02 from line counts; BUD-03 from ``measure``, or not at all when it's ``None`` (disabled)."""
    files = source_files(root)
    own = {path: text for path, text in files.items() if not generated(text)}
    hits = _sizes(root, own, _setting(settings, "BUD-01", "max_lines", 400),
                  _setting(settings, "BUD-02", "max_lines", 800))
    if measure is None or not files:
        return Budgets(hits, {}, [], "")
    try:
        measured = measure(list(files))
    except HelperUnavailableError as exc:
        reason = str(exc)
        return Budgets(hits, {"BUD-03": reason}, [], reason)
    scored = {path: result for path, result in measured.items() if path in own}
    complexity = _complexity(root, scored, _setting(settings, "BUD-03", "max_complexity", 9))
    return Budgets([*hits, *complexity], {}, parse_notices(root, measured), "")

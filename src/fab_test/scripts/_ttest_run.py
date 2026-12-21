"""Run T-TEST tests one at a time and classify each (sqldb-t-test epic, Run Tests).

Upstream's ``test.run`` reports through info messages and raises when a test
fails, with no results table. So fab-test lists the tests itself, selects them
as ``test.run`` would, and runs each alone with ``EXEC test.run @test_names``:
upstream keeps its hooks and logging, and fab-test gets one verdict per test.
The shapes below were read from a live Fabric SQL database on 2026-12-19
(upstream 5abb096b). A test is never run twice in one run: one without its own
``BEGIN TRAN/ROLLBACK`` may already have written.
"""

from __future__ import annotations

import math
import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

LIST_SQL = ("SELECT test_proc_full_name, test_proc_schema_name, test_proc_name, tested_object_main_schema_name "
            "FROM test.test_procedures ORDER BY test_proc_full_name")
RUN_SQL = "EXEC test.run @test_names = ?"
TRANCOUNT_SQL = "SELECT @@TRANCOUNT"
ROLLBACK_SQL = "IF @@TRANCOUNT > 0 ROLLBACK"
DEFAULT_SCHEMA = "tests"

_SHIPPED = re.compile(r"create\s+or\s+alter\s+proc(?:edure)?\s+\[tests\]\.\[([^\]]+)\]", re.IGNORECASE)
# A definition starts its line: ``exec(N'create proc ...')`` in dynamic SQL is a string, not a procedure.
_LOCAL = re.compile(r"^[ \t]*create\s+(?:or\s+alter\s+)?proc(?:edure)?\s+(\[[^\]]+\]|\w+)\s*\.\s*(\[[^\]]+\]|[\w.@]+)",
                    re.IGNORECASE | re.MULTILINE)
_VERDICT = re.compile(r"\|\s*(FAILED|ERROR)\s*\|\s*Line:\s*(\d+)\s*\|\s?(.*?)(?:\n<Procedure:>.*)?\Z", re.DOTALL)
_EXPECTED = re.compile(r"expected:\s*<(.*?)>\s*\n\s*but was\s*:\s*<(.*?)>", re.DOTALL)
_ODBC_PREFIX = re.compile(r"^(?:\[(?:Microsoft|ODBC[^\]]*|SQL Server)\])+")
_TIMEOUT_STATES = frozenset({"HYT00", "HYT01"})


@dataclass(frozen=True)
class TestCase:
    name: str  # [schema].[procedure], as test.test_procedures spells it
    schema: str
    procedure: str
    tested_schema: str | None


@dataclass(frozen=True)
class Selection:
    """test.run's own filters: ``|``-separated names or LIKE patterns, comma-separated schemas."""

    test_names: str = ""
    exclude_test_names: str = ""
    schemas: str = ""
    exclude_schemas: str = ""


@dataclass(frozen=True)
class TestResult:
    case: TestCase
    outcome: str  # passed | failed | error | skipped
    message: str = ""
    line: int | None = None
    expected: str | None = None
    actual: str | None = None
    messages: tuple[str, ...] = ()
    duration_ms: int = 0
    open_transaction: bool = False


def shipped_tests(script_text: str) -> frozenset[str]:
    """The test procedures upstream's install.sql creates: never reported as the user's."""
    return frozenset(f"[tests].[{name}]".lower() for name in _SHIPPED.findall(script_text))


def list_tests(connection: Any) -> list[TestCase]:
    cursor = connection.cursor()
    try:
        cursor.execute(LIST_SQL)
        return [TestCase(str(name), str(schema), str(proc), tested) for name, schema, proc, tested in cursor.fetchall()]
    finally:
        cursor.close()


def _split(text: str, separator: str) -> list[str]:
    return [part.strip() for part in text.split(separator) if part.strip()]


def _bracket(body: str) -> str:
    """A LIKE ``[...]`` body as a regex class: a dash between two characters is a range, any other is literal."""
    return "".join("-" if char == "-" and 0 < at < len(body) - 1 else re.escape(char) for at, char in enumerate(body))


def _like(pattern: str) -> re.Pattern[str]:
    """SQL LIKE as a regex: ``%``, ``_`` and ``[...]``; case-insensitive, as the default collation is."""
    parts, index = [], 0
    while index < len(pattern):
        char = pattern[index]
        close = pattern.find("]", index + 1) if char == "[" else -1
        if close > index:
            body = pattern[index + 1:close]
            negated = body.startswith("^")
            parts.append("[" + "^" * negated + _bracket(body[negated:]) + "]")
            index = close + 1
            continue
        parts.append(".*" if char == "%" else "." if char == "_" else re.escape(char))
        index += 1
    return re.compile("".join(parts), re.IGNORECASE | re.DOTALL)


def _matches(token: str, case: TestCase) -> bool:
    """test.run's rule: an exact procedure name, else LIKE on ``schema.procedure``; ``[schema].`` is literal."""
    if token.lower() == case.name.lower():
        return True
    prefix = f"[{case.schema}].".lower()
    pattern = case.schema + "." + token[len(prefix):] if token.lower().startswith(prefix) else token
    if token.startswith("[") and "]." in token and pattern is token:
        return False
    return bool(_like(pattern).fullmatch(f"{case.schema}.{case.procedure}"))


def _in_schemas(case: TestCase, selection: Selection) -> bool:
    excluded = {s.lower() for s in _split(selection.exclude_schemas, ",")}
    if case.schema.lower() in excluded:
        return False
    if selection.schemas:
        return case.schema.lower() in {s.lower() for s in _split(selection.schemas, ",")}
    return bool(selection.test_names) or case.schema.lower() == DEFAULT_SCHEMA


def select_tests(cases: list[TestCase], selection: Selection,
                 shipped: frozenset[str]) -> tuple[list[TestCase], list[str]]:
    """(the tests to run, the include names that matched no test), without upstream's own tests."""
    include, exclude = _split(selection.test_names, "|"), _split(selection.exclude_test_names, "|")
    unmatched = [token for token in include if not any(_matches(token, case) for case in cases)]
    selected = [case for case in cases
                if case.name.lower() not in shipped and _in_schemas(case, selection)
                and (not include or any(_matches(token, case) for token in include))
                and not any(_matches(token, case) for token in exclude)]
    return selected, unmatched


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _said(exc: BaseException) -> str:
    text = str(exc)
    return text.split("DDBC Error: ", 1)[-1] if "DDBC Error: " in text else text


def _failure(case: TestCase, exc: BaseException, elapsed: float) -> TestResult:
    if getattr(exc, "sqlstate", None) in _TIMEOUT_STATES:
        return TestResult(case, "error", f"timed out after {elapsed:.0f} s and was cancelled")
    verdict = _VERDICT.search(_said(exc).replace("\r\n", "\n"))
    if verdict is None:
        return TestResult(case, "error", _one_line(_ODBC_PREFIX.sub("", _said(exc))))
    kind, line, message = verdict.groups()
    values = _EXPECTED.search(message)
    return TestResult(case, "failed" if kind == "FAILED" else "error", message.strip(), int(line),
                      *(values.groups() if values else (None, None)))


def _scalar(connection: Any, sql: str) -> Any:
    cursor = connection.cursor()
    try:
        cursor.execute(sql)
        return cursor.fetchone()[0] if sql == TRANCOUNT_SQL else None
    finally:
        cursor.close()


def _run_one(connection: Any, case: TestCase, clock: Callable[[], float], started: float) -> TestResult:
    cursor, failure, messages = connection.cursor(), None, []
    try:
        cursor.execute(RUN_SQL, (case.name,))
        messages = list(cursor.messages)
        while cursor.nextset():
            messages += list(cursor.messages)
    except Exception as exc:  # noqa: BLE001 -- the driver's error classes; _failure words each one
        failure = exc
    finally:
        cursor.close()
    elapsed = clock() - started
    if failure is None:
        result = TestResult(case, "passed", messages=tuple(_ODBC_PREFIX.sub("", text) for _, text in messages))
    else:  # a raised test returns no info messages: the driver's text is the raw record
        raw = _ODBC_PREFIX.sub("", _said(failure)).replace("\r\n", "\n").split("\n")
        result = replace(_failure(case, failure, elapsed), messages=tuple(raw))
    open_transaction = bool(_scalar(connection, TRANCOUNT_SQL))
    if open_transaction:
        _scalar(connection, ROLLBACK_SQL)
    return replace(result, open_transaction=open_transaction, duration_ms=round(elapsed * 1000))


def run_tests(connection: Any, cases: Iterable[TestCase], *, limit_failed: int = 0, budget: float | None = None,
              clock: Callable[[], float] = time.monotonic) -> list[TestResult]:
    """Run each test once, in order; stop at ``limit_failed`` failures or when ``budget`` seconds are spent."""
    start, results, failures = clock(), [], 0
    for case in cases:
        if limit_failed and failures >= limit_failed:
            results.append(TestResult(case, "skipped", f"not run: --limit-failed {limit_failed} was reached"))
            continue
        now = clock()
        remaining = budget - (now - start) if budget is not None else None
        if remaining is not None and remaining <= 0:
            results.append(TestResult(case, "skipped", f"not run: the run's --timeout of {budget:.0f} s ran out"))
            continue
        if remaining is not None:
            connection.timeout = max(1, math.ceil(remaining))
        result = _run_one(connection, case, clock, now)
        failures += result.outcome in ("failed", "error")
        results.append(result)
    return results


def local_tests(folder: Path, selection: Selection) -> frozenset[str]:
    """The test procedures the local ``.SQLDatabase`` folder defines, in the schemas the run selects."""
    wanted = {s.lower() for s in _split(selection.schemas, ",")} or {DEFAULT_SCHEMA}
    names = set()
    for path in folder.rglob("*.sql"):
        for quoted_schema, quoted_procedure in _LOCAL.findall(path.read_text(encoding="utf-8-sig", errors="replace")):
            schema, procedure = quoted_schema.strip("[]"), quoted_procedure.strip("[]")
            if schema.lower() in wanted:
                names.add(f"[{schema}].[{procedure}]")
    return frozenset(names)


def drift(local: frozenset[str], deployed: list[TestCase]) -> list[str]:
    """Local test procedures the database lacks: an un-synced Git workspace runs fewer tests than it holds."""
    present = {case.name.lower() for case in deployed}
    return sorted(name for name in local if name.lower() not in present)

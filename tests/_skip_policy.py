"""Under `FAB_TEST_REQUIRE_TOOLS=1`, a skip fails unless the runner itself can't run the test.

Loaded by `tests/conftest.py`. See `test_skip_policy.py` for why (Test Quality epic, decision 4).
"""

from __future__ import annotations

import os
import re

import pytest

REQUIRE_TOOLS = "FAB_TEST_REQUIRE_TOOLS"
# A limit of the runner, never a missing tool or credential: those are what CI must not skip.
ALLOWED_SKIPS = (
    re.compile(r"\bruns on Windows only$"),
)


def allowed(reason: str) -> bool:
    return any(pattern.search(reason) for pattern in ALLOWED_SKIPS)


def _reason(report: pytest.TestReport) -> str:
    longrepr = report.longrepr
    return str(longrepr[2]) if isinstance(longrepr, tuple) and len(longrepr) == 3 else str(longrepr)


def _enforce(report) -> None:
    if os.environ.get(REQUIRE_TOOLS) != "1" or not report.skipped or hasattr(report, "wasxfail"):
        return
    reason = _reason(report).removeprefix("Skipped: ")
    if allowed(reason):
        return
    report.outcome = "failed"
    report.longrepr = (f"skipped under {REQUIRE_TOOLS}=1, and not a limit of this runner: {reason}\n"
                       "Install what it needs on the runner, or add the reason to ALLOWED_SKIPS in "
                       "tests/_skip_policy.py if the runner can never run it.")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    _enforce(outcome.get_result())


@pytest.hookimpl(hookwrapper=True)
def pytest_make_collect_report(collector):
    """A whole module skipped (`pytest.importorskip`, `skip(allow_module_level=True)`) is a skip too."""
    outcome = yield
    _enforce(outcome.get_result())

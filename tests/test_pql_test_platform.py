"""Platform contract for the Windows-only pql-test XMLA driver."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.pql_test, pytest.mark.analyzers]
_ROOT = Path(__file__).resolve().parents[1]


def _run_with_linux_platform(expression: str):
    source = f"""
import argparse
import json
import sys
sys.platform = "linux"
from fab_test.scripts._readiness import check_readiness, preflight_error
print(json.dumps({expression}))
"""
    process = subprocess.run(
        [sys.executable, "-c", source],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=True,
    )
    return json.loads(process.stdout)


def test_given_linux_preflight_should_refuse_pql_test_with_windows_remediation():
    message, code = _run_with_linux_platform(
        'preflight_error("pql_test", argparse.Namespace())'
    )

    assert code == 126
    assert "pyadomd" in message
    assert "Run `fab-test pql-test` on a Windows machine or runner." in message


def test_given_linux_doctor_should_report_pql_test_as_unsupported():
    result = _run_with_linux_platform('check_readiness("pql_test", None)')

    assert result["ready"] is False
    assert result["status"] == "error"
    assert result["reason"] == (
        "pql-test is not supported on linux; its XMLA driver (pyadomd) is Windows-only"
    )
    assert result["remediation"] == (
        "Run `fab-test pql-test` on a Windows machine or runner."
    )

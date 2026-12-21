"""tools/capture_sqldb_report_screenshots.py: the guard that keeps private values out of the docs' PNGs.

Offline only: the capture itself needs a Fabric SQL database and Chromium, and
its maintainer runs it by hand (README, "SQL database unit tests").
"""

import importlib.util
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parent.parent / "tools" / "capture_sqldb_report_screenshots.py"


def _load_module():
    """Import the script, which is not part of any package."""
    spec = importlib.util.spec_from_file_location("capture_sqldb_report_screenshots", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


shots = _load_module()
_PRIVATE = [("your home folder", r"C:\Users\someone"), ("sales's server name", "abc.database.fabric.microsoft.com"),
            ("the workspace id", "2aea22b0-2e68-485a-8902-e8e5da32e3ef")]


@pytest.mark.parametrize(("text", "leaked"), [
    ("3 passed, 1 failed of 4 tests", []),
    (r"sqldb-test — C:\USERS\SOMEONE\Temp\run\Sales.SQLDatabase", ["your home folder"]),
    ("Generated 2026-12-20 UTC — someone@example.com on main", ["an email address"]),
    ("ABC.database.fabric.microsoft.com in 2aea22b0-2e68-485a-8902-e8e5da32e3ef",
     ["sales's server name", "the workspace id"]),
])
def test_given_visible_text_should_name_each_kind_of_private_value_it_holds(text, leaked):
    assert shots._leaks(text, _PRIVATE) == leaked


def test_given_a_private_value_should_refuse_to_save_and_name_what_it_found():
    with pytest.raises(SystemExit) as exc:
        shots._check("report.html", "run by someone@example.com", _PRIVATE)

    assert str(exc.value).startswith("report.html holds an email address: nothing saved")


def test_given_text_with_no_private_value_should_pass():
    assert shots._check("index.html", "2 error(s), 0 warning(s) across 2 artifact(s)", _PRIVATE) is None


def test_given_no_workspace_should_exit_2_naming_the_flag(monkeypatch, capsys):
    monkeypatch.delenv("SQLDB_TEST_WORKSPACE", raising=False)

    with pytest.raises(SystemExit) as exc:
        shots._parse([])

    assert exc.value.code == 2
    assert "pass --workspace or set SQLDB_TEST_WORKSPACE" in capsys.readouterr().err

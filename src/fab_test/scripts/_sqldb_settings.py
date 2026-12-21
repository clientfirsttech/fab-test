"""sqldb-test's settings in fab-test.yml, and its doctor row (sqldb-t-test epic, Aggregate Commands And Config).

Each setting resolves flag > ``FAB_TEST_SQLDB_TEST_<KEY>`` > ``sqldb_test.<key>``
in fab-test.yml > packaged default, as fabric-app's ``check`` does. A leaf:
``_config`` imports it to refuse a bad block before any analyzer starts.
"""

from __future__ import annotations

import argparse
import difflib
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

AUTH_CHOICES = ("az", "service-principal")
DRIVER_INSTALL = 'pip install "cft-fab-test[sqldb]"'
DEFAULTS: dict[str, Any] = {"schemas": "", "limit_failed": 0, "auth": ""}
DESTS = {"schemas": "sqldb_test_schemas", "limit_failed": "sqldb_test_limit_failed", "auth": "sqldb_test_auth"}
ENV_VARS = {key: f"FAB_TEST_SQLDB_TEST_{key.upper()}" for key in DEFAULTS}
# The Windows wheel carries everything; on Linux the driver loads these at its first connect (Microsoft Learn,
# "Install mssql-python": platform-specific notes). ctypes.util.find_library names.
LINUX_LIBRARIES = ("ltdl", "gssapi_krb5")
SYSTEM_LIBRARIES_INSTALL = ("Ubuntu/Debian: sudo apt-get install libltdl7 libkrb5-3 libgssapi-krb5-2; "
                            "RHEL/Fedora: sudo dnf install libtool-ltdl krb5-libs; "
                            "Alpine: apk add libltdl krb5-libs libstdc++")
CHECK_HINT = ("To check each database's connection and T-TEST, run `fab-test sqldb-test procedures init "
              "--dry-run`")


class SettingsError(ValueError):
    """A sqldb-test setting fab-test can't use: exit 2 before any database is touched."""


def _problem(key: str, value: Any) -> str | None:
    if key == "schemas" and not isinstance(value, str):
        return "must be comma-separated text, such as tests,audit"
    if key == "limit_failed" and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
        return f"must be a whole number of 0 or more, got {value!r}"
    if key == "auth" and value not in AUTH_CHOICES:
        return f"must be az or service-principal, got {value!r}"
    return None


def validate_settings(block: Any) -> str | None:
    """Why ``sqldb_test`` in fab-test.yml can't be used, or None."""
    if not isinstance(block, dict):
        return "config key 'sqldb_test' must be a mapping, such as {limit_failed: 3}"
    for key, value in block.items():
        if key not in DEFAULTS:
            near = difflib.get_close_matches(str(key), list(DEFAULTS), n=1)
            hint = f" (did you mean '{near[0]}'?)" if near else ""
            return f"unknown config key 'sqldb_test.{key}'{hint}"
        problem = _problem(key, value)
        if problem:
            return f"config key 'sqldb_test.{key}' {problem}"
    return None


def _from_environment(key: str) -> Any:
    raw = os.environ.get(ENV_VARS[key], "").strip()
    if not raw:
        return None
    value: Any = int(raw) if key == "limit_failed" and raw.isdigit() else raw
    problem = _problem(key, value)
    if problem:
        raise SettingsError(f"{ENV_VARS[key]} {problem}")
    return value


def apply_settings(args: argparse.Namespace) -> None:
    """Fill each setting no flag gave from the environment, then fab-test.yml, then the packaged default."""
    block = (getattr(args, "file_config", None) or {}).get("sqldb_test") or {}
    for key, dest in DESTS.items():
        if getattr(args, dest, None) not in (None, ""):
            continue
        from_environment = _from_environment(key)
        setattr(args, dest, from_environment if from_environment is not None else block.get(key, DEFAULTS[key]))


_LIBRARY_ROOTS = (Path("/lib"), Path("/lib64"), Path("/usr/lib"), Path("/usr/lib64"), Path("/usr/local/lib"))


def system_library_finder(find: Callable[[str], str | None],
                          roots: tuple[Path, ...] = _LIBRARY_ROOTS) -> Callable[[str], str | None]:
    """``find`` (ctypes.util.find_library), then a look in the usual library folders.

    find_library needs ldconfig, gcc or ld, which slim images such as Alpine lack.
    """
    def _find(name: str) -> str | None:
        found = find(name)
        if found:
            return found
        for root in roots:
            for folder in (root, *(p for p in root.glob("*-linux-*") if p.is_dir())) if root.is_dir() else ():
                hit = next(iter(sorted(folder.glob(f"lib{name}.so*"))), None)
                if hit is not None:
                    return str(hit)
        return None
    return _find


def missing_system_libraries(system: str, find: Callable[[str], str | None]) -> list[str]:
    """The system libraries the SQL driver needs on this platform that ``find`` can't locate."""
    return [name for name in LINUX_LIBRARIES if not find(name)] if system.startswith("linux") else []


def sqldb_readiness(row: dict[str, Any], *, driver_found: bool, missing_libraries: list[str] = ()) -> dict[str, Any]:
    """The cloud readiness row, refused without the SQL driver or, on Linux, the system libraries it loads.

    `doctor` makes no network call, so a ready row's reason points at the command
    that connects to each database and reports its T-TEST state (doctor prints
    no remediation for a ready row).
    """
    if not driver_found:
        return {**row, "ready": False, "status": "error", "reason": "the SQL driver (mssql-python) is not installed",
                "remediation": DRIVER_INSTALL}
    if missing_libraries:
        return {**row, "ready": False, "status": "error",
                "reason": f"the SQL driver's system libraries are missing: {', '.join(missing_libraries)}",
                "remediation": SYSTEM_LIBRARIES_INSTALL}
    return {**row, "reason": f"{row['reason']}. {CHECK_HINT}"} if row.get("ready") is True else row

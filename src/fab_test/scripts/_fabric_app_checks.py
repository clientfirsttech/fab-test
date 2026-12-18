"""fabric-app's checks: the names ``--check`` takes and the rules each one owns (decision 3).

``rules`` is every catalog rule fab-test applies itself; ``types`` is the
project's own ``tsc`` and ``lint`` its ESLint and Biome (``_fabric_app_types.py``,
``_fabric_app_project_lint.py``), which own no catalog rule; ``secrets`` is
gitleaks (SEC-03).
"""

from __future__ import annotations

import difflib
from collections.abc import Iterable
from typing import Any

CHECKS = ("rules", "types", "lint", "secrets")
DEFAULT_CHECKS = CHECKS
CHECK_ENV = "FAB_TEST_FABRIC_APP_CHECK"
_OWNED = {"SEC-03": "secrets"}  # every other catalog rule belongs to rules
TOOL_CHECKS = ("types", "lint")  # run the project's own tools; they own no catalog rule
_SETTINGS = ("check",)


class CheckError(ValueError):
    """A check list fab-test can't use: exit 2 before any check runs."""


def check_of(rule_id: str) -> str:
    """The check that applies ``rule_id``."""
    return _OWNED.get(rule_id, "rules")


def listed(names: Iterable[str]) -> str:
    names = list(names)
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _checked(names: list[str], origin: str) -> tuple[str, ...]:
    valid = f"the checks are {listed(CHECKS)}"
    if not names:
        raise CheckError(f"{origin}: name at least one check; {valid}")
    for name in names:
        if name not in CHECKS:
            near = difflib.get_close_matches(name, CHECKS, n=1)
            hint = f" (did you mean '{near[0]}'?)" if near else ""
            raise CheckError(f"{origin}: unknown check '{name}'{hint}; {valid}")
    return tuple(dict.fromkeys(names))


def parse_checks(text: str, origin: str) -> tuple[str, ...]:
    """The checks a comma list names, in order and once each; ``origin`` (``--check``, the variable) opens any
    error."""
    return _checked([name.strip() for name in text.split(",") if name.strip()], origin)


def validate_settings(block: dict[str, Any]) -> str | None:
    """Why ``fabric_app`` in fab-test.yml can't be used, or None."""
    for key in block:
        if key not in _SETTINGS:
            near = difflib.get_close_matches(str(key), _SETTINGS, n=1)
            hint = f" (did you mean '{near[0]}'?)" if near else ""
            return f"unknown config key 'fabric_app.{key}'{hint}"
    names = block.get("check", list(DEFAULT_CHECKS))
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        return (f"config key 'fabric_app.check' must be a list of checks, such as [rules], "
                f"got {type(names).__name__}")
    try:
        _checked(names, "fabric_app.check")
    except CheckError as exc:
        return str(exc)
    return None


def resolve_checks(flag: str | None, environ: dict[str, str], block: dict[str, Any]) -> tuple[str, ...]:
    """``--check``, then ``FAB_TEST_FABRIC_APP_CHECK``, then ``fabric_app.check``, then every check."""
    if flag is not None:
        return parse_checks(flag, "--check")
    if environ.get(CHECK_ENV, "").strip():
        return parse_checks(environ[CHECK_ENV], CHECK_ENV)
    if "check" in block:
        return _checked(block["check"], "fabric_app.check")
    return DEFAULT_CHECKS

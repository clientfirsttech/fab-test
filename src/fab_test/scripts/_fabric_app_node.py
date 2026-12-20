"""Running the project's own Node tools: tsc, ESLint and Biome (decision 4).

They come from the project's ``node_modules`` and read its config, so a run executes project code, as
``npm run lint`` would. fab-test never installs them: a tool that isn't there is ``APP.unapplied`` naming
``npm ci`` (decision 12). Shared by ``_fabric_app_types.py`` and ``_fabric_app_project_lint.py``.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path, PurePath
from typing import Any, NamedTuple

from ._ci import under_ci
from ._executables import find_executable

UNAPPLIED = "APP.unapplied"
_OUTPUT_LIMIT = 600  # characters of a tool's own message quoted in a finding


class ToolCheck(NamedTuple):
    findings: list[dict[str, Any]]
    rows: list[dict[str, Any]]  # what the tool says it checked: one per project or package


def tool_unapplied(names: list[str], tool: str, reason: str, check: str) -> dict[str, Any]:
    """A tool can't run here (decision 12): one finding naming everything it stopped, a warning, and an error under
    CI."""
    named = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
    verb = "wasn't" if len(names) == 1 else "weren't"
    return {"rule": UNAPPLIED, "severity": "error" if under_ci() else "warning", "object": tool,
            "message": f"{named} {verb} checked: {reason}", "check": check}


def skip_rows(rule: str, objects: list[str], reason: str, check: str) -> list[dict[str, Any]]:
    """``skip`` rows for what a check didn't run on, with the reason its finding gives."""
    return [{"rule": rule, "severity": "", "object": obj, "message": reason, "status": "skip", "check": check}
            for obj in objects]


def upper_drive(path: Path) -> Path:
    """``c:\\app`` as ``C:\\app``: tools echo the drive letter they're given, and some fail on a lowercase one."""
    text = str(path)
    if sys.platform == "win32" and len(text) > 1 and text[1] == ":":
        return Path(text[0].upper() + text[1:])
    return path


def project_tool(start: Path, root: Path, relative: str) -> Path | None:
    """``node_modules/<relative>`` from ``start`` up to the project ``root``, as Node resolves it (workspaces
    hoist to the root); None when the project hasn't installed it."""
    folder = start.resolve()
    top = root.resolve()
    while True:
        candidate = folder / "node_modules" / relative
        if candidate.is_file():
            return candidate
        if folder == top or folder.parent == folder or not folder.is_relative_to(top):
            return None
        folder = folder.parent


def node() -> str | None:
    return find_executable("node")


def run_node(node_path: str, script: Path, args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    """Run ``node script args`` in ``cwd`` with an uppercase drive letter; never raises for the tool's exit code."""
    return subprocess.run([node_path, str(upper_drive(script)), *args], cwd=upper_drive(cwd),
                          capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)


def relative(path: str, base: Path) -> str:
    """``path`` relative to ``base`` with forward slashes, comparing without regard to case on Windows (the tools
    echo whichever drive letter case they were given, and a temporary folder may come back in 8.3 short form).
    A path outside ``base`` is kept as given."""
    pure = PurePath(path)
    if not pure.is_absolute():
        return pure.as_posix()
    full = os.path.normcase(os.path.realpath(path))
    prefix = os.path.normcase(os.path.realpath(base)).rstrip("\\/")
    if full == prefix:
        return "."
    if not full.startswith(prefix + os.sep):
        return pure.as_posix()
    return PurePath(os.path.realpath(path)[len(prefix) + 1:]).as_posix()


def quoted_output(process: subprocess.CompletedProcess) -> str:
    """The tool's own words for a failure: stderr, else stdout, trimmed."""
    text = (process.stderr or "").strip() or (process.stdout or "").strip() or f"exit code {process.returncode}"
    text = " ".join(text.split())
    return text if len(text) <= _OUTPUT_LIMIT else text[:_OUTPUT_LIMIT - 1] + "…"


def worst(findings: list[dict[str, Any]]) -> str:
    """A row's status: the worst severity among its findings, or ``pass``."""
    severities = {f["severity"] for f in findings}
    return next((s for s in ("error", "warning", "info") if s in severities), "pass")

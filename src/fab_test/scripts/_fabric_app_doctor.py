"""`fab-test doctor` for fabric-app: one line per part its checks need, never an install or a download.

fabric-app's rules over rayfin.yml, packages, the lockfile and tsconfig run
in Python, so the analyzer is always ready; a missing part only stops the
checks that need it (decision 12), so it is a warning, never an error. The
Node helper and gitleaks are installed by the first run, so "not there yet"
is information, not a fault.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ._executables import find_executable
from ._fabric_app_gitleaks import gitleaks_config, gitleaks_path, platform_key
from ._fabric_app_helper import MIN_NODE_MAJOR, toolchain_dir
from ._tool_runtime import _installed_node_major

_INSTALL_NODE = f"Install Node.js {MIN_NODE_MAJOR} or later from https://nodejs.org; it includes npm."


def _part(part: str, status: str, text: str, fix: str | None = None) -> dict[str, Any]:
    return {"part": part, "status": status, "text": text, "fix": fix}


def _node() -> dict[str, Any]:
    major = _installed_node_major()
    if major is not None and major >= MIN_NODE_MAJOR:
        return _part("Node.js", "ready", f"Node.js {major} (BUD-03 needs {MIN_NODE_MAJOR} or later)")
    found = f"Node.js {major} is too old" if major is not None else "not found"
    return _part("Node.js", "warning", f"{found}, so BUD-03 won't run", _INSTALL_NODE)


def _npm() -> dict[str, Any]:
    if find_executable("npm"):
        return _part("npm", "ready", "npm found")
    return _part("npm", "warning", "not found, so fab-test can't install its Node helper", _INSTALL_NODE)


def _helper(tools_root: Path) -> dict[str, Any]:
    folder = toolchain_dir(tools_root)
    if (folder / ".fab-test-complete").is_file():
        return _part("Node helper", "ready", f"installed in {folder}")
    return _part("Node helper", "info", "not installed yet: the first fabric-app run installs it with npm ci from "
                                        "the npm registry")


def _gitleaks(tools_root: Path) -> dict[str, Any]:
    config, key = gitleaks_config(), platform_key()
    if key is None:
        return _part("gitleaks", "warning", "no gitleaks build for this platform, so the secret scan won't run",
                     "Run fab-test on Windows, Linux or macOS, on x64 or arm64.")
    path = gitleaks_path(tools_root / "fabric-app-toolchain", config, key)
    if path.is_file():
        return _part("gitleaks", "ready", f"gitleaks {config['version']} at {path}")
    return _part("gitleaks", "info", f"{config['version']} not downloaded yet: the first fabric-app run downloads it "
                                     "from github.com and checks its sha256")


def fabric_app_readiness(tools_root: Path) -> dict[str, Any]:
    """A doctor row for fabric-app, with each part in ``details``; ``tools_root`` is the per-user tool cache."""
    details = [_node(), _npm(), _helper(tools_root), _gitleaks(tools_root)]
    fixes = list(dict.fromkeys(part["fix"] for part in details if part["status"] == "warning" and part["fix"]))
    attention = sum(part["status"] == "warning" for part in details)
    reason = "the rules over rayfin.yml, packages, the lockfile and tsconfig run in Python"
    reason += f"; {attention} part{'s' if attention > 1 else ''} below need{'' if attention > 1 else 's'} attention" \
        if attention else ""
    return {"ready": True, "resolved_path": None, "status": "warning" if attention else "ready", "reason": reason,
            "remediation": " ".join(fixes) or None, "details": details}

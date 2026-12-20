"""fab-test's per-user tool cache: outside every checkout, so a project can't plant a tool fab-test runs.

A cache inside the checkout (``.fab-test-tools``) is whatever the checkout
holds: a pull request can force-add a file there, and a fresh CI checkout
would then run it as a cached gitleaks or Node helper (Fabric App Static
Analysis epic, decision 4). The per-user cache is the operating system's own
place for one user's caches, which no checkout writes:

- Windows: ``%LOCALAPPDATA%\\fab-test\\tools``
- macOS: ``~/Library/Caches/fab-test/tools``
- Linux and others: ``$XDG_CACHE_HOME/fab-test/tools``, else ``~/.cache/fab-test/tools``

``FAB_TEST_TOOL_CACHE`` overrides it, for a CI cache step or a shared folder.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path

TOOL_CACHE_ENV = "FAB_TEST_TOOL_CACHE"


def user_tool_cache(environ: Mapping[str, str] = os.environ, system: str = sys.platform,
                    home: Path | None = None) -> Path:
    """The folder fab-test caches the tools it downloads or installs in, for this user."""
    if environ.get(TOOL_CACHE_ENV):
        return Path(environ[TOOL_CACHE_ENV])
    home = home or Path.home()
    if system.startswith("win"):
        base = Path(environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
    elif system == "darwin":
        base = home / "Library" / "Caches"
    else:
        xdg = environ.get("XDG_CACHE_HOME", "")
        base = Path(xdg) if os.path.isabs(xdg) else home / ".cache"
    return base / "fab-test" / "tools"

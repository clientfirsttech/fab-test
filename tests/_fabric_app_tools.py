"""One pinned gitleaks and Node helper for every fabric-app test, so tests don't download them as they run.

The build lives in the repository's own ``.fab-test-tools/`` (gitignored), which
the CLI tests name as the tool cache through ``FAB_TEST_TOOL_CACHE``; a real run
caches it per user (``_tool_cache.py``). ``cached_gitleaks`` downloads it only when
it's missing, through ``ensure_gitleaks``, so the sha256 in ``analyzers.json``
is checked exactly as in a real run. After that no test touches GitHub:
on Windows, GitHub downloads fail in bursts with an untrusted-certificate
error (epic: Node helper and gitleaks toolchain, the TLS question).
"""

from __future__ import annotations

from pathlib import Path

from fab_test.scripts._fabric_app_gitleaks import ensure_gitleaks, gitleaks_config, platform_key
from fab_test.scripts._fabric_app_helper import measure
from fab_test.scripts._tool_cache import TOOL_CACHE_ENV

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / ".fab-test-tools"
TOOLCHAIN = TOOLS / "fabric-app-toolchain"


def cached_gitleaks() -> Path:
    """The pinned gitleaks for this machine, downloaded and checked once."""
    return ensure_gitleaks(TOOLCHAIN, gitleaks_config(), platform_key())


def tool_cache_env() -> dict[str, str]:
    """The environment that points a CLI run at the tests' tool cache, with gitleaks already in it."""
    cached_gitleaks()
    return {TOOL_CACHE_ENV: str(TOOLS)}


def helper_measure(files: list[Path]) -> dict[Path, dict]:
    """The real Node helper, installed once into the repository's ``.fab-test-tools`` (where a real run caches it)."""
    return measure(files, TOOLS)

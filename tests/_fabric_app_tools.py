"""One pinned gitleaks and Node helper for every fabric-app test, so tests don't download them as they run.

The build lives in the repository's own ``.fab-test-tools/`` (gitignored), the
same place a real run caches it. ``cached_gitleaks`` downloads it only when
it's missing, through ``ensure_gitleaks``, so the sha256 in ``analyzers.json``
is checked exactly as in a real run. After that no test touches GitHub:
on Windows, GitHub downloads fail in bursts with an untrusted-certificate
error (epic: Node helper and gitleaks toolchain, the TLS question).
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from fab_test.scripts._fabric_app_gitleaks import ensure_gitleaks, gitleaks_config, gitleaks_path, platform_key
from fab_test.scripts._fabric_app_helper import measure

ROOT = Path(__file__).resolve().parent.parent
TOOLCHAIN = ROOT / ".fab-test-tools" / "fabric-app-toolchain"


def cached_gitleaks() -> Path:
    """The pinned gitleaks for this machine, downloaded and checked once."""
    return ensure_gitleaks(TOOLCHAIN, gitleaks_config(), platform_key())


def seed_gitleaks(tools_root: Path) -> Path:
    """Put the cached build in ``tools_root`` (a run's ``.fab-test-tools``), where the CLI looks for it: a hard link
    where the file system allows one, else a copy."""
    target = gitleaks_path(tools_root / "fabric-app-toolchain", gitleaks_config(), platform_key())
    if target.is_file():
        return target
    source = cached_gitleaks()
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(source, target)
    except OSError:
        shutil.copy2(source, target)
    return target


def helper_measure(files: list[Path]) -> dict[Path, dict]:
    """The real Node helper, installed once into the repository's ``.fab-test-tools`` (where a real run caches it)."""
    return measure(files, ROOT / ".fab-test-tools")

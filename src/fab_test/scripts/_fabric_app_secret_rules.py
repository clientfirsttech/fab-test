"""SEC-01 and SEC-02: secrets committed to git, and secrets Vite would ship to every browser.

Vite inlines every ``VITE_*`` variable into the built JavaScript, so a secret
named that way reaches each user who opens the app. A message names the file
and the variable, never a value.
"""

from __future__ import annotations

import os
import re
import subprocess
from itertools import pairwise
from pathlib import Path

from ._executables import find_executable
from ._fabric_app_config_rules import Hit
from ._fabric_app_project import MAX_SOURCE_BYTES, SKIPPED_DIRS, file_size

# Rayfin's own secret files, and Vite's and Azure Functions' local ones.
_SECRET_FILES = ("rayfin/.env", "rayfin/.env.secrets", "rayfin/.deployments.json", ":(glob)**/.env.local",
                 ":(glob)**/.env.*.local", ":(glob)**/local.settings.json")
_SOURCE_SUFFIXES = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts", ".vue", ".svelte", ".html"}
_VITE_NAME = re.compile(r"(?<![A-Za-z0-9_])VITE_[A-Z0-9_]+")
_ENV_LINE = re.compile(r"^\s*(?:export\s+)?(VITE_[A-Z0-9_]+)\s*=\s*(.*)$")
_SECRET_WORDS = {"SECRET", "PASSWORD", "PASSWD", "PWD", "PRIVATE", "APIKEY"}
_GIT_TIMEOUT = 30


def _tracked(root: Path) -> tuple[list[str] | None, str]:
    """The secret files git tracks, or None and why git couldn't say."""
    git = find_executable("git")
    if git is None:
        return None, "git isn't installed"
    try:
        # core.fsmonitor names a program git runs; a repository's own config must not run one here.
        run = subprocess.run(
            [git, "-c", "core.fsmonitor=false", "-C", str(root), "ls-files", "-z", "--", *_SECRET_FILES],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=_GIT_TIMEOUT, check=False,
        )
    except FileNotFoundError:
        return None, "git isn't installed"
    except (OSError, subprocess.TimeoutExpired):
        return None, "git didn't answer"
    if run.returncode != 0:
        return None, "the project isn't in a git repository"
    # Rayfin's .agents kits ship template settings files; they hold no secrets and aren't the app.
    return [path for path in run.stdout.split("\0") if path and not SKIPPED_DIRS & set(path.split("/")[:-1])], ""


def _committed(root: Path) -> tuple[list[Hit], dict[str, str]]:
    tracked, why = _tracked(root)
    if tracked is None:
        return [], {"SEC-01": why}
    return [Hit("SEC-01", 1, f"{path} is committed, so everyone with the repository has its secrets; run "
                             f"git rm --cached {path}, add {path} to .gitignore, and replace every secret it held",
                path) for path in tracked], {}


def is_secret_name(name: str) -> bool:
    """``VITE_API_SECRET`` is; ``VITE_RAYFIN_PUBLISHABLE_KEY`` and ``VITE_TOKEN_URL`` aren't."""
    words = name.removeprefix("VITE_").split("_")
    if "PUBLISHABLE" in words:
        return False
    pairs = {f"{a}_{b}" for a, b in pairwise(words)}
    return bool(_SECRET_WORDS & set(words)) or "API_KEY" in pairs or words[-1] == "TOKEN"


def _files(root: Path) -> list[Path]:
    found = []
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIPPED_DIRS)
        for name in sorted(names):
            path = Path(folder) / name
            if not (name.startswith(".env") or path.suffix in _SOURCE_SUFFIXES):
                continue
            size = file_size(path)  # None for a broken link: nothing to read
            if size is not None and size <= MAX_SOURCE_BYTES:
                found.append(path)
    return found


def _named(root: Path, path: Path) -> list[Hit]:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    relative, env_file, seen, hits = path.relative_to(root).as_posix(), path.name.startswith(".env"), set(), []
    for number, line in enumerate(lines, 1):
        if env_file:
            match = _ENV_LINE.match(line)
            names = [match.group(1)] if match and not match.group(2).strip().strip("'\"").startswith("pk-") else []
        else:
            names = _VITE_NAME.findall(line)
        for name in names:
            if name not in seen and is_secret_name(name):
                seen.add(name)
                hits.append(Hit("SEC-02", number, f"{name} is named like a secret, and Vite puts every VITE_ "
                                                  "variable in the built app for every user; keep the secret in a "
                                                  "Rayfin function or connector instead", relative))
    return hits


def secret_hits(root: Path) -> tuple[list[Hit], dict[str, str]]:
    """``(hits, {rule: why it was skipped})`` for SEC-01 and SEC-02."""
    committed, skipped = _committed(root)
    return [*committed, *(hit for path in _files(root) for hit in _named(root, path))], skipped

"""fab-test's pinned Node helper for fabric-app: install it once, then run it.

The helper (``fab_test/node/fabric-app-helper``) ships inside the package
with its own ``package-lock.json``. The first run installs it with
``npm ci --ignore-scripts`` into
``.fab-test-tools/fabric-app-toolchain/<version>/``, where ``<version>`` is a
hash of the shipped files, so a changed pin or script is a new folder and
never a stale reuse. The install happens in a temporary sibling folder that
is renamed into place only when complete, so a failure, or two runs at once,
never leaves a half-installed helper behind.

The helper reads project files as text; it never imports or runs them
(Fabric App Static Analysis epic, decision 4).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

HELPER_SOURCE = Path(__file__).resolve().parent.parent / "node" / "fabric-app-helper"
SHIPPED = ("package.json", "package-lock.json", "helper.mjs")
MIN_NODE_MAJOR = 20
_COMPLETE = ".fab-test-complete"
_INSTALL_TIMEOUT = 300
_RUN_TIMEOUT = 300
_NPM_ENV = {"npm_config_update_notifier": "false", "npm_config_fund": "false", "npm_config_audit": "false"}


class HelperUnavailableError(RuntimeError):
    """The helper can't run here; the message is one sentence naming why and the fix."""


def toolchain_version(source: Path = HELPER_SOURCE) -> str:
    """A hash of the shipped files, line endings normalised, so a checkout on Windows and Linux agree."""
    digest = hashlib.sha256()
    for name in SHIPPED:
        digest.update(name.encode())
        digest.update((source / name).read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:12]


def toolchain_dir(cache_root: Path, source: Path = HELPER_SOURCE) -> Path:
    return cache_root / "fabric-app-toolchain" / toolchain_version(source)


def _node() -> str:
    node = shutil.which("node")
    if node is None:
        raise HelperUnavailableError(f"Node.js isn't installed; install Node.js {MIN_NODE_MAJOR} or later "
                                     "from https://nodejs.org and run again")
    try:
        found = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=30, check=True).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise HelperUnavailableError(f"Node.js didn't report its version ({type(exc).__name__}); "
                                     "reinstall it from https://nodejs.org") from exc
    match = re.match(r"v(\d+)\.", found.strip())
    if match is None or int(match.group(1)) < MIN_NODE_MAJOR:
        raise HelperUnavailableError(f"Node.js {found.strip() or 'of an unknown version'} is too old; "
                                     f"install Node.js {MIN_NODE_MAJOR} or later from https://nodejs.org")
    return node


def _registry_host(npm: str) -> str:
    """Only the host, so a token or password in the registry URL never reaches a message."""
    try:
        url = subprocess.run([npm, "config", "get", "registry"], capture_output=True, text=True, timeout=30,
                             check=False).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        url = ""
    return urlsplit(url).hostname or "the npm registry"


def _npm_failure(npm: str, output: str) -> HelperUnavailableError:
    """One sentence: the registry host, npm's error code and the fix; never npm's output or command line."""
    match = re.search(r"npm (?:error|ERR!) code (\w+)", output)
    code = f" ({match.group(1)})" if match else ""
    return HelperUnavailableError(
        f"npm couldn't install fab-test's Node helper from {_registry_host(npm)}{code}; check your network or proxy "
        "and the registry that `npm config get registry` names, then run again")


def _complete(folder: Path) -> bool:
    return (folder / _COMPLETE).is_file()


def _install(npm: str, source: Path, target: Path) -> None:
    staging = target.parent / f".{target.name}.{uuid.uuid4().hex[:8]}"
    staging.mkdir(parents=True)
    try:
        for name in SHIPPED:
            shutil.copyfile(source / name, staging / name)
        try:
            run = subprocess.run([npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund", "--loglevel=error"],
                                 cwd=staging, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                 timeout=_INSTALL_TIMEOUT, check=False, env={**os.environ, **_NPM_ENV})
        except subprocess.TimeoutExpired as exc:
            raise HelperUnavailableError(f"npm took over {_INSTALL_TIMEOUT}s to install fab-test's Node helper from "
                                         f"{_registry_host(npm)}; check your network or proxy, then run again") from exc
        if run.returncode != 0:
            raise _npm_failure(npm, f"{run.stdout}\n{run.stderr}")
        (staging / _COMPLETE).write_text("", encoding="utf-8")
        try:
            staging.rename(target)
        except OSError:
            if _complete(target):  # another run finished first: keep its copy
                return
            shutil.rmtree(target, ignore_errors=True)  # left by an interrupted install
            staging.rename(target)
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def ensure_toolchain(cache_root: Path, source: Path = HELPER_SOURCE) -> tuple[str, Path]:
    """``(node, helper.mjs)``, installing the helper on first use."""
    node = _node()
    target = toolchain_dir(cache_root, source)
    if not _complete(target):
        npm = shutil.which("npm")
        if npm is None:
            raise HelperUnavailableError("npm isn't installed; it comes with Node.js from https://nodejs.org")
        try:
            _install(npm, source, target)
        except OSError as exc:
            raise HelperUnavailableError(f"fab-test couldn't write its tool cache in {cache_root} "
                                         f"({exc.strerror or type(exc).__name__}); free space or fix its "
                                         "permissions, then run again") from exc
    return node, target / "helper.mjs"


def measure(files: list[Path], cache_root: Path) -> dict[Path, dict[str, Any]]:
    """Each file's functions (``line``, ``complexity``) or ``error``, from the helper, installed on first use."""
    if not files:
        return {}
    return run_helper(*ensure_toolchain(cache_root), files)


def run_helper(node: str, helper: Path, files: list[Path]) -> dict[Path, dict[str, Any]]:
    """Run ``helper`` with ``node`` over ``files``; any failure is one sentence naming the fix."""
    request = json.dumps({"files": [str(path) for path in files]})
    try:
        run = subprocess.run([node, str(helper)], input=request, capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=_RUN_TIMEOUT, check=False, cwd=helper.parent)
    except OSError as exc:
        raise HelperUnavailableError(f"fab-test couldn't start Node.js ({exc.strerror or type(exc).__name__}); "
                                     "reinstall it from https://nodejs.org") from exc
    except subprocess.TimeoutExpired as exc:
        raise HelperUnavailableError(f"fab-test's Node helper took over {_RUN_TIMEOUT}s; run again, and report it "
                                     "if it keeps happening") from exc
    try:
        answer = json.loads(run.stdout) if run.returncode == 0 else None
    except json.JSONDecodeError:
        answer = None
    if not isinstance(answer, dict) or answer.get("version") != 1:
        detail = (run.stderr.strip().splitlines() or [f"exit {run.returncode}"])[-1][:200]
        raise HelperUnavailableError(f"fab-test's Node helper failed ({detail}); delete {helper.parent} and run again")
    by_name = {str(path): path for path in files}
    return {by_name[name]: result for name, result in answer["files"].items() if name in by_name}

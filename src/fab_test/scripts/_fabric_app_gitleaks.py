"""gitleaks for fabric-app's secret scan: a pinned release, checked by sha256, cached once.

The version, URL and one sha256 per build live in ``analyzers.json``
(``fabric_app.toolchain.gitleaks``). The download follows fab-test's polite
HTTP rules (``_http_policy.py``): a name or certificate failure and an HTTP
404 are final, a reset or a 5xx is retried with backoff, and a server's
Retry-After is a floor. An archive whose hash doesn't match is never opened.
Only the one binary is read out of the archive, by its base name, so no
archive path is ever written to disk.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import platform as platform_module
import sys
import tarfile
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlsplit

from . import _http_policy as policy
from ._metadata import ANALYZERS, PACKAGED_METADATA

_ATTEMPTS = 3
_BACKOFF_SECONDS = 1.0
_LONGEST_WAIT = 60.0  # a server asking for longer is reported, not waited on
_TIMEOUT = 60
_ARCHES = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}


class GitleaksUnavailableError(RuntimeError):
    """gitleaks can't run here; the message is one sentence naming why and the fix."""


def gitleaks_config() -> dict[str, Any]:
    registry = json.loads((PACKAGED_METADATA / ANALYZERS).read_text(encoding="utf-8"))["analyzer_registry"]
    return registry["fabric_app"]["toolchain"]["gitleaks"]


def platform_key(system: str = sys.platform, machine: str = "") -> str | None:
    """gitleaks' name for this machine's build (``windows_x64``), or None when fab-test names none."""
    machine = machine or platform_module.machine()
    name = "windows" if system.startswith("win") else "linux" if system.startswith("linux") else (
        "darwin" if system == "darwin" else None)
    arch = _ARCHES.get(machine.lower())
    return f"{name}_{arch}" if name and arch else None


def _attempt(url: str, opener: Callable[..., Any]) -> tuple[bytes | None, str, str, float]:
    """One request: ``(data, verdict, message, server's wait)``; data is None on failure."""
    host = urlsplit(url).hostname or url
    request = urllib.request.Request(url, headers={"User-Agent": "fab-test"})  # noqa: S310 -- https from analyzers.json
    try:
        with opener(request, timeout=_TIMEOUT) as response:
            return response.read(), "", "", 0.0
    except urllib.error.HTTPError as exc:
        delay = policy.retry_after(exc.headers, time.time())
        return (None, policy.classify(exc.code, {}, delay),
                policy.describe_http(host, exc.code, {}, reason=str(exc.reason)), delay or 0.0)
    except (urllib.error.URLError, OSError) as exc:
        return None, policy.network_class(exc), policy.describe_network(host, exc), 0.0


def _download(url: str, opener: Callable[..., Any], sleep: Callable[[float], None]) -> bytes:
    for attempt in range(_ATTEMPTS):
        data, verdict, message, delay = _attempt(url, opener)
        if data is not None:
            return data
        if verdict == policy.FINAL or attempt == _ATTEMPTS - 1 or delay > _LONGEST_WAIT:
            raise GitleaksUnavailableError(f"couldn't download gitleaks: {message}")
        sleep(max(delay, policy.backoff(attempt, _BACKOFF_SECONDS)))
    raise AssertionError("unreachable")  # pragma: no cover -- the loop always returns or raises


def _member(data: bytes, name: str, filename: str) -> bytes | None:
    if filename.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            found = next((m for m in archive.namelist() if PurePosixPath(m).name == name), None)
            return archive.read(found) if found else None
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        found = next((m for m in archive.getmembers() if m.isfile() and PurePosixPath(m.name).name == name), None)
        stream = archive.extractfile(found) if found else None
        return stream.read() if stream else None


def _extract(data: bytes, name: str, filename: str) -> bytes:
    try:
        binary = _member(data, name, filename)
    except (zipfile.BadZipFile, tarfile.TarError, OSError, EOFError) as exc:
        raise GitleaksUnavailableError(f"{filename} isn't a readable archive ({type(exc).__name__}); run again, and "
                                       "report it if it repeats") from exc
    if binary is None:
        raise GitleaksUnavailableError(f"{filename} has no {name} in it; report it")
    return binary


def _install(target: Path, binary: bytes, cache_root: Path) -> None:
    staging = target.with_name(f".{target.name}.{uuid.uuid4().hex[:8]}")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        staging.write_bytes(binary)
        staging.chmod(0o755)
        os.replace(staging, target)
    except OSError as exc:
        with contextlib.suppress(OSError):  # on Linux a blocked parent is NotADirectoryError, not FileNotFoundError
            staging.unlink()
        raise GitleaksUnavailableError(f"fab-test couldn't write its tool cache in {cache_root} "
                                       f"({exc.strerror or type(exc).__name__}); free space or fix its permissions, "
                                       "then run again") from exc


def gitleaks_path(cache_root: Path, config: dict[str, Any], key: str) -> Path:
    """Where the pinned build for ``key`` is cached, downloaded or not."""
    return cache_root / "gitleaks" / config["version"] / key / ("gitleaks.exe" if key.startswith("windows") else
                                                                 "gitleaks")


def ensure_gitleaks(cache_root: Path, config: dict[str, Any], key: str | None, *,
                    opener: Callable[..., Any] = urllib.request.urlopen, sleep: Callable[[float], None] = time.sleep,
                    platform_label: str = "") -> Path:
    """The pinned gitleaks for build ``key``, downloaded and checked on first use."""
    if key is None or key not in config["sha256"]:
        label = platform_label or f"{sys.platform} {platform_module.machine()}"
        raise GitleaksUnavailableError(f"gitleaks has no build for this platform ({label}), so the secret scan can't "
                                       "run here; run fab-test on Windows, Linux or macOS, on x64 or arm64")
    windows = key.startswith("windows")
    target = gitleaks_path(cache_root, config, key)
    name = target.name
    if target.is_file():
        return target
    url = config["url_template"].format(version=config["version"], platform=key, ext="zip" if windows else "tar.gz")
    filename = PurePosixPath(urlsplit(url).path).name
    data = _download(url, opener, sleep)
    actual, expected = hashlib.sha256(data).hexdigest(), config["sha256"][key]
    if actual != expected:
        raise GitleaksUnavailableError(f"{filename} has sha256 {actual}, but fab-test expects {expected}, so it was "
                                       "not run; run again, and report it if it repeats")
    _install(target, _extract(data, name, filename), cache_root)
    return target

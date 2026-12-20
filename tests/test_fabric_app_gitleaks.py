"""gitleaks for fabric-app: a pinned, sha256-checked download (epic: Node helper and gitleaks toolchain).

Each download test passes ``ensure_gitleaks`` a stand-in ``opener`` and
``sleep``: they are the network and the clock, which a test can't drive for
real, so each failure class (DNS, TLS, reset, 5xx, 404, a wrong hash) is
proved with its exact request count and message. The archives are real
zip and tar.gz files built in tmp_path. The last test runs the real 8.30.1
build from the repository's tool cache (tests/_fabric_app_tools.py), which
is downloaded and sha256-checked by the same code only when it's missing.

    pytest tests/test_fabric_app_gitleaks.py
"""

import hashlib
import io
import socket
import ssl
import subprocess
import tarfile
import urllib.error
import zipfile
from pathlib import Path

import pytest

from fab_test.scripts._fabric_app_gitleaks import (
    GitleaksUnavailableError,
    ensure_gitleaks,
    gitleaks_config,
    platform_key,
)
from tests._fabric_app_tools import TOOLCHAIN, cached_gitleaks

pytestmark = [pytest.mark.fabric_app]

ROOT = Path(__file__).resolve().parent.parent
BINARY = b"#!/bin/sh\necho fake gitleaks\n"


def _archive(key):
    name = "gitleaks.exe" if key.startswith("windows") else "gitleaks"
    buffer = io.BytesIO()
    if key.startswith("windows"):
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("LICENSE", "MIT")
            archive.writestr(name, BINARY)
    else:
        with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
            info = tarfile.TarInfo(name)
            info.size = len(BINARY)
            archive.addfile(info, io.BytesIO(BINARY))
    return buffer.getvalue()


def _config(key, data, **overrides):
    return {"version": "8.30.1", "url_template": "https://example.test/v{version}/gitleaks_{version}_{platform}.{ext}",
            "sha256": {key: hashlib.sha256(data).hexdigest()}, **overrides}


class Network:
    """A scripted transport: each request takes the next answer, bytes or an exception; it records each URL."""

    def __init__(self, *answers):
        self.answers, self.urls = list(answers), []

    def __call__(self, request, timeout):
        self.urls.append(request.full_url)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, BaseException):
            raise answer
        return io.BytesIO(answer)


def _http(status, headers=None):
    return urllib.error.HTTPError("https://example.test/x", status, "status", headers or {}, None)


def _no_sleep(waits):
    return waits.append


# --------------------------------------------------------------------------- #
# Platforms and the pinned config
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(("system", "machine", "expected"), [
    ("win32", "AMD64", "windows_x64"), ("win32", "ARM64", "windows_arm64"), ("linux", "x86_64", "linux_x64"),
    ("linux", "aarch64", "linux_arm64"), ("darwin", "arm64", "darwin_arm64"), ("darwin", "x86_64", "darwin_x64"),
    ("linux", "armv7l", None), ("freebsd14", "amd64", None),
])
def test_given_a_platform_should_name_its_gitleaks_build(system, machine, expected):
    assert platform_key(system, machine) == expected


def test_the_pinned_config_has_a_hash_for_every_build_fab_test_names():
    config = gitleaks_config()

    assert config["version"] == "8.30.1"
    assert sorted(config["sha256"]) == ["darwin_arm64", "darwin_x64", "linux_arm64", "linux_x64", "windows_arm64",
                                        "windows_x64"]
    assert all(len(value) == 64 and int(value, 16) >= 0 for value in config["sha256"].values())
    assert config["release_source"] == {"type": "github_release", "repo": "gitleaks/gitleaks",
                                        "allow_prerelease": False}


def test_third_party_md_names_the_pinned_gitleaks_and_its_license():
    rows = [line.split(" | ") for line in (ROOT / "THIRD-PARTY.md").read_text(encoding="utf-8").splitlines()
            if line.startswith("| [gitleaks]")]

    name = f"| [gitleaks](https://github.com/gitleaks/gitleaks) {gitleaks_config()['version']}"
    assert [row[0:3] for row in rows] == [[name, "`fabric_app`", "MIT"]]


# --------------------------------------------------------------------------- #
# Install
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("key", ["windows_x64", "linux_x64"])
def test_given_a_first_run_should_download_verify_extract_and_reuse(tmp_path, key):
    data = _archive(key)
    network = Network(data)

    first = ensure_gitleaks(tmp_path, _config(key, data), key, opener=network, sleep=_no_sleep([]))
    second = ensure_gitleaks(tmp_path, _config(key, data), key, opener=network, sleep=_no_sleep([]))

    extension = "zip" if key.startswith("windows") else "tar.gz"
    assert first == second == tmp_path / "gitleaks" / "8.30.1" / key / first.name
    assert first.name == ("gitleaks.exe" if key.startswith("windows") else "gitleaks")
    assert first.read_bytes() == BINARY
    assert network.urls == [f"https://example.test/v8.30.1/gitleaks_8.30.1_{key}.{extension}"]


def test_given_a_platform_with_no_build_should_say_which(tmp_path):
    with pytest.raises(GitleaksUnavailableError, match=r"^gitleaks has no build for this platform \(freebsd14 amd64\)"):
        ensure_gitleaks(tmp_path, _config("linux_x64", b""), None, platform_label="freebsd14 amd64")


def test_given_a_wrong_hash_should_refuse_it_naming_the_file_and_both_hashes(tmp_path):
    data = _archive("linux_x64")
    config = _config("linux_x64", data, sha256={"linux_x64": "0" * 64})
    network = Network(data)

    with pytest.raises(GitleaksUnavailableError) as raised:
        ensure_gitleaks(tmp_path, config, "linux_x64", opener=network, sleep=_no_sleep([]))

    assert str(raised.value) == (f"gitleaks_8.30.1_linux_x64.tar.gz has sha256 {hashlib.sha256(data).hexdigest()}, "
                                 f"but fab-test expects {'0' * 64}, so it was not run; run again, and report it if "
                                 "it repeats")
    assert len(network.urls) == 1
    assert not (tmp_path / "gitleaks").exists() or not any((tmp_path / "gitleaks").rglob("gitleaks*"))


@pytest.mark.parametrize(("failure", "requests", "message"), [
    (urllib.error.URLError(socket.gaierror(11001, "getaddrinfo failed")), 1,
     "cannot resolve example.test: check the network connection, the host name, or the proxy."),
    (urllib.error.URLError(ssl.SSLCertVerificationError(1, "certificate verify failed")), 1,
     "example.test's certificate is not trusted"),
    (ConnectionResetError(10054, "connection reset"), 3,
     "example.test did not answer (connection reset); rerun later."),
    (_http(503), 3, "example.test answered HTTP 503: status. The service failed; rerun later."),
    (_http(404), 1, "example.test answered HTTP 404: status. Check that the item exists"),
])
def test_given_a_network_failure_should_retry_only_what_can_recover(tmp_path, failure, requests, message):
    network = Network(failure)
    waits = []

    with pytest.raises(GitleaksUnavailableError) as raised:
        ensure_gitleaks(tmp_path, _config("linux_x64", b""), "linux_x64", opener=network, sleep=waits.append)

    assert len(network.urls) == requests
    assert len(waits) == requests - 1
    assert str(raised.value).startswith(f"couldn't download gitleaks: {message}")


def test_given_a_server_asking_to_wait_should_wait_that_long_then_succeed(tmp_path):
    data = _archive("linux_x64")
    network = Network(_http(429, {"Retry-After": "7"}), data)
    waits = []

    ensure_gitleaks(tmp_path, _config("linux_x64", data), "linux_x64", opener=network, sleep=waits.append)

    assert len(network.urls) == 2
    assert waits[0] >= 7


def test_given_an_archive_without_the_binary_should_say_so(tmp_path):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("README.md", "no binary here")
    data = buffer.getvalue()

    with pytest.raises(GitleaksUnavailableError, match=r"has no gitleaks\.exe in it"):
        ensure_gitleaks(tmp_path, _config("windows_x64", data), "windows_x64", opener=Network(data),
                        sleep=_no_sleep([]))


def test_given_a_cache_it_cannot_write_should_name_the_folder(tmp_path):
    data = _archive("linux_x64")
    blocked = tmp_path / "blocked"
    blocked.write_text("a file where the cache folder should be", encoding="utf-8")

    with pytest.raises(GitleaksUnavailableError, match=r"^fab-test couldn't write its tool cache in .*blocked"):
        ensure_gitleaks(blocked, _config("linux_x64", data), "linux_x64", opener=Network(data), sleep=_no_sleep([]))


# --------------------------------------------------------------------------- #
# The real build
# --------------------------------------------------------------------------- #


def test_the_real_pinned_build_runs_and_reports_its_version():
    """The cached build for this machine, checked against analyzers.json's sha256 when it was downloaded."""
    executable = cached_gitleaks()

    run = subprocess.run([str(executable), "version"], capture_output=True, text=True, timeout=60, check=True)

    assert run.stdout.strip() == gitleaks_config()["version"]
    assert executable.parent == TOOLCHAIN / "gitleaks" / "8.30.1" / platform_key()

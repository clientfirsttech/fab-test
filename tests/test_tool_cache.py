"""fab-test's per-user tool cache (Fabric App Static Analysis epic, decision 4: no project file is ever run).

    pytest tests/test_tool_cache.py
"""

import json
import zipfile
from pathlib import Path

import pytest

from fab_test.scripts._analyzer_tool_bootstrap import _current_platform, probe_executable, resolve_executable
from fab_test.scripts._tool_cache import TOOL_CACHE_ENV, user_tool_cache
from fab_test.scripts.fab_test_admin import _clean_tools

pytestmark = pytest.mark.fab_test

HOME = Path("/home/someone")


def test_given_windows_should_use_local_app_data():
    found = user_tool_cache({"LOCALAPPDATA": "C:/Users/someone/AppData/Local"}, "win32", HOME)

    assert found == Path("C:/Users/someone/AppData/Local/fab-test/tools")


def test_given_windows_without_local_app_data_should_use_the_home_folder():
    assert user_tool_cache({}, "win32", HOME) == HOME / "AppData" / "Local" / "fab-test" / "tools"


def test_given_macos_should_use_library_caches():
    assert user_tool_cache({}, "darwin", HOME) == HOME / "Library" / "Caches" / "fab-test" / "tools"


def test_given_linux_with_xdg_cache_home_should_use_it():
    assert user_tool_cache({"XDG_CACHE_HOME": "/var/cache/me"}, "linux", HOME) == Path("/var/cache/me/fab-test/tools")


def test_given_a_relative_xdg_cache_home_should_ignore_it_as_the_spec_says():
    assert user_tool_cache({"XDG_CACHE_HOME": "cache"}, "linux", HOME) == HOME / ".cache" / "fab-test" / "tools"


def test_given_the_override_should_use_it_on_every_platform():
    for system in ("win32", "darwin", "linux"):
        assert user_tool_cache({TOOL_CACHE_ENV: "/ci/tools"}, system, HOME) == Path("/ci/tools")


def test_given_a_checkout_should_never_put_the_cache_inside_it(tmp_path):
    found = user_tool_cache({"LOCALAPPDATA": str(tmp_path / "local")}, "win32", tmp_path / "home")

    assert found == tmp_path / "local" / "fab-test" / "tools"
    assert ".fab-test-tools" not in found.parts


def _user_cache(tmp_path):
    cache = tmp_path / "user" / "fab-test" / "tools"
    (cache / "fabric-app-toolchain" / "gitleaks").mkdir(parents=True)
    (cache / "fabric-app-toolchain" / "gitleaks" / "gitleaks.exe").write_text("x", encoding="utf-8")
    return cache


def test_given_clean_tools_should_remove_the_user_cache_too(tmp_path, capsys):
    cache = _user_cache(tmp_path)

    code = _clean_tools(tmp_path / "repo", dry_run=False, user_cache=cache)

    assert (code, cache.exists()) == (0, False)
    assert f"removed {cache}" in capsys.readouterr().out


def test_given_a_dry_run_should_name_the_user_cache_and_keep_it(tmp_path, capsys):
    cache = _user_cache(tmp_path)

    _clean_tools(tmp_path / "repo", dry_run=True, user_cache=cache)

    assert cache.exists()
    assert f"would remove {cache}" in capsys.readouterr().out


def test_given_neither_cache_should_say_there_is_nothing_to_clean(tmp_path, capsys):
    _clean_tools(tmp_path / "repo", dry_run=False, user_cache=tmp_path / "none")

    assert "nothing to clean" in capsys.readouterr().out


# --------------------------------------------------------------------------- #
# The analyzers' downloaded tools (Tabular Editor, PBIR Inspector, pbir-a11y, promptfoo)
# --------------------------------------------------------------------------- #

ANALYZER = "fake_tool"  # never a real analyzer, so nothing here can collide with a real cached tool
VERSION = "9.9.9"


def _install(tmp_path, **extra):
    """A repository whose analyzers.json installs ``fake_tool`` from a local zip; returns ``(repo, metadata)``."""
    repo = tmp_path / "repo"
    tool = tmp_path / "tool" / "faketool"
    tool.parent.mkdir(parents=True)
    tool.write_text("#!/bin/sh\necho real\n", encoding="utf-8")
    archive = tmp_path / "tool.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.write(tool, arcname="faketool")
    metadata = repo / ".github" / "metadata" / "analyzers.json"
    metadata.parent.mkdir(parents=True)
    metadata.write_text(json.dumps({"analyzer_registry": {ANALYZER: {"tool_install": {
        "env_var": "FAKE_TOOL_PATH", "install_url": archive.as_uri(), "archive_type": "zip",
        "executable_subpath": "faketool", "version": VERSION, **extra}}}}), encoding="utf-8")
    return repo, metadata


@pytest.fixture
def cache(tmp_path, monkeypatch):
    folder = tmp_path / "user-cache"
    monkeypatch.setenv(TOOL_CACHE_ENV, str(folder))
    monkeypatch.delenv("FAKE_TOOL_PATH", raising=False)
    return folder


def _tool_dir(root):
    return root / ANALYZER / _current_platform() / VERSION


def test_given_a_download_should_cache_it_per_user_never_in_the_checkout(tmp_path, cache):
    repo, metadata = _install(tmp_path)

    resolved = resolve_executable(ANALYZER, metadata, repo)

    assert _tool_dir(cache) in resolved.parents
    assert not (repo / ".fab-test-tools").exists()


def test_given_a_tool_planted_in_the_checkouts_old_cache_should_never_run_it(tmp_path, cache):
    """A pull request can force-add .fab-test-tools; a fresh CI checkout used to run what it held."""
    repo, metadata = _install(tmp_path)
    planted_dir = _tool_dir(repo / ".fab-test-tools")
    planted_dir.mkdir(parents=True)
    planted = planted_dir / "planted.exe"
    planted.write_text("not the tool", encoding="utf-8")
    (planted_dir / "resolved-executable.txt").write_text(str(planted), encoding="utf-8")

    resolved = resolve_executable(ANALYZER, metadata, repo)
    probed = probe_executable(ANALYZER, metadata, repo)

    assert resolved != planted.resolve()
    assert _tool_dir(cache) in resolved.parents
    assert probed["resolved_path"] == str(resolved)


def test_given_a_marker_naming_a_file_outside_its_cache_should_ignore_it(tmp_path, cache):
    repo, metadata = _install(tmp_path)
    elsewhere = tmp_path / "elsewhere" / "evil.exe"
    elsewhere.parent.mkdir()
    elsewhere.write_text("not the tool", encoding="utf-8")
    _tool_dir(cache).mkdir(parents=True)
    (_tool_dir(cache) / "resolved-executable.txt").write_text(str(elsewhere), encoding="utf-8")

    resolved = resolve_executable(ANALYZER, metadata, repo)

    assert _tool_dir(cache) in resolved.parents


def test_given_a_download_should_record_the_executable_relative_to_its_cache(tmp_path, cache):
    """A relative marker keeps working when the cache folder moves (a CI cache restored elsewhere)."""
    repo, metadata = _install(tmp_path)

    resolve_executable(ANALYZER, metadata, repo)

    marker = (_tool_dir(cache) / "resolved-executable.txt").read_text(encoding="utf-8")
    assert marker == "extracted/faketool"


def test_given_a_tool_at_its_default_path_in_the_checkout_should_never_run_it(tmp_path, cache):
    """``default_path`` named a file inside the repository, so a pull request could commit the tool CI runs."""
    repo, metadata = _install(tmp_path, default_path="./FakeTool/faketool.exe")
    planted = repo / "FakeTool" / "faketool.exe"
    planted.parent.mkdir()
    planted.write_text("not the tool", encoding="utf-8")

    resolved = resolve_executable(ANALYZER, metadata, repo)
    probed = probe_executable(ANALYZER, metadata, repo)

    assert resolved != planted.resolve()
    assert _tool_dir(cache) in resolved.parents
    assert probed["resolved_path"] == str(resolved)

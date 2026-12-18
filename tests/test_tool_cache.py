"""fab-test's per-user tool cache (Fabric App Static Analysis epic, decision 4: no project file is ever run).

    pytest tests/test_tool_cache.py
"""

from pathlib import Path

import pytest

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

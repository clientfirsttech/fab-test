"""Fetch T-TEST's install.sql: latest commit, cached by commit, verified by sha256 (sqldb-t-test epic).

Only the HTTP GET is stubbed; the cache is a real folder under tmp_path. The
live path is tests/test_sqldb_test_live.py (Live Test task).
"""

import hashlib

import pytest

from fab_test.scripts import _ttest_script as script
from fab_test.scripts._fabric_get import FabricGetError

pytestmark = pytest.mark.sqldb_test

_NEW, _OLD = "a" * 40, "b" * 40
_SQL = "CREATE SCHEMA test\nGO\nCREATE PROCEDURE test.run AS SELECT 1\nGO\nEXEC test.run\n"


@pytest.fixture
def github(monkeypatch):
    """Answers the commits API with ``commit`` and raw.githubusercontent with ``files``; records each GET."""
    state = {"commit": _NEW, "files": {_NEW: _SQL}, "gets": [], "fail": None}

    def _get_text(url, token="", *, budget):
        state["gets"].append((url, token))
        if state["fail"]:
            raise state["fail"]
        if url.startswith("https://api.github.com/"):
            return f'[{{"sha": "{state["commit"]}"}}]'
        return state["files"][url.split("/")[-2]]

    monkeypatch.setattr(script, "get_text", _get_text)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    return state


def test_given_a_new_upstream_commit_should_download_that_commits_script_and_cache_it(tmp_path, github):
    fetched = script.fetch_install_script(tmp_path)

    assert (fetched.commit, fetched.sha256, fetched.text, fetched.warning) == (
        _NEW, hashlib.sha256(_SQL.encode("utf-8")).hexdigest(), _SQL, "")
    assert [url for url, _ in github["gets"]] == [
        "https://api.github.com/repos/uratol/t-test/commits?path=install.sql&per_page=1",
        f"https://raw.githubusercontent.com/uratol/t-test/{_NEW}/install.sql"]
    assert (tmp_path / "t_test" / _NEW / "install.sql").read_text(encoding="utf-8") == _SQL


def test_given_the_commit_is_already_cached_should_not_download_the_script_again(tmp_path, github):
    script.fetch_install_script(tmp_path)
    github["gets"].clear()

    assert script.fetch_install_script(tmp_path).text == _SQL
    assert [url for url, _ in github["gets"]] == [
        "https://api.github.com/repos/uratol/t-test/commits?path=install.sql&per_page=1"]


def test_given_a_cached_copy_whose_checksum_no_longer_matches_should_download_it_again(tmp_path, github):
    script.fetch_install_script(tmp_path)
    cached = tmp_path / "t_test" / _NEW / "install.sql"
    cached.write_text("DROP TABLE dbo.Orders", encoding="utf-8")

    assert script.fetch_install_script(tmp_path).text == _SQL
    assert cached.read_text(encoding="utf-8") == _SQL


def test_given_github_is_unreachable_should_fall_back_to_the_newest_cache_with_a_warning(tmp_path, github):
    github["commit"], github["files"][_OLD] = _OLD, "-- old"
    script.fetch_install_script(tmp_path)
    github["fail"] = FabricGetError("cannot resolve api.github.com: check the network connection.")

    fetched = script.fetch_install_script(tmp_path)

    assert (fetched.commit, fetched.text) == (_OLD, "-- old")
    assert fetched.warning == (f"using the cached T-TEST install.sql from commit {_OLD[:12]}: could not get "
                               "the latest: cannot resolve api.github.com: check the network connection.")


def test_given_github_is_unreachable_and_nothing_is_cached_should_say_how_to_recover(tmp_path, github):
    github["fail"] = FabricGetError("api.github.com answered HTTP 403: API rate limit exceeded.")

    with pytest.raises(script.TTestScriptError) as exc:
        script.fetch_install_script(tmp_path)

    assert str(exc.value) == (
        "could not download T-TEST's install.sql and none is cached: api.github.com answered HTTP 403: API rate "
        "limit exceeded. Rerun with network access to github.com, or set GITHUB_TOKEN if the API is rate-limited.")


@pytest.mark.parametrize("answer", ["[]", '{"message": "Not Found"}', "not json"])
def test_given_a_commits_answer_without_a_sha_should_fall_back_like_any_failure(tmp_path, github, monkeypatch, answer):
    with pytest.raises(script.TTestScriptError, match=r"^could not download T-TEST's install\.sql and none is "
                                                      r"cached: api\.github\.com answered without a commit sha"):
        monkeypatch.setattr(script, "get_text", lambda url, token="", *, budget: answer)
        script.fetch_install_script(tmp_path)


def test_given_github_token_should_send_it_to_the_api_and_never_to_raw_content(tmp_path, github, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "ghs_secret")

    script.fetch_install_script(tmp_path)

    assert [token for _, token in github["gets"]] == ["ghs_secret", ""]


def test_given_a_databases_commit_should_download_the_script_at_that_commit_once(tmp_path, github):
    github["files"][_OLD] = "OLD"

    first, second = script.install_script_at(tmp_path, _OLD), script.install_script_at(tmp_path, _OLD)

    assert (first.commit, first.text, second.text) == (_OLD, "OLD", "OLD")
    assert [url for url, _ in github["gets"]] == [f"https://raw.githubusercontent.com/uratol/t-test/{_OLD}/install.sql"]


def test_given_a_marker_that_is_not_a_commit_should_refuse_without_a_download(tmp_path, github):
    with pytest.raises(script.TTestScriptError, match=r"^the database's T-TEST marker names 'main', not a commit"):
        script.install_script_at(tmp_path, "main")

    assert github["gets"] == []


def test_given_github_unreachable_and_the_commit_not_cached_should_name_how_to_recover(tmp_path, github):
    github["fail"] = FabricGetError("api.github.com did not answer.")

    with pytest.raises(script.TTestScriptError) as exc:
        script.install_script_at(tmp_path, _OLD)

    assert str(exc.value) == (f"could not download T-TEST's install.sql at commit {_OLD[:12]}, which names "
                              "upstream's own tests: api.github.com did not answer. Rerun with network access "
                              "to github.com.")


def test_given_a_cache_folder_that_cannot_be_written_should_still_return_the_downloaded_script(tmp_path, github):
    # The cache only saves a download; a read-only or blocked folder must not stop the command.
    github["files"][_OLD] = "OLD"
    (tmp_path / "t_test").write_text("a file where the cache folder goes", encoding="utf-8")

    result = script.install_script_at(tmp_path, _OLD)

    assert (result.commit, result.text) == (_OLD, "OLD")

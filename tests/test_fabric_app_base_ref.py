"""VER-03 and ``--base-ref`` (Fabric App Static Analysis epic, Package and compiler rules).

Each test builds a real git repository in tmp_path, commits a Rayfin project,
changes it, and runs the analyzer with only VER-03 enabled.

    pytest tests/test_fabric_app_base_ref.py
"""

import json
import os
import subprocess

import pytest

from fab_test.scripts._ci import under_ci
from fab_test.scripts._fabric_app_base_ref import BaseRefError, NotARepositoryError, resolve_base_ref
from fab_test.scripts._fabric_app_lint import analyze
from fab_test.scripts._metadata import FABRIC_APP_RULES, PACKAGED_METADATA
from fab_test.scripts._notebook_catalog import load_catalog

pytestmark = [pytest.mark.fabric_app]

CATALOG = [{**rule, "disabled": rule["id"] != "VER-03"} for rule in load_catalog(PACKAGED_METADATA / FABRIC_APP_RULES)]
CONFIG = "services:\n  auth: {}\n  data: {}\n"
_ENV = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}


def _git(cwd, *argv):
    return subprocess.run(["git", "-c", "user.name=fab-test", "-c", "user.email=fab-test@example.com",
                           "-c", "commit.gpgsign=false", *argv], cwd=cwd, env=_ENV, check=True,
                          capture_output=True, text=True, timeout=60)


def _write(root, files):
    for relative, content in files.items():
        path = root / relative
        if content is None:
            path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content, indent=2), encoding="utf-8")


def _package(version="1.0.0"):
    return {"name": "app", "version": version}


@pytest.fixture
def repo(tmp_path):
    """A repository whose `main` holds a project at ``app/``, on branch `feature`; returns ``(repo, project)``."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _write(root, {"README.md": "# repo\n", "app/rayfin/rayfin.yml": CONFIG, "app/package.json": _package(),
                  "app/src/App.tsx": "export const App = () => null;\n", "app/README.md": "# app\n",
                  "app/src/App.test.tsx": "test('x', () => {});\n"})
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    _git(root, "switch", "-q", "-c", "feature")  # work happens here; main stays the base
    return root, root / "app"


def _commit(root, files, message="change"):
    _write(root, files)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--allow-empty", "-m", message)


def _ver03(folder, base_ref="main"):
    findings, rows = analyze(folder, CATALOG, base_ref=base_ref)
    found = [f for f in findings if f["rule"] in ("VER-03", "APP.unapplied")]
    return found, {(row["status"], row["message"]) for row in rows if row["rule"] == "VER-03"}


def _messages(found):
    return " ".join(f["message"] for f in found)


# --------------------------------------------------------------------------- #
# Without --base-ref
# --------------------------------------------------------------------------- #


def test_given_no_base_ref_should_skip_with_the_reason_and_never_run_git(tmp_path):
    folder = tmp_path / "not-a-repository"
    _write(folder, {"rayfin/rayfin.yml": CONFIG, "package.json": _package()})

    found, rows = _ver03(folder, base_ref=None)

    # Outside any repository, git would have failed and added APP.unapplied: nothing did.
    assert found == []
    assert rows == {("skip", "no --base-ref was given, so there's no earlier version to compare with")}


# --------------------------------------------------------------------------- #
# Source changed
# --------------------------------------------------------------------------- #


def test_given_source_changed_and_the_version_unchanged_should_fire_at_the_version(repo):
    root, app = repo
    _commit(root, {"app/src/App.tsx": "export const App = () => 'hi';\n"})

    found, _rows = _ver03(app)

    assert [(f["rule"], f["object"], f["severity"]) for f in found] == [("VER-03", "package.json:3", "error")]
    assert found[0]["message"] == ("source changed since main (1 file: src/App.tsx), but package.json's version is "
                                   "still 1.0.0; bump it, for example to 1.0.1")


def test_given_the_version_bumped_should_pass(repo):
    root, app = repo
    _commit(root, {"app/src/App.tsx": "export const App = () => 'hi';\n", "app/package.json": _package("1.1.0")})

    found, rows = _ver03(app)

    assert found == []
    assert {status for status, _message in rows} == {"pass"}


@pytest.mark.parametrize("files", [
    {"app/README.md": "# app, described\n"},
    {"app/src/App.test.tsx": "test('y', () => {});\n"},
    {"app/src/__tests__/more.ts": "export {};\n"},
    {"other/src/x.ts": "export const outside = 1;\n"},
], ids=["markdown", "test-file", "tests-folder", "outside-the-project"])
def test_given_only_docs_tests_or_other_folders_changed_should_pass(repo, files):
    root, app = repo
    _commit(root, files)

    found, rows = _ver03(app)

    assert found == []
    assert {status for status, _message in rows} == {"pass"}


def test_given_an_uncommitted_change_should_count_it(repo):
    root, app = repo
    _write(root, {"app/rayfin/rayfin.yml": CONFIG + "  functions: {enabled: true}\n"})

    found, _rows = _ver03(app)

    assert "(1 file: rayfin/rayfin.yml)" in _messages(found)


def test_given_a_new_file_git_does_not_track_yet_should_count_it(repo):
    root, app = repo
    _write(root, {"app/src/new.ts": "export const x = 1;\n"})

    found, _rows = _ver03(app)

    assert "(1 file: src/new.ts)" in _messages(found)


def test_given_many_changed_files_should_name_three_and_count_the_rest(repo):
    root, app = repo
    _commit(root, {f"app/src/m{i}.ts": "export {};\n" for i in range(5)})

    found, _rows = _ver03(app)

    assert "(5 files: src/m0.ts, src/m1.ts, src/m2.ts and 2 more)" in _messages(found)


def test_given_a_deleted_source_file_should_count_it(repo):
    root, app = repo
    _commit(root, {"app/src/App.tsx": None})

    found, _rows = _ver03(app)

    assert "(1 file: src/App.tsx)" in _messages(found)


# --------------------------------------------------------------------------- #
# The version itself
# --------------------------------------------------------------------------- #


def test_given_a_lower_version_should_fire_even_without_a_source_change(repo):
    root, app = repo
    _commit(root, {"app/package.json": _package("0.9.0")})

    found, _rows = _ver03(app)

    assert _messages(found) == ("package.json's version 0.9.0 is lower than 1.0.0 at main; "
                                "a version only goes up, so use one above 1.0.0")


@pytest.mark.parametrize(("before", "after", "fires"), [
    ("1.0.0-alpha", "1.0.0", False),
    ("1.0.0", "1.0.0-alpha", True),
    ("1.0.0-alpha.2", "1.0.0-alpha.10", False),
    ("1.0.0-beta", "1.0.0-alpha", True),
    ("1.0.0+build.1", "1.0.0+build.2", True),
    ("1.9.0", "1.10.0", False),
])
def test_given_prerelease_and_build_versions_should_compare_by_semver_precedence(repo, before, after, fires):
    root, app = repo
    _commit(root, {"app/package.json": _package(before)})
    _commit(root, {"app/src/App.tsx": "export const App = () => 'hi';\n", "app/package.json": _package(after)})

    found, _rows = _ver03(app, base_ref="HEAD~1")

    assert bool(found) is fires, _messages(found)


def test_given_a_prerelease_still_unchanged_should_not_suggest_a_version(repo):
    root, app = repo
    _commit(root, {"app/package.json": _package("2.0.0-rc.1")})
    _commit(root, {"app/src/App.tsx": "export const App = () => 'hi';\n"})

    found, _rows = _ver03(app, base_ref="HEAD~1")

    assert _messages(found).endswith("but package.json's version is still 2.0.0-rc.1; bump it")


def test_given_a_version_that_is_not_semver_should_skip_and_leave_it_to_ver_01(repo):
    root, app = repo
    _commit(root, {"app/package.json": _package("1.2")})

    found, rows = _ver03(app)

    assert found == []
    assert rows == {("skip", "package.json's version isn't semver, so fab-test can't compare it (VER-01)")}


@pytest.mark.parametrize("before", [{"name": "app"}, {"name": "app", "version": "next"}, "not json"])
def test_given_no_readable_version_at_the_base_ref_should_skip_never_claiming_a_pass(repo, before):
    root, app = repo
    _commit(root, {"app/package.json": before})
    _commit(root, {"app/src/App.tsx": "export const App = () => 'hi';\n", "app/package.json": _package()})

    found, rows = _ver03(app, base_ref="HEAD~1")

    assert found == []
    why = "package.json at HEAD~1 has no semver version, so there's no earlier version to compare with"
    assert rows == {("skip", why)}


def test_given_the_base_moved_on_since_the_branch_left_it_should_judge_only_the_branch(repo):
    """Like a pull request's diff: compared with where the branch left the base, not the base's newest commit."""
    root, app = repo
    _git(root, "switch", "-q", "main")
    _commit(root, {"app/src/Other.tsx": "export {};\n", "app/package.json": _package("1.1.0")})
    _git(root, "switch", "-q", "feature")
    _commit(root, {"app/README.md": "# app, documented\n"})

    found, rows = _ver03(app)

    assert found == []
    assert {status for status, _message in rows} == {"pass"}


def test_given_the_branch_changed_source_after_the_base_moved_on_should_name_only_its_own_files(repo):
    root, app = repo
    _git(root, "switch", "-q", "main")
    _commit(root, {"app/src/Other.tsx": "export {};\n"})
    _git(root, "switch", "-q", "feature")
    _commit(root, {"app/src/Mine.tsx": "export {};\n"})

    found, _rows = _ver03(app)

    assert "(1 file: src/Mine.tsx)" in _messages(found)


def test_given_a_project_that_is_new_since_the_base_ref_should_skip(repo):
    root, _app = repo
    _commit(root, {"new/rayfin/rayfin.yml": CONFIG, "new/package.json": _package()})

    found, rows = _ver03(root / "new", base_ref="HEAD~1")

    assert found == []
    new = "the project has no package.json at HEAD~1, so there's no earlier version to compare with"
    assert rows == {("skip", new)}


# --------------------------------------------------------------------------- #
# When git can't answer
# --------------------------------------------------------------------------- #


def test_given_a_project_outside_any_repository_should_say_it_was_not_checked(tmp_path):
    folder = tmp_path / "loose"
    _write(folder, {"rayfin/rayfin.yml": CONFIG, "package.json": _package()})

    found, rows = _ver03(folder)

    assert [(f["rule"], f["object"], f["severity"]) for f in found] == [
        ("APP.unapplied", "git", "error" if under_ci() else "warning")]
    assert found[0]["message"] == f"VER-03 wasn't checked: {folder} isn't in a git repository"
    assert {status for status, _message in rows} == {"skip"}


def test_given_a_ref_this_repository_does_not_know_should_say_it_was_not_checked(repo):
    _root, app = repo

    found, _rows = _ver03(app, base_ref="no-such-branch")

    assert [f["rule"] for f in found] == ["APP.unapplied"]
    assert "git doesn't know 'no-such-branch' here" in found[0]["message"]


def test_given_a_deployed_app_should_skip(tmp_path):
    folder = tmp_path / "fabric-app-1.AppBackend"
    _write(folder, {"rayfin.yml": CONFIG})

    _found, rows = _ver03(folder)

    assert rows == {("skip", "a deployed app holds no package.json, lockfile or tsconfig")}


# --------------------------------------------------------------------------- #
# resolve_base_ref: the CLI's early check
# --------------------------------------------------------------------------- #


def test_given_a_known_ref_should_resolve_it_to_a_commit(repo):
    root, app = repo

    assert resolve_base_ref(app, "main") == _git(root, "rev-parse", "HEAD").stdout.strip()


UNFETCHED = ("git doesn't know 'no-such-branch' here; fetch it first, such as git fetch origin no-such-branch, "
             "since CI checkouts are often shallow")
UNFETCHED_REMOTE = ("git doesn't know 'origin/release' here; fetch it first, such as git fetch origin release, "
                    "since CI checkouts are often shallow")


@pytest.mark.parametrize(("ref", "says"), [
    ("no-such-branch", UNFETCHED),
    ("origin/release", UNFETCHED_REMOTE),
    ("--output=x", "'--output=x' isn't a git ref"),
    ("", "'' isn't a git ref"),
])
def test_given_a_ref_that_cannot_be_used_should_say_why(repo, ref, says):
    root, app = repo
    _git(root, "remote", "add", "origin", "https://example.com/repo.git")

    with pytest.raises(BaseRefError) as caught:
        resolve_base_ref(app, ref)

    assert str(caught.value) == says


def test_given_a_git_planted_in_the_working_folder_should_run_the_one_on_path(repo, monkeypatch):
    """Windows runs a program from the working folder (a run's is usually the checkout's root) before PATH, unless
    NoDefaultCurrentDirectoryInExePath is set."""
    root, app = repo
    head = _git(root, "rev-parse", "HEAD").stdout.strip()
    (root / "git.exe").write_bytes(b"not git")
    monkeypatch.chdir(root)
    monkeypatch.delenv("NoDefaultCurrentDirectoryInExePath", raising=False)

    assert resolve_base_ref(app, "main") == head


def test_given_a_folder_outside_any_repository_should_say_so_apart_from_an_unknown_ref(tmp_path):
    with pytest.raises(NotARepositoryError) as caught:
        resolve_base_ref(tmp_path, "main")

    assert str(caught.value) == f"{tmp_path} isn't in a git repository"

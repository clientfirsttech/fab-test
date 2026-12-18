"""SEC-03, gitleaks over the project's files (Fabric App Static Analysis epic, Secret scanning, decision 7).

Each test writes a project with a token generated at test time (never a
committed secret) and runs the real, pinned gitleaks from the repository's
tool cache (tests/_fabric_app_tools.py), downloaded only if it's missing. A test that needs gitleaks to be missing
passes a ``scan`` that raises, as a platform with no build would.

    pytest tests/test_fabric_app_secret_scan.py
"""

import json
import secrets
import string

import pytest

from fab_test.scripts._fabric_app_gitleaks import GitleaksUnavailableError
from fab_test.scripts._fabric_app_lint import analyze
from fab_test.scripts._fabric_app_secret_scan import scan
from fab_test.scripts._metadata import FABRIC_APP_RULES, PACKAGED_METADATA
from fab_test.scripts._notebook_catalog import load_catalog
from tests._fabric_app_tools import cached_gitleaks

pytestmark = [pytest.mark.fabric_app]

CATALOG = load_catalog(PACKAGED_METADATA / FABRIC_APP_RULES)
CONFIG = "services:\n  auth: {}\n  data: {}\n"


def _token(prefix="ghp_", length=36):
    return prefix + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(length))


@pytest.fixture(scope="module")
def gitleaks():
    return cached_gitleaks()


@pytest.fixture
def project(tmp_path):
    def write(files):
        root = tmp_path / "app"
        defaults = {"rayfin/rayfin.yml": CONFIG, "package.json": json.dumps({"name": "app", "version": "1.0.0"})}
        for relative, content in {**defaults, **files}.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return root

    return write


def _run(folder, gitleaks):
    return analyze(folder, CATALOG, lambda _files: {}, lambda root: scan(root, gitleaks))


def _found(folder, gitleaks):
    return [(f["object"], f["tool_rule"]) for f in _run(folder, gitleaks)[0] if f["rule"] == "SEC-03"]


def test_given_a_token_in_source_should_fire_naming_file_line_and_gitleaks_rule(project, gitleaks):
    token = _token()
    folder = project({"src/a.ts": f'// settings\nexport const token = "{token}";\n'})

    findings, rows = _run(folder, gitleaks)

    leaks = [f for f in findings if f["rule"] == "SEC-03"]
    assert [(f["object"], f["tool_rule"], f["severity"], f["check"]) for f in leaks] == [
        ("src/a.ts:2", "github-pat", "error", "secrets")]
    assert leaks[0]["message"].endswith("add src/a.ts:github-pat:2 to .gitleaksignore")
    assert token not in json.dumps([findings, rows])
    assert token[4:12] not in json.dumps([findings, rows])


@pytest.mark.parametrize("relative", [
    "node_modules/pkg/index.js", "dist/assets/index.js", "package-lock.json", ".agents/kit/a.ts",
    "fab-test-results/fabric_app/app/envelope.json",
])
def test_given_a_token_only_where_fab_test_skips_should_not_fire(project, gitleaks, relative):
    folder = project({relative: f'{{"token": "{_token()}"}}\n'})

    assert _found(folder, gitleaks) == []


def test_given_the_same_token_skipped_and_in_source_should_fire_once_for_source(project, gitleaks):
    token = _token()
    folder = project({"node_modules/pkg/index.js": f'"{token}"\n', "src/a.ts": f'const t = "{token}";\n'})

    assert _found(folder, gitleaks) == [("src/a.ts:1", "github-pat")]


def test_given_a_rayfin_publishable_key_should_not_fire(project, gitleaks):
    folder = project({"src/client.ts": f'const api_key = "{_token("pk-", 24)}";\n'})

    assert _found(folder, gitleaks) == []


def test_given_a_fingerprint_in_gitleaksignore_should_honor_it(project, gitleaks):
    folder = project({"src/a.ts": f'const t = "{_token()}";\n', ".gitleaksignore": "src/a.ts:github-pat:1\n"})

    assert _found(folder, gitleaks) == []


def test_given_the_same_tree_twice_should_find_the_same(project, gitleaks):
    folder = project({"src/a.ts": f'const a = "{_token()}";\n', "src/b.ts": f'\n\nconst b = "{_token()}";\n'})

    assert _found(folder, gitleaks) == _found(folder, gitleaks) == [("src/a.ts:1", "github-pat"),
                                                                    ("src/b.ts:3", "github-pat")]


def test_given_no_gitleaks_should_say_so_and_still_run_sec_01_and_02(project, monkeypatch):
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("TF_BUILD", raising=False)

    def no_build(_root):
        raise GitleaksUnavailableError("gitleaks has no build for this platform (freebsd14 amd64)")

    findings, rows = analyze(project({}), CATALOG, lambda _files: {}, no_build)

    assert [(f["rule"], f["severity"], f["object"], f["check"]) for f in findings if f["rule"] == "APP.unapplied"] == [
        ("APP.unapplied", "warning", "gitleaks", "secrets")]
    statuses = {row["rule"]: row["status"] for row in rows if row["rule"].startswith("SEC-")}
    assert statuses["SEC-03"] == "skip"
    assert statuses["SEC-02"] == "pass"

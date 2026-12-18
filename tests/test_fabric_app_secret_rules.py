"""SEC-01 and SEC-02 (Fabric App Static Analysis epic, Secret rules).

SEC-01 asks git which files are tracked, so its tests make a real repository
in tmp_path. No test writes a real secret: values are made up, and every
SEC-02 test checks the value never reaches a message.

    pytest tests/test_fabric_app_secret_rules.py
"""

import json
import shutil
import subprocess

import pytest

from fab_test.scripts._fabric_app_lint import analyze
from fab_test.scripts._fabric_app_project import file_size
from fab_test.scripts._metadata import FABRIC_APP_RULES, PACKAGED_METADATA
from fab_test.scripts._notebook_catalog import load_catalog

pytestmark = [pytest.mark.fabric_app]

CATALOG = load_catalog(PACKAGED_METADATA / FABRIC_APP_RULES)
CONFIG = "services:\n  auth: {}\n  data: {}\n"
VALUE = "made-up-value-7731"


@pytest.fixture
def project(tmp_path):
    def write(files=None, *, tracked=(), git=True):
        root = tmp_path / "app"
        defaults = {"rayfin/rayfin.yml": CONFIG, "package.json": json.dumps({"name": "app", "version": "1.0.0"})}
        for relative, text in {**defaults, **(files or {})}.items():
            (root / relative).parent.mkdir(parents=True, exist_ok=True)
            (root / relative).write_text(text, encoding="utf-8")
        if git:
            assert shutil.which("git"), "git is needed to test SEC-01"
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(["git", "-C", str(root), "add", "-f", "--", "package.json", *tracked], check=True)
        return root

    return write


def _found(folder, prefix="SEC"):
    return [(f["rule"], f["object"]) for f in analyze(folder, CATALOG)[0] if f["rule"].startswith(prefix)]


def _messages(folder):
    return " ".join(f["message"] for f in analyze(folder, CATALOG)[0])


def _status(folder, rule):
    return [(row["status"], row["message"]) for row in analyze(folder, CATALOG)[1] if row["rule"] == rule]


# --------------------------------------------------------------------------- #
# SEC-01
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("path", [
    "rayfin/.env", "rayfin/.env.secrets", "packages/frontend/.env.local", ".env.production.local",
    "api/local.settings.json", "rayfin/.deployments.json",
])
def test_given_a_secret_file_tracked_by_git_should_fire_and_say_how_to_untrack_it(project, path):
    folder = project({path: f"X={VALUE}\n"}, tracked=[path])

    assert _found(folder) == [("SEC-01", f"{path}:1")]
    assert f"git rm --cached {path}" in _messages(folder) and ".gitignore" in _messages(folder)


def test_given_a_template_settings_file_in_rayfins_agents_kit_should_pass(project):
    path = ".agents/skills/functions/kit/local.settings.json"

    assert _found(project({path: "{}"}, tracked=[path])) == []


def test_given_the_same_file_untracked_should_pass(project):
    folder = project({"rayfin/.env.secrets": f"X={VALUE}\n"})

    assert _found(folder) == []
    assert [s for s, _m in _status(folder, "SEC-01")] == ["pass"]


def test_given_no_git_repository_should_skip_sec_01_saying_why(project):
    folder = project(git=False)

    assert [(s, "git repository" in m) for s, m in _status(folder, "SEC-01")] == [("skip", True)]


def test_given_a_repository_config_that_runs_a_program_should_not_run_it(project):
    folder = project()
    marker = folder / "ran.txt"
    subprocess.run(["git", "-C", str(folder), "config", "core.fsmonitor", f"echo x > {marker.as_posix()}"], check=True)

    analyze(folder, CATALOG)

    assert not marker.exists()


# --------------------------------------------------------------------------- #
# SEC-02
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("name", ["VITE_API_SECRET", "VITE_CLIENT_SECRET", "VITE_DB_PASSWORD", "VITE_API_KEY",
                                  "VITE_APIKEY", "VITE_GITHUB_TOKEN", "VITE_PRIVATE_KEY"])
def test_given_a_secret_named_vite_variable_in_source_should_fire_naming_it(project, name):
    folder = project({"src/api.ts": f"\nconst key = import.meta.env.{name};\n"})

    assert _found(folder) == [("SEC-02", "src/api.ts:2")]
    assert name in _messages(folder)


@pytest.mark.parametrize("name", ["VITE_RAYFIN_PUBLISHABLE_KEY", "VITE_TOKEN_URL", "VITE_FABRIC_WORKSPACE_ID",
                                  "VITE_KEYBOARD_LAYOUT", "MY_VITE_SECRET"])
def test_given_a_vite_variable_not_named_like_a_secret_should_pass(project, name):
    assert _found(project({"src/api.ts": f"const key = import.meta.env.{name};\n"})) == []


def test_given_a_secret_named_variable_in_an_env_file_should_fire_without_its_value(project):
    folder = project({"packages/web/.env": f"# made up\nVITE_RAYFIN_URL=http://localhost\nVITE_CLIENT_SECRET={VALUE}\n"})

    assert _found(folder) == [("SEC-02", "packages/web/.env:3")]
    assert "VITE_CLIENT_SECRET" in _messages(folder) and VALUE not in _messages(folder)


def test_given_a_publishable_pk_value_should_pass(project):
    assert _found(project({".env": "VITE_SERVICE_KEY=pk-AbCdEf0123456789xyz\n"})) == []


def test_given_installed_or_built_files_should_not_be_read(project):
    files = {f"{folder}/x.js": "import.meta.env.VITE_API_SECRET" for folder in ("node_modules/lib", "dist", ".agents")}

    assert _found(project(files)) == []


def test_given_one_variable_used_twice_in_a_file_should_fire_once(project):
    text = "a = import.meta.env.VITE_API_SECRET\nb = import.meta.env.VITE_API_SECRET\n"

    assert _found(project({"src/a.tsx": text})) == [("SEC-02", "src/a.tsx:1")]


def test_given_a_deployed_item_should_skip_the_secret_rules(tmp_path):
    folder = tmp_path / "app.AppBackend"
    folder.mkdir()
    (folder / "rayfin.yml").write_text(CONFIG, encoding="utf-8")

    assert {s for rule in ("SEC-01", "SEC-02") for s, _m in _status(folder, rule)} == {"skip"}


def test_given_a_file_that_cannot_be_read_should_leave_it_out_not_crash(tmp_path):
    """A broken symbolic link, or a file deleted while the run walks the folder, has no size to read."""
    assert file_size(tmp_path / "gone.env") is None
    (tmp_path / "here.env").write_text("x", encoding="utf-8")
    assert file_size(tmp_path / "here.env") == 1

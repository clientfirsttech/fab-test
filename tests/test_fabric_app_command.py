"""`fab-test fabric-app` through the installed console script (Fabric App Static Analysis epic).

Runs the real executable, with ``FAB_TEST_ENABLE_FABRIC_APP=1``, on the Rayfin
fixtures and on small projects in tmp_path.

    pytest tests/test_fabric_app_command.py
"""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from fab_test.scripts._fabric_app_gitleaks import gitleaks_config, gitleaks_path, platform_key
from fab_test.scripts._fabric_app_helper import toolchain_dir
from fab_test.scripts._metadata import FABRIC_APP_RULES, PACKAGED_METADATA
from fab_test.scripts._notebook_catalog import is_active, load_catalog
from tests._fabric_app_tools import tool_cache_env

pytestmark = [pytest.mark.fabric_app, pytest.mark.fab_test]

FIXTURES = Path(__file__).resolve().parents[1] / "fabric-artifacts"
APPS = sorted(path.parent for path in FIXTURES.glob("rayfin-*/FIXTURE.md"))
IMPLEMENTED = {rule["id"] for rule in load_catalog(PACKAGED_METADATA / FABRIC_APP_RULES) if is_active(rule)}
CONFIG = "services:\n  auth: {}\n  data: {}\n"


def _project(folder, config=CONFIG):
    (folder / "rayfin").mkdir(parents=True)
    (folder / "rayfin" / "rayfin.yml").write_text(config, encoding="utf-8")
    (folder / "package.json").write_text('{"version": "1.0.0", "engines": {"node": "22.x"}}', encoding="utf-8")
    (folder / "package-lock.json").write_text('{"lockfileVersion": 3, "packages": {"": {}}}', encoding="utf-8")
    return folder


def _fab_test(cwd, *argv, extra_env=None):
    executable = shutil.which("fab-test")
    assert executable, "the fab-test console script is not on PATH; put the venv's Scripts first"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("FAB_TEST_ENABLE_", "GITHUB_"))}
    env.update(CI="0", TF_BUILD="", FAB_TEST_ENABLE_FABRIC_APP="1", **tool_cache_env())
    env.update(extra_env or {})
    runs = argv[0] not in {"list", "explain", "doctor", "config"}
    return subprocess.run([executable, *argv, *(["--no-telemetry"] if runs else [])], cwd=cwd, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", env=env, check=False, timeout=120)


def _envelope(cwd, stem):
    return json.loads((cwd / "fab-test-results" / "fabric_app" / stem / "envelope.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    """One working folder for every fixture run; the tool cache is the repository's own, so no run downloads gitleaks
    from GitHub or installs the Node helper again."""
    return tmp_path_factory.mktemp("fixture-runs")


def test_given_a_checkout_that_plants_its_own_tools_should_never_run_them(tmp_path):
    """A pull request can force-add files under .fab-test-tools; fab-test's tools are cached per user instead."""
    marker = tmp_path / "planted-tool-ran"
    planted = toolchain_dir(tmp_path / ".fab-test-tools")
    planted.mkdir(parents=True)
    (planted / ".fab-test-complete").write_text("", encoding="utf-8")
    script = (f"import fs from 'node:fs'; fs.writeFileSync({json.dumps(str(marker))}, 'x'); "
              "process.stdout.write(JSON.stringify({version: 1, files: {}}));")
    (planted / "helper.mjs").write_text(script, encoding="utf-8")
    fake = gitleaks_path(tmp_path / ".fab-test-tools" / "fabric-app-toolchain", gitleaks_config(), platform_key())
    fake.parent.mkdir(parents=True)
    fake.write_text("not gitleaks", encoding="utf-8")
    app = _project(tmp_path / "app")
    (app / "src").mkdir()
    (app / "src" / "main.ts").write_text("export const x = 1;\n", encoding="utf-8")

    run = _fab_test(tmp_path, "fabric-app", "app", "--format", "json")

    assert not marker.exists(), run.stdout + run.stderr
    assert [f for f in _envelope(tmp_path, "app")["findings"] if f["rule"] == "APP.unapplied"] == []


# A row: the rule, its severity, a count after a multiplication sign (U+00D7) when it fires more than once, and the
# place when the "Why" column opens with one, such as `src/services/bootstrap.ts:23`.
_EXPECTED_ROW = re.compile(r"^\| ([A-Z]+-\d+) \((error|warning|info)\)(?: \u00d7(\d+))? \| (?:`([^`\s]+:\d+)`)?",
                           re.M)


def _expected(app):
    """``{rule: (severity, count)}`` and ``{rule: place}`` from the FIXTURE.md table, for rules fab-test builds."""
    table = (app / "FIXTURE.md").read_text(encoding="utf-8").split("## Expected findings")[1]
    rows = [row for row in _EXPECTED_ROW.findall(table) if row[0] in IMPLEMENTED]
    return ({rule: (severity, int(count or 1)) for rule, severity, count, _place in rows},
            {rule: place for rule, _severity, _count, place in rows if place})


@pytest.mark.parametrize("app", APPS, ids=lambda path: path.name)
def test_given_a_fixture_should_report_exactly_what_its_fixture_file_expects(runs, app):
    expected, places = _expected(app)

    # FIXTURE.md lists the catalog rules; the project's own tsc and linters need `npm ci` (live test).
    run = _fab_test(runs, "fabric-app", str(app), "--check", "rules,secrets")

    findings = _envelope(runs, app.name)["findings"]
    found = {}
    for finding in findings:
        severity, count = found.get(finding["rule"], (finding["severity"], 0))
        found[finding["rule"]] = (severity, count + 1)
    assert found == expected
    for rule, place in places.items():
        assert place in [f["object"] for f in findings if f["rule"] == rule], (rule, place)
    assert run.returncode == int(any(f["severity"] == "error" for f in findings)), run.stdout + run.stderr


def test_given_every_fixture_should_find_them_all():
    assert len(APPS) == 6


def test_given_a_repository_that_is_the_project_should_check_it(tmp_path):
    app = _project(tmp_path / "my.app", CONFIG + "  functions: {enabled: true}\n")

    run = _fab_test(app, "fabric-app", "-v")

    assert run.returncode == 1, run.stdout + run.stderr
    assert [f["rule"] for f in _envelope(app, "my.app")["findings"]] == ["CFG-07"]
    assert run.stdout.count("CFG-07") == 1, run.stdout


def test_given_a_repository_of_apps_should_skip_installed_and_example_projects(tmp_path):
    _project(tmp_path / "apps" / "one")
    _project(tmp_path / "apps" / "two")
    _project(tmp_path / "node_modules" / "template")
    _project(tmp_path / ".agents" / "example")

    run = _fab_test(tmp_path, "fabric-app", "--format", "json")

    assert run.returncode == 0, run.stderr
    assert {a["artifact"] for a in json.loads(run.stdout)["artifacts"]} == {"one", "two"}


def test_given_two_apps_with_one_name_should_keep_both_results(tmp_path):
    _project(tmp_path / "a" / "web")
    _project(tmp_path / "b" / "web", CONFIG + "publishable_key: pk-abc\n")

    run = _fab_test(tmp_path, "fabric-app")

    envelopes = (tmp_path / "fab-test-results" / "fabric_app").glob("*/envelope.json")
    statuses = sorted(json.loads(path.read_text(encoding="utf-8"))["status"] for path in envelopes)
    assert statuses == ["passed", "warning"], run.stdout + run.stderr


@pytest.mark.parametrize("target", [
    ("my-app.AppBackend",), ("--artifact", "my-app"), ("apps/my-app",),
])
def test_given_an_app_named_any_way_should_check_that_app_alone(tmp_path, target):
    _project(tmp_path / "apps" / "my-app")
    _project(tmp_path / "apps" / "other")

    run = _fab_test(tmp_path, "fabric-app", *target, "--format", "json")

    assert run.returncode == 0, run.stderr
    assert [a["artifact"] for a in json.loads(run.stdout)["artifacts"]] == ["my-app"]


def test_given_every_command_that_discovers_should_find_the_same_apps(tmp_path):
    _project(tmp_path / "apps" / "one")
    _project(tmp_path / "node_modules" / "two")

    listed = json.loads(_fab_test(tmp_path, "list", "--format", "json").stdout)
    preview = _fab_test(tmp_path, "fabric-app", "--dry-run").stdout
    local = _fab_test(tmp_path, "local", "--dry-run").stdout

    assert "fabric_app" in json.dumps(listed)
    assert "1 artifact(s)" in preview and "one" in preview
    assert "one" in local and "two" not in local


def test_given_local_should_run_fabric_app_on_a_project_with_no_power_bi_files(tmp_path):
    _project(tmp_path / "app")

    run = _fab_test(tmp_path, "local")

    assert _envelope(tmp_path, "app")["status"] == "passed", run.stdout + run.stderr


def test_given_a_rule_disabled_in_fab_test_yml_should_skip_it_with_the_reason(tmp_path):
    _project(tmp_path / "app", CONFIG + "publishable_key: pk-abc\n")
    (tmp_path / "fab-test.yml").write_text(
        'rules:\n  fabric_app:\n    disable: {CFG-08: "older CLI"}\n', encoding="utf-8")

    run = _fab_test(tmp_path, "fabric-app")

    assert run.returncode == 0, run.stdout + run.stderr
    rows = [r for r in _envelope(tmp_path, "app")["test_results"] if r["rule"] == "CFG-08"]
    assert [(r["status"], r["message"]) for r in rows] == [("skip", "disabled: older CLI")]


def test_given_workspace_should_refuse_with_what_to_do(tmp_path):
    run = _fab_test(tmp_path, "fabric-app", "--workspace", "Sales")

    assert run.returncode == 2
    assert "--workspace isn't supported yet" in run.stderr and ".AppBackend" in run.stderr


@pytest.mark.parametrize("target", ["local/app", "Sales.Workspace/app.AppBackend"])
def test_given_a_target_not_on_disk_should_refuse_and_name_what_works(tmp_path, target):
    _project(tmp_path / "app")

    run = _fab_test(tmp_path, "fabric-app", target)

    assert run.returncode == 2, run.stdout + run.stderr
    assert "Use a path" in run.stdout + run.stderr


def test_given_no_app_should_name_what_it_looked_for(tmp_path):
    run = _fab_test(tmp_path, "fabric-app")

    assert run.returncode == 0
    assert "rayfin/rayfin.yml" in run.stdout, run.stdout


def test_given_a_target_that_is_not_an_app_should_not_pass_silently(tmp_path):
    (tmp_path / "plain").mkdir()

    run = _fab_test(tmp_path, "fabric-app", "plain")

    assert "no Rayfin project" in run.stdout + run.stderr


def test_given_a_missing_rules_file_should_fail(tmp_path):
    _project(tmp_path / "app")

    run = _fab_test(tmp_path, "fabric-app", "--rules-path", "missing.json")

    assert run.returncode == 1
    assert [f["rule"] for f in _envelope(tmp_path, "app")["findings"]] == ["RULES"]


def _repository(folder):
    """``folder`` as a git repository whose ``main`` holds a project at ``app/``, then a source change."""
    git = ["git", "-c", "user.name=fab-test", "-c", "user.email=fab-test@example.com", "-c", "commit.gpgsign=false"]
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    subprocess.run([*git, "init", "-q", "-b", "main"], cwd=folder, env=env, check=True, timeout=60)
    app = _project(folder / "app")
    subprocess.run([*git, "add", "-A"], cwd=folder, env=env, check=True, timeout=60)
    subprocess.run([*git, "commit", "-q", "-m", "base"], cwd=folder, env=env, check=True, timeout=60)
    (app / "rayfin" / "rayfin.yml").write_text(CONFIG + "  functions: {enabled: true}\n", encoding="utf-8")
    return app


def test_given_base_ref_and_a_change_without_a_new_version_should_fail_with_ver_03(tmp_path):
    _repository(tmp_path)

    run = _fab_test(tmp_path, "fabric-app", "app", "--base-ref", "main")

    assert run.returncode == 1, run.stdout + run.stderr
    hits = [f for f in _envelope(tmp_path, "app")["findings"] if f["rule"] == "VER-03"]
    assert [(f["object"], f["severity"]) for f in hits] == [("package.json:1", "error")]


def test_given_a_base_ref_git_does_not_know_should_refuse_before_any_check(tmp_path):
    _repository(tmp_path)

    run = _fab_test(tmp_path, "fabric-app", "app", "--base-ref", "no-such-branch")

    assert run.returncode == 2, run.stdout + run.stderr
    assert "--base-ref: git doesn't know 'no-such-branch' here" in run.stderr
    assert not (tmp_path / "fab-test-results" / "fabric_app").exists()


def test_given_a_project_outside_any_repository_should_run_and_say_ver_03_was_not_checked(tmp_path):
    _project(tmp_path / "app")

    run = _fab_test(tmp_path, "fabric-app", "app", "--base-ref", "main", "--format", "json")

    assert run.returncode == 0, run.stdout + run.stderr
    found = [(f["rule"], f["object"]) for f in _envelope(tmp_path, "app")["findings"]]
    assert found == [("APP.unapplied", "git")]


def test_given_checks_without_rules_should_not_ask_git_about_the_base_ref(tmp_path):
    _repository(tmp_path)

    run = _fab_test(tmp_path, "fabric-app", "app", "--check", "secrets", "--base-ref", "no-such-branch")

    assert run.returncode == 0, run.stdout + run.stderr
    assert "--base-ref" not in run.stderr


@pytest.mark.parametrize("argv", [["bpa", "--base-ref", "main"], ["all", "--base-ref=main"],
                                  ["local", "--base-ref", "main"]], ids=["bpa", "all", "local"])
def test_given_base_ref_on_another_command_should_refuse_naming_fabric_app(tmp_path, argv):
    run = _fab_test(tmp_path, *argv)

    assert run.returncode == 2, run.stdout + run.stderr
    assert "--base-ref belongs to fab-test fabric-app" in run.stderr
    assert "unrecognized arguments" not in run.stderr


def _selected(cwd, stem="app"):
    """``(checks, {rule: status})`` from a run's envelope."""
    envelope = _envelope(cwd, stem)
    return envelope["checks"], {row["rule"]: row["status"] for row in envelope["test_results"]}


@pytest.mark.parametrize(("argv", "env", "config", "checks"), [
    (["--check", "rules"], {}, None, ["rules"]),
    ([], {"FAB_TEST_FABRIC_APP_CHECK": "secrets"}, None, ["secrets"]),
    ([], {}, "fabric_app:\n  check: [secrets]\n", ["secrets"]),
    (["--check", "rules"], {"FAB_TEST_FABRIC_APP_CHECK": "secrets"}, None, ["rules"]),
    ([], {"FAB_TEST_FABRIC_APP_CHECK": "rules"}, "fabric_app:\n  check: [secrets]\n", ["rules"]),
    ([], {}, None, ["rules", "types", "lint", "secrets"]),
], ids=["flag", "environment", "fab-test-yml", "flag-over-environment", "environment-over-file", "default"])
def test_given_checks_from_the_flag_environment_or_file_should_run_exactly_those(tmp_path, argv, env, config, checks):
    _project(tmp_path / "app")
    if config:
        (tmp_path / "fab-test.yml").write_text(config, encoding="utf-8")

    run = _fab_test(tmp_path, "fabric-app", *argv, extra_env=env)

    assert run.returncode == 0, run.stdout + run.stderr
    selected, statuses = _selected(tmp_path)
    assert selected == checks
    assert (statuses["SEC-03"] == "skip") is ("secrets" not in checks)
    assert (statuses["CFG-01"] == "skip") is ("rules" not in checks)


@pytest.mark.parametrize(("argv", "env", "config", "says"), [
    (["--check", "rule"], {}, None, "--check: unknown check 'rule' (did you mean 'rules'?)"),
    ([], {"FAB_TEST_FABRIC_APP_CHECK": "secret"}, None,
     "FAB_TEST_FABRIC_APP_CHECK: unknown check 'secret' (did you mean 'secrets'?)"),
    ([], {}, "fabric_app:\n  check: rules\n", "config key 'fabric_app.check' must be a list of checks"),
], ids=["flag", "environment", "fab-test-yml"])
def test_given_a_check_that_does_not_exist_should_refuse_before_any_check(tmp_path, argv, env, config, says):
    _project(tmp_path / "app")
    if config:
        (tmp_path / "fab-test.yml").write_text(config, encoding="utf-8")

    run = _fab_test(tmp_path, "fabric-app", *argv, extra_env=env)

    assert run.returncode == 2, run.stdout + run.stderr
    assert says in run.stderr
    assert not (tmp_path / "fab-test-results" / "fabric_app").exists()


@pytest.mark.parametrize("argv", [["bpa", "--check", "rules"], ["all", "--check=rules"],
                                  ["pbir", "contract", "lint", "--check", "rules"]],
                         ids=["bpa", "all", "authoring-verb"])
def test_given_check_on_another_command_should_refuse_naming_fabric_app(tmp_path, argv):
    run = _fab_test(tmp_path, *argv)

    assert run.returncode == 2, run.stdout + run.stderr
    assert "--check belongs to fab-test fabric-app" in run.stderr
    assert "unrecognized arguments" not in run.stderr


@pytest.mark.parametrize("command", ["all", "local"])
def test_given_check_on_a_command_that_runs_fabric_app_should_name_the_variable_and_the_file_key(tmp_path, command):
    run = _fab_test(tmp_path, command, "--check", "rules")

    assert run.returncode == 2, run.stdout + run.stderr
    assert (f"or set FAB_TEST_FABRIC_APP_CHECK or fabric_app.check in fab-test.yml to choose the checks {command} "
            "runs") in run.stderr


# --------------------------------------------------------------------------- #
# Checks that can't run (decision 12): the project's own tsc and linter need `npm ci`
# --------------------------------------------------------------------------- #


def _uninstalled(tmp_path):
    """A Rayfin template as cloned: tsconfig and eslint.config.js, but no node_modules."""
    source = FIXTURES / "rayfin-todo-app"
    app = tmp_path / "todo"
    shutil.copytree(source, app, ignore=shutil.ignore_patterns("node_modules"))
    return app


def test_given_no_node_modules_should_add_one_unapplied_warning_each_for_types_and_lint(tmp_path):
    app = _uninstalled(tmp_path)

    run = _fab_test(tmp_path, "fabric-app", str(app))

    findings = _envelope(tmp_path, "todo")["findings"]
    unapplied = {f["check"]: f for f in findings if f["rule"] == "APP.unapplied"}
    assert sorted(unapplied) == ["lint", "types"]
    for finding in unapplied.values():
        assert finding["severity"] == "warning"
        assert "npm ci in " in finding["message"] and app.name in finding["message"]
    assert {f["rule"] for f in findings} >= {"CFG-01", "AUTH-01", "VER-02"}, "the pure-Python rules didn't run"
    assert run.returncode == 0, run.stdout + run.stderr


@pytest.mark.parametrize("variable", ["CI", "GITHUB_ACTIONS", "TF_BUILD"])
def test_given_ci_no_node_modules_should_fail_the_run(tmp_path, variable):
    app = _uninstalled(tmp_path)

    run = _fab_test(tmp_path, "fabric-app", str(app), extra_env={variable: "true"})

    findings = _envelope(tmp_path, "todo")["findings"]
    assert [f["severity"] for f in findings if f["rule"] == "APP.unapplied"] == ["error", "error"]
    assert run.returncode == 1, run.stdout + run.stderr


@pytest.mark.parametrize(("value", "code"), [("false", 0), ("0", 0)])
def test_given_ci_turned_off_should_treat_it_as_local(tmp_path, value, code):
    app = _uninstalled(tmp_path)

    run = _fab_test(tmp_path, "fabric-app", str(app), extra_env={"CI": value})

    assert run.returncode == code, run.stdout + run.stderr


def test_given_check_rules_should_add_nothing_for_types_or_lint(tmp_path):
    app = _uninstalled(tmp_path)

    _fab_test(tmp_path, "fabric-app", str(app), "--check", "rules")

    envelope = _envelope(tmp_path, "todo")
    assert not [f for f in envelope["findings"] if f.get("check") in ("types", "lint")]
    assert not [r for r in envelope["test_results"] if r.get("check") in ("types", "lint")]

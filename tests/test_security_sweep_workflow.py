"""Policy tests for .github/workflows/security-sweep.yml (Security Sweep epic).

The sweep runs unwatched, daily, with a token that can push and open PRs, so
the properties that keep it safe are pinned here: it audits dev (a schedule
runs from main's copy), a pull request runs it dry with no token, the default
token only reads, nothing it writes is duplicated, and a missing App fails
loudly. The live proof is that dry run on the PR that changes the sweep, and
the scheduled run (epic, Live Proof); tools/security_sweep.py's logic is in
tests/test_security_sweep.py.
"""

from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.fab_test

_ROOT = Path(__file__).resolve().parent.parent
_WORKFLOW = _ROOT / ".github" / "workflows" / "security-sweep.yml"
_WRITES = ("git push", "gh pr create", "gh pr edit", "gh pr comment", "gh pr merge", "gh issue", "gh label")


def _workflow() -> dict:
    return yaml.safe_load(_WORKFLOW.read_text(encoding="utf-8"))


def _triggers() -> dict:
    data = _workflow()
    return data.get("on", data.get(True))


def _steps(job: str) -> list[dict]:
    return _workflow()["jobs"][job]["steps"]


def _step(job: str, name: str) -> dict:
    found = [s for s in _steps(job) if s.get("name") == name]
    assert len(found) == 1, f"{job} has no single step named {name!r}"
    return found[0]


def test_given_the_schedule_should_run_daily_and_by_hand():
    triggers = _triggers()

    assert triggers["schedule"] == [{"cron": "0 5 * * *"}]
    assert "workflow_dispatch" in triggers


def test_given_a_scheduled_run_should_check_out_dev_not_the_default_branch():
    checkout = next(s for s in _steps("sweep") if str(s.get("uses", "")).startswith("actions/checkout"))

    pr_head = "github.event.pull_request.head.sha"
    assert checkout["with"]["ref"] == f"${{{{ github.event_name == 'pull_request' && {pr_head} || 'dev' }}}}"


def test_given_a_pull_request_should_run_only_when_the_sweep_changes():
    assert _triggers()["pull_request"] == {"paths": [".github/workflows/security-sweep.yml", "tools/security_sweep.py",
                                                     "tools/security_release.py"]}


@pytest.mark.parametrize("job", ["sweep", "promote"])
def test_given_a_pull_request_should_never_write_or_need_the_app(job):
    data = _workflow()["jobs"][job]
    job_skips_prs = data.get("if") == "github.event_name != 'pull_request'"
    risky = [s for s in data["steps"]
             if any(w in str(s.get("run", "")) for w in _WRITES) or "create-github-app-token" in str(s.get("uses", ""))
             or "SECURITY_BOT" in str(s.get("env", ""))]

    assert risky, f"{job} has no write step: the filter is out of date"
    for step in risky:
        assert job_skips_prs or step.get("if") == "github.event_name != 'pull_request'", step.get("name")


def test_given_the_default_token_should_only_read():
    assert _workflow()["permissions"] == {"contents": "read"}


@pytest.mark.parametrize("job", ["sweep", "promote"])
def test_given_no_app_should_fail_naming_the_variable_and_secret(job):
    run = _step(job, "Check the GitHub App is configured")["run"]

    assert "exit 1" in run
    assert ("the Actions variable SECURITY_BOT_APP_ID and the secret SECURITY_BOT_PRIVATE_KEY "
            "(docs/SECURITY-SWEEP.md)") in run


@pytest.mark.parametrize(("job", "step", "lookup", "create"), [
    ("sweep", "Open or update the fix PR into dev", "gh pr list --head security/sweep --base dev", "gh pr create"),
    ("sweep", "Open, update or close the issue", "gh issue list --label security", "gh issue create"),
    ("promote", "Open or comment on the dev -> main PR", "gh pr list --base main --head dev", "gh pr create"),
])
def test_given_an_open_pr_or_issue_should_look_it_up_before_creating_one(job, step, lookup, create):
    run = _step(job, step)["run"]

    assert lookup in run
    assert run.index(lookup) < run.index(create)


def test_given_a_fix_should_reach_dev_on_one_force_pushed_branch():
    run = _step("sweep", "Open or update the fix PR into dev")["run"]

    assert "git switch -C security/sweep" in run
    assert "HEAD:refs/heads/security/sweep" in run
    assert "--base dev" in run and "--base main" not in run


def test_given_devs_rules_should_enable_auto_merge_only_through_the_tool():
    run = _step("sweep", "Open or update the fix PR into dev")["run"]

    gate = 'if [ "$(python tools/security_sweep.py auto-merge "$RUNNER_TEMP/rules.json")" = true ]; then'
    assert gate in run
    assert run.index(gate) < run.index("gh pr merge")


def test_given_the_promote_job_should_find_only_the_sweeps_own_commits():
    run = _step("promote", "Open or comment on the dev -> main PR")["run"]

    # The pattern must match the title tools/security_sweep.py writes, singular or plural.
    assert "grep -E '^- fix\\(deps\\): patch [0-9]+ known vulnerabilit'" in run


def test_given_a_uv_lock_change_on_dev_should_run_promote_but_not_the_sweep():
    assert _triggers()["push"] == {"branches": ["dev"], "paths": ["uv.lock"]}
    assert _workflow()["jobs"]["sweep"]["if"] == "github.event_name != 'push'"


def test_given_a_lock_that_fixed_nothing_should_open_no_pr_whatever_uv_lock_did():
    run = _step("sweep", "Open or update the fix PR into dev")["run"]

    # a changed uv.lock with nothing fixed has no title, and `git commit -m ""` fails
    assert "git diff --quiet -- uv.lock" not in run
    assert run.index('if [ "$FIXED" = 0 ]; then') < run.index("git commit")


def test_given_the_same_fix_as_yesterday_should_not_push_again():
    run = _step("sweep", "Open or update the fix PR into dev")["run"]

    skip = "if git fetch -q origin security/sweep && git diff --quiet FETCH_HEAD HEAD; then"
    assert skip in run
    assert run.index(skip) < run.index("git push --force")


def test_given_one_fix_fails_to_lock_should_keep_the_ones_that_locked():
    run = _step("sweep", "Lock the smallest fix")["run"]

    # restoring HEAD's uv.lock would throw away the fixes that locked before it
    assert "git checkout -- uv.lock" not in run
    assert 'if uv lock "$arg"; then cp uv.lock "$RUNNER_TEMP/uv.lock.ok"' in " ".join(run.split())


@pytest.mark.parametrize("job", ["sweep", "promote"])
def test_given_a_checkout_should_leave_no_token_for_a_package_build_to_use(job):
    checkout = next(s for s in _steps(job) if str(s.get("uses", "")).startswith("actions/checkout"))

    assert checkout["with"].get("persist-credentials") is False
    assert "token" not in checkout["with"]


@pytest.mark.parametrize("step", ["Audit dev's uv.lock", "Lock the smallest fix"])
def test_given_pip_audit_fails_for_any_reason_but_findings_should_fail_the_step(step):
    run = _step("sweep", step)["run"]

    assert "|| true" not in run
    assert "|| [ $? -eq 1 ]" in run


def test_given_a_new_dev_to_main_pr_should_carry_the_marker_the_next_run_looks_for():
    run = _step("promote", "Open or comment on the dev -> main PR")["run"]

    assert '--body "$(printf \'%s\\n\\n%s\' "$body" "$marker")" --label security' in run
    assert "--json body,comments --jq '.body, .comments[].body'" in run


# --- Security Release Automation epic --------------------------------------

_RELEASE_WORKFLOW = _ROOT / ".github" / "workflows" / "security-release.yml"


def test_given_a_fix_should_decide_the_release_only_from_what_a_pypi_install_pulls_in():
    step = _step("sweep", "Decide the release")
    run = " ".join(step["run"].split())

    assert step["if"] == "steps.lock.outputs.fixed != '0'"
    # dev is an extra here, so the base export takes no extras and each other extra is exported alone
    assert 'for extra in $(python tools/security_release.py extras pyproject.toml); do' in run
    assert "--all-extras" not in run
    assert "python tools/security_release.py release" in run


@pytest.mark.parametrize(("workflow", "job", "step"), [
    (_WORKFLOW, "sweep", "Decide the release"),
    (_WORKFLOW, "promote", "Open or comment on the dev -> main PR"),
    (_RELEASE_WORKFLOW, "release", "Decide whether main's version publishes itself"),
])
def test_given_pypi_is_unreachable_should_fail_the_step_rather_than_decide_without_it(workflow, job, step):
    steps = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"][job]["steps"]
    run = next(s for s in steps if s.get("name") == step)["run"]
    # GitHub's default bash has no pipefail: piped, a failed curl would hand jq nothing and the step would go on
    fetch = 'curl -fsS "https://pypi.org/pypi/$dist/json" -o "$RUNNER_TEMP/pypi.json"'
    assert run.count("pypi.org") == 1
    assert fetch in run
    assert f"{fetch} ||" not in run


def test_given_a_raised_floor_should_relock_without_moving_a_pin():
    run = _step("sweep", "Decide the release")["run"]

    assert "if ! git diff --quiet -- pyproject.toml; then uv lock; fi" in run
    assert "--upgrade" not in run


def test_given_a_release_should_commit_the_floor_and_the_version_with_the_lock():
    run = _step("sweep", "Open or update the fix PR into dev")["run"]

    assert 'git commit -q -m "$title" -- uv.lock pyproject.toml src/fab_test/__init__.py' in run


def test_given_the_dev_to_main_pr_should_say_whether_merging_publishes():
    run = _step("promote", "Open or comment on the dev -> main PR")["run"]

    assert "python tools/security_release.py publish-check" in run
    assert run.index("publish-check") < run.index("gh pr create")


def _release_workflow() -> dict:
    return yaml.safe_load(_RELEASE_WORKFLOW.read_text(encoding="utf-8"))


def test_given_a_version_change_on_main_should_check_for_a_security_release():
    data = _release_workflow()

    assert data.get("on", data.get(True))["push"] == {"branches": ["main"], "paths": ["src/fab_test/__init__.py"]}
    assert data["permissions"] == {"contents": "read", "actions": "write"}


def test_given_the_release_check_should_publish_only_through_publish_yml_after_the_verdict():
    steps = _release_workflow()["jobs"]["release"]["steps"]
    publish = next(s for s in steps if s.get("name") == "Publish through publish.yml")

    assert publish["if"] == "steps.check.outputs.publish == 'true'"
    assert publish["run"].strip() == 'gh workflow run publish.yml --ref main -f version="$VERSION"'
    # A local tag goes nowhere without a push, and an App token would be the only way a push starts publish.yml.
    assert all(w not in str(steps) for w in ("git push", "SECURITY_BOT"))

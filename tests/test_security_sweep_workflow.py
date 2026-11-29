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
    assert _triggers()["pull_request"] == {"paths": [".github/workflows/security-sweep.yml", "tools/security_sweep.py"]}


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
    assert "git push --force origin security/sweep" in run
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

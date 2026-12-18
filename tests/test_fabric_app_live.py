"""Live fabric-app: the real Node helper and gitleaks on every Rayfin fixture, compared with a recording.

Runs the installed CLI on ``fabric-artifacts/`` with the analyzer's flag on, downloading gitleaks and
installing the helper as a first run does, and checks:

- every ``rayfin-*`` fixture is analyzed, with every default check applied (no ``APP.unapplied``: a tool
  that couldn't run is a failure here, not a warning);
- every project's findings (rule, severity, object) and Rayfin version match
  tests/fixtures/analyzers-live/fabric_app.json. The fixtures carry defects on purpose, so a rule that
  stops seeing one fails here;
- ``--workspace`` is still refused, and ``all --workspace`` with fabric-app opted in reports one
  ``APP.unapplied`` for the workspace (an error under CI) while every other analyzer still runs. Service mode
  is its own epic (tasks/fabric-app-service-mode-epic.md); when it ships these fail, and should become the
  local/service agreement test_analyzers_live.py has.

Opt-in like the other live tests: skips unless FAB_TEST_LIVE_WORKSPACE is set (`.github/workflows/live-ci.yml`
sets it). To re-record after an intended change, run with FAB_TEST_LIVE_RECORD=1 and review the fixture diff.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from fab_test.scripts._ci import under_ci
from fab_test.scripts._metadata import ANALYZERS, PACKAGED_METADATA

from .test_analyzers_live import _differences, _tail
from .test_playwright_generation_parity_live import _credentials_present

pytestmark = [pytest.mark.integration, pytest.mark.analyzers]

_ROOT = Path(__file__).resolve().parent.parent
_WORKSPACE = os.environ.get("FAB_TEST_LIVE_WORKSPACE", "")
_RECORD = os.environ.get("FAB_TEST_LIVE_RECORD") == "1"
_FIXTURE = Path(__file__).parent / "fixtures" / "analyzers-live" / "fabric_app.json"
_ENV = {**os.environ, "FAB_TEST_ENABLE_FABRIC_APP": "1"}  # off by default until the epic releases
_DEFAULT_CHECKS = ["rules", "secrets"]

pytestmark.append(pytest.mark.skipif(
    not (_WORKSPACE and _credentials_present()),
    reason="opt-in: set FAB_TEST_LIVE_WORKSPACE and a service principal (FABRIC_TENANT_ID, FABRIC_CLIENT_ID, "
           "FABRIC_CLIENT_SECRET, or .fab-test/.env)",
))


def _fab_test(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "fab_test.scripts.fab_test", "fabric-app", *args], cwd=_ROOT,
                          env=_ENV, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          check=False)


@pytest.fixture(scope="module")
def local_run():
    """One run over fabric-artifacts/: {project: {status, rayfin_version, checks, findings}}."""
    output = Path(tempfile.mkdtemp(prefix="ft-app-"))
    try:
        proc = _fab_test("--artifact-dir", "fabric-artifacts", "-q", "--output-dir", str(output))
        assert proc.returncode in (0, 1), f"not findings but a failure\n{_tail(proc)}"
        items = {}
        for path in sorted((output / "fabric_app").glob("*/envelope.json")):
            envelope = json.loads(path.read_text(encoding="utf-8-sig"))
            items[path.parent.name] = {
                "status": envelope["status"],
                "rayfin_version": envelope.get("rayfin_version"),
                "checks": envelope.get("checks"),
                "findings": sorted([f.get("rule"), f.get("severity"), str(f.get("object"))]
                                   for f in envelope.get("findings") or []),
            }
        assert items, f"no envelopes\n{_tail(proc)}"
        yield items
    finally:
        shutil.rmtree(output, ignore_errors=True)


def test_every_rayfin_fixture_is_analyzed_with_every_check_applied(local_run):
    fixtures = {path.name for path in (_ROOT / "fabric-artifacts").glob("rayfin-*") if path.is_dir()}
    assert fixtures, "no rayfin-* fixtures under fabric-artifacts/"
    assert fixtures <= set(local_run), f"fixtures not analyzed: {sorted(fixtures - set(local_run))}"
    for name, item in local_run.items():
        assert item["checks"] == _DEFAULT_CHECKS, f"{name}: ran {item['checks']}"
        unapplied = [f for f in item["findings"] if f[0] == "APP.unapplied"]
        assert not unapplied, f"{name}: a check couldn't run on this runner: {unapplied}"


def test_findings_match_the_recording(local_run):
    actual = {name: {key: item[key] for key in ("status", "rayfin_version", "findings")}
              for name, item in local_run.items()}
    if _RECORD:
        _FIXTURE.parent.mkdir(parents=True, exist_ok=True)
        _FIXTURE.write_text(json.dumps({"local": actual}, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        pytest.skip(f"recorded {_FIXTURE.name}")
    recorded = json.loads(_FIXTURE.read_text(encoding="utf-8"))["local"]
    problems = _differences(recorded, actual)
    problems += [f"  {name}: recorded Rayfin {recorded[name]['rayfin_version']}, got {item['rayfin_version']}"
                 for name, item in actual.items()
                 if name in recorded and recorded[name]["rayfin_version"] != item["rayfin_version"]]
    assert not problems, "fabric-app: findings differ from the recording\n" + "\n".join(problems)


def test_workspace_is_refused_until_service_mode_ships():
    proc = _fab_test("--workspace", _WORKSPACE, "--dry-run")
    assert proc.returncode == 2, _tail(proc)
    assert "--workspace isn't supported yet" in proc.stderr, _tail(proc)


def _all_workspace(project: Path, analyzers: list[str], *args: str) -> subprocess.CompletedProcess:
    """`all --workspace` from a project whose analyzers.json override puts ``analyzers`` in `all`."""
    metadata = project / ".fab-test" / "metadata"
    metadata.mkdir(parents=True)
    config = json.loads((PACKAGED_METADATA / ANALYZERS).read_text(encoding="utf-8"))
    config["fab_test_all"] = analyzers
    (metadata / ANALYZERS).write_text(json.dumps(config), encoding="utf-8")
    return subprocess.run([sys.executable, "-m", "fab_test.scripts.fab_test", "all", "--workspace", _WORKSPACE, *args],
                          cwd=project, env=_ENV, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          check=False)


def test_all_workspace_reports_one_unapplied_for_the_workspace(tmp_path):
    output = tmp_path / "out"
    proc = _all_workspace(tmp_path / "project", ["fabric_app"], "-q", "--output-dir", str(output))

    severity = "error" if under_ci() else "warning"
    assert proc.returncode == (1 if under_ci() else 0), _tail(proc)
    (envelope_path,) = (output / "fabric_app").glob("*/envelope.json")
    envelope = json.loads(envelope_path.read_text(encoding="utf-8-sig"))
    assert [(f["rule"], f["severity"], f["object"]) for f in envelope["findings"]] == [
        ("APP.unapplied", severity, _WORKSPACE)]


def test_all_workspace_dry_run_still_plans_every_other_analyzer(tmp_path):
    proc = _all_workspace(tmp_path / "project", ["notebook", "fabric_app"], "--dry-run")

    assert proc.returncode == 0, _tail(proc)
    assert "fab-test notebook" in proc.stdout, _tail(proc)
    assert "APP.unapplied" in proc.stdout, _tail(proc)
    assert "rayfin-" not in proc.stdout, "a local project was planned under --workspace"

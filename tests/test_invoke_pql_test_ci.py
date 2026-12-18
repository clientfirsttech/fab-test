"""CI behavior for the pql-test wrapper.

The real Fabric path is exercised by ``tests/test_pql_test_live.py``; these
tests isolate the wrapper's CI contract without requiring a tenant.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.pql_test, pytest.mark.analyzers]
_ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(sys.platform != "win32", reason="pql-test runs on Windows only")
def test_given_ci_deployed_model_runs_no_tests_should_fail(tmp_path):
    cli = shutil.which("fab-test")
    if cli is None:
        pytest.fail("installed fab-test console script is required for this test")

    fake_modules = tmp_path / "modules"
    pql_test = fake_modules / "pql_test"
    pql_test.mkdir(parents=True)
    (pql_test / "__init__.py").write_text("", encoding="utf-8")
    (pql_test / "__main__.py").write_text(
        "import json\n"
        "import sys\n"
        "from pathlib import Path\n"
        "output = Path(sys.argv[sys.argv.index('--output') + 1])\n"
        "output.write_text(json.dumps({'passed': 0, 'failed': 0, 'skipped': 0, "
        "'total': 0, 'results': []}), encoding='utf-8')\n",
        encoding="utf-8",
    )
    artifact = tmp_path / "SampleModel.SemanticModel"
    artifact.mkdir()
    output_dir = tmp_path / "results"
    empty_path = tmp_path / "empty-path"
    empty_path.mkdir()
    env = {
        **os.environ,
        "CI": "",
        "GITHUB_ACTIONS": "true",
        "TF_BUILD": "",
        "GITHUB_WORKSPACE": str(tmp_path),
        "PATH": str(empty_path),
        "PYTHONPATH": os.pathsep.join((str(fake_modules), str(_ROOT / "src"))),
        "ANALYZER_VERBOSITY": "summary",
        "PYTHONIOENCODING": "utf-8",
        "FABRIC_WORKSPACE_ID": "",
        "FABRIC_TENANT_ID": "",
        "FABRIC_CLIENT_ID": "",
        "FABRIC_CLIENT_SECRET": "",
        "FABRIC_SERVICE_PRINCIPAL_ID": "",
        "FABRIC_SERVICE_PRINCIPAL_SECRET": "",
        "PLAYWRIGHT_ENV_FILE": str(tmp_path / "missing.env"),
    }
    process = subprocess.run(
        [
            cli,
            "pql-test",
            str(artifact),
            "--workspace-id",
            "11111111-1111-1111-1111-111111111111",
            "--output-dir",
            str(output_dir),
            "--format",
            "json",
            "--no-telemetry",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )
    assert process.returncode == 1, process.stdout + process.stderr
    json.loads(process.stdout)
    envelopes = list(output_dir.rglob("envelope.json"))
    assert len(envelopes) == 1, process.stdout + process.stderr
    envelope = json.loads(envelopes[0].read_text(encoding="utf-8"))
    assert envelope["status"] == "failed"
    assert "CI requires at least one test to execute" in envelope["message"]
    assert envelope["test_summary"] == {
        "passed": 0,
        "failed": 0,
        "skipped": 0,
        "total": 0,
    }

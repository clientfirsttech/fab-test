"""Shared pytest fixtures and hooks for analyzer tests (vision §2.8)."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from fab_test.scripts._analyzer_envelope import EnvelopeIdentity, build_envelope
from fab_test.scripts._analyzer_report import AnalyzerReporter, _resolve_verbosity
from fab_test.scripts._tool_cache import TOOL_CACHE_ENV

# Under FAB_TEST_REQUIRE_TOOLS=1 (live CI) a skip fails unless the runner can't run the test.
from tests._skip_policy import pytest_make_collect_report, pytest_runtest_makereport  # noqa: F401

# Downloaded tools live in a per-user cache in a real run. The tests share the repository's own (gitignored)
# `.fab-test-tools` instead, so a CLI test reuses what an earlier run downloaded and no test downloads from GitHub
# as it runs; set FAB_TEST_TOOL_CACHE to choose another. Modules that install fake tools get a fresh cache per test
# (`_isolated_tool_cache`), so a fake executable never lands where a real one is looked for.
os.environ.setdefault(TOOL_CACHE_ENV, str(Path(__file__).resolve().parent.parent / ".fab-test-tools"))
_FAKE_TOOL_MODULES = {
    "test_bootstrap_notices", "test_doctor_severity", "test_fab_test_exit_codes", "test_fab_test_tool_bootstrap",
    "test_pbir_a11y_tool_bootstrap", "test_promptfoo_tool_bootstrap", "test_readiness", "test_tool_runtime_fallback",
}


@pytest.fixture(autouse=True)
def _isolated_tool_cache(request, tmp_path_factory, monkeypatch):
    if request.module.__name__.rsplit(".", 1)[-1] in _FAKE_TOOL_MODULES:
        monkeypatch.setenv(TOOL_CACHE_ENV, str(tmp_path_factory.mktemp("tool-cache") / "tools"))  # not made yet


# pytest markers that belong to the analyzer contract tier.
_ANALYZER_MARKERS = {"bpa", "pbir", "pql_test", "pql_lint", "rdl", "data_agent", "notebook", "fabric_app", "sqldb_test"}

# Artifact glob per marker — used by zero-artifact detection. sqldb_test has
# none until fabric-artifacts/ holds a .SQLDatabase from the example repository
# (sqldb-t-test epic, Live Test task); until then any artifact satisfies it.
_MARKER_SUFFIX = {
    "bpa": "*.SemanticModel",
    "pbir": "*.Report",
    "pql_test": "*.SemanticModel",
    "pql_lint": "*.SemanticModel",
    "rdl": "*.rdl",
    "data_agent": "*.DataAgent",
    "notebook": "*.Notebook",
    "fabric_app": "*.AppBackend",
}


# --------------------------------------------------------------------------- #
# Reporter session fixture (R2)
# --------------------------------------------------------------------------- #

_reporter: AnalyzerReporter = AnalyzerReporter()


@pytest.fixture(scope="session")
def analyzer_reporter() -> AnalyzerReporter:
    """Session-scoped reporter shared by all analyzer integration tests."""
    return _reporter


@pytest.fixture(autouse=True)
def _fabric_app_rules_without_tools(request, monkeypatch):
    """fabric-app rule tests never start Node or gitleaks: BUD-03 scores no functions and SEC-03 finds nothing unless
    a test passes its own ``measure`` or ``scan``.

    The tools' own tests (test_fabric_app_helper.py, test_fabric_app_secret_scan.py) and the CLI runs over the
    fixtures use the real ones.
    """
    if request.node.get_closest_marker("fabric_app"):
        from fab_test.scripts import _fabric_app_lint

        monkeypatch.setattr(_fabric_app_lint, "_measure_with_helper", lambda _files: {})
        monkeypatch.setattr(_fabric_app_lint, "_scan_with_gitleaks", lambda _folder: [])


# --------------------------------------------------------------------------- #
# Marker auto-tagging (existing behaviour preserved)
# --------------------------------------------------------------------------- #


def pytest_collection_modifyitems(config, items):
    """Auto-tag analyzer tests with the aggregate ``analyzers`` marker."""
    for item in items:
        if _ANALYZER_MARKERS & {mark.name for mark in item.iter_markers()}:
            item.add_marker(pytest.mark.analyzers)


# --------------------------------------------------------------------------- #
# Zero-artifact session failure (R1.1)
# --------------------------------------------------------------------------- #


def pytest_sessionfinish(session, exitstatus):
    """Print the reporter summary; fail the session if a marker found nothing."""
    markexpr: str = getattr(session.config.option, "markexpr", "") or ""

    # Print the summary table when any analyzer marker was requested.
    requested = {m for m in _ANALYZER_MARKERS if m in markexpr} | (
        _ANALYZER_MARKERS if "analyzers" in markexpr else set()
    )
    if requested and _reporter._results:
        verbose_count = getattr(session.config.option, "verbose", 0) or 0
        verbosity = _resolve_verbosity(verbose_count)
        print("\n")
        _reporter.print_summary(verbosity=verbosity)

    # Fail loudly when a specific marker was targeted but no artifacts exist.
    if not markexpr:
        return
    artifact_root = Path(__file__).resolve().parents[1] / "fabric-artifacts"
    for marker in _ANALYZER_MARKERS:
        if marker not in markexpr:
            continue
        suffix = _MARKER_SUFFIX.get(marker, "*")
        artifacts = list(artifact_root.rglob(suffix))
        if not artifacts:
            message = (
                f"\n⚠️  [analyzers] No artifacts matched '{suffix}' under {artifact_root}.\n"
                f"   Run: pytest -m {marker}  requires at least one {suffix} artifact.\n"
                f"   Add a sample artifact or set ANALYZER_ARTIFACTS to an explicit list."
            )
            print(message, file=sys.stderr)
            # Force a non-zero exit status. pytest_sessionfinish can mutate
            # session.exitstatus in supported versions; otherwise set a marker
            # attribute so a custom exit hook can fail the run.
            session.exitstatus = 1
            session.analyzer_feedback_zero_artifact_failure = marker


# --------------------------------------------------------------------------- #
# ANALYZER_ARTIFACTS include-list helper (R1.2)
# --------------------------------------------------------------------------- #


def filter_artifacts(artifacts: list, glob_suffix: str) -> list:
    """Filter artifact list to those named in ANALYZER_ARTIFACTS env var.

    If the env var is not set all artifacts are returned unchanged.
    Unknown stems that appear in the env var cause a clear error.
    """
    include_raw: str | None = os.environ.get("ANALYZER_ARTIFACTS")
    if not include_raw:
        return artifacts

    requested_stems = {s.strip() for s in include_raw.split(",") if s.strip()}
    available = {p.stem: p for p in artifacts}
    unknown = requested_stems - available.keys()
    if unknown:
        raise ValueError(
            f"ANALYZER_ARTIFACTS lists unknown artifact stems: {sorted(unknown)}.\n"
            f"Available stems: {sorted(available.keys())}"
        )
    return [available[s] for s in sorted(requested_stems) if s in available]


# --------------------------------------------------------------------------- #
# pytest_sessionfinish cannot always mutate exitstatus early enough, so we
# use a final terminal hook registered by _register_terminal_hook below.
# --------------------------------------------------------------------------- #

def _analyzer_feedback_terminal_hook(terminalreporter, exitstatus, config):
    """Terminal hook that promotes a recorded zero-artifact failure to exit 1."""
    session = getattr(terminalreporter, "_session", None)
    if session and getattr(session, "analyzer_feedback_zero_artifact_failure", None):
        return 1
    return exitstatus


@pytest.hookimpl(trylast=True)
def pytest_configure(config):
    """Register terminal summary hook for zero-artifact enforcement."""
    config.pluginmanager.register(AnalyzerFeedbackTerminalPlugin(), name="analyzer_feedback_terminal")


class AnalyzerFeedbackTerminalPlugin:
    """Plugin that enforces non-zero exit when a marker resolves zero artifacts."""

    def pytest_terminal_summary(self, terminalreporter, exitstatus, config):
        return _analyzer_feedback_terminal_hook(terminalreporter, exitstatus, config)


@pytest.fixture
def repo_root() -> Path:
    """Return the repository root directory."""
    return Path(__file__).resolve().parent.parent


@pytest.fixture
def results_root(tmp_path: Path) -> Path:
    """Per-test stand-in for the packaged results directory (fab-test-results/).

    Centralizes the literal so the next rename touches one file instead of
    every test module that builds its own output_dir.
    """
    return tmp_path / "fab-test-results"


@pytest.fixture
def sample_analyzers_metadata(tmp_path: Path) -> Path:
    """Create a sample analyzers.json metadata file for testing."""
    metadata = {
        "analyzer_registry": {
            "fake_analyzer": {
                "type": "static",
                "command": "python",
                "args": ["-c", "print('{artifact_name} {artifact_path}')"],
                "description": "A fake analyzer for unit tests",
                "exit_code_success": 0,
            },
            "failing_analyzer": {
                "type": "static",
                "command": "python",
                "args": ["-c", "import sys; sys.exit(1)"],
                "description": "An analyzer that always fails",
                "exit_code_success": 0,
            },
            "missing_analyzer": {
                "type": "static",
                "command": "definitely_not_a_real_command_12345",
                "args": [],
                "description": "Analyzer with a missing command",
                "exit_code_success": 0,
            },
        },
        "artifact_analyzers": {
            "SemanticModel": {"static": ["fake_analyzer"], "dynamic": []},
        },
    }
    metadata_path = tmp_path / "analyzers.json"
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    return metadata_path


# --------------------------------------------------------------------------- #
# Shared helpers for the fab-test CLI contract tests (test_fab_test_*.py)
# --------------------------------------------------------------------------- #
# Test Module Split epic: each of these is constructed directly in test
# bodies rather than injected as a pytest fixture, and each is used by more
# than one of the 13 split modules -- duplicating it per module would let
# the copies drift the first time one of them needed a new field. A helper
# used by only one module moves with that module instead (see the epic).


class _RunAnalyzerArgs:
    """Minimal argparse.Namespace stand-in for _run_analyzer tests."""

    def __init__(
        self,
        artifact_dir: Path,
        output_dir: Path,
        artifact: str | None = None,
        telemetry: bool | None = False,
        output_format: str = "json",
        impact_manifest: str | None = None,
        timeout: int | None = None,
        jobs: int = 1,
        dry_run: bool = False,
        configured_telemetry: bool = True,
    ):
        self.artifact_dir = str(artifact_dir)
        self.output_dir = str(output_dir)
        self.artifact = artifact
        self.dry_run = dry_run
        self.verbose = 0
        self.telemetry = telemetry
        self.output_format = output_format
        self.environment = ""
        self.workspace_id = ""
        self.impact_manifest = impact_manifest
        self.timeout = timeout
        self.jobs = jobs
        # A destination, so telemetry tests that opt in reach the send path.
        # Since Eventhouse Shipping §2 there is no enablement without one --
        # and, conversely, a configured destination is itself the enablement,
        # so a test about telemetry being *off* must pass configured=False.
        self.file_config = (
            {
                "telemetry": {
                    "eventhouse": {
                        "uri": "https://trd-abc123.z9.kusto.fabric.microsoft.com",
                        "database": "fabric_ops",
                    }
                }
            }
            if configured_telemetry
            else {}
        )


class _TimeoutArgs:
    """Minimal argparse.Namespace stand-in for _resolve_timeout tests."""

    def __init__(self, timeout=None):
        self.timeout = timeout


@pytest.fixture(autouse=True)
def _reset_results_stems():
    """Discovery records which stems collide in a process-global map; start every test clean."""
    from fab_test.scripts._results_stem import _SUFFIXED

    _SUFFIXED.clear()


@pytest.fixture(autouse=True)
def _no_real_az(monkeypatch):
    """No test runs the real `az`: with no service principal set, Data Agent auth falls back to az login,
    which on a developer's machine would quietly succeed. A test that wants az patches AzureCliCredential."""
    from fab_test.scripts import _credentials

    def refuse():
        raise _credentials.AzureCliSignInError("tests never run the real az; patch AzureCliCredential")

    monkeypatch.setattr(_credentials, "_cli_credential", refuse)


@pytest.fixture
def pql_test_platform_supported(monkeypatch):
    """Lift pql-test's Windows-only gate so a test of what comes after it (workspace, credentials,
    Desktop) gets the same answer on a Linux runner. The gate itself: `test_pql_test_platform.py`."""
    from fab_test.scripts import _readiness

    monkeypatch.setattr(_readiness, "_pql_test_platform_issue", lambda name: None)


@pytest.fixture(autouse=True)
def _default_verbosity(monkeypatch):
    """Start every test at the default verbosity. An analyzer's main() run in-process with -v or -q sets
    ANALYZER_VERBOSITY in os.environ for its subprocesses and leaves it set, so without this a test's
    output depends on which tests ran before it on the same worker. A test that wants a level sets it."""
    monkeypatch.delenv("ANALYZER_VERBOSITY", raising=False)


def _clear_github_env(monkeypatch):
    """Remove every GitHub-Actions env var a git-context test might inherit."""
    for name in (
        "GITHUB_REPOSITORY",
        "GITHUB_REF_NAME",
        "GITHUB_SHA",
        "GITHUB_ACTOR",
        "GITHUB_RUN_ID",
    ):
        monkeypatch.delenv(name, raising=False)


def _fake_git_run(responses: dict[str, str]):
    """Build a subprocess.run stand-in keyed by the git subcommand args."""

    def _run(cmd, **_kwargs):
        key = " ".join(cmd[1:])  # drop the leading "git"
        if key in responses:
            return subprocess.CompletedProcess(
                args=cmd, returncode=0, stdout=responses[key], stderr=""
            )
        return subprocess.CompletedProcess(args=cmd, returncode=1, stdout="", stderr="")

    return _run


def _stub_subprocess_run(*_args, **_kwargs):
    """A subprocess.run stand-in that always reports a clean, silent success."""
    return subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")


def _writes_envelope(envelope_path: Path, run):
    """Wrap a fake subprocess.run so it writes ``envelope_path``'s current content.

    The parent removes an artifact's envelope before running its analyzer, so a
    test that pre-writes one must have the "analyzer" write it, as the real one would.
    """
    text = envelope_path.read_text(encoding="utf-8")

    def _run(*args, **kwargs):
        envelope_path.parent.mkdir(parents=True, exist_ok=True)
        envelope_path.write_text(text, encoding="utf-8")
        return run(*args, **kwargs)

    return _run


# --------------------------------------------------------------------------- #
# Shared helpers for the HTML report renderer tests (test_report_html*.py)
# --------------------------------------------------------------------------- #
# Used by both the static-rendering contract tests and the interactivity
# (search/sort) tests, so it moves here rather than being duplicated.

_BPA_PASSED_RULE = {
    "RuleName": "Avoid bi-directional relationships",
    "RuleID": "PERF_01",
    "Severity": "2",
    "Category": "Performance",
    "ObjectName": "",
    "status": "pass",
}
_BPA_FAILED_RULE = {
    "RuleName": "Add descriptions to measures",
    "RuleID": "MAINT_02",
    "Severity": "3",
    "Category": "Maintenance",
    "ObjectName": "[Total Sales]",
    "status": "error",
}


def _envelope(findings=None, **overrides):
    base = {
        "analyzer": "bpa",
        "artifact_path": "Sales.SemanticModel",
        "status": "passed",
        "findings": findings if findings is not None else [],
    }
    base.update(overrides)
    identity = EnvelopeIdentity(base.pop("analyzer"), base.pop("artifact_path"))
    return build_envelope(identity, **base)


def _envelope_with_test_results(test_results, **overrides):
    env = _envelope([], **overrides)
    env["test_results"] = test_results
    return env

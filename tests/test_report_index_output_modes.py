"""`--report` writes the per-run index in every output mode.

Verbosity and output format never change the files written (aidd-analyzer-contract),
yet `fab-test a11y --report -q` and `--format json` wrote every report.html and no
index.html -- `-q` and JSON returned before the index step. `-q` still names the
index and opens what `--open-report` asks for; JSON writes it silently, so stdout
stays one document and no browser fallback prints into it.

No browser is stubbed: under CI, `open_report_in_browser` prints `  Report: <path>`
instead of launching one, which is how these tests see what a run asked to open.
"""

import json
from pathlib import Path

import pytest

from fab_test.scripts.fab_test_summary import _print_all_summary, _print_summary

pytestmark = pytest.mark.fab_test

_MODES = ["text", "quiet", "json"]


class _Args:
    def __init__(self, artifact_dir: Path, mode: str, *, open_report: bool | None = None):
        self.artifact_dir = str(artifact_dir)
        self.artifact = None
        self.dry_run = False
        self.report = True
        self.open_report = open_report
        self.file_config: dict = {}
        self.output_format = "json" if mode == "json" else "text"
        self.quiet = mode == "quiet"


def _envelope(output_dir: Path, analyzer: str, stem: str) -> str:
    report = output_dir / analyzer / stem / "report.html"
    report.parent.mkdir(parents=True)
    report.write_text("<html></html>", encoding="utf-8")
    payload = {"status": "passed", "findings": [], "native_html_output_path": str(report)}
    (report.parent / "envelope.json").write_text(json.dumps(payload), encoding="utf-8")
    return str(report)


def _summarize(name: str, results: list, output_dir: Path, args: _Args) -> int:
    """As fab_test_execution calls it: the output format is its own argument."""
    return _print_summary(name, results, output_dir=output_dir, output_format=args.output_format, args=args)


@pytest.fixture(autouse=True)
def ci(monkeypatch):
    """CI: an asked-for open prints its path rather than launching a browser."""
    monkeypatch.setenv("CI", "1")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("TF_BUILD", raising=False)


def _opened(out: str) -> list[str]:
    return [line.split("Report: ", 1)[1] for line in out.splitlines() if line.startswith("  Report: ")]


@pytest.mark.parametrize("mode", _MODES)
def test_given_several_artifacts_should_write_the_index_in_every_output_mode(mode, tmp_path, capsys):
    output_dir = tmp_path / "fab-test-results"
    _envelope(output_dir, "a11y", "First")
    _envelope(output_dir, "a11y", "Second")

    _summarize("a11y", [("First", 0), ("Second", 1)], output_dir, _Args(tmp_path, mode))

    index = output_dir / "index.html"
    assert index.exists(), f"{mode}: no index.html"
    assert "First" in index.read_text(encoding="utf-8") and "Second" in index.read_text(encoding="utf-8")
    _assert_stdout_fits(mode, capsys.readouterr().out)


@pytest.mark.parametrize("mode", _MODES)
def test_given_several_analyzers_should_write_the_index_in_every_output_mode(mode, tmp_path, capsys):
    output_dir = tmp_path / "fab-test-results"
    _envelope(output_dir, "bpa", "SampleModel")
    _envelope(output_dir, "pbir", "SampleModel")
    artifact_dir = tmp_path / "artifacts"
    (artifact_dir / "SampleModel.SemanticModel").mkdir(parents=True)
    (artifact_dir / "SampleModel.Report").mkdir(parents=True)

    _print_all_summary(output_dir=output_dir, analyzers=("bpa", "pbir"), codes=[0, 0],
                       args=_Args(artifact_dir, mode))

    assert (output_dir / "index.html").exists(), f"{mode}: no index.html"
    _assert_stdout_fits(mode, capsys.readouterr().out)


def _assert_stdout_fits(mode: str, out: str) -> None:
    if mode == "json":
        json.loads(out)  # one document: no "Index:" line mixed in
        assert "Index:" not in out
    else:
        assert "Index:" in out


def test_given_quiet_and_several_artifacts_should_open_the_index(tmp_path, capsys):
    output_dir = tmp_path / "fab-test-results"
    _envelope(output_dir, "a11y", "First")
    _envelope(output_dir, "a11y", "Second")

    _summarize("a11y", [("First", 0), ("Second", 0)], output_dir, _Args(tmp_path, "quiet", open_report=True))

    assert _opened(capsys.readouterr().out) == [str(output_dir / "index.html")]


def test_given_quiet_and_one_artifact_should_open_its_report(tmp_path, capsys):
    output_dir = tmp_path / "fab-test-results"
    report = _envelope(output_dir, "a11y", "Only")

    _summarize("a11y", [("Only", 0)], output_dir, _Args(tmp_path, "quiet", open_report=True))

    assert [Path(p).resolve() for p in _opened(capsys.readouterr().out)] == [Path(report).resolve()]
    assert not (output_dir / "index.html").exists()  # one artifact: its report is the page


@pytest.mark.parametrize("shape", ["one artifact", "several artifacts"])
def test_given_json_should_never_open_a_browser(shape, tmp_path, capsys):
    """Its fallback prints the path to stdout, which would break the JSON document."""
    output_dir = tmp_path / "fab-test-results"
    stems = ["Only"] if shape == "one artifact" else ["First", "Second"]
    for stem in stems:
        _envelope(output_dir, "a11y", stem)

    _summarize("a11y", [(s, 0) for s in stems], output_dir, _Args(tmp_path, "json", open_report=True))

    out = capsys.readouterr().out
    json.loads(out)  # an open's CI fallback would have printed into it
    assert _opened(out) == []

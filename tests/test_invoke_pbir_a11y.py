"""Unit tests for scripts/invoke_pbir_a11y.py."""

import json
from pathlib import Path
from unittest import mock

import pytest

pytestmark = [pytest.mark.a11y, pytest.mark.analyzers]

import fab_test.scripts.invoke_pbir_a11y as invoke_pbir_a11y
from fab_test.scripts._analyzer_envelope import ENVELOPE_REQUIRED_KEYS
from fab_test.scripts.invoke_pbir_a11y import (
    _classify_a11y_result,
    _map_a11y_severity,
    build_a11y_command,
    build_test_results,
    extract_findings,
    log,
    main,
    parse_a11y_json,
    run_a11y,
    validate_path,
)


class TestLog:
    def test_log_routes_to_stdout_when_output_mode_absent(self, monkeypatch, capsys):
        monkeypatch.delenv("ANALYZER_OUTPUT_MODE", raising=False)
        log("hello")
        captured = capsys.readouterr()
        assert captured.out == "hello\n"
        assert captured.err == ""

    def test_log_routes_to_stderr_when_output_mode_json(self, monkeypatch, capsys):
        monkeypatch.setenv("ANALYZER_OUTPUT_MODE", "json")
        log("hello")
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err == "hello\n"


class TestValidatePath:
    def test_missing_path_exits(self, tmp_path: Path):
        with pytest.raises(SystemExit) as exc_info:
            validate_path(str(tmp_path / "missing"), "thing")
        assert exc_info.value.code == 1

    def test_existing_path_resolved(self, tmp_path: Path):
        existing = tmp_path / "x"
        existing.mkdir()
        assert validate_path(str(existing), "thing") == existing.resolve()


class TestBuildA11yCommand:
    def test_command_structure(self, tmp_path: Path):
        a11y_path = tmp_path / "dist" / "cli.js"
        artifact = tmp_path / "SalesReport.Report"
        command = build_a11y_command("node", a11y_path, artifact, "fail")
        assert command == ["node", str(a11y_path), "check", str(artifact), "--json", "--fail-on", "fail"]

    def test_fail_on_is_forwarded_verbatim(self, tmp_path: Path):
        """A caller's --fail-on reaches pbir-a11y unchanged -- no fab-test-specific severity concept."""
        command = build_a11y_command("node", tmp_path / "cli.js", tmp_path / "R.Report", "warn")
        assert command[-1] == "warn"


class TestMapA11ySeverity:
    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("fail", "error"),
            ("warn", "warning"),
            ("info", "info"),
            ("pass", "info"),
            (None, "warning"),
            ("", "warning"),
        ],
    )
    def test_mapping(self, raw, expected):
        assert _map_a11y_severity(raw) == expected


_SAMPLE_RESULT = {
    "fileName": "R.Report",
    "pages": [
        {
            "page": {"id": "p1", "displayName": "Page 1", "hidden": False},
            "issues": [
                {
                    "id": "p1-title-missing",
                    "category": "pageTitles",
                    "severity": "warn",
                    "title": "No visible page title",
                    "detail": "Page has no title visual.",
                }
            ],
            "visuals": [
                {
                    "visual": {"id": "v1", "displayName": "Sales Card", "type": "cardVisual"},
                    "issues": [
                        {
                            "id": "v1-alt-missing",
                            "category": "altText",
                            "severity": "fail",
                            "title": "Missing alt text",
                            "detail": "Card has no alt text.",
                        }
                    ],
                }
            ],
        }
    ],
}


def _one_visual_issue(issue: dict, visual: dict | None = None) -> dict:
    """pbir-a11y output holding exactly one issue, on one visual of `Page 1`."""
    visual = visual if visual is not None else {"id": "v", "displayName": "Card", "type": "card"}
    return {"pages": [{"page": {"id": "p1", "displayName": "Page 1"}, "issues": [],
                       "visuals": [{"visual": visual, "issues": [issue]}]}]}


class TestParseA11yJson:
    def test_parses_valid_json(self):
        raw = json.dumps(_SAMPLE_RESULT)
        assert parse_a11y_json(raw)["fileName"] == "R.Report"

    def test_empty_stdout_returns_none(self):
        assert parse_a11y_json("") is None
        assert parse_a11y_json("   ") is None

    def test_invalid_json_returns_none(self):
        assert parse_a11y_json("not json") is None


class TestExtractFindings:
    def test_flattens_page_and_visual_issues(self):
        findings = extract_findings(_SAMPLE_RESULT)
        assert len(findings) == 2

        page_finding = next(f for f in findings if f["issue_id"] == "p1-title-missing")
        assert page_finding["severity"] == "warning"
        assert page_finding["object"] == "Page 1"
        assert page_finding["category"] == "pageTitles"
        assert page_finding["page"] == "Page 1"
        assert page_finding["visual"] is None

        visual_finding = next(f for f in findings if f["issue_id"] == "v1-alt-missing")
        assert visual_finding["severity"] == "error"
        assert visual_finding["object"] == "Page 1 / Sales Card"
        assert visual_finding["visual"] == "Sales Card"

    @pytest.mark.parametrize(
        "issue_id,category",
        [
            # pbir-a11y prefixes the owning page's or visual's id ...
            ("7dd92b68db890cebe277-alt-missing", "altText"),
            ("0e66f25d564bd6d4c710-page-title-missing", "pageTitles"),
            # ... and some checks embed the value they found, so no id is a stable rule.
            ("7dd92b68db890cebe277-noncontrast-#41A4FF", "contrast"),
        ],
    )
    def test_given_an_instance_id_should_report_the_category_as_the_rule(self, issue_id, category):
        result = _one_visual_issue({"id": issue_id, "category": category, "severity": "fail"})

        (finding,) = extract_findings(result)

        assert (finding["rule"], finding["issue_id"]) == (category, issue_id)

    def test_given_no_category_should_report_pbir_a11ys_other_category(self):
        (finding,) = extract_findings(_one_visual_issue({"id": "v-x", "severity": "warn"}))

        assert finding["rule"] == "other"

    @pytest.mark.parametrize(
        "visual,label",
        [
            # PBIR gives an untitled visual its folder id as displayName: name it by type too.
            ({"id": "7dd92b68db890cebe277", "displayName": "7dd92b68db890cebe277", "type": "tableEx"},
             "tableEx 7dd92b68db890cebe277"),
            ({"id": "7dd92b68db890cebe277", "type": "tableEx"}, "tableEx 7dd92b68db890cebe277"),
            # A real title wins.
            ({"id": "7dd92b68db890cebe277", "displayName": "Sales by Region", "type": "tableEx"},
             "Sales by Region"),
            ({"id": "7dd92b68db890cebe277"}, "7dd92b68db890cebe277"),
            ({}, "?"),
        ],
    )
    def test_given_a_visual_should_name_it_readably(self, visual, label):
        result = _one_visual_issue({"id": "x-alt-missing", "category": "altText", "severity": "fail"}, visual)

        (finding,) = extract_findings(result)

        assert (finding["object"], finding["visual"]) == (f"Page 1 / {label}", label)

    def test_given_fix_text_should_end_the_message_with_it_and_keep_why(self):
        issue = {
            "id": "v-alt-missing", "category": "altText", "severity": "fail",
            "title": "Missing alt text", "detail": "Table has no alt text.",
            "why": "Screen readers announce alt text.", "fix": "Set Alt text in General > Alt text.",
        }

        (finding,) = extract_findings(_one_visual_issue(issue))

        assert finding["message"] == "Missing alt text: Table has no alt text. Fix: Set Alt text in General > Alt text."
        assert finding["why"] == "Screen readers announce alt text."

    def test_given_no_fix_text_should_not_add_an_empty_fix(self):
        issue = {"id": "v-alt-missing", "category": "altText", "severity": "fail",
                 "title": "Missing alt text", "detail": "Table has no alt text."}

        (finding,) = extract_findings(_one_visual_issue(issue))

        assert finding["message"] == "Missing alt text: Table has no alt text."
        assert finding["why"] == ""

    def test_no_pages_yields_no_findings(self):
        assert extract_findings({"pages": []}) == []
        assert extract_findings({}) == []


def _by_category(*names: str) -> dict:
    """pbir-a11y's summary, with its real-world pass counts: always 0."""
    return {"summary": {"byCategory": {name: {"fail": 0, "warn": 0, "pass": 0} for name in names}}}


def _rows_by_status(rows: list[dict]) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = {}
    for row in rows:
        grouped.setdefault(row["status"], []).append(row["rule"])
    return grouped


class TestBuildTestResults:
    def test_given_a_clean_run_should_list_a_pass_row_per_category(self):
        """pbir-a11y's own pass counts are 0 even here: a pass is "no issues", not a count."""
        rows = build_test_results([], _by_category("contrast", "altText", "tabOrder"))

        assert _rows_by_status(rows) == {"pass": ["contrast", "altText", "tabOrder"]}
        assert rows[0] == {"rule": "contrast", "severity": "", "object": "",
                           "message": "No contrast issues found.", "status": "pass"}

    def test_given_issues_should_list_each_and_pass_only_the_clean_categories(self):
        findings = [
            {"rule": "altText", "severity": "error", "object": "Page 1 / a", "message": "m"},
            {"rule": "altText", "severity": "error", "object": "Page 1 / b", "message": "m"},
            {"rule": "tabOrder", "severity": "warning", "object": "Page 1", "message": "m"},
            {"rule": "clutter", "severity": "info", "object": "Page 1", "message": "m"},
        ]

        rows = build_test_results(findings, _by_category("altText", "tabOrder", "clutter", "contrast"))

        # An info issue is a failed check below the error line: a warning row, as BPA's are.
        assert _rows_by_status(rows) == {
            "error": ["altText", "altText"], "warning": ["tabOrder", "clutter"], "pass": ["contrast"],
        }
        assert rows[3]["severity"] == "info"

    def test_given_a_category_fab_test_has_not_seen_should_still_give_it_a_row(self):
        findings = [{"rule": "motion", "severity": "warning", "object": "Page 1", "message": "m"}]

        rows = build_test_results(findings, _by_category("altText", "sound"))

        assert _rows_by_status(rows) == {"warning": ["motion"], "pass": ["altText", "sound"]}

    @pytest.mark.parametrize("result", [{}, {"summary": {}}, {"summary": {"byCategory": None}}])
    def test_given_no_category_summary_should_claim_no_passes(self, result):
        """Without pbir-a11y saying what it checked, a pass row would be invented."""
        findings = [{"rule": "altText", "severity": "error", "object": "o", "message": "m"}]

        assert _rows_by_status(build_test_results(findings, result)) == {"error": ["altText"]}


class TestClassifyA11yResult:
    def test_no_findings_is_passed(self):
        outcome = _classify_a11y_result(0, [])
        assert outcome["status"] == "passed"
        assert outcome["has_errors"] is False

    def test_returncode_1_with_findings_is_failed(self):
        findings = [{"severity": "error"}]
        outcome = _classify_a11y_result(1, findings)
        assert outcome["status"] == "failed"
        assert outcome["has_errors"] is True

    def test_returncode_0_with_findings_is_warning_not_failure(self):
        """Findings below --fail-on's threshold don't fail the tool's own exit code;
        the envelope should agree, not force an error status the tool didn't report."""
        findings = [{"severity": "warning"}]
        outcome = _classify_a11y_result(0, findings)
        assert outcome["status"] == "warning"
        assert outcome["has_errors"] is False

    def test_returncode_2_is_a_tool_error_distinct_from_a_violation(self):
        """A bad/unreadable path (tool error) must not read as a rule violation,
        in either the envelope status or (via run_a11y) the process exit code."""
        outcome = _classify_a11y_result(2, [])
        assert outcome["status"] == "error"
        assert outcome["has_errors"] is True


class TestRunA11y:
    def test_missing_artifact_path_exits(self, tmp_path: Path):
        class Args:
            artifact_path = str(tmp_path / "missing")
            a11y_path = str(tmp_path / "cli.js")
            output_path = str(tmp_path / "out.json")
            fail_on = None

        with pytest.raises(SystemExit) as exc_info:
            run_a11y(Args())
        assert exc_info.value.code == 1

    def test_missing_a11y_path_exits(self, tmp_path: Path):
        artifact = tmp_path / "R.Report"
        artifact.mkdir()

        class Args:
            artifact_path = str(artifact)
            a11y_path = str(tmp_path / "missing-cli.js")
            output_path = str(tmp_path / "out.json")
            fail_on = None

        with pytest.raises(SystemExit) as exc_info:
            run_a11y(Args())
        assert exc_info.value.code == 1

    def test_node_not_found_writes_error_envelope(self, tmp_path: Path, monkeypatch):
        artifact = tmp_path / "R.Report"
        artifact.mkdir()
        tool_path = tmp_path / "cli.js"
        tool_path.write_text("//", encoding="utf-8")
        output = tmp_path / "out.json"

        monkeypatch.setattr(invoke_pbir_a11y.shutil, "which", lambda _name: None)

        class Args:
            artifact_path = str(artifact)
            a11y_path = str(tool_path)
            output_path = str(output)
            fail_on = None

        exit_code = run_a11y(Args())
        assert exit_code == 1
        data = json.loads(output.read_text(encoding="utf-8"))
        assert data["status"] == "error"
        assert "node" in data["message"].lower()

    def _args(self, artifact, tool_path, output, fail_on=None):
        class Args:
            artifact_path = str(artifact)
            a11y_path = str(tool_path)
            output_path = str(output)

        Args.fail_on = fail_on
        return Args()

    @mock.patch("fab_test.scripts.invoke_pbir_a11y.shutil.which", return_value="node")
    @mock.patch("fab_test.scripts.invoke_pbir_a11y.subprocess.run")
    def test_run_passes_with_no_findings(self, mock_run, _mock_which, tmp_path: Path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        artifact = tmp_path / "R.Report"
        artifact.mkdir()
        a11y_path = tmp_path / "cli.js"
        a11y_path.write_text("//", encoding="utf-8")
        output = tmp_path / "out.json"

        mock_run.return_value = mock.Mock(returncode=0, stdout=json.dumps({"pages": []}), stderr="")

        exit_code = run_a11y(self._args(artifact, a11y_path, output))
        assert exit_code == 0
        data = json.loads(output.read_text(encoding="utf-8"))
        assert data["status"] == "passed"
        assert data["findings"] == []
        assert set(ENVELOPE_REQUIRED_KEYS) <= set(data.keys())

    @mock.patch("fab_test.scripts.invoke_pbir_a11y.shutil.which", return_value="node")
    @mock.patch("fab_test.scripts.invoke_pbir_a11y.subprocess.run")
    def test_run_fails_with_error_findings(self, mock_run, _mock_which, tmp_path: Path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        artifact = tmp_path / "R.Report"
        artifact.mkdir()
        a11y_path = tmp_path / "cli.js"
        a11y_path.write_text("//", encoding="utf-8")
        output = tmp_path / "out.json"

        mock_run.return_value = mock.Mock(returncode=1, stdout=json.dumps(_SAMPLE_RESULT), stderr="")

        exit_code = run_a11y(self._args(artifact, a11y_path, output))
        assert exit_code == 1
        data = json.loads(output.read_text(encoding="utf-8"))
        assert data["status"] == "failed"
        assert len(data["findings"]) == 2

    @mock.patch("fab_test.scripts.invoke_pbir_a11y.shutil.which", return_value="node")
    @mock.patch("fab_test.scripts.invoke_pbir_a11y.subprocess.run")
    def test_run_reports_tool_error_distinctly_from_findings(self, mock_run, _mock_which, tmp_path: Path, monkeypatch):
        """Exit code 2 (bad/unreadable path) is a tool error, never a rule violation."""
        monkeypatch.chdir(tmp_path)
        artifact = tmp_path / "R.Report"
        artifact.mkdir()
        a11y_path = tmp_path / "cli.js"
        a11y_path.write_text("//", encoding="utf-8")
        output = tmp_path / "out.json"

        # A summary still on stdout: nothing was checked, so nothing may be listed as passed.
        stdout = json.dumps({"pages": [], **_by_category("contrast")})
        mock_run.return_value = mock.Mock(returncode=2, stdout=stdout, stderr="fatal: bad path")

        exit_code = run_a11y(self._args(artifact, a11y_path, output))
        assert exit_code == 1
        data = json.loads(output.read_text(encoding="utf-8"))
        assert data["status"] == "error"
        assert (data["findings"], data["test_results"]) == ([], [])

    @mock.patch("fab_test.scripts.invoke_pbir_a11y.shutil.which", return_value="node")
    @mock.patch("fab_test.scripts.invoke_pbir_a11y.subprocess.run")
    def test_run_forwards_fail_on_to_the_command(self, mock_run, _mock_which, tmp_path: Path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        artifact = tmp_path / "R.Report"
        artifact.mkdir()
        a11y_path = tmp_path / "cli.js"
        a11y_path.write_text("//", encoding="utf-8")
        output = tmp_path / "out.json"

        mock_run.return_value = mock.Mock(returncode=0, stdout=json.dumps({"pages": []}), stderr="")

        run_a11y(self._args(artifact, a11y_path, output, fail_on="warn"))
        called_command = mock_run.call_args[0][0]
        assert called_command[-2:] == ["--fail-on", "warn"]

    @pytest.mark.parametrize(
        ("fail_on", "expected_severity", "expected_exit"), [("warn", "error", 1), (None, "warning", 0)]
    )
    @mock.patch("fab_test.scripts.invoke_pbir_a11y.shutil.which", return_value="node")
    @mock.patch("fab_test.scripts.invoke_pbir_a11y.subprocess.run")
    def test_fail_on_warn_makes_warning_only_findings_fail_the_run(
        self, mock_run, _mock_which, fail_on, expected_severity, expected_exit, tmp_path: Path, monkeypatch
    ):
        """fab-test's exit code comes from finding severity, not the wrapper's
        exit code, so --fail-on warn must turn a warning into an error finding
        or a warning-only report reads `failed` and still exits 0."""
        from fab_test.scripts.fab_test_execution import _artifact_exit_code

        monkeypatch.chdir(tmp_path)
        artifact = tmp_path / "R.Report"
        artifact.mkdir()
        a11y_path = tmp_path / "cli.js"
        a11y_path.write_text("//", encoding="utf-8")
        output = tmp_path / "out.json"
        warning_only = {"pages": [{**_SAMPLE_RESULT["pages"][0], "visuals": []}]}
        tool_exit = 1 if fail_on == "warn" else 0
        mock_run.return_value = mock.Mock(returncode=tool_exit, stdout=json.dumps(warning_only), stderr="")

        exit_code = run_a11y(self._args(artifact, a11y_path, output, fail_on=fail_on))
        data = json.loads(output.read_text(encoding="utf-8"))

        assert [f["severity"] for f in data["findings"]] == [expected_severity]
        assert [f.get("tool_severity") for f in data["findings"]] == ["warning" if fail_on else None]
        assert _artifact_exit_code(exit_code, data) == expected_exit

    @mock.patch("fab_test.scripts.invoke_pbir_a11y.shutil.which", return_value="node")
    @mock.patch("fab_test.scripts.invoke_pbir_a11y.subprocess.run")
    def test_run_uses_utf8_explicitly_for_subprocess_decoding(self, mock_run, _mock_which, tmp_path: Path, monkeypatch):
        """Node writes UTF-8 regardless of platform; a locale-default decode
        corrupts non-ASCII output (discovered live: 'Card · fields' via
        the default Windows console codepage)."""
        monkeypatch.chdir(tmp_path)
        artifact = tmp_path / "R.Report"
        artifact.mkdir()
        a11y_path = tmp_path / "cli.js"
        a11y_path.write_text("//", encoding="utf-8")
        output = tmp_path / "out.json"

        mock_run.return_value = mock.Mock(returncode=0, stdout=json.dumps({"pages": []}), stderr="")

        run_a11y(self._args(artifact, a11y_path, output))
        assert mock_run.call_args.kwargs["encoding"] == "utf-8"

    @mock.patch("fab_test.scripts.invoke_pbir_a11y.shutil.which", return_value="node")
    @mock.patch("fab_test.scripts.invoke_pbir_a11y.subprocess.run")
    def test_run_writes_a_report_when_enabled_even_with_zero_findings(
        self, mock_run, _mock_which, tmp_path: Path, monkeypatch
    ):
        """`--report` (ANALYZER_REPORT) writes report.html beside the envelope,
        including a clean run -- an analyzer that passed must still appear in
        the report/index, not be silently omitted."""
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("ANALYZER_REPORT", "1")
        artifact = tmp_path / "R.Report"
        artifact.mkdir()
        a11y_path = tmp_path / "cli.js"
        a11y_path.write_text("//", encoding="utf-8")
        output = tmp_path / "out.json"

        clean = {"pages": [], **_by_category("contrast", "altText")}
        mock_run.return_value = mock.Mock(returncode=0, stdout=json.dumps(clean), stderr="")

        run_a11y(self._args(artifact, a11y_path, output))

        data = json.loads(output.read_text(encoding="utf-8"))
        assert [(r["rule"], r["status"]) for r in data["test_results"]] == [("contrast", "pass"), ("altText", "pass")]
        assert data["started_at"].endswith("+00:00")
        report = (output.parent / "report.html").read_text(encoding="utf-8")
        assert "R.Report" in report
        # The full filterable list every analyzer's report gives, not "No findings."
        assert '<div class="filter-bar">' in report and "<th>Status</th>" in report
        assert "No findings." not in report

    @mock.patch("fab_test.scripts.invoke_pbir_a11y.shutil.which", return_value="node")
    @mock.patch(
        "fab_test.scripts.invoke_pbir_a11y.subprocess.run",
        side_effect=FileNotFoundError,
    )
    def test_run_handles_a_run_time_missing_node(self, _mock_run, _mock_which, tmp_path: Path, monkeypatch):
        """A cached tool resolves fine at doctor-probe time, but the machine
        actually running the check may still lack node -- must not traceback."""
        monkeypatch.chdir(tmp_path)
        artifact = tmp_path / "R.Report"
        artifact.mkdir()
        a11y_path = tmp_path / "cli.js"
        a11y_path.write_text("//", encoding="utf-8")
        output = tmp_path / "out.json"

        exit_code = run_a11y(self._args(artifact, a11y_path, output))
        assert exit_code == 1
        data = json.loads(output.read_text(encoding="utf-8"))
        assert data["status"] == "error"


class TestMain:
    @mock.patch("fab_test.scripts.invoke_pbir_a11y.run_a11y", return_value=0)
    def test_main_accepts_verbose_flag(self, mock_run_a11y, monkeypatch):
        monkeypatch.setattr(
            "sys.argv",
            ["invoke_pbir_a11y.py", "--artifact-path", "x", "--a11y-path", "y", "--verbose"],
        )
        assert main() == 0
        args = mock_run_a11y.call_args[0][0]
        assert args.verbose is True

    @mock.patch("fab_test.scripts.invoke_pbir_a11y.run_a11y", return_value=1)
    def test_main_returns_run_a11y_code(self, _mock_run_a11y, monkeypatch):
        monkeypatch.setattr(
            "sys.argv",
            ["invoke_pbir_a11y.py", "--artifact-path", "x", "--a11y-path", "y"],
        )
        assert main() == 1

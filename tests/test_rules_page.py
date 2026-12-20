"""rules.html: every rule fab-test checks, searchable and filterable (Rules Catalog epic, task "rules.html page").

The page reuses the reports' filterable table, so search and sort are the
same script; its filter buttons are All, Errors, Warnings, Info and Off.
Static checks render the page as a string; the browser checks load that
exact string with `page.set_content` and never touch the network.

    pytest tests/test_rules_page.py
"""

import os
import re
import subprocess

import pytest

from fab_test.scripts._report_html import report_table
from fab_test.scripts._rules_catalog import CatalogRule
from fab_test.scripts._rules_page import RULES_PAGE, render_rules_page

_COLUMNS = ["Analyzer", "Artifact type", "ID", "Name", "Category", "Severity", "State", "Origin", "Description"]


def _rule(rule_id, analyzer="rdl", severity="warning", state="on", urls=(), packaged=None, description=""):
    return CatalogRule(
        analyzer=analyzer, artifact_type="Paginated report", id=rule_id, name=f"{rule_id} name", category="",
        severity=severity, packaged_severity=packaged or severity, state=state, origin="packaged",
        description=description or f"{rule_id} description", learn_more=tuple(urls),
    )


def _headers(html):
    return re.findall(r"<th>(.*?)</th>", html)


def _sample():
    return [
        _rule("ACC-01", severity="error", urls=["https://learn.microsoft.com/a"]),
        _rule("LAY-04", severity="warning"),
        _rule("NB-03", analyzer="notebook", severity="info"),
        _rule("PRM-04", severity="error", state="planned"),
        _rule("DS-02", severity="warning", state="off (config)", description="no shared datasets here"),
        _rule("contrast", analyzer="a11y", severity="per finding"),
    ]


def _cli(*argv, env=None):
    return subprocess.run(["fab-test", *argv], capture_output=True, text=True, encoding="utf-8", env=env,
                          check=False)


# -- static ------------------------------------------------------------------


@pytest.mark.fab_test
def test_given_rules_with_guidance_links_should_render_every_column_and_learn_more():
    html = render_rules_page(_sample(), problems=[], heading="Showing 6 of 6 rules.", config="Config: none")

    assert _headers(html) == [*_COLUMNS, "Learn more"]
    assert 'href="https://learn.microsoft.com/a"' in html


@pytest.mark.fab_test
def test_given_no_rule_with_guidance_links_should_leave_learn_more_out():
    html = render_rules_page([_rule("LAY-04")], problems=[], heading="", config="")

    assert _headers(html) == _COLUMNS


@pytest.mark.fab_test
def test_given_the_page_should_be_self_contained():
    html = render_rules_page(_sample(), problems=[], heading="", config="")

    assert re.findall(r"<link\b|\bsrc=|@import|fetch\(|XMLHttpRequest", html) == []
    assert re.findall(r'href="([^"]+)"', html) == ["https://learn.microsoft.com/a"]


@pytest.mark.fab_test
def test_given_the_filter_bar_should_offer_severity_and_off_buttons():
    html = render_rules_page(_sample(), problems=[], heading="", config="")

    assert re.findall(r'<label for="f-[a-z]+">([^<]+)</label>', html) == ["All", "Errors", "Warnings", "Info", "Off"]


@pytest.mark.fab_test
def test_given_each_rule_should_file_it_under_its_severity_or_under_off_when_it_will_not_run():
    html = render_rules_page(_sample(), problems=[], heading="", config="")

    # Each row: data-status, then Analyzer, Artifact type and ID cells.
    rows = re.findall(r'data-status="([a-z]+)"><td>[^<]*</td><td>[^<]*</td><td><span class="rule-id">(.*?)</span>',
                      html.replace("<wbr>", ""))

    assert {rule_id: status for status, rule_id in rows} == {
        "ACC-01": "error", "LAY-04": "warning", "NB-03": "info", "PRM-04": "off", "DS-02": "off",
        "contrast": "other"}


@pytest.mark.fab_test
def test_given_every_other_report_should_keep_its_all_errors_warnings_passed_buttons():
    html = report_table(("Rule", "Severity", "Object", "Message", "Status"), [("R", "error", "", "", "error")],
                        class_index=1, status_index=4, msg_index=3)

    assert re.findall(r'<label for="f-[a-z]+">([^<]+)</label>', html) == ["All", "Errors", "Warnings", "Passed"]


@pytest.mark.fab_test
def test_given_the_page_should_offer_analyzer_and_artifact_type_dropdowns_listing_each_value_once():
    html = render_rules_page(_sample(), problems=[], heading="", config="")

    pickers = re.findall(r'<label class="column-filter-label">([^<]+)<select class="column-filter" '
                         r'data-column="(\d+)">(.*?)</select>', html)
    options = {label: re.findall(r'<option value="([^"]*)">', body) for label, _column, body in pickers}
    assert [(label, column) for label, column, _body in pickers] == [("Analyzer", "0"), ("Artifact type", "1")]
    assert options == {"Analyzer": ["", "a11y", "notebook", "rdl"], "Artifact type": ["", "Paginated report"]}


@pytest.mark.fab_test
def test_given_every_other_report_should_have_no_dropdowns():
    html = report_table(("Rule", "Severity", "Object", "Message", "Status"), [("R", "error", "", "", "error")],
                        class_index=1, status_index=4, msg_index=3)

    assert re.findall(r"<select\b", html) == []


@pytest.mark.fab_test
def test_given_a_long_id_should_offer_a_line_break_after_each_underscore_and_hyphen_without_changing_its_text():
    html = render_rules_page([_rule("AVOID_BI-DIRECTIONAL_RELATIONSHIPS")], problems=[], heading="", config="")

    cell = re.search(r'<span class="rule-id">(.*?)</span>', html).group(1)
    assert cell == "AVOID_<wbr>BI-<wbr>DIRECTIONAL_<wbr>RELATIONSHIPS"
    assert cell.replace("<wbr>", "") == "AVOID_BI-DIRECTIONAL_RELATIONSHIPS"


@pytest.mark.fab_test
def test_given_a_severity_config_changed_should_show_the_packaged_one_beside_it():
    html = render_rules_page([_rule("QRY-07", severity="info", packaged="warning")], problems=[], heading="",
                             config="")

    assert "info (was warning)" in html


@pytest.mark.fab_test
def test_given_a_tool_that_could_not_list_its_rules_should_say_so_on_the_page():
    html = render_rules_page([], problems=["a11y: pbir-a11y isn't installed"], heading="", config="")

    assert "a11y: pbir-a11y isn&#x27;t installed" in html


# -- the command -------------------------------------------------------------


@pytest.mark.fab_test
def test_given_report_should_write_rules_html_under_output_dir_and_name_it(tmp_path):
    result = _cli("rules", "rdl", "--report", "--output-dir", str(tmp_path / "results"))

    page = tmp_path / "results" / RULES_PAGE
    assert result.returncode == 0, result.stderr
    assert page.is_file() and f"Report: {page}" in result.stdout


@pytest.mark.fab_test
def test_given_report_should_put_every_rule_on_the_page_whatever_the_console_shows(tmp_path):
    _cli("rules", "rdl", "--search", "parameter", "--report", "--output-dir", str(tmp_path))

    html = (tmp_path / RULES_PAGE).read_text(encoding="utf-8").replace("<wbr>", "")
    assert "PRM-04" in html and "ACC-01" in html  # planned, and not a parameter rule


@pytest.mark.fab_test
def test_given_open_report_under_ci_should_write_the_page_and_print_its_path_without_a_browser(tmp_path):
    env = {**os.environ, "CI": "true"}

    result = _cli("rules", "rdl", "--open-report", "--output-dir", str(tmp_path), env=env)

    assert result.returncode == 0 and (tmp_path / RULES_PAGE).is_file()
    path_lines = [line.strip() for line in result.stdout.splitlines() if str(tmp_path / RULES_PAGE) in line]
    assert path_lines == [f"Report: {tmp_path / RULES_PAGE}"]


@pytest.mark.fab_test
def test_given_open_report_with_format_json_under_ci_should_keep_stdout_one_json_document(tmp_path):
    env = {**os.environ, "CI": "true"}

    result = _cli("rules", "rdl", "--open-report", "--format", "json", "--output-dir", str(tmp_path), env=env)

    import json

    assert json.loads(result.stdout)["report"] == str(tmp_path / RULES_PAGE)
    assert f"Report: {tmp_path / RULES_PAGE}" in result.stderr


@pytest.mark.fab_test
def test_given_a_page_that_cannot_be_written_should_exit_2_and_say_where(tmp_path):
    blocker = tmp_path / "taken"
    blocker.write_text("a file where the folder should be", encoding="utf-8")

    result = _cli("rules", "rdl", "--report", "--output-dir", str(blocker))

    assert result.returncode == 2 and f"could not write {blocker / RULES_PAGE}" in result.stderr


@pytest.mark.fab_test
def test_given_report_with_format_json_should_name_the_page_in_the_document(tmp_path):
    result = _cli("rules", "rdl", "--report", "--format", "json", "--output-dir", str(tmp_path))

    import json

    assert json.loads(result.stdout)["report"] == str(tmp_path / RULES_PAGE)


# -- in a browser ------------------------------------------------------------


def _visible_ids(page):
    return page.locator("table tbody tr:visible td:nth-child(3)").all_inner_texts()


@pytest.mark.playwright
def test_given_a_rule_id_typed_should_show_only_that_rule(page):
    page.set_content(render_rules_page(_sample(), problems=[], heading="", config=""))

    page.fill(".search-box", "lay-04")

    assert _visible_ids(page) == ["LAY-04"]


@pytest.mark.playwright
def test_given_the_off_filter_and_a_search_should_combine_them(page):
    page.set_content(render_rules_page(_sample(), problems=[], heading="", config=""))

    page.click('label[for="f-off"]')
    assert sorted(_visible_ids(page)) == ["DS-02", "PRM-04"]
    page.fill(".search-box", "shared datasets")
    assert _visible_ids(page) == ["DS-02"]


@pytest.mark.playwright
def test_given_a_click_on_analyzer_should_sort_by_it_and_reverse_on_a_second_click(page):
    page.set_content(render_rules_page(_sample(), problems=[], heading="", config=""))

    page.click("table thead th:nth-child(1)")
    ascending = page.locator("table tbody tr td:nth-child(1)").all_inner_texts()
    page.click("table thead th:nth-child(1)")
    descending = page.locator("table tbody tr td:nth-child(1)").all_inner_texts()

    assert ascending == sorted(ascending) and descending == sorted(ascending, reverse=True)


@pytest.mark.playwright
def test_given_an_analyzer_chosen_should_show_only_its_rules_and_all_should_restore_them(page):
    page.set_content(render_rules_page(_sample(), problems=[], heading="", config=""))

    page.select_option('select[data-column="0"]', "notebook")
    assert _visible_ids(page) == ["NB-03"]
    page.select_option('select[data-column="0"]', "")
    assert len(_visible_ids(page)) == len(_sample())


@pytest.mark.playwright
def test_given_a_dropdown_a_search_and_the_off_filter_should_apply_all_three(page):
    page.set_content(render_rules_page(_sample(), problems=[], heading="", config=""))

    page.select_option('select[data-column="1"]', "Paginated report")
    page.click('label[for="f-off"]')
    assert sorted(_visible_ids(page)) == ["DS-02", "PRM-04"]
    page.fill(".search-box", "shared")
    assert _visible_ids(page) == ["DS-02"]


@pytest.mark.playwright
def test_given_a_dropdown_that_leaves_no_rows_should_say_so(page):
    page.set_content(render_rules_page(_sample(), problems=[], heading="", config=""))

    page.select_option('select[data-column="0"]', "a11y")
    page.click('label[for="f-error"]')

    assert page.locator(".empty-msg").is_visible()

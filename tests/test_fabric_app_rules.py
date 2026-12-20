"""The CFG and CON rules, the rayfin.yml reader and the catalog (Fabric App Static Analysis epic).

Each test writes a real Rayfin project to tmp_path and runs the analyzer on it
with the packaged catalog.

    pytest tests/test_fabric_app_rules.py
"""

import json
import re

import pytest

from fab_test.scripts._fabric_app_lint import analyze
from fab_test.scripts._fabric_app_project import app_stem, rayfin_version
from fab_test.scripts._metadata import FABRIC_APP_RULES, PACKAGED_METADATA
from fab_test.scripts._notebook_catalog import is_active, load_catalog

pytestmark = [pytest.mark.fabric_app]

CATALOG = load_catalog(PACKAGED_METADATA / FABRIC_APP_RULES)
# These tests are about rayfin.yml; the rules that compare it with the code (CON-04, 07, 08) have their own,
# in test_fabric_app_connector_source.py, and would fire here on projects with no wiring.
YAML_CATALOG = [{**rule, "disabled": True} if rule["id"] in {"CON-04", "CON-07", "CON-08"} else rule
                for rule in CATALOG]
GUID = "11111111-1111-4111-8111-111111111111"
# A package.json and lockfile the package rules accept, so these tests see only rayfin.yml's rules.
PACKAGE = '{"version": "1.0.0", "engines": {"node": "22.x"}}'
BASE = "services:\n  auth:\n    enabled: false\n  data:\n    enabled: false\n"
MODEL = f"""connectors:
  - name: sales
    type: fabric-semanticmodel
    version: "1"
    config:
      workspaceId: {GUID}
      itemId: ${{MODEL_ID}}
    auth:
      type: delegated
    operations:
      - name: executeQuery
"""
SQL = f"""connectors:
  - name: db
    type: fabric-sqldatabase
    config: {{workspaceId: {GUID}, itemId: {GUID}}}
    auth: {{type: delegated}}
    operations: [{{name: read}}]
"""


@pytest.fixture(autouse=True)
def _not_ci(monkeypatch):
    for name in ("CI", "GITHUB_ACTIONS", "TF_BUILD"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def source(tmp_path):
    """Write a source project whose rayfin.yml is the given text."""

    def write(text):
        folder = tmp_path / "my.app"
        (folder / "rayfin").mkdir(parents=True, exist_ok=True)
        (folder / "package.json").write_text(PACKAGE, encoding="utf-8")
        (folder / "package-lock.json").write_text('{"lockfileVersion": 3, "packages": {"": {}}}', encoding="utf-8")
        data = text if isinstance(text, bytes) else text.encode()
        (folder / "rayfin" / "rayfin.yml").write_bytes(data)
        return folder

    return write


@pytest.fixture
def deployed(tmp_path):
    """Write a deployed item, as Git integration commits it."""

    def write(text):
        folder = tmp_path / "sales.AppBackend"
        folder.mkdir(exist_ok=True)
        (folder / "rayfin.yml").write_text(text, encoding="utf-8")
        return folder

    return write


def _found(folder):
    findings, _rows = analyze(folder, YAML_CATALOG)
    return [(f["rule"], f["object"]) for f in findings]


def _rules(folder):
    return {rule for rule, _object in _found(folder)}


def _messages(folder):
    return " ".join(f["message"] for f in analyze(folder, YAML_CATALOG)[0])


def _status(folder, rule):
    return {row["status"] for row in analyze(folder, YAML_CATALOG)[1] if row["rule"] == rule}


def _auth(body):
    return "services:\n  data:\n    enabled: false\n  auth:\n" + body


def _hosting(body):
    return BASE + "  staticHosting:\n    enabled: true\n" + body


# --------------------------------------------------------------------------- #
# CFG
# --------------------------------------------------------------------------- #


def test_given_a_minimal_config_should_find_nothing(source):
    assert _found(source(BASE)) == []


@pytest.mark.parametrize(("config", "expected"), [
    (_auth("    enabled: false\n    password:\n      enabled: true\n"), ("CFG-01", "rayfin.yml:7")),
    (_auth("    enabled: true\n    fabric:\n      enabled: false\n"), ("CFG-02", "rayfin.yml:7")),
    (_auth("    enabled: true\n"), ("CFG-02", "rayfin.yml:4")),
    (_hosting(""), ("CFG-03", "rayfin.yml:6")),
    (_hosting("    assetAccess: public\n"), ("CFG-03", "rayfin.yml:8")),
    ("services:\n  data:\n    enabled: false\n", ("CFG-06", "rayfin.yml:1")),
    ("services:\n  auth: {}\n  data:\n    enabled: true\n    dialect: mysql\n", ("CFG-06", "rayfin.yml:5")),
    (BASE + "  functions:\n    enabled: true\n    auth:\n      type: delegated\n", ("CFG-07", "rayfin.yml:9")),
    (BASE + "publishable_key: pk-abc\n", ("CFG-08", "rayfin.yml:6")),
    (BASE + "frontend: {}\n", ("CFG-08", "rayfin.yml:6")),
    (BASE + "  connectors:\n    enabled: true\n", ("CFG-08", "rayfin.yml:7")),
])
def test_given_a_bad_setting_should_report_one_rule_on_its_line(source, config, expected):
    assert _found(source(config)) == [expected]


@pytest.mark.parametrize("config", [
    _auth("    enabled: true\n    fabric:\n      enabled: true\n"),
    _hosting("    assetAccess: protected\n"),
    BASE + "  staticHosting:\n    enabled: false\n",
    "services:\n  auth: {}\n  data:\n    enabled: true\n    dialect: postgresql\n",
    BASE + "  functions:\n    enabled: true\n    auth:\n      type: application\n",
    BASE + "  functions:\n    enabled: false\n",
])
def test_given_a_correct_setting_should_find_nothing(source, config):
    assert _found(source(config)) == []


@pytest.mark.parametrize(("uri", "fires"), [
    ("http://localhost:5173", False),
    ("http://127.0.0.1:3000/cb", False),
    ("'http://[::1]:3000'", False),
    ("https://app.contoso.com/cb", False),
    ("/auth/callback", False),
    ("http://app.contoso.com", True),
    ("HTTP://app.contoso.com", True),
    ("http://localhost.evil.com", True),
    ("http://localhost@evil.com", True),
    ("https://*.contoso.com", True),
    ("'http://[::1'", True),
    ("42", True),
])
def test_given_a_redirect_uri_should_allow_http_only_for_loopback_and_no_wildcard(source, uri, fires):
    found = _found(source(_auth(f"    allowedRedirectUris:\n      - https://ok.example\n      - {uri}\n")))

    assert found == ([("CFG-04", "rayfin.yml:7")] if fires else [])


@pytest.mark.parametrize(("entry", "fires"), [
    ("clientSecret: hunter2-literal", True),
    ("api_key: hunter2-literal", True),
    ("APIKey: hunter2-literal", True),
    ("accessToken: hunter2-literal", True),
    ("adminPassword: ${PW:-hunter2-literal}", True),
    ("adminPassword: 8675309", True),
    ("clientSecret: ${CLIENT_SECRET}", False),
    ("clientSecret: ''", False),
    ("publicKey: anything", False),
    ("tokenLifetime: 60", False),
    ("keyboard: qwerty", False),
])
def test_given_a_secret_named_key_should_fire_on_a_literal_and_never_print_it(source, entry, fires):
    folder = source(BASE + f"custom:\n  nested:\n    - {entry}\n")

    assert _found(folder) == ([("CFG-05", "rayfin.yml:8")] if fires else [])
    assert "hunter2" not in _messages(folder) and "8675309" not in _messages(folder)


# --------------------------------------------------------------------------- #
# CON
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("connectors", [MODEL, SQL])
def test_given_a_valid_connector_should_find_nothing(source, connectors):
    assert _found(source(BASE + connectors)) == []


@pytest.mark.parametrize(("old", "new", "rule", "says"), [
    ("type: delegated", "type: application", "CON-01", "allows delegated"),
    ("- name: executeQuery", "- executeQuery", "CON-02", "as text"),
    ("- name: executeQuery", "- name: executeQueri", "CON-02", "did you mean 'executeQuery'"),
    ("- name: executeQuery", "- name: executeQuery\n      - name: executeQuery", "CON-02", "twice"),
    ("- name: executeQuery", "- label: x", "CON-02", "no name"),
    ('version: "1"', "version: 1", "CON-03", "without quotes"),
    ('version: "1"', 'version: "1.2"', "CON-03", "whole number"),
    ('    version: "1"\n', "", "CON-03", "has no version"),
    (GUID, "Sales", "CON-03", "config.workspaceId"),
    ("      itemId: ${MODEL_ID}\n", "", "CON-03", "no config.itemId"),
    ("name: sales", "name: sales team", "CON-03", "only letters"),
    ("  - name: sales\n    type", "  - type", "CON-03", "has no name"),
])
def test_given_a_broken_semantic_model_connector_should_report_that_rule_alone(source, old, new, rule, says):
    assert MODEL.count(old) == 1, old
    folder = source(BASE + MODEL.replace(old, new))

    assert _rules(folder) == {rule}
    assert says in _messages(folder)


@pytest.mark.parametrize(("operations", "fires"), [
    ("[{name: read}]", False), ("[{name: read}, {name: delete}]", True), ("[]", True),
])
def test_given_a_sql_connector_should_warn_when_it_can_write(source, operations, fires):
    folder = source(BASE + SQL.replace("[{name: read}]", operations))

    assert _rules(folder) == ({"CON-09"} if fires else set())


def test_given_names_that_differ_only_in_case_should_report_both_lines(source):
    second = MODEL.removeprefix("connectors:\n").replace("sales", "Sales")
    folder = source(BASE + MODEL + second)

    assert _found(folder) == [("CON-05", "rayfin.yml:17")]
    assert "line 7" in _messages(folder)


def test_given_an_unknown_connector_type_should_say_so_and_skip_what_depends_on_the_type(source):
    folder = source(BASE + MODEL.replace("fabric-semanticmodel", "brand-new"))

    assert _rules(folder) == {"APP.unsupported"}
    assert _status(folder, "CON-01") == {"skip"}
    assert _status(folder, "CON-05") == {"pass"}


def test_given_no_connectors_should_skip_the_connector_rules_not_pass_them(source):
    folder = source(BASE)

    assert _status(folder, "CON-01") == _status(folder, "CON-05") == {"skip"}
    assert _status(folder, "CFG-01") == {"pass"}


@pytest.mark.parametrize("connectors", ["connectors: yes\n", "connectors:\n  - just-text\n"])
def test_given_connectors_of_the_wrong_shape_should_report_con_03(source, connectors):
    assert _rules(source(BASE + connectors)) == {"CON-03"}


# --------------------------------------------------------------------------- #
# A deployed item
# --------------------------------------------------------------------------- #

DEPLOYED = f"""services:
  auth:
    enabled: true
    fabric: {{enabled: true}}
  data: {{enabled: false, dialect: ''}}
  staticHosting: {{enabled: true, anonymousAccess: false}}
connectors:
  sales:
    connector: fabric-semanticmodel
    version: 1
    config: {{workspaceId: {GUID}, itemId: {GUID}}}
    auth: {{type: delegated}}
    operations: [{{name: executeQuery}}]
"""


def test_given_a_deployed_item_should_check_its_config_and_say_the_source_was_not(deployed):
    assert _rules(deployed(DEPLOYED)) == {"APP.unapplied"}


def test_given_a_deployed_item_under_ci_should_fail_instead_of_warn(deployed, monkeypatch):
    monkeypatch.setenv("CI", "true")

    findings, _ = analyze(deployed(DEPLOYED), CATALOG)

    assert [f["severity"] for f in findings] == ["error"]


def test_given_a_public_deployed_item_should_report_cfg_03(deployed):
    folder = deployed(DEPLOYED.replace("anonymousAccess: false", "anonymousAccess: true"))

    assert _rules(folder) == {"APP.unapplied", "CFG-03"}


def test_given_a_connector_name_twice_in_the_deployed_map_should_report_con_05(deployed):
    block = DEPLOYED.split("connectors:\n")[1]

    assert _rules(deployed(DEPLOYED + block)) == {"APP.unapplied", "CON-05"}


# --------------------------------------------------------------------------- #
# A file that can't be read
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(("text", "says"), [
    ("services: [hunter2", "line 1"),
    ("- a\n- b\n", "isn't a mapping"),
    ("", "isn't a mapping"),
    (b"\xff\xfe\x00", "UTF-8"),
    ("a: &x [*x]\n", "refers to itself"),
    (BASE + "services: {}\n", "line 6: services is already set on line 1"),
    ("a: " + "[" * 5000, "isn't valid YAML|nested too deeply"),
    ("a: 2020-99-99\n", "isn't valid YAML"),
])
def test_given_an_unreadable_config_should_fail_and_skip_every_config_rule(source, text, says):
    folder = source(text)

    assert _found(folder) == [("PARSE", "rayfin.yml")]
    assert re.search(says, _messages(folder)), _messages(folder)
    assert "hunter2" not in _messages(folder)
    rows = analyze(folder, CATALOG)[1]
    assert {r["status"] for r in rows if r["rule"].startswith(("CFG", "CON"))} == {"skip"}
    assert {r["status"] for r in rows if r["rule"] == "VER-01"} == {"pass"}


def test_given_nested_aliases_should_finish(source):
    levels = "".join(f"k{n}: &k{n} [{', '.join([f'*k{n - 1}'] * 9)}]\n" for n in range(1, 30))

    in_connector = MODEL.replace(GUID, "*k29").replace("type: delegated", "type: *k29")

    assert _rules(source(BASE + "k0: &k0 [x]\n" + levels + in_connector)) == {"CON-01", "CON-03"}


# --------------------------------------------------------------------------- #
# The project and the catalog
# --------------------------------------------------------------------------- #


def test_given_a_dotted_project_folder_should_keep_its_whole_name(source, deployed):
    assert (app_stem(source(BASE)), app_stem(deployed(BASE))) == ("my.app", "sales")


def test_given_a_lockfile_should_read_rayfin_packages_and_not_their_dependencies(source):
    folder = source(BASE)
    prefix = "node_modules/@microsoft/rayfin-cli"
    packages = {prefix: {"version": "1.9.0"}, "node_modules/@microsoft/rayfin-core": {"version": "1.10.0"},
                f"{prefix}/node_modules/typescript": {"version": "5.9.3"}}
    (folder / "package-lock.json").write_text(json.dumps({"packages": packages}), encoding="utf-8")

    assert rayfin_version(folder) == "1.10.0"


def test_given_no_lockfile_should_have_no_version(source):
    assert rayfin_version(source(BASE)) is None


def test_given_a_disabled_rule_should_skip_it_with_its_reason(source):
    catalog = [{**rule, "disabled": rule["id"] == "CFG-08", "disabled_reason": "template key"} for rule in CATALOG]

    findings, rows = analyze(source(BASE + "publishable_key: pk-abc\n"), catalog)

    assert findings == []
    assert [(r["status"], r["message"]) for r in rows if r["rule"] == "CFG-08"] == [("skip", "disabled: template key")]


def test_catalog_should_run_exactly_the_implemented_rules_and_hide_the_planned_ones(source):
    active = {rule["id"] for rule in CATALOG if is_active(rule)}

    assert active == ({f"CFG-0{n}" for n in range(1, 9)} | {f"CON-0{n}" for n in (1, 2, 3, 4, 5, 7, 8, 9)}
                      | {f"VER-0{n}" for n in range(1, 6)} | {"TS-01", "TS-02"} | {f"DEP-0{n}" for n in range(1, 7)}
                      | {"SEC-01", "SEC-02", "SEC-03"} | {"BUD-01", "BUD-02", "BUD-03"}
                      | {"AUTH-01", "AUTH-02", "AUTH-03", "AUTH-04", "AUTH-05", "AUTH-06"})
    rows = analyze(source(BASE), CATALOG, checks=frozenset({"rules", "secrets"}))[1]  # types and lint: tools
    assert {row["rule"] for row in rows} == active

"""VER-01, 02, 04 and 05 and TS-01 and 02 (Fabric App Static Analysis epic, Package and compiler rules).

Each test writes a real Rayfin project to tmp_path (package.json files, a
package-lock.json, tsconfig files) and runs the analyzer with the packaged catalog.

    pytest tests/test_fabric_app_package_rules.py
"""

import json

import pytest

from fab_test.scripts._fabric_app_lint import analyze
from fab_test.scripts._metadata import FABRIC_APP_RULES, PACKAGED_METADATA
from fab_test.scripts._notebook_catalog import load_catalog
from fab_test.scripts._npm_semver import NpmRangeError, allows, first_allowed_outside, parse_range

pytestmark = [pytest.mark.fabric_app]

CATALOG = load_catalog(PACKAGED_METADATA / FABRIC_APP_RULES)
RULES = ("VER-01", "VER-02", "VER-04", "VER-05", "TS-01", "TS-02")
CLI_NODE = ">=20.0.0 <21.0.0 || >=22.0.0 <23.0.0 || >=24.0.0 <25.0.0"
CONFIG = "services:\n  auth: {}\n  data: {}\n"
GOOD_TSCONFIG = {"compilerOptions": {"strict": True, "lib": ["ES2022", "ESNext.Decorators"]}, "include": ["src"]}


@pytest.fixture
def project(tmp_path):
    """Write a clean project, then apply the test's changes: ``{relative path: JSON value, text, or None}``."""

    def write(files=None, *, package=None, cli_node=CLI_NODE):
        root = tmp_path / "app"
        package = {"name": "app", "version": "1.0.0", "engines": {"node": ">=22.13.0 <23 || >=24 <25"},
                   "devDependencies": {"@microsoft/rayfin-cli": "2.1.0"}, **(package or {})}
        lock = {"lockfileVersion": 3, "packages": {"": {}, "node_modules/@microsoft/rayfin-cli": {
            "version": "2.1.0", **({"engines": {"node": cli_node}} if cli_node else {})}}}
        defaults = {"rayfin/rayfin.yml": CONFIG, "package.json": package, "package-lock.json": lock,
                    "tsconfig.json": GOOD_TSCONFIG}
        for relative, content in {**defaults, **(files or {})}.items():
            path = root / relative
            if content is None:
                path.unlink(missing_ok=True)
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content if isinstance(content, str) else json.dumps(content, indent=2), encoding="utf-8")
        return root

    return write


def _found(folder):
    findings, _rows = analyze(folder, CATALOG)
    return [(f["rule"], f["object"]) for f in findings if f["rule"] in RULES]


def _rules(folder):
    return {rule for rule, _object in _found(folder)}


def _messages(folder):
    return " ".join(f["message"] for f in analyze(folder, CATALOG)[0])


def _status(folder, rule):
    return {(row["status"], row["message"]) for row in analyze(folder, CATALOG)[1] if row["rule"] == rule}


def test_given_a_clean_project_should_find_nothing_and_check_every_rule(project):
    folder = project()

    assert _found(folder) == []
    assert {rule for rule in RULES if {s for s, _m in _status(folder, rule)} == {"pass"}} == set(RULES)


# --------------------------------------------------------------------------- #
# VER-01 and VER-04
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(("version", "fires"), [
    ("1.2.0", False), ("0.0.0", False), ("1.0.0-beta.1", False), ("1.2", True), ("v1.2.0", True), (None, True),
    (120, True),
])
def test_given_a_package_version_should_require_semver(project, version, fires):
    folder = project(package={"version": version})

    assert _rules(folder) == ({"VER-01"} if fires else set())


def test_given_no_engines_node_should_fire_ver_04_and_skip_ver_05(project):
    folder = project(package={"engines": {}})

    assert _found(folder) == [("VER-04", "package.json:4")]  # the empty "engines" key
    assert {s for s, _m in _status(folder, "VER-05")} == {"skip"}


# --------------------------------------------------------------------------- #
# VER-02
# --------------------------------------------------------------------------- #


def test_given_caret_ranges_in_a_workspace_should_fire_once_naming_each_package(project):
    folder = project({"packages/web/package.json": {"dependencies": {
        "@microsoft/rayfin-client": "^2.1.0", "@microsoft/rayfin-connectors": "2.1.0", "react": "^19.0.0"}}},
        package={"workspaces": ["packages/*"]})

    assert _found(folder) == [("VER-02", "package.json:1")]
    message = _messages(folder)
    assert "'^2.1.0' (1, such as @microsoft/rayfin-client in packages/web/package.json)" in message
    assert "3 packages" in message and "pin each to 2.1.0" in message and "react" not in message


@pytest.mark.parametrize("specs", [{"@microsoft/rayfin-core": "2.0.3"}, {"@microsoft/rayfin-core": "~2.1.0"}])
def test_given_rayfin_packages_off_one_exact_version_should_fire(project, specs):
    assert _rules(project(package={"dependencies": specs})) == {"VER-02"}


def test_given_every_rayfin_package_on_one_exact_version_should_pass(project):
    folder = project({"packages/web/package.json": {"dependencies": {"@microsoft/rayfin-client": "2.1.0"}}},
                     package={"workspaces": {"packages": ["packages/*"]}})

    assert _found(folder) == []


def test_given_a_workspace_glob_should_not_read_installed_packages(project):
    folder = project({"node_modules/x/package.json": {"dependencies": {"@microsoft/rayfin-core": "^1.0.0"}}},
                     package={"workspaces": ["*"]})

    assert _found(folder) == []


# --------------------------------------------------------------------------- #
# VER-05
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(("engines", "names"), [(">=22.13.0", "23.0.0"), ("^24 || >=26", "26.0.0"), ("*", "0.0.0")])
def test_given_an_engines_range_wider_than_the_cli_should_name_a_version_only_the_app_allows(project, engines, names):
    folder = project(package={"engines": {"node": engines}})

    assert _rules(folder) == {"VER-05"}
    assert f"Node {names}" in _messages(folder) and CLI_NODE in _messages(folder)


@pytest.mark.parametrize("engines", [">=22.13.0 <23 || >=24 <25", "22.x", "~24.1", "20.1.0 - 20.9", ">=24.0.0 <25"])
def test_given_an_engines_range_within_the_cli_should_pass(project, engines):
    assert _found(project(package={"engines": {"node": engines}})) == []


@pytest.mark.parametrize(("files", "cli_node", "says"), [
    ({"package-lock.json": None}, CLI_NODE, "no package-lock.json"),
    ({}, None, "records no Node range"),
    ({}, ">=20 <21 || banana", "can't read"),
])
def test_given_no_cli_range_to_compare_should_skip_ver_05(project, files, cli_node, says):
    folder = project(files, cli_node=cli_node)

    assert [(s, says in m) for s, m in _status(folder, "VER-05")] == [("skip", True)]


def test_given_an_engines_range_fab_test_cannot_read_should_skip_ver_05(project):
    folder = project(package={"engines": {"node": ">=22 <<23"}})

    assert {s for s, _m in _status(folder, "VER-05")} == {"skip"}


@pytest.mark.parametrize(("text", "version", "expected"), [
    ("^1.2.3", (1, 9, 0), True), ("^1.2.3", (2, 0, 0), False), ("^0.2.3", (0, 3, 0), False),
    ("~1.2.3", (1, 2, 9), True), ("~1.2.3", (1, 3, 0), False), ("1.x", (1, 5, 0), True),
    (">1.2", (1, 2, 9), False), (">1.2", (1, 3, 0), True), ("<=1", (1, 9, 9), True), ("<=1", (2, 0, 0), False),
    ("1.2.3 - 2", (2, 9, 0), True), ("1.2.3 - 2", (3, 0, 0), False), ("=v1.0.0", (1, 0, 0), True),
    (">=1.36.0-alpha", (1, 36, 0), True), ("", (9, 9, 9), True),
])
def test_npm_ranges_should_match_npm_semver(text, version, expected):
    assert allows(parse_range(text), version) is expected


@pytest.mark.parametrize("text", [">=22 <<23", "banana", "^", "1.2.3.4", ">= "])
def test_given_a_range_npm_would_reject_should_raise(text):
    with pytest.raises(NpmRangeError, match=r"isn't a (range|version)"):
        parse_range(text)


def test_first_allowed_outside_should_find_the_lowest_gap():
    assert first_allowed_outside(parse_range(">=22.13.0"), parse_range(CLI_NODE)) == (23, 0, 0)
    assert first_allowed_outside(parse_range("22.x"), parse_range(CLI_NODE)) is None


# --------------------------------------------------------------------------- #
# TS-01 and TS-02
# --------------------------------------------------------------------------- #

BASE = {"compilerOptions": {"strict": True, "lib": ["ES2022", "ESNext.Decorators"]}}
SOLUTION = {"files": [], "references": [{"path": "./packages/web"}, {"path": "./rayfin"}]}
CHILD = {"extends": "../../tsconfig.base.json", "include": ["src"]}


def _workspace(**overrides):
    files = {"tsconfig.json": SOLUTION, "tsconfig.base.json": BASE, "packages/web/tsconfig.json": CHILD,
             "rayfin/tsconfig.json": {"extends": "../tsconfig.base.json", "include": ["**/*"]}}
    return {**files, **overrides}


def test_given_a_solution_whose_projects_inherit_strict_should_pass(project):
    assert _found(project(_workspace())) == []


def test_given_strict_never_set_should_fire_once_at_the_base_every_project_inherits(project):
    base = {"compilerOptions": {"strictNullChecks": True, "lib": ["ES2022", "ESNext.Decorators"]}}

    assert _found(project(_workspace(**{"tsconfig.base.json": base}))) == [("TS-01", "tsconfig.base.json:1")]


def test_given_a_project_that_turns_strict_off_should_fire_at_that_line(project):
    child = {**CHILD, "compilerOptions": {"strict": False}}

    assert _found(project(_workspace(**{"packages/web/tsconfig.json": child}))) == [
        ("TS-01", "packages/web/tsconfig.json:7")]


def test_given_jsonc_with_comments_and_trailing_commas_should_read_it(project):
    text = '// app\n{\n  /* base */ "compilerOptions": {\n    "strict": true, // on\n'
    text += '    "lib": ["ESNext.Decorators",],\n    "paths": {"@/*": ["./src/*"]},\n  },\n}\n'

    assert _found(project({"tsconfig.json": text})) == []


@pytest.mark.parametrize(("options", "says"), [
    ({"experimentalDecorators": True}, "experimentalDecorators"),
    ({"emitDecoratorMetadata": True}, "emitDecoratorMetadata"),
    ({"lib": ["ES2022", "DOM"]}, "ESNext.Decorators"),
])
def test_given_legacy_decorators_or_no_decorator_lib_should_fire_ts_02(project, options, says):
    config = {"compilerOptions": {**GOOD_TSCONFIG["compilerOptions"], **options}}
    folder = project({"tsconfig.json": config}, package={"dependencies": {"@microsoft/rayfin-core": "2.1.0"}})

    assert _rules(folder) == {"TS-02"}
    assert says in _messages(folder)


def test_given_no_rayfin_core_should_not_require_the_decorator_lib(project):
    config = {"compilerOptions": {"strict": True, "lib": ["ES2022"]}}

    assert _found(project({"tsconfig.json": config})) == []


def test_given_lib_inherited_from_the_base_should_count(project):
    child = {"extends": "../../tsconfig.base.json", "compilerOptions": {"outDir": "dist"}}
    files = _workspace(**{"packages/web/tsconfig.json": child})

    assert _found(project(files, package={"dependencies": {"@microsoft/rayfin-core": "2.1.0"}})) == []


@pytest.mark.parametrize(("files", "says"), [
    ({"tsconfig.json": None}, "no tsconfig.json"),
    ({"tsconfig.json": "{ nope"}, "isn't valid JSON"),
    ({"tsconfig.json": {"extends": "@tsconfig/strictest/tsconfig.json"}}, "@tsconfig/strictest"),
    ({"tsconfig.json": {"extends": "./missing.json"}}, "missing.json"),
])
def test_given_a_tsconfig_fab_test_cannot_follow_should_skip_both_rules(project, files, says):
    folder = project(files)

    for rule in ("TS-01", "TS-02"):
        assert [(s, says in m) for s, m in _status(folder, rule)] == [("skip", True)], _status(folder, rule)


def test_given_an_extends_package_in_node_modules_should_follow_it(project):
    base = "node_modules/@tsconfig/strictest/tsconfig.json"
    folder = project({base: BASE, "tsconfig.json": {"extends": "@tsconfig/strictest/tsconfig.json"}})

    assert _found(folder) == []


def test_given_an_extends_cycle_should_skip_not_hang(project):
    folder = project({"tsconfig.json": {"extends": "./a.json"}, "a.json": {"extends": "./tsconfig.json"}})

    assert {s for s, _m in _status(folder, "TS-01")} == {"skip"}


def test_given_a_deployed_item_should_skip_the_package_rules(tmp_path):
    folder = tmp_path / "app.AppBackend"
    folder.mkdir()
    (folder / "rayfin.yml").write_text(CONFIG, encoding="utf-8")

    assert {s for rule in RULES for s, _m in _status(folder, rule)} == {"skip"}

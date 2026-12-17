"""DEP-01 to DEP-07 from package.json and the lockfile (Fabric App Static Analysis epic, decision 8).

Each test writes a project with a real package-lock.json (v3) or pnpm-lock.yaml
to tmp_path and runs the analyzer with the packaged catalog. DEP-07 is built
but `planned` until its default license list is decided, so its tests turn it
on in a copy of the catalog.

    pytest tests/test_fabric_app_supply_chain.py
"""

import json

import pytest

from fab_test.scripts._fabric_app_lint import analyze
from fab_test.scripts._metadata import FABRIC_APP_RULES, PACKAGED_METADATA
from fab_test.scripts._notebook_catalog import load_catalog

pytestmark = [pytest.mark.fabric_app]

PACKAGED = load_catalog(PACKAGED_METADATA / FABRIC_APP_RULES)
CATALOG = [{**rule, "status": "active"} if rule["id"] == "DEP-07" else rule for rule in PACKAGED]
RULES = tuple(f"DEP-0{n}" for n in range(1, 8))
CONFIG = "services:\n  auth: {}\n  data: {}\n"
HASH = "sha512-" + "A" * 86 + "=="


def _registry(name, version="1.0.0", **extra):
    url = f"https://registry.npmjs.org/{name}/-/{name.rsplit('/', 1)[-1]}-{version}.tgz"
    return {"version": version, "resolved": url, "integrity": HASH, "license": "MIT", **extra}


def _lock(packages=None, **root):
    entries = {"": {"name": "app", "version": "1.0.0", "dependencies": {"react": "^19.2.0"}, **root},
               "node_modules/react": _registry("react", "19.2.0"),
               "node_modules/@scope/tool": _registry("@scope/tool")}
    return {"name": "app", "lockfileVersion": 3, "requires": True, "packages": {**entries, **(packages or {})}}


@pytest.fixture
def project(tmp_path):
    """Write a clean project, then the test's files: ``{relative path: JSON value, text, or None}``."""

    def write(files=None, *, dependencies=None):
        root = tmp_path / "app"
        package = {"name": "app", "version": "1.0.0", "dependencies": dependencies or {"react": "^19.2.0"}}
        defaults = {"rayfin/rayfin.yml": CONFIG, "package.json": package, "package-lock.json": _lock()}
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
    return [(f["rule"], f["object"]) for f in analyze(folder, CATALOG)[0] if f["rule"] in RULES]


def _rules(folder):
    return {rule for rule, _object in _found(folder)}


def _messages(folder):
    return " ".join(f["message"] for f in analyze(folder, CATALOG)[0])


def _statuses(folder):
    return {row["rule"]: row["status"] for row in analyze(folder, CATALOG)[1] if row["rule"] in RULES}


def test_given_a_clean_npm_project_should_pass_every_supply_chain_rule(project):
    folder = project()

    assert _found(folder) == []
    assert set(_statuses(folder).values()) == {"pass"}


def test_given_no_lockfile_should_fire_dep_01_and_skip_the_rest(project):
    folder = project({"package-lock.json": None})

    assert _found(folder) == [("DEP-01", "package.json:1")]
    assert {rule: status for rule, status in _statuses(folder).items() if rule != "DEP-01"} == {
        "DEP-02": "skip", "DEP-03": "skip", "DEP-04": "skip", "DEP-05": "pass", "DEP-06": "skip", "DEP-07": "skip"}


def test_given_dep_07_planned_in_the_packaged_catalog_should_show_no_row(project):
    assert "DEP-07" not in {row["rule"] for row in analyze(project(), PACKAGED)[1]}


# --------------------------------------------------------------------------- #
# DEP-02
# --------------------------------------------------------------------------- #


def test_given_package_json_and_the_lockfile_disagree_should_name_both_specs(project):
    folder = project(dependencies={"react": "^19.2.7"})

    assert _found(folder) == [("DEP-02", "package.json:5")]  # the dependency's own line
    assert "'^19.2.7'" in _messages(folder) and "'^19.2.0'" in _messages(folder) and "npm install" in _messages(folder)


def test_given_a_dependency_missing_from_the_lockfile_should_fire_dep_02(project):
    assert _rules(project(dependencies={"react": "^19.2.0", "zod": "^3.0.0"})) == {"DEP-02"}


def test_given_a_workspace_out_of_step_with_its_lock_entry_should_fire_dep_02(project):
    lock = _lock({"packages/web": {"name": "web", "dependencies": {"vite": "^7.0.0"}}})
    package = {"name": "app", "version": "1.0.0", "dependencies": {"react": "^19.2.0"}, "workspaces": ["packages/*"]}
    folder = project({"package-lock.json": lock, "package.json": package,
                      "packages/web/package.json": {"dependencies": {"vite": "^7.1.0"}}})

    assert _found(folder) == [("DEP-02", "packages/web/package.json:3")]


# --------------------------------------------------------------------------- #
# DEP-03, DEP-04, DEP-06
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("resolved", [
    "http://registry.npmjs.org/a/-/a-1.0.0.tgz",
    "https://registry.evil.example/a/-/a-1.0.0.tgz",
    "git+ssh://git@github.com/org/a.git#abc",
    "file:/tmp/a-1.0.0.tgz",
])
def test_given_a_package_from_outside_the_allowed_registries_should_fire_dep_03(project, resolved):
    folder = project({"package-lock.json": _lock({"node_modules/a": {**_registry("a"), "resolved": resolved}})})

    assert _found(folder) == [("DEP-03", "package-lock.json:1")]
    assert "a" in _messages(folder)


def test_given_many_packages_from_one_bad_host_should_fire_once_with_a_count(project):
    bad = {f"node_modules/p{n}": {**_registry(f"p{n}"), "resolved": "http://mirror.example/x.tgz"} for n in range(9)}

    folder = project({"package-lock.json": _lock(bad)})

    assert _found(folder) == [("DEP-03", "package-lock.json:1")]
    assert "9 packages" in _messages(folder)


@pytest.mark.parametrize("entry", [
    {"version": "1.0.0", "link": True, "resolved": "packages/web"},
    {"version": "1.0.0", "inBundle": True},
])
def test_given_a_workspace_link_or_bundled_package_should_not_need_a_registry_or_hash(project, entry):
    assert _found(project({"package-lock.json": _lock({"node_modules/web": entry})})) == []


def test_given_a_registry_package_without_integrity_should_fire_dep_04(project):
    entry = _registry("a")
    del entry["integrity"]

    assert _rules(project({"package-lock.json": _lock({"node_modules/a": entry})})) == {"DEP-04"}


@pytest.mark.parametrize(("name", "fires"), [("evil-postinstall", True), ("esbuild", False), ("@swc/core", False)])
def test_given_an_install_script_should_fire_dep_06_unless_allowed(project, name, fires):
    key = f"node_modules/react/node_modules/{name}"
    folder = project({"package-lock.json": _lock({key: _registry(name, hasInstallScript=True)})})

    assert _rules(folder) == ({"DEP-06"} if fires else set())
    if fires:
        assert key in _messages(folder)


# --------------------------------------------------------------------------- #
# DEP-05
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("spec", [
    "github:org/lib", "org/lib", "git+https://github.com/org/lib.git", "https://example.com/lib.tgz", "*", "latest",
    "next", "", "file:../../outside", "npm:other@latest",
])
def test_given_a_spec_that_can_change_without_a_commit_should_fire_dep_05(project, spec):
    folder = project({"package-lock.json": None}, dependencies={"lib": spec})

    assert _found(folder) == [("DEP-01", "package.json:1"), ("DEP-05", "package.json:5")]


def test_given_any_version_of_a_sibling_workspace_should_pass_dep_05(project):
    package = {"name": "app", "version": "1.0.0", "dependencies": {"shared": "*"}, "workspaces": ["packages/*"]}

    folder = project({"package-lock.json": None, "package.json": package,
                      "packages/shared/package.json": {"name": "shared", "version": "1.0.0"}})

    assert _rules(folder) == {"DEP-01"}


@pytest.mark.parametrize("spec", ["^1.2.0", "1.2.3", "~1.2", ">=1 <2", "workspace:*", "file:./packages/shared",
                                  "npm:other@^2.0.0", "link:./packages/x"])
def test_given_a_pinned_or_in_repo_spec_should_pass_dep_05(project, spec):
    folder = project({"package-lock.json": None}, dependencies={"lib": spec})

    assert _rules(folder) == {"DEP-01"}


# --------------------------------------------------------------------------- #
# DEP-07
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(("license_", "fires"), [
    ("GPL-3.0", True), ("(MIT OR GPL-3.0)", False), ("MIT AND GPL-3.0", True), ("Apache-2.0 AND MIT", False),
    ("(BSD-2-Clause OR MIT OR Apache-2.0)", False), (None, True), ({"type": "MIT"}, False), ("((MIT", True),
])
def test_given_a_license_should_allow_it_when_any_alternative_is_allowed(project, license_, fires):
    folder = project({"package-lock.json": _lock({"node_modules/a": _registry("a", license=license_)})})

    assert _rules(folder) == ({"DEP-07"} if fires else set())


# --------------------------------------------------------------------------- #
# Other lockfiles
# --------------------------------------------------------------------------- #

PNPM = """lockfileVersion: '9.0'
importers:
  .:
    dependencies:
      react:
        specifier: ^19.2.0
        version: 19.2.0
"""


def test_given_pnpm_should_check_specs_skip_the_rest_and_say_so(project):
    folder = project({"package-lock.json": None, "pnpm-lock.yaml": PNPM})

    findings = [f for f in analyze(folder, CATALOG)[0] if f["rule"].startswith(("DEP", "APP"))]
    assert [(f["rule"], f["severity"]) for f in findings] == [("APP.unsupported", "info")]
    assert "pnpm-lock.yaml" in findings[0]["message"]
    statuses = _statuses(folder)
    assert [statuses[f"DEP-0{n}"] for n in range(1, 8)] == ["pass", "pass", "skip", "skip", "pass", "skip", "skip"]


def test_given_pnpm_out_of_step_with_package_json_should_fire_dep_02(project):
    folder = project({"package-lock.json": None, "pnpm-lock.yaml": PNPM}, dependencies={"react": "^19.2.7"})

    assert _rules(folder) == {"DEP-02"}


def test_given_a_yarn_lockfile_should_pass_dep_01_and_skip_the_lockfile_rules(project):
    folder = project({"package-lock.json": None, "yarn.lock": "# yarn lockfile v1\n"})

    statuses = _statuses(folder)
    assert (statuses["DEP-01"], statuses["DEP-02"], statuses["DEP-05"]) == ("pass", "skip", "pass")


@pytest.mark.parametrize("text", ["{ nope", "[]", json.dumps({"lockfileVersion": 1, "dependencies": {}})])
def test_given_a_lockfile_fab_test_cannot_read_should_skip_not_pass(project, text):
    folder = project({"package-lock.json": text})

    assert _statuses(folder)["DEP-04"] == "skip"

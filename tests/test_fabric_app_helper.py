"""fab-test's pinned Node helper for fabric-app (epic: Node helper and gitleaks toolchain).

The install tests run small stand-in ``node`` and ``npm`` processes on PATH:
they prove the cache, the failure messages and the cleanup without the
network. The last tests
install the real helper with ``npm ci`` once per worker and check its
scores against ``aidd churn``: tests/fixtures/fabric_app_churn_golden.json
holds aidd 3.1.0's own ``collectFileMetrics`` output for every JS and TS
file in the six ``rayfin-*`` fixtures (0 mismatches, 2026-12-17).

    pytest tests/test_fabric_app_helper.py
"""

import json
import os
import shutil
import sys
import tomllib
from pathlib import Path

import pytest

from fab_test.scripts import _fabric_app_helper as helper
from fab_test.scripts._fabric_app_budgets import count_lines
from fab_test.scripts._fabric_app_helper import (
    HelperUnavailableError,
    ensure_toolchain,
    measure,
    run_helper,
    toolchain_version,
)

pytestmark = [pytest.mark.fabric_app]

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "tests" / "fixtures" / "fabric_app_churn_golden.json"
FIXTURES = ROOT / "fabric-artifacts"
NO_NODE = shutil.which("node") is None


@pytest.fixture
def source(tmp_path):
    folder = tmp_path / "source"
    shutil.copytree(helper.HELPER_SOURCE, folder)
    return folder


FAKE_TOOL = """
import json, os, sys, time
from pathlib import Path

tool, args = sys.argv[1], sys.argv[2:]
state = json.loads(os.environ["FAKE_TOOLS"])
with Path(state["log"]).open("a", encoding="utf-8") as log:
    log.write(json.dumps([tool, *args]) + "\\n")
if tool == "node":
    print(state.get("node", "v22.11.0"))
elif args[:2] == ["config", "get"]:
    print(state.get("registry", "https://registry.npmjs.org/"))
else:
    if state.get("other_run_wins"):
        target = Path(state["other_run_wins"])
        target.mkdir(parents=True)
        (target / ".fab-test-complete").write_text("", encoding="utf-8")
        (target / "winner").write_text("", encoding="utf-8")
    if state.get("sleep"):
        time.sleep(state["sleep"])
    print(state.get("output", ""), file=sys.stderr)
    sys.exit(state.get("exit", 0))
"""


@pytest.fixture
def tools(tmp_path, monkeypatch):
    """Real ``node`` and ``npm`` processes on an otherwise empty PATH, answering as ``FAKE_TOOLS`` says.

    They stand in for a network, an old Node and npm's failures, which a test can't cause for real; the real
    toolchain is installed and run by the last tests in this file.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "fake_tool.py"
    script.write_text(FAKE_TOOL, encoding="utf-8")
    log = tmp_path / "calls.log"
    for name in ("node", "npm"):
        if os.name == "nt":
            (bin_dir / f"{name}.cmd").write_text(f'@"{sys.executable}" "{script}" {name} %*\r\n', encoding="utf-8")
        else:
            wrapper = bin_dir / name
            wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" {name} "$@"\n', encoding="utf-8")
            wrapper.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir))

    def calls():
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []

    def configure(**state):
        monkeypatch.setenv("FAKE_TOOLS", json.dumps({"log": str(log), **state}))
        return calls

    return configure


def _installs(calls):
    return sum(call[:2] == ["npm", "ci"] for call in calls())


def _leftovers(cache):
    folder = cache / "fabric-app-toolchain"
    return sorted(path.name for path in folder.iterdir()) if folder.exists() else []


# --------------------------------------------------------------------------- #
# The shipped package
# --------------------------------------------------------------------------- #


def test_the_helper_pins_exact_versions_and_ships_its_lockfile():
    package = json.loads((helper.HELPER_SOURCE / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((helper.HELPER_SOURCE / "package-lock.json").read_text(encoding="utf-8"))

    assert package["dependencies"] == {"tsmetrics-core": "1.4.1", "typescript": "4.9.5"}
    assert lock["packages"][""]["dependencies"] == package["dependencies"]
    assert {key: entry["version"] for key, entry in lock["packages"].items() if key} == {
        "node_modules/tsmetrics-core": "1.4.1", "node_modules/typescript": "4.9.5"}
    assert all(entry["integrity"].startswith("sha512-") for key, entry in lock["packages"].items() if key)


def test_the_wheel_ships_every_helper_file():
    patterns = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["setuptools"][
        "package-data"]["fab_test"]
    package = ROOT / "src" / "fab_test"
    shipped = {path.relative_to(package) for pattern in patterns for path in package.glob(pattern)}

    assert {Path("node/fabric-app-helper") / name for name in helper.SHIPPED} <= shipped


def test_the_toolchain_pin_watched_for_updates_matches_the_helper():
    analyzers = json.loads((ROOT / "src" / "fab_test" / "metadata" / "analyzers.json").read_text(encoding="utf-8"))
    package = json.loads((helper.HELPER_SOURCE / "package.json").read_text(encoding="utf-8"))

    pin = analyzers["analyzer_registry"]["fabric_app"]["toolchain"]["tsmetrics-core"]["version"]
    assert pin == package["dependencies"]["tsmetrics-core"]


def test_every_helper_package_is_named_in_third_party_md():
    text = (ROOT / "THIRD-PARTY.md").read_text(encoding="utf-8")
    package = json.loads((helper.HELPER_SOURCE / "package.json").read_text(encoding="utf-8"))

    assert [name for name in package["dependencies"] if name.lower() not in text.lower()] == []


def test_given_a_changed_helper_file_should_change_the_version(source):
    before = toolchain_version(source)
    (source / "helper.mjs").write_text("// changed\n", encoding="utf-8")

    assert toolchain_version(source) != before


def test_given_crlf_line_endings_should_keep_the_version(source):
    before = toolchain_version(source)
    for name in helper.SHIPPED:
        path = source / name
        path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))

    assert toolchain_version(source) == before


# --------------------------------------------------------------------------- #
# Install
# --------------------------------------------------------------------------- #


def test_given_no_node_should_name_the_install(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))

    with pytest.raises(HelperUnavailableError, match=r"^Node\.js isn't installed; install Node\.js 20 or later"):
        ensure_toolchain(tmp_path)


def test_given_an_old_node_should_name_its_version(tools, tmp_path):
    tools(node="v18.19.0")

    with pytest.raises(HelperUnavailableError, match=r"Node\.js v18\.19\.0 is too old; install Node\.js 20"):
        ensure_toolchain(tmp_path)


def test_given_a_first_run_should_install_once_and_reuse_it(tools, tmp_path, source):
    calls = tools()
    cache = tmp_path / "cache"

    first = ensure_toolchain(cache, source)
    second = ensure_toolchain(cache, source)

    assert first == second
    assert Path(first[0]).parent == tmp_path / "bin"
    assert first[1] == cache / "fabric-app-toolchain" / toolchain_version(source) / "helper.mjs"
    assert _installs(calls) == 1
    assert _leftovers(cache) == [toolchain_version(source)]


def test_given_npm_fails_should_name_host_and_code_and_leave_nothing(tools, tmp_path, source):
    tools(exit=1, output="npm error code ECONNREFUSED\nnpm error request to https://me:s3cret@npm.example.com/x failed",
          registry="https://me:s3cret@npm.example.com/npm/")
    cache = tmp_path / "cache"

    with pytest.raises(HelperUnavailableError) as raised:
        ensure_toolchain(cache, source)

    message = str(raised.value)
    assert message.startswith("npm couldn't install fab-test's Node helper from npm.example.com (ECONNREFUSED);")
    assert "s3cret" not in message
    assert "npm ci" not in message
    assert _leftovers(cache) == []


def test_given_npm_times_out_should_say_so_and_leave_nothing(tools, tmp_path, source, monkeypatch):
    """The one mock here: a 300-second timeout shortened to 1 (a clock); npm itself is a real process."""
    monkeypatch.setattr(helper, "_INSTALL_TIMEOUT", 1)
    tools(sleep=3)
    cache = tmp_path / "cache"

    with pytest.raises(HelperUnavailableError, match=r"^npm took over 1s .* from registry\.npmjs\.org"):
        ensure_toolchain(cache, source)
    assert _leftovers(cache) == []


def test_given_another_run_installs_first_should_keep_its_copy(tools, tmp_path, source):
    cache = tmp_path / "cache"
    target = cache / "fabric-app-toolchain" / toolchain_version(source)
    tools(other_run_wins=str(target))

    ensure_toolchain(cache, source)

    assert (target / "winner").is_file()
    assert _leftovers(cache) == [target.name]


def test_given_a_cache_it_cannot_write_should_name_the_folder(tools, tmp_path, source):
    tools()
    blocked = tmp_path / "blocked"
    blocked.write_text("a file where the cache folder should be", encoding="utf-8")

    with pytest.raises(HelperUnavailableError, match=r"^fab-test couldn't write its tool cache in .*blocked"):
        ensure_toolchain(blocked, source)


def test_given_an_incomplete_folder_should_install_again(tools, tmp_path, source):
    cache = tmp_path / "cache"
    target = cache / "fabric-app-toolchain" / toolchain_version(source)
    (target / "node_modules").mkdir(parents=True)
    calls = tools()

    ensure_toolchain(cache, source)

    assert _installs(calls) == 1
    assert (target / ".fab-test-complete").is_file()


def test_given_no_files_should_not_start_node(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))

    assert measure([], tmp_path) == {}


def test_given_node_is_missing_at_run_time_should_say_so(tmp_path):
    with pytest.raises(HelperUnavailableError, match=r"^fab-test couldn't start Node\.js \("):
        run_helper(str(tmp_path / "no-node"), tmp_path / "helper.mjs", [tmp_path / "a.ts"])


@pytest.mark.skipif(NO_NODE, reason="Node.js isn't installed")
@pytest.mark.parametrize(("script", "detail"), [
    ('console.error("boom"); process.exit(1);', "boom"),
    ('process.stdout.write("not json");', "exit 0"),
    ('process.stdout.write(JSON.stringify({version: 2, files: {}}));', "exit 0"),
])
def test_given_the_helper_misbehaves_should_name_the_folder_to_delete(tmp_path, script, detail):
    broken = tmp_path / "tool" / "helper.mjs"
    broken.parent.mkdir()
    broken.write_text(script, encoding="utf-8")

    with pytest.raises(HelperUnavailableError) as raised:
        run_helper(shutil.which("node"), broken, [tmp_path / "a.ts"])

    assert str(raised.value) == f"fab-test's Node helper failed ({detail}); delete {broken.parent} and run again"


# --------------------------------------------------------------------------- #
# The real helper
# --------------------------------------------------------------------------- #


@pytest.fixture(scope="module")
def real_cache(tmp_path_factory):
    return tmp_path_factory.mktemp("tools")


@pytest.mark.skipif(NO_NODE, reason="Node.js isn't installed")
def test_the_real_helper_scores_each_function_at_its_line(real_cache, tmp_path):
    """One entry per function, scored by tsmetrics-core (which counts more than if and ?:); the next test proves
    those scores are aidd's."""
    code = tmp_path / "a.ts"
    code.write_text("export function f(a: number) {\n  if (a > 1) { return a > 2 ? 1 : 2; }\n  return 0;\n}\n"
                    "export const g = () => 1;\n", encoding="utf-8")

    assert measure([code], real_cache) == {code: {"functions": [{"line": 1, "complexity": 5},
                                                                {"line": 5, "complexity": 1}],
                                                  "facts": []}}


@pytest.mark.skipif(NO_NODE, reason="Node.js isn't installed")
def test_the_real_helper_matches_aidd_churn_on_every_fixture_file(real_cache):
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    files = {FIXTURES / relative: expected for relative, expected in golden.items()}

    scores = measure(list(files), real_cache)

    mismatches = {
        path.relative_to(FIXTURES).as_posix(): (found, expected)
        for path, expected in files.items()
        if (found := {"complexity": max([1, *(f["complexity"] for f in scores[path]["functions"])]),
                      "loc": count_lines(path.read_bytes().decode("utf-8"))}) != expected
    }
    assert len(files) == 199
    assert mismatches == {}


def test_given_a_node_planted_in_the_current_folder_should_run_the_one_on_path(tools, tmp_path, source, monkeypatch):
    """Windows looks in the current folder first unless NoDefaultCurrentDirectoryInExePath is set; fab-test never."""
    tools()
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / "node.cmd").write_text("@echo v18.0.0\r\n", encoding="utf-8")
    (checkout / "node").write_text("#!/bin/sh\necho v18.0.0\n", encoding="utf-8")
    (checkout / "node").chmod(0o755)
    monkeypatch.chdir(checkout)
    monkeypatch.delenv("NoDefaultCurrentDirectoryInExePath", raising=False)

    node, _helper = ensure_toolchain(tmp_path / "cache", source)

    assert Path(node).parent == tmp_path / "bin"

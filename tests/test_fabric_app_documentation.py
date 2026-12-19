"""Documentation for all three callers (Fabric App Static Analysis epic, Documentation task).

A human reads the README, a pipeline author QUICK-VALIDATION and the snippets, an agent the skill. Each must
learn the same three things: why the checks matter, what fabric-app gives them, and that a pass is necessary,
not sufficient. docs/FABRIC-APP-RULES.md says each at length and is generated from the rule catalog, so its
rule table and source links can't drift.

    pytest -m fab_test tests/test_fabric_app_documentation.py
"""

import importlib.util
import json
from pathlib import Path

import pytest
import yaml

from fab_test import __version__
from fab_test.scripts import _fabric_app_budgets

_ROOT = Path(__file__).resolve().parent.parent
_DOC = _ROOT / "docs" / "FABRIC-APP-RULES.md"
_README = _ROOT / "README.md"
_QUICK_VALIDATION = _ROOT / "docs" / "QUICK-VALIDATION.md"
_SKILL_DIR = _ROOT / ".github" / "skills" / "fab-test"
_CATALOG = _ROOT / "src" / "fab_test" / "metadata" / "rules" / "fabric-app-rules.json"
_GITHUB_SNIPPET = _ROOT / "docs" / "examples" / "github-actions" / "fabric-app.yml"
_AZURE_SNIPPET = _ROOT / "docs" / "examples" / "azure-devops" / "fabric-app.yml"
_DOC_LINK = "docs/FABRIC-APP-RULES.md"

pytestmark = pytest.mark.fab_test


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _skill_text() -> str:
    """The whole skill, main file and references: an agent reads the directory."""
    parts = [_read(_SKILL_DIR / "SKILL.md")]
    parts.extend(_read(p) for p in sorted((_SKILL_DIR / "references").glob("*.md")))
    return "\n".join(parts)


def _callers() -> list[tuple[str, str]]:
    return [("README.md", _read(_README)), ("QUICK-VALIDATION.md", _read(_QUICK_VALIDATION)),
            ("skill", _skill_text())]


def _rules() -> list[dict]:
    return json.loads(_read(_CATALOG))["rules"]


def _generator():
    spec = importlib.util.spec_from_file_location("gen", _ROOT / "tools" / "generate_fabric_app_rules_doc.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    return gen


# --- The rule reference --------------------------------------------------------------------------------------- #

def test_the_rule_reference_is_generated_from_the_catalog():
    """A hand edit, or a catalog change without regenerating, fails here
    (python tools/generate_fabric_app_rules_doc.py)."""
    assert _read(_DOC) == _generator().render()


def test_the_reference_opens_with_why_then_what_it_gives_then_its_limits():
    headings = [line for line in _read(_DOC).splitlines() if line.startswith("## ")]
    expected = ["## Why these checks matter", "## What `fabric-app` gives you",
                "## A pass is a floor, not a verdict", "## Practices still required"]
    assert headings[:4] == expected


def test_why_it_matters_names_the_signed_in_users_identity_and_vites_inlining():
    why = _section("## Why these checks matter")
    assert "signed-in user" in why
    assert "VITE_" in why


def test_what_it_gives_you_names_each_promise():
    gives = _section("## What `fabric-app` gives you")
    for promise in ("no sign-in", "same verdict", "CON-04", "CON-08", "never a false pass"):
        assert promise in gives, promise


def test_the_floor_section_names_what_static_checks_cannot_judge():
    floor = _section("## A pass is a floor, not a verdict")
    for limit in ("business logic", "authorization", "row-level security", "test coverage", "performance"):
        assert limit in floor, limit


def test_the_practices_section_names_review_of_ai_generated_code():
    practices = _section("## Practices still required").lower()
    for practice in ("tests first", "review", "ai-generated", "threat model", "upgrade"):
        assert practice in practices, practice


def test_the_reference_explains_no_allowlist_project_code_and_unapplied():
    text = _read(_DOC)
    assert "## Why there is no allowlist" in text
    assert "## What `fabric-app` runs" in text
    assert "## When a check can't run: `APP.unapplied`" in text
    assert "contents: read" in text


@pytest.mark.parametrize("rule", [r for r in _rules() if r.get("status", "active") == "active"], ids=lambda r: r["id"])
def test_every_active_rule_is_in_the_table_with_its_fix_and_a_source(rule):
    row = next(line for line in _read(_DOC).splitlines() if line.startswith(f"| {rule['id']} |"))
    assert rule["description"].split(":")[0][:40] in row
    assert "](http" in row


def test_the_reference_never_mentions_aidd():
    """AIDD is how fab-test is built, not something a Fabric App developer needs to know (user, 2026-12-18)."""
    assert "aidd" not in _read(_DOC).lower()


def test_the_reference_says_how_its_rules_are_written():
    written = _section("## How the rules are written")
    for word in ("Disallow", "Require", "Enforce", "why"):
        assert word in written, word


def test_every_catalog_rule_cites_a_source():
    """The epic: every rule has a source link, so a finding can say where its rule comes from."""
    assert [r["id"] for r in _rules() if not r.get("source_urls")] == []


@pytest.mark.parametrize("rule", _rules(), ids=lambda r: r["id"])
def test_every_rule_name_is_an_instruction_in_eslints_terms(rule):
    """ESLint starts every rule description with Disallow, Require or Enforce. A name that states the result
    ("A lockfile exists") reads as a pass even on a failing row."""
    assert rule["name"].split()[0] in {"Disallow", "Require", "Enforce"}, rule["name"]


@pytest.mark.parametrize("rule", _rules(), ids=lambda r: r["id"])
def test_every_rule_description_opens_with_why_not_with_the_fix(rule):
    """As BPA's descriptions do: the reason the practice helps comes first, then what to change."""
    fixes = {"Disallow", "Require", "Enforce", "Set", "Use", "Declare", "Remove", "Write", "List", "Run",
             "Keep", "Pin", "Add", "Call", "Commit", "Give", "Turn", "Read", "Render", "Bump", "Allow", "No"}
    assert rule["description"].split()[0] not in fixes, rule["description"]


@pytest.mark.parametrize("rule", _rules(), ids=lambda r: r["id"])
def test_no_rule_name_or_description_mentions_aidd(rule):
    """A Fabric App developer needn't know AI-driven development to read a rule."""
    assert "aidd" not in f"{rule['name']} {rule['description']}".lower()


def test_no_rule_cites_a_vendor_the_project_never_cites():
    urls = [u for r in _rules() for u in r.get("source_urls", [])]
    assert not [u for u in urls if "databricks" in u or "palantir" in u]


def test_every_source_link_has_a_readable_title():
    """The table shows each link's title, not its URL; a new link without one fails here."""
    gen = _generator()
    missing = sorted({u for r in _rules() for u in r.get("source_urls", []) if u not in gen.TITLES})
    assert missing == []


def test_the_react_note_links_the_reference():
    assert "FABRIC-APP-RULES.md#react-components-and-bud-03" in _fabric_app_budgets._REACT_NOTE
    assert "## React components and BUD-03" in _read(_DOC)


# --- The three callers ---------------------------------------------------------------------------------------- #

@pytest.mark.parametrize("doc", _callers(), ids=lambda d: d[0])
def test_every_caller_knows_the_command_and_links_the_reference(doc):
    _name, text = doc
    assert "fab-test fabric-app" in text
    assert _DOC_LINK in text


@pytest.mark.parametrize("doc", _callers(), ids=lambda d: d[0])
def test_every_caller_is_told_a_pass_is_necessary_not_sufficient(doc):
    _name, text = doc
    assert "necessary, not sufficient" in text
    assert "signed-in user" in text


def test_the_agent_skill_carries_a_sudolang_contract_for_fabric_app():
    text = _skill_text()
    assert "FabricApp {" in text
    assert "APP.unapplied" in text
    assert "FAB_TEST_ENABLE_FABRIC_APP" in text


def test_the_skill_names_fabric_app_in_its_subcommand_list():
    assert "fab-test fabric-app" in _read(_SKILL_DIR / "SKILL.md")


def test_third_party_names_the_tool_cache_and_the_projects_own_tools():
    text = _read(_ROOT / "THIRD-PARTY.md")
    assert "into `.fab-test-tools/`" not in text  # the helper moved to the per-user tool cache
    assert "per-user tool cache" in text
    for tool in ("TypeScript", "ESLint", "Biome"):
        assert tool in text


def test_the_schema_points_at_the_reference():
    schema = json.loads(_read(_ROOT / "src" / "fab_test" / "schemas" / "fab-test.schema.json"))
    assert _DOC_LINK in schema["properties"]["fabric_app"]["description"]


# --- Pipeline snippets ---------------------------------------------------------------------------------------- #

def test_the_github_snippet_runs_on_pull_requests_with_a_read_only_token_and_no_secrets():
    text = _read(_GITHUB_SNIPPET)
    workflow = yaml.safe_load(text)
    assert "pull_request" in workflow[True]  # PyYAML reads the bare key `on` as True
    assert workflow["permissions"] == {"contents": "read"}
    assert "secrets." not in text
    steps = " ".join(str(step.get("run", "")) for step in workflow["jobs"]["fabric-app"]["steps"])
    assert steps.index("npm ci") < steps.index("fab-test fabric-app")


def test_the_azure_snippet_runs_on_pull_requests_with_no_secrets():
    text = _read(_AZURE_SNIPPET)
    pipeline = yaml.safe_load(text)
    assert pipeline["trigger"] == "none"
    assert "pr" in pipeline
    assert "System.AccessToken" not in text
    assert "group:" not in text
    steps = " ".join(str(step.get("script", "")) for step in pipeline["steps"])
    assert steps.index("npm ci") < steps.index("fab-test fabric-app")


@pytest.mark.parametrize("snippet", [_GITHUB_SNIPPET, _AZURE_SNIPPET], ids=lambda p: p.parent.name)
def test_each_snippet_installs_this_version_and_turns_the_preview_on(snippet):
    text = _read(snippet)
    assert f'cft-fab-test=={__version__}' in text
    assert "FAB_TEST_ENABLE_FABRIC_APP" in text
    assert "--base-ref" in text


def _section(heading: str) -> str:
    text = _read(_DOC)
    start = text.index(heading) + len(heading)
    end = text.find("\n## ", start)
    return text[start:end if end != -1 else None]

"""Documentation for all three callers (sqldb-t-test epic, Document All Three Callers And Skills).

Mirrors tests/test_notebook_documentation.py: a human reads README.md and
docs/, a pipeline author reads docs/QUICK-VALIDATION.md and docs/examples/,
and an agent reads the fab-test skill. A fact missing from one of them is
documented for only part of the audience.

    pytest tests/test_sqldb_test_documentation.py
"""

import re
from pathlib import Path

import pytest

from fab_test import __version__
from fab_test.scripts import _sqldb_parser
from fab_test.scripts._sqldb_settings import DEFAULTS, ENV_VARS

pytestmark = pytest.mark.sqldb_test

_ROOT = Path(__file__).resolve().parent.parent
_SKILL_DIR = _ROOT / ".github" / "skills" / "fab-test"
_UPSTREAM_SKILL = "https://github.com/uratol/t-test/blob/master/.github/skills/t-test/SKILL.md"
_EXAMPLES = [_ROOT / "docs" / "examples" / "github-actions" / "sqldb-tests.yml",
             _ROOT / "docs" / "examples" / "azure-devops" / "sqldb-tests.yml"]
_LINUX_LIBRARIES = "libltdl7 libkrb5-3 libgssapi-krb5-2"  # the driver's Ubuntu packages (Microsoft Learn)
_RULES = sorted(set(re.findall(r'"(TTEST-[A-Z]+)"', "".join(
    (_ROOT / "src" / "fab_test" / "scripts" / name).read_text(encoding="utf-8")
    for name in ("invoke_sqldb_test.py",)))))


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _skill_text() -> str:
    """The whole skill: the main file and every reference file."""
    return "\n".join([_read(_SKILL_DIR / "SKILL.md"),
                      *(_read(path) for path in sorted((_SKILL_DIR / "references").glob("*.md")))])


def _caller_docs() -> list[tuple[str, str]]:
    return [("README.md", _read(_ROOT / "README.md")),
            ("QUICK-VALIDATION.md", _read(_ROOT / "docs" / "QUICK-VALIDATION.md")),
            ("skill", _skill_text())]


def _section(text: str, heading: str) -> str:
    start = text.index(heading)
    end = text.find("\n### ", start + len(heading))
    return text[start:end if end != -1 else None]


def _options(parser) -> set[str]:
    return {option for action in parser._actions for option in action.option_strings if option.startswith("--")}


@pytest.mark.parametrize("fact", ["fab-test sqldb-test", "FAB_TEST_ENABLE_SQLDB_TEST=1", "procedures init",
                                  "T-TEST", _LINUX_LIBRARIES])
def test_given_each_caller_doc_should_name_the_fact(fact):
    missing = [name for name, text in _caller_docs() if fact not in text]

    assert missing == [], f"{fact!r} is missing from {missing}"


def test_given_the_run_and_init_flags_should_document_each_in_flags_md(monkeypatch):
    run, common = _subcommand(monkeypatch, "sqldb-test"), _subcommand(monkeypatch, "rdl")
    verbs = next(action.choices for action in _sqldb_parser.procedures_parser()._actions
                 if getattr(action, "choices", None) and "init" in action.choices)
    init = verbs["init"]
    section = _section(_read(_SKILL_DIR / "references" / "flags.md"), "### sqldb-test")

    own = (_options(run) - _options(common)) | ((_options(init) | _options(verbs["lint"])) - {"--help"})
    missing = sorted(flag for flag in own if f"`{flag}" not in section)

    assert missing == [], f"flags.md's sqldb-test section lacks {missing}"


def _subcommand(monkeypatch, command: str):
    """The real CLI's parser for one subcommand: sqldb-test is registered only while its flag is on."""
    from fab_test.scripts import _feature_flags
    from fab_test.scripts.fab_test_parser import build_parser

    monkeypatch.setenv(_feature_flags.env_var("sqldb_test"), "1")
    return next(action.choices[command] for action in build_parser()._actions
                if getattr(action, "choices", None) and command in action.choices)


def test_given_every_finding_rule_should_explain_it_in_the_skill():
    skill = _skill_text()

    assert len(_RULES) >= 7
    assert [rule for rule in _RULES if rule not in skill] == []


def test_given_each_setting_should_document_its_config_key_and_environment_variable():
    configuration = _read(_SKILL_DIR / "references" / "configuration.md")

    missing = [name for key in DEFAULTS for name in (key, ENV_VARS[key]) if name not in configuration]

    assert missing == []


def test_given_agents_that_write_tests_should_point_to_upstreams_skill_and_the_sqldb_skills():
    reference = _read(_SKILL_DIR / "references" / "sqldb-test.md")

    assert _UPSTREAM_SKILL in reference
    assert [name for name in ("sqldb-authoring-cli", "sqldb-consumption-cli", "sqldb-operations-cli")
            if name not in reference] == []
    assert "references/sqldb-test.md" in _read(_SKILL_DIR / "SKILL.md")


@pytest.mark.parametrize("example", _EXAMPLES, ids=lambda path: path.parent.name)
def test_given_a_pipeline_example_should_check_then_run_with_the_pinned_version(example):
    text = _read(example)

    assert f'cft-fab-test[sqldb]=={__version__}' in text
    assert "ubuntu-latest" not in text or text.index(_LINUX_LIBRARIES) < text.index("pip install")
    assert "FAB_TEST_ENABLE_SQLDB_TEST" in text
    assert text.index("sqldb-test procedures init") < text.index("fab-test sqldb-test --")
    assert "--dry-run" in text.split("fab-test sqldb-test --")[0]

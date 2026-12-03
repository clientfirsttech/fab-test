"""Tests for `fab-test skill`, against the shared CLI conventions' C6.1.

Bare `fab-test skill` lists the main skill and its reference topics;
`fab-test skill NAME` prints one. `--install HARNESS` writes the whole
component set (SKILL.md plus references/*.md) for `claude` or `agents`, each
file marked `<!-- Installed by fab-test skill vX -->`; `--show` reports a
C6.1.4 state per harness; `--uninstall` removes only marked installs, for
every harness or one. The console-script contract (forms, the `skills`
alias, exit codes) is pinned by test_skill_command_contract.py.
"""

from __future__ import annotations

import argparse
import json

import pytest

from fab_test import __version__
from fab_test.scripts import _skill_harness as harness_module
from fab_test.scripts import fab_test_skill as skill_module

pytestmark = pytest.mark.fab_test

_MARKER = f"<!-- Installed by fab-test skill v{__version__} -->"
_OLD_DESCRIPTION = "fab-test CLI reference for running Fabric artifact analyzers locally (fab-test 0.0.1)."


def _args(**overrides) -> argparse.Namespace:
    defaults = {
        "output_format": "text",
        "install": None,
        "show": False,
        "uninstall": False,
        "list": False,
        "dry_run": False,
        "force": False,
        "name": None,
    }
    defaults.update(overrides)
    return argparse.Namespace(**defaults)


def _write_skill_dir(root):
    skill_dir = root / ".fab-test" / "skill"
    (skill_dir / "references").mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: fab-test\ndescription: fab-test CLI reference for running Fabric artifact analyzers "
        f"locally (fab-test {__version__}). Use it.\n---\nbody\n\n"
        "## Reference files\n\n"
        "| File | Read it when... |\n"
        "|------|------------------|\n"
        "| [references/flags.md](references/flags.md) | You need the full flag table |\n",
        encoding="utf-8",
    )
    (skill_dir / "references" / "flags.md").write_text("# Flags\ncontent\n", encoding="utf-8")
    return skill_dir


@pytest.fixture(autouse=True)
def _repo_root(tmp_path, monkeypatch):
    """A repo with a two-file skill resource (main + one reference), so every
    test exercises the multi-file path without this repo's real skill."""
    monkeypatch.setattr(skill_module, "REPO_ROOT", tmp_path)
    _write_skill_dir(tmp_path)
    return tmp_path


def _json_run(capsys, **overrides) -> tuple[int, dict]:
    capsys.readouterr()
    exit_code = skill_module._skill(_args(output_format="json", **overrides))
    return exit_code, json.loads(capsys.readouterr().out)


def _actions(payload) -> dict[str, str]:
    return {f"{row['harness']}:{row['path']}": row["action"] for row in payload["files"]}


def _states(capsys) -> dict[str, str]:
    _, payload = _json_run(capsys, show=True)
    assert payload["version"] == __version__
    states = {}
    for row in payload["harnesses"]:
        states[row["harness"] + ("/legacy" if row["state"] == "legacy" else "")] = row["state"]
    return states


def _write_legacy_instructions(root, description=_OLD_DESCRIPTION):
    legacy = root / ".github" / "instructions" / "fab-test"
    (legacy / "references").mkdir(parents=True)
    (legacy / "fab-test.instructions.md").write_text(
        f'---\napplyTo: "**"\ndescription: "{description}"\n---\nbody\n', encoding="utf-8"
    )
    (legacy / "references" / "flags.md").write_text("# Flags\nold\n", encoding="utf-8")
    return legacy


# --------------------------------------------------------------------------- listing and printing


def test_given_bare_skill_json_should_list_every_skill_and_topic_with_the_version(capsys):
    exit_code, payload = _json_run(capsys)

    assert exit_code == 0
    assert payload["version"] == __version__
    assert [row["name"] for row in payload["skills"]] == ["fab-test", "flags"]
    assert payload["skills"][1]["description"] == "You need the full flag table"
    assert payload["skills"][1]["source_path"].endswith("flags.md")


def test_given_list_should_print_names_only_one_per_line(capsys):
    exit_code = skill_module._skill(_args(list=True))

    assert exit_code == 0
    assert capsys.readouterr().out == "fab-test\nflags\n"


def test_given_list_json_should_print_the_list_document(capsys):
    exit_code, payload = _json_run(capsys, list=True)

    assert exit_code == 0
    assert [row["name"] for row in payload["skills"]] == ["fab-test", "flags"]


@pytest.mark.parametrize(
    ("name", "source_end", "content"),
    [("fab-test", "SKILL.md", "name: fab-test"), ("flags", "flags.md", "# Flags")],
)
def test_given_a_name_json_should_print_version_name_source_and_content(capsys, name, source_end, content):
    exit_code, payload = _json_run(capsys, name=name)

    assert exit_code == 0
    assert (payload["version"], payload["name"]) == (__version__, name)
    assert payload["source_path"].endswith(source_end)
    assert content in payload["content"]


def test_given_an_unknown_name_should_exit_2_listing_the_valid_names(capsys):
    exit_code = skill_module._skill(_args(name="flag"))

    assert exit_code == 2
    assert "unknown skill 'flag' -- available: fab-test, flags" in capsys.readouterr().err


# --------------------------------------------------------------------------- install


def test_given_install_claude_should_write_marked_files_without_a_version_in_the_description(_repo_root, capsys):
    exit_code, payload = _json_run(capsys, install="claude")

    assert exit_code == 0
    base = _repo_root / ".claude" / "skills" / "fab-test"
    main = (base / "SKILL.md").read_text(encoding="utf-8")
    frontmatter, _, body = main.partition("\n---\n")
    assert "description: fab-test CLI reference for running Fabric artifact analyzers locally. Use it." in frontmatter
    assert f"fab-test {__version__}" not in frontmatter
    assert body.startswith(_MARKER + "\nbody\n")
    assert (base / "references" / "flags.md").read_text(encoding="utf-8") == f"{_MARKER}\n# Flags\ncontent\n"
    assert payload["version"] == __version__
    assert payload["dry_run"] is False
    assert sorted(_actions(payload).values()) == ["create", "create"]
    assert {row["harness"] for row in payload["files"]} == {"claude"}


def test_given_install_agents_should_write_the_same_files_under_agents_skills(_repo_root, capsys):
    skill_module._skill(_args(install="claude"))
    exit_code = skill_module._skill(_args(install="agents"))

    assert exit_code == 0
    claude = _repo_root / ".claude" / "skills" / "fab-test"
    agents = _repo_root / ".agents" / "skills" / "fab-test"
    for relative in ("SKILL.md", "references/flags.md"):
        assert (agents / relative).read_text(encoding="utf-8") == (claude / relative).read_text(encoding="utf-8")
    assert not (_repo_root / ".github" / "instructions").exists()


@pytest.mark.parametrize(
    ("typed", "expected"),
    [("claude", "claude"), ("agents", "agents"), ("copilot", "agents"),
     ("cursor", "agents"), ("windsurf", "agents"), ("devin", "agents")],
)
def test_given_a_harness_or_its_alias_should_resolve_to_the_harness(typed, expected):
    assert harness_module.harness_name(typed) == expected


def test_given_an_unknown_harness_should_name_the_valid_ones():
    with pytest.raises(argparse.ArgumentTypeError, match=r"unknown harness 'claud' -- choose from claude, agents"):
        harness_module.harness_name("claud")


def test_given_a_second_install_should_report_every_file_unchanged(capsys):
    skill_module._skill(_args(install="claude"))

    exit_code, payload = _json_run(capsys, install="claude")

    assert exit_code == 0
    assert sorted(_actions(payload).values()) == ["unchanged", "unchanged"]


def test_given_dry_run_should_report_the_actions_and_write_nothing(_repo_root, capsys):
    exit_code, payload = _json_run(capsys, install="claude", dry_run=True)

    assert exit_code == 0
    assert payload["dry_run"] is True
    assert sorted(_actions(payload).values()) == ["create", "create"]
    assert not (_repo_root / ".claude").exists()


def test_given_an_unmarked_differing_file_should_preserve_it_and_exit_1(_repo_root, capsys):
    target = _repo_root / ".claude" / "skills" / "fab-test" / "SKILL.md"
    target.parent.mkdir(parents=True)
    target.write_text("someone else's content", encoding="utf-8")

    exit_code, payload = _json_run(capsys, install="claude")

    assert exit_code == 1
    assert target.read_text(encoding="utf-8") == "someone else's content"
    assert _actions(payload)[f"claude:{target}"] == "preserve"


def test_given_a_customized_copy_of_this_version_should_preserve_it(_repo_root, capsys):
    skill_module._skill(_args(install="claude"))
    target = _repo_root / ".claude" / "skills" / "fab-test" / "references" / "flags.md"
    target.write_text(f"{_MARKER}\n# My own flags\n", encoding="utf-8")

    exit_code, payload = _json_run(capsys, install="claude")

    assert exit_code == 1
    assert _actions(payload)[f"claude:{target}"] == "preserve"
    assert target.read_text(encoding="utf-8") == f"{_MARKER}\n# My own flags\n"


def test_given_a_copy_an_older_version_marked_should_update_it_without_force(_repo_root, capsys):
    skill_module._skill(_args(install="claude"))
    base = _repo_root / ".claude" / "skills" / "fab-test"
    for path in (base / "SKILL.md", base / "references" / "flags.md"):
        older = path.read_text(encoding="utf-8").replace(f"v{__version__}", "v0.0.1")
        path.write_text(older + "old\n", encoding="utf-8")

    exit_code, payload = _json_run(capsys, install="claude")

    assert exit_code == 0
    assert sorted(_actions(payload).values()) == ["update", "update"]
    assert _MARKER in (base / "SKILL.md").read_text(encoding="utf-8")


def test_given_an_install_with_the_old_description_version_should_be_outdated_and_updated(_repo_root, capsys):
    base = _repo_root / ".claude" / "skills" / "fab-test"
    (base / "references").mkdir(parents=True)
    main = base / "SKILL.md"
    main.write_text(f"---\nname: fab-test\ndescription: {_OLD_DESCRIPTION}\n---\nbody\n", encoding="utf-8")
    (base / "references" / "flags.md").write_text("# Flags\nold\n", encoding="utf-8")

    assert _states(capsys)["claude"] == "outdated"
    exit_code, payload = _json_run(capsys, install="claude")

    assert exit_code == 0
    assert sorted(_actions(payload).values()) == ["update", "update"]


def test_given_force_should_overwrite_an_unmarked_differing_file(_repo_root, capsys):
    target = _repo_root / ".claude" / "skills" / "fab-test" / "SKILL.md"
    target.parent.mkdir(parents=True)
    target.write_text("stale content", encoding="utf-8")

    exit_code, payload = _json_run(capsys, install="claude", force=True)

    assert exit_code == 0
    assert _actions(payload)[f"claude:{target}"] == "update"
    assert _MARKER in target.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- show


def test_given_nothing_installed_show_should_report_not_installed_per_harness(capsys):
    assert _states(capsys) == {"claude": "not-installed", "agents": "not-installed"}


def test_given_an_install_show_should_report_current_then_outdated_after_an_edit(_repo_root, capsys):
    skill_module._skill(_args(install="agents"))
    assert _states(capsys)["agents"] == "current"

    reference = _repo_root / ".agents" / "skills" / "fab-test" / "references" / "flags.md"
    reference.write_text(reference.read_text(encoding="utf-8") + "edited\n", encoding="utf-8")

    assert _states(capsys)["agents"] == "outdated"


def test_given_an_unmarked_skill_folder_show_should_report_foreign(_repo_root, capsys):
    target = _repo_root / ".claude" / "skills" / "fab-test" / "SKILL.md"
    target.parent.mkdir(parents=True)
    target.write_text("---\nname: fab-test\ndescription: mine\n---\n", encoding="utf-8")

    assert _states(capsys)["claude"] == "foreign"


def test_given_show_text_should_print_one_line_per_harness(capsys):
    skill_module._skill(_args(show=True))

    lines = capsys.readouterr().out.splitlines()
    assert [line.split()[:2] for line in lines] == [["claude:", "not-installed"], ["agents:", "not-installed"]]


# --------------------------------------------------------------------------- legacy Copilot instructions


def test_given_an_old_copilot_instructions_install_show_should_report_it_legacy(_repo_root, capsys):
    legacy = _write_legacy_instructions(_repo_root)

    _, payload = _json_run(capsys, show=True)

    assert {"harness": "agents", "path": str(legacy), "state": "legacy"} in payload["harnesses"]


def test_given_an_unowned_instructions_folder_should_neither_report_nor_remove_it(_repo_root, capsys):
    legacy = _write_legacy_instructions(_repo_root, description="my own Copilot instructions")

    assert "agents/legacy" not in _states(capsys)
    exit_code, payload = _json_run(capsys, uninstall=True)

    assert (exit_code, payload["files"]) == (0, [])
    assert (legacy / "fab-test.instructions.md").is_file()


def test_given_a_legacy_install_install_should_name_it(_repo_root, capsys):
    legacy = _write_legacy_instructions(_repo_root)

    skill_module._skill(_args(install="agents"))

    out = capsys.readouterr().out
    assert f"legacy: {legacy}" in out
    assert "fab-test skill --uninstall --install agents" in out


def test_given_a_legacy_install_uninstall_should_remove_it(_repo_root, capsys):
    legacy = _write_legacy_instructions(_repo_root)

    exit_code, payload = _json_run(capsys, uninstall=True, install="agents")

    assert exit_code == 0
    assert set(_actions(payload).values()) == {"remove"}
    assert len(payload["files"]) == 2
    assert not legacy.exists()


# --------------------------------------------------------------------------- uninstall


def test_given_bare_uninstall_should_remove_every_harness(_repo_root, capsys):
    skill_module._skill(_args(install="claude"))
    skill_module._skill(_args(install="agents"))

    exit_code, payload = _json_run(capsys, uninstall=True)

    assert exit_code == 0
    assert {row["harness"] for row in payload["files"]} == {"claude", "agents"}
    assert set(_actions(payload).values()) == {"remove"}
    assert not (_repo_root / ".claude").exists()
    assert not (_repo_root / ".agents").exists()


def test_given_uninstall_should_keep_a_parent_folder_that_holds_something_else(_repo_root, capsys):
    skill_module._skill(_args(install="claude"))
    own_skill = _repo_root / ".claude" / "skills" / "mine" / "SKILL.md"
    own_skill.parent.mkdir()
    own_skill.write_text("mine", encoding="utf-8")

    skill_module._skill(_args(uninstall=True))

    assert not (_repo_root / ".claude" / "skills" / "fab-test").exists()
    assert own_skill.read_text(encoding="utf-8") == "mine"


def test_given_uninstall_with_one_harness_should_leave_the_other(_repo_root, capsys):
    skill_module._skill(_args(install="claude"))
    skill_module._skill(_args(install="agents"))

    exit_code, payload = _json_run(capsys, uninstall=True, install="claude")

    assert exit_code == 0
    assert {row["harness"] for row in payload["files"]} == {"claude"}
    assert not (_repo_root / ".claude" / "skills" / "fab-test").exists()
    assert (_repo_root / ".agents" / "skills" / "fab-test" / "SKILL.md").is_file()


def test_given_an_unmarked_install_uninstall_should_refuse_and_exit_1(_repo_root, capsys):
    target = _repo_root / ".claude" / "skills" / "fab-test" / "SKILL.md"
    target.parent.mkdir(parents=True)
    target.write_text("not a fab-test skill file", encoding="utf-8")

    exit_code, payload = _json_run(capsys, uninstall=True)

    assert exit_code == 1
    assert payload["files"] == [{"harness": "claude", "path": str(target), "action": "refuse"}]
    assert target.is_file()


def test_given_uninstall_dry_run_should_report_removals_and_delete_nothing(_repo_root, capsys):
    skill_module._skill(_args(install="claude"))

    exit_code, payload = _json_run(capsys, uninstall=True, dry_run=True)

    assert exit_code == 0
    assert payload["dry_run"] is True
    assert set(_actions(payload).values()) == {"remove"}
    assert (_repo_root / ".claude" / "skills" / "fab-test" / "SKILL.md").is_file()


def test_given_nothing_installed_uninstall_should_say_so_and_exit_0(capsys):
    exit_code = skill_module._skill(_args(uninstall=True))

    assert exit_code == 0
    assert "nothing to remove" in capsys.readouterr().out


# --------------------------------------------------------------------------- refused combinations


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"show": True, "install": "claude"}, "--show takes no other flag"),
        ({"list": True, "name": "flags"}, "a NAME prints one skill; drop --list"),
        ({"name": "flags", "install": "claude"}, "a NAME prints one skill; drop --install"),
        ({"dry_run": True}, "--dry-run and --force need --install or --uninstall"),
        ({"force": True, "list": True}, "--dry-run and --force need --install or --uninstall"),
    ],
)
def test_given_flags_that_do_not_combine_should_exit_2_naming_why(capsys, overrides, reason):
    exit_code = skill_module._skill(_args(**overrides))

    assert exit_code == 2
    assert reason in capsys.readouterr().err

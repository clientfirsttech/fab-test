"""``fab-test sqldb-test procedures lint``: check the local T-TEST procedures offline (sqldb-t-test epic).

No database and no Fabric call: each ``.SQLDatabase`` folder's ``.sql`` files
are read as Fabric's Git integration writes them, one object per file. A test
procedure must be the file's one ``CREATE``, be named
``[tests].[<schema>.<object>@<case>]`` as T-TEST expects, and test an object the
project defines. Upstream's own tests, which install.sql puts in ``[tests]``,
are named by that script at the reviewed commit and never checked.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from ._authoring_output import level, next_command, print_payload
from ._scan import find_artifact_dirs
from ._tool_cache import user_tool_cache
from ._ttest_run import shipped_tests
from ._ttest_script import TTestScriptError, install_script_at
from .fab_test_registry import discover_artifacts

ITEM_TYPE = "SQLDatabase"
_NAME = r"(\[[^\]]+\]|[\w@.]+)"
_KINDS = r"(TABLE|VIEW|PROC(?:EDURE)?|FUNCTION)"
_CREATE = re.compile(rf"^[ \t]*CREATE\s+(?:OR\s+ALTER\s+)?{_KINDS}\s+{_NAME}\s*\.\s*{_NAME}",
                     re.IGNORECASE | re.MULTILINE)
_TEST_NAME = re.compile(r"^(?P<schema>[^.@]+)\.(?P<object>[^@]+)@(?P<case>.+)$")
_TEST_SCHEMA = "tests"
_SYSTEM_SCHEMAS = frozenset({"sys", "information_schema"})  # tested, never defined in the project


class LintInputError(Exception):
    """Nothing to lint where the caller pointed: exit 2."""


def reviewed_commit() -> str:
    """The T-TEST commit the packaged analyzers.json was reviewed at: the one whose shipped tests lint leaves out.

    Packaged, not overridable: a checkout must not choose which upstream script fab-test trusts.
    """
    analyzers = json.loads((Path(__file__).resolve().parent.parent / "metadata" / "analyzers.json")
                           .read_text(encoding="utf-8"))
    return analyzers["analyzer_registry"]["sqldb_test"]["tool_install"]["version"]


def _bare(part: str) -> str:
    return part[1:-1] if part.startswith("[") and part.endswith("]") else part


def _creates(path: Path) -> list[tuple[str, str, str]]:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    return [(kind.upper(), _bare(schema), _bare(name)) for kind, schema, name in _CREATE.findall(text)]


def _problem(rule: str, folder: Path, path: Path, message: str) -> dict:
    return {"rule": rule, "file": path.relative_to(folder).as_posix(), "message": message}


def _check_test(folder: Path, path: Path, name: str, defined: set[str]) -> dict | None:
    full = f"[{_TEST_SCHEMA}].[{name}]"
    match = _TEST_NAME.match(name)
    if match is None:
        stem = name.split("@")[0]
        example = stem if "." in stem else f"dbo.{stem}"
        return _problem("PROC-NAME", folder, path, f"{full} isn't named [tests].[<schema>.<object>@<case>], so T-TEST "
                        f"can't tell which object it tests: rename it, e.g. [tests].[{example}@<case>]")
    tested = f"{match['schema']}.{match['object']}"
    if match["schema"].lower() not in _SYSTEM_SCHEMAS and tested.lower() not in defined:
        return _problem("PROC-OBJECT", folder, path, f"{full} tests {tested}, which the project doesn't define, so it "
                        "fails once deployed: fix the name, or add the object")
    return None


def _parse_problem(folder: Path, path: Path, creates: list) -> dict | None:
    if len(creates) > 1:
        return _problem("PROC-PARSE", folder, path, f"the file holds {len(creates)} CREATE statements; Fabric's Git "
                        "layout keeps one object per file, so split it")
    if not creates or not creates[0][0].startswith("PROC"):
        return _problem("PROC-PARSE", folder, path, "the file holds no CREATE PROCEDURE; Fabric's Git layout keeps "
                        "one object per file, so add it or delete the file")
    return None


def lint_folder(folder: Path, shipped: frozenset[str]) -> dict:
    """One database folder's result: how many of its own tests were checked, and each problem found."""
    files = {path: _creates(path) for path in sorted(folder.rglob("*.sql"))}
    defined = {f"{schema}.{name}".lower() for creates in files.values() for _kind, schema, name in creates
               if schema.lower() not in {"test", _TEST_SCHEMA}}
    problems, checked = [], 0
    for path, creates in files.items():
        in_tests = path.relative_to(folder).parts[0].lower() == _TEST_SCHEMA
        tests = [name for kind, schema, name in creates if schema.lower() == _TEST_SCHEMA and kind.startswith("PROC")]
        if not (in_tests or tests) or any(f"[{_TEST_SCHEMA}].[{name}]".lower() in shipped for name in tests):
            continue
        checked += 1
        problem = _parse_problem(folder, path, creates) or _check_test(folder, path, tests[0], defined)
        problems += [problem] if problem else []
    name = _display_name(folder)
    return {"database": name, "folder": str(folder), "ok": not problems, "checked": checked, "problems": problems}


def _display_name(folder: Path) -> str:
    try:
        name = json.loads((folder / ".platform").read_text(encoding="utf-8-sig"))["metadata"]["displayName"]
    except (OSError, UnicodeError, ValueError, KeyError, TypeError):
        name = ""
    return name if isinstance(name, str) and name.strip() else folder.name.removesuffix(f".{ITEM_TYPE}")


def _folders(args: argparse.Namespace, target) -> list[Path]:
    root = Path(args.artifact_dir)
    found = (discover_artifacts(root, f"*.{ITEM_TYPE}", target) if target is not None
             else find_artifact_dirs(root, (f".{ITEM_TYPE}",)))
    if not found:
        named = f" matching '{target.raw}'" if target is not None else ""
        raise LintInputError(f"no .{ITEM_TYPE} folder{named} under {root}: pass --artifact-dir or a TARGET")
    return sorted(found)


def _line(result: dict) -> str:
    return f"procedures {'passed' if result['ok'] else 'failed'} e={len(result['problems'])} {result['folder']}"


def _text(payload: dict) -> str:
    lines = []
    for result in payload["procedures"]:
        lines += [_line(result), *(f"  {p['rule']} {p['file']}: {p['message']}" for p in result["problems"])]
    return "\n".join(lines + ([f"Next: {payload['next']}"] if payload["next"] else []))


def lint_main(args: argparse.Namespace, target) -> int:
    """Check every requested database folder; write nothing."""
    try:
        folders = _folders(args, target)
        shipped = shipped_tests(install_script_at(user_tool_cache(), reviewed_commit()).text)
    except LintInputError as exc:
        print(f"  ✗ fab-test sqldb-test procedures lint: {exc}", file=sys.stderr)
        return 2
    except TTestScriptError as exc:
        print(f"  ✗ fab-test sqldb-test procedures lint: {exc}", file=sys.stderr)
        return 127
    results = [lint_folder(folder, shipped) for folder in folders]
    ok = all(result["ok"] for result in results)
    payload = {"ok": ok, "procedures": results, "next": next_command(args, "fab-test sqldb-test") if ok else None}
    print_payload(args, payload, _text, as_line=lambda p: "\n".join(_line(r) for r in p["procedures"]))
    if level(args) == "summary" and args.output_format != "json":
        for result in results:
            for p in result["problems"]:
                print(f"{result['database']}: {p['rule']} {p['file']}: {p['message']}", file=sys.stderr)
    return 0 if ok else 1

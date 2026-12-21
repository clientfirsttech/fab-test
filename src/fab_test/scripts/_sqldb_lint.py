"""``fab-test sqldb-test procedures lint``: check the local T-TEST procedures offline (sqldb-t-test epic).

No database and no Fabric call: each ``.SQLDatabase`` folder's ``.sql`` files
are read as Fabric's Git integration writes them, one object per file. A test
procedure must be the file's one object, be in schema ``[tests]``, name the
object it tests as T-TEST reads ``[tests].[<schema>.<object>@<case>]`` (schema
and case optional, as in T-TEST's ``test.test_procedures`` view), and test an
object the project defines. Upstream's own tests, which install.sql puts in
``[tests]``, are named by that script at the reviewed commit and never checked;
the script is downloaded from GitHub once and kept in the per-user cache.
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
_PART = r'(\[(?:[^\]]|\]\])+\]|"(?:[^"]|"")+"|[\w@#$]+)'
_KINDS = r"(TABLE|VIEW|PROC(?:EDURE)?|FUNCTION|SYNONYM|TYPE|SEQUENCE|TRIGGER)"
_CREATE = re.compile(rf"\bCREATE\s+(?:OR\s+ALTER\s+)?{_KINDS}\s+(?:{_PART}\s*\.\s*)?{_PART}", re.IGNORECASE)
# What T-TEST skips: comments (block comments nest) and string literals; identifiers in [] or "" are kept.
_TOKEN = re.compile(r"\[(?:[^\]]|\]\])*\]|\"(?:[^\"]|\"\")*\"|'(?:[^']|'')*'|--[^\n]*|/\*|\*/|.", re.DOTALL)
_GO = re.compile(r"^[ \t]*GO[ \t]*(?:\d+[ \t]*)?\r?$", re.IGNORECASE | re.MULTILINE)
_DEFAULT_SCHEMA = "dbo"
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
    if part.startswith("[") and part.endswith("]"):
        return part[1:-1].replace("]]", "]")
    if part.startswith('"') and part.endswith('"'):
        return part[1:-1].replace('""', '"')
    return part


def _read(path: Path) -> str:
    """The file's text: UTF-16 when it starts with a UTF-16 BOM (SSMS saves that), else UTF-8."""
    data = path.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    return data.decode("utf-8-sig", errors="replace")


def _code(text: str) -> str:
    """``text`` with comments and string literals blanked, so a CREATE inside them isn't read."""
    out, depth = [], 0
    for piece in _TOKEN.findall(text):
        if piece == "/*":
            depth += 1
        elif piece == "*/" and depth:
            depth -= 1
        elif depth or piece.startswith("--") or (piece.startswith("'") and len(piece) > 1):
            out.append("\n" if "\n" in piece else " ")
        else:
            out.append(piece)
    return "".join(out)


def _creates(path: Path) -> list[tuple[str, str, str]]:
    """Each batch's object: the first CREATE of each batch between GO lines, never one inside a body."""
    objects = []
    for batch in _GO.split(_code(_read(path))):
        match = _CREATE.search(batch)
        if match:
            kind, schema, name = match.groups()
            objects.append((kind.upper(), _bare(schema) if schema else _DEFAULT_SCHEMA, _bare(name)))
    return objects


def _problem(rule: str, folder: Path, path: Path, message: str) -> dict:
    return {"rule": rule, "file": path.relative_to(folder).as_posix(), "message": message}


def _tested(name: str) -> tuple[str | None, str, str | None]:
    """(schema, object, case) as T-TEST's test.test_procedures view reads a test's name: the first '.' before
    the first '@' ends the schema, and the first '@' starts the case; both are optional."""
    stem, at, case = name.partition("@")
    schema, dot, obj = stem.partition(".")
    return (schema, obj, case if at else None) if dot else (None, stem, case if at else None)


def _check_test(folder: Path, path: Path, name: str, defined: set[str]) -> dict | None:
    full = f"[{_TEST_SCHEMA}].[{name}]"
    schema, obj, case = _tested(name)
    if not obj:
        return _problem("PROC-NAME", folder, path, f"{full} names no object before '@', so T-TEST can't tell which "
                        f"object it tests: rename it, e.g. [tests].[{schema or 'dbo'}.<object>@{case or '<case>'}]")
    if schema is not None and schema.lower() in _SYSTEM_SCHEMAS:
        return None
    tested = f"{schema}.{obj}" if schema is not None else obj
    known = tested.lower() in defined if schema is not None else any(
        qualified.split(".", 1)[1] == obj.lower() for qualified in defined)
    if not known:
        return _problem("PROC-OBJECT", folder, path, f"{full} tests {tested}, which the project doesn't define, so it "
                        "fails once deployed: fix the name, or add the object")
    return None


def _outside_tests(folder: Path, path: Path, creates: list) -> dict:
    _kind, schema, name = creates[0]
    return _problem("PROC-NAME", folder, path, f"the file is under tests/ but its procedure [{schema}].[{name}] isn't "
                    f"in schema [{_TEST_SCHEMA}], so T-TEST never runs it: move it to [{_TEST_SCHEMA}], or move the "
                    "file out of tests/")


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
        problem = _parse_problem(folder, path, creates) or (
            _check_test(folder, path, tests[0], defined) if tests else _outside_tests(folder, path, creates))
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

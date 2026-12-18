"""The ``types`` check: the project's own ``tsc`` (Type check task).

A project with references runs ``tsc -b`` in a temporary copy: build mode rejects ``--noEmit`` on Rayfin's
template (TS6310) and otherwise writes ``.tsbuildinfo`` and ``dist`` into the project. The copy's
``node_modules`` folders are mirrored, not copied: each entry links back to the project's, except
workspace packages (npm links them by absolute path), which link to their copies, so ``tsc -b`` builds a
referenced package's declarations inside the copy and its dependents find them. A project without
references runs ``tsc --noEmit -p`` in place, since nothing is emitted there.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from ._fabric_app_node import (
    ToolCheck,
    node,
    project_tool,
    quoted_output,
    relative,
    run_node,
    skip_rows,
    tool_unapplied,
    worst,
)
from ._fabric_app_tsconfig import TsconfigError, reference_graph

CHECK = "types"
_TSC = "typescript/bin/tsc"
# file(line,col): error TS2322: message   -- or, for a project-level error, just: error TS6310: message
_DIAGNOSTIC = re.compile(r"^(?:(?P<file>.+?)\((?P<line>\d+),(?P<col>\d+)\): )?"
                         r"(?P<category>error|warning|message) (?P<code>TS\d+): (?P<message>.*)$")
_SEVERITY = {"error": "error", "warning": "warning", "message": "info"}
_SKIP_COPY = ("node_modules", ".git")


def _link(target: Path, at: Path) -> bool:
    """Link ``at`` to ``target``; True when it is a link. On Windows a folder becomes a junction (no symlink
    privilege needed) and a loose file, such as ``.package-lock.json``, is copied instead."""
    if sys.platform != "win32":
        os.symlink(target, at, target_is_directory=target.is_dir())
        return True
    if target.is_dir():
        import _winapi  # Windows only

        _winapi.CreateJunction(str(target), str(at))
        return True
    shutil.copy2(target, at)
    return False


def _is_link(path: Path) -> bool:
    return path.is_symlink() or (sys.platform == "win32" and path.is_junction())


def _mirror(original: Path, copy: Path, project: Path, project_copy: Path, links: list[Path]) -> None:
    """``copy`` as a folder of links to ``original``'s entries; a scope folder (``@x``) is mirrored too."""
    copy.mkdir()
    for entry in original.iterdir():
        if entry.name.startswith("@") and entry.is_dir() and not _is_link(entry):
            _mirror(entry, copy / entry.name, project, project_copy, links)
            continue
        target = Path(os.path.realpath(entry))
        if target.is_relative_to(project) and not target.is_relative_to(original):
            target = project_copy / target.relative_to(project)  # a workspace package: its copy
        if _link(target, copy / entry.name):
            links.append(copy / entry.name)


@contextmanager
def _copy_of(project: Path) -> Iterator[Path]:
    """A temporary copy of ``project`` with mirrored ``node_modules``; removed afterwards, links first, so
    cleaning up can never reach into the project's own packages."""
    project = Path(os.path.realpath(project))
    root = Path(os.path.realpath(tempfile.mkdtemp(prefix="ft-tsc-")))  # long form: tools echo what they get
    copy = root / project.name
    modules: list[Path] = []

    def ignore(folder: str, names: list[str]) -> set[str]:
        if "node_modules" in names:
            modules.append(Path(folder) / "node_modules")
        return {name for name in names if name in _SKIP_COPY}

    links: list[Path] = []
    try:
        shutil.copytree(project, copy, ignore=ignore, symlinks=True)
        for folder in modules:
            _mirror(folder, copy / folder.relative_to(project), project, copy, links)
        yield copy
    finally:
        for link in reversed(links):
            with contextlib.suppress(OSError):  # a junction is removed with rmdir, which never touches its target
                link.rmdir() if link.is_dir() and not link.is_symlink() else link.unlink()
        if not any(_is_link(link) or link.exists() for link in links):  # never rmtree through a link left behind
            shutil.rmtree(root, ignore_errors=True)


def _project_of(file: str, projects: list[str]) -> str:
    """The project (folder relative to the root, ``.`` for the root) that holds ``file``: the deepest match."""
    owners = [p for p in projects if p == "." or file == p or file.startswith(p + "/")]
    return max(owners, key=lambda p: 0 if p == "." else p.count("/") + 1, default=".")


def _finding(match: re.Match, base: Path) -> dict[str, Any]:
    file = relative(match["file"], base) if match["file"] else "tsconfig.json"
    where = f"{file}:{match['line']}:{match['col']}" if match["line"] else file
    return {"rule": f"tsc:{match['code']}", "severity": _SEVERITY[match["category"]], "object": where,
            "message": match["message"].strip(), "check": CHECK, "_file": file}


def parse_tsc(output: str, base: Path) -> list[dict[str, Any]]:
    """Every diagnostic in ``tsc --pretty false`` output; a message's continuation lines are joined to it."""
    findings: list[dict[str, Any]] = []
    for line in output.splitlines():
        match = _DIAGNOSTIC.match(line.rstrip())
        if match:
            findings.append(_finding(match, base))
        elif findings and line.startswith((" ", "\t")) and line.strip():
            findings[-1]["message"] += " " + line.strip()
    return findings


def _rows(findings: list[dict[str, Any]], projects: list[str]) -> list[dict[str, Any]]:
    rows = []
    for project in projects:
        own = [f for f in findings if _project_of(f["_file"], projects) == project]
        status = worst(own)
        message = (f"type-checked: {len(own)} diagnostic(s)" if own else "type-checked: no errors")
        rows.append({"rule": "tsc", "severity": "", "object": project, "message": message, "status": status,
                     "check": CHECK})
    return rows


def _graph(folder: Path) -> list[str]:
    """Each tsconfig in the reference graph as its folder relative to the project (``.`` for the root)."""
    found = []
    for path in reference_graph(folder):
        try:
            rel = path.parent.resolve().relative_to(folder.resolve()).as_posix()
        except ValueError:
            continue  # a reference outside the project: tsc checks it, but it isn't the project's
        found.append(rel or ".")
    return list(dict.fromkeys(f if f else "." for f in found))


def type_check(folder: Path) -> ToolCheck:
    """``tsc`` over ``folder``'s tsconfig reference graph: one finding per diagnostic, one row per project."""
    try:
        projects = _graph(folder)
    except TsconfigError as exc:
        return ToolCheck([], skip_rows("tsc", ["."], f"not type-checked: {exc}", CHECK))
    references = len(projects) > 1
    node_path = node()
    tsc = project_tool(folder, folder, _TSC)
    reason = ("Node isn't installed, so the project's tsc can't run; install Node (https://nodejs.org)"
              if node_path is None else
              f"typescript isn't in the project's node_modules; run npm ci in {folder}" if tsc is None else "")
    if reason:
        return ToolCheck([tool_unapplied(["the type check"], "tsc", reason, CHECK)],
                         skip_rows("tsc", projects, reason, CHECK))
    if references:
        with _copy_of(folder) as copy:
            script = copy / tsc.resolve().relative_to(folder.resolve())
            process = run_node(node_path, script, ["-b", "--pretty", "false"], copy)
            findings = parse_tsc(process.stdout, copy)
    else:
        process = run_node(node_path, tsc, ["--noEmit", "-p", "tsconfig.json", "--pretty", "false"], folder)
        findings = parse_tsc(process.stdout, folder)
    if process.returncode != 0 and not findings:
        failure = {"rule": "tsc", "severity": "error", "object": "tsconfig.json", "check": CHECK,
                   "message": f"tsc stopped without a diagnostic (exit {process.returncode}): {quoted_output(process)}"}
        return ToolCheck([failure], skip_rows("tsc", projects, "tsc stopped before checking it", CHECK))
    rows = _rows(findings, projects)
    return ToolCheck([{k: v for k, v in f.items() if k != "_file"} for f in findings], rows)

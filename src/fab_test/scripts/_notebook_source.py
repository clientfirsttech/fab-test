"""Read a Fabric notebook in any format Fabric writes, without executing it.

Notebook Hygiene epic, "Fabric notebook formats". A ``.Notebook`` folder holds
one Git-source file, ``notebook-content.{py,sql,scala,r}`` (Microsoft's
notebook definition reference); a bare ``.ipynb`` is read as nbformat 4.

Both become one shape the notebook checks read::

    {"cells": [{"cell_type", "source": [line, ...], "metadata", "language",
                "first_line", "parameters"?}],
     "metadata": {...}, "fabricGitSource": bool, "path": Path}

A Git-source cell's ``# METADATA`` block is its metadata, never its source.
``language`` is the cell's own language when its metadata names one, else the
notebook's: ``.sql``/``.scala``/``.r`` from the file, otherwise the kernel or
language metadata, defaulting to Python when there is none. ``first_line`` is
the file line of the cell's first source line (``None`` for ipynb, whose lines
are JSON). Markdown keeps Fabric's comment prefixes as written.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

Notebook = dict[str, Any]
Cell = dict[str, Any]


class NotebookParseError(ValueError):
    """The notebook can't be read; the message names the file and the problem."""


# Git-source file suffix -> (comment prefix, language the file itself implies).
_GIT_FORMATS: dict[str, tuple[str, str | None]] = {
    ".py": ("#", None),
    ".sql": ("--", "sparksql"),
    ".scala": ("//", "scala"),
    ".r": ("#", "r"),
}
CONTENT_FILES = tuple(f"notebook-content{suffix}" for suffix in _GIT_FORMATS)

# Kernel and cell language names analyzed as Python.
_PYTHON = frozenset({"python", "python3", "pyspark", "synapse_pyspark"})

# Where a notebook's default language can be named, in the order consulted.
_LANGUAGE_FIELDS = (
    ("language_info", "name"),
    ("kernelspec", "language"),
    ("kernelspec", "name"),
    ("kernel_info", "name"),
)

_CELL_KINDS = {"CELL": "code", "PARAMETERS CELL": "code", "MARKDOWN": "markdown"}


def is_python(cell: Cell) -> bool:
    """Return whether ``cell`` is in a language the Python checks can read."""
    return cell["language"] in _PYTHON


def comment_prefix(notebook: Notebook) -> str:
    """The comment prefix the notebook's file writes before ``MAGIC`` and ``META`` (``#`` for ipynb)."""
    return _GIT_FORMATS.get(Path(notebook.get("path", "")).suffix.lower(), ("#", None))[0]


def load_notebook(path: Path | str) -> Notebook:
    """Read a ``.Notebook`` folder, a Git-source content file, or an ``.ipynb``."""
    path = Path(path)
    if path.is_dir():
        path = _content_file(path)
    suffix = path.suffix.lower()
    if suffix not in _GIT_FORMATS and suffix != ".ipynb":
        raise NotebookParseError(f"{path.name}: expected a Fabric notebook .py, .sql, .scala, .r or .ipynb file")
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as error:
        raise NotebookParseError(f"{path}: cannot be read ({error})") from error
    if suffix == ".ipynb":
        notebook = _read_ipynb(text, path.name)
    else:
        notebook = _GitSourceReader(path.name, *_GIT_FORMATS[suffix]).read(text)
    notebook["path"] = path
    return notebook


def _content_file(folder: Path) -> Path:
    found = [folder / name for name in CONTENT_FILES if (folder / name).is_file()]
    if not found:
        expected = ", ".join(CONTENT_FILES[:-1]) + f" or {CONTENT_FILES[-1]}"
        raise NotebookParseError(f"{folder.name} has no {expected}")
    if len(found) > 1:
        names = ", ".join(p.name for p in found)
        raise NotebookParseError(f"{folder.name} has more than one content file ({names}); keep the one Fabric wrote")
    return found[0]


def _default_language(metadata: dict[str, Any], file_language: str | None, where: str) -> str:
    """The notebook's language: the file's, else the first non-Python name, else Python."""
    names = []
    for key, field in _LANGUAGE_FIELDS:
        block = metadata.get(key, {})
        if not isinstance(block, dict) or not isinstance(block.get(field, ""), str):
            raise NotebookParseError(f"{where}: notebook {key} must be an object with a string {field}")
        if block.get(field):
            names.append(block[field].lower())
    if file_language:
        return file_language
    return next((name for name in names if name not in _PYTHON), names[0] if names else "python")


def _cell_language(metadata: dict[str, Any], default: str) -> str:
    """A cell's own language (Git-source ``language``, ipynb ``microsoft.language``)."""
    microsoft = metadata.get("microsoft")
    named = metadata.get("language") or (microsoft.get("language") if isinstance(microsoft, dict) else None)
    return named.lower() if isinstance(named, str) and named else default


def _parse_metadata(lines: list[str], owner: str, where: str) -> dict[str, Any]:
    try:
        value = json.loads("".join(lines)) if lines else {}
    except json.JSONDecodeError as error:
        raise NotebookParseError(f"{where}: {owner} is not valid JSON ({error.msg})") from error
    if not isinstance(value, dict):
        raise NotebookParseError(f"{where}: {owner} must be a JSON object")
    return value


class _GitSourceReader:
    """Split Fabric Git-source text into cells and their metadata blocks."""

    def __init__(self, where: str, prefix: str, file_language: str | None) -> None:
        self.where = where
        self.prefix = prefix
        self.file_language = file_language
        self.marker = re.compile(rf"{re.escape(prefix)} (CELL|PARAMETERS CELL|MARKDOWN|METADATA) \*{{20}}")
        self.cells: list[Cell] = []
        self.header: dict[str, Any] = {}
        self.metadata_lines: list[str] | None = None

    def read(self, text: str) -> Notebook:
        for number, line in enumerate(text.splitlines(), 1):
            self._feed(number, line)
        self._close_metadata()
        if not self.cells:
            raise NotebookParseError(f"{self.where}: Fabric Git-source notebook has no cells")
        default = _default_language(self.header, self.file_language, self.where)
        return {
            "cells": [self._finish(cell, default) for cell in self.cells],
            "metadata": self.header,
            "fabricGitSource": True,
        }

    def _owner(self) -> str:
        return f"cell {len(self.cells)} metadata" if self.cells else "notebook metadata"

    def _feed(self, number: int, line: str) -> None:
        found = self.marker.fullmatch(line.rstrip())
        if found:
            self._close_metadata()
            kind = found.group(1)
            if kind == "METADATA":
                self.metadata_lines = []
            else:
                cell: Cell = {"cell_type": _CELL_KINDS[kind], "metadata": {}, "lines": [], "marker": number}
                if kind == "PARAMETERS CELL":
                    cell["parameters"] = True
                self.cells.append(cell)
        elif self.metadata_lines is not None:
            self._feed_metadata(number, line)
        elif self.cells:
            self.cells[-1]["lines"].append((number, line))
        elif line.strip() and not line.startswith(self.prefix):
            raise NotebookParseError(f"{self.where}, line {number}: unexpected content before the first cell")

    def _feed_metadata(self, number: int, line: str) -> None:
        meta = f"{self.prefix} META"
        if line.startswith(meta + " ") or line.rstrip() == meta:
            self.metadata_lines.append(line[len(meta) + 1 :])
        elif line.strip():
            raise NotebookParseError(f"{self.where}, line {number}: unexpected content in {self._owner()}")

    def _close_metadata(self) -> None:
        if self.metadata_lines is None:
            return
        value = _parse_metadata(self.metadata_lines, self._owner(), self.where)
        if self.cells:
            self.cells[-1]["metadata"] = value
        else:
            self.header = value
        self.metadata_lines = None

    def _finish(self, cell: Cell, default: str) -> Cell:
        lines = cell.pop("lines")
        marker = cell.pop("marker")
        if cell["cell_type"] == "code":
            lines = [(number, self._unmagic(line)) for number, line in lines]
        while lines and not lines[0][1].strip():
            lines.pop(0)
        while lines and not lines[-1][1].strip():
            lines.pop()
        cell["source"] = [line + "\n" for _, line in lines]
        cell["first_line"] = lines[0][0] if lines else marker
        cell["language"] = _cell_language(cell["metadata"], default)
        return cell

    def _unmagic(self, line: str) -> str:
        magic = f"{self.prefix} MAGIC"
        if line.startswith(magic + " "):
            return line[len(magic) + 1 :]
        return "" if line.rstrip() == magic else line


def _read_ipynb(text: str, where: str) -> Notebook:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise NotebookParseError(f"{where} is not valid JSON ({error.msg}, line {error.lineno})") from error
    if not isinstance(data, dict) or data.get("nbformat") != 4:
        raise NotebookParseError(f"{where}: expected an nbformat 4 notebook")
    if not isinstance(data.get("cells"), list):
        raise NotebookParseError(f"{where}: notebook must contain a cells list")
    metadata = data.get("metadata", {})
    if not isinstance(metadata, dict):
        raise NotebookParseError(f"{where}: notebook metadata must be an object")
    default = _default_language(metadata, None, where)
    cells = [_ipynb_cell(number, cell, default, where) for number, cell in enumerate(data["cells"], 1)]
    return {"cells": cells, "metadata": metadata, "fabricGitSource": False}


def _ipynb_cell(number: int, cell: Any, default: str, where: str) -> Cell:
    if not isinstance(cell, dict) or cell.get("cell_type") not in {"code", "markdown", "raw"}:
        raise NotebookParseError(f"{where}: cell {number} has an invalid type")
    source = cell.get("source")
    if isinstance(source, str):
        source = source.splitlines(keepends=True)
    if not isinstance(source, list) or not all(isinstance(line, str) for line in source):
        raise NotebookParseError(f"{where}: cell {number} source must be a string or list of strings")
    metadata = cell.get("metadata", {})
    if not isinstance(metadata, dict):
        raise NotebookParseError(f"{where}: cell {number} metadata must be an object")
    return {
        "cell_type": cell["cell_type"],
        "source": source,
        "metadata": metadata,
        "language": _cell_language(metadata, default),
        "first_line": None,
    }

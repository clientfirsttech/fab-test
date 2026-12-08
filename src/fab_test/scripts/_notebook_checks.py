"""The notebook checks: what each cell holds, and what the checker could see.

Notebook Hygiene epic, ported from the user's standalone checker. ``scan`` walks
a notebook from ``load_notebook`` and returns raw ``Hit``s with no severity,
plus the ``Facts`` applicability is decided from. The catalog, not this module,
decides which hits become findings and how severe they are
(``_notebook_lint.analyze``); facts come from every hit, so switching one rule
off never changes what another rule reports about itself.

The cell loop here covers structure and coverage (NB-01 to NB-05); parsed
Python goes to ``_notebook_python_checks`` for NB-06, NB-07 and SPK-01 to
SPK-04. Lines are counted within the cell, from 1.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import NamedTuple

from ._notebook_python_checks import check_python, uses_spark
from ._notebook_source import Cell, Notebook, comment_prefix, is_python

# A hit from any of these means some code went unchecked (handoff's "incomplete").
_UNCHECKED = frozenset({"NB-02", "NB-03", "NB-06"})
_MAGIC_MARKDOWN = ("Markdown line starts with MAGIC -- Fabric marks magic commands that way only in code cells, "
                   "so here it shows as literal text; delete the prefix")
_LATE_CONFIGURE = ("%%configure comes after other code -- it applies only as the first cell a session runs, "
                   "and a pipeline run fails; move it to the top")
_NOT_CHECKED = "{} not checked -- fab-test reads Python only; review it by hand"


class Hit(NamedTuple):
    """One rule matched at one place; the catalog gives it a severity."""

    rule: str
    cell: int
    line: int
    message: str


@dataclass
class Facts:
    """What a scan saw, for deciding each rule's applicability."""

    code_seen: bool = False
    configure_seen: bool = False
    markdown_seen: bool = False
    git_markdown: bool = False
    spark_used: bool = False
    rules_hit: set[str] = field(default_factory=set)

    @property
    def unanalyzed(self) -> bool:
        """Some code was not read as Python (an NB-03 hit)."""
        return "NB-03" in self.rules_hit

    @property
    def incomplete(self) -> bool:
        """Unparsed, unanalyzed or dynamic code may hide what a rule looks for."""
        return bool(self.rules_hit & _UNCHECKED)


def scan(notebook: Notebook) -> tuple[list[Hit], Facts]:
    """Every rule's hits in ``notebook``, ordered by cell, line and rule, and what was seen."""
    scanner = _Scanner(comment_prefix(notebook), notebook.get("fabricGitSource") is True)
    for number, cell in enumerate(notebook["cells"], 1):
        scanner.cell(number, cell)
    facts = scanner.facts
    facts.spark_used = any(uses_spark(tree) for _, tree in scanner.trees)
    hits = scanner.hits + [Hit(*hit) for hit in check_python(scanner.trees, spark_used=facts.spark_used)]
    facts.rules_hit = {hit.rule for hit in hits}
    return sorted(hits, key=lambda hit: (hit.cell, hit.line, hit.rule)), facts


def _dedent_as_ipython(lines: list[str]) -> list[str]:
    """The cell as IPython runs it: the first non-blank line's indent comes off every line that has it.

    IPython's ``leading_indent`` cleanup does this before running a cell, so a cell
    indented as a whole runs in Fabric. Line numbers are kept.
    """
    first = next(line for line in lines if line.strip())
    indent = first[: len(first) - len(first.lstrip())]
    if not indent:
        return lines
    return [line[len(indent):] if line.startswith(indent) else line for line in lines]


class _Scanner:
    def __init__(self, prefix: str, git_source: bool) -> None:
        self.prefix = prefix
        self.git_source = git_source
        self.hits: list[Hit] = []
        self.trees: list[tuple[int, ast.Module]] = []
        self.facts = Facts()

    def cell(self, number: int, cell: Cell) -> None:
        source = "".join(cell["source"])
        if cell["cell_type"] == "markdown":
            self._markdown(number, source)
        elif cell["cell_type"] == "code":
            self._code(number, cell, source)

    def _markdown(self, number: int, source: str) -> None:
        self.facts.markdown_seen = True
        lines = source.splitlines()
        if self.git_source:
            self.facts.git_markdown = True
            magic = f"{self.prefix} MAGIC"
            for line_number, line in enumerate(lines, 1):
                if line == magic or line.startswith(magic + " "):
                    self.hits.append(Hit("NB-05", number, line_number, _MAGIC_MARKDOWN))
        if all(line.strip() in {"", "#", self.prefix} for line in lines):
            self.hits.append(Hit("NB-04", number, 1,
                                 "Markdown cell is empty -- delete it, or add the text it was meant to hold"))

    def _code(self, number: int, cell: Cell, source: str) -> None:
        lines = source.splitlines()
        meaningful = [(n, line.strip()) for n, line in enumerate(lines, 1)
                      if line.strip() and not line.lstrip().startswith(("#", self.prefix))]
        if not meaningful:
            return
        first_line, first = meaningful[0]
        if first.split(maxsplit=1)[0] == "%%configure":
            self.facts.configure_seen = True
            if self.facts.code_seen:
                self.hits.append(Hit("NB-01", number, first_line, _LATE_CONFIGURE))
            self.hits.append(Hit("NB-03", number, first_line,
                                 "%%configure settings not checked -- review the session settings by hand"))
            self.facts.code_seen = True
            return
        self.facts.code_seen = True
        if not is_python(cell):
            self.hits.append(Hit("NB-03", number, first_line, _NOT_CHECKED.format(f"{cell['language']} cell")))
            return
        tree = self._parse(number, _dedent_as_ipython(lines), first)
        if tree is not None:
            self.trees.append((number, tree))

    def _parse(self, number: int, lines: list[str], first: str) -> ast.Module | None:
        """Parse a Python cell, blanking line magics; ``None`` when nothing parseable is left."""
        try:
            return ast.parse("\n".join(lines))
        except SyntaxError:
            pass
        magic_lines = [n for n, line in enumerate(lines, 1) if line.lstrip().startswith(("%", "!"))]
        if magic_lines:
            magic = lines[magic_lines[0] - 1].split()[0]
            self.hits.append(Hit("NB-03", number, magic_lines[0], _NOT_CHECKED.format(magic)))
            if first.startswith("%%"):
                return None
            lines = ["" if n in magic_lines else line for n, line in enumerate(lines, 1)]
        try:
            return ast.parse("\n".join(lines))
        except SyntaxError as error:
            self.hits.append(Hit("NB-02", number, error.lineno or 1, f"Python can't parse this cell ({error.msg}) "
                                 "-- it fails when it runs, and no other check could read it"))
            return None

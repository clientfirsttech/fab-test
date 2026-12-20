"""The notebook checks: what each cell holds, and what the checker could see.

Notebook Hygiene epic, ported from the user's standalone checker. ``scan`` walks
a notebook from ``load_notebook`` and returns raw ``Hit``s with no severity,
plus the ``Facts`` applicability is decided from. The catalog, not this module,
decides which hits become findings and how severe they are
(``_notebook_lint.analyze``); facts come from every hit, so switching one rule
off never changes what another rule reports about itself.

The cell loop here covers what a cell's first line, magics and language show
(NB-01 to NB-03, NB-08, NB-09 and SPK-07); parsed Python goes to
``_notebook_python_checks`` for the rest. Lines are counted within the cell,
from 1. Markdown cells aren't checked: NB-04 and NB-05 were dropped on
2026-12-09, since no best practice backs them.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import NamedTuple

from ._notebook_python_checks import check_python, uses_spark
from ._notebook_source import Cell, Notebook, comment_prefix, is_python

# A hit from any of these means some code went unchecked (handoff's "incomplete").
_UNCHECKED = frozenset({"NB-02", "NB-03", "NB-06"})
_LATE_CONFIGURE = ("%%configure comes after other code -- it applies only as the first cell a session runs, "
                   "and a pipeline run fails; move it to the top")
_NOT_CHECKED = "{} not checked -- fab-test reads Python only, so a problem here goes unreported; review it by hand"
# The cell magics a Fabric pipeline runs (Learn: built-in magic commands); %%sparkr is SPK-07's to report.
_PIPELINE_MAGICS = frozenset({"%%pyspark", "%%spark", "%%csharp", "%%sql", "%%configure", "%%sparkr"})
_UNSUPPORTED_MAGIC = ("{} isn't supported when a pipeline runs the notebook -- Fabric pipelines run only %%pyspark, "
                      "%%spark, %%csharp, %%sql and %%configure; rewrite the cell in one of those, or keep it out of "
                      "pipeline runs")
_INSTALLERS = frozenset({"%pip", "%conda", "!pip", "!pip3"})
_INLINE_INSTALL = ("{} install inline -- {}pipeline runs turn inline installs off by default, and versions can change "
                   "from run to run; install the library in an environment")
_R_LANGUAGES = frozenset({"r", "sparkr"})
_SPARKR = ("R cell runs on SparkR -- Spark 4.0 deprecates SparkR, so a later runtime can drop it; "
           "migrate the notebook's R code to PySpark")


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
    scanner = _Scanner(comment_prefix(notebook))
    for number, cell in enumerate(notebook["cells"], 1):
        if cell["cell_type"] == "code":
            scanner.code(number, cell)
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
    def __init__(self, prefix: str) -> None:
        self.prefix = prefix
        self.hits: list[Hit] = []
        self.trees: list[tuple[int, ast.Module]] = []
        self.facts = Facts()
        self.sparkr_reported = False

    def code(self, number: int, cell: Cell) -> None:
        lines = "".join(cell["source"]).splitlines()
        meaningful = [(n, line.strip()) for n, line in enumerate(lines, 1)
                      if line.strip() and not line.lstrip().startswith(("#", self.prefix))]
        if not meaningful:
            return
        first_line, first = meaningful[0]
        magic = first.split(maxsplit=1)[0]
        if magic == "%%configure":
            self.facts.configure_seen = True
            if self.facts.code_seen:
                self.hits.append(Hit("NB-01", number, first_line, _LATE_CONFIGURE))
            self.facts.code_seen = True
            return
        self.facts.code_seen = True
        if magic.startswith("%%") and magic not in _PIPELINE_MAGICS:
            self.hits.append(Hit("NB-08", number, first_line, _UNSUPPORTED_MAGIC.format(magic)))
        if (cell["language"] in _R_LANGUAGES or magic == "%%sparkr") and not self.sparkr_reported:
            self.sparkr_reported = True
            self.hits.append(Hit("SPK-07", number, first_line, _SPARKR))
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
        unchecked = [n for n in magic_lines if not self._install(number, n, lines[n - 1].split())]
        if unchecked:
            magic = lines[unchecked[0] - 1].split()[0]
            self.hits.append(Hit("NB-03", number, unchecked[0], _NOT_CHECKED.format(magic)))
        if first.startswith("%%"):
            return None
        lines = ["" if n in magic_lines else line for n, line in enumerate(lines, 1)]
        try:
            return ast.parse("\n".join(lines))
        except SyntaxError as error:
            self.hits.append(Hit("NB-02", number, error.lineno or 1, f"Python can't parse this cell ({error.msg}) "
                                 "-- it fails when it runs, and no other check could read it"))
            return None

    def _install(self, number: int, line: int, words: list[str]) -> bool:
        """Report an inline install line as NB-09; whether it was one."""
        if len(words) < 2 or words[0] not in _INSTALLERS or words[1] != "install":
            return False
        driver_only = "it reaches the Spark driver only, " if words[0].startswith("!") else ""
        self.hits.append(Hit("NB-09", number, line, _INLINE_INSTALL.format(words[0], driver_only)))
        return True

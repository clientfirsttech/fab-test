"""What the notebook checks read from parsed Python: dotted names, call chains, and notebook-wide context.

Notebook Hygiene epic. ``Context`` holds what one cell can't see alone: a
variable library read in cell 1 and used in a loop in cell 3, or ``import gc``
far from ``gc.collect()``. Spark usage is a heuristic, not a type check: a
``pyspark`` import or a ``spark`` / ``sc`` name anywhere turns the SPK- rules on.
"""

from __future__ import annotations

import ast
from collections.abc import Iterable
from dataclasses import dataclass, field

_SPARK_NAMES = frozenset({"spark", "sc"})
LIBRARY = "notebookutils.variableLibrary.getLibrary"


def dotted(node: ast.AST) -> str:
    """A dotted name for ``a.b.c``, reading through calls: ``a.b(x).c`` is ``a.b.c``."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = dotted(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    if isinstance(node, ast.Call):
        return dotted(node.func)
    return ""


def chain(node: ast.AST) -> list[ast.Call]:
    """The method calls an expression is chained from, outermost first: ``a.b(1).c(2)`` gives ``c(2)``, ``b(1)``."""
    calls = []
    while isinstance(node, (ast.Call, ast.Attribute, ast.Subscript)):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute):
                calls.append(node)
            node = node.func
        else:
            node = node.value
    return calls


def method(call: ast.Call) -> str | None:
    """The method a call invokes (``df.collect()`` is ``collect``), or ``None`` for a plain function call."""
    return call.func.attr if isinstance(call.func, ast.Attribute) else None


def literal(node: ast.AST | None) -> object:
    """A constant's value, else ``None``."""
    return node.value if isinstance(node, ast.Constant) else None


def keyword(call: ast.Call, name: str) -> ast.AST | None:
    return next((kw.value for kw in call.keywords if kw.arg == name), None)


def inside(tree: ast.Module, kinds: tuple[type, ...]) -> set[int]:
    """The ids of every node under a node of ``kinds``."""
    return {id(child) for node in ast.walk(tree) if isinstance(node, kinds) for child in ast.walk(node)}


def uses_spark(tree: ast.Module) -> bool:
    """Whether a cell imports ``pyspark`` or names ``spark`` or ``sc``."""
    return any(_is_spark(node) for node in ast.walk(tree))


def _is_spark(node: ast.AST) -> bool:
    if isinstance(node, ast.Name):
        return node.id in _SPARK_NAMES
    if isinstance(node, ast.ImportFrom):
        return str(node.module or "").split(".")[0] == "pyspark"
    if isinstance(node, ast.Import):
        return any(alias.name.startswith("pyspark") for alias in node.names)
    return False


@dataclass
class Context:
    """What every parsed cell of a notebook says, for checks that look across cells."""

    spark_used: bool = False
    modules: set[str] = field(default_factory=lambda: {"gc"})
    libraries: set[str] = field(default_factory=set)
    plain_functions: set[str] = field(default_factory=set)

    @classmethod
    def of(cls, trees: Iterable[ast.Module], spark_used: bool) -> Context:
        context = cls(spark_used=spark_used)
        for tree in trees:
            for node in ast.walk(tree):
                context._see(node)
        return context

    def _see(self, node: ast.AST) -> None:
        if isinstance(node, ast.Import):
            self.modules |= {(alias.asname or alias.name).split(".")[0] for alias in node.names}
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and dotted(node.value.func) == LIBRARY:
            self.libraries |= {target.id for target in node.targets if isinstance(target, ast.Name)}
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not any(
            dotted(decorator).endswith("udf") for decorator in node.decorator_list
        ):
            self.plain_functions.add(node.name)

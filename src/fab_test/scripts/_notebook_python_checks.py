"""The checks that read parsed Python cells: NB-06, NB-07 and SPK-01 to SPK-04.

Ported from the user's standalone checker (Notebook Hygiene epic). Spark
usage is a heuristic, not a type check: a ``pyspark`` import or a ``spark`` /
``sc`` name anywhere in the notebook turns the SPK- rules on, so
``df.collect()`` in a notebook with neither is not reported.
"""

from __future__ import annotations

import ast
from collections.abc import Iterable

_SPARK_NAMES = frozenset({"spark", "sc"})
_LOOKUPS = frozenset({"notebookutils.variableLibrary.get", "notebookutils.variableLibrary.getLibrary"})
_LOOPS = (ast.For, ast.AsyncFor, ast.While)
_BRANCHES = (*_LOOPS, ast.If, ast.IfExp)
_DRIVER_HEAVY = frozenset({"collect", "countByKey", "toPandas"})
_UDFS = frozenset({"udf", "functions.udf", "pyspark.sql.functions.udf", "F.udf"})


def uses_spark(tree: ast.Module) -> bool:
    """Whether a cell imports ``pyspark`` or names ``spark`` or ``sc``."""
    return any(_is_spark(node) for node in ast.walk(tree))


def check_python(
    trees: Iterable[tuple[int, ast.Module]], *, spark_used: bool
) -> list[tuple[str, int, int, str]]:
    """``(rule, cell, line, message)`` for every parsed cell, given as ``(cell, tree)`` pairs."""
    return [(rule, number, node.lineno, message) for number, tree in trees
            for rule, node, message in _cell(tree, spark_used)]


def _is_spark(node: ast.AST) -> bool:
    if isinstance(node, ast.Name):
        return node.id in _SPARK_NAMES
    if isinstance(node, ast.ImportFrom):
        return str(node.module or "").split(".")[0] == "pyspark"
    if isinstance(node, ast.Import):
        return any(alias.name.startswith("pyspark") for alias in node.names)
    return False


def _attribute(node: ast.AST) -> str:
    """A dotted name for ``a.b.c``, reading through calls: ``a.b(x).c`` is ``a.b.c``."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _attribute(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    if isinstance(node, ast.Call):
        return _attribute(node.func)
    return ""


def _inside(tree: ast.Module, kinds: tuple[type, ...]) -> set[int]:
    """The ids of every node under a node of ``kinds``."""
    return {id(child) for node in ast.walk(tree) if isinstance(node, kinds) for child in ast.walk(node)}


def _cell(tree: ast.Module, spark_used: bool) -> Iterable[tuple[str, ast.AST, str]]:
    yield from _lookups(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            yield from _call(node, spark_used)
        elif spark_used and isinstance(node, ast.Attribute) and node.attr == "rdd":
            yield "SPK-02", node, (".rdd leaves the DataFrame API -- Spark's Catalyst optimizer no longer plans "
                                   "the work; use DataFrame operations")


def _lookups(tree: ast.Module) -> Iterable[tuple[str, ast.AST, str]]:
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call) and _attribute(node.func) in _LOOKUPS]
    in_loop, in_branch = _inside(tree, _LOOPS), _inside(tree, _BRANCHES)
    for node in calls:
        name = _attribute(node.func).removeprefix("notebookutils.") + "()"
        if id(node) in in_loop:
            yield "NB-07", node, (f"{name} inside a loop -- every pass asks the service again; "
                                  "read the value once into a variable before the loop")
        elif len(calls) > 1 and id(node) in in_branch:
            yield "NB-07", node, (f"{name} in conditional logic beside other lookups -- each one asks the service "
                                  "again; read each value once into a variable")


def _call(node: ast.Call, spark_used: bool) -> Iterable[tuple[str, ast.AST, str]]:
    name = _attribute(node.func)
    if name in {"eval", "exec"}:
        yield "NB-06", node, (f"{name}() runs code built from a string -- an injection risk if any part comes from "
                              "a parameter or data, and code no review can see; call the code directly")
    if not spark_used:
        return
    method = node.func.attr if isinstance(node.func, ast.Attribute) else None
    if method in _DRIVER_HEAVY:
        yield "SPK-01", node, (f".{method}() brings every row to the driver -- a common cause of driver "
                               "out-of-memory errors; filter or aggregate first, or take a sample")
    if name in _UDFS:
        yield "SPK-03", node, (f"{name}() makes a row-by-row Python UDF -- every row crosses between the JVM and "
                               "Python; use a built-in function or a pandas UDF")
    if method in {"json", "xml"} and name.startswith("spark.read.") and ".schema" not in name:
        yield "SPK-04", node, (f"spark.read.{method}() without .schema() -- Spark reads the whole input to infer "
                               "one; declare the schema")

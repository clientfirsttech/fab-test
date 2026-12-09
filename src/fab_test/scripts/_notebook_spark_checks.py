"""The Spark checks on parsed Python cells: SPK-01 to SPK-06 and SPK-08 (SPK-07 reads cell languages).

Notebook Hygiene epic; each follows a section of Fabric's Spark best practices
(plan/notebook-rule-set.md). They run only when the notebook uses Spark, and
they read call chains, not types: ``df.limit(10).toPandas()`` is bounded because
``limit`` is in its chain, whatever ``df`` is.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterable

from ._notebook_ast import Context, chain, dotted, keyword, literal, method

Found = tuple[str, ast.AST, str]

_DRIVER_HEAVY = frozenset({"collect", "countByKey", "toPandas"})
# A chain through one of these is already small: an aggregate, a sample or a summary.
_BOUNDED = frozenset({"agg", "groupBy", "groupby", "rollup", "cube", "limit", "describe", "summary"})
_RDD_SOURCES = frozenset({"parallelize", "textFile", "wholeTextFiles", "binaryFiles", "binaryRecords", "emptyRDD",
                          "pickleFile", "sequenceFile", "hadoopFile", "newAPIHadoopFile", "hadoopRDD",
                          "newAPIHadoopRDD"})
_UDFS = frozenset({"udf", "functions.udf", "pyspark.sql.functions.udf", "F.udf"})
_PYTHON_UDF = ("{} makes a row-by-row Python UDF -- every row crosses between the JVM and Python; "
               "use a built-in function or a pandas UDF")
_AQE = "spark.sql.adaptive.enabled"
_AQE_OFF_SQL = re.compile(r"\bset\s+spark\.sql\.adaptive\.enabled\s*=\s*false\b", re.IGNORECASE)
_ROW_FORMATS = {"csv": "CSV", "json": "JSON", "text": "text"}


def check_spark(tree: ast.Module, context: Context) -> Iterable[Found]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            yield from _call(node, context)
        elif isinstance(node, ast.Attribute) and node.attr == "rdd":
            yield "SPK-02", node, (".rdd leaves the DataFrame API -- Spark's Catalyst optimizer no longer plans "
                                   "the work; use DataFrame operations")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for decorator in node.decorator_list:
                if not isinstance(decorator, ast.Call) and dotted(decorator) in _UDFS:
                    yield "SPK-03", decorator, _PYTHON_UDF.format(f"@{dotted(decorator)}")


def _call(node: ast.Call, context: Context) -> Iterable[Found]:
    name, verb = dotted(node.func), method(node)
    if verb in _DRIVER_HEAVY and not _bounded(node, context):
        yield "SPK-01", node, (f".{verb}() brings every row to the driver -- a common cause of driver "
                               "out-of-memory errors; filter or aggregate first, or take a sample")
    if verb in _RDD_SOURCES and (name.split(".")[-2:-1] == ["sc"] or name.endswith(f"sparkContext.{verb}")):
        yield "SPK-02", node, (f"{name}() creates an RDD -- Spark's Catalyst optimizer doesn't plan RDD work; "
                               "build a DataFrame with spark.createDataFrame() or spark.read")
    if name in _UDFS or (name.endswith("udf.register") and _registers_python(node, context)):
        yield "SPK-03", node, _PYTHON_UDF.format(f"{name}()")
    read = _schemaless_read(node, name)
    if read:
        yield "SPK-04", node, (f"spark.read.{read}() without .schema() -- Spark reads the whole input to infer "
                               "one; declare the schema")
    if _turns_aqe_off(node, verb):
        yield "SPK-05", node, (f"{_AQE} set to false -- without adaptive query execution Spark can't tune shuffle "
                               "partitions or handle skewed data at run time; leave AQE on")
    written = _row_format_write(node, name)
    if written:
        label = _ROW_FORMATS[written]
        yield "SPK-06", node, (f"{label[0].upper()}{label[1:]} write -- {label} doesn't embed a schema and isn't "
                               "compact, so every later read is slower; write Delta (ACID guarantees, faster reads) "
                               f"unless another system needs {label}")
    if name == "print":
        yield "SPK-08", node, ("print() burdens the Spark driver, and its output can't be searched in the driver "
                               "logs -- log with log4j instead (logger.info, logger.error)")


def _bounded(node: ast.Call, context: Context) -> bool:
    """A collect on a module (``gc.collect()``) or on an aggregate, sample or summary isn't driver-heavy."""
    receiver = node.func.value  # type: ignore[attr-defined]  # method() matched, so func is an Attribute
    if isinstance(receiver, ast.Name) and receiver.id in context.modules:
        return True
    return method(node) != "countByKey" and any(method(call) in _BOUNDED for call in chain(receiver))


def _registers_python(node: ast.Call, context: Context) -> bool:
    """``spark.udf.register`` given a lambda or a plain ``def`` (a pandas UDF or JVM function is fine)."""
    function = node.args[1] if len(node.args) > 1 else keyword(node, "f")
    return isinstance(function, ast.Lambda) or (
        isinstance(function, ast.Name) and function.id in context.plain_functions)


def _format(node: ast.Call) -> str:
    """The format a reader or writer chain names: ``.format("json")`` or ``format="json"``."""
    for call in [node, *chain(node.func)]:
        value = literal(keyword(call, "format")) or (literal(call.args[0]) if method(call) == "format" and call.args
                                                     else None)
        if isinstance(value, str):
            return value.lower()
    return ""


def _schemaless_read(node: ast.Call, name: str) -> str:
    """``json`` or ``xml`` for a ``spark.read`` of that format with no schema and no sampling ratio, else ``""``."""
    if not name.startswith("spark.read."):
        return ""
    verb = method(node)
    if verb in {"json", "xml"}:
        fmt = verb
        if len(node.args) > 1:
            return ""
    elif verb == "load":
        fmt = _format(node)
    else:
        return ""
    calls = [node, *chain(node.func)]
    sampled = any(literal(call.args[0]) == "samplingRatio" for call in calls if method(call) == "option" and call.args)
    sampled = sampled or any(keyword(call, "samplingRatio") is not None for call in calls)
    schema = keyword(node, "schema") is not None or any(method(call) == "schema" for call in calls)
    return fmt if fmt in {"json", "xml"} and not (sampled or schema) else ""


def _turns_aqe_off(node: ast.Call, verb: str | None) -> bool:
    if verb in {"set", "config"} and len(node.args) > 1 and literal(node.args[0]) == _AQE:
        return str(literal(node.args[1])).lower() == "false"
    sql = literal(node.args[0]) if verb == "sql" and node.args else None
    return isinstance(sql, str) and bool(_AQE_OFF_SQL.search(sql))


def _row_format_write(node: ast.Call, name: str) -> str:
    """``csv``, ``json`` or ``text`` for a DataFrame write in that format, else ``""``."""
    if "write" not in name.split(".")[:-1]:
        return ""
    verb = method(node)
    fmt = verb if verb in _ROW_FORMATS else _format(node) if verb in {"save", "saveAsTable"} else ""
    return fmt if fmt in _ROW_FORMATS else ""

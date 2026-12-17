"""The checks that read parsed Python cells: NB-06, NB-07 and NB-10, then the Spark checks.

Ported from the user's standalone checker (Notebook Hygiene epic), with NB-10
and the wider NB-07 added after the 2026-12-09 rule review. The SPK- checks
live in ``_notebook_spark_checks`` and run only when the notebook uses Spark
(``_notebook_ast.uses_spark``), so ``df.collect()`` in a notebook with no
``pyspark`` import and no ``spark`` / ``sc`` name is not reported.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterable

from ._notebook_ast import LIBRARY, Context, dotted, inside, literal, uses_spark
from ._notebook_spark_checks import check_spark

__all__ = ["check_python", "uses_spark"]

_LOOKUPS = frozenset({"notebookutils.variableLibrary.get", LIBRARY})
_LOOPS = (ast.For, ast.AsyncFor, ast.While)
_BRANCHES = (*_LOOPS, ast.If, ast.IfExp)
# Ruff S105/S106's name pattern: password, passphrase, pwd, token or secret as a word of the name...
_SECRET_WORD = re.compile(r"(^|_)(pas+wo?r?d|pass(phrase)?|pwd|token|secrete?)($|_)", re.IGNORECASE)
# ...except a name for a secret's name or location, which holds no secret (Ruff reports these too).
_SECRET_REFERENCE = re.compile(r"_(names?|url|uri|ids?|path|file|scope|vault|endpoint|type|length|count)$",
                               re.IGNORECASE)
_LITERAL_CREDENTIAL = ("{} is a string literal -- anyone who can read the notebook or its Git history has the secret; "
                      "read it from Azure Key Vault with notebookutils.credentials.getSecret()")

Found = tuple[str, ast.AST, str]


def check_python(
    trees: Iterable[tuple[int, ast.Module]], *, spark_used: bool
) -> list[tuple[str, int, int, str]]:
    """``(rule, cell, line, message)`` for every parsed cell, given as ``(cell, tree)`` pairs."""
    trees = list(trees)
    context = Context.of((tree for _, tree in trees), spark_used)
    return [(rule, number, node.lineno, message) for number, tree in trees
            for rule, node, message in _cell(tree, context)]


def _cell(tree: ast.Module, context: Context) -> Iterable[Found]:
    yield from _lookups(tree, context)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and dotted(node.func) in {"eval", "exec"}:
            yield "NB-06", node, (f"{dotted(node.func)}() runs code built from a string -- an injection risk if any "
                                  "part comes from a parameter or data, and code no review can see; "
                                  "call the code directly")
        yield from _secrets(node)
    if context.spark_used:
        yield from check_spark(tree, context)


def _lookups(tree: ast.Module, context: Context) -> Iterable[Found]:
    """NB-07: Learn says assign variable-library values to variables first, and don't look them up inline in logic."""
    in_loop, in_branch = inside(tree, _LOOPS), inside(tree, _BRANCHES)
    assigned = {id(node.value) for node in ast.walk(tree) if isinstance(node, (ast.Assign, ast.AnnAssign))}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and dotted(node.func) in _LOOKUPS:
            name = dotted(node.func).removeprefix("notebookutils.") + "()"
            if id(node) in in_loop:
                yield "NB-07", node, (f"{name} inside a loop -- repeated lookups can be throttled; "
                                      "read the value once into a variable before the loop")
            elif id(node) in in_branch and id(node) not in assigned:
                yield "NB-07", node, (f"{name} inline in conditional logic -- each evaluation is a lookup, and "
                                      "repeated lookups can be throttled; read the value into a variable first")
        elif (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
              and node.value.id in context.libraries and id(node) in in_loop):
            yield "NB-07", node, (f"{dotted(node)} read inside a loop -- each read is a variable-library lookup, and "
                                  "repeated lookups can be throttled; read it into a variable before the loop")


def _secrets(node: ast.AST) -> Iterable[Found]:
    """NB-10: a non-empty string literal given to a password-like name, by assignment or keyword."""
    if isinstance(node, (ast.Assign, ast.AnnAssign)) and _is_secret_text(node.value):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in targets:
            if isinstance(target, (ast.Name, ast.Attribute)) and _is_secret_name(dotted(target).rsplit(".", 1)[-1]):
                yield "NB-10", node, _LITERAL_CREDENTIAL.format(dotted(target))
    elif isinstance(node, ast.Call):
        for kw in node.keywords:
            if kw.arg and _is_secret_name(kw.arg) and _is_secret_text(kw.value):
                yield "NB-10", kw.value, _LITERAL_CREDENTIAL.format(f"{kw.arg}=")


def _is_secret_name(name: str) -> bool:
    return bool(_SECRET_WORD.search(name)) and not _SECRET_REFERENCE.search(name)


def _is_secret_text(node: ast.AST | None) -> bool:
    value = literal(node)
    return isinstance(value, str) and value != ""

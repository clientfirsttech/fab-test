"""The notebook rules, ported from the user's standalone checker (Notebook Hygiene epic).

Each rule keeps the handoff's positive example and its clean near-miss, under the
new IDs (``FAB001`` -> ``NB-01``, ``FAB101`` -> ``SPK-01``; plan/notebook-rule-set.md).
Every notebook is a real file under tmp_path read by ``load_notebook``, so the
checks see exactly what a run sees. Severity comes from the rule catalog, never
from a check. The handoff's publisher-notebook test is dropped: fab-test's own
fixtures (the epic's fixtures task) take its place.

    pytest tests/test_notebook_checks.py
"""

import json

import pytest

from fab_test.scripts._notebook_catalog import load_catalog
from fab_test.scripts._notebook_lint import analyze
from fab_test.scripts._notebook_source import load_notebook

pytestmark = pytest.mark.notebook

STARS = "*" * 20


def _ipynb(tmp_path, *cells, metadata=None):
    """An nbformat 4 file holding ``cells`` as ``(cell_type, source)`` pairs, read back."""
    data = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": metadata or {},
        "cells": [{"cell_type": kind, "metadata": {}, "source": source.splitlines(keepends=True)}
                  for kind, source in cells],
    }
    path = tmp_path / "sample.ipynb"
    path.write_text(json.dumps(data), encoding="utf-8")
    return load_notebook(path)


def _git(tmp_path, text, name="notebook-content.py"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return load_notebook(path)


def _findings(notebook):
    return analyze(notebook, load_catalog()).findings


def _rules(notebook):
    return {f.rule for f in _findings(notebook)}


# (rule, failing cells, near-miss cells, line in cell, severity) -- the handoff's examples.
_EXAMPLES = [
    ("NB-01", [("code", "x = 1\n"), ("code", "%%configure\n{}\n")], [("code", "%%configure\n{}\n")], 1, "error"),
    ("NB-02", [("code", "def bad(:\n")], [("code", "pass\n")], 1, "error"),
    ("NB-03", [("code", "%%sql\nSELECT 1\n")], [("code", "pass\n")], 1, "warning"),
    ("NB-04", [("markdown", "\n")], [("markdown", "# Notes\n")], 1, "warning"),
    ("NB-06", [("code", "eval(code)\n")], [("code", "value = code\n")], 1, "warning"),
    ("NB-07", [("code", "for x in values:\n    notebookutils.variableLibrary.getLibrary(x)\n")],
     [("code", "notebookutils.variableLibrary.getLibrary('x')\n")], 2, "warning"),
    ("SPK-01", [("code", "spark.collect()\n")], [("code", "spark.limit(1)\n")], 1, "warning"),
    ("SPK-02", [("code", "spark.rdd\n")], [("code", "spark.schema\n")], 1, "warning"),
    ("SPK-03", [("code", "spark\nudf(f)\n")], [("code", "spark\nf(x)\n")], 2, "warning"),
    ("SPK-04", [("code", 'spark.read.xml("input")\n')], [("code", 'spark.read.schema(schema).xml("input")\n')], 1,
     "warning"),
]


@pytest.mark.parametrize(("rule", "failing", "near_miss", "line", "severity"), _EXAMPLES, ids=[e[0] for e in _EXAMPLES])
def test_given_a_rules_example_should_report_it_once_where_it_is_and_not_on_its_near_miss(
    tmp_path, rule, failing, near_miss, line, severity
):
    matches = [f for f in _findings(_ipynb(tmp_path, *failing)) if f.rule == rule]

    assert [(f.cell, f.line, f.severity) for f in matches] == [(2 if rule == "NB-01" else 1, line, severity)]
    assert rule not in _rules(_ipynb(tmp_path, *near_miss))


def test_given_a_git_source_markdown_magic_line_should_report_nb05_and_not_its_near_miss(tmp_path):
    flagged = _git(tmp_path, f"# MARKDOWN {STARS}\n# MAGIC # Notes\n")
    clean = _git(tmp_path, f"# MARKDOWN {STARS}\n# # Notes\n")

    assert [(f.rule, f.cell, f.line, f.severity) for f in _findings(flagged)] == [("NB-05", 1, 1, "warning")]
    assert "NB-05" not in _rules(clean)


def test_given_configure_first_or_absent_should_not_report_nb01(tmp_path):
    after_markdown = _ipynb(tmp_path, ("markdown", "# Overview\n"), ("code", "%%configure\n{}\n"))
    no_configure = _ipynb(tmp_path, ("code", "x = 1\n"))

    assert "NB-01" not in _rules(after_markdown) | _rules(no_configure)


def test_given_git_source_magic_cells_should_not_be_silently_ignored(tmp_path):
    source = (
        "# Fabric notebook source\n"
        f"# CELL {STARS}\nx = 1\n"
        f"# CELL {STARS}\n# MAGIC %%configure\n# MAGIC {{}}\n"
        f"# CELL {STARS}\n# MAGIC %%sql\n# MAGIC SELECT 1\n"
    )

    found = {(f.rule, f.cell) for f in _findings(_git(tmp_path, source))}

    assert {("NB-01", 2), ("NB-03", 3)} <= found


def test_given_spark_antipatterns_should_warn_and_plain_python_should_pass(tmp_path):
    source = (
        "from pyspark.sql.functions import udf\n"
        "rows = df.collect()\n"
        "frame = df.toPandas()\n"
        "rdd = df.rdd\n"
        "f = udf(lambda x: x)\n"
        'data = spark.read.option("inferSchema", "true").json("input")\n'
    )

    findings = _findings(_ipynb(tmp_path, ("code", source)))

    assert {"SPK-01", "SPK-02", "SPK-03", "SPK-04"} <= {f.rule for f in findings}
    assert {f.severity for f in findings} == {"warning"}
    assert _findings(_ipynb(tmp_path, ("code", 'import json\nitems = json.loads("{}")\n'))) == []
    assert "SPK-04" not in _rules(_ipynb(tmp_path, ("code", 'df = spark.read.schema(my_schema).json("input")\n')))


def test_given_without_spark_usage_should_not_report_spark_rules(tmp_path):
    """The SPK- rules need a `pyspark` import or a `spark`/`sc` name: `df.collect()` alone is not Spark."""
    assert not _rules(_ipynb(tmp_path, ("code", "rows = df.collect()\nx = df.rdd\n"))) & {"SPK-01", "SPK-02"}


def test_given_broken_unanalyzed_and_dynamic_cells_should_locate_each_finding(tmp_path):
    notebook = _ipynb(
        tmp_path, ("code", "def broken(:\n    pass\n"), ("code", "%%scala\nval x = 1\n"), ("code", "x = eval(code)\n")
    )

    findings = _findings(notebook)

    assert [(f.rule, f.cell) for f in findings] == [("NB-02", 1), ("NB-03", 2), ("NB-06", 3)]
    assert all(f.line >= 1 for f in findings)


def test_given_a_cell_indented_as_a_whole_should_read_it_as_ipython_runs_it(tmp_path):
    """IPython drops the first line's indent from every line, so Fabric runs such a cell; a real
    parameters cell (the user's nb-verified-backups) is written this way."""
    indented = _ipynb(tmp_path, ("code", '    operation = "Backup"\n\n    result = eval(operation)\n'))
    uneven = _ipynb(tmp_path, ("code", '    operation = "Backup"\n  dataset = "Sample"\n'))
    comment_first = _ipynb(tmp_path, ("code", '# Parameters\n    operation = "Backup"\n'))

    assert [(f.rule, f.line) for f in _findings(indented)] == [("NB-06", 3)]
    assert [f.rule for f in _findings(uneven)] == ["NB-02"]
    assert [f.rule for f in _findings(comment_first)] == ["NB-02"]


def test_given_magic_like_text_inside_a_python_string_should_not_flag_it(tmp_path):
    assert _findings(_ipynb(tmp_path, ("code", 'text = """example\n%not_a_magic\n"""\n'))) == []


@pytest.mark.parametrize("metadata", [{"language_info": {"name": "scala"}}, {"kernelspec": {"name": "scala"}}])
def test_given_a_non_python_kernel_should_report_its_code_as_unanalyzed(tmp_path, metadata):
    notebook = _ipynb(tmp_path, ("code", 'println("hello")\n'), metadata=metadata)

    assert [f.rule for f in _findings(notebook)] == ["NB-03"]


def test_given_a_git_source_header_naming_a_scala_kernel_should_report_its_code_as_unanalyzed(tmp_path):
    source = (
        "# Fabric notebook source\n"
        f"# METADATA {STARS}\n"
        '# META {"kernel_info": {"name": "synapse_spark"}}\n'
        f"# CELL {STARS}\n"
        'println("hello")\n'
    )

    assert [f.rule for f in _findings(_git(tmp_path, source))] == ["NB-03"]


def test_given_a_git_source_cell_whose_own_metadata_is_not_python_should_report_nb03_not_nb02(tmp_path):
    """Fabric stores a `%%sql` cell with `"language": "sparksql"` in its own `# METADATA` block."""
    source = (
        f"# CELL {STARS}\n\n# MAGIC SELECT *\n# MAGIC FROM sales WHERE\n\n"
        f'# METADATA {STARS}\n\n# META {{"language": "sparksql"}}\n'
    )

    assert [(f.rule, f.severity) for f in _findings(_git(tmp_path, source))] == [("NB-03", "warning")]


@pytest.mark.parametrize(("name", "prefix"), [("notebook-content.sql", "--"), ("notebook-content.scala", "//"),
                                              ("notebook-content.r", "#")])
def test_given_a_sql_scala_or_r_notebook_should_report_nb03_per_code_cell_and_no_error(tmp_path, name, prefix):
    source = f"{prefix} CELL {STARS}\nfirst\n{prefix} CELL {STARS}\n{prefix} why\nsecond(\n"

    findings = _findings(_git(tmp_path, source, name))

    assert [(f.rule, f.cell, f.line, f.severity) for f in findings] == [
        ("NB-03", 1, 1, "warning"), ("NB-03", 2, 2, "warning")]


def test_given_a_scala_notebooks_markdown_magic_line_should_report_nb05_with_its_own_prefix(tmp_path):
    """The prefix is the file's (``//`` here); confirm on a real export in the fixtures task."""
    flagged = _git(tmp_path, f"// MARKDOWN {STARS}\n// MAGIC # Notes\n", "notebook-content.scala")
    empty = _git(tmp_path, f"// MARKDOWN {STARS}\n//\n", "notebook-content.scala")

    assert [f.rule for f in _findings(flagged)] == ["NB-05"]
    assert [f.rule for f in _findings(empty)] == ["NB-04"]


def test_given_repeated_inline_variable_lookups_should_report_nb07_but_not_a_single_one(tmp_path):
    repeated = "if notebookutils.variableLibrary.get('x'):\n    print(notebookutils.variableLibrary.get('y'))\n"
    single = "value = notebookutils.variableLibrary.get('x')\n"
    single_in_branch = "if notebookutils.variableLibrary.get('x'):\n    pass\n"

    assert "NB-07" in _rules(_ipynb(tmp_path, ("code", repeated)))
    assert "NB-07" not in _rules(_ipynb(tmp_path, ("code", single)))
    assert "NB-07" not in _rules(_ipynb(tmp_path, ("code", single_in_branch)))


def test_given_get_library_in_a_loop_should_report_nb07_but_not_a_single_lookup(tmp_path):
    looped = "for name in names:\n    library = notebookutils.variableLibrary.getLibrary(name)\n"
    once = "library = notebookutils.variableLibrary.getLibrary('settings')\n"

    assert "NB-07" in _rules(_ipynb(tmp_path, ("code", looped)))
    assert "NB-07" not in _rules(_ipynb(tmp_path, ("code", once)))


def test_given_findings_should_be_ordered_by_cell_then_line_then_rule(tmp_path):
    notebook = _ipynb(tmp_path, ("code", "spark\nx = eval(a)\nrows = spark.collect()\n"), ("markdown", "\n"))

    found = [(f.cell, f.line, f.rule) for f in _findings(notebook)]

    assert found == [(1, 2, "NB-06"), (1, 3, "SPK-01"), (2, 1, "NB-04")]


# Each message names what was found, why it matters and what to do, the way RDL's do.
_MESSAGES = [
    ("NB-01", [("code", "x = 1\n"), ("code", "%%configure\n{}\n")],
     ("%%configure comes after other code -- it applies only as the first cell a session runs, "
      "and a pipeline run fails; move it to the top")),
    ("NB-02", [("code", "def bad(:\n")],
     "Python can't parse this cell (invalid syntax) -- it fails when it runs, and no other check could read it"),
    ("NB-03", [("code", "%%sql\nSELECT 1\n")], "%%sql not checked -- fab-test reads Python only; review it by hand"),
    ("NB-03", [("code", "x = 1\n!ls -la\n")], "!ls not checked -- fab-test reads Python only; review it by hand"),
    ("NB-04", [("markdown", "\n")], "Markdown cell is empty -- delete it, or add the text it was meant to hold"),
    ("NB-06", [("code", "eval(code)\n")],
     ("eval() runs code built from a string -- an injection risk if any part comes from a parameter or data, "
      "and code no review can see; call the code directly")),
    ("NB-06", [("code", "exec(code)\n")],
     ("exec() runs code built from a string -- an injection risk if any part comes from a parameter or data, "
      "and code no review can see; call the code directly")),
    ("NB-07", [("code", "for x in values:\n    notebookutils.variableLibrary.getLibrary(x)\n")],
     ("variableLibrary.getLibrary() inside a loop -- every pass asks the service again; "
      "read the value once into a variable before the loop")),
    ("NB-07", [("code", "if notebookutils.variableLibrary.get('a'):\n    notebookutils.variableLibrary.get('b')\n")],
     ("variableLibrary.get() in conditional logic beside other lookups -- each one asks the service again; "
      "read each value once into a variable")),
    ("SPK-01", [("code", "rows = spark.table('t').toPandas()\n")],
     (".toPandas() brings every row to the driver -- a common cause of driver out-of-memory errors; "
      "filter or aggregate first, or take a sample")),
    ("SPK-02", [("code", "spark.table('t').rdd\n")],
     (".rdd leaves the DataFrame API -- Spark's Catalyst optimizer no longer plans the work; "
      "use DataFrame operations")),
    ("SPK-03", [("code", "spark\nF.udf(f)\n")],
     ("F.udf() makes a row-by-row Python UDF -- every row crosses between the JVM and Python; "
      "use a built-in function or a pandas UDF")),
    ("SPK-04", [("code", 'spark.read.option("multiLine", True).json("input")\n')],
     "spark.read.json() without .schema() -- Spark reads the whole input to infer one; declare the schema"),
]


@pytest.mark.parametrize(("rule", "cells", "message"), _MESSAGES, ids=[f"{m[0]}-{i}" for i, m in enumerate(_MESSAGES)])
def test_given_a_finding_should_say_what_was_found_why_it_matters_and_the_fix(tmp_path, rule, cells, message):
    assert {f.message for f in _findings(_ipynb(tmp_path, *cells)) if f.rule == rule} == {message}


def test_given_configure_contents_should_say_they_were_not_checked(tmp_path):
    messages = [f.message for f in _findings(_ipynb(tmp_path, ("code", "%%configure\n{}\n"))) if f.rule == "NB-03"]

    assert messages == ["%%configure settings not checked -- review the session settings by hand"]


def test_given_a_non_python_cell_should_name_its_language(tmp_path):
    notebook = _ipynb(tmp_path, ("code", "SELECT 1\n"), metadata={"language_info": {"name": "scala"}})

    assert [f.message for f in _findings(notebook)] == [
        "scala cell not checked -- fab-test reads Python only; review it by hand"]


def test_given_a_git_source_markdown_magic_line_should_say_fabric_shows_it_literally(tmp_path):
    notebook = _git(tmp_path, f"# Fabric notebook source\n\n# MARKDOWN {STARS}\n\n# MAGIC # Sales load\n")

    assert [f.message for f in _findings(notebook)] == [
        ("Markdown line starts with MAGIC -- Fabric marks magic commands that way only in code cells, "
         "so here it shows as literal text; delete the prefix")]

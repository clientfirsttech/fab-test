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


def _found(tmp_path, source):
    """Every ``(rule, line)`` a one-cell notebook holding ``source`` reports."""
    return [(f.rule, f.line) for f in _findings(_ipynb(tmp_path, ("code", source)))]


# (rule, failing cells, near-miss cells, line in cell, severity) -- the handoff's examples.
_EXAMPLES = [
    ("NB-01", [("code", "x = 1\n"), ("code", "%%configure\n{}\n")], [("code", "%%configure\n{}\n")], 1, "error"),
    ("NB-02", [("code", "def bad(:\n")], [("code", "pass\n")], 1, "error"),
    ("NB-03", [("code", "%%sql\nSELECT 1\n")], [("code", "pass\n")], 1, "info"),
    ("NB-06", [("code", "eval(code)\n")], [("code", "value = code\n")], 1, "warning"),
    ("NB-07", [("code", "for x in values:\n    notebookutils.variableLibrary.getLibrary(x)\n")],
     [("code", "notebookutils.variableLibrary.getLibrary('x')\n")], 2, "warning"),
    ("SPK-01", [("code", "spark.collect()\n")], [("code", "spark.limit(1)\n")], 1, "warning"),
    ("SPK-02", [("code", "spark.rdd\n")], [("code", "spark.schema\n")], 1, "warning"),
    ("SPK-03", [("code", "spark\nudf(f)\n")], [("code", "spark\nf(x)\n")], 2, "warning"),
    ("SPK-04", [("code", 'spark.read.xml("input")\n')], [("code", 'spark.read.schema(schema).xml("input")\n')], 1,
     "warning"),
    ("NB-08", [("code", "%%html\n<b>total</b>\n")], [("code", "%%sql\nSELECT 1\n")], 1, "warning"),
    ("NB-09", [("code", "%pip install semantic-link\n")], [("code", "import sempy\n")], 1, "warning"),
    ("NB-10", [("code", 'client_secret = "abc123"\n')], [("code", 'secret_name = "sql-password"\n')], 1, "warning"),
    ("SPK-05", [("code", 'spark.conf.set("spark.sql.adaptive.enabled", "false")\n')],
     [("code", 'spark.conf.set("spark.sql.adaptive.enabled", "true")\n')], 1, "warning"),
    ("SPK-06", [("code", 'spark.table("t").write.csv("Files/out")\n')],
     [("code", 'spark.table("t").write.format("delta").saveAsTable("t2")\n')], 1, "info"),
    ("SPK-08", [("code", "spark\nprint(total)\n")], [("code", "print(total)\n")], 2, "info"),
]


@pytest.mark.parametrize(("rule", "failing", "near_miss", "line", "severity"), _EXAMPLES, ids=[e[0] for e in _EXAMPLES])
def test_given_a_rules_example_should_report_it_once_where_it_is_and_not_on_its_near_miss(
    tmp_path, rule, failing, near_miss, line, severity
):
    matches = [f for f in _findings(_ipynb(tmp_path, *failing)) if f.rule == rule]

    assert [(f.cell, f.line, f.severity) for f in matches] == [(2 if rule == "NB-01" else 1, line, severity)]
    assert rule not in _rules(_ipynb(tmp_path, *near_miss))


def test_given_markdown_should_report_nothing(tmp_path):
    """NB-04 (empty Markdown) and NB-05 (MAGIC in Markdown) were dropped on 2026-12-09: no best practice backs them."""
    notebook = _git(tmp_path, f"# MARKDOWN {STARS}\n\n# MARKDOWN {STARS}\n# MAGIC # Notes\n")

    assert _findings(notebook) == []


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
        tmp_path, ("code", "def broken(:\n    pass\n"), ("code", "%%spark\nval x = 1\n"), ("code", "x = eval(code)\n")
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

    assert [(f.rule, f.severity) for f in _findings(_git(tmp_path, source))] == [("NB-03", "info")]


@pytest.mark.parametrize(("name", "prefix"), [("notebook-content.sql", "--"), ("notebook-content.scala", "//"),
                                              ("notebook-content.r", "#")])
def test_given_a_sql_scala_or_r_notebook_should_report_nb03_per_code_cell_and_no_error(tmp_path, name, prefix):
    source = f"{prefix} CELL {STARS}\nfirst\n{prefix} CELL {STARS}\n{prefix} why\nsecond(\n"

    findings = [f for f in _findings(_git(tmp_path, source, name)) if f.rule != "SPK-07"]

    assert [(f.rule, f.cell, f.line, f.severity) for f in findings] == [
        ("NB-03", 1, 1, "info"), ("NB-03", 2, 2, "info")]


@pytest.mark.parametrize(("source", "line"), [
    ("if notebookutils.variableLibrary.get('x'):\n    pass\n", 1),
    ("name = 'a' if flag else notebookutils.variableLibrary.get('x')\n", 1),
    ("if flag:\n    load(notebookutils.variableLibrary.get('x'))\n", 2),
], ids=["condition", "conditional-expression", "argument-in-branch"])
def test_given_one_inline_variable_lookup_in_logic_should_report_nb07(tmp_path, source, line):
    """Learn: avoid inline usage of notebookutils.variableLibrary.get() inside logic blocks -- even one."""
    assert _found(tmp_path, source) == [("NB-07", line)]


@pytest.mark.parametrize("source", [
    "value = notebookutils.variableLibrary.get('x')\n",
    "if flag:\n    value = notebookutils.variableLibrary.get('x')\nelse:\n    value = 'y'\n",
], ids=["top-level", "assigned-in-branch"])
def test_given_a_lookup_assigned_to_a_variable_should_not_report_nb07(tmp_path, source):
    assert "NB-07" not in _rules(_ipynb(tmp_path, ("code", source)))


def test_given_a_library_property_read_in_a_loop_should_report_nb07_even_from_another_cell(tmp_path):
    """Learn's own sample reads a property into a variable "to avoid throttling": each read is a lookup."""
    notebook = _ipynb(tmp_path, ("code", "settings = notebookutils.variableLibrary.getLibrary('MyVL')\n"),
                      ("code", "for day in days:\n    load(settings.lakehouse_name, day)\n"))
    hoisted = _ipynb(tmp_path, ("code", ("settings = notebookutils.variableLibrary.getLibrary('MyVL')\n"
                                         "lakehouse = settings.lakehouse_name\n"
                                         "for day in days:\n    load(lakehouse, day)\n")))

    assert [(f.rule, f.cell, f.line) for f in _findings(notebook)] == [("NB-07", 2, 2)]
    assert "NB-07" not in _rules(hoisted)


def test_given_get_library_in_a_loop_should_report_nb07_but_not_a_single_lookup(tmp_path):
    looped = "for name in names:\n    library = notebookutils.variableLibrary.getLibrary(name)\n"
    once = "library = notebookutils.variableLibrary.getLibrary('settings')\n"

    assert "NB-07" in _rules(_ipynb(tmp_path, ("code", looped)))
    assert "NB-07" not in _rules(_ipynb(tmp_path, ("code", once)))


def test_given_findings_should_be_ordered_by_cell_then_line_then_rule(tmp_path):
    notebook = _ipynb(tmp_path, ("code", "spark\nx = eval(a)\nrows = spark.collect()\n"), ("code", "eval(b)\n"))

    found = [(f.cell, f.line, f.rule) for f in _findings(notebook)]

    assert found == [(1, 2, "NB-06"), (1, 3, "SPK-01"), (2, 1, "NB-06")]


# Each message names what was found, why it matters and what to do, the way RDL's do.
_MESSAGES = [
    ("NB-01", [("code", "x = 1\n"), ("code", "%%configure\n{}\n")],
     ("%%configure comes after other code -- it applies only as the first cell a session runs, "
      "and a pipeline run fails; move it to the top")),
    ("NB-02", [("code", "def bad(:\n")],
     "Python can't parse this cell (invalid syntax) -- it fails when it runs, and no other check could read it"),
    ("NB-03", [("code", "%%sql\nSELECT 1\n")],
     "%%sql not checked -- fab-test reads Python only, so a problem here goes unreported; review it by hand"),
    ("NB-03", [("code", "x = 1\n!ls -la\n")],
     "!ls not checked -- fab-test reads Python only, so a problem here goes unreported; review it by hand"),
    ("NB-06", [("code", "eval(code)\n")],
     ("eval() runs code built from a string -- an injection risk if any part comes from a parameter or data, "
      "and code no review can see; call the code directly")),
    ("NB-06", [("code", "exec(code)\n")],
     ("exec() runs code built from a string -- an injection risk if any part comes from a parameter or data, "
      "and code no review can see; call the code directly")),
    ("NB-07", [("code", "for x in values:\n    notebookutils.variableLibrary.getLibrary(x)\n")],
     ("variableLibrary.getLibrary() inside a loop -- repeated lookups can be throttled; "
      "read the value once into a variable before the loop")),
    ("NB-07", [("code", "if notebookutils.variableLibrary.get('a'):\n    pass\n")],
     ("variableLibrary.get() inline in conditional logic -- each evaluation is a lookup, and repeated lookups "
      "can be throttled; read the value into a variable first")),
    ("NB-07", [("code", "lib = notebookutils.variableLibrary.getLibrary('VL')\nfor d in days:\n    lib.lh\n")],
     ("lib.lh read inside a loop -- each read is a variable-library lookup, and repeated lookups can be "
      "throttled; read it into a variable before the loop")),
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
    ("SPK-04", [("code", 'spark.read.format("xml").load("input")\n')],
     "spark.read.xml() without .schema() -- Spark reads the whole input to infer one; declare the schema"),
    ("SPK-02", [("code", "sc.parallelize(rows)\n")],
     ("sc.parallelize() creates an RDD -- Spark's Catalyst optimizer doesn't plan RDD work; "
      "build a DataFrame with spark.createDataFrame() or spark.read")),
    ("SPK-03", [("code", "spark\n@udf\ndef shout(text):\n    return text.upper()\n")],
     ("@udf makes a row-by-row Python UDF -- every row crosses between the JVM and Python; "
      "use a built-in function or a pandas UDF")),
    ("SPK-03", [("code", "spark.udf.register('shout', lambda text: text.upper())\n")],
     ("spark.udf.register() makes a row-by-row Python UDF -- every row crosses between the JVM and Python; "
      "use a built-in function or a pandas UDF")),
    ("NB-08", [("code", "%%html\n<b>total</b>\n")],
     ("%%html isn't supported when a pipeline runs the notebook -- Fabric pipelines run only %%pyspark, %%spark, "
      "%%csharp, %%sql and %%configure; rewrite the cell in one of those, or keep it out of pipeline runs")),
    ("NB-09", [("code", "%pip install semantic-link\n")],
     ("%pip install inline -- pipeline runs turn inline installs off by default, and versions can change from "
      "run to run; install the library in an environment")),
    ("NB-09", [("code", "!pip install semantic-link\n")],
     ("!pip install inline -- it reaches the Spark driver only, pipeline runs turn inline installs off by default, "
      "and versions can change from run to run; install the library in an environment")),
    ("NB-10", [("code", 'client_secret = "abc123"\n')],
     ("client_secret is a string literal -- anyone who can read the notebook or its Git history has the secret; "
      "read it from Azure Key Vault with notebookutils.credentials.getSecret()")),
    ("NB-10", [("code", 'connect(password="abc123")\n')],
     ("password= is a string literal -- anyone who can read the notebook or its Git history has the secret; "
      "read it from Azure Key Vault with notebookutils.credentials.getSecret()")),
    ("SPK-05", [("code", 'spark.conf.set("spark.sql.adaptive.enabled", False)\n')],
     ("spark.sql.adaptive.enabled set to false -- without adaptive query execution Spark can't tune shuffle "
      "partitions or handle skewed data at run time; leave AQE on")),
    ("SPK-06", [("code", 'spark.table("t").write.mode("overwrite").json("Files/out")\n')],
     ("JSON write -- JSON doesn't embed a schema and isn't compact, so every later read is slower; "
      "write Delta (ACID guarantees, faster reads) unless another system needs JSON")),
    ("SPK-08", [("code", "spark\nprint(total)\n")],
     ("print() burdens the Spark driver, and its output can't be searched in the driver logs -- "
      "log with log4j instead (logger.info, logger.error)")),
]


@pytest.mark.parametrize(("rule", "cells", "message"), _MESSAGES, ids=[f"{m[0]}-{i}" for i, m in enumerate(_MESSAGES)])
def test_given_a_finding_should_say_what_was_found_why_it_matters_and_the_fix(tmp_path, rule, cells, message):
    assert {f.message for f in _findings(_ipynb(tmp_path, *cells)) if f.rule == rule} == {message}


def test_given_a_configure_cell_first_should_report_nothing(tmp_path):
    """NB-01 is the check for %%configure; NB-03 no longer notes its settings (2026-12-09)."""
    assert _findings(_ipynb(tmp_path, ("code", "%%configure\n{}\n"), ("code", "x = 1\n"))) == []


def test_given_a_non_python_cell_should_name_its_language(tmp_path):
    notebook = _ipynb(tmp_path, ("code", "SELECT 1\n"), metadata={"language_info": {"name": "scala"}})

    assert [f.message for f in _findings(notebook)] == [
        "scala cell not checked -- fab-test reads Python only, so a problem here goes unreported; review it by hand"]


# --- NB-08 and NB-09: magics a pipeline run can't use ------------------------------------------


@pytest.mark.parametrize("magic", ["%%pyspark", "%%spark", "%%csharp", "%%sql", "%%configure", "%%sparkr"])
def test_given_a_cell_magic_pipelines_support_should_not_report_nb08(tmp_path, magic):
    """Learn: only %%pyspark, %%spark, %%csharp, %%sql and %%configure run in a pipeline; %%sparkr is SPK-07's."""
    assert "NB-08" not in _rules(_ipynb(tmp_path, ("code", f"{magic}\nbody\n")))


def test_given_a_python_cell_starting_with_an_unsupported_magic_should_report_nb08_and_nb03(tmp_path):
    assert _rules(_ipynb(tmp_path, ("code", "%%time\ntotal = 1\n"))) == {"NB-03", "NB-08"}


@pytest.mark.parametrize("line", ["%pip install x", "%conda install x", "!pip install x", "!pip3 install x"])
def test_given_an_inline_install_should_report_nb09_and_not_nb03(tmp_path, line):
    """NB-09 reads the install line, so NB-03's "not checked" no longer applies to it."""
    findings = _findings(_ipynb(tmp_path, ("code", f"{line}\nimport x\n")))

    assert [(f.rule, f.line) for f in findings] == [("NB-09", 1)]


def test_given_an_install_and_another_magic_should_report_nb03_for_the_other_one(tmp_path):
    findings = _findings(_ipynb(tmp_path, ("code", "%pip install x\n%run helpers\n")))

    assert sorted((f.rule, f.line) for f in findings) == [("NB-03", 2), ("NB-09", 1)]


@pytest.mark.parametrize("line", ["%pip list", "!pip freeze"])
def test_given_pip_without_install_should_not_report_nb09(tmp_path, line):
    assert "NB-09" not in _rules(_ipynb(tmp_path, ("code", f"{line}\n")))


# --- NB-10: secrets in plain text ---------------------------------------------------------------


@pytest.mark.parametrize("source", [
    'password = "abc123"\n', 'self.sql_password = "abc123"\n', 'sas_token = "sv=2024"\n',
    'connect(client_secret="abc123")\n', 'PWD = "abc123"\n',
], ids=["name", "attribute", "token", "keyword", "upper-case"])
def test_given_a_password_like_name_given_a_string_should_report_nb10(tmp_path, source):
    """Ruff S105/S106's name pattern: password, pass(phrase), pwd, token or secret as a word of the name."""
    assert _found(tmp_path, source) == [("NB-10", 1)]


@pytest.mark.parametrize("source", [
    'password = ""\n', 'secret_name = "sql-password"\n', 'token_url = "https://login"\n',
    'key_vault_password_id = "x"\n', 'mytoken = "x"\n',
    'password = notebookutils.credentials.getSecret(vault, secret_name)\n', 'password = 42\n',
], ids=["empty", "secret-name", "token-url", "id-suffix", "not-a-word", "from-key-vault", "not-a-string"])
def test_given_a_secret_reference_or_no_literal_should_not_report_nb10(tmp_path, source):
    """Unlike Ruff, a name for a secret's name or location (``secret_name``, ``token_url``) holds no secret."""
    assert "NB-10" not in _rules(_ipynb(tmp_path, ("code", source)))


# --- SPK fixes and new SPK rules -----------------------------------------------------------------


@pytest.mark.parametrize("source", [
    "import gc\nspark\ngc.collect()\n",
    "import gc as garbage\nspark\ngarbage.collect()\n",
    "spark\ntotal = df.agg(F.sum('x')).collect()[0][0]\n",
    "spark\ncounts = df.groupBy('k').count().collect()\n",
    "spark\nsample = df.limit(100).toPandas()\n",
    "spark\nstats = df.describe().toPandas()\n",
], ids=["gc", "gc-alias", "agg", "group-by", "limit", "describe"])
def test_given_a_module_collect_or_a_bounded_result_should_not_report_spk01(tmp_path, source):
    """Learn: driver OOM comes from pulling too much data to the driver; an aggregate or a limit is small."""
    assert "SPK-01" not in _rules(_ipynb(tmp_path, ("code", source)))


@pytest.mark.parametrize(("source", "found"), [
    ("spark\ndf.filter(df.x > 1).collect()\n", [("SPK-01", 2)]),
    ("spark\ndf.rdd.countByKey()\n", [("SPK-01", 2), ("SPK-02", 2)]),
], ids=["filtered", "count-by-key"])
def test_given_an_unbounded_collect_should_still_report_spk01(tmp_path, source, found):
    assert _found(tmp_path, source) == found


@pytest.mark.parametrize(("source", "line"), [
    ("spark\n@udf(returnType='string')\ndef f(x):\n    return x\n", 2),
    ("spark\n@F.udf\ndef f(x):\n    return x\n", 2),
    ("spark\ndef shout(text):\n    return text.upper()\nspark.udf.register('shout', shout)\n", 4),
], ids=["decorator-call", "attribute-decorator", "register-function"])
def test_given_a_python_udf_by_decorator_or_registration_should_report_spk03(tmp_path, source, line):
    assert _found(tmp_path, source) == [("SPK-03", line)]


@pytest.mark.parametrize("source", [
    "spark\n@pandas_udf('string')\ndef f(s):\n    return s\n",
    "spark\n@pandas_udf('string')\ndef f(s):\n    return s\nspark.udf.register('f', f)\n",
    "spark\nspark.udf.registerJavaFunction('f', 'com.example.F')\n",
], ids=["pandas-udf", "register-pandas-udf", "java-udf"])
def test_given_a_vectorized_or_jvm_udf_should_not_report_spk03(tmp_path, source):
    assert "SPK-03" not in _rules(_ipynb(tmp_path, ("code", source)))


@pytest.mark.parametrize("source", [
    'spark.read.json("input", schema=order_schema)\n',
    'spark.read.json("input", order_schema)\n',
    'spark.read.option("samplingRatio", 0.1).json("input")\n',
    'spark.read.options(samplingRatio=0.1).json("input")\n',
    'spark.read.format("json").schema(order_schema).load("input")\n',
    'spark.read.format("delta").load("input")\n',
], ids=["schema-keyword", "schema-positional", "sampling-ratio", "sampling-options", "format-schema", "delta"])
def test_given_a_schema_or_sampling_should_not_report_spk04(tmp_path, source):
    """Learn accepts samplingRatio as a mitigation, with the caveat that an unrepresentative sample can fail."""
    assert "SPK-04" not in _rules(_ipynb(tmp_path, ("code", source)))


@pytest.mark.parametrize("source", [
    "spark.sparkContext.textFile('input')\n", "sc.wholeTextFiles('input')\n",
], ids=["spark-context", "sc"])
def test_given_an_rdd_made_from_the_spark_context_should_report_spk02(tmp_path, source):
    assert _found(tmp_path, source) == [("SPK-02", 1)]


@pytest.mark.parametrize("source", [
    'spark.sql("SET spark.sql.adaptive.enabled = false")\n',
    'SparkSession.builder.config("spark.sql.adaptive.enabled", "False")\n',
], ids=["sql-set", "builder"])
def test_given_aqe_turned_off_another_way_should_report_spk05(tmp_path, source):
    assert _found(tmp_path, "spark\n" + source) == [("SPK-05", 2)]


@pytest.mark.parametrize("source", [
    'spark.table("t").write.format("csv").save("Files/out")\n',
    'spark.table("t").write.text("Files/out")\n',
], ids=["format-csv", "text"])
def test_given_another_row_format_write_should_report_spk06(tmp_path, source):
    assert _found(tmp_path, source) == [("SPK-06", 1)]


@pytest.mark.parametrize("source", ["spark\npdf.to_csv('out.csv')\n", "orders = spark.read.csv('in.csv')\n"],
                         ids=["pandas-write", "spark-read"])
def test_given_a_pandas_write_or_a_csv_read_should_not_report_spk06(tmp_path, source):
    assert "SPK-06" not in _rules(_ipynb(tmp_path, ("code", source)))


def test_given_r_cells_should_report_spk07_once_at_the_first(tmp_path):
    """Learn: Spark 4.0 deprecates SparkR; migrate to Python or PySpark. One finding per notebook, not per cell."""
    source = f"# CELL {STARS}\ndf <- read.df('x')\n# CELL {STARS}\nshowDF(df)\n"

    findings = [f for f in _findings(_git(tmp_path, source, "notebook-content.r")) if f.rule == "SPK-07"]

    assert [(f.cell, f.line, f.severity, f.message) for f in findings] == [(1, 1, "warning", (
        "R cell runs on SparkR -- Spark 4.0 deprecates SparkR, so a later runtime can drop it; "
        "migrate the notebook's R code to PySpark"))]


def test_given_a_sparkr_cell_in_a_python_notebook_should_report_spk07(tmp_path):
    source = (f"# CELL {STARS}\nx = 1\n# CELL {STARS}\n# MAGIC %%sparkr\n# MAGIC showDF(df)\n"
              f'# METADATA {STARS}\n# META {{"language": "r"}}\n')

    assert [(f.cell, f.line) for f in _findings(_git(tmp_path, source)) if f.rule == "SPK-07"] == [(2, 1)]


def test_given_print_without_spark_should_not_report_spk08(tmp_path):
    assert "SPK-08" not in _rules(_ipynb(tmp_path, ("code", "print('done')\n")))

"""Unit tests for scripts/_notebook_source.py -- reading every format Fabric
writes for a notebook (Notebook Hygiene epic, "Fabric notebook formats").

Real files under tmp_path, no mocks. The format facts come from Microsoft's
notebook definition reference (Git-source per-cell ``# METADATA`` blocks,
``notebook-content.{py,sql,scala,r}``); the live test that reads a real
Fabric export arrives with the epic's Service mode task.

    pytest tests/test_notebook_source.py
"""

import json

import pytest

from fab_test.scripts._notebook_source import (
    NotebookParseError,
    is_python,
    load_notebook,
)

pytestmark = pytest.mark.notebook

STARS = "*" * 20

PYSPARK = f"""# Fabric notebook source

# METADATA {STARS}

# META {{
# META   "kernel_info": {{
# META     "name": "synapse_pyspark"
# META   }},
# META   "dependencies": {{}}
# META }}

# MARKDOWN {STARS}

# # Load sales

# CELL {STARS}

df = spark.read.table("sales")
rows = df.count()

# METADATA {STARS}

# META {{
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }}

# CELL {STARS}

# MAGIC %%sql
# MAGIC SELECT 1

# METADATA {STARS}

# META {{
# META   "language": "sparksql",
# META   "language_group": "synapse_pyspark"
# META }}
"""


def _write(tmp_path, name, text):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="")
    return path


def _git(prefix, kernel, cells):
    """A Git-source notebook: ``cells`` is [(kind, lines, cell_meta or None)]."""
    out = [f"{prefix} Fabric notebook source", ""]
    if kernel is not None:
        out += [f"{prefix} METADATA {STARS}", "", f'{prefix} META {{"kernel_info": {{"name": "{kernel}"}}}}', ""]
    for kind, lines, meta in cells:
        out += [f"{prefix} {kind} {STARS}", "", *lines, ""]
        if meta is not None:
            out += [f"{prefix} METADATA {STARS}", "", f"{prefix} META {json.dumps(meta)}", ""]
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------- #
# Git-source: cells, per-cell metadata, line numbers
# --------------------------------------------------------------------------- #


def test_given_git_source_cells_with_metadata_blocks_should_parse_metadata_and_keep_it_out_of_source(tmp_path):
    notebook = load_notebook(_write(tmp_path, "nb.Notebook/notebook-content.py", PYSPARK))

    assert notebook["fabricGitSource"] is True
    assert notebook["metadata"] == {"kernel_info": {"name": "synapse_pyspark"}, "dependencies": {}}
    assert [c["cell_type"] for c in notebook["cells"]] == ["markdown", "code", "code"]
    code = notebook["cells"][1]
    assert code["source"] == ['df = spark.read.table("sales")\n', "rows = df.count()\n"]
    assert code["metadata"] == {"language": "python", "language_group": "synapse_pyspark"}
    # The MAGIC prefix comes off a code cell, so %%sql reads as the magic it is.
    assert notebook["cells"][2]["source"] == ["%%sql\n", "SELECT 1\n"]


def test_given_git_source_cells_should_record_each_cells_first_line_in_the_file(tmp_path):
    notebook = load_notebook(_write(tmp_path, "notebook-content.py", PYSPARK))

    lines = PYSPARK.splitlines()
    assert [c["first_line"] for c in notebook["cells"]] == [14, 18, 30]
    assert [lines[n - 1] for n in (14, 18, 30)] == ["# # Load sales", 'df = spark.read.table("sales")', "# MAGIC %%sql"]


def test_given_blank_lines_around_a_cell_should_trim_them_so_line_one_is_its_first_line(tmp_path):
    text = f"# CELL {STARS}\n\n\nx = 1\n\ny = 2\n\n\n"
    cell = load_notebook(_write(tmp_path, "notebook-content.py", text))["cells"][0]

    assert cell["source"] == ["x = 1\n", "\n", "y = 2\n"]
    assert cell["first_line"] == 4


def test_given_crlf_line_endings_and_a_bom_should_still_find_every_marker(tmp_path):
    path = tmp_path / "notebook-content.py"
    path.write_bytes(b"\xef\xbb\xbf" + PYSPARK.replace("\n", "\r\n").encode("utf-8"))

    notebook = load_notebook(path)

    assert [c["cell_type"] for c in notebook["cells"]] == ["markdown", "code", "code"]
    assert notebook["cells"][1]["metadata"]["language"] == "python"


def test_given_a_parameters_cell_marker_should_start_a_code_cell_marked_as_parameters(tmp_path):
    text = f"# CELL {STARS}\n\nx = 1\n\n# PARAMETERS CELL {STARS}\n\nrun_date = ''\n"
    cells = load_notebook(_write(tmp_path, "notebook-content.py", text))["cells"]

    assert [(c["cell_type"], c["source"], c.get("parameters", False)) for c in cells] == [
        ("code", ["x = 1\n"], False),
        ("code", ["run_date = ''\n"], True),
    ]


def test_given_a_markdown_cell_should_keep_its_commented_lines_as_written(tmp_path):
    # The reader keeps Markdown as Fabric stores it, `# MAGIC` included; no rule rewrites it.
    text = f"# MARKDOWN {STARS}\n\n# MAGIC # Heading\n# text\n"
    cell = load_notebook(_write(tmp_path, "notebook-content.py", text))["cells"][0]

    assert cell["source"] == ["# MAGIC # Heading\n", "# text\n"]


# --------------------------------------------------------------------------- #
# Cell language
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("kernel", "cell_meta", "language", "python"),
    [
        ("synapse_pyspark", {"language": "python"}, "python", True),
        ("synapse_pyspark", {"language": "sparksql"}, "sparksql", False),
        ("synapse_pyspark", None, "synapse_pyspark", True),
        # A Python (non-Spark) notebook's kernel name isn't documented; the
        # cell's own language decides, so it is analyzed either way.
        ("jupyter", {"language": "python"}, "python", True),
        # Unknown kernel and no cell language: conservatively not Python.
        ("synapse_spark", None, "synapse_spark", False),
        (None, None, "python", True),
    ],
)
def test_given_kernel_and_cell_metadata_should_resolve_the_cells_language(
    tmp_path, kernel, cell_meta, language, python
):
    text = _git("#", kernel, [("CELL", ["x = 1"], cell_meta)])
    cell = load_notebook(_write(tmp_path, "notebook-content.py", text))["cells"][0]

    assert (cell["language"], is_python(cell)) == (language, python)


@pytest.mark.parametrize(
    ("suffix", "prefix", "language"),
    [(".sql", "--", "sparksql"), (".scala", "//", "scala"), (".r", "#", "r")],
)
def test_given_a_non_python_notebook_file_should_parse_it_with_its_comment_prefix_as_not_python(
    tmp_path, suffix, prefix, language
):
    text = _git(prefix, None, [("CELL", ["SELECT 1"], None), ("MARKDOWN", [f"{prefix} # Notes"], None)])
    notebook = load_notebook(_write(tmp_path, f"nb.Notebook/notebook-content{suffix}", text))

    assert [(c["cell_type"], c["language"], is_python(c)) for c in notebook["cells"]] == [
        ("code", language, False),
        ("markdown", language, False),
    ]


def test_given_a_sql_notebook_written_with_python_comment_markers_should_not_read_them_as_markers(tmp_path):
    # Near-miss for the prefix table: `#` lines in a .sql file are content, so
    # the header is refused rather than parsed as cells.
    text = _git("#", None, [("CELL", ["SELECT 1"], None)])

    with pytest.raises(NotebookParseError, match="line 1: unexpected content before the first cell"):
        load_notebook(_write(tmp_path, "notebook-content.sql", text))


def test_given_a_magic_line_in_a_sql_notebook_should_strip_its_own_prefix(tmp_path):
    text = _git("--", None, [("CELL", ["-- MAGIC %%pyspark", "-- MAGIC x = 1"], {"language": "python"})])
    cell = load_notebook(_write(tmp_path, "notebook-content.sql", text))["cells"][0]

    assert (cell["source"], is_python(cell)) == (["%%pyspark\n", "x = 1\n"], True)


# --------------------------------------------------------------------------- #
# .Notebook folders
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("suffix", [".py", ".sql", ".scala", ".r"])
def test_given_a_notebook_folder_should_read_its_content_file(tmp_path, suffix):
    prefix = {".sql": "--", ".scala": "//"}.get(suffix, "#")
    _write(tmp_path, f"Sales.Notebook/notebook-content{suffix}", _git(prefix, None, [("CELL", ["x"], None)]))
    _write(tmp_path, "Sales.Notebook/.platform", "{}")

    notebook = load_notebook(tmp_path / "Sales.Notebook")

    assert notebook["path"] == tmp_path / "Sales.Notebook" / f"notebook-content{suffix}"


def test_given_a_notebook_folder_without_a_content_file_should_name_the_files_it_looked_for(tmp_path):
    _write(tmp_path, "Sales.Notebook/.platform", "{}")

    with pytest.raises(NotebookParseError, match=r"Sales\.Notebook.*notebook-content\.py.*notebook-content\.r"):
        load_notebook(tmp_path / "Sales.Notebook")


def test_given_a_notebook_folder_with_two_content_files_should_refuse_to_guess(tmp_path):
    _write(tmp_path, "Sales.Notebook/notebook-content.py", _git("#", None, [("CELL", ["x"], None)]))
    _write(tmp_path, "Sales.Notebook/notebook-content.sql", _git("--", None, [("CELL", ["x"], None)]))

    with pytest.raises(NotebookParseError, match=r"notebook-content\.py, notebook-content\.sql"):
        load_notebook(tmp_path / "Sales.Notebook")


# --------------------------------------------------------------------------- #
# ipynb
# --------------------------------------------------------------------------- #


def _ipynb(cells, metadata=None, nbformat=4):
    return json.dumps({"nbformat": nbformat, "nbformat_minor": 5, "metadata": metadata or {}, "cells": cells})


def test_given_an_ipynb_should_read_cells_and_take_language_from_fabrics_cell_metadata(tmp_path):
    cells = [
        {"cell_type": "code", "source": ["x = 1\n"], "metadata": {"microsoft": {"language": "python"}}},
        {"cell_type": "code", "source": "SELECT 1", "metadata": {"microsoft": {"language": "sparksql"}}},
        {"cell_type": "markdown", "source": ["# Notes\n"], "metadata": {}},
    ]
    notebook = load_notebook(_write(tmp_path, "nb.ipynb", _ipynb(cells, {"language_info": {"name": "python"}})))

    assert notebook["fabricGitSource"] is False
    assert [(c["cell_type"], c["source"], c["language"], is_python(c)) for c in notebook["cells"]] == [
        ("code", ["x = 1\n"], "python", True),
        ("code", ["SELECT 1"], "sparksql", False),
        ("markdown", ["# Notes\n"], "python", True),
    ]


def test_given_an_ipynb_with_a_scala_kernel_should_resolve_cells_as_not_python(tmp_path):
    cells = [{"cell_type": "code", "source": ["val x = 1\n"], "metadata": {}}]
    text = _ipynb(cells, {"kernelspec": {"name": "scala", "language": "scala"}})
    cell = load_notebook(_write(tmp_path, "nb.ipynb", text))["cells"][0]

    assert (cell["language"], is_python(cell)) == ("scala", False)


# --------------------------------------------------------------------------- #
# Notebooks that can't be read
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("name", "text", "reason"),
    [
        ("notebook-content.py", "# Fabric notebook source\n\nx = 1\n", "before the first cell"),
        ("notebook-content.py", "# Fabric notebook source\n", "no cells"),
        ("notebook-content.py", f"# METADATA {STARS}\n# META {{not json\n# CELL {STARS}\nx\n", "notebook metadata"),
        ("notebook-content.py", f"# CELL {STARS}\nx\n# METADATA {STARS}\n# META [1\n", r"cell 1 metadata"),
        ("notebook-content.py", f"# CELL {STARS}\nx\n# METADATA {STARS}\n# META {{}}\ny = 2\n", r"cell 1 metadata"),
        ("nb.ipynb", _ipynb([], nbformat=3), "nbformat 4"),
        ("nb.ipynb", "{", "not valid JSON"),
        ("nb.ipynb", json.dumps({"nbformat": 4, "cells": {}}), "cells list"),
        ("nb.ipynb", _ipynb([{"cell_type": "code", "source": None}]), "cell 1"),
        ("nb.ipynb", _ipynb([{"cell_type": "output", "source": ""}]), "cell 1"),
        ("nb.ipynb", _ipynb([], {"kernelspec": "python"}), "kernelspec"),
        ("notes.txt", "x", r"\.py, \.sql, \.scala, \.r or \.ipynb"),
    ],
)
def test_given_an_unreadable_notebook_should_raise_a_parse_error_naming_the_problem(tmp_path, name, text, reason):
    with pytest.raises(NotebookParseError, match=reason):
        load_notebook(_write(tmp_path, name, text))


def test_given_a_missing_file_should_raise_a_parse_error_not_an_os_error(tmp_path):
    with pytest.raises(NotebookParseError, match=r"missing.ipynb"):
        load_notebook(tmp_path / "missing.ipynb")

# Notebook Rule Set

Rules for `fab-test notebook` ([Notebook Hygiene epic](../tasks/notebook-hygiene-epic.md)). They are ported from a standalone checker (supplied separately; checksums below) and renamed to category IDs like `rdl`'s (`DS-`, `ACC-`): `NB-` for notebook structure and analysis coverage, `SPK-` for Spark patterns. The former `FAB###` ID is kept in the catalog for anyone moving from the standalone checker.

These are project-defined static checks, not a Microsoft analyzer. Fabric's [Spark best practices series](https://learn.microsoft.com/en-us/fabric/data-engineering/spark-best-practices-overview) is the first source wherever it covers a rule: [Spark Basics](https://learn.microsoft.com/en-us/fabric/data-engineering/spark-best-practices-basics) for SPK-01 to SPK-06 and SPK-08, [Development and Monitoring](https://learn.microsoft.com/en-us/fabric/data-engineering/spark-best-practices-development-monitoring) for NB-01, NB-07 and SPK-07, and [Security](https://learn.microsoft.com/en-us/fabric/data-engineering/spark-best-practices-security) for NB-10. NB-02, NB-03, NB-08 and NB-09 cite the Fabric notebook and library docs. No Learn page covers `eval` or `exec`, so NB-06 links Ruff's rule docs. Databricks and Palantir material is never cited.

On 2026-12-09 every rule was reviewed against that series (epic: *Rule review*). NB-04 (empty Markdown) and NB-05 (`MAGIC` in Markdown) were dropped, since no best practice backs them. NB-03 became an `info` note. NB-08, NB-09, NB-10 and SPK-05 to SPK-08 were added, and SPK-01 to SPK-04 and NB-07 were tightened. Every finding message says what was found, why it matters, and the fix.

Ruff has no PySpark rules, so the Spark best practices are the standard. Where Ruff makes the same check, the catalog's `ruff` field names that rule.

| ID | Former | Severity | Ruff | Detection |
|---|---|---|---|---|
| NB-01 | FAB001 | error | | A `%%configure` cell follows another nonempty executable cell. |
| NB-02 | FAB002 | error | invalid-syntax | A Python code cell cannot be parsed. |
| NB-03 | FAB003 | info | | Code fab-test can't read: a cell or line magic, a shell command, a non-Python cell or kernel, or a `.sql`/`.scala`/`.r` notebook. Not `%%configure` (NB-01) or an inline install (NB-09). |
| NB-06 | FAB105 | warning | S307, S102 | An `eval` or `exec` call. |
| NB-07 | FAB106 | warning | | `notebookutils.variableLibrary.get` inline in conditional logic (not as a plain assignment), `.get`/`.getLibrary` inside a loop, or a property of a `getLibrary` object read inside a loop. |
| NB-08 | | warning | | A cell magic other than `%%pyspark`, `%%spark`, `%%csharp`, `%%sql`, `%%configure` (and `%%sparkr`, left to SPK-07): Fabric pipelines run only those. |
| NB-09 | | warning | | `%pip install`, `%conda install` or `!pip install`: off by default in pipeline runs, and versions can change between runs; `!pip` installs on the driver only. |
| NB-10 | | warning | S105, S106 | A non-empty string literal assigned or passed to a password-like name (Ruff's pattern), except names ending `_name`, `_url`, `_id` and similar, which name a secret rather than hold one. |
| SPK-01 | FAB101 | warning | | `collect`, `countByKey` or `toPandas`, unless on an imported module (`gc.collect()`) or after `agg`, `groupBy`, `limit`, `describe` or `summary`. |
| SPK-02 | FAB102 | warning | | `.rdd`, or an RDD made from `sc` or `sparkContext` (`parallelize`, `textFile` and the like). |
| SPK-03 | FAB103 | warning | | A Python `udf` call or `@udf` decorator, or `spark.udf.register` with a lambda or plain function; pandas UDFs pass. |
| SPK-04 | FAB104 | warning | | A `spark.read` JSON/XML read (`.json`, `.xml`, or `.format(...).load`) with no schema and no `samplingRatio`. |
| SPK-05 | | warning | | `spark.sql.adaptive.enabled` set to false via `conf.set`, `builder.config` or SQL `SET`. |
| SPK-06 | | info | | A DataFrame write in CSV, JSON or text. |
| SPK-07 | | warning | | An R cell or R notebook (SparkR, deprecated in Spark 4.0), once per notebook. |
| SPK-08 | | info | T201 | `print()`. |

All `SPK-` rules except SPK-07 apply only when the parser sees a `pyspark` import or a `spark`/`sc` name. That is a heuristic, not a type check. Each rule also reports its applicability:
- `applicable`;
- `not_applicable`: its target was absent;
- `unknown`: syntax errors, unanalyzed code or dynamic code prevent a reliable answer.

In fab-test's report, a rule that applied with no finding is `passed`. One that is `not_applicable` or `unknown` is `skipped` with its reason, never `passed`.

## Handoff checksums

SHA-256 over UTF-8 with LF line endings, as the handoff states them:

| File | SHA-256 |
|---|---|
| `scripts/fabric_notebook_hygiene.py` | `2c659eddf769e68106a921a9c945867bed7b42a838decf3b4ae1e3bc7d39d0be` |
| `tests/test_fabric_notebook_hygiene.py` | `8677b5be85bef4a14915ec6fea54af09b3cc81248938f655ad15c8703e7716de` |
| `docs/FABRIC-NOTEBOOK-HYGIENE.md` | `48dae1153dc855a5d70fb79614adc26ffe9a0ebbe8bf3a6199276b4b3e131442` |
| `docs/FABRIC-NOTEBOOK-HYGIENE-RULES.md` | `3a72be08cbd9111de4310fba800afd42ac30f42a2482fa27f23f7a9e07f129a3` |

## Not checked

A clean run does not establish that a notebook works, is secure, or performs. Runtime version, native execution, partition sizing, high concurrency, out-of-memory events, skew and monitoring need workload and runtime evidence, not static analysis. Python code quality (ruff over extracted cells) is a candidate follow-up epic.

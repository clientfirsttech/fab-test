# Notebook Rule Set

Rules for `fab-test notebook` ([Notebook Hygiene epic](../tasks/notebook-hygiene-epic.md)). They are ported from a standalone checker (supplied separately; checksums below) and renamed to category IDs like `rdl`'s (`DS-`, `ACC-`): `NB-` for notebook structure and analysis coverage, `SPK-` for Spark patterns. The former `FAB###` ID is kept in the catalog for anyone moving from the standalone checker.

These are project-defined static checks, not a Microsoft analyzer. Fabric's [Spark best practices series](https://learn.microsoft.com/en-us/fabric/data-engineering/spark-best-practices-overview) is the first source wherever it covers a rule: NB-01 and NB-07 come from its [Development and Monitoring](https://learn.microsoft.com/en-us/fabric/data-engineering/spark-best-practices-development-monitoring) article, SPK-01 to SPK-04 from [Spark Basics](https://learn.microsoft.com/en-us/fabric/data-engineering/spark-best-practices-basics). The series doesn't cover NB-02 to NB-06, so those cite the Fabric notebook docs instead.

| ID | Former | Severity | Detection |
|---|---|---|---|
| NB-01 | FAB001 | error | A `%%configure` cell follows another nonempty executable cell. |
| NB-02 | FAB002 | error | A Python code cell cannot be parsed. |
| NB-03 | FAB003 | warning | Code the checker cannot analyze: a cell magic, shell or line magic, `%%configure`, a non-Python cell or kernel, or a `.sql`/`.scala`/`.r` notebook. |
| NB-04 | FAB004 | warning | A Markdown cell is empty. |
| NB-05 | FAB005 | warning | A Git-source Markdown line starts with `# MAGIC`, which Fabric can render as literal text. |
| NB-06 | FAB105 | warning | An `eval` or `exec` call. |
| NB-07 | FAB106 | warning | `notebookutils.variableLibrary.get`/`.getLibrary` inside a loop, or several in one cell with one in conditional logic. |
| SPK-01 | FAB101 | warning | `collect`, `countByKey` or `toPandas` in a notebook with recognizable Spark usage. |
| SPK-02 | FAB102 | warning | `.rdd` access in a notebook with recognizable Spark usage. |
| SPK-03 | FAB103 | warning | A row-wise Python `udf` call in a notebook with recognizable Spark usage. |
| SPK-04 | FAB104 | warning | A `spark.read` JSON/XML call without `.schema()` in its chain. |

`SPK-` rules apply only when the parser sees a `pyspark` import or a `spark`/`sc` name, which is a heuristic and not a type check. Each rule also reports its applicability: `applicable`, `not_applicable` (its target was absent), or `unknown` (syntax errors, unanalyzed or dynamic code prevent a reliable answer). In fab-test's report a rule that applied with no finding is `passed`; one that is `not_applicable` or `unknown` is `skipped` with its reason, never `passed`.

## Handoff checksums

SHA-256 over UTF-8 with LF line endings, as the handoff states them:

| File | SHA-256 |
|---|---|
| `scripts/fabric_notebook_hygiene.py` | `2c659eddf769e68106a921a9c945867bed7b42a838decf3b4ae1e3bc7d39d0be` |
| `tests/test_fabric_notebook_hygiene.py` | `8677b5be85bef4a14915ec6fea54af09b3cc81248938f655ad15c8703e7716de` |
| `docs/FABRIC-NOTEBOOK-HYGIENE.md` | `48dae1153dc855a5d70fb79614adc26ffe9a0ebbe8bf3a6199276b4b3e131442` |
| `docs/FABRIC-NOTEBOOK-HYGIENE-RULES.md` | `3a72be08cbd9111de4310fba800afd42ac30f42a2482fa27f23f7a9e07f129a3` |

## Not checked

A clean run does not establish that a notebook works, is secure, or performs. Runtime version, native execution, AQE, partition sizing, high concurrency, logging, out-of-memory events, skew and monitoring need workload and runtime evidence, not static analysis. Python code quality (ruff over extracted cells) is a candidate follow-up epic.

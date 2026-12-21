# SQL Database Unit Testing (T-TEST) Epic

**Status**: ✅ DONE 2026-12-20 on `feature/sqldb-t-test-2` (PR #122 to `dev`). Started 2026-12-04; re-planned 2026-12-04 against the rules added since 2026-10-03 (command grammar, analyzer contract, polite HTTP, service-mode parity, live integration, fab-test-pytest). Decisions 1–8 are the user's; 9–10 were proposed 2026-12-04 and accepted by the user the same day. The example repository never arrived: the verification used `working-area`'s committed `fabric-artifacts/sql` instead; rerun it when the repository arrives.
**Goal**: Add a `sqldb-test` analyzer that installs [T-TEST](https://github.com/uratol/t-test) idempotently into a Microsoft Fabric SQL database, runs its pure T-SQL unit tests, and reports through the same envelope, HTML report, exit codes, and telemetry as every other fab-test check.

## Overview

WHY: SQL databases in Fabric have no unit-testing story in fab-test, and tSQLt — the usual answer — needs CLR, which a Fabric SQL database does not allow. T-TEST is 100% T-SQL: two schemas (`test` for the framework, `tests` for the user's procedures), assertions written as scalar functions, and a self-discovering runner (`test.run`) over the `test.test` view. It fits the vision's "facade, not fork" principle: fab-test wraps the upstream `install.sql` unmodified, adds the contract (discovery, readiness, envelope, exit codes, report, telemetry), and leaves the assertions to upstream.

Two callers drive the design, mirroring Playwright's workspace-discovery contract:

| Mode | Invocation shape | Denominator |
|------|------------------|-------------|
| **Repository** | `fab-test sqldb-test` (bare) or `--artifact-dir PATH` | Every `*.SQLDatabase` folder found in the repo (Fabric Git-integration layout); each is resolved by display name in the workspace and tested there |
| **Remote** | `fab-test sqldb-test --workspace WS --artifact DB` (names or GUIDs) | Exactly the named deployed database; no repository scan |

Facts that shape the plan (re-checked 2026-12-19 against upstream `install.sql` at `5abb096b`, 209 KB, MIT; on 2026-12-04 it was `5432fc4b`, 170 KB in 110 `GO` batches; the 2026-10-03 facts described a 20 KB script that has since been rewritten):

- Since `710c884c` (2026-12-07) `install.sql` is **one guarded batch** with no `GO`: it probes JSON support and rejects an open or implicit transaction before any DDL, and its closing self-test can THROW after many results. fab-test reads every result the batch returns, or the driver can hide that error or cancel the rest of the batch.
- `5abb096b` renamed `assert_query_schemas_equal` to `assert_schema_equals`, `assert_schema_signature` to `assert_signature`, the scalar `test.fail()` to `test._fail()`, and `fail_no_error` to the procedure `test.fail`. Install retires the old names, so a database whose T-TEST objects are in Git shows those files changed after the upgrade.
- Upstream's shipped tests in `[tests]` are not only `[tests].[test.*]`: its basic samples (`stdev@basic`, `power@vectors`, `replicate@dimensions`, `data_types@basic`, `sys.objects@tables`) test other schemas. Excluding tested schema `test` alone reports them as user tests.
- `test.run` keeps its parameters and adds `@registration_scope` for vector and dimension registrations.

- `install.sql` is **idempotent upstream** ("Existing framework objects are updated; existing user tests are retained"): schemas and tables are created only when missing (`IF SCHEMA_ID(...) IS NULL`, `IF OBJECT_ID(...) IS NULL`), every module is `CREATE OR ALTER`, and older function versions are dropped. fab-test no longer needs to rewrite it.
- It refuses to run inside a transaction, and ends by running its own self-tests in a `TRY/CATCH` that rethrows, printing `Installation and tests complete.` A failed self-test therefore fails the install, which is the signal that T-TEST works on this engine.
- Its self-tests live in `[tests]` as `[tests].[test.<object>@<case>]` (the tested object is in schema `test`), so excluding tested schema `test` keeps them out of user results.
- Assertions are now procedures (`EXEC test.assert_equals ...`) raising error 70001 with the message, not scalar functions.
- Upstream ships `uninstall.sql`, installation tests, and its own `.github/skills/t-test/SKILL.md`.
- `test.run` still reports through info messages and throws on failure; there is no results table, so per-test results still come from fab-test running each test itself.
- T-TEST has no coverage feature, and neither do tSQLt nor Flyway; code coverage is parked (see the Parked section).
- `sqldb-test` is a run, not an authoring command (decision 3): the `[tests]` procedures are part of the database's own definition, so they stay inside the `.SQLDatabase` folder (aidd-command-grammar, Files) and no `<noun> init|lint` verb is added.

---

## Approve Targeting, Auth, And Decisions

Lock the contract before changing the parser or registry, as the Playwright epic did.

**Status**: ✅ 2026-12-04, all ten decisions accepted. The requirements below are delivered by the tasks that follow.

**Requirements**:
- Given `fab-test sqldb-test` with no workspace flag, should discover `*.SQLDatabase` folders under the CWD/`--artifact-dir`, resolve each by display name in the configured workspace (`--workspace`, `FABRIC_WORKSPACE_ID`, `workspace:` in config, or `--env`), and test each deployed database.
- Given `--workspace WS --artifact DB`, should test only that deployed SQL database, accept a GUID or display name for each, and never scan the repository.
- Given `--workspace WS` alone (no `--artifact`, no explicit `--artifact-dir`), should list every deployed SQLDatabase in the workspace and test each (decision 6), naming each database it will install into in the run output and `--dry-run`; given more than 50 matches, should refuse with exit 2 unless `--all` is passed, as every service-mode analyzer does.
- Given `--artifact-dir PATH --workspace WS`, should use the local folders as the denominator and resolve their names in WS, including when PATH is `.`.
- Given the positional target grammar, should accept `WS.Workspace/DB.SQLDatabase` for remote and `./src/DB.SQLDatabase` / `DB.SQLDatabase` for repository, via `ANALYZER_SCOPES["sqldb_test"] = {"path", "workspace"}`.
- Given a missing, ambiguous, or wrong-type name, should name the failure and remediation (use a GUID) with exit 2, never pick one arbitrarily.
- Given a service principal (`FABRIC_TENANT_ID` + `FABRIC_SERVICE_PRINCIPAL_ID`/`FABRIC_CLIENT_ID` + secret, env > `--env-file` > `.fab-test/.env` > `./.env`), should authenticate non-interactively; given none, should fall back to `DefaultAzureCredential` — the existing `build_azure_credential` rule, so there is one credential path.
- Given `--interactive`, should take the shared service flag from `_service_flags.add_service_flags` and obey `interactive_refusal` (never in CI, `FAB_TEST_INTERACTIVE_AUTH=0`, `interactive_auth: off`), signing in with `InteractiveBrowserCredential` in memory only — no device code, no `cache_persistence_options`, nothing written to disk.
- Given a partially configured principal, should fail with `IncompleteServicePrincipalError`'s remediation rather than fall back.
- **Decisions** (1–8 recorded 2026-10-03 at review; 9–10 accepted 2026-12-04):
  1. ✅ Subcommand `sqldb-test`, registry key `sqldb_test`, alias `t-test`.
  2. ✅ SQL driver: `mssql-python` (pip-only, built-in Entra auth, no ODBC install) as a new optional extra `sqldb`. Missing extra => exit `127` naming `pip install "cft-fab-test[sqldb]"`, as other analyzers do for a missing tool.
  3. ✅ Repository mode is **run-only**: test procedures reach the database through Fabric Git sync or the user's own deployment; fab-test never creates or alters `[tests]` procedures (deployment stays a vision non-goal).
  4. ✅ A database with no user `[tests]` procedures is `skipped`, with a hint pointing to the `t-test` skill.
  5. ✅ Upstream version: track the **latest** `install.sql` from the T-TEST default branch, verified by checksum — fab-test records the sha256 (and commit SHA) of the script it installs, compares it with the database's marker to decide no-op vs. upgrade, and the tool-update check surfaces when upstream changes.
  6. ✅ `--workspace WS` alone tests every deployed SQLDatabase in the workspace.
  7. ✅ `--interactive` offers a browser sign-in for laptop users — no device code, and the token is never saved, cached to disk, or stored encrypted; `az login` / `DefaultAzureCredential` remains the default. Implemented with the existing shared `--interactive` service flag, not a second one.
  8. ✅ `sqldb-test` runs in `fab-test all` only when a workspace is configured; never in `fab-test local`.
  9. ✅ `--auth az|service-principal`, the same choices (`_credentials.AUTH_CHOICES`) and help string as `data-agent`, so a developer whose `.env` holds a principal without database rights can run as their `az login`. Default: the principal if set, else `DefaultAzureCredential`.
  10. ✅ In repository mode, a `[tests]` procedure defined in the local `.SQLDatabase` folder but missing from the deployed database is a `TTEST-DRIFT` warning (an error under CI), so an un-synced Git workspace never passes having run fewer tests than the repository holds (service-mode parity: a check that can't apply is a finding, never a silent pass).

---

## Register Behind The Feature Flag

Make `sqldb-test` a known command that still does nothing while its flag is off.

**Status**: ✅ 2026-12-04. `_sqldb_parser.py` (the real subcommand, only when the flag is on), `invoke_sqldb_test.py` (a skeleton that writes an error envelope and exits 1, so a run never passes having tested nothing), `build_sqldb_test_command`, the registry, scopes, `_CLOUD_ANALYZERS`, alias maps (derived from `FEATURE_SPELLINGS`, which gained `t-test`), `analyzers.json`, `.SQLDatabase` in the artifact map, and the marker. `add_service_flags(keep_export=False)`: the database is tested in place, so `--keep-export` isn't offered. Both flag-gated parsers moved to `_feature_flags.add_enabled_parsers` to keep `fab_test_parser.py` at its ceiling. The marker's `_MARKER_SUFFIX` glob waits for a `.SQLDatabase` fixture from the example repository; until then `pytest -m sqldb_test` would fail its zero-artifact check. Verified through the console script with the flag off (exit 2, `list` and `doctor` unchanged) and on (`--help`, `list`, `-q`, `--format json`).

**Requirements**:
- Given `FAB_TEST_ENABLE_SQLDB_TEST` unset, should keep `fab-test sqldb-test` the disabled stub (exit 2, "not enabled in this release"), attempt no connection or credential, and leave `--help`, `list`, `explain` and `doctor` unchanged.
- Given the flag set, should register `sqldb_test` in `ANALYZER_REGISTRY`, `ANALYZER_SCOPES`, `_COMMAND_BUILDERS`, `_CLOUD_ANALYZERS`, readiness, the `t-test` alias maps, and `analyzers.json` (`analyzer_registry`, `artifact_analyzers.SQLDatabase.dynamic`), so `test_analyzer_contract_parity.py` passes with no new `_KNOWN_GAPS` entry.
- Given the artifact map, should add `.SQLDatabase` → `SQLDatabase` so discovery, `list`, and `explain` recognise the type.
- Given `fab_test_parser.py` at its module-budget ceiling, should add the subparser in its own module (`_sqldb_parser.py`) and the analyzer as a `sqldb_test/` package like `playwright_validation/`, never raising an exemption.
- Given tests, should add the `sqldb_test` marker in `pytest.ini` and `tests/conftest.py`'s `_ANALYZER_MARKERS`/`_MARKER_SUFFIX`.

---

## Resolve Targets

Turn the invocation into a list of deployed databases, without connecting to any of them.

**Status**: ✅ 2026-12-04. `_sqldb_run.py` pairs local folders by `.platform` display name (the folder name when there is none), enumerates for `--workspace` alone (exit 2 over 50 without `--all`), takes a GUID or name target, and looks up `serverFqdn`/`databaseName`. A database that can't be paired or looked up stays in the run carrying why, and the wrapper reports it as a `TTEST-TARGET` error finding, so a run never quietly tests fewer databases. The lookup is a new polite GET, `_fabric_get.py` (on `_http_policy`; one test per failure class), rather than another call on `FabricServiceClient._rest_request`, a polite-HTTP known gap. The workspace-only mode rule moved from `_data_agent_run` to `_mode.resolve_service_only_mode`, shared by both analyzers. `--dry-run` uses no token on local folders; with `--workspace` alone it lists the workspace (read-only) to name each database, but never looks up connections. An empty workspace says so rather than naming a folder that was never scanned. Verified through the console script: no workspace (exit 2), a local dry run, and a live listing of `fab-test-working-area` (no SQL databases there yet).

**Requirements**:
- Given repository mode, should pair each `*.SQLDatabase` folder with its deployed database by display name (a SQL database export carries no stable identity to pair on), and report a folder with no deployed match as an error finding naming the workspace.
- Given two local folders with the same display name, should report that neither can be paired rather than test one.
- Given a workspace and database (name or GUID), should resolve the connection via Fabric REST `GET /v1/workspaces/{ws}/sqlDatabases/{id}` (`properties.serverFqdn`, `databaseName`), reusing the existing Fabric service client and workspace resolver.
- Given a 2xx body missing `serverFqdn` or `databaseName`, should fail that database with what came back, never a `KeyError`.
- Given `--dry-run`, should list each database it would test without a SQL connection or a connection lookup; only `--workspace` alone lists the workspace, since nothing else names the denominator.

---

## Connect

Open an encrypted, token-authenticated connection, or say exactly why not.

**Status**: ✅ 2026-12-04. `_sqldb_connect.py` on `mssql-python` (new `sqldb` extra, also in `dev`): the azure-identity credential goes to the driver as `token_provider`, fab-test is the only retry layer (no `retry_policy`, `ConnectRetryCount=0`), and a refused login, DNS or certificate failure is final after one attempt while a resuming or throttled database is retried inside the budget. The first live run caught what the stubs couldn't: the driver rejects `Connection Timeout`, so the login timeout is the ODBC attribute `SQL_ATTR_LOGIN_TIMEOUT`, and a test now checks every keyword against the driver's own allow-list. Live-verified against `sql-fab-testbed` and `sql-fab-test-brown-field` as the service principal, `--auth az`, and `DefaultAzureCredential`, by GUID target and by `--workspace` alone. Left for the Envelope task: the default summary shows `1 finding(s)` without the message, a GUID target names its results folder by the GUID rather than the display name, and the run-level "same cause said once" needs the summary, not the wrapper.

**Requirements**:
- Given the `sqldb` extra is missing, should exit 127 naming `pip install "cft-fab-test[sqldb]"` before resolving credentials.
- Given a credential, should acquire a token for `https://database.windows.net/.default` and connect with TLS (`Encrypt=yes`); tokens and secrets must never reach stdout, the envelope, manifest, or telemetry (`redact_secrets`).
- Given a login failure (18456) or a missing database user, should fail that database with one sentence naming the identity's source (principal, az login, interactive) and the fix (`CREATE USER [...] FROM EXTERNAL PROVIDER`), never a driver traceback.
- Given a transient connect failure (40613 database unavailable or resuming, 40501/49918–49920 throttled, a reset or timed-out socket), should retry in this one layer with capped, jittered backoff inside `--timeout`, with the driver's own connect retries off, and report the last cause.
- Given a DNS or TLS-verification failure, should fail after one attempt naming the host (and for a certificate, the proxy or `SSL_CERT_FILE` fix).
- Given the same final cause on every database of a run, should say it once at run level.

---

## Fetch The Upstream Install Script

Get the latest `install.sql`, know exactly which one it is, and keep working offline.

**Status**: ✅ 2026-12-04. `_ttest_script.py` asks GitHub for the last commit touching `install.sql`, downloads it at that commit, and caches it by commit beside its sha256 (a cached copy that no longer matches is downloaded again); with GitHub unreachable it uses the newest cached copy with a warning, or names how to recover. `_fabric_get` gained `get_text` and a `User-Agent`, and now trusts certifi's bundle on top of the system store: the live run found the Windows store lacked `api.github.com`'s issuer (`requests` worked, `urllib` didn't), which every user on such a machine would hit. `tools/check_tool_updates.py` has a `github_path` type comparing the reviewed commit (`tool_install.version`) with the latest. Live-verified: commit `5432fc4b`, 170,310 characters, second call from cache. The bootstrap's own GitHub downloads (`_analyzer_tool_bootstrap._download`) use plain `urllib` and may hit the same trust gap; that's its polite-HTTP known gap, not changed here.

**Requirements**:
- Given a run, should fetch the latest `install.sql` from the T-TEST default branch (cached under the tool cache, refreshed per the existing update-check rules) and compute its sha256 and the commit SHA.
- Given a 429 or 5xx, should honour `Retry-After` as a floor and retry the GET in one layer within `--timeout`; given 403/404 or a DNS/TLS failure, should treat it as final after one request.
- Given a final download failure, should fall back to the cached copy with a `warning` naming the host and cause, or exit 1 with remediation when none is cached.
- Given the upstream script as an external tool, should register `tool_install.release_source` in `analyzers.json`, a `THIRD-PARTY.md` row (MIT), `_WRAPPED_TOOLS`, and `tools/check_tool_updates.py` coverage, so upstream changes surface like other tool updates.

---

## Procedures Init: Install T-TEST And Start Tests

`fab-test sqldb-test procedures init [TARGET]` installs or upgrades T-TEST in the deployed database and writes starter test procedures into the local `.SQLDatabase` folder; the run never writes to a database (decision 14).

**Status**: ✅ 2026-12-20 (built 2026-12-04). `_ttest_install.py` runs upstream's script unmodified behind fab-test's marker (live on `sql-fab-testbed`: installed 38 objects in 2.7 s, then no-op; extended properties and `?` parameters work on Fabric). `_sqldb_procedures.py` is the command on the run's own discovery, with `--questions`/`--answers`, `--dry-run`, `--force`, `-q`/`-v`/`--format json`, run flags refused, a near miss (`sqldb-test init`) answered with the exact command, and the next step. Starters use upstream's `test.assert_object_exists`, so a fresh starter passes. The run exits 2 naming `procedures init` when T-TEST is missing (live on `sql-fab-test-brown-field`). `test_authoring_grammar_parity.py` now covers the third flow; `--procedures FILE` and `--tests-dir` don't apply to in-definition files (known gaps), and `flags.md` waits for the Document task. Brown-field install done 2026-12-19 (see Track Upstream T-TEST 5abb096b). Starters live on 2026-12-20: with a `dbo.Customers` table added to a scratch copy of `working-area`'s `sql-fab-testbed.SQLDatabase` folder, the real CLI (`--auth az`) reported `T-TEST unchanged (commit 5abb096b02f4); 1 starter test written, 17 kept` and wrote `tests/StoredProcedures/dbo.Customers@exists.sql`, which `procedures lint` passes.

**Requirements**:
- Given `/command-grammar plan sqldb-test procedures`, should meet every row of the skill's checklist: noun subparser, shared input flags, `--questions`/`--answers`, `--dry-run`, `-q`/default/`-v`/`--format json`, refusing the run's flags with exit 2, Ctrl-C 130, and naming the next step (`procedures lint`, then the run, then the CI snippet).
- Given a pipeline with no answers file, should run without prompting: no question needs a human (decision 16).
- Given a database without fab-test's marker, should run upstream `install.sql` unmodified, batch by batch on `GO`, outside a transaction, including its closing self-test batch (decision 12); a batch that fails reports upstream's own message and the batch number, never a driver traceback.
- Given a brown-field database (user schemas, tables, procedures and data already present), should create or alter only T-TEST's own objects in `test` and the upstream self-tests in `[tests]`, and leave every other object, its definition and its data exactly as it was.
- Given a `test` schema that exists but holds none of T-TEST's signature objects (`test.run`, `test.test`) and no fab-test marker, should refuse with an error envelope naming the schema clash rather than alter someone else's `test` schema.
- Given T-TEST installed by hand (no fab-test marker) with user `[tests]` procedures, should run the script over it (upstream keeps user tests), write the marker, and keep every user test.
- Given a database whose marker (`sys.extended_properties` on schema `test`: `fab_test.t_test_sha256`, `fab_test.t_test_commit`) matches the script's sha256, should do nothing and record `install: no-op`.
- Given a marker with a different sha256, should run the script again (an upgrade) and update the marker only after every batch succeeded.
- Given an install batch that fails or times out, should not retry it: DDL may have taken effect, so the marker stays unwritten and the next run starts over, which upstream's idempotency makes safe.
- Given the upstream self-tests in `[tests]`, should always exclude them (tested schema `test`) from user runs and results (decision 11).
- Given objects in the local project with no `[tests]` procedure, should write one starter `[tests].[<schema>.<object>@<case>]` procedure file per object inside the `.SQLDatabase` folder (`tests/StoredProcedures/`), following upstream's naming and `BEGIN TRAN/ROLLBACK` pattern; existing procedures are kept, and changed only with `--force` (decision 17).
- Given T-TEST newly installed in a Git-connected database, should say that Fabric Source control now lists T-TEST's objects to commit, and that committing them is the intended next step (decision 15).
- Given the run (`fab-test sqldb-test`) on a database without T-TEST, should exit 2 naming `fab-test sqldb-test procedures init`; with a stale marker, should run and warn that `procedures init` upgrades it.
- Given the caller lacks `CREATE SCHEMA`/`ALTER` permission, should exit with an error envelope naming the required role (`db_owner` or `db_ddladmin`) rather than a raw driver error.
- Given `--dry-run`, should print the planned install action (no-op/install/upgrade) and the starter files, reading the marker but writing nothing.
- Given the same command run twice against a fake connection, should run the script once and report `no-op` the second time.
- **Decisions** (2026-12-04, from upstream's rewrite; 11-13 accepted by the user the same day, each option a):
  11. ✅ Upstream always installs its self-tests in `[tests]`; fab-test can't skip them without editing the script (a fork), so `--include-framework-tests` is dropped. They are always excluded from user results.
  12. ✅ Keep upstream's closing self-test run during install: it proves T-TEST works on this engine (Fabric SQL database's compatibility is otherwise unverified) at the cost of install time, paid only when the marker is missing or stale.
  13. ✅ Upstream now ships `.github/skills/t-test/SKILL.md`. Rather than write a parallel `t-test` skill, the fab-test skill points agents at upstream's for writing tests (facade, not fork); the Document task changes accordingly.
- **Decisions** (accepted 2026-12-04, the user: "follow our skill commands for consistency"):
  14. ✅ Installing moves out of the run into `procedures init`, per aidd-command-grammar (amended: init may install the framework the authored files need, and is the only command that writes to a service). The run is read-only apart from executing tests; `--install never|auto|only` is dropped.
  15. ✅ T-TEST's objects are committed to Git with the database (option a): Fabric Source control lists them after `procedures init`, and Git sync deploys them from then on.
  16. ✅ `procedures init` asks nothing that needs a person; a pipeline runs it without `--answers`.
  17. ✅ `procedures init` writes starter test procedures into the `.SQLDatabase` folder, as init creates the authored file from the artifact.

---

## Track Upstream T-TEST 5abb096b

**Status**: ✅ 2026-12-19. Upstream moved from `5432fc4b` to `5abb096b` (four `install.sql` commits, 2026-12-05 to 12-07). `_ttest_install._execute` now reads every result a batch returns before it closes the cursor, because the script is one batch whose self-test error can follow its first result. `analyzers.json` reviews `5abb096b`, and `tools/check_tool_updates.py` reports it current. The connection already runs in autocommit, so the new transaction guard passes. Live on `sql-fab-testbed` (`--auth az`): upgraded in 7 s, the new names present and the retired ones gone, 17 tests in `test.test`, marker at `5abb096b`, then `unchanged` on a second run. On 2026-12-19, with the user's approval, `procedures init` also installed T-TEST in `sql-fab-test-brown-field` (7.6 s, `--auth az`). It found the same 17 shipped tests and the marker at `5abb096b`, and reported `unchanged` on a second run.

**Requirements**:
- Given a one-batch install script whose error follows its first result, should raise it naming the batch and write no marker.
- Given a batch with several results, should read them all before closing the cursor.
- Given the reviewed commit, should match upstream's latest `install.sql` commit in the tool-update check.

---

## Procedures Lint

`fab-test sqldb-test procedures lint [TARGET]` checks the local test procedures with no database or Fabric call. It downloads T-TEST's `install.sql` from github.com once, to name upstream's own tests, and caches it per user.

**Requirements**:
- Given `[tests]` procedure files in a `.SQLDatabase` folder, should report a name that isn't `[tests].[<schema>.<object>@<case>]`, a tested object missing from the local project, and a file that doesn't parse as one `CREATE PROCEDURE`, each as a finding (exit 1), and exit 0 when clean.
- Given no TARGET, should check every `.SQLDatabase` folder under `--artifact-dir`, with one `{ok, procedures: [...], next}` JSON shape either way, writing nothing and no envelope.

**Status**: ✅ 2026-12-20. `_sqldb_lint.py` reads each folder's `.sql` files as Fabric's Git layout writes them. Findings: `PROC-PARSE` (not exactly one object, or not a procedure; a `CREATE` in a comment, a string or a body doesn't count), `PROC-NAME` (a file under `tests/` whose procedure isn't in `[tests]`, or a name with no object before `@`; names are read as T-TEST's `test.test_procedures` view reads them, schema and case optional), `PROC-OBJECT` (the tested object isn't defined in the project; `sys` and `INFORMATION_SCHEMA` are exempt). Upstream's own tests are left out by name from `install.sql` at the reviewed commit, read from the packaged `analyzers.json` (a checkout can't change it) and the per-user cache; a script that can't be had exits 127. JSON `{ok, procedures: [{database, folder, ok, checked, problems}], next}`; `-q` prints `procedures passed|failed e=N FOLDER` with findings on stderr. Live on `working-area`'s folders: both pass, 0 of their own tests and all 17 upstream ones left out. Pipelines run it first, before `procedures init --dry-run`.

---

## Run Tests

Turn each installed database into a list of executed tests with structured results.

**Status**: ✅ 2026-12-19. `_ttest_run.py` lists `test.test_procedures`, selects as `test.run` does (an exact `[schema].[procedure]`, else LIKE on `schema.procedure`; schema `tests` by default, any schema once `--test-names` is given), and runs each test once with `EXEC test.run @test_names = ?`. Verdicts follow what a live database returned: a pass returns info messages; a fail or error raises error 70000 as `<test> | FAILED | Line: n | <message>` (or `| ERROR |`), with `expected: <x>` / `but was : <y>` from `assert_equals`; a raised test returns no info messages. Upstream's own tests are named by the install script at the database's marker commit (`_ttest_script.install_script_at`, cached by commit). `--limit-failed`, the run's `--timeout` as each test's query timeout, the open-transaction rollback (`TTEST-TRANSACTION` warning) and `TTEST-DRIFT` are in. Drift reads only statement-level `CREATE PROC`: the live run caught upstream's `test.test`, whose dynamic SQL creates `temp-t-test.p1` in a string. Live on `sql-fab-testbed` with three temporary user tests (dropped after): 1 passed, 1 failed with expected 10 and actual 12, 1 error, 17 upstream tests left out, 2.1 s; one `TTEST-DRIFT` warning for the retired `test.assert_query_schemas_equal`, whose file Git still holds. Remote mode from an empty folder over the workspace: both databases `skipped` naming `procedures init`, exit 0. The Envelope task's first and third requirements (`test_results` rows, `TTEST-FAIL`/`TTEST-ERROR` findings, exit codes) came with it.

**Requirements**:
- Given an installed framework, should enumerate tests from `test.test` (`test_proc_full_name`, `tested_object_full_name`, `tested_action`), honoring `--test-names`, `--exclude-test-names`, `--schemas`, `--exclude-schemas` with T-TEST's own semantics.
- Given each selected test, should execute it individually (`EXEC test.run @test_names = N'<name>'`) so `@before_callback` and logging stay upstream's, capturing pass/fail, error number, message, info messages, and duration.
- Given a test that fails, errors or times out, should never run it again in the same run: a test without its own `BEGIN TRAN/ROLLBACK` may already have written.
- Given `--limit-failed N`, should stop after N failures and mark the remainder `skipped`, mirroring upstream `@limit_failed`.
- Given a test that leaves an open transaction, should roll it back and record a `warning` finding.
- Given `--timeout`, should cancel a hung test, record it as `error`, and continue with the remaining budget.
- Given upstream's shipped tests (the self-tests and the basic samples, 17 at `5abb096b`), should exclude them by name from the reviewed install script, not by tested schema alone, so `sql-fab-testbed` counts zero user tests until it has its own.
- Given zero user tests in `[tests]`, should report `skipped` (decision 4), naming `fab-test sqldb-test procedures init` to write starter tests.
- Given repository mode and decision 10, should compare the local folder's `[tests]` procedure names with `test.test` and report each missing one as `TTEST-DRIFT`.

---

## Envelope, Report, And Output Modes

Make results read like every other analyzer's, for every caller.

**Status**: ✅ 2026-12-19. `-v` prints one line per test (`PASS`, `FAIL ... line n: message (expected x, actual y)`, `ERROR`, `SKIP`), then each finding no test line already says (drift, transaction, selection). The summary lists findings only for a failed database, so a warning on a passing run is shown here. The default prints the result and the envelope path once; `-q` prints nothing on a passing run; JSON mode sends every line to stderr. `native.txt` holds each test's raw messages, or the driver's text for a raised test, and is written whenever a test ran: the CLI has no `--native-output` flag, and the other analyzers write their native file on every run. A remote target given by GUID now takes the database's display name for its results folder and summary line (a Connect leftover). Live over both databases with `-v --report`, with three temporary user tests in `sql-fab-testbed` (dropped after): per-test lines, the findings table for the failed database, one report each, `index.html`, `run.json`, `native.txt` only where tests ran, exit 1. The report shows expected and actual values. A failed assertion's text is in the findings and in `native.txt`, not in the report's results table.

**Requirements**:
- Given results, should emit `test_results` in the test shape (`suite_name` = tested object schema, `test_name`, `passed`, `expected`, `actual` parsed from `assert_equals` messages where present) and one `error` finding per failed test (`TTEST-FAIL` / `TTEST-ERROR`, `object` = test proc).
- Given an envelope, should write it to `<output>/sqldb_test/<results_stem>/envelope.json`, call `attach_report` before `write_envelope`, and keep `Timer`'s `started_at`.
- Given the analyzer contract, should exit 0 when all pass, 1 on any failure or tool/connection error (always writing an error envelope first).
- Given `-q`, should print only the one result line per database from the envelope, nothing on a passing run beyond it; given the default, name each path once; given `-v`, add per-test lines; given `--format json`, keep stdout one document with logs on stderr.
- Given a run where a test ran, should write `native.txt` with the raw info-message stream beside the envelope, recording `native_output_path` only if written.
- Given a run over several databases, should appear in the run index, summary table, run manifest, CI annotations, and PR review comments with no new code in those consumers.

---

## Telemetry

**Status**: ✅ 2026-12-19. `_telemetry_table` routes `sqldb_test` to `fabric_dynamic_analysis`. The record embeds the envelope, so each test's verdict and duration ship in `results.test_results`. Tested through the real wrapper over a fake connection: the dynamic table, `SQLDatabase`, `service` mode, and no server, port or connection string. The install action is not recorded: the run no longer installs (decision 14), and recording the T-TEST commit would need a new optional envelope key for every analyzer, which is out of this task's scope. Live `--telemetry --dry-run` on `sql-fab-testbed` with a placeholder Eventhouse: the preview names the dynamic table and `SQLDatabase` and holds no connection detail.

**Requirements**:
- Given telemetry is enabled, should route to `fabric_dynamic_analysis` in `_telemetry_table`, with `artifact_type` `SQLDatabase`, each test's verdict, and duration — never server names with credentials, tokens, or connection strings.
- Given `--telemetry --dry-run`, should show the payload that would ship.

---

## Aggregate Commands And Config

Make the analyzer reachable from `all`, `doctor`, and `fab-test.yml`.

**Status**: ✅ 2026-12-19. `fab_test_admin._all_analyzers(args)` adds each enabled service-only analyzer (`data_agent`, `sqldb_test`) when a workspace is configured, and otherwise says `skipping sqldb_test — it tests deployed databases; pass --workspace NAME_OR_ID or set FABRIC_WORKSPACE_ID`. `data_agent` keeps its silent behavior. `local` never runs it. `doctor` refuses without `mssql-python`, naming `pip install "cft-fab-test[sqldb]"`, and otherwise keeps the cloud row. `doctor` makes no network call by design, so a ready row's reason points at `fab-test sqldb-test procedures init --dry-run`, which connects and reports each database's T-TEST state. `_sqldb_settings.py` holds `sqldb_test.schemas`, `limit_failed` and `auth` in fab-test.yml, refused at load with the key named, and resolved flag > `FAB_TEST_SQLDB_TEST_<KEY>` > file > packaged at the start of discovery, so the run, `all` and `procedures init` see one answer. `--limit-failed` now parses to None, so an explicit 0 wins over the file. Live: `doctor` with and without `--workspace`, `all --dry-run` both ways (two databases planned with a workspace), and a bad `sqldb_test.auth` stopping the run with exit 2.

**Requirements**:
- Given `fab-test all`, should include `sqldb-test` only when a workspace is configured, and otherwise list it as skipped with the flag that enables it; given `fab-test local`, should never include it (decision 8).
- Given `fab-test doctor`, should report readiness: driver extra installed, credential resolvable, and a pointer to `procedures init --dry-run` for connectivity and T-TEST install state, which `doctor` can't check without a network call.
- Given no rules to overlay, should expose defaults (`schemas`, `limit_failed`, `auth`) in `fab-test.schema.json` / `_config.py`, each resolving flag → env → `fab-test.yml` → packaged.

---

## Live Test

Prove the analyzer against the real service in CI (Live Integration Per Command epic). The green-field database is `sql-fab-testbed` (workspace `2aea22b0-2e68-485a-8902-e8e5da32e3ef`, item `92600133-be9c-4909-bc01-9c9e3bff9fe3`, supplied 2026-12-04); the recording of failing-on-purpose tests still waits for the example repository.

**Requirements**:
- Given the empty `sql-fab-testbed`, should install T-TEST on the first run and report `install: no-op` with identical database state on the second (green-field idempotency).
- Given a brown-field database (existing user objects and data, a hand-installed T-TEST, and an older fab-test install), should leave every user object and row unchanged, upgrade only T-TEST's objects, and report `no-op` on the run after (brown-field idempotency), checked by comparing `sys.objects`/`sys.sql_modules` definitions and row counts before and after.
- Given `tests/test_sqldb_test_live.py`, marked `integration` and `sqldb_test` and opt-in by `SQLDB_TEST_WORKSPACE`, should run the real CLI as a subprocess and assert every test's pass/fail against a recording in `tests/fixtures/sqldb-test-live/`, from a database that fails some tests on purpose.
- Given repository mode and remote mode over the same databases, should produce identical verdicts, database by database.
- Given a second consecutive run, should record `install: no-op` and identical verdicts.
- Given `tests/test_live_tests_run_in_ci.py`, should be named by a `fabric-demo` workflow's pytest step.

**Status**: ✅ 2026-12-19. `tests/test_sqldb_test_live.py` runs one ordered sequence (each step writes to a shared database). Green field: upstream's `uninstall.sql` at the marker's commit removes T-TEST from `sql-fab-testbed`; then `procedures init --dry-run` says `would install`, `init` installs and a second `init` says `unchanged`, with every object outside `test`/`tests` unchanged. Brown field: `init` on `sql-fab-test-brown-field` says `unchanged` and every object definition and row count is unchanged. Instead of a recording from the example repository, the test creates a function and four tests in `sql-fab-testbed` (pass, fail on purpose, error on purpose, open transaction) and drops them in a `finally`. Remote mode, repository mode and remote mode again give the verdicts in `tests/fixtures/sqldb-test-live/verdicts.json` (re-record with `FAB_TEST_LIVE_RECORD=1`). Live: 7 passed twice, about 45 s each, with no object left behind. `live-ci.yml` runs it in two jobs, `live-sqldb-linux` (ubuntu-latest, after `apt-get install libltdl7 libkrb5-3 libgssapi-krb5-2`) and then `live-sqldb-windows`, never at once, with `SQLDB_TEST_WORKSPACE`; the principal needs Contributor or higher in the workspace. On Linux, `doctor` names missing driver libraries (`ctypes.util.find_library`), and a connect without them exits 127 naming the install.

Facts found live: T-TEST reports a test that leaves a transaction open as an error (SQL error 266) and rolls it back, so `TTEST-TRANSACTION` is a guard only. The principal cannot own a new schema (`Principal ... could not be resolved`: the server has no Entra identity), so fixtures live in `dbo`. The brown field still has no user objects or data, so its row-count check compares empty sets until some are added.

---

## Verify Against The Example Repository

Prove both modes end to end through the installed console script. Blocked until the example repository arrives.

**Status**: ✅ 2026-12-20, against `working-area`'s committed `fabric-artifacts/sql` (commit `2246133`, the Fabric Git layout of both databases) in place of the example repository; rerun when it arrives. Through the installed `fab-test`, from an empty directory: repository mode with the service principal (`--auth service-principal --env-file`) and with `az login`; remote mode with names, with the database GUID (results took the display name), and the whole workspace; `--report`, `--open-report` (suppressed under `CI=true`), `--format json`, `-q`, `-v`, `--dry-run`, `--telemetry --dry-run` (preview names `fabric_dynamic_analysis` and `SQLDatabase`, nothing sent), `all --workspace` (both databases run), `list`, `explain sqldb-test`, `doctor --workspace` (the sqldb row ready, pointing at `procedures init --dry-run`), `procedures lint` and `procedures init --dry-run`: each exited 0. Both databases are `skipped` until they hold tests of their own.

**Requirements**:
- Given the example repo checked out, should run repository mode with a service principal and with `az login`, and remote mode from an empty directory with names and with GUIDs.
- Given the real CLI, should run `sqldb-test`, `all`, `list`, `explain`, `doctor`, `--report`, `--open-report`, `--format json`, `-q`, `-v`, `--dry-run`, and `--telemetry --dry-run` (blast-radius rule).

---

## Document All Three Callers And Skills

**Requirements**:
- Given the human caller, should update README and `docs/QUICK-VALIDATION.md` with install, repository-mode, and remote-mode examples (names and GUIDs), auth options, and report screenshots.
- Given the pipeline caller, should add copy-pasteable GitHub Actions and Azure DevOps snippets under `docs/examples/` (service principal secrets, `procedures lint` then `procedures init` before the run).
- Given the agent caller, should update the fab-test skill (`SKILL.md`, `references/flags.md`, `reports.md`, `targeting-and-discovery.md`, `credentials.md`) in SudoLang, synced byte-for-byte to `src/fab_test/skill/`.
- Given agents also need to *write* tests, should point them from the fab-test skill to upstream's `.github/skills/t-test/SKILL.md` (decision 13) rather than ship a second one, and link the `sqldb-*` skills for querying.
- Given an epic-sized `src/` change, should bump the version per the release rule at the time (no bump while the current beta is unpublished), re-stamp both skill frontmatters, and add a CHANGELOG entry via `aidd-log`.

**Status**: ✅ 2026-12-20 (screenshots 2026-12-20, from `tools/capture_sqldb_report_screenshots.py`; built 2026-12-19). README and `docs/QUICK-VALIDATION.md` have a "SQL database unit tests" section (driver, `FAB_TEST_ENABLE_SQLDB_TEST=1`, `procedures init`, remote and repository mode, a GUID target, auth, identity rights from Microsoft Learn: Contributor or higher). `docs/examples/{github-actions,azure-devops}/sqldb-tests.yml` run `procedures init --dry-run`, then the run, on Windows (the runner the live test proves). The skill has `references/sqldb-test.md` (SudoLang: modes, selection, findings, exit codes, identity, settings; links upstream's `.github/skills/t-test/SKILL.md` on `master` and the three `sqldb-*` skills), a `### sqldb-test` section in `flags.md`, `sqldb-test settings` in `configuration.md`, and lines in `credentials.md`, `targeting-and-discovery.md` and `reports.md`; `SKILL.md` gets only a subcommand line and a routing row, because it sits at its 16,000-character limit. Both skill copies are identical. `tests/test_sqldb_test_documentation.py` checks each caller doc, every flag, every finding rule, every setting and both examples. Writing the docs found that report titles said `sqldb_test`; they now say `sqldb-test`. No version bump: `1.10.0b11` is not on PyPI yet. Not done: report screenshots.

---

## Quality Gates

Always the last task of every epic -- nothing is planned after it.

**Requirements**:
- Given the finished epic, should pass `ruff check .` over the whole repo, the complexity and module-budget ratchets, and the coverage floor on the full suite, run as CI runs them, and once with `GITHUB_ACTIONS=true CI=true` (vision.md, Definition of Done).
- Given every new test, should meet `fab-test-pytest`: each would fail on a near-miss answer, mocks stand in only for the database and HTTP transport, and no skip hides a missing seam.

**Status**: ✅ 2026-12-20. `ruff check .`, the complexity, module-budget and quality ratchets, the full suite (5921 passed) and the playwright half with the 80% floor (89.95%) pass, and both halves pass again with `GITHUB_ACTIONS=true CI=true` (5923 and 213 passed). Mutation check on a scratch copy: 20 one-line mutations of the epic's code (limits, boundaries, shipped-test exclusion, default schema, LIKE ranges, rollback, drift anchor and severity, row status, quiet output, settings bounds, Linux libraries, exit 127, telemetry table, marker check, `all` without a workspace); two survivors had no test and now do (a database with no tests of its own and a drift error under CI fails; `limit_failed: 0` is valid), one was dead code and is gone (`_sqldb_run._named`'s GUID-name guard), and one is equivalent (a leading dash in a LIKE class is literal in Python's regex either way). Each new test file mocks only the connection (`tests/test_sqldb_test_run.py`, the network; the live test runs the real one). Live CI run 50584782418 on this branch: `Live (Linux - sqldb-test)` 7 passed in 42 s on ubuntu-latest (the libraries were already on the image) and `Live (Windows - sqldb-test)` passed after it.

---

## Parked: Code Coverage

Parked 2026-10-03 at review. Neither T-TEST, tSQLt, nor Flyway ships code coverage; in the tSQLt ecosystem it comes from a separate tool, [SQLCover](https://github.com/GoEddie/SQLCover), which captures executed statements with Extended Events (Redgate SQL Test surfaces SQLCover's results). Whether a Fabric SQL database permits a database-scoped Extended Events session is unverified. Revisit after the core analyzer ships, using SQLCover as the reference design and the example repository to confirm Extended Events support. Captured requirements, for when it is unparked:

- Given the `test.test` view and `sys.objects` (types `P`, `FN`, `IF`, `TF`, `V`, `TR`; excluding `test`, `tests`, and `sys`), should compute **object coverage**: objects with at least one test vs. total, per schema, listing untested objects.
- Given `--coverage statement` and a database where a database-scoped Extended Events session is permitted, should create a uniquely named session capturing `sp_statement_completed` / `sql_statement_completed` for the test connection, map `object_id` + offsets to statements, and report **statement/line coverage** per module; should always drop the session, even on failure.
- Given Extended Events are unavailable or not permitted, should fall back to object coverage with an `info` finding explaining why, never fail the run.
- Given `--coverage-min PCT`, should express a shortfall as an `error` finding (so `_artifact_exit_code` decides), matching the analyzer contract's rule for wrapper thresholds.
- Given coverage results, should write `coverage.json` and a Cobertura `coverage.xml` beside the envelope, so GitHub Actions / Azure DevOps coverage publishers work without custom YAML.
- Given repository mode, should optionally map module coverage back to the `.sql` files in the `.SQLDatabase` project for file-level annotations.

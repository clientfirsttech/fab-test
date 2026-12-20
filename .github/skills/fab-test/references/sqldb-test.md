# SQL database tests (T-TEST)

`fab-test sqldb-test` runs [T-TEST](https://github.com/uratol/t-test) unit tests (T-SQL procedures in the
`[tests]` schema) in deployed Fabric SQL databases and reports one verdict per test.
`fab-test sqldb-test procedures init` installs or upgrades T-TEST in each database and writes starter tests.
Flags: [flags.md](flags.md#sqldb-test). Credentials: [credentials.md](credentials.md).
Settings: [configuration.md](configuration.md#sqldb-test-settings).

To **write** T-TEST tests (naming, assertions, setup), read upstream's own skill:
https://github.com/uratol/t-test/blob/master/.github/skills/t-test/SKILL.md. To query or change the
database itself, use the `sqldb-authoring-cli`, `sqldb-consumption-cli` and `sqldb-operations-cli` skills.

```
SqldbTest {
  (FAB_TEST_ENABLE_SQLDB_TEST is not 1) => sqldb-test | t-test | sqldb_test exits 2; off by default until the epic ships
  (no SQL driver) => exit 127 naming pip install "cft-fab-test[sqldb]" (mssql-python; no ODBC driver install); doctor reports it as an error
  (Linux) => the driver also loads libltdl and Kerberos: sudo apt-get install libltdl7 libkrb5-3 libgssapi-krb5-2 (Ubuntu/Debian) | sudo dnf install libtool-ltdl krb5-libs (RHEL/Fedora); doctor names any that are missing; without them the first connect exits 127 naming the install
  (enabled) => service only: tests deployed databases; workspace resolves --workspace → FABRIC_WORKSPACE_ID → workspace in config
  (remote mode: --workspace or WS.Workspace/NAME.SQLDatabase, no local folder) => every SQLDatabase item in the workspace, or the one named
  (repository mode: local *.SQLDatabase folders) => each folder names its database by .platform metadata.displayName; a folder with no deployed twin is a TTEST-TARGET error
  (a target given by GUID) => results and the summary use the database's display name
  (T-TEST missing in a database) => error, exit 2: run `fab-test sqldb-test procedures init` first
  (procedures init) => install or upgrade T-TEST from upstream's latest install.sql (commit and sha256 kept as a marker in the database; the same script again is `unchanged`); then write starter tests for untested user objects into the local folder (tests/StoredProcedures/<schema>.<object>@exists.sql); --force rewrites starters fab-test wrote
  (procedures init installed or upgraded T-TEST) => commit T-TEST's objects from Fabric Source control, so Git sync keeps them in the database
  (procedures init, CI | --format json | an agent) => --questions prints ids <Database>.install (yes|no) and <Database>.starters (a list of schema.object); --answers FILE; --dry-run plans the install and writes nothing, and checks each connection and T-TEST state
  (procedures lint [TARGET]) => no database or Fabric call; each file under tests/ and each [tests] procedure must be its file's one object (PROC-PARSE; CREATEs in comments, strings or a body don't count), be in schema [tests] and name an object (PROC-NAME), and test an object the project defines (PROC-OBJECT; sys and INFORMATION_SCHEMA are exempt). Names are read as T-TEST reads them: [tests].[<schema>.<object>@<case>], schema and case optional; with no schema the object may be in any schema. UTF-8 and UTF-16 (BOM) files are read. Upstream's own tests are left out by name from install.sql at the reviewed commit (downloaded from github.com once, then cached per user; exit 127 when it can't be had); JSON {ok, procedures: [{database, folder, ok, checked, problems: [{rule, file, message}]}], next}; exit 0 clean, 1 findings, 2 no folder; writes nothing
  (an agent writes T-TEST tests) => read upstream's t-test skill first; one procedure per case in [tests], named [tests].[schema.object@case]; put the file beside the starters, then sync it to the database
  (an expected value) => from the person or the data, never copied from the actual value to make a failing test pass
  (the run) => list test.test_procedures; select as test.run does; run each selected test once, alone, with EXEC test.run @test_names; never twice
  (upstream's own tests, 17 at 5abb096b) => named by install.sql at the database's marker commit (downloaded from github.com once, then cached per user, outside the checkout); always left out, even when named
  (selection) => --test-names: |-separated exact [schema].[procedure] names, else SQL LIKE on schema.procedure (%, _, [a-c], [^a]); --exclude-test-names: the same; --schemas default tests (any schema once --test-names is given); --exclude-schemas
  (a database with no tests of its own) => skipped, exit 0, naming procedures init
  (--limit-failed N) => stop after N failed or erroring tests; the rest are skipped rows
  (--timeout S) => the budget for one database: connecting takes at most half; each test gets what is left; a test that runs out is cancelled and is an error row
  (verdicts) => test_results rows: pass | fail | error | skipped, with expected and actual from T-TEST's message
  (findings) => TTEST-FAIL (an assertion failed: line, message, expected, actual) | TTEST-ERROR (the test raised, or timed out) | TTEST-SELECT (a --test-names name matched no test) | TTEST-TRANSACTION (warning: a test left a transaction open; fab-test rolled it back; T-TEST usually reports this itself as error 266) | TTEST-DRIFT (repository mode: a local test procedure the database lacks; warning locally, error under CI; sync the workspace from Git) | TTEST-CONNECT (the database refused the sign-in or couldn't be reached) | TTEST-TARGET (no deployed database for this folder or name)
  (exit codes) => 0 every test passed, or skipped; 1 a fail, error or error finding; 2 usage, or T-TEST missing; 127 no driver or no identity
  (output) => -q nothing on a pass; default the message and envelope path; -v adds one line per test (PASS | FAIL line N: message (expected, actual) | ERROR | SKIP) and each other finding; --format json keeps stdout one document; native.txt holds each test's raw messages, as SSMS shows them; --report the standard HTML report
  (who connects) => the chain every service command uses: a full service principal, else az login; --auth az | service-principal; --interactive signs in through the browser, in memory only; the token is for https://database.windows.net/.default
  (the identity) => Contributor or higher in the workspace: full administrative access in its SQL databases (procedures init creates schemas test and tests); Viewer can connect and read only; a service principal also needs the tenant setting "Service principals can use Fabric APIs"
  (fab-test.yml) => sqldb_test: {schemas, limit_failed, auth}; flag > FAB_TEST_SQLDB_TEST_<KEY> > file > default; a bad value exits 2 naming the key
  (all with a workspace configured and the flag enabled) => include sqldb_test; without a workspace say it was skipped and why; (local) => never include it
  (doctor) => checks the driver only (no network call); a ready row says to run procedures init --dry-run to check each database
  (telemetry) => fabric_dynamic_analysis, artifact type SQLDatabase; no server name, port or connection string
  (a pipeline is wanted) => docs/examples/{github-actions,azure-devops}/sqldb-tests.yml (procedures init --dry-run, then the run)
}
```

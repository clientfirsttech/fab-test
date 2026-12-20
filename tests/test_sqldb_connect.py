"""Connect to a Fabric SQL database politely (sqldb-t-test epic, Connect).

The driver, credentials, clock and sleep are stubbed: no token is acquired
and no socket opened. The live path is tests/test_sqldb_test_live.py against
sql-fab-testbed (Live Test task).
"""

import builtins
import importlib
import sys

import pytest
from azure.core.exceptions import ClientAuthenticationError

from fab_test.scripts import _sqldb_connect as sql

pytestmark = pytest.mark.sqldb_test

_SERVER = "abc.database.fabric.microsoft.com,1433"


class _DriverError(Exception):
    """Shaped like mssql_python's errors: the driver's words plus SQLSTATE and native number."""

    def __init__(self, sqlstate, native_error, text):
        super().__init__(text)
        self.sqlstate, self.native_error, self.driver_error, self.ddbc_error = sqlstate, native_error, text, ""


@pytest.fixture
def driver(monkeypatch):
    state = {"outcomes": [], "calls": [], "sleeps": [], "clock": 0.0}

    def _connect(connection_string, *, token_provider, autocommit, attrs_before):
        state["calls"].append((connection_string, token_provider, autocommit, attrs_before))
        outcome = state["outcomes"].pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def _sleep(seconds):
        state["sleeps"].append(seconds)
        state["clock"] += seconds

    monkeypatch.setattr(sql, "_driver_connect", lambda: _connect)
    monkeypatch.setattr(sql, "_sleep", _sleep)
    monkeypatch.setattr(sql, "_clock", lambda: state["clock"])
    monkeypatch.setattr(sql, "_jitter", lambda: 0.0)
    return state


class _Credential:
    def __init__(self, error=None):
        self.error = error

    def get_token(self, scope):
        if self.error:
            raise self.error
        return type("Token", (), {"token": "jwt"})()


def _identity(error=None):
    return sql.SqlIdentity("the service principal", _Credential(error))


def test_given_fabrics_server_with_a_port_should_build_an_encrypted_string_with_driver_retries_off():
    assert sql.connection_string(_SERVER, "db-1") == (
        "Server=tcp:abc.database.fabric.microsoft.com,1433;Database=db-1;Encrypt=yes;"
        "TrustServerCertificate=no;ConnectRetryCount=0")


def test_given_the_connection_string_should_use_only_keywords_the_driver_accepts():
    """Live run 2026-12-04: `Connection Timeout` failed the driver's parse; its allow-list is the authority."""
    allowed = importlib.import_module("mssql_python.constants")._ALLOWED_CONNECTION_STRING_PARAMS

    keys = [part.split("=", 1)[0].lower() for part in sql.connection_string(_SERVER, "db-1").split(";")]

    assert [key for key in keys if key not in allowed] == []


def test_given_a_server_without_a_port_should_use_1433():
    assert sql.connection_string("abc.database.fabric.microsoft.com", "db").startswith(
        "Server=tcp:abc.database.fabric.microsoft.com,1433;")


def test_given_a_reachable_database_should_connect_once_with_the_token_and_login_timeout(driver):
    driver["outcomes"] = ["conn"]
    identity = _identity()

    assert sql.connect(_SERVER, "db-1", identity, budget=60, timeout=17) == "conn"
    assert [(token_provider, autocommit, attrs) for _, token_provider, autocommit, attrs in driver["calls"]] == [
        (identity.credential, True, {sql.SQL_ATTR_LOGIN_TIMEOUT: 17})]


def test_given_an_unclassified_failure_should_say_it_could_not_connect_without_an_empty_error_number(driver):
    driver["outcomes"] = [_DriverError(None, None, "Connection string parsing failed: Unknown keyword 'x'")]

    with pytest.raises(sql.SqlConnectError) as exc:
        sql.connect(_SERVER, "db-1", _identity(), budget=60)

    assert str(exc.value) == ("could not connect to db-1 on abc.database.fabric.microsoft.com: "
                              "Connection string parsing failed: Unknown keyword 'x'")


def test_given_the_drivers_system_libraries_are_missing_should_fail_once_with_127_naming_them(driver):
    # mssql-python's words on Linux without libltdl or Kerberos (Microsoft Learn, mssql-python troubleshooting).
    driver["outcomes"] = [_DriverError(None, None, "Driver Error: Connection operation failed; DDBC Error: Failed to "
                                                   "load the driver. Please read the documentation to install the "
                                                   "required dependencies.")]

    with pytest.raises(sql.SqlConnectError) as exc:
        sql.connect(_SERVER, "db-1", _identity(), budget=60)

    assert (exc.value.code, len(driver["calls"])) == (127, 1)
    assert "sudo apt-get install libltdl7 libkrb5-3 libgssapi-krb5-2" in str(exc.value)


@pytest.mark.parametrize(("native", "remedy"), [
    (18456, "CREATE USER [<identity name>] FROM EXTERNAL PROVIDER"),
    (916, "CREATE USER [<identity name>] FROM EXTERNAL PROVIDER"),
    (4060, "CREATE USER [<identity name>] FROM EXTERNAL PROVIDER"),
])
def test_given_a_refused_login_should_fail_after_one_attempt_naming_the_identity_and_the_fix(driver, native, remedy):
    driver["outcomes"] = [_DriverError("28000", native, "Login failed for user '<token-identified principal>'.")]

    with pytest.raises(sql.SqlConnectError) as exc:
        sql.connect(_SERVER, "db-1", _identity(), budget=60)

    assert str(exc.value).startswith(
        f"abc.database.fabric.microsoft.com refused the service principal for database db-1 (error {native}): ")
    assert remedy in str(exc.value)
    assert (exc.value.code, len(driver["calls"])) == (1, 1)


@pytest.mark.parametrize("native", [40613, 40501, 49918, 10928])
def test_given_a_resuming_or_throttled_database_should_back_off_and_retry(driver, native):
    driver["outcomes"] = [_DriverError("08S01", native, "Database is not currently available."), "conn"]

    assert sql.connect(_SERVER, "db-1", _identity(), budget=60) == "conn"
    assert driver["sleeps"] == [sql.BACKOFF_BASE_SECONDS]


def test_given_a_timeout_sqlstate_should_retry(driver):
    driver["outcomes"] = [_DriverError("HYT00", 0, "Login timeout expired"), "conn"]

    assert sql.connect(_SERVER, "db-1", _identity(), budget=60) == "conn"


def test_given_retries_that_outlast_the_budget_should_stop_naming_the_attempts_and_last_cause(driver):
    driver["outcomes"] = [_DriverError("08S01", 40613, "Database 'db-1' is not currently available.")
                          for _ in range(sql.MAX_ATTEMPTS)]

    with pytest.raises(sql.SqlConnectError) as exc:
        sql.connect(_SERVER, "db-1", _identity(), budget=5)

    assert str(exc.value) == (
        "abc.database.fabric.microsoft.com did not accept a connection to db-1 after 2 attempts "
        "(error 40613: Database 'db-1' is not currently available.); rerun later.")
    assert len(driver["calls"]) == 2


@pytest.mark.parametrize("text", ["TCP Provider: No such host is known.", "getaddrinfo failed"])
def test_given_a_dns_failure_should_fail_after_one_attempt_naming_the_host(driver, text):
    driver["outcomes"] = [_DriverError("08001", 11001, text)]

    with pytest.raises(sql.SqlConnectError, match=r"^cannot resolve abc\.database\.fabric\.microsoft\.com"):
        sql.connect(_SERVER, "db-1", _identity(), budget=60)

    assert len(driver["calls"]) == 1


def test_given_no_token_should_exit_127_pointing_at_auth_status(driver):
    driver["outcomes"] = [ClientAuthenticationError("AADSTS7000215: Invalid client secret provided.")]

    with pytest.raises(sql.SqlConnectError) as exc:
        sql.connect(_SERVER, "db-1", _identity(), budget=60)

    assert exc.value.code == 127
    assert str(exc.value).startswith("the service principal could not get a token for "
                                     "https://database.windows.net/.default: AADSTS7000215")
    assert str(exc.value).endswith("Run `fab-test auth status`.")


def test_given_the_sqldb_extra_is_missing_should_exit_127_naming_the_install(monkeypatch):
    real_import = builtins.__import__

    def _no_driver(name, *args, **kwargs):
        if name == "mssql_python":
            raise ModuleNotFoundError("No module named 'mssql_python'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _no_driver)

    with pytest.raises(sql.SqlConnectError) as exc:
        sql._driver_connect()

    assert (exc.value.code, str(exc.value)) == (
        127, 'sqldb-test needs the SQL driver: pip install "cft-fab-test[sqldb]"')


@pytest.mark.parametrize(("auth", "interactive", "label", "credential_class"), [
    ("az", False, "your az login", "AzureCliCredential"),
    ("", True, "your browser sign-in", "InteractiveBrowserCredential"),
    ("", False, "the service principal", "ClientSecretCredential"),
])
def test_given_an_auth_choice_should_pick_the_matching_identity(monkeypatch, auth, interactive, label,
                                                               credential_class):
    for var, value in (("FABRIC_TENANT_ID", "t"), ("FABRIC_CLIENT_ID", "c"), ("FABRIC_CLIENT_SECRET", "s")):
        monkeypatch.setenv(var, value)

    identity = sql.sql_identity(auth, env_file=None, interactive=interactive)

    assert (identity.label, type(identity.credential).__name__) == (label, credential_class)


def test_given_no_principal_should_fall_back_to_the_default_chain(monkeypatch, tmp_path):
    for var in ("FABRIC_TENANT_ID", "FABRIC_CLIENT_ID", "FABRIC_SERVICE_PRINCIPAL_ID", "FABRIC_CLIENT_SECRET",
                "FABRIC_SERVICE_PRINCIPAL_SECRET", "PLAYWRIGHT_ENV_FILE"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.chdir(tmp_path)

    identity = sql.sql_identity("", env_file=tmp_path / "none.env", interactive=False)

    assert (identity.label, type(identity.credential).__name__) == ("your signed-in identity", "DefaultAzureCredential")


# --------------------------------------------------------------------------- #
# The wrapper: a resolved database is connected to, or the failure is a finding
# --------------------------------------------------------------------------- #


def _run_wrapper(tmp_path, monkeypatch, outcome, *, ttest=True):
    import json

    from fab_test.scripts import invoke_sqldb_test

    class _Connection:
        closed = False

        def close(self):
            _Connection.closed = True

    def _connect(server, database, identity, *, budget):
        assert (server, database, budget) == (_SERVER, "db-1", 120.0)
        if isinstance(outcome, BaseException):
            raise outcome
        return _Connection()

    monkeypatch.setattr(invoke_sqldb_test, "connect", _connect)
    monkeypatch.setattr(invoke_sqldb_test, "sql_identity", lambda *_a, **_k: _identity())
    monkeypatch.setattr(invoke_sqldb_test, "read_state", lambda _c: type("S", (), {"ttest": ttest})())
    output = tmp_path / "envelope.json"
    code = invoke_sqldb_test.main([
        "--artifact-path", str(tmp_path / "Orders.SQLDatabase"), "--output-path", str(output),
        "--database-name", "Orders", "--server", _SERVER, "--database", "db-1"])
    return code, json.loads(output.read_text(encoding="utf-8")), _Connection.closed


def test_given_a_refused_connection_should_write_a_connect_finding_and_exit_1(tmp_path, monkeypatch):
    code, envelope, _ = _run_wrapper(tmp_path, monkeypatch, sql.SqlConnectError("host refused the service principal"))

    assert (code, envelope["status"]) == (1, "error")
    assert envelope["findings"] == [{"rule": "TTEST-CONNECT", "severity": "error", "object": "Orders",
                                     "message": "host refused the service principal"}]


def test_given_a_missing_driver_should_exit_127_with_the_install_in_the_envelope(tmp_path, monkeypatch):
    code, envelope, _ = _run_wrapper(tmp_path, monkeypatch, sql.SqlConnectError("pip install it", 127))

    assert (code, envelope["message"]) == (127, "pip install it")


def test_given_no_t_test_in_the_database_should_exit_2_naming_procedures_init(tmp_path, monkeypatch):
    code, envelope, closed = _run_wrapper(tmp_path, monkeypatch, None, ttest=False)

    assert (code, envelope["status"], closed) == (2, "error", True)
    assert envelope["message"] == ("T-TEST isn't installed in Orders: run `fab-test sqldb-test procedures init` "
                                   "first, then commit its objects from Fabric Source control")


def test_given_a_driver_that_cannot_load_its_libraries_at_import_should_exit_127_naming_them(tmp_path, monkeypatch):
    # On Linux the driver's extension can fail at import (an ImportError, not ModuleNotFoundError) without libltdl.
    package = tmp_path / "mssql_python"
    package.mkdir()
    (package / "__init__.py").write_text(
        "raise ImportError('libltdl.so.7: cannot open shared object file: No such file or directory')\n",
        encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, "mssql_python", raising=False)

    with pytest.raises(sql.SqlConnectError) as exc:
        sql._driver_connect()

    assert exc.value.code == 127
    assert "sudo apt-get install libltdl7 libkrb5-3 libgssapi-krb5-2" in str(exc.value)


@pytest.mark.parametrize("said", ["Failed to load library: libltdl.so.7",
                                  "libgssapi_krb5.so.2: cannot open shared object file"])
def test_given_other_driver_words_for_a_missing_library_should_fail_once_with_127(driver, said):
    driver["outcomes"] = [_DriverError(None, None, said)]

    with pytest.raises(sql.SqlConnectError) as exc:
        sql.connect(_SERVER, "db-1", _identity(), budget=60)

    assert (exc.value.code, len(driver["calls"])) == (127, 1)

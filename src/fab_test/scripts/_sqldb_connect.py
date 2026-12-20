"""Open a connection to a Fabric SQL database, or say exactly why not (sqldb-t-test epic, Connect).

The skill aidd-polite-http applied to a SQL connect: fab-test is the one retry
layer (the driver's ``retry_policy`` is left unset and ``ConnectRetryCount=0``
turns off the ODBC layer's own reconnects), only failures that can recover are
retried, and every final failure is one sentence naming the host and the fix.
The token goes to the driver through ``token_provider`` and nowhere else.
"""

from __future__ import annotations

import random
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from azure.core.exceptions import ClientAuthenticationError

from ._credentials import build_azure_credential, data_agent_auth, redact_secrets, resolve_service_principal
from ._http_policy import backoff
from ._sqldb_settings import DRIVER_INSTALL, SYSTEM_LIBRARIES_INSTALL

SQL_SCOPE = "https://database.windows.net/.default"
SQL_ATTR_LOGIN_TIMEOUT = 103  # ODBC's login-timeout attribute, in seconds
MAX_ATTEMPTS = 5
BACKOFF_BASE_SECONDS = 2.0
_DEFAULT_PORT = "1433"
_INSTALL = DRIVER_INSTALL
_AZ_PROCESS_TIMEOUT_SECONDS = 30

# Native errors from Azure SQL's transient list: a database resuming or moving (40613, 40197, 4221),
# throttled (40501, 49918-49920, 10928, 10929), or a connection the network dropped (10053, 10054, 10060, 233, 64).
_TRANSIENT_NATIVE = frozenset({40613, 40197, 4221, 40501, 49918, 49919, 49920, 10928, 10929,
                               10053, 10054, 10060, 233, 64})
# The server answered and refused this identity: retrying sends the same token to the same no.
_LOGIN_REFUSED = frozenset({18456, 18470, 916, 4060})
_TRANSIENT_SQLSTATES = frozenset({"HYT00", "HYT01", "08S01", "08007", "40001", "40003", "08001"})
_DNS = re.compile(r"no such host|getaddrinfo|name or service not known|could not resolve", re.IGNORECASE)
_CERTIFICATE = re.compile(r"certificate", re.IGNORECASE)
_NO_LIBRARIES = re.compile(r"failed to load (?:the driver|library)|cannot open shared object|libltdl|libgssapi",
                           re.IGNORECASE)


class SqlConnectError(Exception):
    """A connection this run can't make; ``code`` is the exit code (127 for a missing driver or credential)."""

    def __init__(self, message: str, code: int = 1) -> None:
        super().__init__(redact_secrets(message))
        self.code = code


@dataclass(frozen=True)
class SqlIdentity:
    """Who connects, in words for a message, and the azure-identity credential the driver asks for tokens."""

    label: str
    credential: Any


def sql_identity(auth: str, *, env_file: Path | str | None, interactive: bool) -> SqlIdentity:
    """The identity for ``--auth`` / ``--interactive``, through the same credential chain as every service call."""
    if auth == "az" or (auth and data_agent_auth(auth, env_file) == "az"):
        from azure.identity import AzureCliCredential

        return SqlIdentity("your az login", AzureCliCredential(process_timeout=_AZ_PROCESS_TIMEOUT_SECONDS))
    if interactive:
        from azure.identity import InteractiveBrowserCredential

        # No cache_persistence_options: the token lives in this process's memory only (decision 7).
        return SqlIdentity("your browser sign-in", InteractiveBrowserCredential())
    has_principal = resolve_service_principal(env_file) is not None
    return SqlIdentity("the service principal" if has_principal else "your signed-in identity",
                       build_azure_credential(env_file))


def connection_string(server: str, database: str) -> str:
    """Fabric's ``serverFqdn`` carries ``,1433``; the driver wants ``tcp:host,port``.

    Only keywords on mssql-python's allow-list: it rejects ``Connection Timeout``, so the
    login timeout goes in as an ODBC attribute instead (``connect``).
    """
    host, _, port = server.partition(",")
    return (f"Server=tcp:{host},{port or _DEFAULT_PORT};Database={database};Encrypt=yes;"
            "TrustServerCertificate=no;ConnectRetryCount=0")


def _driver_connect() -> Any:
    try:
        import mssql_python
    except ModuleNotFoundError:
        raise SqlConnectError(f"sqldb-test needs the SQL driver: {_INSTALL}", 127) from None
    except ImportError as exc:  # on Linux the driver's extension fails at import without its system libraries
        raise SqlConnectError(f"the SQL driver could not load its system libraries ({exc}): "
                              f"{SYSTEM_LIBRARIES_INSTALL}. Then run `fab-test doctor`.", 127) from None
    return mssql_python.connect


_sleep = time.sleep
_clock = time.monotonic
_jitter = random.random


def _said(exc: BaseException) -> str:
    text = getattr(exc, "driver_error", "") or str(exc)
    return " ".join(str(text).split())


def _is_transient(exc: BaseException) -> bool:
    native = getattr(exc, "native_error", None)
    return native in _TRANSIENT_NATIVE or (native not in _LOGIN_REFUSED
                                           and getattr(exc, "sqlstate", None) in _TRANSIENT_SQLSTATES)


def _final(exc: BaseException, host: str, database: str, identity: SqlIdentity) -> SqlConnectError | None:
    """The sentence for a failure no retry fixes, or None when it may recover."""
    said = _said(exc)
    native = getattr(exc, "native_error", None)
    if native in _LOGIN_REFUSED:
        return SqlConnectError(
            f"{host} refused {identity.label} for database {database} (error {native}): {said} Give it a user in "
            "the database: CREATE USER [<identity name>] FROM EXTERNAL PROVIDER; then add it to db_owner, or to "
            "db_ddladmin plus db_datareader and db_datawriter.")
    if _NO_LIBRARIES.search(said):
        return SqlConnectError(f"the SQL driver could not load its system libraries: {SYSTEM_LIBRARIES_INSTALL}. "
                               "Then run `fab-test doctor`.", 127)
    if _DNS.search(said):
        return SqlConnectError(f"cannot resolve {host}: check the network connection, the host name, or the proxy.")
    if _CERTIFICATE.search(said):
        return SqlConnectError(f"{host}'s certificate is not trusted ({said}). Behind a TLS-inspecting proxy, "
                               "set SSL_CERT_FILE to the proxy's CA bundle.")
    if _is_transient(exc):
        return None
    number = f" (error {native})" if native else ""
    return SqlConnectError(f"could not connect to {database} on {host}{number}: {said}")


def connect(server: str, database: str, identity: SqlIdentity, *, budget: float, timeout: int = 30) -> Any:
    """A connection in autocommit mode (each test manages its own transaction), retried within ``budget`` seconds."""
    driver_connect = _driver_connect()
    host = server.partition(",")[0]
    deadline = _clock() + budget
    attempts, last = 0, ""
    while attempts < MAX_ATTEMPTS:
        attempts += 1
        try:
            return driver_connect(connection_string(server, database), token_provider=identity.credential,
                                  autocommit=True, attrs_before={SQL_ATTR_LOGIN_TIMEOUT: timeout})
        except ClientAuthenticationError as exc:
            reason = " ".join(str(getattr(exc, "message", None) or exc).split()).rstrip(".")
            raise SqlConnectError(f"{identity.label} could not get a token for {SQL_SCOPE}: {reason}. "
                                  "Run `fab-test auth status`.", 127) from None
        except Exception as exc:  # noqa: BLE001 -- the driver's error classes; sorted by _final below
            final = _final(exc, host, database, identity)
            if final is not None:
                raise final from None
            last = f"error {getattr(exc, 'native_error', None) or getattr(exc, 'sqlstate', '')}: {_said(exc)}"
        wait = backoff(attempts - 1, BACKOFF_BASE_SECONDS, _jitter)
        if attempts == MAX_ATTEMPTS or _clock() + wait > deadline:
            break
        _sleep(wait)
    raise SqlConnectError(f"{host} did not accept a connection to {database} after {attempts} attempts ({last}); "
                          "rerun later.")

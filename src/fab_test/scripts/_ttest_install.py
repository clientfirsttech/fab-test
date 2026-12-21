"""Install or upgrade T-TEST in a database, idempotently (sqldb-t-test epic, decisions 12 and 14).

Upstream's install.sql is idempotent itself, so it runs unmodified, batch by
batch, including its closing self-test run (decision 12). fab-test adds what
upstream can't know: whether this exact script is already installed (a marker
on schema ``test``, written only after every batch succeeded), and a refusal to
touch a ``test`` schema that isn't T-TEST's.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from ._credentials import redact_secrets
from ._ttest_script import InstallScript

SHA_PROPERTY = "fab_test.t_test_sha256"
COMMIT_PROPERTY = "fab_test.t_test_commit"
_GO = re.compile(r"^\s*GO\s*$", re.IGNORECASE | re.MULTILINE)
_PERMISSION_DENIED = frozenset({229, 230, 262, 297, 15247})
_ROLES = "Add it to db_owner, or to db_ddladmin plus db_datareader and db_datawriter."


STATE_SQL = (
    "SELECT CASE WHEN SCHEMA_ID(N'test') IS NULL THEN 0 ELSE 1 END, "
    "(SELECT COUNT(*) FROM sys.objects WHERE schema_id = SCHEMA_ID(N'test') AND is_ms_shipped = 0), "
    "CASE WHEN OBJECT_ID(N'[test].[run]', N'P') IS NOT NULL AND OBJECT_ID(N'[test].[test]', N'V') IS NOT NULL "
    "THEN 1 ELSE 0 END, "
    "(SELECT CAST(value AS nvarchar(128)) FROM sys.extended_properties "
    "WHERE class = 3 AND major_id = SCHEMA_ID(N'test') AND name = N'fab_test.t_test_sha256'), "
    "(SELECT CAST(value AS nvarchar(128)) FROM sys.extended_properties "
    "WHERE class = 3 AND major_id = SCHEMA_ID(N'test') AND name = N'fab_test.t_test_commit')"
)
MARKER_SQL = (
    "DECLARE @name sysname = ?, @value nvarchar(128) = ?; "
    "IF EXISTS (SELECT 1 FROM sys.extended_properties WHERE class = 3 AND major_id = SCHEMA_ID(N'test') "
    "AND name = @name) "
    "EXEC sys.sp_updateextendedproperty @name = @name, @value = @value, @level0type = N'SCHEMA', "
    "@level0name = N'test'; "
    "ELSE EXEC sys.sp_addextendedproperty @name = @name, @value = @value, @level0type = N'SCHEMA', "
    "@level0name = N'test';"
)


class TTestInstallError(Exception):
    """T-TEST can't be installed here: one sentence naming why and what to do."""

    def __init__(self, message: str) -> None:
        super().__init__(redact_secrets(message))


@dataclass(frozen=True)
class TTestState:
    schema: bool
    objects: int
    ttest: bool
    sha256: str | None
    commit: str | None


def split_batches(script: str) -> list[str]:
    """Batches as sqlcmd sees them: split on lines holding only ``GO``; empty batches dropped."""
    return [batch.strip() for batch in _GO.split(script) if batch.strip()]


def read_state(connection: Any) -> TTestState:
    cursor = connection.cursor()
    try:
        cursor.execute(STATE_SQL)
        schema, objects, ttest, sha256, commit = cursor.fetchone()
    finally:
        cursor.close()
    return TTestState(bool(schema), int(objects or 0), bool(ttest), sha256, commit)


def plan(state: TTestState, script: InstallScript) -> str:
    """``no-op``, ``install`` or ``upgrade``; raises when the ``test`` schema belongs to someone else."""
    if not state.ttest:
        if state.objects and state.sha256 is None:
            raise TTestInstallError(
                f"the database already has a [test] schema with {state.objects} objects that aren't T-TEST's "
                "(no [test].[run] or [test].[test]), so fab-test won't install over it. Rename that schema, or "
                "install T-TEST in another database.")
        return "install"
    return "no-op" if state.sha256 == script.sha256 else "upgrade"


def _failed(exc: Exception, batch: int, total: int) -> TTestInstallError:
    native = getattr(exc, "native_error", None)
    said = " ".join(str(getattr(exc, "driver_error", "") or exc).split())
    if native in _PERMISSION_DENIED:
        return TTestInstallError(f"this identity may not install T-TEST (error {native}: {said}). {_ROLES}")
    number = f" (error {native})" if native else ""
    return TTestInstallError(f"T-TEST's install.sql failed at batch {batch} of {total}{number}: {said} "
                             "Nothing was retried; the next procedures init starts again.")


def _execute(connection: Any, sql: str, params: tuple = ()) -> None:
    """Run ``sql`` and read every result it returns.

    The driver reports an error that follows a batch's first result only when that result is read past, and
    closing a cursor with results unread can cancel the rest of the batch. Upstream's install.sql is one batch
    whose closing self-test can THROW after many results, so every one is read.
    """
    cursor = connection.cursor()
    try:
        cursor.execute(sql, params) if params else cursor.execute(sql)
        while cursor.nextset():
            pass
    finally:
        cursor.close()


def install_ttest(connection: Any, script: InstallScript, *, dry_run: bool = False) -> str:
    """Bring the database to ``script``: the action taken (or, under ``dry_run``, planned).

    A batch is never retried: DDL may already have taken effect, and with the marker unwritten
    the next run simply starts again, which upstream's idempotency makes safe.
    """
    action = plan(read_state(connection), script)
    if dry_run or action == "no-op":
        return action
    batches = split_batches(script.text)
    for number, batch in enumerate(batches, start=1):
        try:
            _execute(connection, batch)
        except Exception as exc:  # noqa: BLE001 -- the driver's error classes; _failed words each one
            raise _failed(exc, number, len(batches)) from None
    for name, value in ((SHA_PROPERTY, script.sha256), (COMMIT_PROPERTY, script.commit)):
        _execute(connection, MARKER_SQL, (name, value))
    return action

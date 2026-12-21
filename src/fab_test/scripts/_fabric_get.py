"""One polite HTTP GET (skill aidd-polite-http), for calls added outside the shared Fabric client.

``FabricServiceClient._rest_request`` is a known gap (one request, ``Retry-After``
unread, the service's words hidden); new calls use this instead so they don't
extend it. The rules come from ``_http_policy``; this is only the loop.
"""

from __future__ import annotations

import json
import random
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from typing import Any

import certifi

from ._credentials import redact_secrets
from ._http_policy import FINAL, WAIT, backoff, classify, describe_http, describe_network, network_class, retry_after

MAX_ATTEMPTS = 4
BACKOFF_BASE_SECONDS = 2.0
_REQUEST_TIMEOUT_SECONDS = 30
_USER_AGENT = "fab-test"  # GitHub's API refuses requests without one


class FabricGetError(Exception):
    """A GET that can't succeed in this run: one sentence, plus when to come back if the service named a time."""

    def __init__(self, message: str, retry_after: str | None = None) -> None:
        super().__init__(redact_secrets(message))
        self.retry_after = retry_after


class _RefuseRedirects(urllib.request.HTTPRedirectHandler):
    """urllib keeps the Authorization header across a redirect, so no redirect is followed."""

    def redirect_request(self, _req, _fp, code, _msg, _headers, newurl):  # urllib calls it positionally
        host = urllib.parse.urlsplit(newurl).hostname
        raise FabricGetError(f"Fabric answered HTTP {code}, a redirect to {host!r}; fab-test does not follow "
                             "redirects with a token.")


def _tls_context(cafile: str | None = None) -> ssl.SSLContext:
    """The system store (a corporate proxy's CA, ``SSL_CERT_FILE``) plus certifi's bundle.

    On 2026-12-04 the Windows store lacked api.github.com's issuer while certifi had it; trusting
    both means neither gap fails a download.
    """
    context = ssl.create_default_context()
    context.load_verify_locations(cafile=cafile or certifi.where())
    return context


_open = urllib.request.build_opener(_RefuseRedirects(), urllib.request.HTTPSHandler(context=_tls_context())).open
_sleep = time.sleep
_clock = time.monotonic
_now = time.time
_jitter = random.random


def _body(exc: urllib.error.HTTPError) -> dict[str, Any]:
    try:
        parsed = json.loads(exc.read().decode("utf-8", errors="replace") or "{}")
    except (OSError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(url: str, token: str) -> str:
    headers = {"User-Agent": _USER_AGENT, **({"Authorization": f"Bearer {token}"} if token else {})}
    request = urllib.request.Request(url, headers=headers)  # noqa: S310 -- https only
    with _open(request, timeout=_REQUEST_TIMEOUT_SECONDS) as response:
        return response.read().decode("utf-8", errors="replace")


def _json_object(payload: str, host: str) -> dict[str, Any]:
    try:
        data = json.loads(payload) if payload else {}
    except ValueError:
        start = " ".join(payload.split())[:120]
        raise FabricGetError(f"{host} answered with a body that is not JSON, starting: {start}") from None
    if not isinstance(data, dict):
        raise FabricGetError(f"{host} answered with JSON that is not an object; its API may have changed.")
    return data


def get_json(url: str, token: str, *, budget: float = 60.0) -> dict[str, Any]:
    """GET ``url`` as a JSON object, politely: retries only what can recover, within ``budget`` and ``MAX_ATTEMPTS``."""
    return _json_object(get_text(url, token, budget=budget), urllib.parse.urlsplit(url).hostname or url)


def get_text(url: str, token: str = "", *, budget: float = 60.0) -> str:
    """GET ``url`` as text, politely; ``token`` is sent only when given."""
    host = urllib.parse.urlsplit(url).hostname or url
    deadline = _clock() + budget
    for attempt in range(MAX_ATTEMPTS):
        last = attempt == MAX_ATTEMPTS - 1
        try:
            return _read(url, token)
        except urllib.error.HTTPError as exc:
            body = _body(exc)
            delay = retry_after(exc.headers, _now())
            kind = classify(exc.code, body, delay)
            until = _now() + delay if delay is not None else None
            message = describe_http(host, exc.code, body, until=until)
            wait = max(delay or 0.0, backoff(attempt, BACKOFF_BASE_SECONDS, _jitter))
            if kind == FINAL or last or _clock() + wait > deadline:
                raise FabricGetError(message, _iso(until) if kind == WAIT and until else None) from None
        except (urllib.error.URLError, OSError) as exc:
            message = describe_network(host, exc)
            wait = backoff(attempt, BACKOFF_BASE_SECONDS, _jitter)
            if network_class(exc) == FINAL or last or _clock() + wait > deadline:
                raise FabricGetError(message) from None
        _sleep(wait)
    raise AssertionError("unreachable: the last attempt always returns or raises")

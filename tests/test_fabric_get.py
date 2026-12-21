"""A polite Fabric REST GET (aidd-polite-http), one test per failure class it can meet.

The transport, clock and sleep are stubbed; each test asserts how many
requests went out and what the caller is told. The live path is
tests/test_sqldb_test_live.py (sqldb-t-test epic, Live Test task).
"""

import io
import json
import socket
import urllib.error

import pytest

from fab_test.scripts import _fabric_get

_URL = "https://api.fabric.microsoft.com/v1/workspaces/w/sqlDatabases/d"


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def _http_error(status: int, body: dict | None = None, headers: dict | None = None):
    payload = json.dumps(body or {}).encode("utf-8")
    return urllib.error.HTTPError(_URL, status, "error", headers or {}, io.BytesIO(payload))


@pytest.fixture
def transport(monkeypatch):
    """Replays ``outcomes`` in order; records each request and each sleep."""
    state = {"outcomes": [], "requests": [], "sleeps": [], "clock": 0.0}

    def _open(request, timeout):
        state["requests"].append(request)
        outcome = state["outcomes"].pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return _Response(outcome)

    def _sleep(seconds):
        state["sleeps"].append(seconds)
        state["clock"] += seconds

    monkeypatch.setattr(_fabric_get, "_open", _open)
    monkeypatch.setattr(_fabric_get, "_sleep", _sleep)
    monkeypatch.setattr(_fabric_get, "_clock", lambda: state["clock"])
    monkeypatch.setattr(_fabric_get, "_now", lambda: 1_700_000_000.0 + state["clock"])
    monkeypatch.setattr(_fabric_get, "_jitter", lambda: 0.0)
    return state


def test_given_a_json_answer_should_return_it_after_one_request_with_the_token(transport):
    transport["outcomes"] = [b'{"properties": {"serverFqdn": "s"}}']

    assert _fabric_get.get_json(_URL, "tok") == {"properties": {"serverFqdn": "s"}}
    assert len(transport["requests"]) == 1
    assert transport["requests"][0].get_header("Authorization") == "Bearer tok"


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_given_a_final_status_should_fail_after_one_request_with_the_services_words(transport, status):
    transport["outcomes"] = [_http_error(status, {"errorCode": "ItemNotFound", "message": "No such database"})]

    with pytest.raises(_fabric_get.FabricGetError) as exc:
        _fabric_get.get_json(_URL, "tok")

    assert str(exc.value).startswith(f"api.fabric.microsoft.com answered HTTP {status} ItemNotFound: No such database.")
    assert len(transport["requests"]) == 1
    assert transport["sleeps"] == []


def test_given_retry_after_should_wait_at_least_that_long_then_retry(transport):
    transport["outcomes"] = [_http_error(429, headers={"Retry-After": "7"}), b"{}"]

    assert _fabric_get.get_json(_URL, "tok") == {}
    assert transport["sleeps"] == [7.0]
    assert len(transport["requests"]) == 2


def test_given_a_5xx_without_retry_after_should_back_off_then_retry(transport):
    transport["outcomes"] = [_http_error(503), b"{}"]

    assert _fabric_get.get_json(_URL, "tok") == {}
    assert transport["sleeps"] == [_fabric_get.BACKOFF_BASE_SECONDS]


def test_given_a_wait_longer_than_the_budget_should_fail_now_naming_when_to_return(transport):
    transport["outcomes"] = [_http_error(429, {"errorCode": "RequestBlocked"}, {"Retry-After": "90"})]

    with pytest.raises(_fabric_get.FabricGetError) as exc:
        _fabric_get.get_json(_URL, "tok", budget=60.0)

    assert "rate-limiting this identity (RequestBlocked) until" in str(exc.value)
    assert exc.value.retry_after == "2023-11-14T22:14:50Z"
    assert (len(transport["requests"]), transport["sleeps"]) == (1, [])


def test_given_every_attempt_fails_should_stop_at_the_attempt_cap_with_the_last_cause(transport):
    transport["outcomes"] = [_http_error(503, {"message": "busy"}) for _ in range(_fabric_get.MAX_ATTEMPTS)]

    with pytest.raises(_fabric_get.FabricGetError, match=r"HTTP 503: busy\. The service failed; rerun later\."):
        _fabric_get.get_json(_URL, "tok", budget=600.0)

    assert len(transport["requests"]) == _fabric_get.MAX_ATTEMPTS


def test_given_a_dns_failure_should_fail_after_one_request_naming_the_host(transport):
    transport["outcomes"] = [urllib.error.URLError(socket.gaierror(11001, "getaddrinfo failed"))]

    with pytest.raises(_fabric_get.FabricGetError, match=r"^cannot resolve api\.fabric\.microsoft\.com"):
        _fabric_get.get_json(_URL, "tok")

    assert len(transport["requests"]) == 1


def test_given_a_reset_connection_should_retry(transport):
    transport["outcomes"] = [urllib.error.URLError(ConnectionResetError(10054, "reset")), b"{}"]

    assert _fabric_get.get_json(_URL, "tok") == {}
    assert len(transport["requests"]) == 2


def test_given_a_2xx_that_is_not_json_should_fail_with_what_came_back(transport):
    transport["outcomes"] = [b"<html>sign in</html>"]

    with pytest.raises(_fabric_get.FabricGetError,
                       match=r"api\.fabric\.microsoft\.com answered with a body that is not JSON, starting: <html>"):
        _fabric_get.get_json(_URL, "tok")


def test_given_a_redirect_should_refuse_to_carry_the_token_elsewhere():
    handler = _fabric_get._RefuseRedirects()

    with pytest.raises(_fabric_get.FabricGetError, match=r"redirect to 'evil\.example'; fab-test does not follow"):
        handler.redirect_request(None, None, 302, "Found", {}, "https://evil.example/x")


def test_given_a_ca_bundle_should_trust_it_on_top_of_the_system_store(tmp_path):
    """Live 2026-12-04: the Windows store lacked api.github.com's issuer while certifi had it."""
    import datetime

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "fab-test bundle-only CA")])
    now = datetime.datetime.now(datetime.UTC)
    ca = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
          .serial_number(x509.random_serial_number()).not_valid_before(now)
          .not_valid_after(now + datetime.timedelta(days=1))
          .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True).sign(key, hashes.SHA256()))
    bundle = tmp_path / "bundle.pem"
    bundle.write_bytes(ca.public_bytes(serialization.Encoding.PEM))

    context = _fabric_get._tls_context(str(bundle))
    subjects = [dict(pair[0] for pair in cert["subject"]) for cert in context.get_ca_certs()]

    assert {"commonName": "fab-test bundle-only CA"} in subjects

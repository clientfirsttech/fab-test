"""How the Data Agent provider fails: what it retries and what it never retries.

Review 2 should-fix 8 and 11 (Review 1 items 14 and 17). Always mocked: no live token endpoint or agent.
"""

from __future__ import annotations

import json
import urllib.request

import pytest

from tests.test_data_agent_provider import BASE, FakeAgent, _http_error, _options, agent, no_env_file, provider

pytestmark = [pytest.mark.fab_test, pytest.mark.data_agent]
__all__ = ["agent", "no_env_file", "provider"]  # fixtures, used by name


def _fabric_error(url, code, error_code, *, retriable=False):
    body = json.dumps({"requestId": "r-1", "errorCode": error_code, "message": f"{error_code} happened",
                       "isRetriable": retriable})
    return _http_error(url, code=code, body=body)


def _assistant_calls(agent: FakeAgent) -> int:
    return agent.initialized()


# -- what is never retried ---------------------------------------------------------


def test_given_fabric_says_an_error_is_not_retriable_should_report_it_at_once(provider, agent):
    agent.on_initialize = lambda url, _token: (_ for _ in ()).throw(_fabric_error(url, 409, "ItemLocked"))

    result = provider.call_api("q", _options(max_retries=3), {"vars": {}})

    assert _assistant_calls(agent) == 1
    assert "ItemLocked" in result["error"] and "ItemLocked happened" in result["error"]


def test_given_a_retriable_fabric_error_should_still_retry(provider, agent):
    agent.on_initialize = lambda url, _token: (_ for _ in ()).throw(
        _fabric_error(url, 429, "TooManyRequests", retriable=True))

    provider.call_api("q", _options(max_retries=2), {"vars": {}})

    assert _assistant_calls(agent) == 3


def test_given_a_paused_capacity_should_say_to_resume_it_and_not_retry(provider, agent):
    agent.on_initialize = lambda url, _token: (_ for _ in ()).throw(_fabric_error(url, 404, "CapacityNotActive"))

    result = provider.call_api("q", _options(max_retries=3), {"vars": {}})

    assert _assistant_calls(agent) == 1
    assert "CapacityNotActive" in result["error"] and "resume" in result["error"].lower()


def test_given_a_lone_question_the_agent_cannot_answer_should_report_it_and_not_ask_again(provider, agent):
    """The agent's own failure is its verdict, not a transient fault (Polite HTTP decision 5)."""
    agent.tool_error = "The agent could not answer."

    result = provider.call_api("Lone", _options(max_retries=1), {"vars": {}})

    assert "could not answer" in result["error"]
    assert len(agent.questions) == 1


# -- where the token goes ------------------------------------------------------------


def test_given_any_request_should_go_through_the_opener_that_refuses_redirects(provider, monkeypatch):
    """A revert to urllib.request.urlopen would follow a redirect with the token."""
    assert any(isinstance(handler, provider._RefuseRedirects) for handler in provider._OPENER.handlers)
    opened = []

    class Opener:
        def open(self, request, timeout):
            opened.append(request.full_url)
            raise OSError("stop here")

    monkeypatch.setattr(provider, "_OPENER", Opener())
    with pytest.raises(OSError, match="stop here"):
        provider._http_json("GET", BASE, token="tok-123")
    assert opened == [BASE]


def test_given_user_info_on_a_fabric_host_should_refuse_it(provider, monkeypatch):
    sent = []
    monkeypatch.setattr(provider, "_urlopen", lambda request, timeout: sent.append(request))

    with pytest.raises(provider._Final, match="user info") as raised:
        provider._http_json("GET", "https://me:pw@api.fabric.microsoft.com/v1/x", token="tok-123")
    assert sent == [] and "pw" not in str(raised.value)


def test_the_opener_is_a_urllib_opener():
    from fab_test.scripts import fabric_data_agent_provider as module

    assert isinstance(module._OPENER, urllib.request.OpenerDirector)

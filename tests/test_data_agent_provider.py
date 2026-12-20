"""Contract tests for the packaged Fabric Data Agent promptfoo provider.

Always mocked: no live token endpoint, no live Fabric agent. Ported from
PR #49, plus what it missed: promptfoo loads the provider by file path, and
credentials come from fab-test's own service-principal resolution.
"""

from __future__ import annotations

import importlib.util
import io
import typing
import urllib.error
from pathlib import Path

import pytest

pytestmark = [pytest.mark.fab_test, pytest.mark.data_agent]

BASE = "https://api.fabric.microsoft.com/v1/mcp/workspaces/ws/dataagents/agent/agent"
LEGACY = "https://api.fabric.microsoft.com/v1/workspaces/ws/dataagents/agent/aiassistant/openai"
FABRIC_SCOPE = "https://api.fabric.microsoft.com/.default"
SECRET = "super-secret-value"
_SP_VARS = (
    "FABRIC_TENANT_ID", "FABRIC_CLIENT_ID", "FABRIC_CLIENT_SECRET",
    "FABRIC_SERVICE_PRINCIPAL_ID", "FABRIC_SERVICE_PRINCIPAL_SECRET",
)


def _options(base_url: str = BASE, **overrides):
    return {"config": {"base_url": base_url, "timeout": 5, "max_retries": 1, "retry_delay": 0, **overrides}}


def _http_error(url: str, *, code: int = 404, body: str = "") -> urllib.error.HTTPError:
    return urllib.error.HTTPError(url, code, "boom", hdrs=None, fp=io.BytesIO(body.encode("utf-8")))


class FakeAgent:
    """The token endpoint and the agent's MCP endpoint, answering as a published agent does (probed 2026-12-07).

    Tests change one behaviour by setting an attribute: ``on_initialize`` (raise or not, given the call; the
    first request of every attempt), ``on_call`` (raise or not, given the question's number), ``reply``,
    ``tool_error`` (the tool answers ``isError``), ``rpc_error`` (a JSON-RPC error) or ``session``.
    """

    def __init__(self):
        self.calls: list[tuple[str, str, str]] = []
        self.rpcs: list[tuple[str, str | None]] = []  # (method, the Mcp-Session-Id it carried)
        self.token_forms: list[bytes] = []
        self.tokens_issued = 0
        self.questions: list[str] = []
        self.reply = "42"
        self.tool_error = None
        self.rpc_error = None
        self.session = None
        self.on_initialize = None
        self.on_call = None

    def __call__(self, method, url, **kwargs):
        token = kwargs.get("token", "")
        self.calls.append((method, url, token))
        if "oauth2/v2.0/token" in url:
            self.tokens_issued += 1
            self.token_forms.append(kwargs.get("data") or b"")
            return {"access_token": f"token-{self.tokens_issued}", "expires_in": 3600}
        if not url.endswith("/agent") or method != "POST":
            raise AssertionError(f"unexpected request: {method} {url}")
        message = kwargs["json"]
        rpc = message["method"]
        self.rpcs.append((rpc, (kwargs.get("headers") or {}).get("Mcp-Session-Id")))
        if rpc == "initialize":
            if self.on_initialize:
                self.on_initialize(url, token)
            if self.session and kwargs.get("response_headers") is not None:
                kwargs["response_headers"]["mcp-session-id"] = self.session
            return {"jsonrpc": "2.0", "id": message["id"], "result": {
                "protocolVersion": "2025-06-18", "serverInfo": {"name": "DataAgent MCP Server"}}}
        if rpc == "notifications/initialized":
            return {}
        if rpc == "tools/list":
            return {"jsonrpc": "2.0", "id": message["id"], "result": {"tools": [{
                "name": "DataAgent_agent", "inputSchema": {"type": "object", "properties": {
                    "userQuestion": {"type": "string"}}, "required": ["userQuestion"]}}]}}
        if rpc == "tools/call":
            assert message["params"]["name"] == "DataAgent_agent"
            self.questions.append(message["params"]["arguments"]["userQuestion"])
            if self.on_call:
                self.on_call(url, len(self.questions))
            if self.rpc_error:
                return {"jsonrpc": "2.0", "id": message["id"], "error": self.rpc_error}
            if self.tool_error:
                return {"jsonrpc": "2.0", "id": message["id"], "result": {
                    "isError": True, "content": [{"type": "text", "text": self.tool_error}]}}
            return {"jsonrpc": "2.0", "id": message["id"],
                    "result": {"content": [{"type": "text", "text": self.reply}]}}
        raise AssertionError(f"unexpected MCP method: {rpc}")

    def initialized(self) -> int:
        return sum(1 for rpc, _session in self.rpcs if rpc == "initialize")


@pytest.fixture
def no_env_file(monkeypatch, tmp_path):
    """No service principal from anywhere: not the environment, not the repo's own .fab-test/.env."""
    for var in _SP_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("PLAYWRIGHT_ENV_FILE", str(tmp_path / "absent.env"))
    return tmp_path


@pytest.fixture
def provider(monkeypatch, no_env_file):
    from fab_test.scripts import fabric_data_agent_provider as module

    module._TOKEN_CACHE.clear()
    module._CONVERSATIONS.clear()
    module._TOOL_CACHE.clear()
    monkeypatch.delenv("FAB_TEST_DATA_AGENT_AUTH", raising=False)
    monkeypatch.setenv("FABRIC_TENANT_ID", "tenant-id")
    monkeypatch.setenv("FABRIC_CLIENT_ID", "client-id")
    monkeypatch.setenv("FABRIC_CLIENT_SECRET", SECRET)
    monkeypatch.delenv("FABRIC_SCOPE", raising=False)
    monkeypatch.setattr(module, "_sleep", lambda _seconds: None)
    return module


@pytest.fixture
def agent(provider, monkeypatch):
    fake = FakeAgent()
    monkeypatch.setattr(provider, "_http_json", fake)
    return fake


# -- promptfoo's loader ------------------------------------------------------


def test_given_the_provider_modules_should_fit_one_maintenance_read():
    from fab_test.scripts import fabric_data_agent_provider as packaged

    modules = Path(packaged.__file__).parent.glob("*data_agent_provider*.py")
    sizes = {path.name: len(path.read_text(encoding="utf-8").splitlines()) for path in modules}
    assert sizes and max(sizes.values()) <= 400, sizes


def test_given_promptfoos_loader_should_import_the_provider_by_file_path():
    """promptfoo 0.124.0 (dist/src/python/wrapper.py) loads a provider with
    spec_from_file_location(<file stem>, path): no parent package, so a relative import fails."""
    from fab_test.scripts import fabric_data_agent_provider as packaged

    path = Path(packaged.__file__)
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert callable(module.call_api)
    result = module.call_api("q", _options(base_url="http://example.test/agent"), {"vars": {}})
    assert "https" in result["error"]


# -- asking through MCP (Data Agent MCP epic) ----------------------------------


def test_given_a_question_should_ask_it_through_the_agents_mcp_tool_and_reuse_the_token(provider, agent):
    first = provider.call_api("What is the answer?", _options(), {"vars": {}})
    second = provider.call_api("Ask again", _options(), {"vars": {}})

    assert first == second == {"output": "42"}
    assert agent.questions == ["What is the answer?", "Ask again"]
    assert agent.tokens_issued == 1
    assert [rpc for rpc, _session in agent.rpcs] == [
        "initialize", "notifications/initialized", "tools/list", "tools/call",
        "initialize", "notifications/initialized", "tools/call"]  # the tool is found once per agent


def test_given_no_fabric_scope_set_should_request_a_fabric_api_token(provider, agent):
    provider.call_api("q", _options(), {"vars": {}})

    assert b"scope=https%3A%2F%2Fapi.fabric.microsoft.com%2F.default" in agent.token_forms[0]


def test_given_a_session_in_the_handshake_should_send_it_on_every_later_request(provider, agent):
    agent.session = "session-7"

    provider.call_api("q", _options(), {"vars": {}})

    assert agent.rpcs[0] == ("initialize", None)
    assert {session for _rpc, session in agent.rpcs[1:]} == {"session-7"}


def test_given_a_suite_naming_the_retired_assistants_endpoint_should_ask_the_same_agent_through_mcp(provider, agent):
    assert provider.call_api("q", _options(base_url=LEGACY + "/"), {"vars": {}}) == {"output": "42"}
    assert {url for _m, url, _t in agent.calls if "oauth2" not in url} == {BASE}


def test_given_an_mcp_error_should_report_the_agents_message_and_not_ask_again(provider, agent):
    agent.rpc_error = {"code": -32603, "message": "The agent could not reach its data source."}

    result = provider.call_api("q", _options(max_retries=3), {"vars": {}})

    assert "could not reach its data source" in result["error"] and "-32603" in result["error"]
    assert len(agent.questions) == 1


def test_given_the_tool_answers_with_an_error_should_report_its_words_and_not_ask_again(provider, agent):
    agent.tool_error = "The agent could not query the model."

    result = provider.call_api("q", _options(max_retries=3), {"vars": {}})

    assert "could not query the model" in result["error"]
    assert len(agent.questions) == 1


def test_given_an_answer_that_never_comes_should_time_out_once_and_not_ask_again(provider, agent):
    """A retry would wait the whole timeout again: one test could take 4 x --timeout."""
    def too_slow(_url, _asked):
        raise TimeoutError("The read operation timed out")

    agent.on_call = too_slow

    result = provider.call_api("Wait forever", _options(timeout=5, max_retries=3), {"vars": {}})

    assert "timed out" in result["error"].lower() and "--timeout" in result["error"]
    assert len(agent.questions) == 1


def test_given_a_transient_failure_should_retry_and_return_the_output(provider, agent):
    def fail_first(_url, asked):
        if asked == 1:
            raise RuntimeError("temporary failure")

    agent.on_call = fail_first
    agent.reply = "ready"

    assert provider.call_api("Retry me", _options(), {"vars": {}}) == {"output": "ready"}
    assert len(agent.questions) == 2


def test_given_an_answer_as_server_sent_events_should_read_it_like_json(provider, monkeypatch):
    class Response(io.BytesIO):
        headers: typing.ClassVar[dict[str, str]] = {"Content-Type": "text/event-stream", "Mcp-Session-Id": "s-1"}

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

    body = (b'event: message\ndata: {"jsonrpc":"2.0","method":"notifications/progress","params":{}}\n\n'
            b'event: message\ndata: {"jsonrpc":"2.0","id":4,"result":{"content":[{"type":"text","text":"7"}]}}\n\n')
    monkeypatch.setattr(provider, "_urlopen", lambda _request, timeout: Response(body))
    seen: dict[str, str] = {}

    result = provider._http_json("POST", BASE, token="tok-123", json={}, response_headers=seen)

    assert result == {"jsonrpc": "2.0", "id": 4, "result": {"content": [{"type": "text", "text": "7"}]}}
    assert seen["mcp-session-id"] == "s-1"


# -- conversations fab-test carries (MCP keeps none) ---------------------------


def _turn(provider, prompt, **vars_):
    return provider.call_api(prompt, _options(), {"vars": {"conversation": "sales", **vars_}})


def test_given_a_follow_up_should_send_the_earlier_questions_and_answers_with_it(provider, agent):
    agent.reply = "March"
    _turn(provider, "Which month had the most sales?", reset=True)
    agent.reply = "April"

    assert _turn(provider, "And the month after it?") == {"output": "April"}

    first, follow_up = agent.questions
    assert first == "Which month had the most sales?"  # a first turn goes as it is
    assert "Which month had the most sales?" in follow_up and "March" in follow_up
    assert follow_up.rstrip().endswith("And the month after it?")


def test_given_a_conversation_that_is_reset_should_send_no_earlier_turns(provider, agent):
    _turn(provider, "Turn one", reset=True)
    _turn(provider, "Start over", reset=True)

    assert agent.questions == ["Turn one", "Start over"]


def test_given_a_turn_that_failed_should_leave_it_out_of_the_later_context(provider, agent):
    _turn(provider, "Turn one", reset=True)
    agent.tool_error = "no answer"
    _turn(provider, "Turn two")
    agent.tool_error = None
    _turn(provider, "Turn three")

    assert "Turn one" in agent.questions[-1] and "Turn two" not in agent.questions[-1]


def test_given_a_transient_failure_on_a_follow_up_should_ask_it_again(provider, agent):
    """Nothing is stored on the service, so asking again cannot put the turn in the conversation twice."""
    _turn(provider, "Turn one", reset=True)

    def fail_once(_url, asked):
        if asked == 2:
            raise RuntimeError("temporary failure")

    agent.on_call = fail_once

    assert _turn(provider, "Turn two") == {"output": "42"}
    assert len(agent.questions) == 3 and agent.questions[1] == agent.questions[2]


def test_given_two_conversations_should_keep_their_turns_apart(provider, agent):
    _turn(provider, "Sales turn", reset=True)
    provider.call_api("HR turn", _options(), {"vars": {"conversation": "hr", "reset": True}})
    _turn(provider, "Sales follow-up")

    assert "HR turn" not in agent.questions[-1] and "Sales turn" in agent.questions[-1]


def test_given_an_http_url_should_refuse_it(provider, agent):
    result = provider.call_api("Nope", _options(base_url="http://example.test/agent"), {"vars": {}})

    assert set(result) == {"error"}
    assert "https" in result["error"]
    assert agent.calls == []


# -- where the token may go (decision 17) --------------------------------------


@pytest.mark.parametrize("agent_url", [
    "https://evil.example/agent",
    "https://api.fabric.microsoft.com.evil.example/agent",
    "https://evilfabric.microsoft.com/agent",
    "https://user@evil.example/agent",
], ids=["foreign", "suffix-spoof", "no-dot-boundary", "userinfo"])
def test_given_a_base_url_off_the_fabric_hosts_should_refuse_it_before_any_token(provider, agent, agent_url):
    result = provider.call_api("q", _options(base_url=agent_url), {"vars": {}})

    assert set(result) == {"error"}
    assert "FAB_TEST_DATA_AGENT_ALLOWED_HOSTS" in result["error"]
    assert agent.calls == []  # no token requested, none sent


@pytest.mark.parametrize("agent_url", [
    BASE,
    "https://westus.fabric.microsoft.com/v1/x",
    "https://wabi-west-us.analysis.windows.net.powerbi.com/x",
    "https://API.Fabric.Microsoft.com/v1/x",
], ids=["api", "regional", "powerbi", "case"])
def test_given_a_fabric_or_power_bi_host_should_accept_it(provider, agent_url):
    assert provider._validated_base_url(agent_url) == agent_url.rstrip("/")


def test_given_a_host_allowed_by_the_callers_environment_should_call_it(provider, monkeypatch):
    monkeypatch.setenv("FAB_TEST_DATA_AGENT_ALLOWED_HOSTS", " gateway.contoso.example , other.example")

    assert provider._validated_base_url("https://Gateway.Contoso.Example/agent/") == (
        "https://Gateway.Contoso.Example/agent"
    )
    with pytest.raises(provider._Final):
        provider._validated_base_url("https://sub.gateway.contoso.example/agent")  # exact hosts only


def test_given_a_bearer_request_to_a_foreign_host_should_refuse_without_sending(provider, monkeypatch):
    sent = []
    monkeypatch.setattr(provider, "_urlopen", lambda request, timeout: sent.append(request))

    with pytest.raises(provider._Final, match=r"evil\.example"):
        provider._http_json("GET", "https://evil.example/agent", token="tok-123")
    assert sent == []


def test_given_a_redirect_should_refuse_to_follow_it_with_the_token(provider):
    import urllib.request

    request = urllib.request.Request(BASE, headers={"Authorization": "Bearer tok-123"})
    handler = provider._RefuseRedirects()

    with pytest.raises(provider._Final, match="redirect") as raised:
        handler.redirect_request(request, None, 302, "Found", {}, "https://evil.example/steal")
    assert "evil.example" in str(raised.value)
    assert "tok-123" not in str(raised.value)


@pytest.mark.parametrize("vars_", [
    {"agent": "sales"},
    {"query": "sales|||What were sales last month?"},
], ids=["vars.agent", "key|||question"])
def test_given_the_templates_fabric_urls_should_route_to_the_named_agent(provider, agent, vars_):
    options = {"config": {"fabric_urls": {"sales": BASE + "/", "hr": "https://elsewhere.test/x"},
                          "max_retries": 0}}

    assert provider.call_api("q", options, {"vars": vars_}) == {"output": "42"}
    assert all(url.startswith(BASE) for _m, url, _t in agent.calls if "oauth2" not in url)


def test_given_no_agent_url_should_say_which_keys_set_one(provider, agent):
    result = provider.call_api("q", {"config": {"max_retries": 3}}, {"vars": {}})

    assert "base_url" in result["error"] and "fabric_urls" in result["error"]
    assert agent.calls == []


def test_given_a_server_error_should_retry_then_report_it_in_one_sentence(provider, agent):
    def unavailable(url, token):
        raise _http_error(url, code=503, body="Service Unavailable")

    agent.on_initialize = unavailable

    result = provider.call_api("q", _options(max_retries=2), {"vars": {}})

    assert result == {"error": "api.fabric.microsoft.com answered HTTP 503: Service Unavailable. "
                               "The service failed; rerun later."}
    assert agent.initialized() == 3


def test_given_a_request_should_send_json_with_the_bearer_token(provider, monkeypatch):
    seen = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def read(self):
            return b'{"id": "item-9"}'

    def urlopen(request, timeout):
        seen.update(method=request.get_method(), url=request.full_url, body=request.data,
                    auth=request.get_header("Authorization"), timeout=timeout)
        return Response()

    monkeypatch.setattr(provider, "_urlopen", urlopen)

    result = provider._http_json("POST", BASE, token="tok-123", timeout=7, json={"a": 1})

    assert result == {"id": "item-9"}
    assert seen == {"method": "POST", "url": BASE, "body": b'{"a": 1}',
                    "auth": "Bearer tok-123", "timeout": 7}


# -- tokens ------------------------------------------------------------------


def test_given_a_token_within_the_refresh_margin_should_fetch_a_new_one(provider, agent):
    provider._TOKEN_CACHE[provider._token_cache_key(FABRIC_SCOPE)] = ("stale-token", provider._now() + 300)

    assert provider._get_token() == "token-1"
    assert agent.tokens_issued == 1


def test_given_a_401_should_refresh_the_token_once_and_carry_on(provider, agent):
    def reject_first_token(url, token):
        if token == "token-1":
            raise _http_error(url, code=401, body='{"error":"expired"}')

    agent.on_initialize = reject_first_token

    assert provider.call_api("Refresh me", _options(max_retries=0), {"vars": {}}) == {"output": "42"}
    assert agent.tokens_issued == 2


def test_given_a_401_after_refreshing_should_name_a_rejected_token_and_not_retry(provider, agent):
    def reject_every_token(url, token):
        raise _http_error(url, code=401, body='{"error":"InvalidAuthenticationToken"}')

    agent.on_initialize = reject_every_token

    result = provider.call_api("Who am I", _options(max_retries=3), {"vars": {}})

    assert "rejected the token (HTTP 401)" in result["error"]
    assert "fab-test auth status" in result["error"]
    assert agent.tokens_issued == 2  # one refresh, then no retries: a retry can't fix authentication


def test_given_a_403_should_name_the_access_it_needs_and_not_retry(provider, agent):
    def forbid(url, token):
        raise _http_error(url, code=403, body='{"error":"Forbidden"}')

    agent.on_initialize = forbid

    result = provider.call_api("May I", _options(max_retries=3), {"vars": {}})

    assert "HTTP 403" in result["error"]
    assert "workspace" in result["error"]
    assert agent.tokens_issued == 1


# -- credentials -------------------------------------------------------------


def test_given_no_service_principal_should_name_the_variables_and_call_nothing(provider, agent, monkeypatch):
    for var in _SP_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("FAB_TEST_DATA_AGENT_AUTH", "service-principal")  # else it falls back to az login

    result = provider.call_api("Hello", _options(max_retries=3), {"vars": {}})

    for var in ("FABRIC_TENANT_ID", "FABRIC_CLIENT_ID", "FABRIC_CLIENT_SECRET", "fab-test auth status"):
        assert var in result["error"]
    assert agent.calls == []


def test_given_part_of_a_service_principal_should_name_what_is_missing(provider, agent, monkeypatch):
    monkeypatch.delenv("FABRIC_CLIENT_SECRET")

    result = provider.call_api("Hello", _options(max_retries=3), {"vars": {}})

    assert "partially configured" in result["error"]
    assert "FABRIC_SERVICE_PRINCIPAL_SECRET" in result["error"]
    assert agent.calls == []


def test_given_a_service_principal_in_an_env_file_should_use_it_and_redact_its_secret(
    provider, monkeypatch, no_env_file
):
    file_secret = "secret-from-env-file"
    env_file = no_env_file / "sp.env"
    env_file.write_text(
        f"FABRIC_TENANT_ID=t\nFABRIC_SERVICE_PRINCIPAL_ID=c\nFABRIC_SERVICE_PRINCIPAL_SECRET={file_secret}\n",
        encoding="utf-8",
    )
    for var in _SP_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("PLAYWRIGHT_ENV_FILE", str(env_file))
    sent = {}

    def echo_secret(method, url, **kwargs):
        sent.update(kwargs)
        raise RuntimeError(f"token endpoint said: bad client_secret {file_secret}")

    monkeypatch.setattr(provider, "_http_json", echo_secret)

    result = provider.call_api("Hello", _options(max_retries=0), {"vars": {}})

    assert file_secret.encode() in sent["data"]  # the file's principal was the one used
    assert file_secret not in result["error"]
    assert "<redacted>" in result["error"]


def test_given_an_error_carrying_the_secret_or_a_token_should_redact_both(provider, agent):
    def leak(url, asked):
        raise RuntimeError(f"secret {SECRET} and Authorization: Bearer token-1 leaked")

    agent.on_call = leak

    result = provider.call_api("Nope", _options(max_retries=0), {"vars": {}})

    assert SECRET not in result["error"]
    assert "token-1" not in result["error"]


# -- progress, so a minute of live calls never looks hung (follow-up 18) ---------------


def test_each_answer_is_reported_to_the_progress_file_as_it_lands(provider, agent, monkeypatch, tmp_path):
    import json

    progress = tmp_path / "progress.jsonl"
    monkeypatch.setenv("FAB_TEST_DATA_AGENT_PROGRESS", str(progress))
    agent.tool_error = "The agent could not query the model."

    provider.call_api("How many?", _options(), {"vars": {}})
    agent.tool_error = None
    provider.call_api("And now?", _options(), {"vars": {}})

    lines = [json.loads(line) for line in progress.read_text(encoding="utf-8").splitlines()]
    assert [(line["query"], line["error"]) for line in lines] == [("How many?", True), ("And now?", False)]
    assert all(isinstance(line["seconds"], int) for line in lines)
    assert SECRET not in progress.read_text(encoding="utf-8")


def test_without_a_progress_file_nothing_is_written(provider, agent, monkeypatch, tmp_path):
    monkeypatch.delenv("FAB_TEST_DATA_AGENT_PROGRESS", raising=False)
    monkeypatch.chdir(tmp_path)
    assert provider.call_api("How many?", _options(), {"vars": {}}) == {"output": "42"}
    assert list(tmp_path.iterdir()) == []

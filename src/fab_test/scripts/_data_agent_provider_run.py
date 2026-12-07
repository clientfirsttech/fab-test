"""Data Agent request lifecycle (MCP) and retry coordination for the promptfoo provider."""

from __future__ import annotations

import contextlib
import itertools
import json
import os
import re
import time
import urllib.parse
from typing import Any, Protocol

from fab_test.scripts import _http_policy as policy


class Runtime(Protocol):
    """Provider state and test seams resolved at call time."""

    def __getattr__(self, name: str) -> Any: ...


def validated_base_url(runtime: Runtime, raw_url: str) -> str:
    """Refuse an http or non-Fabric agent URL before any token is fetched."""
    base_url = raw_url.rstrip("/")
    runtime._check_destination(base_url)
    return base_url


def _base_url(runtime: Runtime, options: dict[str, Any], context: dict[str, Any]) -> str:
    """Read the explicit base URL or template URL mapped by the test's agent variable."""
    config = options.get("config", {})
    vars_ = context.get("vars", {})
    fabric_urls = config.get("fabric_urls") or {}
    agent_key = vars_.get("agent") or vars_.get("agent_key") or vars_.get("fabric_url_key")
    if agent_key and agent_key in fabric_urls:
        return validated_base_url(runtime, str(fabric_urls[agent_key]))
    if config.get("base_url"):
        return validated_base_url(runtime, str(config["base_url"]))
    query = vars_.get("query") or ""
    if isinstance(query, str) and "|||" in query:
        key = query.split("|||", 1)[0]
        if key in fabric_urls:
            return validated_base_url(runtime, str(fabric_urls[key]))
    raise runtime._Final("No Data Agent URL configured. Set providers[].config.base_url or fabric_urls.")


def _conversation_key(base_url: str, vars_: dict[str, Any]) -> str:
    conversation = str(vars_.get("conversation") or vars_.get("conversation_id") or "").strip()
    return f"{base_url}::{conversation}" if conversation else ""


# A suite written before 2026-12-07 may still name the retired Assistants endpoint.
_ASSISTANTS_URL = re.compile(r"(https://[^/]+)/v1/workspaces/([^/]+)/dataagents/([^/]+)/aiassistant/openai")
# The agent's MCP endpoint (Microsoft Learn, "Data agent as Model Context Protocol server"; probed 2026-12-07).
_MCP_PROTOCOL = "2025-06-18"
_MCP_HEADERS = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
_QUESTION_ARGUMENT = "userQuestion"
_IDS = itertools.count(1)


def reply_json(payload: str) -> dict[str, Any]:
    """A reply body as JSON; a server-sent event stream gives its last message carrying a result or an error."""
    if not payload.lstrip().startswith(("event:", "data:", "id:", ":")):
        return json.loads(payload) if payload else {}
    reply: dict[str, Any] = {}
    for line in payload.splitlines():
        if line.startswith("data:"):
            message = json.loads(line[5:].strip())
            if isinstance(message, dict) and ("result" in message or "error" in message):
                reply = message
    return reply


def mcp_url(base_url: str) -> str:
    """The agent's MCP endpoint; a suite still naming the retired Assistants endpoint asks the same agent."""
    match = _ASSISTANTS_URL.fullmatch(base_url)
    return f"{match[1]}/v1/mcp/workspaces/{match[2]}/dataagents/{match[3]}/agent" if match else base_url


def _rpc(runtime: Runtime, url: str, session: str, method: str, params: dict[str, Any] | None, timeout: int,
         *, sink: dict[str, str] | None = None) -> dict[str, Any]:
    """One JSON-RPC request; a notification (no ``params``) expects no reply. An MCP error is the agent's verdict."""
    message: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
    headers = {**_MCP_HEADERS, **({"Mcp-Session-Id": session} if session else {})}
    if params is None:
        runtime._authed_json("POST", url, timeout=timeout, json=message, headers=headers)
        return {}
    message.update(id=next(_IDS), params=params)
    reply = runtime._authed_json("POST", url, timeout=timeout, json=message, headers=headers, response_headers=sink)
    if isinstance(reply, dict) and isinstance(reply.get("error"), dict):
        error = reply["error"]
        raise runtime._Final(runtime._redact(
            f"the Data Agent answered MCP error {error.get('code', '?')}: {error.get('message') or 'no message'}"))
    return runtime._field(reply, "result", url)


def _open(runtime: Runtime, url: str, timeout: int) -> str:
    """The MCP handshake; the session the server names, if it names one, goes on every later request."""
    sink: dict[str, str] = {}
    _rpc(runtime, url, "", "initialize", {"protocolVersion": _MCP_PROTOCOL, "capabilities": {},
                                          "clientInfo": {"name": "fab-test", "version": "1"}}, timeout, sink=sink)
    session = sink.get("mcp-session-id", "")
    _rpc(runtime, url, session, "notifications/initialized", None, timeout)
    return session


def _tool(runtime: Runtime, url: str, session: str, timeout: int) -> tuple[str, str]:
    """The agent's one tool and the name of its question argument, read once per agent."""
    with runtime._STATE_LOCK:
        cached = runtime._TOOL_CACHE.get(url)
    if cached:
        return cached
    tools = _rpc(runtime, url, session, "tools/list", {}, timeout).get("tools") or []
    if not tools or not tools[0].get("name"):
        host = urllib.parse.urlsplit(url).hostname
        raise runtime._Final(f"{host} lists no tool for this Data Agent; publish the agent, then run again")
    properties = (tools[0].get("inputSchema") or {}).get("properties") or {}
    argument = _QUESTION_ARGUMENT if _QUESTION_ARGUMENT in properties else next(iter(properties), _QUESTION_ARGUMENT)
    found = (str(tools[0]["name"]), str(argument))
    with runtime._STATE_LOCK:
        runtime._TOOL_CACHE[url] = found
    return found


def _ask(runtime: Runtime, url: str, session: str, tool: tuple[str, str], question: str, timeout: int) -> str:
    try:
        result = _rpc(runtime, url, session, "tools/call",
                      {"name": tool[0], "arguments": {tool[1]: question}}, timeout)
    except runtime._Retry as exc:
        if exc.timed_out:  # asking again would wait the whole timeout again
            raise runtime._Final(
                f"Timed out waiting for the Data Agent's answer after {timeout}s; raise the suite's "
                "providers[].config.timeout or --timeout if the agent is slow") from exc
        raise
    text = "\n".join(str(item.get("text", "")) for item in result.get("content") or []
                     if isinstance(item, dict) and item.get("type") == "text")
    if result.get("isError"):
        raise runtime._Final(runtime._redact(f"the Data Agent could not answer: {text or 'it gave no reason'}"))
    return text


def _question(runtime: Runtime, key: str, vars_: dict[str, Any], prompt: str) -> str:
    """The prompt, with a conversation's earlier answered turns before it: MCP keeps no conversation."""
    if not key:
        return prompt
    with runtime._STATE_LOCK:
        if vars_.get("reset") or vars_.get("reset_conversation"):
            runtime._CONVERSATIONS.pop(key, None)
        turns = list(runtime._CONVERSATIONS.get(key, []))
    if not turns:
        return prompt
    earlier = "\n\n".join(f"Question: {question}\nYour answer: {answer}" for question, answer in turns)
    return f"Earlier in this conversation:\n\n{earlier}\n\nNow answer this follow-up question: {prompt}"


def _run_once(
    runtime: Runtime, prompt: str, options: dict[str, Any], context: dict[str, Any],
) -> dict[str, str]:
    timeout = int(options.get("config", {}).get("timeout", 60))
    base_url = _base_url(runtime, options, context)
    url = mcp_url(base_url)
    vars_ = context.get("vars", {})
    key = _conversation_key(base_url, vars_)
    question = _question(runtime, key, vars_, prompt)
    session = _open(runtime, url, timeout)
    answer = _ask(runtime, url, session, _tool(runtime, url, session, timeout), question, timeout)
    if key:
        with runtime._STATE_LOCK:
            runtime._CONVERSATIONS.setdefault(key, []).append((prompt, answer))
    return {"output": answer}


def _report_progress(runtime: Runtime, prompt: str, started: float, result: dict[str, Any]) -> None:
    path = os.environ.get(runtime.PROGRESS_VAR)
    if not path:
        return
    entry = {"query": prompt, "seconds": round(time.monotonic() - started), "error": "error" in result}
    if "error" in result:
        entry["message"] = result["error"]
        if retry_after := (result.get("metadata") or {}).get("retry_after"):
            entry["retry_after"] = retry_after
    line = json.dumps(entry)
    with contextlib.suppress(OSError), runtime._PROGRESS_LOCK, open(path, "a", encoding="utf-8") as stream:
        stream.write(line + "\n")


def _blocked_result(text: str, until: float) -> dict[str, Any]:
    return {
        "error": text,
        "metadata": {"retry_after": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(until))},
    }


def _block(
    runtime: Runtime, base_url: str, why: str, delay: float | None, *, for_run: bool = False,
) -> dict[str, Any]:
    until = runtime._now() + (delay or runtime._BLOCK_SECONDS_WITHOUT_HEADER)
    with runtime._STATE_LOCK:
        runtime._BLOCKED[base_url] = (until, why, for_run)
    return _blocked_result(why, until)


def _still_blocked(runtime: Runtime, base_url: str) -> dict[str, Any] | None:
    with runtime._STATE_LOCK:
        until, why, for_run = runtime._BLOCKED.get(base_url, (0.0, "", False))
    return _blocked_result(f"Not asked: {why}", until) if for_run or runtime._now() < until else None


def _final_result(runtime: Runtime, base_url: str, exc: RuntimeError) -> dict[str, Any]:
    if exc.wait is not None:
        return _block(runtime, base_url, runtime._redact(str(exc)), exc.wait)
    return {"error": runtime._redact(str(exc))}


def _call_api(
    runtime: Runtime, prompt: str, options: dict[str, Any], context: dict[str, Any],
) -> dict[str, Any]:
    """Retry one question in the single layer owned by the provider."""
    config = options.get("config", {})
    retries = int(config.get("max_retries", 3))
    retry_delay = float(config.get("retry_delay", 2))
    budget = float(config.get("timeout", 60))
    try:
        base_url = _base_url(runtime, options, context)
    except runtime._Final as exc:
        return {"error": runtime._redact(str(exc))}
    if blocked := _still_blocked(runtime, base_url):
        return blocked
    waited, last = False, ""
    for attempt in range(retries + 1):
        try:
            return _run_once(runtime, prompt, options, context)
        except runtime._Final as exc:
            return _final_result(runtime, base_url, exc)
        except runtime._Retry as exc:
            if exc.delay is not None:
                if waited or exc.delay > budget or attempt >= retries:
                    return _block(runtime, base_url, str(exc), exc.delay, for_run=waited)
                waited = True
                runtime._sleep(exc.delay)
                continue
            last = str(exc)
        except Exception as exc:  # noqa: BLE001 - promptfoo needs every failure as an error response
            last = runtime._error_text(exc)
        if attempt >= retries:
            return {"error": last}
        runtime._sleep(policy.backoff(attempt, retry_delay))
    raise AssertionError("unreachable")


def call_api(
    runtime: Runtime, prompt: str, options: dict[str, Any], context: dict[str, Any],
) -> dict[str, Any]:
    """Run one promptfoo provider call and persist its progress line."""
    started = time.monotonic()
    result = _call_api(runtime, prompt, options, context)
    _report_progress(runtime, prompt, started, result)
    return result

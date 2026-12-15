# Data Agent MCP Epic

**Status:** ✅ DONE (2026-12-07): unit tests and Data Agent Live pass locally (7 of 7 questions judged; the follow-up passed)
**Goal:** Ask deployed Fabric Data Agents their questions again, through the MCP endpoint, after Fabric retired the Assistants API.

## Overview

Since about 2026-12-04 every Data Agent run fails: each question gets `HTTP 410 FeatureNotAvailable: The Assistants
API is deprecated and no longer available. Use the Responses API instead.` (Data Agent Live, PR #99, 2026-12-07).
fab-test's provider asked through `.../dataagents/{id}/aiassistant/openai` (assistant, thread, message, run, poll,
read, delete), and that API is gone.

The public Responses path beside it answers `404 EntityNotFound`; Microsoft's SDK reaches Responses only through an
internal capacity host and token. The documented public way is the agent's MCP endpoint,
`https://api.fabric.microsoft.com/v1/mcp/workspaces/{ws}/dataagents/{id}/agent`: an `initialize` handshake,
`tools/list` (one tool, whose input is `userQuestion`) and `tools/call`. A probe with the service principal and a
Fabric-scoped token got the handshake and the tool (2026-12-07).

MCP keeps no conversation. Microsoft's docs say callers "must orchestrate multi-turn interactions by maintaining
conversation state and supplying relevant context". Decision (user, 2026-12-07): fab-test carries the conversation,
sending the earlier turns with each follow-up, so suites, `tests init` and editing keep their follow-ups.

Sources: [Data agent as an MCP server](https://learn.microsoft.com/fabric/data-science/data-agent-mcp-server),
[Fabric data agent Python SDK](https://learn.microsoft.com/fabric/data-science/fabric-data-agent-sdk).

---

## Ask Through MCP

Each question goes to the agent's MCP endpoint instead of the retired Assistants API.

**Requirements:**
- Given a question for a deployed Data Agent, should ask it through the agent's MCP endpoint and return the agent's text answer
- Given a run without FABRIC_SCOPE set, should request a token for the Fabric API scope
- Given the MCP server names a session in its handshake, should send that session on the requests that follow
- Given an answer sent as server-sent events, should return the same answer as one sent as JSON
- Given the agent answers with an MCP error, should report the agent's own message and not ask again
- Given a resolved Data Agent, should build the agent's MCP endpoint, never the retired Assistants endpoint

---

## Suites Written For The Assistants Endpoint

A suite may hard-code the old URL in `base_url` or `fabric_urls`.

**Requirements:**
- Given a suite whose agent URL names the retired Assistants endpoint, should ask the same agent through its MCP endpoint

---

## Conversations Carried By fab-test

**Requirements:**
- Given a follow-up in a conversation, should send the earlier questions and the agent's answers with the new question
- Given a conversation that is reset, should send no earlier turns
- Given a turn that failed, should leave it out of the later turns' context
- Given a transient failure on a follow-up, should ask it again, since nothing is stored on the service to duplicate

---

## Live Integration

**Requirements:**
- Given Data Agent Live in CI, should ask the deployed agent every question and get a verdict for each

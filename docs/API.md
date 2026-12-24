# API surface

## VOID API (Phases 1–3, implemented)

Served by `services/api` on `http://127.0.0.1:8765`. The OpenAPI document is generated into [`packages/contracts/openapi.json`](../packages/contracts/openapi.json) and the desktop's TypeScript types into `packages/contracts/src/api.ts` (`npm run contracts`). CI fails if they drift.

Every route except `/healthz` needs `Authorization: Bearer <per-launch token>` and passes the default-deny policy broker. Only the Electron main process holds the token.

| Method and path | Purpose | Notes |
|---|---|---|
| `GET /healthz` | Liveness for scripts | No auth; returns `{"ok": true}` only |
| `GET /v1/health` | Component health: database and runtime (OpenClaw gateway or the labelled fixture) | Real checks on every call; overall `degraded` if any component is not ok |
| `GET /v1/capabilities` | What works now and why other things don't | Unavailable items carry the phase or flag that enables them |
| `POST /v1/conversations` | Create a conversation | 201; session key `void-conv-<id>` |
| `GET /v1/conversations?limit=&q=` | List the owner's conversations, pinned first, then most recently used | `limit` 1–200; `q` searches titles, owner messages and finished replies (case-insensitive, wildcards literal) |
| `GET /v1/conversations/{id}` | One conversation | 404 if not the owner's |
| `PATCH /v1/conversations/{id}` | Change `{"title"?, "pinned"?}` | Title 1–120 characters; audited without the title text |
| `DELETE /v1/conversations/{id}` | Delete a conversation with its runs and events | 204; 409 while a run is active; audited. OpenClaw's own session file is not removed (see SECURITY) |
| `GET /v1/conversations/{id}/history?limit=` | Newest events in order, without the deltas of succeeded runs | `limit` 1–5000 |
| `POST /v1/conversations/{id}/messages` | Submit `{"text", "model"?, "reasoning"?}`; starts a run | 202 with the run and the conversation (titled from its first message); `reasoning` defaults to true and is forced on for a repeated message; 409 if a run is active in the conversation; 429 at 2 concurrent runs; 422 for a non-local model (audited) or text over 16,000 characters; 413 for bodies over 64,000 bytes |
| `GET /v1/runs/{id}` | Run status | `queued`, `running`, `succeeded`, `failed`, `cancelled` |
| `POST /v1/runs/{id}/cancel` | Cancel a run | 202; closes the upstream stream |
| `GET /v1/runs` | The owner's active runs (`queued` or `running`), oldest first | Phase 2; the desktop seeds the core's satellites from this after every (re)connect |
| `POST /v1/runs/stop-all` | Cancel every active run | Phase 2; 202 with `{"cancelled_runs": [...]}`; emits `system.stopped`; audited with scope `runs:*` |
| `GET /v1/audit?limit=` | Audit records, newest first | Phase 2; `limit` 1–500 (default 100); summaries are redacted and never contain message text |
| `GET /v1/tools` | The fixed, versioned tool registry with risk levels | Phase 3 |
| `POST /v1/tools/preview` | Validate `{"tool", "args"}` and create a bound, pending approval with its human-readable preview | Phase 3; 200 with the approval; validation failures are 422 and audited |
| `POST /v1/tools/execute` | Run a tool against its approval (`approval_id` required for R1/R2) | Phase 3; returns the verified outcome; changed arguments after approval → 409 and the approval is invalidated; expired/replayed/revoked approvals → 409 |
| `GET /v1/approvals` | The owner's approvals, newest first (expired ones are reported as expired) | Phase 3 |
| `POST /v1/approvals/{id}/decide` | Approve or deny a pending approval (`{"approve": true|false}`) | Phase 3; owner only |
| `POST /v1/approvals/{id}/revoke` | Revoke an approved-but-not-yet-run approval | Phase 3; owner only |
| `GET /v1/voice/status` | Voice engine state: available, muted, listening, speaking, microphone | Phase 3 |
| `POST /v1/voice/speak` | Speak `{"text"}` with the local Windows voice | Phase 3; 409 while muted; audited with character count only |
| `POST /v1/voice/stop` | Stop speaking immediately (barge-in) | Phase 3 |
| `POST /v1/voice/listen/start` | Start dictation | Phase 3; 409 while muted |
| `POST /v1/voice/listen/stop` | Stop dictation and return the transcript for the composer draft | Phase 3 |
| `POST /v1/voice/turn` | One hands-free turn: listen until the owner pauses, return the transcript. `{"conversation": true}` keeps the microphone open afterwards; talking over the reply stops it and emits `voice.state_changed` with `interrupted: true` | Phase 3 |
| `POST /v1/voice/cancel` | Stop speech and drop any recording, untranscribed | Phase 3 |
| `POST /v1/voice/mute` | Set mute (`{"muted": true|false}`); muting stops speech and listening | Phase 3 |
| `GET /v1/events?since=&conversation_id=&limit=` | Event replay page | `limit` 1–1000 |
| `GET /v1/events/head` | Latest event `seq` | Desktop starts its stream here |
| `WS /v1/events?since=` | Replay then live events | Frames `{"type":"event","event":{...}}` and one `{"type":"replay.complete","seq":n}`; unauthorized → HTTP 403 before accept; a subscriber that falls 2,000 events behind is closed with code 1013 and should reconnect with its last `seq` |
| `POST /v1/system/shutdown` | Graceful stop (used by `dev.ps1`) | Owner only, audited |

Event types: `conversation.user_submitted`, `model.stream.delta` (coalesced every 0.1 s or 400 characters), `model.stream.completed`, `run.state.changed`, `system.degraded`, `system.stopped` (payload `{"cancelled_runs": [...]}`). Phase 3 adds `approval.requested`, `approval.decided`, `tool.executed`, `tool.denied` and `voice.state_changed` (state only — never a transcript). Events have a global, gap-free `seq`.

The remaining endpoints in [`VOID_BUILD_SPEC.md`](../VOID_BUILD_SPEC.md) §5 (projects, agents, memory) are not implemented.

## Upstream calls VOID makes (verified against OpenClaw 2026.12.17)

All calls go from the VOID backend to `http://127.0.0.1:18789` with `Authorization: Bearer <gateway token>`. Nothing below is exposed to the renderer or phone.

| Purpose | Call | Used in Phase 1 |
|---|---|---|
| Readiness | `POST /tools/invoke` `{"tool":"session_status","args":{}}` → 200 | Yes |
| Chat turn | `POST /v1/chat/completions` `{"model":"openclaw/main","user":"<session key>","messages":[...]}` | Yes |
| Streaming | same with `"stream": true`; SSE `data:` lines ending `data: [DONE]` | Yes |
| Session identity | `user` field → session `agent:main:openai-user:<user>` | Yes |
| Model override | header `x-openclaw-model: ollama/qwen3:14b` | Yes |
| Cancel | close the HTTP stream; gateway aborts the run | Yes |
| Explicit abort, run IDs, tool events | WebSocket protocol v4: `chat.send`, `chat.abort`, `sessions.abort`, `agent.wait` | No — needs device signing |

Retries: only before any output, on 502/503/504 or connection errors. A stream that breaks after partial output fails the run instead of silently restarting it. 401/403 is never retried.

Upstream references: `references/openclaw/docs/gateway/openai-http-api.md`, `docs/gateway/protocol/`, `docs/gateway/tools-invoke-http-api.md`.

## Ollama (fallback adapter, not wired in Phase 1)

`POST http://127.0.0.1:11434/api/chat` with `tools`, `stream`, `options.num_ctx`. Verified tool calling, streaming, timeout and 404 on unknown model for qwen3:8b and qwen3:14b.

# API surface

## VOID API (planned)

The VOID endpoints in [`VOID_BUILD_SPEC.md`](../VOID_BUILD_SPEC.md) §5 are proposed contracts; **none exist yet**. Phase 1 implements only `GET /api/v1/health`, `GET /api/v1/capabilities`, conversations, runs and cancel, on `127.0.0.1:8765` with local authenticated bootstrap.

## Upstream calls VOID will make (verified against OpenClaw 2026.12.17)

All calls go from the VOID backend to `http://127.0.0.1:18789` with `Authorization: Bearer <gateway token>`. Nothing below is exposed to the renderer or phone.

| Purpose | Call | Verified in Phase 0 |
|---|---|---|
| Readiness | `POST /tools/invoke` `{"tool":"session_status","args":{}}` → 200 | Yes |
| Chat turn | `POST /v1/chat/completions` `{"model":"openclaw/main","user":"<conversation id>","messages":[...]}` | Yes |
| Streaming | same with `"stream": true`; SSE `data:` lines ending `data: [DONE]` | Yes |
| Session identity | `user` field (or `x-openclaw-session-key` header) → session `agent:main:openai-user:<user>` | Yes |
| Model override | header `x-openclaw-model: ollama/qwen3:14b` | Yes |
| Cancel | close the HTTP stream; gateway aborts the run | Yes (log evidence) |
| Explicit abort, run IDs, tool events | WebSocket protocol v4: `chat.send`, `chat.abort`, `sessions.abort`, `agent.wait` | No — needs device signing |

Upstream references: `references/openclaw/docs/gateway/openai-http-api.md`, `docs/gateway/protocol/`, `docs/gateway/tools-invoke-http-api.md`.

## Ollama (fallback adapter)

`POST http://127.0.0.1:11434/api/chat` with `tools`, `stream`, `options.num_ctx`. Verified tool calling, streaming, timeout and 404 on unknown model for qwen3:8b and qwen3:14b.

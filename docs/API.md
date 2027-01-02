# API surface

## VOID API (implemented)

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
| `DELETE /v1/conversations/{id}` | Delete a conversation with its runs and events | 204; 409 while a run is active; audited. With the optional OpenClaw runtime, its own session file is not removed |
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
| `GET /v1/memories?q=&scope=&limit=` | List memories, or semantic-search them when `q` is given | Phase 4; pgvector similarity, scope and grant isolation, at most 10 results for search |
| `POST /v1/memories` | Store a memory `{"content", "scope", "kind", "source", "privacy"}` | Phase 4; 201; secret-looking content rejected with 400 |
| `PATCH /v1/memories/{id}` | Edit a memory | Phase 4; 404 if not the owner's |
| `DELETE /v1/memories/{id}` | Forget a memory permanently | Phase 4; 204 |
| `GET /v1/memories/grants` / `POST /v1/memories/grants` | List or create a scope-sharing grant `{"from_scope", "to_scope"}` | Phase 4 |
| `GET /v1/models` | Model catalog with privacy mode, VRAM, cost and blocked reasons | Phase 4 |
| `GET /v1/agents?limit=` | The owner's agent definitions, newest version first per name | Phase 5; drafts, active, paused, retired |
| `POST /v1/agents/proposals` | Factory-validate a proposal and store it as a draft version | Phase 5; 201; 400 for unknown tools, wildcard scopes, unbounded limits, or secret-bearing instructions |
| `POST /v1/agents/trio` | Propose the Researcher/Writer/Reviewer trio for `{"topic"}` as drafts | Phase 5; 201 with three definitions |
| `GET /v1/agents/{id}` | One definition | Phase 5; 404 if not the owner's |
| `POST /v1/agents/{id}/activate` \| `pause` \| `retire` | Owner lifecycle approval | Phase 5; definitions are immutable, so this is the only change allowed; 409 on an invalid transition; audited |
| `POST /v1/agents/{id}/runs` | Start one bounded run of an active definition `{"input_text", "parent_run_id"?, "child_tools"?, "child_scopes"?, "child_budget_usd"?}` | Phase 5; 201 queued; 409 when not active, at capacity, over depth/fanout, or widening a parent's permissions; cloud models refused in `local_only` |
| `GET /v1/agent-runs?definition_id=&limit=` | Agent run history, newest first | Phase 5 |
| `GET /v1/agent-runs/{id}` | One agent run with output, error and usage | Phase 5 |
| `POST /v1/agent-runs/{id}/cancel` | Cancel a queued or running agent run | Phase 5; 202; also cancelled by `POST /v1/runs/stop-all` |
| `GET` / `POST /v1/projects` | List plans, or store a validated plan as a draft | Phase 6; 400 for an invalid graph |
| `POST /v1/projects/demo-report` | Draft the five-step cited report for `{"topic"}` | Phase 6; 201 |
| `GET` / `PATCH /v1/projects/{id}` | One plan; edit a draft | Phase 6 |
| `POST /v1/projects/{id}/activate` \| `pause` \| `archive` | Owner lifecycle | Phase 6; 409 on an invalid transition |
| `POST /v1/projects/{id}/runs` | Start a run | Phase 6; 201; 409 unless active |
| `GET /v1/project-runs`, `GET /v1/project-runs/{id}` | Runs with steps, files and effects | Phase 6 |
| `POST /v1/project-runs/{id}/approve/{node_id}` | Decide an approval step `{"approve": true\|false}` | Phase 6; 409 if the step is not waiting |
| `POST /v1/project-runs/{id}/resume` \| `cancel` | Continue from the last finished step, or cancel | Phase 6 |
| `GET` / `POST /v1/projects/{id}/schedules` | List or create weekly schedules `{"timezone", "weekday", "hour", "minute", "enabled"}` | Phase 6; weekday 0 is Monday |
| `POST /v1/project-schedules/{id}/toggle` | Turn a schedule on or off `{"enabled"}` | Phase 6 |
| `GET /v1/access/apps` | Installed Start-menu apps and whether each is granted | Permissions tab |
| `GET` / `POST /v1/access/grants` | List grants, or grant an app | Owner only |
| `PATCH /v1/access/policy` | Change the access policy | Owner only |
| `DELETE /v1/access/grants/{app_name}` | Revoke a grant | Owner only |
| `POST /v1/voice/profile/owner` \| `own` | Voice setup: learn the owner's voice, then V.O.I.D.'s own as heard here | Opens the microphone; 409 while muted, busy or stopped; 422 when the voices cannot be told apart |
| `DELETE /v1/voice/profile` | Forget the owner's voice | |
| `GET` / `PUT /v1/companion` | Low power, notification settings, and waiting notifications (app and time only) | `{"power": "auto"\|"low"\|"full", "announce", "listen_for_answer"}` |
| `POST /v1/notices/{id}/reveal` | Read one notification because the owner asked | Audited without contents; 404 when it is gone |
| `POST` / `DELETE /v1/voice/voices[/{name}]` | Teach another person's voice, or forget one | Opens the microphone, shown as on |
| `POST /v1/notices/clear` | Empty the list behind the bell | The notifications in Windows stay |
| `GET /v1/overview` | Counts for the status bar | |
| `GET /v1/greeting` | A short opening line for a new chat | No model |
| `GET /v1/ready`, `POST /v1/models/warm` | Whether the models are loaded, who stands in, and which stronger model is on its way; load one | |
| `GET` / `PUT /v1/personal/models`, `POST /v1/personal/models/search` | Where each kind of model lies on this PC | |
| `GET /v1/models/suite` | This PC, every model on it with its path and what it can do, which one does which work, the open models worth having with their licence, and work in progress | Reads this PC and Ollama only |
| `POST /v1/models/look` | What kind of model lies at a path `{"path"}` | Owner only; whole paths on this PC's own drives; reads names and the first bytes of files, changes nothing |
| `POST /v1/models/add` | Use the model at that path | Owner only, audited; one at a time (409); nothing is moved or deleted |
| `POST /v1/models/optimise` | Try models out on this PC `{"models"}`, all when empty | Owner only, audited; installed models only; refused while V.O.I.D. works, stops when a message comes |
| `POST /v1/models/stop` | Stop adding or optimising | What was finished is kept |
| `POST /v1/models/choose` | Pick a model for one kind of work `{"role","model"}`; an empty model leaves it to V.O.I.D. | Owner only, audited; only installed models |
| `POST /v1/models/fetch` \| `cancel` | Fetch an open model by name through Ollama, or stop | Owner only, audited; one at a time (409); the name and the room on the drive are checked first |
| `GET /v1/pictures` | Picture and video models and the engine: what is there, what is missing, where it could live, work in progress | Reads the disk only |
| `POST /v1/pictures/setup` \| `move` | Fetch what a model misses, or move or copy it `{"model","folder","keep"}` | Owner only, audited; one at a time (409); only folders that `GET` offered; every file checked by SHA-256 |
| `POST /v1/files/video` | A finished video of the workspace, for the player in the chat | Paths outside it are refused; MP4 up to 120 MB |
| `POST /v1/pictures/cancel` | Stop fetching or moving | What was fetched is kept |
| `GET /v1/files/tree`, `POST /v1/files/preview` \| `render` \| `image` \| `import` \| `mkdir` \| `write` \| `open` \| `reveal` \| `run` | Files in the workspace | Paths outside it are refused; `render` gives a page for the artifact pane |
| `POST /v1/code/edit` | New text for the selected lines, from the local model | Nothing is written |
| `GET /v1/speech/corrections`, `PATCH` / `DELETE /v1/speech/corrections/{id}` | Words that were misheard and corrected | |
| `/v1/tool-factory…`, `/v1/skills…` | Tools made in the sandbox, and learned skills | Phase 7; see the OpenAPI document |
| `GET /v1/events?since=&conversation_id=&limit=` | Event replay page | `limit` 1–1000 |
| `GET /v1/events/head` | Latest event `seq` | Desktop starts its stream here |
| `WS /v1/events?since=` | Replay then live events | Frames `{"type":"event","event":{...}}` and one `{"type":"replay.complete","seq":n}`; unauthorized → HTTP 403 before accept; a subscriber that falls 2,000 events behind is closed with code 1013 and should reconnect with its last `seq` |
| `GET /v1/updates`, `POST /v1/updates/look` | This version, the newest one, and what was chosen | H34; *look* asks GitHub |
| `POST /v1/updates/choose` | `{"when": "now"|"close"|"later"}` | H34; owner only, audited. Fetches and checks the new version, installs nothing |
| `PUT /v1/updates/daily`, `POST /v1/updates/seen` | The daily look on or off; the note about the last update was read | H34 |
| `POST /v1/system/shutdown` | Graceful stop (used by `dev.ps1`) | Owner only, audited |

Event types: `conversation.user_submitted`, `model.stream.delta` (coalesced every 0.1 s or 400 characters), `model.stream.completed`, `run.state.changed`, `system.degraded`, `system.stopped` (payload `{"cancelled_runs": [...]}`). Phase 3 adds `approval.requested`, `approval.decided`, `tool.executed`, `tool.denied` and `voice.state_changed` (state only — never a transcript). Phase 4 adds `memory.updated`. Phase 5 adds `agent.proposed`, `agent.updated`, `agent.run.started` and `agent.run.finished`; agent events carry the agent run id in the payload because `events.run_id` belongs to chat runs. Phase 6 adds `project.*` events. `system.power` reports low power on or off, and `notice.arrived` names an app and a count, never the text. Events have a global, gap-free `seq`.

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

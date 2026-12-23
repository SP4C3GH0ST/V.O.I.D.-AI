# V.O.I.D. architecture

V.O.I.D. (Virtual Orchestration Intelligence Daemon) is a local-first Windows personal intelligence environment. This document is the Phase 0 baseline; [`VOID_BUILD_SPEC.md`](../VOID_BUILD_SPEC.md) is the full contract and [ADR-001](adr/ADR-001-runtime.md) records the runtime decision.

## Components

```mermaid
flowchart TD
  U[Owner: text, voice, phone] --> UI[Electron desktop + mobile PWA]
  UI -->|typed IPC / authenticated API| API[VOID FastAPI, loopback]
  API --> DB[(PostgreSQL + pgvector)]
  API --> W[VOID worker + scheduler]
  W --> G[LangGraph task graphs]
  G --> R[AgentRuntime interface]
  R -->|HTTP now, WS later| OC[OpenClaw gateway 2026.12.17, child process]
  OC --> OL[Ollama 0.40.25, qwen3:8b default]
  R -. fallback adapter .-> OL
  G --> P[Policy broker: permissions, approvals, budgets, audit]
  P --> T[Typed VOID tools]
  P --> WB[Windows bridge, narrow allowlist]
  P -. disabled .-> UFO[UFO executor, isolated desktop only]
  API --> EV[Sequenced event stream] --> UI
```

## Ownership boundaries

| Concern | Owner | Notes |
|---|---|---|
| Projects, tasks, agent definitions, approvals, audit, memory | VOID (PostgreSQL) | Canonical store |
| Model sessions | OpenClaw | Session key `void-conv-<conversation id>`; OpenClaw holds the model-side transcript |
| Conversation display history | VOID (`events` table) | User and assistant text are stored as sequenced events so the desktop can replay after reconnect; audit records never contain message text |
| Delegation and worker creation | VOID orchestrator | Model-driven `sessions_spawn` is denied (ADR-001) |
| Host side effects (files, apps, network) | VOID policy broker + typed tools | OpenClaw host tools are denied |
| Model inference | Ollama via OpenClaw; direct Ollama as fallback | One heavy local generation at a time |
| Rendering | Electron renderer (React Three Fiber) | Unprivileged; no gateway token |

## Trust boundaries

- The renderer, model output, web content, documents and generated code are untrusted.
- The OpenClaw gateway token is owner-equivalent. Only the VOID backend and the OpenClaw child process hold it.
- Every service binds to `127.0.0.1`. Remote access (Phase 8) goes through a private network plus VOID application auth, never to OpenClaw directly.

## Verified hardware budget (Phase 0)

| Resource | Measured |
|---|---|
| GPU | RTX 5070 Ti, 16,303 MiB |
| qwen3:8b at 32K context | 9.3 GiB VRAM, ~132 tok/s |
| qwen3:14b at 32K context | 13.4 GiB VRAM, ~48 tok/s, leaves ~0.7 GiB |
| 3D core, 60K particles | 232 fps uncapped during inference (browser); 30 fps cap stable |
| OpenClaw prompt overhead | ~3,750 tokens per turn |

Default policy: qwen3:8b; 14B only on request, with reduced context or the renderer in low-power mode.

## Repository layout (Phase 1)

| Path | Contents |
|---|---|
| `void/` | Python core: settings, domain models, secrets, security (path resolver, policy broker), persistence, runtimes, Windows job object |
| `services/api/` | FastAPI app, run manager, event bus, OpenAPI export |
| `migrations/` | Alembic migrations (async) |
| `packages/contracts/` | TypeScript types generated from the API's OpenAPI document |
| `apps/desktop/` | Electron main + preload, React renderer |
| `runtime/openclaw/` | Pinned OpenClaw install (lockfile only in Git) |
| `infra/` | Docker Compose for Postgres + pgvector, loopback only |
| `scripts/` | `setup.ps1`, `doctor.ps1`, `dev.ps1`, `test.ps1` |
| `spikes/` | Phase 0 compatibility tests, kept as evidence |

## Phase 1 runtime decisions

- **One event loop type.** psycopg's async driver cannot use Windows' default Proactor loop, so the API, migrations and tests all run on a selector loop (`void/aio.py`). The OpenClaw child process is therefore managed with `subprocess.Popen`, not asyncio subprocesses.
- **Ordered events.** `append_event` takes a Postgres advisory transaction lock and the API publishes under one writer lock, so live WebSocket order equals `seq` order. Clients reconnect with `?since=<last seq>`; the server replays from the database, then streams live events and drops duplicates.
- **Gateway lifetime.** The API starts OpenClaw suspended, assigns it to a kill-on-close Windows Job Object, then resumes it. If the API is killed, Windows ends the gateway tree.
- **Desktop boundary.** The renderer is sandboxed with `connect-src 'none'`; Electron main holds the per-launch API token and does all HTTP and WebSocket traffic. The preload exposes a small typed bridge.
- **Persona.** VOID writes its own `IDENTITY.md`, `SOUL.md`, `AGENTS.md` and `USER.md` into the OpenClaw workspace at every start (`void/runtime/persona.py`) and disables OpenClaw's stock bootstrap templates, so the model's description of its abilities matches `/v1/capabilities`.

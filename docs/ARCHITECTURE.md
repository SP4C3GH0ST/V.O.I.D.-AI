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
| Conversation transcripts and model sessions | OpenClaw | VOID stores session keys and selected summaries only |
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

## Repository layout (target)

See spec §4. Phase 0 adds `spikes/` (throwaway compatibility tests, kept as evidence) and `scripts/phase0-smoke.ps1`. Production modules arrive in Phase 1.

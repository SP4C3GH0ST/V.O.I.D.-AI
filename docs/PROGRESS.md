# Progress log

## Phase 1: runnable foundation (24 Dec 2026)

**Status:** gate passed 24 Dec 2026; owner approved moving to Phase 2. Evidence: [`acceptance/phase1.md`](acceptance/phase1.md).

### Done

- Monorepo: uv project (Python 3.12, frozen lock), npm workspaces (`packages/contracts`, `apps/desktop`), Postgres 17 + pgvector in Docker on loopback, Alembic migrations.
- Core: settings with local-only validators, Windows Credential Manager secrets, workspace path resolver, default-deny policy broker, audit.
- Runtime: `AgentRuntime` interface; OpenClaw HTTP adapter (streaming, bounded retries, cancel, per-conversation sessions); labelled fixture runtime; generated hardened OpenClaw config; gateway supervisor with a kill-on-close job; VOID-owned persona files.
- API: authenticated loopback FastAPI with health, capabilities, conversations, messages, runs, cancel, sequenced event replay and WebSocket, graceful shutdown ([`API.md`](API.md)).
- Desktop: Electron with sandboxed renderer, typed preload bridge, chat with streaming and Stop, health pills, capabilities panel, fixture banner.
- Scripts: `setup.ps1`, `doctor.ps1`, `dev.ps1`, `test.ps1` ([`OPERATIONS.md`](OPERATIONS.md)); CI workflow.
- Gate: T01, T05 (basic), T12 (local-only part) and T25 pass; live gateway tests 15/15.

### Carried forward

- T12 blocked-provider prompt and cost cap: Phase 4 (model routing).
- T05 artifact creation: Phase 3 (first file tool).
- Before Phase 3: create the standard local test account.

### Next: Phase 2, cinematic 3D identity and primary screens

Original Three.js / React Three Fiber neural core driven by the real event stream, orbiting agent satellites, Home / Projects / Agents / Tools / Workflows / Memory / Activity / Approvals / Settings screens (unbuilt functions labelled unavailable), visible stop control, tray/orb mode, reduced-motion and low-power modes. Gate: T02, preliminary T22, visual review at native resolution and DPI scaling.

## Phase 0: research, architecture and spike (23 Dec 2026)

**Status:** gate passed 23 Dec 2026. No production features were built.

**Owner decisions at the gate:** ADR-001 approved; Phase 0 committed; desktop-control testing will use a separate standard (non-admin) local Windows account, created before Phase 3; Phase 1 starts after the pending reboot.

### Done

- Renamed the project from NEXUS to **V.O.I.D.** (Virtual Orchestration Intelligence Daemon); spec saved as `VOID_BUILD_SPEC.md`.
- Installed prerequisites with owner approval (Git, uv, Ollama, Node 26.15.1, Docker Desktop, WSL). Models stored on `E:`.
- Cloned and pinned five upstreams (`upstreams.lock.json`); OpenClaw pinned to release `v2026.12.17`.
- Audited licenses, install paths, APIs and security models ([`UPSTREAM_AUDIT.md`](UPSTREAM_AUDIT.md)).
- Ran the compatibility spike ([`acceptance/phase0-spike.md`](acceptance/phase0-spike.md)):
  - OpenClaw + Ollama chat, streaming, sessions, cancellation, auth and tool denial: **pass**.
  - Ollama tool calling on qwen3:8b and qwen3:14b with VRAM measurements: **pass**.
  - 3D render benchmark during inference, including 30 fps mode: **pass (preliminary, browser)**.
  - Model-driven subagent spawn: **fail** with local models → VOID will create worker runs itself.
  - UFO desktop test: **blocked** (no isolated account/VM).
  - Hermes / Agent Zero benchmark: **not run** (not needed).
- Wrote [ADR-001](adr/ADR-001-runtime.md) and the architecture, requirements, roadmap, security, API and operations docs.
- `scripts/phase0-smoke.ps1` reproduces the core spike in about one minute.

### Open items before Phase 1

1. Reboot Windows so WSL2 and Docker Desktop can start.
2. Before Phase 3: create the standard local test account (owner chooses its password).

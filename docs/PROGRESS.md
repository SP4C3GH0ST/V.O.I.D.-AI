# Progress log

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

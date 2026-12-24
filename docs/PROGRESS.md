# Progress log

## Phase 3: voice, vision and safe PC control (24 Dec 2026)

**Status:** implemented; gate evidence ready 24 Dec 2026, owner approved 24 Dec 2026; committed and pushed. Evidence: [`acceptance/phase3.md`](acceptance/phase3.md).

### Done

- Approvals foundation: every write action is previewed, hash-bound (SHA-256 over `tool@version + canonical args`), owner-approved, single-use, 5-minute TTL; changed arguments invalidate the approval (T17); revoke and expiry supported. The model can never approve its own proposals.
- Fixed tool registry (no shell anywhere): `windows.list_windows` (R0), `web.read_public_page` (R0; HTTPS-only, SSRF-guarded, page text returned strictly as data per T14), `windows.open_notepad` (R1), `files.write_spreadsheet` (R1), `windows.screenshot` (R2; metadata only — the image is never sent to the model or anywhere else). Writes are confined to the VOID workspace; every run verifies a postcondition (read-back, reopened spreadsheet, observed Notepad window, reopened PNG).
- Voice, local only: Windows SAPI speech output and push-to-talk listening with faster-whisper `tiny.en` on CPU. The transcript fills the composer draft and is never auto-sent. Mute blocks both directions and stops anything in progress; the barge-in button stops speech. Wake-word deliberately not implemented (consent-gated future work). Voice events carry state only; audit records character counts, never text.
- Brain gained approval, listening and speaking states (priority: disconnected > stopped-hold > approval > error > speaking > executing > planning > listening > idle), with pulses for the new event types along the real routes.
- Tools and Approvals screens are live; Settings has a real Voice card (engine, microphone, mute). Fixed set only — no inert pretend controls.
- Gate `scripts\test.ps1 -Ui` all green: ruff, mypy strict, pytest 106 passed / 1 skipped, UI harness 22 passed (T02 16 + T03 6), TypeScript, vitest 35. Live backend suite: 18/19 on first run; the one failure (`test_repeated_prompt_gets_fresh_replies`) is a stochastic-model flake that passed on immediate rerun — `void/runtime/` is untouched by Phase 3.

### Carried forward / known limits

- UFO remains disabled (labelled in capabilities): the separate standard test account could not be created by the agent because the owner account is not an administrator. Owner-run script ready: `scripts\setup-test-account.ps1` (elevated; prompts for the password; stores nothing). Owner decides at the gate: run it now or later.
- Playwright-in-separate-profile browsing deferred: no browser binaries are installed. `web.read_public_page` covers public-page reading inside the SSRF guard.
- Editing or deleting existing user files is deliberately not a tool; the registry only writes inside the VOID workspace.
- DNS re-resolution TOCTOU residual on the web reader: recorded in `SECURITY.md`.

### Next: Phase 4, memory and model routing (after owner approval of Phase 3)

## Phase 2: 3D identity and primary screens (24 Dec 2026)

**Status:** gate passed 24 Dec 2026; owner reviewed the brain tile and approved moving to Phase 3. Evidence: [`acceptance/phase2.md`](acceptance/phase2.md).

### Done

- API: `GET /v1/runs` (active runs), `POST /v1/runs/stop-all` (audited, emits `system.stopped`), `GET /v1/audit` (new `audit:read` grant); contracts regenerated.
- Core state model driven only by the event stream, with status priority, short STOPPED/ERROR holds, DISCONNECTED override and run reseeding after reconnect.
- Original React Three Fiber neural core: particles, node network, shell, one satellite per active run; state-specific animation; 30/60 fps cap, pause when hidden, reduced motion, low-power mode during runs, adaptive quality, frame statistics logged.
- Screens: Home, Agents (active runs), Activity (events and audit), Settings (appearance, models, diagnostics); Projects, Tools, Workflows, Memory, Approvals labelled with their phase.
- Global Stop (button, Ctrl+Shift+S, tray), tray icon, opt-in ambient orb window.
- Playwright Electron harness (`scripts\test.ps1 -Ui`): T02, screenshots at 1080p, 150% and native resolution, axe checks. Opt-in live T22 measurement.
- Gate: T02 pass; T22 preliminary pass; visual review screenshots recorded.
- After review: repeated and canned replies fixed (reasoning by default, per-turn prompt), independent scrolling per chat, full history for long chats, redesigned chat with titles, search, pin, rename, delete, modes and formatted replies. Measurements in the acceptance document.
- After review: the abstract core is replaced by an interactive brain in a top-right tile, with real parts as regions and event-driven pulses along the routes between them.

### Carried forward

- Approval, listening and speaking core states: done in Phase 3. Worker-team satellites: Phase 5.
- Harness-created test conversations in the owner's database can be deleted from the chat list.
- Deleting a chat leaves OpenClaw's local session file: Phase 4.
- Standard local test account for UFO evaluation: `scripts\setup-test-account.ps1` ready for the owner to run elevated (Phase 3 gate decision).

### Next: Phase 3, voice, vision and safe PC control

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

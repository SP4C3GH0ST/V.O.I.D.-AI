# ADR-001: Primary agent runtime and integration boundary

- **Status:** Accepted by owner, 2026-12-23 (Phase 0 gate)
- **Date:** 2026-12-23
- **Evidence:** [`docs/acceptance/phase0-spike.md`](../acceptance/phase0-spike.md), [`docs/UPSTREAM_AUDIT.md`](../UPSTREAM_AUDIT.md)

## Context

VOID needs one conversation/agent runtime under a VOID-owned backend that holds project state, policy and approvals. Candidates were OpenClaw (spec default), Hermes Agent and Agent Zero. The spec forbids running competing supervisors.

## Decision

1. **OpenClaw 2026.12.17 is the primary runtime**, pinned by exact npm version and supervised by VOID as a child process with an isolated state directory and config.
2. **Phase 1 adapter uses the OpenAI-compatible HTTP endpoint** (`/v1/chat/completions`) on loopback. It was verified for chat, SSE streaming, per-conversation sessions, client-disconnect cancellation and auth rejection. The **Gateway WebSocket protocol** is the target for Phase 5/6 (explicit run IDs, `sessions.abort`, tool events), once VOID implements Ed25519 device signing and pairing; it is behind the same `AgentRuntime` interface.
3. **VOID, not the model, creates worker runs.** Local models chose the wrong delegation tool in the spike (qwen3:14b called `sessions_yield` instead of `sessions_spawn`; qwen3:8b returned empty turns). VOID's orchestrator will start bounded worker runs deterministically as separate sessions with their own policy. Model-driven `sessions_spawn` stays denied.
4. **Locked-down tool policy by default:** `tools.profile: "minimal"`, deny `group:runtime`, `group:fs`, `group:ui`, `group:automation`, `group:nodes`, `browser`, `sessions_send`; `exec.security: "deny"`; `elevated.enabled: false`; `browser.enabled: false`; `gateway.terminal.enabled: false`; mDNS off. Phase 1 adds `plugins.allow` to load only the Ollama provider.
5. **Default local model `ollama/qwen3:8b` at 32K context.** `qwen3:14b` is available on demand but must run with reduced context or with the 3D renderer in low-power mode, because at 32K it leaves about 700 MiB of VRAM.
6. **Hermes Agent and Agent Zero are not run.** OpenClaw met the spike contract, so the comparison benchmark in spec §2.2 item 6 was not needed. Their skill-review and delegation patterns are reference material only.

## Consequences

- The gateway token is equivalent to owner access. It is generated per install, stored in Windows Credential Manager (Phase 1), passed only to the OpenClaw child process and the VOID backend, and never sent to the renderer, phone, tools or prompts.
- HTTP gives no explicit cancel acknowledgement; VOID must treat a disconnect as "cancel requested" and confirm from run status. Phase 1 records this as a known limit.
- About 3,750 tokens of OpenClaw system prompt per turn reduce usable local context. VOID must budget for it.
- If a future OpenClaw release changes these contracts, the pinned version is upgraded only after re-running `scripts/phase0-smoke.ps1`.

## Alternatives considered

- **Hermes Agent as primary:** native Windows and a rich HTTP API with approvals, but requires Node 26 and Python 3.14, writes learned skills without review by default, and was not needed given OpenClaw's results.
- **Agent Zero:** Docker-first with root code execution and weak API auth; unsuitable as a host-adjacent primary.
- **Direct Ollama without an agent runtime:** simplest and fully verified, and remains the fallback adapter if OpenClaw regresses.

# Roadmap

Phases follow [`VOID_BUILD_SPEC.md`](../VOID_BUILD_SPEC.md) §9. Each phase ends at a gate that needs owner approval and evidence in `docs/acceptance/`.

| Phase | Scope | Gate tests | Status |
|---|---|---|---|
| 0 | Upstream audit, compatibility spike, ADRs | Smoke demo | **Done; gate passed 2026-12-23** |
| 1 | Monorepo, FastAPI, Postgres, Electron shell, `AgentRuntime` + OpenClaw HTTP adapter, policy broker skeleton, scripts | T01, T05 basic, T12, T25 | **Done; gate passed 2026-12-24** |
| 2 | 3D neural core, primary screens, ambient orb | T02, T22 preliminary | **Done; gate passed 2026-12-24** |
| 3 | Voice, Windows bridge, Playwright, approvals | T03–T05, T11, T14, T17 | **Done; gate passed 2026-12-24** (reopened and completed with chat/voice tools, live web search, hands-free voice, and animated brain icon) |
| 4 | Memory (pgvector) and model routing | T12–T14, T18, T24 basic | |
| 5 | Agent factory (VOID-driven worker runs) | T06, T07, T11, T18 | |
| 6 | Durable projects, LangGraph, scheduler, effect ledger | T08–T10, T19, T21, T24 | |
| 7 | Tool factory, sandbox, evaluator | T11, T15–T18 | |
| 8 | Mobile PWA, installer, hardening | T20, T22–T25 | |
| 9 | Optional original avatar | — | |

## Phase 1 entry conditions

- Reboot completed so WSL2 and Docker Desktop are usable (Postgres runs in Docker on loopback).
- ADR-001 approved (done).
- Standard local Windows test account: setup script ready (`scripts\setup-test-account.ps1`, owner-run elevated because the dev account is not an administrator). UFO stays disabled until the account exists.

## Phase 1 adapter notes carried from the spike

- Readiness: poll `session_status` via `/tools/invoke` for 200; `/v1/models` answers before the runtime is ready.
- Treat HTTP disconnect as "cancel requested"; confirm from session status.
- Add `plugins.allow` to load only the Ollama provider plugin.
- Budget ~3,750 prompt tokens of OpenClaw overhead per turn.

# Phase 1 acceptance: runnable foundation

**Date:** 24 Dec 2026  
**Machine:** Windows 11 (10.0.26300), RTX 5070 Ti 16 GB, Node 26.15.1, uv-managed Python 3.12, Ollama 0.40.25 with `qwen3:8b`, OpenClaw 2026.12.17 (pinned lockfile), Postgres 17 + pgvector 0.8.1 in Docker on loopback.

## Commands and results

| Command | Result |
|---|---|
| `scripts\test.ps1 -Live` | ruff, ruff format, mypy strict: pass. pytest unit + integration: **79 passed, 1 skipped** (the skip is `test_rejects_symlink_escape`: creating symlinks needs Developer Mode or admin on Windows; junction escapes are tested without it). Live gateway: **15 passed**. TypeScript typecheck: pass. vitest: **5 passed** |
| `scripts\doctor.ps1` | All checks pass |
| `uv run python scripts\api_smoke.py` | Real end-to-end turn through API → OpenClaw → qwen3:8b: reply "VOID ONLINE" in about 3 s |
| `scripts\dev.ps1` | Postgres, API, gateway and desktop start; owner chatted with qwen3:8b through the window; closing the window shut the API down gracefully and the gateway exited |
| Hard kill of the API process | Gateway tree ended by the kill-on-close job; no orphaned `node` processes |
| Contract regeneration | `npm run contracts` reproduces `openapi.json` and `src/api.ts` byte for byte |

## Gate tests

| Test | Requirement (spec §10) | Evidence | Status |
|---|---|---|---|
| T01 | Local text chat, disconnect and reconnect: real tokens, correct conversation restored, no duplicates | `test_t01_chat_reconnect_without_duplicates` (WebSocket drops mid-run, reconnects with `since`, every `seq` seen once, folded text matches); `test_chat_streams`, `test_session_continuity` (live, real tokens and per-conversation sessions); manual chat in the desktop window | **Pass** |
| T05 (basic) | Path policy: traversal, UNC, junction escape, protected forms denied | `test_paths.py`: 23 forbidden forms (traversal, UNC, `\\?\`, device names, ADS, drive-relative, trailing dot/space), junction escape, junction root (symlink escape skipped without Developer Mode) | **Pass (resolver only)**. No file-writing tool exists yet; artifact creation is tested when tools arrive in Phase 3 |
| T12 (Phase 1 part) | Local-only: no cloud network | Settings reject non-`ollama/*` models and non-loopback Ollama URLs; API returns 422 and audits a non-local model request; gateway config has only the Ollama provider and plugin; update check and catalog refresh off; live test finds no outbound requests in the gateway log | **Pass**. Blocked-provider decision prompt and cost cap need cloud providers (Phase 4 model routing): **NOT RUN** |
| T25 | Upstream unavailable: degraded, retries within limit, no escalation, no fabricated output | `test_openclaw_adapter.py`: retry on 503 then success; give up after limit with no output; connection refused → unavailable; partial stream fails the run instead of completing it; 401 not retried and token not leaked; model outside allowlist rejected before any request; health degraded while gateway starts. API marks the runtime degraded and emits `system.degraded` if the gateway fails to start | **Pass** |

## Other Phase 1 requirements

| Requirement | Evidence |
|---|---|
| Authenticated loopback API | Token tests, Host header test, loopback listener test |
| Default-deny broker before any tool | `test_policy.py`; effects denied even for the owner |
| Audit | Denials, non-local model requests, shutdown audited; no message text in audit (`test_message_text_not_in_audit`) |
| Fixture runtime clearly shown | `test_health_and_capabilities_label_fixture`; desktop banner "FIXTURE MODE" verified visually with `dev.ps1 -Fixture` |
| No fake health | Health checks the database and the runtime on every request; capabilities list unavailable features with the phase that adds them |
| Cancellation | `test_cancel_mid_run`; Stop button in the desktop |
| Stable sessions | Session key per conversation; live continuity test (code word remembered in one conversation, unknown in another) |
| Least-privilege model | OpenClaw tool calling off, host tools denied (live: `exec`, `write`, `read`, `browser`, `sessions_spawn`, `sessions_send`, `subagents`, `apply_patch`, `gateway` unavailable) |
| Honest self-description | VOID-owned persona files; live `test_persona_is_void_and_honest` (answers to its name, says NO to image generation) |
| Isolated renderer, typed IPC | Sandboxed, context-isolated renderer with CSP `connect-src 'none'`; bundled preload exposes a typed bridge; main validates inputs and checks the IPC sender |
| No reliance on Cursor after launch | `dev.ps1` runs from any PowerShell window; desktop logs go to `%LOCALAPPDATA%\VOID\logs` |
| CI | `.github/workflows/ci.yml`: Windows job (lint, types, unit tests, contract drift, desktop typecheck/tests/build) and Ubuntu job (integration tests against a pgvector service). No secrets or hardware needed |

## Issues found and fixed during Phase 1

- OpenClaw seeded its stock persona and a bootstrap script telling the model to ask for a name and generate an avatar; the model then claimed it was generating images. Fixed by VOID-owned persona files and `agents.defaults.skipBootstrap`.
- The gateway's minimal environment lacked `SystemDrive`, so Windows created a literal `%SystemDrive%` folder in the workspace. Fixed by passing `SYSTEMDRIVE`, `PROGRAMDATA` and `ALLUSERSPROFILE`.
- Denying `group:sessions` also removed `session_status`, so readiness never succeeded. Individual session tools are denied instead.
- OpenClaw re-enabled `skill-workshop` on startup without a migration marker; the marker is now in the generated config.
- A React effect returned the Promise from Electron 45's `scrollIntoView`, crashing the renderer. Fixed.

## Known limits

- Cancellation closes the HTTP stream; explicit abort through OpenClaw's WebSocket protocol needs device signing (later phase).
- Conversation text is stored in the local event log; user-facing deletion arrives with memory controls (Phase 4).
- The desktop UI is functional, not the Phase 2 cinematic design.

# Phase 0 compatibility spike: evidence

- **Date:** 2026-12-23 (IST evening)
- **Machine:** Windows 11 build 26300, Intel Core i7-14700F, 31.8 GB RAM, NVIDIA GeForce RTX 5070 Ti 16,303 MiB (driver 617.42)
- **Software:** Node 26.15.1, npm 11.21.3, Python 3.12.16 (uv-managed, spike only), uv 0.14.0, Git 2.56.1, Ollama 0.40.25, OpenClaw 2026.12.17, Docker 29.10.2 (engine not yet started; reboot pending), WSL 3.0.5
- **Data:** synthetic prompts only. No personal files, accounts or external effects.

Raw results are in [`spikes/results/`](../../spikes/results/). Reproduce with [`scripts/phase0-smoke.ps1`](../../scripts/phase0-smoke.ps1).

## Results against spec §2.2

| # | Item | Status | Evidence |
|---|---|---|---|
| 1 | OpenClaw + local Ollama: text, streaming, session continuity, cancellation | **PASS** (HTTP) / **NOT RUN** (WebSocket) | `openclaw_http.json`; gateway log |
| 2 | Spawn read-only worker, completion and cancellation | **FAIL** (model-driven spawn) / **PASS** (VOID-driven isolated runs) | trajectory export; `openclaw_http.json` |
| 3 | UFO harmless task in isolated desktop | **BLOCKED** | No isolated Windows account or VM exists yet |
| 4 | Ollama tool calling, VRAM, timeout/error | **PASS** | `ollama_qwen3_8b.json`, `ollama_qwen3_14b.json` |
| 5 | 3D scene benchmark during inference; 30 fps mode | **PASS** (browser, preliminary) | `render_bench.json` |
| 6 | Hermes / Agent Zero comparison | **NOT RUN** (not needed) | ADR-001 |
| 7 | Audit, ADR, lock file, smoke demo | **PASS** | this folder; `scripts/phase0-smoke.ps1` |

## 1. OpenClaw gateway

Gateway started from `spikes/openclaw-profile/openclaw.json5` (JSON5, OpenClaw's config format) with an isolated state dir and a random 256-bit token. Listener confirmed on `127.0.0.1:18789` only.

| Check | Result |
|---|---|
| Request without token | 401 |
| `/tools/invoke` for `exec`, `write`, `browser`, `computer`, `apply_patch` | 404 `not_found` ("Tool not available") each; no file created |
| Startup readiness | The HTTP listener opens about 1 s before the model-runtime sidecars. In that window chat returns 503 and `/tools/invoke` returns 400. `GET /v1/models` answers 200 too early. Reliable readiness signal: `session_status` via `/tools/invoke` returns 200. |
| Basic chat (`openclaw/main` → `ollama/qwen3:8b`) | Correct reply in 4.2 s; 3,757 prompt tokens (system prompt overhead) |
| SSE streaming | 21 content deltas; first delta 0.67 s |
| Session continuity via `user` | Same `user` recalled a code word; a different `user` did not |
| Client disconnect mid-stream | Gateway logged `ClientDisconnectError` and `model fallback chain stopped: reason=caller_signal_aborted ... abortCause=interrupt` |

The WebSocket protocol was not exercised because it requires Ed25519 device signing and pairing; deferred to the Phase 5/6 adapter (ADR-001).

## 2. Subagent spawn

With `sessions_spawn`, `sessions_yield`, `subagents` temporarily allowed (limits: depth 1, 2 children, 300 s):

- `qwen3:8b`: three attempts ended in "incomplete turn": empty response, `tools=0`.
- `qwen3:14b`: called `sessions_yield` with the task text instead of `sessions_spawn`; the gateway answered `nothing_pending`, and the model then claimed the subagent failed. No child session was created (`openclaw sessions --json`).

Conclusion: OpenClaw's spawn machinery was not reached; local models cannot be relied on to drive delegation. VOID will create worker runs itself as isolated sessions (verified isolation and cancellation above). The extra tools were removed from the profile afterward.

## 3. UFO

Not run. The spec requires an isolated Windows test account or VM; neither exists. UFO's safety model is also unsuitable for the live desktop (see `UPSTREAM_AUDIT.md`). Unblock by creating a standard local test user (or enabling Windows Sandbox / Hyper-V) and pulling a vision-capable Ollama model.

## 4. Ollama, 32K context

| Metric | qwen3:8b | qwen3:14b |
|---|---|---|
| VRAM loaded (Ollama `size_vram`) | 9.29 GiB | 13.39 GiB |
| Peak GPU memory used during tests | 12,665 MiB | 15,573 MiB of 16,303 |
| Load time (warm disk) | 2.6 s | 3.6 s |
| Single tool call | PASS, 1.3 s | PASS, 3.5 s |
| Tool call → result → answer | PASS, 2.9 s | PASS, 7.0 s |
| No tool when none needed | PASS | PASS |
| Streaming generation | 131.9 tok/s | 48.2 tok/s |
| Client timeout raised | PASS | PASS |
| Unknown model | HTTP 404 | HTTP 404 |

Model files live on `E:\ollama-models` (`OLLAMA_MODELS`, user scope).

## 5. Render benchmark

Original procedural core (60,000 shader particles plus wireframe icosahedron), Three.js 0.188.0, separate Edge window with background throttling disabled, ANGLE Direct3D 11 on the RTX 5070 Ti, 15 s per window.

| Mode | GPU util (mean) | Frames/s | p99 frame | Worst frame | Frames > 33 ms |
|---|---|---|---|---|---|
| Uncapped, idle | 15% | 239.3 | 4.4 ms | 16.6 ms | 0 |
| Uncapped, qwen3:8b generating | 96% | 231.6 | 8.4 ms | 12.5 ms | 0 |
| 30 fps cap, idle | 78%* | 29.7 | 33.5 ms | 33.5 ms | at cap boundary |
| 30 fps cap, generating | 95% | 29.7 | 33.5 ms | 33.5 ms | at cap boundary |

\* Inference from the previous window was still finishing.

Preliminary: measured in Edge, not the Electron shell; inference throughput while rendering was not measured. Repeat in Phase 2 (T22). An earlier attempt inside Cursor's embedded browser was discarded because the hidden tab was throttled.

## Environment changes made during Phase 0

Installed via winget with owner approval: Git, uv, Ollama, Node.js LTS 26.15.1 (upgraded from 24.14.1), Docker Desktop. WSL installed (elevated). `OLLAMA_MODELS=E:\ollama-models` set for the user; the first 8B download was moved there from `C:`. Reboot still required for WSL/Docker.

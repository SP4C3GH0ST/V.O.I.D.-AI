# Upstream audit (Phase 0)

Reviewed 23 December 2026 against the commits pinned in [`upstreams.lock.json`](../upstreams.lock.json). Checkouts live in `references/` (git-ignored). Each statement cites the file in the pinned checkout it was taken from. "Not found" means the pinned source did not document it; it is not a claim that the feature is absent.

## Summary

| Upstream | License | Windows | Decision | Phase 0 status |
|---|---|---|---|---|
| OpenClaw 2026.12.17 | MIT | Native, no WSL required | Primary agent runtime behind a VOID adapter | Pass with limits (see below) |
| Microsoft UFO | MIT | Native only | Optional executor, disabled | Blocked: needs an isolated desktop |
| Hermes Agent | MIT (plus Apache-2.0 plugin) | Native | Reference only | Audited, not run |
| Agent Zero | MIT | Docker-first | Reference only | Audited, not run |
| Project AIRI | MIT code; non-MIT assets | Electron | Reference only | Audited, not run |

## OpenClaw

**Pinned:** npm `openclaw@2026.12.17`, tag `v2026.12.17`, commit `db01929`. Installed project-locally under `spikes/openclaw-runtime` (no global install). Requires Node `>=24.16.0 <25 || >=26.1.0` (`package.json` engines); docs recommend 26.15.1+ because earlier Node 26 builds carry CVE-2026-143945 (`docs/install/node.md`, `SECURITY.md`). This machine now runs Node 26.15.1.

**Install and profile isolation:** native Windows is supported without WSL (`docs/platforms/windows.md`). Config is JSON5, hot-reloaded. Isolation uses `OPENCLAW_STATE_DIR` and `OPENCLAW_CONFIG_PATH` (`docs/help/environment.md`). Embedding presets `OPENCLAW_NO_RESPAWN`, `OPENCLAW_DISABLE_BONJOUR`, `OPENCLAW_SKIP_CHANNELS`, `OPENCLAW_EXEC_SHELL_SNAPSHOT=0` are documented for host apps (`docs/gateway/embedding.md`); exit code 78 means invalid config.

**Network and auth:** defaults are `gateway.bind: "loopback"`, port 18789, token auth (`docs/gateway/config-gateway.md`). Any holder of the gateway token is a full owner/operator on HTTP endpoints, including `operator.admin` (`docs/gateway/openai-http-api.md`, `SECURITY.md`). The token must never leave the VOID backend.

**Integration surfaces:**

- *OpenAI-compatible HTTP* (`POST /v1/chat/completions`, off by default, `gateway.http.endpoints.chatCompletions.enabled`). Bearer token. Session continuity through the `user` field or `x-openclaw-session-key`. SSE streaming. Client disconnect cancels the run. **Verified in the spike.**
- *Gateway WebSocket protocol v4* (`docs/gateway/protocol/*`): `connect` handshake with Ed25519 device signature and device pairing approval, then `chat.send`, `agent`, `agent.wait`, `sessions.create`, `sessions.abort`, `chat.abort`, `sessions.list`, `chat.history`, with `chat`/`agent` streaming events. Richer than HTTP (explicit abort, run IDs, tool events). **Not exercised in Phase 0**; requires implementing device signing (`packages/gateway-client/src/device-auth.ts`).
- *`POST /tools/invoke`* is always on and has no approval prompt; host-effect tools are blocked by default over HTTP (`docs/gateway/tools-invoke-http-api.md`). **Verified that exec, write, browser and computer return 404 under the spike policy.**

**Tool policy:** `tools.profile`, `tools.allow`/`deny` (deny wins), groups such as `group:runtime` and `group:fs`, `tools.exec.security`, `tools.elevated.enabled`, per-agent overrides under `agents.entries.<id>.tools` (`docs/gateway/config-tools/tool-policy.md`). Denying `write` does not deny `apply_patch`; deny the whole `group:fs`. Sandbox backends are Docker/Podman/SSH; there is no Windows-native sandbox guidance (not found).

**Plugins:** a default run loads 17 bundled plugins, including `browser`, `cua-computer`, `file-transfer`, `github` and cloud providers (gateway startup log). Their tools were unreachable under the spike's deny list, but VOID should also pin `plugins.allow` to the minimum set.

**Subagents:** `sessions_spawn` returns immediately with a child session key; limits are `agents.defaults.subagents.{maxSpawnDepth,maxChildrenPerAgent,maxConcurrent,runTimeoutSeconds}`; abort cascades to hidden children (`docs/tools/subagents/*`). Persistent agents are separate (`agents.entries.<id>`, own workspace and session store; `docs/concepts/multi-agent.md`).

**Known costs:** every turn carries about 3,750 tokens of OpenClaw system prompt (measured), which is significant against a 32K local context.

## Microsoft UFO

**Pinned:** commit `eae3c0a`. Python 3.10+ (docs), pywinauto, uiautomation, pyautogui, pywin32, plus heavy optional packages (faiss, sentence-transformers, langchain).

**Invocation:** `python -m ufo -t <task> -r "<request>"` (`ufo/ufo.py`), or a server (`python -m ufo.server.app`, loopback, `X-API-Key`) with `POST /api/dispatch` (`ufo/server/services/api.py`). Supports `API_TYPE: "ollama"` (`ufo/llm/ollama.py`); designed for vision models and needs at least 20K context (`documents/docs/configuration/models/ollama.md`).

**Safety gaps relevant to VOID:**

- `SAFE_GUARD` only fires when the model itself labels an action `CONFIRM`, and it asks on the console (`ufo/agents/processors/strategies/app_agent_processing_strategy.py`, `ufo/module/interactor.py`). `DISCLAIMER.md` states it is not a sandbox or classifier.
- No app/process allowlist for the host agent; `select_application_window` can focus any window (`ufo/client/mcp/local_servers/ui_mcp_server.py`).
- No per-tool allowlist and no dry-run mode (not found). The only hard limit is a hard-coded CLI launch list (`cli_mcp_server.py`).
- It acts on the live desktop; the FAQ recommends a separate machine or VM (`documents/docs/faq.md`).
- Screenshots and UI trees are logged to `logs/<task>/`; the template evaluation agent and OmniParser endpoint can send data off-machine if left configured.

**Decision:** keep `ENABLE_UFO=false`. Build VOID's own narrow typed Windows bridge first. Re-evaluate UFO only inside a dedicated Windows test account or VM, as a whole-task privileged effect requiring approval.

## Hermes Agent

Native Windows supported; Python `>=3.11,<3.15`, Node 26 (`pyproject.toml`, `.nvmrc`). Exposes an OpenAI-compatible HTTP server with run events, approval and steer endpoints on `localhost:8642` (`gateway/platforms/api_server.py`). Skill learning writes `SKILL.md` folders from a background review fork (`agent/background_review.py`, `tools/skill_manager_tool.py`); optional `write_approval` staging exists but generic file-write tools bypass it (`approval/write_approval.py`). Shell approval modes `smart`/`manual`/`off` (`approval/`). **Use as a pattern source** for VOID's procedure-candidate review flow. Not adopted as a second supervisor.

## Agent Zero

Docker-first; native runs are a developer setup that still needs a Dockerized execution environment (`docs/setup/dev-setup.md`). Code execution runs as root in the container (`plugins/_code_execution/default_config.yaml`). External API uses one shared key compared with plain `!=` (`helpers/api.py`); web login optional (`helpers/login.py`). Its own ledger records two fixed High findings (`security-review/LEDGER.md`). **Reference only** for subordinate delegation (`tools/call_subordinate.py`) and lifecycle hooks (`helpers/extension.py`).

## Project AIRI

Vue 3 + Electron (`apps/stage-tamagotchi`). VRM via `@pixiv/three-vrm` (`packages/stage-ui-three`), Live2D via Cubism SDK core downloaded at build time, lip-sync from vowel weights (`packages/model-driver-lipsync`), transparent click-through window pattern (`apps/stage-tamagotchi/src/main/windows/shared/window.ts`). **Licensing caveat:** default Hiyori Live2D models, VRoid sample avatars and the Cubism core are downloaded from third-party hosts with no license notes in the repo; Spine runtime is under the Spine Runtimes License (`packages/stage-ui-spine/LICENSE.md`). VOID must not ship any of these. Patterns only; VOID's renderer is React Three Fiber.

## Asset and model licensing to verify before release

- Qwen3 model weights: confirm the license of the exact Ollama library build before distribution (Phase 8 SBOM).
- Any TTS voice (Kokoro, Piper) and ASR model weights: separate licenses from code.
- No third-party avatar assets; Phase 2 core is procedural and original.

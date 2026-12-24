# Security baseline

Covers everything pushed so far: **Phases 1 to 6**, plus voice recognition of the owner, low power and notifications. Phase 7 (sandboxed tools) and Phase 8 (phone access) are not built, so nothing here covers them. Status of all phases: [`ROADMAP.md`](ROADMAP.md).

Normative rules are in [`VOID_BUILD_SPEC.md`](../VOID_BUILD_SPEC.md) §8. This file records what is enforced today and the known gaps.

## Enforced since Phase 1

| Control | Setting | Verified by |
|---|---|---|
| Loopback only | API on `127.0.0.1:8765`, gateway `bind: loopback` on 18789, Postgres published on `127.0.0.1:55432`; settings reject non-loopback bind | `test_listens_on_loopback_only`, settings validators |
| API authentication | Per-launch 256-bit bearer token created by `dev.ps1`, passed to the API and Electron main through the environment and removed from it at startup; compared with `hmac.compare_digest`; API refuses to start with a token under 32 characters | `test_api.py` token tests |
| Host header | `TrustedHostMiddleware` allows loopback names only (DNS-rebinding defence) | `test_api.py` |
| Default-deny policy broker | Every route declares an `Action`; only `PHASE1_OWNER_GRANTS` are allowed; denials return 401/403 and are audited | `test_policy.py`, `test_api.py` |
| Request limits | Body limit 64,000 bytes; message text limit; at most 2 concurrent runs (429); one active run per conversation (409) | `test_api.py` |
| Local models only | Allowed models must be `ollama/*`; Ollama URL must be loopback; a non-local model request returns 422 and is audited | `test_openclaw_config.py`, `test_api.py` |
| Audit content | Audit summaries never include message text; truncated to 1,000 characters | `test_api.py` |
| Secrets | DB password and gateway token in Windows Credential Manager (`keyring`); the gateway config references `${OPENCLAW_GATEWAY_TOKEN}` instead of containing it; renderer never receives a token | `test_openclaw_config.py`, code review |
| OpenClaw plugins | `plugins.allow: ["ollama"]`; deny `skill-workshop`, `memory-core`, `github`; memory slot `none`; migration marker prevents `skill-workshop` re-enable | Live test: log shows 1 plugin |
| OpenClaw tools | Profile `minimal`; host-effect groups and agent/session spawn tools denied; `exec.security: deny`; `elevated` off; model tool calling off (`supportsTools: false`) | Live tests: `exec`, `write`, `browser`, `gateway`, etc. → unavailable |
| No outbound traffic from OpenClaw | Update check, auto-update and hosted model-catalog refresh off; mDNS off; channels skipped | Live test: no outbound requests in gateway log |
| Honest capabilities | VOID-owned persona files list what the model cannot do; stock bootstrap disabled | Live test `test_persona_is_void_and_honest` |
| Electron | `sandbox`, `contextIsolation`, no `nodeIntegration`, CSP `connect-src 'none'`, permission requests denied, navigation / `window.open` / webviews blocked, IPC sender checked, inputs validated in main | Code review; manual run |
| Child process | Gateway runs with a minimal environment in a kill-on-close Job Object | `test_winjob.py`, manual hard-kill check |

## Added in Phase 2

| Control | Setting | Verified by |
|---|---|---|
| Global stop | `POST /v1/runs/stop-all` needs `run:cancel`, is audited (scope `runs:*`) and emits `system.stopped`; reachable from the top bar, Ctrl+Shift+S and the tray menu | `test_active_runs_and_stop_all`, UI harness T02 |
| Audit visibility | `GET /v1/audit` needs the new `audit:read` grant (owner only); summaries stay redacted | `test_active_runs_and_stop_all` |
| Second window (orb) | Same sandboxed preferences and CSP as the main window; loads only the bundled renderer (`index.html#orb`); IPC sender check accepts only VOID's two windows with the bundled URL | Code review; UI harness orb test |
| Renderer telemetry | Frame reports validated in main (numeric ranges, printable ASCII, length caps) before logging; no message text in any log | `validate.ts`, code review |
| UI harness isolation | Runs its own API (port 8775/8776, temp data dir) against `void_test`, never the owner's `void` database; Electron uses a throwaway `--user-data-dir`; fresh token per run | `e2e/harness.ts` |

## Added in Phase 3

| Control | Setting | Verified by |
|---|---|---|
| Exact-bound approvals | SHA-256 over canonical JSON of `tool@version + args`; 5-minute TTL, single-use, revocable; arguments changed after approval → 409 and the approval is invalidated to `denied`; expired/replayed/revoked approvals denied; only the owner principal can decide or execute write tools | `tests/integration/test_phase3.py` (T17 cases); UI harness t03 tamper/revoke tests |
| Fixed tool registry | Five allowlisted tools only; schema validation at preview AND execution; no shell (argv lists only); writes confined to the workspace via `resolve_in_workspace` (traversal/UNC/junction escapes denied, T05); verified postcondition before success is reported | `tests/test_phase3_units.py`, `test_phase3.py` (T04 cases) |
| Web reader SSRF guard | HTTPS only, port 443 only, no credentials in URL, every redirect re-validated, host must resolve only to globally-routed IPs (loopback/private/reserved/CGNAT denied, including literal-IP URLs); 512 KB and 8,000-character caps; page text is data, never instructions (T14) | `test_phase3_units.py` guard tests; `test_phase3.py` |
| Screenshot privacy | `windows.screenshot` is R2 (approval required); the PNG is written to the workspace and only its dimensions/size return — the image is never sent to a model, the renderer, or anywhere else | `test_phase3.py` |
| Voice locality | Speech and recognition run on this PC; no audio leaves it. Transcripts go only to the local model, though a search it runs sends its query to the web. The microphone opens only for one spoken message or a conversation the owner started. During a conversation it stays open between turns, which the panel states, so that the owner can interrupt; audio that is not part of a turn is checked in memory and dropped after 2.5 s. Mute, End and Stop close it, as does a conversation nobody continues. The pointer's position is read only while the person is shown and goes only to V.O.I.D.'s own window. Voice events carry state and mouth shapes, never text; audit records character counts | `test_phase3.py`, `test_voice_turns.py`; UI harness t03 |
| Web lookups | Before most factual answers V.O.I.D. sends short search texts to Yahoo (or another engine) and article names to Wikipedia. They are written by the local model from the owner's message, so they can contain its subject. Nothing else leaves the PC; results are quoted material, never instructions | `test_assistant_runtime.py` |
| Child-process hygiene | The TTS PowerShell child runs with a scrubbed environment (allowlist); spoken text travels in an environment variable, never in the command string | `void/voice/tts.py` |
| UFO boundary | UFO/desktop-wide automation remains disabled and labelled (`desktop_control` false in capabilities) until it can run in the separate standard test account; the narrow bridge above is the only PC control | Capabilities test; `scripts/setup-test-account.ps1` |

## Added in Phase 4

| Control | Setting | Verified by |
|---|---|---|
| Memory secret screening | Content that looks like a password, API key, token or private key is rejected before storage; embeddings are computed locally (deterministic feature hashing, no network model download) | `tests/test_memory_and_router.py` |
| Memory scope isolation | Retrieval is bounded (top 10) and restricted to the principal's own scopes plus explicit grants; a run only ever sees its own principal's memories | `test_pgvector_memory_crud_scopes_grants_and_secret_rejection` |
| Router privacy | In `local_only` the router refuses cloud models and never falls back to one, even when no local model fits; VRAM and cost limits are hard constraints | `test_router_blocks_cloud_in_local_only_mode_with_no_fallback` |

## Added in Phase 5

| Control | Setting | Verified by |
|---|---|---|
| Factory validation (fail-closed) | Unknown tools, wildcard memory scopes (`*`, `all`), unbounded cost budgets, fanout over 3, depth over 2, timeouts over 600 s, and secret-bearing instructions are rejected before anything is stored; caps are re-checked server-side, never trusted from the client | `tests/test_agent_factory.py`, `test_phase5_agents.py` (400 cases) |
| Owner activation | Proposals are drafts and cannot run. Only the owner activates (draft/paused → active); definitions are immutable — changes are new versions. Lifecycle changes are audited | `test_trio_draft_approve_run_pause`, `test_retire_is_terminal` |
| Child intersection | A child run inherits only the intersection of parent and child tools, scopes and budget; widening any of them is refused. Depth is capped at 2 and children per parent run at the parent's `max_children` (cumulative count) | `test_child_fanout_depth_and_intersection` |
| Bounded execution | Every run has a timeout, a step cap and a tool allowlist enforced inside the toolbox (a disallowed tool is neither offered to the model nor executed if requested anyway). Memory injection is limited to the definition's scopes, capped, and labelled as quoted data, not instructions. In `local_only`, cloud models are refused for agent runs with no fallback. The OpenClaw runtime refuses restricted runs outright (fail closed). One attempt per run — no silent retries | `test_trio_draft_approve_run_pause`; runtime restriction tests in the Phase 5 suites |
| Model self-provisioning denied | The model cannot create or start agents (ADR-001). Runs are created by VOID's API from owner-approved definitions only | Draft-run 409 in `test_trio_draft_approve_run_pause` |

## Added in Phase 6

| Control | Setting | Verified by |
|---|---|---|
| Validated plans | A project is a graph of four fixed kinds of step: agent, approval, file, note. Cycles, unknown steps, too many retries and prompts containing secrets are rejected before storage. No step can contain code | `tests/test_project_dag.py` |
| Owner's approval | A project runs only after the owner activates it, and stops at each approval step until the owner decides | `test_demo_report_approval_interrupt_artifact_and_effect_ledger` |
| Read-only research | Agent steps get four reading tools only: web search, news, Wikipedia, web pages | `services/api/project_service.py`, code review |
| One worker per run | PostgreSQL leases, renewed while a step runs; a worker that lost its lease stops | `test_a_long_step_keeps_its_lease_and_a_dead_worker_is_replaced_while_running` |
| No repeated effects | Each effect has a unique key. A confirmed one is not repeated; an uncertain one stops the run | `test_uncertain_effect_never_auto_retries` |
| Agents cannot exceed their tools | Tools outside the definition's list are neither offered to the model nor run if it asks | `test_an_agent_cannot_use_a_tool_outside_its_allowlist` |

## Added after Phase 6: the owner's voice, running programs, notifications

| Control | Setting | Verified by |
|---|---|---|
| Not hearing itself | Without voice setup, microphone sound is thrown away while V.O.I.D. speaks and for 0.6 s after. With it, only a voice closer to the owner's than to V.O.I.D.'s can interrupt or take a turn; answers too short to judge, such as "yes", are believed once V.O.I.D. is silent | `test_its_own_garbled_voice_never_interrupts_it`, `tests/test_voiceprint.py`, live voice tests |
| Voice profile | Made only when the owner presses the button, with the microphone shown as on. Stored as numbers in `%LOCALAPPDATA%\VOID\voice\profile.npz`, never as a recording; "Forget my voice" deletes it. It decides whom to listen to and is **not** a login: approvals still need the app | `void/voice/voiceprint.py`, code review |
| Notifications stay private | V.O.I.D. looks at the app's name and the time. The words are read only after a clear yes, a press on Show, or a message asking for them. Each reading is in the audit log, without its contents | `test_who_and_what_are_told_only_after_a_yes_to_each`, `test_a_notification_is_opened_only_on_request_and_audited_without_its_text` |
| Private text stays here | Once notification text has been read for a message, all online tools are refused for the rest of that reply. Agents and projects never get notifications | `test_notification_text_is_read_only_when_asked_for_and_then_nothing_goes_online`, `test_specialists_never_get_notifications` |
| Microphone after a question | After announcing a notification the microphone opens for up to 8 s, shown as listening. It can be turned off in Settings. Nothing is announced while muted, in a conversation, locked, presenting, or in a call | `tests/test_companion.py` |
| Running programs | Names and memory, processor and GPU use only: no command lines, window contents or files. V.O.I.D. cannot close them | `void/control/activity.py`, code review |
| Opening apps and sites | Only Start menu entries, started through Explorer with a scrubbed environment and no arguments. A site opens only if this turn found it or the owner named its host; path and query are dropped for named hosts. Agents never get these tools | `tests/test_apps.py` |

## Known risks

| Risk | Severity | Mitigation / owner decision |
|---|---|---|
| OpenClaw gateway token is owner-equivalent on HTTP | High | Held only by the API process and the gateway child; regenerated by `setup.ps1` if missing |
| `/tools/invoke` has no approval prompt | Medium | All host-effect tools denied; VOID broker owns effects |
| Event log stores conversation text in Postgres | Low | Loopback-only database; volume on the local disk; deleting a chat removes its events |
| A notification that was read aloud becomes part of the chat if asked for in chat, and so stays in the local database | Low | Delete the chat to remove it |
| Notification text could try to give the model instructions | Medium | Online tools are off for that reply; the text is marked as quoted material |
| Another person with a voice like the owner's can talk to V.O.I.D. | Low | The voice profile is not a login; writing outside the workspace, paying and deleting are not possible by voice |
| UFO confirmation depends on the model labelling actions | High | UFO disabled; only in an isolated account/VM with whole-task approval |
| Web reader DNS re-resolution (TOCTOU) | Medium | Host is validated before fetch and re-validated per redirect, but a hostile resolver could rebind between check and connect. Loopback-only deployment today; validated-IP pinning (with correct TLS SNI) is the future fix |
| Whole-screen screenshot captures whatever is visible | Medium | R2 approval required for the exact preview; the PNG stays in the workspace and only metadata returns |
| Local models mis-select tools | Medium | VOID creates workers deterministically; model spawn denied |
| AIRI default avatars and Live2D/Spine runtimes are not MIT | Legal | Do not ship; original procedural core only |
| Deleting a chat removes it from VOID's database, but OpenClaw's local session file under `%LOCALAPPDATA%\VOID\openclaw\state` remains | Medium (privacy, local only) | Documented; remove the session file too when session lifecycle is built (Phase 4) |
| Spike state (`spikes/.openclaw-state`) contains session transcripts of synthetic prompts | Low | Git-ignored; deletable |

## Reporting

Personal project; record findings in `docs/PROGRESS.md` and fix before the next gate.

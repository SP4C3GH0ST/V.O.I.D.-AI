# Security

What V.O.I.D. may do on a PC, what holds it back, and what is still a risk. The first part is for whoever uses it. The tables after it list every safeguard by phase, with the test that proves it.

- [In short](#in-short)
- [What you decide](#what-you-decide)
- [What leaves the PC](#what-leaves-the-pc)
- [Safeguards by phase](#safeguards-by-phase)
- [H33: what was checked for the public release](#h33--public-release-1-january-2027)
- [H34: updates](#h34--updates-2-january-2027)
- [Checks before each push](#checks-before-each-push)
- [Known risks](#known-risks)
- [Report a problem](#report-a-problem)

## In short

- **It runs on your PC.** Language models, speech recognition, the voice, pictures and videos all work locally. The program answers on `127.0.0.1` only, so no other device can reach it.
- **You allow, it acts.** An app is opened only after you granted it. A write action from the tool list waits for your yes and is bound to exactly what you saw.
- **Private things stay private.** Notifications are read only after a yes, and nothing goes online in a reply that has read one. Passwords and keys are not stored in its memory.
- **It does not pay, sign in to websites, or act on messages.**
- **It is not a sandbox for your own chat.** In your chat it can run commands with your Windows rights, because that is what you use it for. A web page or a picture on the screen can try to trick a model. Read [Known risks](#known-risks) before you leave it alone with something important.

## What you decide

### Which apps it may open

Nothing is allowed at first. **Permissions** lists the apps on your PC; *Grant* allows one, and the same button takes it back. The three rules at the top keep V.O.I.D. from opening apps without a grant, from jumping in front of your work, and from disturbing a full-screen game or a presentation.

![The Permissions page: three rules at the top, and a list of apps with a Grant button beside each](images/permissions.png)

### Each write action

**Approvals** shows what V.O.I.D. wants to do, word for word. An approval is valid for five minutes and for one use. When anything in the action changes after your yes, the yes is void.

![The Approvals page with two waiting actions, each with its text, risk, expiry time, and buttons to approve or deny](images/approvals.png)

### Each download

V.O.I.D. brings no models. Before it fetches one, or the program that paints, it says what it is, how large it is and where it comes from. What arrives is checked before it is used.

![V.O.I.D. asks in the chat: for the first picture it needs a small engine, 24 MB, from GitHub. Two buttons, Yes and No](images/ask-before-download.png)

### What it remembers

**Memory** shows everything it keeps about you: what you asked it to keep and what it learned by itself, which is marked. You can change or forget each entry. *Learn from our conversations* in Settings turns the learning off.

![The Memory page with memories grouped by folder, each with Edit and Forget](images/memory.png)

### Stop

The red **Stop** button, or **Ctrl+Shift+S**, ends every running answer, task and sandboxed tool at once.

## What leaves the PC

| What | When |
|---|---|
| A search text | When you ask for something that needs the web, or V.O.I.D. looks up a fact for an answer |
| The address of a page | When it reads a page for you, or opens one in your browser |
| A download of a model | Only after you pressed *Get it*, typed its name, or said yes in the chat. Models come from Ollama's library, Hugging Face or GitHub |
| The question for the newest version | Once a day, and when you press *Look for updates*. It goes to the page of this project on GitHub and names nothing but "VOID" as the program that asks. The daily question can be switched off under **Settings → Updates** |
| The download of a new version | Only after you chose *Update now* or *When I close V.O.I.D.* |

What you say, your chats, files, pictures, memories and voice profile are not uploaded. V.O.I.D. sends no usage data, and its requests carry neither your name nor an account.

Everything personal is kept in two places: the folder `%LOCALAPPDATA%\VOID`, and the database in Docker (volume `void_void-pgdata`). Neither is part of this repository, and an install starts empty.

---

## Safeguards by phase

The rules behind them: [`VOID_BUILD_SPEC.md`](../VOID_BUILD_SPEC.md) §8. Status and gate results of each phase: [`ROADMAP.md`](ROADMAP.md). H1 to H34 are the updates after Phase 7; [`PROGRESS.md`](PROGRESS.md) describes each.

Phone access (Phase 8) is not started, so nothing here covers access from other devices.

| Phase | Title | On `main` |
|---|---|---|
| 1 | Runnable foundation | Yes |
| 2 | 3D identity and primary screens | Yes |
| 3 | Voice, vision and safe PC control | Yes (+ patches) |
| 4 | Shared memory and model routing | Yes |
| 5 | Dynamic agent factory | Yes |
| 6 | Process factory and durable projects | Yes (+ patches) |
| — | Post–Phase 6 patches (owner voice, low power, notifications, open apps) | Yes |
| 7 | Tool factory and sandbox | Yes |
| — | Updates H1–H5: PC control and general work (28 Dec 2026) | Yes |
| — | Updates H6–H13: model loading, public fetch, personal split, projects, code checks (28 and 29 Dec 2026) | Yes |
| — | Updates H14–H18: conversation, tasks, search in apps, install and privacy (30 Dec 2026) | Yes |
| — | Updates H19–H32: voices, documents, Code, learning, models, pictures and videos (30 and 31 Dec 2026) | Yes |
| 8 | Mobile and production hardening | Not started |

---

## Phase 1 — Runnable foundation

| Control | Setting | Verified by |
|---|---|---|
| Loopback only | API on `127.0.0.1:8765`, gateway `bind: loopback` on 18789, Postgres published on `127.0.0.1:25432` (or the next free port); settings reject non-loopback bind | `test_listens_on_loopback_only`, settings validators |
| API authentication | Per-launch 256-bit bearer token created by `dev.ps1`, passed to the API and Electron main through the environment and removed from it at startup; compared with `hmac.compare_digest`; API refuses to start with a token under 32 characters | `test_api.py` token tests |
| Host header | `TrustedHostMiddleware` allows loopback names only (DNS-rebinding defence) | `test_api.py` |
| Default-deny policy broker | Every route declares an `Action`; only owner grants are allowed; denials return 401/403 and are audited | `test_policy.py`, `test_api.py` |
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

---

## Phase 2 — 3D identity and primary screens

| Control | Setting | Verified by |
|---|---|---|
| Global stop | `POST /v1/runs/stop-all` needs `run:cancel`, is audited (scope `runs:*`) and emits `system.stopped`; reachable from the top bar, Ctrl+Shift+S and the tray menu | `test_active_runs_and_stop_all`, UI harness T02 |
| Audit visibility | `GET /v1/audit` needs `audit:read` (owner only); summaries stay redacted | `test_active_runs_and_stop_all` |
| Second window (orb) | Same sandboxed preferences and CSP as the main window; loads only the bundled renderer (`index.html#orb`); IPC sender check accepts only VOID's two windows with the bundled URL | Code review; UI harness orb test |
| Renderer telemetry | Frame reports validated in main (numeric ranges, printable ASCII, length caps) before logging; no message text in any log | `validate.ts`, code review |
| UI harness isolation | Runs its own API (port 8775/8776, temp data dir) against `void_test`, never the owner's `void` database; Electron uses a throwaway `--user-data-dir`; fresh token per run | `e2e/harness.ts` |

---

## Phase 3 — Voice, vision and safe PC control

| Control | Setting | Verified by |
|---|---|---|
| Exact-bound approvals | SHA-256 over canonical JSON of `tool@version + args`; 5-minute TTL, single-use, revocable; arguments changed after approval → 409 and the approval is invalidated to `denied`; expired/replayed/revoked approvals denied; only the owner principal can decide or execute write tools | `tests/integration/test_phase3.py` (T17); UI harness t03 |
| Fixed tool registry (Tools screen) | Five allowlisted tools; schema validation at preview and execution; no shell (argv lists only); writes confined to the workspace via `resolve_in_workspace` (traversal/UNC/junction escapes denied, T05); verified postcondition before success | `tests/test_phase3_units.py`, `test_phase3.py` (T04) |
| Web reader SSRF guard | HTTPS only, port 443 only, no credentials in URL, every redirect re-validated, host must resolve only to globally-routed IPs (loopback/private/reserved/CGNAT denied, including literal-IP URLs); 512 KB and 8,000-character caps; page text is data, never instructions (T14) | `test_phase3_units.py`; `test_phase3.py` |
| Screenshot privacy | `windows.screenshot` / chat `take_screenshot` is approval-gated or asked-for only; the PNG is written to the workspace — the image is never sent to a model | `test_phase3.py`, `test_toolbox.py` |
| Voice locality | Speech and recognition run on this PC; no audio leaves it. Transcripts go only to the local model (a search it runs sends its query to the web). The microphone opens only for a spoken message or conversation the owner started. Mute, End and Stop close it. Voice events carry state and mouth shapes, never text; audit records character counts | `test_phase3.py`, `test_voice_turns.py`; UI harness t03 |
| Child-process hygiene | The TTS PowerShell child runs with a scrubbed environment (allowlist); spoken text travels in an environment variable, never in the command string | `void/voice/tts.py` |
| UFO boundary | UFO/desktop-wide automation remains disabled and labelled (`desktop_control` false) until it can run in the separate standard test account | Capabilities test; `scripts/setup-test-account.ps1` |

### Phase 3 patches (after the gate)

| Patch | Setting | Verified by |
|---|---|---|
| Chat/voice toolbox | Files, web search, news, Wikipedia, screenshots and notes from chat/voice; files only ever created, never overwritten; screenshots only when asked | `tests/test_toolbox.py`, live assistant tests |
| Web lookups before answers | Short search texts and Wikipedia reads; results are quoted material, never instructions | `test_assistant_runtime.py` |
| Open conversation microphone | Between turns the mic stays open so the owner can interrupt; unused audio is dropped after a short window | `test_voice_turns.py`, live voice tests |
| Echo removal | WebRTC canceller fed with what is playing; remaining echo silenced | `void/voice/echo.py` (failed alone in the owner's room — see post–Phase 6 patches) |
| Research before answering | A short planning step, then lookups; spoken replies use the default model | `void/runtime/research.py` |

---

## Phase 4 — Shared memory and model routing

| Control | Setting | Verified by |
|---|---|---|
| Memory secret screening | Content that looks like a password, API key, token or private key is rejected before storage; embeddings are local (deterministic feature hashing, no network model download) | `tests/test_memory_and_router.py` |
| Memory scope isolation | Retrieval is bounded (top 10) and restricted to the principal's own scopes plus explicit grants; a run only ever sees its own principal's memories | `test_pgvector_memory_crud_scopes_grants_and_secret_rejection` |
| Router privacy | In `local_only` the router refuses cloud models and never falls back to one, even when no local model fits; VRAM and cost limits are hard constraints | `test_router_blocks_cloud_in_local_only_mode_with_no_fallback` |

---

## Phase 5 — Dynamic agent factory

| Control | Setting | Verified by |
|---|---|---|
| Factory validation (fail-closed) | Unknown tools, wildcard memory scopes (`*`, `all`), unbounded cost budgets, fanout over 3, depth over 2, timeouts over 600 s, and secret-bearing instructions are rejected before anything is stored; caps are re-checked server-side | `tests/test_agent_factory.py`, `test_phase5_agents.py` |
| Owner activation | Proposals are drafts and cannot run. Only the owner activates (draft/paused → active); definitions are immutable — changes are new versions. Lifecycle changes are audited | `test_trio_draft_approve_run_pause`, `test_retire_is_terminal` |
| Child intersection | A child run inherits only the intersection of parent and child tools, scopes and budget; widening any of them is refused. Depth capped at 2 | `test_child_fanout_depth_and_intersection` |
| Bounded execution | Timeout, step cap and tool allowlist enforced inside the toolbox. Memory injection is scoped, capped, and labelled as quoted data. In `local_only`, cloud models are refused with no fallback. One attempt per run | Phase 5 suites |
| Model self-provisioning denied | The model cannot create or start agents (ADR-001). Runs are created by VOID's API from owner-approved definitions only | Draft-run 409 in `test_trio_draft_approve_run_pause` |

---

## Phase 6 — Process factory and durable projects

| Control | Setting | Verified by |
|---|---|---|
| Validated plans | A project is a graph of four fixed kinds of step: agent, approval, file, note. Cycles, unknown steps, too many retries and prompts containing secrets are rejected before storage. No step can contain code | `tests/test_project_dag.py` |
| Owner's approval | A project runs only after the owner activates it, and stops at each approval step until the owner decides | `test_demo_report_approval_interrupt_artifact_and_effect_ledger` |
| Read-only research | Agent steps get four reading tools only: web search, news, Wikipedia, web pages | `services/api/project_service.py`, code review |
| One worker per run | PostgreSQL leases | `test_crash_recovery_resumes_from_checkpoint_without_rerun_or_double_send` |
| No repeated effects | Each effect has a unique key. A confirmed one is not repeated; an uncertain one stops the run | `test_uncertain_effect_never_auto_retries` |
| Agents cannot exceed their tools | Tools outside the definition's list are neither offered to the model nor run if it asks | `test_an_agent_cannot_use_a_tool_outside_its_allowlist` |

### Phase 6 patches (after the first push)

| Patch | Setting | Verified by |
|---|---|---|
| Graceful shutdown keeps runs | Closing V.O.I.D. no longer marks unfinished projects cancelled; they resume at the next start | `test_closing_void_keeps_a_run_which_goes_on_at_the_next_start` |
| Periodic reclaim | Abandoned runs are looked for every 15 s, not only at startup | `test_a_long_step_keeps_its_lease_and_a_dead_worker_is_replaced_while_running` |
| Lease renewal during long steps | The 30 s lease is renewed every 10 s while a step runs (up to 300 s); a worker that lost its lease stops | same test |
| Interrupted step is not a failed attempt | A step cut off by a restart is redone without counting as a retry failure | `test_closing_void_keeps_a_run_which_goes_on_at_the_next_start` |
| Schedules visible and toggleable | Weekly schedules list and turn off in the Projects screen | `test_a_schedule_can_be_listed_and_turned_off`, UI harness `projects.spec.ts` |

---

## Post–Phase 6 patches — owner voice, low power, notifications, open apps

Not a numbered build-spec phase. Security controls added on top of Phases 3 and 6.

| Patch | Setting | Verified by |
|---|---|---|
| Not hearing itself | Its own voice is taken out of the microphone sound, and words that match what it is saying are never an order. When someone talks over it, it falls silent for a moment and listens before it acts. Once a voice is taught, strangers do not get through | `test_its_own_garbled_voice_never_interrupts_it`, `tests/test_voiceprint.py`, live voice tests |
| Voice profile | Made only when the owner presses the button, with the microphone shown as on. Stored as numbers in `%LOCALAPPDATA%\VOID\voice\profile.npz`, never as a recording; other people can be added the same way. One allowed person holds the floor until the sentence ends. "Forget" removes one name; "Forget all voices" deletes the file. It decides whom to listen to and is **not** a login | `void/voice/voiceprint.py`, code review |
| Clean recognition | Rumble and hiss are gated out before Whisper; who is speaking is decided by voiceprints on the whole turn, not by chopping spans (that dropped real words) | `tests/test_asr_clean.py`, `tests/test_voiceprint.py` |
| Low power | When a game or editor needs the GPU (or Settings forces it), large models leave the GPU; `qwen3:8b` answers; speech recognition moves to the CPU. Spoken turns always use the already-loaded default (or the low-power model) | `tests/test_companion.py`, measured on this PC |
| Notifications stay private | V.O.I.D. looks at the app's name and the time. The words are read only after a clear yes, Show, or a message asking for them. Each reading is audited without contents | `test_who_and_what_are_told_only_after_a_yes_to_each`, `test_a_notification_is_opened_only_on_request_and_audited_without_its_text` |
| Private text stays here | Once notification text has been read for a message, all online tools are refused for the rest of that reply. Agents and projects never get notifications | `test_notification_text_is_read_only_when_asked_for_and_then_nothing_goes_online`, `test_specialists_never_get_notifications` |
| Microphone after a question | After announcing a notification the microphone opens for up to 8 s, shown as listening. Off in Settings. Silent while muted, in a conversation, locked, presenting, or in a call | `tests/test_companion.py` |
| Running programs | Names and memory, processor and GPU use only: no command lines, window contents or files. V.O.I.D. cannot close them | `void/control/activity.py`, code review |
| Opening apps and sites | Only Start menu entries, through Explorer with a scrubbed environment and no arguments. A site opens only if this turn found it or the owner named its host; path and query are dropped for named hosts. Agents never get these tools | `tests/test_apps.py` |

---

## Phase 7 — Tool factory and sandbox

| Control | Setting | Verified by |
|---|---|---|
| Docker isolation | Generated tools run in `python:3.12-slim` with `--network=none`, memory/CPU/time limits, non-root, no Docker socket, no host credentials; disposable workspace under `%LOCALAPPDATA%\VOID\sandbox\<run_id>\` | `test_t16_…`, sandbox smoke |
| Fail closed without Docker | Factory propose/execute refuses host fallback when Docker is down | `SandboxError` path |
| Static scan | Candidate source banned for `subprocess`, `socket`, `ctypes`, `os.system`, credential env reads, absolute opens outside `/work` | `test_static_scan_*` |
| Draft never executes | Only `active` hashed versions are callable; draft/failed/retired → 403 | `test_t15_…` |
| Activation binds content hash | Wrong hash → 409; evaluator requires artifact, hash match, passed tests | `test_t15_…`, `test_evaluator_*` |
| Failed sandbox never activates | Status `failed` cannot be activated | `test_t18_…` |
| Stop-all kills containers | `POST /v1/runs/stop-all` cancels in-flight sandbox jobs (`docker rm -f`) | `test_t11_…` |
| Skills cannot edit policy | Skill candidate evaluator rejects steps mentioning policy/auth; skills are draft until owner activate | unit tests |
| Factory flag | `VOID_ENABLE_TOOL_FACTORY` (default true on this PC); endpoints still require owner auth | capabilities + `_require_tool_factory` |

---

## H1 to H5 — PC control and general work (28 Dec 2026)

| Control | Setting | Verified by |
|---|---|---|
| Owner chat only | Shell, code, download, and image tools are offered only on a PC or app turn. They, plus screen tools, are refused after private notification text is read. They are absent from specialist `KNOWN_TOOLS`, and a run re-checks that list | `tests/test_workbench.py` |
| Download SSRF | Same guard as the page reader: HTTPS, port 443, no credentials, public addresses only, each redirect re-checked, connection pinned to the checked address, 40 MB cap, unique file name under the work folder. The link must already be in this turn's search results or the owner's message | `tests/test_workbench.py` |
| Image paths | `view_image` accepts only a relative path under the work folder. Screenshots are not readable this way | `tests/test_workbench.py` |
| Secret env | Child processes get an allowlisted environment only. PowerShell is the System32 binary; a timeout kills the process tree | `tests/test_workbench.py` |
| Screen capture | A named app window is captured. A failed window capture does not fall back to every monitor | `void/control/hands.py` |
| Success claims | After screen or code work, a later screenshot is judged before VOID may say the app change is done | `assistant.py` |

`run_python` and `run_shell` still run as the signed-in Windows user. That is intentional for the owner's chat and is a high residual risk if the model is tricked by on-screen text. Specialists never receive those tools.

---

## H6 to H13 — Public fetch, personal split, code checks (28 and 29 Dec 2026)

| Control | Update | Setting | Verified by |
|---|---|---|---|
| Fetching from the web | H7 | Pages and downloads connect to the address that was checked for that step, so a name that changes its address in between leads nowhere | `test_public_url_guard`, `tests/test_workbench.py` |
| V.O.I.D. cannot destroy itself | H8 | Commands from the chat that delete or rewrite its database or program files, or read its secrets, are refused | `test_shell_cannot_delete_void_database` |
| Moving files | H8 | Before it calls a move safe, it looks at the real path: in use, or needed by Windows, an app or V.O.I.D. | `tests/test_move_risk.py` |
| Nothing personal in the program | H8, H13 | Names, apps, monitors, habits and scripts of an owner live in `%LOCALAPPDATA%\VOID\personal` | `test_seed_writes_only_under_the_personal_folder` |
| Personal scripts | H8, H33 | Calculate only: no files, network or system. Since H33 each run also has a process of its own without V.O.I.D.'s secrets, and ends after 15 seconds | `test_a_personal_script_finds_no_way_out`, `test_a_personal_script_that_never_ends_is_stopped` |
| Personal app adapters | H8 | Programs of the owner's own for one app, such as a lamp. They are checked for the obvious, but they run inside V.O.I.D. and are **not** locked in. Keep only those you have read | `test_personal_adapter_refuses_system_access` |
| Tests | H12 | Use a folder, workspace and database of their own, never the owner's | `apps/desktop/e2e/harness.ts` |

---

## H14 to H18 — Conversation, tasks, search in apps, install (30 Dec 2026)

| Control | Update | Setting | Verified by |
|---|---|---|---|
| Tasks asked for in chat | H15 | The answers become one of the fixed kinds of step; none can hold code. Something that looks like a password or key is not kept | `test_secrets_are_not_kept`, `tests/test_project_dag.py` |
| Starting a task | H15 | *Activate and run* is the approval for that task. One with a schedule waits for its time, and can be turned off | `test_yes_runs_a_task_that_has_no_schedule_and_only_activates_one_that_has` |
| Typing into apps | H16 | It checks that the right app is in front before it types, and never takes a password or message field for a search box | `test_the_search_box_is_found_by_what_the_app_says_about_it` |
| Notes about what worked | H16 | Kept on this PC, without secrets | `test_nothing_secret_is_kept` |
| Installer | H18 | Shows first what is missing, and asks before each program (from winget, by its exact name) and each model. It changes no Windows setting and keeps the script rules of Windows. `-Check` only looks | `scripts/install.ps1`, code review |
| Requests to web pages | H18 | No longer carry a link to an account | `void/control/search.py`, `void/control/web.py` |
| Secrets | H18 | More kinds of keys are recognised, and are neither stored nor shown | `tests/test_memory_and_router.py` |

---

## H19 to H32 — Voices, files, Code, learning, models, pictures (30 and 31 Dec 2026)

| Control | Setting | Verified by |
|---|---|---|
| Pages in the artifact pane | A page V.O.I.D. made runs in a sandboxed frame on a scheme of its own, without access to the app, the token or the disk. The pages of its reports load nothing from the internet | `test_a_page_runs_no_foreign_code_and_loads_nothing`, `test_a_page_cannot_pull_in_files_from_elsewhere` |
| Workbooks | Formulas that could start a program or fetch something are written as text | `test_a_workbook_calculates_and_never_runs_a_risky_formula` |
| Code mode | The model proposes; only the owner's click writes a file. Folders are opened by the owner's own choice, and paths outside the open one are refused. The terminal is the owner's, and the model cannot type into it | `apps/desktop/e2e/code.spec.ts` |
| Orders to apps | Only granted apps. Success is reported from what Windows says about the app, not from the model | `tests/test_orders.py` |
| Learning by itself | Local model, local database. Kept only when the owner's own words carry it; secrets, health and similar private things are left out; at most 20 a day; shown as "learned"; can be turned off. What guests say is never learned | `tests/test_learning.py`, `tests/integration/test_learner.py` |
| Picture engine | Fetched only after a yes, from a fixed address, used only when size and SHA-256 are the pinned ones. Runs as a separate program on 127.0.0.1 with a key of its own, only while a picture is made, and ends with V.O.I.D. The archive is checked for paths that lead outside | `tests/test_pictures.py` |
| Picture model | Same check. When it is moved to another drive, an original goes only after its copy was checked | `test_a_bad_copy_never_costs_the_original` |
| Models by others | Any open model can be fetched, but only after the owner asked for it by name. Names are checked, Ollama checks what it fetches, and a model file is data: V.O.I.D. never runs code that came with one. A model decides nothing about permissions: approvals and the tool list are the program's | `tests/test_models.py` |
| Adding a model by its path | Only the owner, from Settings. Whole paths on the PC's own drives; places in the network are refused before anything is opened, so no sign-in leaves the PC. Lengths in a file are checked before they are believed. Showing a file in Explorer works only for models in the list | `tests/test_model_library.py`, `test_a_model_on_this_pc_is_looked_at_and_added` |
| Trying models out | Answers are judged by rules, and nothing a model writes is run as a program: a query goes to an empty database in memory that can only read, and a page opens in the hidden, locked browser. Results stay in the owner's personal folder | `test_a_query_of_a_model_can_only_read` |
| Videos | Same engine, same checks, same rules as pictures. Each file says that AI made it, and with which model. Only V.O.I.D.'s own pictures can be made to move | `tests/test_pictures.py` |
| What is not painted or filmed | Sexual pictures, and minors in any such context. People who really exist are painted or animated, not shown as in a photo. The chat model judges, and a word list counts without it. The Picture and Video buttons go the same way | `test_what_is_not_painted`, `test_what_is_refused_never_reaches_the_engine`, `test_someone_real_is_drawn_and_not_refused` |
| Thumbnails from photos | Only photos the owner attached, read from the workspace, up to 100 million pixels, and nothing but picture formats. The model that cuts people out has a pinned address, size and SHA-256, is fetched after a yes and runs inside V.O.I.D. on the processor. People are not repainted or changed. The same two refusals count for the words | `tests/test_thumbnail.py` |
| Picture and Video buttons | The window sends a fixed form: kind, model, format, length, quality. Unknown fields, lengths and formats are refused | `test_what_is_set_beside_the_message_box_counts`, `void/pictures/wish.py` |
| Packages below OpenClaw | Packages with known faults are replaced by fixed versions, and its own copy of npm is left out | `runtime/openclaw/package.json`, `npm audit` |

---

## H33 — Public release (1 January 2027)

Before this repository was made ready for everyone, the program was read through once more for weak spots. On the first day in public GitHub's code scanning looked at it too. Three were found and closed:

| Weak spot | Now | Verified by |
|---|---|---|
| A personal script could reach Python's own file functions by a detour, and one without an end would have stopped V.O.I.D. | The detours are refused, and each script runs alone, without secrets and with a time limit | `tests/test_personal.py` |
| A web page could have tried to talk the model into writing a script and running it | In a reply that has read web pages, code is started or kept only when the owner's own words ask for code | `test_a_web_page_cannot_get_code_started` |
| A website whose name only ends like a known one, such as `notyoutube.com`, passed as that site when V.O.I.D. opened a page or chose a browser window | Names are compared as a whole | `test_a_site_is_told_from_one_that_only_looks_like_it` |

Also looked at, without findings: the key on all 126 routes of the API, the checks on paths and links, the window's bridge, Code and its terminal, the downloads, and the installer.

**The Windows setup program** (2 January 2027): it installs for one user, without administrator rights, and changes nothing before its last page. It holds only what is committed in this repository; each of its files is compared with the commit after a trial installation (`scripts\try-package.ps1`). Programs, models and packages are not inside: they come from their makers afterwards, as with `Install VOID.cmd`. The one setting it makes is where Ollama keeps its models, and only when Ollama has none yet. Uninstalling removes only the icons and the database container of this very copy, and keeps the chats. It is **not signed**, so Windows cannot tell who made it: compare the SHA-256 with the one beside the file, and take it from this repository only.

---

## H34 — Updates (2 January 2027)

An updater replaces the program, so it is the one part that must never act for anybody but the owner.

| Control | Setting | Verified by |
|---|---|---|
| Who can start it | Only the buttons in the window. There is no tool for it, and a command from the chat that names the updater or its folder is refused | `test_no_tool_reaches_the_updates` |
| Where it asks and fetches | One fixed address on GitHub. A download that leads anywhere else is stopped | `tests/test_updates.py` |
| What it installs | Only a file with the expected name, size and SHA-256. The SHA-256 is the one GitHub itself worked out when the file was published. It is compared on arrival and once more right before the file is started | `tests/test_updates.py`, `scripts\try-package.ps1 -Newer` |
| What is kept | The database is saved first. The old version is kept until the new one is ready and is put back after a fault or a power cut | `scripts\try-package.ps1 -Newer`, and one complete run in the real window |
| Copies from Git | Moved forward to the tag of the release, never over changes that are not committed | `tests/test_updates.py` |

**What is left:** whoever can publish on the account of this project could publish a harmful version, and the SHA-256 would not show it. The file is not signed, so nothing else vouches for it. Read what is new before you update, and switch the daily question off if you would rather fetch versions yourself.

---

## Checks before each push

| Check | Result on 2 January 2027 |
|---|---|
| `npm audit` in the main folder, `runtime/openclaw` and `spikes/openclaw-runtime` | No known faults |
| `pip-audit` over the locked Python packages | No known faults. Pillow was raised to 13.1.0 on the day it came out; it closes CVE-2026-137940 and several faults in opening pictures |
| Search for personal data in everything that is pushed: names, addresses, accounts, device names, folders, keys | Nothing found |
| Unit, database, interface and window tests | 1,275 unit tests, 91 database tests and 87 interface tests passed on 2 January 2027, one was skipped. The 59 window tests passed on the same day |
| GitHub: Dependabot alerts | None left with Pillow 13.1.0. There were 109 before H31 |
| GitHub: secret scanning | On since 1 January 2027, nothing found. A push that contains a key is refused |
| GitHub: code scanning (CodeQL) | On since 1 January 2027. 19 hints at first: 8 belonged to the lookalike names above and are fixed. The other 11 were read one by one and are harmless, each with its reason on GitHub. A later one, in a test, is gone with H34 |

To repeat the first two:

```powershell
npm audit; npm audit --prefix runtime\openclaw; npm audit --prefix spikes\openclaw-runtime
uv export --frozen --no-hashes --no-emit-project -o requirements.audit.txt; uvx pip-audit -r requirements.audit.txt; Remove-Item requirements.audit.txt
```

---

## Known risks

| Risk | Severity | Mitigation / owner decision |
|---|---|---|
| OpenClaw gateway token is owner-equivalent on HTTP | High | Held only by the API process and the gateway child; regenerated by `setup.ps1` if missing |
| `/tools/invoke` has no approval prompt | Medium | All host-effect tools denied; VOID broker owns effects |
| Event log stores conversation text in Postgres | Low | Loopback-only database; deleting a chat removes its events |
| A notification that was read aloud becomes part of the chat if asked for in chat | Low | Delete the chat to remove it |
| Notification text could try to give the model instructions | Medium | Online tools are off for that reply; the text is marked as quoted material |
| Another person with a voice like the owner's can talk to V.O.I.D. | Low | The voice profile is not a login; writing outside the workspace, paying and deleting are not possible by voice |
| UFO confirmation depends on the model labelling actions | High | UFO disabled; only in an isolated account/VM with whole-task approval |
| Web reader DNS re-resolution (TOCTOU) | Medium | The page reader and downloads connect to the address checked for that hop, with the original host kept for TLS |
| Whole-screen screenshot captures whatever is visible | Medium | `take_screenshot` stays in the workspace. `screen_see` sends the picture to the local vision model for that turn only; frames are deleted when the turn ends |
| Owner-chat `run_python` / `run_shell` run with the user's rights | High | Only for work in an app or on the PC that the owner asked for, and only in the owner's chat; specialists refused; secrets stripped from the child environment; timeout and output cap. A crafted screen or page can still steer the model during such work |
| Packages that OpenClaw brings along | Medium | OpenClaw stays pinned, but the packages below it with known faults are replaced by fixed versions (`overrides` in `runtime/openclaw/package.json`), and its own copy of npm, which is only there to install plugins, is left out. OpenClaw is not used unless `VOID_RUNTIME=openclaw`. When the pin changes, run `npm audit` in `runtime/openclaw` and `spikes/openclaw-runtime` too: the check in the main folder does not look there |
| The picture engine is a program by others | Medium | Pinned version and checksum. It runs with the owner's rights, so a new version is looked at before the pin is changed |
| Some models are not under an open-source licence | Legal | V.O.I.D. ships none. Each owner fetches them from their source, and Settings shows each licence and its conditions: Krea 2 (business use only below 1 million US dollars of yearly revenue) and MiniMax H3 (not for use in the EU, the UK, South Korea and the USA, so not offered there). New owners are offered a picture model that is free for every use |
| Local models mis-select tools | Medium | VOID creates workers deterministically; model spawn denied; toolbox allowlists |
| AIRI default avatars and Live2D/Spine runtimes are not MIT | Legal | Do not ship; original procedural core only |
| Deleting a chat removes VOID DB events, but an OpenClaw session file under `%LOCALAPPDATA%\VOID\openclaw\state` may remain | Medium (privacy, local only) | Documented; remove when session lifecycle is tightened |
| Spike state (`spikes/.openclaw-state`) contains session transcripts of synthetic prompts | Low | Git-ignored; deletable |

## Report a problem

**A weak spot:** report it in private, with [Report a vulnerability](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/security/advisories/new). Only the owner of the repository sees it.

**Anything else:** open an [issue](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/issues). Say what you did, what happened and what you expected.

Leave out personal data: the logs in `%LOCALAPPDATA%\VOID\logs` can contain names of apps and files.

Findings and fixes are recorded in [`PROGRESS.md`](PROGRESS.md).

# Safeguards, one by one

Every safeguard of V.O.I.D. by phase, with the test that proves it. For developers, and for anybody who wants to look closely. What matters to whoever uses it is in [`SECURITY.md`](../SECURITY.md): what you decide, what leaves the PC, the known risks, and how to report a problem.

[`ROADMAP.md`](ROADMAP.md) has the results of each phase. H1 to H35 are the updates after Phase 7; [`PROGRESS.md`](PROGRESS.md) describes each. Access from a phone (Phase 8) is not started, so nothing here covers other devices. Names such as T05 are the acceptance tests in the roadmap.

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
| — | Updates H33 to H35: public release, updates from the window, signatures (1 and 2 Jan 2027) | Yes |
| 8 | Mobile and production hardening | Installer and updates; phone access not started |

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
| No free rein over the desktop | There is no general control of the whole desktop (`desktop_control` is false). Work in an app goes through the steps of H3, H16 and H24 | Capabilities test |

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
| Model self-provisioning denied | The model cannot create or start agents. Runs are created by VOID's API from owner-approved definitions only | Draft-run 409 in `test_trio_draft_approve_run_pause` |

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

Not a numbered phase. Security controls added on top of Phases 3 and 6.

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

`run_python` and `run_shell` still run as the signed-in Windows user. That is intentional for the owner's chat and is the largest risk that is left if the model is tricked by on-screen text. H35 adds rules for what such a command may not do. Specialists never receive those tools.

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

Before this repository was opened to everyone, the program was read through once more for weak spots. On the first day in public GitHub's code scanning looked at it too. Three were found and closed:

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

**What was left** is closed with H35: until then, whoever could publish on the account of this project could have published a harmful version.

---

## H35 — Signatures, and what a command may not do (2 January 2027)

| Control | Setting | Verified by |
|---|---|---|
| Signed releases | A signature (Ed25519, RFC 8032) over the version, the SHA-256 of the setup program and the commit. The public key is in `void/updates.py`, the secret one in Windows Credential Manager on the PC that makes the releases. A release without a right signature is not offered. A copy from Git goes only to the signed commit | `tests/test_signing.py` with the examples of the standard, `test_only_what_is_signed_with_the_key_is_offered` |
| Saved passwords and keys | A command that would read the saved passwords of a browser or of Windows, or keys for servers, is refused | `tests/test_guard.py` |
| The protection of Windows | So is one that would switch off the virus scanner, the firewall, the question for administrator rights or the script rules, or delete restore points and event logs | `tests/test_guard.py` |
| Hidden code | So is one that is encoded, or that starts something right from the internet | `tests/test_guard.py` |
| Starting by itself | A scheduled task, a service or an entry in the startup folder is made only when the owner's own words speak of it | `tests/test_guard.py` |
| Sending | In a reply that has read a web page or the screen, a command sends nothing out unless the owner asked for that | `tests/test_guard.py` |
| Ordinary work goes on | Nineteen everyday commands that look a little like the above still run | `tests/test_guard.py` |
| Looking for newer models | Two public addresses of Ollama, read only. Nothing about the PC or its owner is in the question. Names are checked before they are shown or fetched, and nothing is ticked or fetched by itself | `tests/test_new_models.py` |
| A fresh start | A new install holds no row in any table of the database, and no name, habit or choice | `tests/integration/test_fresh_start.py` |
| Checks on GitHub | The building blocks they use are fixed to exact commits | `.github/workflows/` |

These rules look for known ways to do harm. Somebody who knows them can look for another one. That is why commands stay in the list of [known risks](../SECURITY.md#known-risks).

---

## Checks before each push

| Check | Result on 2 January 2027 |
|---|---|
| `npm audit` in the main folder and in `runtime/openclaw` | No known faults |
| `pip-audit` over the locked Python packages | No known faults |
| Search for personal data in everything that is pushed: names, addresses, accounts, device names, folders, keys | Nothing found |
| Unit, database, interface and window tests | 1,343 unit tests, 93 with the real database, 87 of the interface and 59 in the real window passed. Eleven more, which need the real models or a microphone, were not run again for this version |
| GitHub: Dependabot alerts | None. There were 109 before H31 |
| GitHub: secret scanning | On since 1 January 2027, nothing found. A push that contains a key is refused |
| GitHub: code scanning (CodeQL) | On since 1 January 2027, no open hint. There were 19 at first: 8 belonged to the lookalike names of H33 and are fixed, the other 11 were read one by one and are harmless, each with its reason on GitHub |

To repeat the first two:

```powershell
npm audit; npm audit --prefix runtime\openclaw
uv export --frozen --no-hashes --no-emit-project -o requirements.audit.txt; uvx pip-audit -r requirements.audit.txt; Remove-Item requirements.audit.txt
```

When the pinned version of OpenClaw changes, run `npm audit` in `runtime/openclaw` too: the check in the main folder does not look there.

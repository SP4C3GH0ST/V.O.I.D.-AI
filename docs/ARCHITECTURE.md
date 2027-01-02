# V.O.I.D. architecture

V.O.I.D. (Virtual Orchestration Intelligence Daemon) is a local-first Windows personal intelligence environment. This page describes the system as built up to Phase 7 and the updates H1 to H35, and why it is built that way.

## Components

```mermaid
flowchart TD
  U[Owner: text, voice] --> UI[Electron desktop]
  UI -->|typed IPC / authenticated API| API[VOID FastAPI, loopback]
  API --> DB[(PostgreSQL + pgvector)]
  API --> P[Policy broker: permissions, approvals, audit]
  API --> W[Project worker + scheduler]
  API --> AG[Specialist agents]
  API --> V[Voice: echo removal, recognition, speech, owner's voiceprint]
  API --> C[Companion: low power, notifications]
  W --> R[AssistantRuntime: V.O.I.D.'s own tool loop]
  AG --> R
  API --> R
  R --> OL[Ollama: any open model, the best one here for each kind of work]
  R --> T[Toolbox: files, web, screen, browser, owner-chat code and shell]
  R -. optional, no tools .-> OC[OpenClaw gateway]
  C --> WIN[Windows: GPU counters, notification centre]
  PH[Phone, Phase 8] -. not built .-> API
  SB[Sandboxed tools, Phase 7] --> T
  API --> EV[Sequenced event stream] --> UI
```

## Ownership boundaries

| Concern | Owner | Notes |
|---|---|---|
| Projects, tasks, agent definitions, approvals, audit, memory | VOID (PostgreSQL) | Canonical store |
| Model sessions | VOID | The history is rebuilt from events for each message. Only with the optional OpenClaw runtime does OpenClaw hold a transcript |
| Conversation display history | VOID (`events` table) | User and assistant text are stored as sequenced events so the desktop can replay after reconnect; audit records never contain message text |
| Delegation and worker creation | VOID orchestrator | A model cannot start others |
| What happens on the PC (files, apps, network) | VOID policy broker + typed tools | Commands from the owner's chat go through `void/control/guard.py` |
| Model inference | Ollama, called directly | One heavy local generation at a time |
| Rendering | Electron renderer (React Three Fiber) | Unprivileged; no gateway token |

## Trust boundaries

- The renderer, model output, web content, documents and generated code are untrusted.
- Every service binds to `127.0.0.1`. Access from a phone (Phase 8) is to go through a private network and V.O.I.D.'s own sign-in.
- An update counts only with the signature of the owner (`void/signing.py`, `void/updates.py`).
- The optional OpenClaw gateway has a key that is worth as much as the owner's. Only the backend and the gateway hold it.

## Why it runs models and tasks itself

V.O.I.D. started with OpenClaw as the engine for its models. That was replaced by a loop of its own (`void/runtime/assistant.py`), because

- V.O.I.D. has to decide for each message which tools exist, check every call and show each step. One place enforces that, and a model cannot reach any other tool;
- OpenClaw added about 3,750 tokens to every message, and its own tools were switched off anyway;
- small local models chose the wrong tool when they were to start helpers. So V.O.I.D. starts specialists and tasks itself, with fixed limits, and no model can.

Tasks run in a small executor (`services/api/project_service.py`) and not in a library such as LangGraph: a step, its effect and its events are stored in one transaction of the database, and a second store beside it could disagree. The price is that V.O.I.D. maintains the loop, retries and recovery itself, and that the steps of a task run one after another.

## Repository layout

| Path | Contents |
|---|---|
| `void/` | Python core: settings, domain models, secrets, security (path resolver, policy broker), persistence, runtimes, Windows job object |
| `void/control/` | Tool registry, approval binding, Windows and web adapters (no shell), what the PC is busy with, notifications |
| `void/voice/` | Local speech: Kokoro or Windows TTS, whisper ASR, echo removal, voiceprints, end-of-speech detection, mouth shapes from audio |
| `void/agents/`, `void/projects/` | Validation of agent definitions and project graphs |
| `services/api/` | FastAPI app, run manager, agents, projects, companion, voice, event bus, OpenAPI export |
| `migrations/` | Alembic migrations (async) |
| `packages/contracts/` | TypeScript types generated from the API's OpenAPI document |
| `apps/desktop/` | Electron main + preload, React renderer |
| `runtime/openclaw/` | Pinned OpenClaw install (lockfile only in Git). `no-npm/` stands in for the copy of npm it would bring along |
| `infra/` | Docker Compose for Postgres + pgvector, loopback only |
| `scripts/` | Installing (`install.ps1`, `setup.ps1`, `check-pc.ps1`, `new-models.ps1`), starting (`launch.ps1`, `dev.ps1`), checking (`doctor.ps1`, `test.ps1`), updating and saving (`update.ps1`, `backup-db.ps1`), making a release (`package.ps1`, `try-package.ps1`, `sign_release.py`, `build_icons.py`) |
| `installer/` | The Windows setup program (Inno Setup) |

## Phase 1 runtime decisions

The points about OpenClaw hold only when it is switched on.

- **One event loop type.** psycopg's async driver cannot use Windows' default Proactor loop, so the API, migrations and tests all run on a selector loop (`void/aio.py`). The OpenClaw child process is therefore managed with `subprocess.Popen`, not asyncio subprocesses.
- **Ordered events.** `append_event` takes a Postgres advisory transaction lock and the API publishes under one writer lock, so live WebSocket order equals `seq` order. Clients reconnect with `?since=<last seq>`; the server replays from the database, then streams live events and drops duplicates.
- **Gateway lifetime.** The API starts OpenClaw suspended, assigns it to a kill-on-close Windows Job Object, then resumes it. If the API is killed, Windows ends the gateway tree.
- **Desktop boundary.** The renderer is sandboxed with `connect-src 'none'`; Electron main holds the per-launch API token and does all HTTP and WebSocket traffic. The preload exposes a small typed bridge.
- **Reasoning and quick replies.** OpenClaw fixes reasoning per model entry, so the generated config lists the same local Ollama twice: `ollama` (reasoning on) and `ollama-quick` (off). The adapter picks one per run. The UI offers them as Quick (8b, off), Balanced (8b, on, default) and Deep (14b, on).
- **Per-turn prompt.** `void/runtime/prompting.py` adds one style line beside each message and, for a repeated message, a request for a different answer. In the system prompt the same words were ignored by qwen3. The event log and UI keep only the owner's text; OpenClaw's transcript contains the added lines.
- **Persona.** VOID writes its own `IDENTITY.md`, `SOUL.md`, `AGENTS.md` and `USER.md` into the OpenClaw workspace at every start (`void/runtime/persona.py`) and disables OpenClaw's stock bootstrap templates, so the model's description of its abilities matches `/v1/capabilities`.

## Phase 2 desktop decisions

- **State comes only from the event stream.** `src/core/state.ts` is a pure reducer: run events build the active-run set; `system.stopped` and failed runs set short-lived STOPPED and ERROR holds; connection state and API reachability override everything with DISCONNECTED. After every (re)connect the run list is reseeded from `GET /v1/runs`, so a missed event cannot leave a satellite orbiting forever. States without a backend yet (listening, speaking, approval) are not modelled. Unit tests cover the priority order.
- **Original procedural brain.** `src/core/brain.ts` generates the brain from formulas and `src/core/NeuralCore.tsx` draws it with small custom shaders; no external models, textures or movie assets. `src/core/routes.ts` maps each event to the route it took between V.O.I.D.'s parts, and only those signals move; the test fixture never lights the model. `src/core/BrainPanel.tsx` holds the tile, its controls and the list of runs and parts. Visual targets per state are blended each frame (`src/core/visual.ts`).
- **Render budget.** `frameloop="demand"`: a requestAnimationFrame ticker requests frames at the 30/60 fps cap and stops while the window is hidden. Reduced motion renders only on state change. Low-power mode (default on) caps runs at 30 fps and half the particles. A quality governor lowers the particle count when frames miss the budget and climbs back slowly. Frame statistics are reported to main every 10 s and logged.
- **Two windows, one renderer bundle.** The ambient orb is a second sandboxed window loading `index.html#orb`; main broadcasts events and connection state to both, and each window asks main for the current connection state on start.
- **UI harness.** `apps/desktop/e2e` drives the built Electron app with Playwright against an isolated fixture API (`void_test` database, own port and profile). `t22.live.spec.ts` measures the real stack and is opt-in.

## Phase 3 control and voice decisions

- **Approvals before effects.** `void/control/approvals.py` binds each approval to a SHA-256 over canonical JSON of `tool@version + args`. Preview creates a pending approval (5-minute TTL); the owner approves or denies in the UI; execution re-validates the schema and compares the hash — any mismatch invalidates the approval to `denied` (T17). Approvals are single-use (`consumed`), revocable, and expire lazily on read. Only the owner can decide; a model cannot.
- **Fixed registry, verified postconditions.** `void/control/tools.py` defines five tools (`windows.list_windows` R0, `web.read_public_page` R0, `windows.open_notepad` R1, `files.write_spreadsheet` R1, `windows.screenshot` R2). Validation runs at preview and again at execution; writes are confined to the workspace via `resolve_in_workspace`; every run checks a postcondition (file read-back, reopened spreadsheet, observed Notepad window, reopened PNG) before reporting success. These tools start programs from lists of arguments only, never through a shell. The commands of the owner's own chat came later (H4) and have rules of their own.
- **Web reading without a browser.** `void/control/web.py` fetches HTTPS URLs directly (port 443 only, no URL credentials, every redirect re-validated, hosts must resolve only to globally-routed addresses, 512 KB / 8,000-character caps, HTML→text). Playwright in a separate profile is deferred until browser binaries are intentionally installed. Page text is returned strictly as data (T14).
- **Voice is local.** Local Kokoro speech (`bm_george`, Windows voices as fallback) and faster-whisper `large-v3-turbo`, on the GPU when Ollama's CUDA libraries can be used, otherwise the CPU. `RunManager` feeds a spoken run's text to `VoiceService` as it streams; `tts.py` cuts it into sentences and prepares the next one while the current one plays. Recognition runs on a single dedicated thread, because a GPU model loaded on one thread and used on another crashes the process at exit. `voice.mouth` events carry mouth shapes measured from each sentence's audio and the time it becomes audible; the desktop face plays them back. Voice events never contain text; audit records character counts. The microphone passes through `EchoPath` (`echo.py`), which removes what the speaker is playing before anything listens to it.
- **Brain states.** Approval, speaking and listening join the Phase 2 priority order (disconnected > stopped-hold > approval > error > speaking > executing > planning > listening > idle); `routes.ts` maps `approval.*`, `tool.*` and `voice.state_changed` events to pulses on the real routes (API↔Database for approvals, API↔Gateway/Model for voice), with no new hubs.
- **Workspace and models.** Tool writes land in `workspace_dir` (the `workspace_root` setting, else `<data_dir>/workspace` — `%LOCALAPPDATA%\VOID\workspace` on this PC), created at API start. The ASR model root defaults to `<models folder>\whisper` here, falling back to `<data_dir>/models/whisper`.

## Phase 4 to 6 decisions

- **Memory:** one PostgreSQL store with pgvector. Scopes are separate unless the owner grants sharing.
- **Agents:** definitions are data, never code, and cannot change once stored. V.O.I.D. starts their runs; the model cannot.
- **Projects:** each finished step is stored, so a run goes on from there. Leases stop two workers from doing the same run. The effect ledger is separate from the steps, because "the step ended" and "the effect happened" are different facts.

## Whose voice is it

Echo removal alone failed in a real room: the microphone stood beside a loud speaker, and what was left was garbled enough to pass as someone else's words. So the question is now who is speaking, not what was said.

- **Without a profile** the microphone is ignored while V.O.I.D. speaks. This cannot fail, but the owner has to press Interrupt. Speech is still cleaned (high-pass, gate, level) before Whisper.
- **With a profile** each turn is checked against allowed voiceprints (owner plus any people you added) and V.O.I.D.'s own as this microphone hears it. Talking over a reply with a clear allowed voice cuts it in about 100 ms (two looks); Whisper is not required for that cut. One allowed person holds the floor until their sentence ends. A CAM++ model does the voice check on the processor in about 21 ms.

## Low power

`GpuMeter` reads Windows' own counters per process, leaving out V.O.I.D., its picture engine and Ollama. On a switch the models leave the GPU at once and the model for this work (`qwen3:8b` on a 16 GB card) is read from the disk into ordinary memory without using the GPU. Measured: 4.7 s to the first word instead of 83 s. Speech recognition moves to `small.en` on the processor, about 1.3 s a sentence.

## Models

Nothing here is made for one PC or one model. `void/models` knows this PC (`pc.py`: card and its memory, ordinary memory, drives and whether they are slow) and each model (`facts.py`: what Ollama reports about it: size, longest conversation, tools, sight, thinking, its maker's settings). From both, `tune.py` decides how a model runs: the window, whether it needs the card for itself, and which of its own settings stay. Nothing in it depends on the name of a model, except V.O.I.D.'s own tone, which is set only for the models it was measured with.

`shelf.py` lists open models worth having and, for each kind of work, the order in which they do it well. A model that is not listed is judged by what it says about itself. The order of choice is: what the owner picked, then the best installed one that this PC runs well. `python -m void.models` prints the advice for this PC; the installer and the doctor use it. Each file has one job:

| File | Job |
|---|---|
| `pc.py`, `facts.py`, `gguf.py` | What this PC can carry; what a model says about itself; what its file says before Ollama knows it |
| `tune.py` | The settings of one request, from the two above |
| `shelf.py`, `suite.py`, `collection.py` | The models worth having; who does what; everything that is here, with its path |
| `adding.py`, `fetch.py` | Bringing one in from this PC, or from the internet |
| `exam.py`, `optimise.py`, `learned.py` | Tasks with one right answer; trying models out with them; what came of it on this PC |
| `conductor.py` | Who answers now, which model is on its way, and when it takes over |
| `newest.py` | Models that came out since, looked up in Ollama's library by `scripts/new-models.ps1`, which the setup program uses too |

The assistant asks `for_role` for the best model. The conductor then says whether that one can answer now, or who stands in until it can. It decides differently from before only when a wait is longer than 25 seconds or when "Optimise" was run. A model that the owner picked goes the same way: it is on its way at once, and another one answers meanwhile.

The conductor also hands out the drive. One model at a time is read, because a turning disc that serves two is many times slower at both, and what somebody waits for comes first. A model larger than the graphics card is worked on by the processor as well, from Windows' file cache. While the rest is loaded, Windows throws some of that part out again. What is missing is read back in one go before the first answer, because an answer that fetches it piece by piece takes minutes, and from the end to the start, because Windows throws out first what was read first.

## Pictures and videos

`void/pictures` keeps a catalogue of models with fixed addresses, sizes and checksums, finds their parts on the drives (models share parts), and drives the engine: a separate program that is started for one order and ended after it. Before it starts, the chat model leaves the graphics card, and the engine is told how much of the card is really free, less 0.75 GB. Left to itself it takes what Windows needs too, and a picture of half a minute then took eight.

What was asked for is one value (`wish.py`, `Wanted`): the kind, the model, the shape, the length and the quality. The buttons in the chat send it, and the words of the message fill in what was left open. The chat model turns the owner's words into a description of the picture or film. A change goes to a model that edits pictures when there is one. A film comes back as WebM and is turned into MP4 with even loudness (`reel.py`); the file is opened again before V.O.I.D. says that it is done.

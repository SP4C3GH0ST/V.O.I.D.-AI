# Phase 2 acceptance: 3D identity and primary screens

**Date:** 24 Dec 2026  
**Machine:** as Phase 1 (Windows 11 10.0.26300, RTX 5070 Ti 16 GB, primary display 5120×1440 at 100%), Electron 45.8.2, three 0.188.0, React Three Fiber 9.8.2, Playwright 1.66.1, axe-core 4.14.1.

## Commands and results

| Command | Result |
|---|---|
| `scripts\test.ps1 -Live -Ui` | ruff, ruff format, mypy strict: pass. pytest unit + integration: **88 passed, 1 skipped** (symlink test needs Developer Mode, as in Phase 1). Live gateway: **19 passed**. Desktop UI harness: **16 passed**. TypeScript (renderer, main, harness): pass. vitest: **30 passed**. The live gateway tests ran before the brain was added; that change touched only the desktop |
| `npx playwright test t22` with `VOID_LIVE=1` | **4 passed**; the run was clean: exactly 4 submissions in 4 conversations, no outside interference. Results in [`phase2/t22.json`](phase2/t22.json) |
| `scripts\dev.ps1 -Fixture` | Window, core, screens, tray and orb work against the fixture runtime |

The UI harness (`apps/desktop/e2e`) drives the built Electron app with Playwright. It starts its own fixture API on port 8775 with a temporary data directory, the `void_test` database (migrated and emptied first) and a throwaway Electron profile, so it never touches the owner's history or settings.

## Gate tests

| Test | Requirement | Evidence | Status |
|---|---|---|---|
| T02 | Event-based states match real operations; disconnected status; reduced-motion toggle | Harness: idle on connect; a real run moves the core to EXECUTING, shows one satellite and legend entry, then returns to IDLE (every status change recorded with a MutationObserver); Stop button and Ctrl+Shift+S cancel the run and show STOPPED, the reply shows "cancelled"; killing the API shows DISCONNECTED; reduced motion: the canvas image stays byte-identical for 2.5 s, full motion changes it; the orb opens, shows the same state, closes. Unit tests: status priority, run seeding, dedupe, holds (`state.test.ts`) | **Pass** |
| T22 (preliminary) | Measure VRAM, frame time and response latency during inference + 3D; degraded mode under load | Real OpenClaw + qwen3:8b, same 1,200-word prompt after a warm-up, 1920×1080 window; table below | **Pass (preliminary)**. Full T22 under packaging is Phase 8 |
| Visual review | Native resolution and Windows DPI scaling | Screenshots below at 1920×1080, 150% scale factor (1280×720 DIP at 1.5), and maximized at native 5120×1440; no horizontal overflow at any size; axe (WCAG 2.1 A/AA) finds no serious or critical issues on any screen or the orb | **Pass**; owner to confirm by eye |
| Real event stream drives avatar and task state | Core, top-bar chip, run legend, Agents table and orb all derive from `/v1/events` plus `/v1/runs`; no timers fake activity | Code and harness | **Pass** |

### T22 measurements

| Mode | First visible token | Full reply | Throughput | Core during the run | Peak VRAM |
|---|---|---|---|---|---|
| 3D off | 2.05 s | 11.6 s | 451 chars/s | — | 11,468 MiB |
| 3D full, 60 fps cap | 0.47 s | 11.5 s | 468 chars/s | 60 fps, p95 17.4 ms, 60,000 particles | 11,484 MiB |
| 3D low-power (default) | 0.53 s | 13.1 s | 447 chars/s | 30.1 fps, p95 33.8 ms, 30,000 particles (quality 0.5) | 11,483 MiB |

- Measured in Quick mode with the brain tile. VRAM total 16,303 MiB; 1,610 MiB was in use before the test API started, so the peaks are mostly the model. Reply lengths differ, so compare throughput rather than full-reply time.
- GPU utilisation peaked at 92% in every mode. Throughput differs by under 5% between modes from a single run each, so no slowdown from the core can be shown.
- Degraded mode: during runs the low-power core drops to 30 fps and half the particles, then the quality governor climbs back to full (0.57 → 0.76 → 0.87 → 1.0) over about 40 s after the run ends.
- In the first T22 attempt, the very first request after a fresh gateway start took about 85 s to the first visible token and 85 s again in the latest run with no model loaded; warm-ups with the model already in memory took about 4 s. Warm first-token latency is under 1 s.

### Screenshots

| | |
|---|---|
| Idle, 1920×1080 | ![](phase2/1080p-home-idle.png) |
| Executing with one satellite | ![](phase2/1080p-home-executing.png) |
| Stopped | ![](phase2/1080p-home-stopped.png) |
| Disconnected (API killed) | ![](phase2/1080p-home-disconnected.png) |
| Conversation with formatted reply | ![](phase2/1080p-chat-formatted.png) |
| Agents (active runs; Agent Factory labelled Phase 5) | ![](phase2/1080p-agents.png) |
| Planned screen (Projects, Phase 6) | ![](phase2/1080p-projects.png) |
| Settings | ![](phase2/1080p-settings.png) |
| 150% scaling | ![](phase2/150pct-home.png) ![](phase2/150pct-settings.png) |
| Native 5120×1440, maximized | ![](phase2/native-5120x1440-home.png) |
| Ambient orb | ![](phase2/orb-idle.png) |

## Other Phase 2 requirements

| Requirement | Evidence |
|---|---|
| Original 3D, no movie assets | The brain is generated from formulas (`src/core/brain.ts`) and drawn with custom shaders; icons generated by `scripts/make_icons.py` |
| Unbuilt functions labelled, no inert controls | Projects, Tools, Workflows, Memory, Approvals show what they will do and the phase; nav marks them "not available yet"; Audio and Remote access cards in Settings; listening, speaking and approval core states are not shown because nothing produces them yet |
| Visible stop | Top-bar Stop, Ctrl+Shift+S, tray "Stop all runs"; `POST /v1/runs/stop-all` audited and emits `system.stopped` |
| Tray and orb | Tray menu (Show, Ambient orb, Stop all runs, Quit); orb is opt-in, always on top, transparent, draggable |
| Reduced motion and low power | Settings: follow Windows / reduced / full; 30/60 fps; low-power during runs (default on); 3D off entirely; frame stats in Settings and `desktop.log` |
| Pause when hidden | The frame ticker skips frames while `document.hidden` |

## Issues found and fixed during Phase 2

- **Message sent to the wrong conversation.** Creating a conversation is asynchronous; a message sent right after "New conversation" went to the previously selected one. Found by T22 (three prompts landed in one conversation). Sending now waits for a pending creation and uses refs for the target and the in-flight guard. Regression test in T02.
- **Ambient orb showed DISCONNECTED** while connected: it missed the one-time connection push. Windows now ask main for the current state on start.
- **Shader materials rebuilt every second.** Inline `args` arrays made React Three Fiber recreate all three materials on each re-render; they are memoized.
- **Cancelled reply showed "waiting for the model..."**; fixed.
- Accessibility: the message list was not keyboard-focusable; the Activity tablist contained a non-tab button; planned-screen labels used `aria-label` on a plain span. All fixed; axe is clean.
- `dev.ps1` treated Vite's bundle-size warning on stderr as a failure; the limit is raised for this local app.
- The harness originally used the owner's database and could pollute the conversation list; it now uses `void_test`. Test conversations created before that fix remain in the owner's `void` database (dated 24 Dec, 04:16–04:22 local, text `word0 word1 ...` and `[FIXTURE] echo`); they can now be deleted from the chat list.

## Changes after the owner's review (24 Dec 2026)

The owner did not approve the first version: replies repeated, one chat could not be scrolled while another replied, and the chat looked clunky.

**Repeating replies.** Replayed directly against Ollama, "hi, how are you?" sent three times gave three identical replies from qwen3:8b and qwen3:14b with reasoning off, with VOID's full system prompt and with a short one. The model copies its previous reply; OpenClaw is not the cause. What was tried:

| Setup (qwen3:8b) | Identical repeats | Canned help-desk lines |
|---|---|---|
| Repeat or presence penalties only, reasoning off | "hi" still identical 3 of 3 times | not counted |
| Style and repeat notes in the system prompt, reasoning on for repeats | 2 in 6 chats of 3 replies | not counted |
| Repeat note beside the message, style in the system prompt, Quick | 7 of 24 | 12 of 24 |
| Same, reasoning on | 0 of 24 | 2 of 24 |
| Style line and repeat note beside the message, reasoning on | 0 of 24 | 0 of 24 |

Shipped: reasoning by default, the last row's placement, and reasoning forced for a repeated message even in Quick. Quick alone passed the same comparison once (0 of 24) but copied a reply in a later live test with slightly different wording, so it is not relied on. Live test: `test_repeated_prompt_gets_fresh_replies`. These are small samples of short prompts; an 8b model can still be dull or wrong, and Deep (14b) answers better.

**Scrolling.** Every chat's events re-rendered the open one and forced it to the bottom. Each chat now depends only on its own events, follows output only while the reader is at the bottom, and remembers its position. T02 covers both cases.

**Long chats.** History loaded the oldest 1,000 events, so a long chat would have opened without its newest messages. The new history endpoint returns the newest and leaves out finished deltas.

**Chat redesign.** Formatted replies with highlighted code and copy, titles, search, pin, rename, delete, drafts per chat, reply modes, ask again, edit and send again, copy chat as Markdown, unread and replying markers, Ctrl+N and Ctrl+K.

**Token exposure.** A failing live test printed the stored gateway token in its traceback on this PC. The token was replaced and live tests now use throwaway tokens.

**Brain tile.** The owner disliked the abstract core and its place behind the chat, and asked for the JARVIS look from Age of Ultron as an interactive brain in a top-right tile. It is now an original gold hologram brain in that spirit; the film's own model is not copied (build spec, section 7). It can be dragged, zoomed and reset by mouse or keyboard. Six regions stand for real parts (chat, API, database, gateway, model, live events). Pulses follow the route each event took, repeat on the current step while a run waits, and use the run's colour. A list below shows runs with elapsed time and Stop, and each part's state. T02 covers placement, turning, zoom, reset and region details; unit tests cover the event-to-route mapping. Regions show which part of V.O.I.D. is working, not what happens inside the model.

## Known limits

- The first reply after a break or a change of model waits for the model to load: 83–107 s was measured for a cold load. The UI says so after 15 s. Models stay loaded for 30 minutes.
- "Ask again" adds a new turn; it does not replace the earlier answer.

- The harness opens visible windows and a tray icon for about a minute (T22: about four minutes). They ignore the real mouse, because stray clicks had changed earlier runs; T22 also checks that only its own submissions happened.
- Frame statistics cover 10 s windows, so a reply under 10 s contributes one EXECUTING window.
- Approval, listening and speaking states and per-agent satellites for worker teams arrive with Phases 3 and 5.

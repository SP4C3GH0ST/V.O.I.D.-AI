# Roadmap

What each phase adds, what it has to prove, and what was shown so far. A phase ends at a gate: its tests have passed, and the owner has looked at it. The evidence was written down when the gate was tested; the links lead to it in the history of this repository.

**Phases 0 to 7 and the updates H1 to H35 are on `main`. Phase 8 is being built.** "Pushed" means the code is on `main`; test results for each push are in [`PROGRESS.md`](PROGRESS.md). It does not by itself mean that the gate passed.

| Phase | Scope | Gate tests | Commit | Status |
|---|---|---|---|---|
| 0 | Looking at programs of others, compatibility tests, first decisions | Smoke demo | `bd1ad54` | **Gate passed** 2026-12-23. [Evidence](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/acceptance/phase0-spike.md) |
| 1 | FastAPI, Postgres, Electron, runtime adapter, policy broker | T01, T05, T12, T25 | `190d23f` | **Gate passed** 2026-12-24. [Evidence](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/acceptance/phase1.md) |
| 2 | 3D brain, main screens, orb | T02, T22 preliminary | `07b7cc5` | **Gate passed** 2026-12-24. [Evidence](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/acceptance/phase2.md) |
| 3 | Voice, Windows bridge, web, approvals | T03–T05, T11, T14, T17 | `57a9979`, `a0e91bb` | **Gate passed** 2026-12-24. [Evidence](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/acceptance/phase3.md). Extended since: conversations, face, research, voice recognition of the owner, low power, notifications |
| 4 | Memory (pgvector) and model routing | T12–T14, T18, T24 basic | `d007362` | **Built, review open.** T18 and T24 partial. [Evidence](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/acceptance/phase4.md) |
| 5 | Agent factory | T06, T07, T11, T18 | `73ff1e3` | **Built, review open.** T07 and T18 partial. [Evidence](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/acceptance/phase5.md) |
| 6 | Durable projects, scheduler, effect ledger | T08–T10, T19, T21, T24 | `eed5fd5` and later fixes | **Built, gate not fully passed.** T08, T10, T21 and T24 partial; T19 not run. [Evidence](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/acceptance/phase6.md) |
| 7 | Tool factory, sandbox, learned skills, evaluator | T11, T15–T18 | | **Built, review open.** [Evidence](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/acceptance/phase7.md) |
| — | Post-7 hardening (voice, browser URLs, research, icons) | Unit suites + notes | 25 Dec 2026 | **Pushed.** [Notes](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/acceptance/hardening-2026-12-25.md) |
| — | Post-7 hardening H1–H5 (voice stop, desktop, PC hands, general work, security) | Unit suites + notes | 28 Dec 2026 | **Pushed.** [Notes](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/acceptance/hardening-2026-12-28.md) |
| — | Post-7 hardening H8–H13 (personal split, projects, desktop, code checks) | Unit, database and desktop suites | 29 Dec 2026 | **Pushed.** [Notes](PROGRESS.md) |
| — | Post-7 hardening H14–H32 (conversation, tasks, PC control, install, voices, documents, Code, learning, any open model, pictures and videos, one list of models, quick answers first, fixed packages below OpenClaw) | Unit, database, desktop and live suites | 30 and 31 Dec 2026 | **Pushed.** [Notes](PROGRESS.md) |
| — | H33 Public release: review, three weak spots closed, licences of others and its own, film of the program, faster videos from a slow drive, thumbnails from the owner's photos, its own icon, a Windows setup program, the smallest PC measured | Unit, database, desktop | 1 and 2 Jan 2027 | **Pushed.** [Notes](PROGRESS.md) |
| 8 | H34 Updates from the window: now, on closing, or later, with the way back | Unit, interface, desktop, trial of the setup program | 2 Jan 2027 | **Pushed.** [Notes](PROGRESS.md) |
| 8 | H35 First release, 0.8.35: signed versions, newest models looked up, more commands refused, documents renewed | Unit, database, interface, desktop, trial of the setup program | 2 Jan 2027 | **Pushed.** [Notes](PROGRESS.md) |
| 8 | Phone access, installer, hardening | T20, T22–T25 | | **Being built.** A first installer came with H18, a Windows setup program with H33, updates with H34; phone access is not started |
| 9 | Polished avatar (optional) | | | Not started as a phase; an early talking face came with Phase 3 |

## Acceptance tests

Passed: an automated test or recorded check covers the whole requirement. Partial: only what is named was shown.

| Test | Requirement | Result | What is missing |
|---|---|---|---|
| T01 | Chat, reconnect, no duplicates | Passed | |
| T02 | 3D states match real events | Passed | |
| T03 | Local voice, mute, interruption, no hidden capture | Passed with recorded speech | The owner's own microphone and speaker |
| T04 | Notepad opened, written, verified | Passed | |
| T05 | File boundaries | Passed | |
| T06 | Agent factory accepts valid and rejects unsafe proposals | Passed | |
| T07 | Specialist survives a restart | Partial | Shown after reloading the desktop, not after restarting the API |
| T08 | Workflow graph | Partial | Cycles are rejected and steps run in order. Steps never run in parallel, so a parallel join is not shown |
| T09 | Crash recovery | Passed with a simulated dead worker | Killing the real process |
| T10 | Uncertain effects | Partial | They stop the run and are never repeated. There is no way yet to resolve one in the app |
| T11 | Stop | Passed for chat, agents, voice and sandbox containers | |
| T12 | No cloud in `local_only` | Passed | |
| T13 | Memory isolation | Passed | |
| T14 | Instructions inside web pages are not followed | Passed | |
| T15 | Tool factory | Passed | |
| T16 | Sandbox | Passed | |
| T17 | Approval changed, expired or replayed | Passed | Hash-bound tool activation also covered in Phase 7 |
| T18 | Retry and budget limits | Partial | Agent runs try once and have caps; failed sandbox never activates; no test of repeated failure across agents |
| T19 | Cited report from public sources | Not run | Only with the labelled test model |
| T20 | Phone access | Not started | Phase 8 |
| T21 | Schedules | Partial | No overlap and correct clock changes. A restart at the moment a run starts is not tested |
| T22 | Performance | Preliminary | Final measurement in Phase 8 |
| T23 | Installer | Partial | `Install VOID.cmd`, the Windows setup program and an update were tried on a PC with the programs in place. Not tried on a PC without them |
| T24 | Backup restored elsewhere | Partial | On 2 January 2027 a backup was restored into a separate database: all 19 tables had the same content. The files V.O.I.D. made are not part of a backup |
| T25 | A missing service is reported, not hidden | Passed | |

## What has to happen before Phase 6 can be called done

1. A real cited report by the local model, opened and checked (T19).
2. A backup that also holds the files V.O.I.D. made, and brings them back (T24). For the database this was shown on 2 January 2027.
3. Steps that run in parallel and join (T08), and a way to resolve an uncertain effect (T10).
4. The owner's review of Phases 4, 5 and 6.

The first plan named LangGraph for Phase 6. V.O.I.D. uses a small executor of its own instead; [`ARCHITECTURE.md`](ARCHITECTURE.md#why-it-runs-models-and-tasks-itself) says why.

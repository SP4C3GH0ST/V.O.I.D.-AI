# Roadmap

Phases follow [`VOID_BUILD_SPEC.md`](../VOID_BUILD_SPEC.md) §9. Each ends at a gate that needs evidence in [`acceptance/`](acceptance/) and the owner's approval.

**Phases 0 to 7 are pushed; hardening through 1 Jan 2027 is pushed; Phase 8 is next.** "Pushed" means the code is on `main`; test results for each push are in [`PROGRESS.md`](PROGRESS.md). It does not by itself mean that the gate passed.

| Phase | Scope | Gate tests | Commit | Status |
|---|---|---|---|---|
| 0 | Upstream audit, compatibility spike, ADRs | Smoke demo | `180032d` | **Gate passed** 2026-12-23. [Evidence](acceptance/phase0-spike.md) |
| 1 | FastAPI, Postgres, Electron, runtime adapter, policy broker | T01, T05, T12, T25 | `c61870c` | **Gate passed** 2026-12-24. [Evidence](acceptance/phase1.md) |
| 2 | 3D brain, main screens, orb | T02, T22 preliminary | `3c6f07b` | **Gate passed** 2026-12-24. [Evidence](acceptance/phase2.md) |
| 3 | Voice, Windows bridge, web, approvals | T03–T05, T11, T14, T17 | `3057c0e`, `5f25d31` | **Gate passed** 2026-12-24. [Evidence](acceptance/phase3.md). Extended since: conversations, face, research, voice recognition of the owner, low power, notifications |
| 4 | Memory (pgvector) and model routing | T12–T14, T18, T24 basic | `d768bf1` | **Built, review open.** T18 partial, T24 restore not run. [Evidence](acceptance/phase4.md) |
| 5 | Agent factory | T06, T07, T11, T18 | `95e58f8` | **Built, review open.** T07 and T18 partial. [Evidence](acceptance/phase5.md) |
| 6 | Durable projects, scheduler, effect ledger | T08–T10, T19, T21, T24 | `4f94093` and later fixes | **Built, gate not fully passed.** T08, T10 and T21 partial; T19 and T24 not run. [Evidence](acceptance/phase6.md) |
| 7 | Tool factory, sandbox, learned skills, evaluator | T11, T15–T18 | | **Built, review open.** [Evidence](acceptance/phase7.md) |
| — | Post-7 hardening (voice, browser URLs, research, icons) | Unit suites + notes | 25 Dec 2026 | **Pushed.** [Notes](acceptance/hardening-2026-12-25.md) |
| — | Post-7 hardening H1–H5 (voice stop, desktop, PC hands, general work, security) | Unit suites + notes | 28 Dec 2026 | **Pushed.** [Notes](acceptance/hardening-2026-12-28.md) |
| — | Post-7 hardening H8–H13 (personal split, projects, desktop, code checks) | Unit, database and desktop suites | 29 Dec 2026 | **Pushed.** [Notes](PROGRESS.md) |
| — | Post-7 hardening H14–H32 (conversation, tasks, PC control, install, voices, documents, Code, learning, any open model, pictures and videos, one list of models, quick answers first, fixed packages below OpenClaw) | Unit, database, desktop and live suites | 30 and 31 Dec 2026 | **Pushed.** [Notes](PROGRESS.md) |
| — | H33 Public release: review, three weak spots closed, licences of others and its own, film of the program, faster videos from a slow drive, thumbnails from the owner's photos, its own icon, a Windows setup program, the smallest PC measured | Unit, database, desktop | 1 and 2 Jan 2027 | **Pushed.** [Notes](PROGRESS.md) |
| 8 | Phone access, installer, hardening | T20, T22–T25 | | **Next.** A first installer came with H18, a Windows setup program with H33; phone access is not started |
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
| T23 | Installer | Partial | `Install VOID.cmd` and the Windows setup program were tried on a PC with the programs in place. Not tried on a PC without them |
| T24 | Backup restored elsewhere | Not run | `scripts/backup-db.ps1` makes backups; none has been restored |
| T25 | A missing service is reported, not hidden | Passed | |

## What has to happen before Phase 6 can be called done

1. A real cited report by the local model, opened and checked (T19).
2. A backup restored into a separate database, with checked contents (T24).
3. Steps that run in parallel and join (T08), and a way to resolve an uncertain effect (T10).
4. The owner's review of Phases 4, 5 and 6.

The spec names LangGraph for Phase 6; V.O.I.D. uses its own small executor instead ([ADR-002](adr/ADR-002-own-loop-and-executor.md)).

## Phase 1 entry conditions

- Reboot completed so WSL2 and Docker Desktop are usable (Postgres runs in Docker on loopback).
- ADR-001 approved (done).
- Standard local Windows test account: setup script ready (`scripts\setup-test-account.ps1`, owner-run elevated because the dev account is not an administrator). UFO stays disabled until the account exists.

## Phase 1 adapter notes carried from the spike

- Readiness: poll `session_status` via `/tools/invoke` for 200; `/v1/models` answers before the runtime is ready.
- Treat HTTP disconnect as "cancel requested"; confirm from session status.
- Add `plugins.allow` to load only the Ollama provider plugin.
- Budget ~3,750 prompt tokens of OpenClaw overhead per turn.

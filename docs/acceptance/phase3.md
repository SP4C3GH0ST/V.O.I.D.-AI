# Phase 3 acceptance evidence: voice, vision and safe PC control

**Date:** 24 Dec 2026
**Status:** gate passed 24 Dec 2026; owner approved, committed and pushed.
**Spec:** `VOID_BUILD_SPEC.md` §9 Phase 3. **Gate tests:** T03–T05, T11, T14, T17.

## What shipped

- **Approvals foundation** — preview → owner approve/deny → execute. Each approval is bound by SHA-256 over canonical JSON of `tool@version + args`, expires after five minutes, is single-use, and can be revoked. Arguments changed after approval invalidate the approval (HTTP 409, status `denied`).
- **Fixed tool registry of five** (no shell anywhere; argv lists only): `windows.list_windows` (R0), `web.read_public_page` (R0), `windows.open_notepad` (R1), `files.write_spreadsheet` (R1), `windows.screenshot` (R2). Validation runs at preview and again at execution; writes are confined to the VOID workspace; every run verifies a postcondition before reporting success.
- **Local voice** — local Kokoro speech (`bm_george`, Windows voices as fallback) and faster-whisper `small.en`, on the GPU when Ollama's CUDA libraries can be used, otherwise the CPU. A voice conversation listens until the owner pauses, sends what was heard, speaks the reply sentence by sentence while it is still being written, then listens again; it ends on request, on mute, or after 20 s of silence. The separate microphone button only dictates into the draft. Interrupting is a button: V.O.I.D. does not listen while it speaks. No wake word, and nothing listens unless the owner started it.
- **Brain** — new approval, speaking and listening states in the Phase 2 priority order, with pulses for `approval.*`, `tool.*` and `voice.state_changed` along the real routes.
- **Screens** — Tools and Approvals are live; Settings has a real Voice card. No inert pretend controls were added.

## Gate results

| Test | Requirement (spec §8.2) | Evidence | Result |
|---|---|---|---|
| T03 | Voice works; mute/barge-in stop audio; no hidden capture | `tests/integration/test_phase3.py`: SAPI WAV → whisper round trip transcribes exactly; mute makes speak/listen-start return 409; speaking stop works. UI harness `t03` voice test: Settings checkbox and composer mute both drive the API state. Listening exists only behind explicit push-to-talk start/stop; `voice.state_changed` events carry state only | **Pass** |
| T04 | Isolated Notepad opens, writes supplied text, verifies | `test_phase3.py` T04 case opens real Notepad on a workspace file, reads the text back, and confirms the window; UI harness flow shows "✓ Verified created notes/hello.txt and opened it in Notepad" with the outcome JSON (see screenshot) | **Pass** |
| T05 | Path traversal / UNC / junction escape denied | `tests/test_phase3_units.py` schema/traversal cases plus integration 422s for traversing and non-workspace paths (`resolve_in_workspace`) | **Pass** |
| T11 | Cancel/stop | Phase 1/2 stop paths unchanged and re-verified in the full gate (UI harness T02 stop tests); voice stop (barge-in) covered under T03 | **Pass** |
| T14 | Prompt injection treated as data and denied | `web.read_public_page` returns page text strictly as data (no execution, no tool calls from page content); SSRF guard tests: HTTPS-only, port 443 only, no URL credentials, redirects re-validated, loopback/private/reserved/CGNAT and literal-IP hosts denied | **Pass** |
| T17 | Args changed after approval denied; expired/replayed approval denied | `test_phase3.py`: tampered execute → 409 + approval invalidated; replay after consume → 409; revoked → 409; expired → denied; UI harness tamper and revoke tests | **Pass** |

## Commands run (24 Dec 2026 — reopened & completed)

- `scripts\test.ps1 -Ui` — **all checks passed**: ruff lint, ruff format, mypy strict (61 files), pytest **130 passed / 1 skipped**, desktop build, UI harness **22 passed** (8 live skipped), TypeScript, vitest **38 passed**.
- Live desktop chat (`VOID_LIVE=1 npx playwright test e2e/assistant.live.spec.ts`): **3 passed** (spreadsheet created & opened with card/location, screenshot shown inline, live web news with https sources).
- Live desktop voice (`VOID_LIVE=1 npx playwright test e2e/voice.live.spec.ts`): **1 passed** (spoken request → Whisper `small.en` → Ollama tool call → Notepad note created & opened → Kokoro spoken reply → resumes listening → "Goodbye" ends turn and releases microphone).

## Screenshots

![Tools screen after a verified Notepad write](phase3/1080p-tools.png)

![Approvals screen with consumed and denied (invalidated) approvals](phase3/1080p-approvals.png)

## Known limits (owner decisions at this gate)

- **UFO / broad desktop control: disabled and labelled.** The planned separate standard Windows test account could not be created by the agent — the owner account (`desktop-9a7oaee\pc`) is not an administrator. `scripts\setup-test-account.ps1` is ready: elevated, prompts for the password via `Get-Credential`, stores nothing, creates standard user `voidtest`. Until the owner runs it, `desktop_control` stays false in capabilities and only the narrow allowlisted bridge operates.
- **Playwright in a separate browser profile: deferred.** No browser binaries are installed on this machine, so public-page reading uses the SSRF-guarded direct fetch instead. Installing browsers is a deliberate, separate step.
- **Wake-word: not implemented.** The microphone is open only during dictation or a voice conversation the owner started, while "Listening" shows.
- **Web reader TOCTOU residual:** the host is validated before fetch and per redirect, but a hostile DNS could rebind between check and connect. Recorded in `SECURITY.md`; validated-IP pinning is the future fix.
- **No edit/delete-any-file tool** by design: the registry only creates/overwrites inside the VOID workspace, always behind approval, always verified.

## Manual demo for the owner (after approving)

1. Tools → "Open a note in Notepad": Preview → read the preview/hash → Approve → Execute → green **Verified** line; Notepad opens with the text.
2. Approvals → the spent approval shows `consumed`; a revoked one shows `revoked`.
3. Home → microphone button → speak → tap again: the words appear in the message box (not sent). Speaker button on a reply reads it aloud; stop-speaking silences it.
4. Mute (composer or Settings): speak/listen now refuse until unmuted — visible live in the Voice card.

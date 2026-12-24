# Requirements map (F01–F20)

Source: [`VOID_BUILD_SPEC.md`](../VOID_BUILD_SPEC.md) §1.1. Status reflects evidence, not intent. "Verified basis" means an upstream capability the requirement depends on was demonstrated in Phase 0; no VOID feature exists yet.

| ID | Requirement | Phase | Phase 0 status | Acceptance tests |
|---|---|---|---|---|
| F01 | Natural language interaction | 1 | Verified basis: OpenClaw chat, streaming, sessions, disconnect-cancel | T01 |
| F02 | Reactive 3D identity | 2, 9 | Verified basis: original particle core renders at 30–240 fps under inference | T02, T22 |
| F03 | Voice | 3 | Local Kokoro speech (`bm_george`, Windows voices as fallback) and faster-whisper `large-v3-turbo`, on the GPU when Ollama's CUDA libraries can be used, otherwise the CPU; hands-free turns, streamed speech, mute and interrupt button verified. Interrupting by voice works with simulated echo and is not yet measured on real speakers. A wake word is not implemented | T03 |
| F04 | Computer perception | 3 | Phase 3: `windows.screenshot` (whole screen into workspace; only size/metadata returned, image never leaves the PC) and `web.read_public_page` text-as-data. No general vision model yet | T04, T14 |
| F05 | Windows control | 3 | Phase 3: narrow allowlisted bridge shipped (list windows, open Notepad, workspace-confined writes, verified postconditions). UFO still disabled — needs the separate standard account (setup script ready, owner-run) | T04, T05, T11 |
| F06 | Web and research | 3, 6 | Phase 3: `web.read_public_page` — HTTPS-only, port 443, SSRF-guarded (globally-routed IPs only, re-validated per redirect), 512 KB cap, HTML→text. Playwright separate-profile browsing deferred (no browser binaries installed) | T14, T19 |
| F07 | Dynamic agent factory | 5 | Model-driven spawn failed with local models; VOID-driven runs planned | T06, T07 |
| F08 | Process factory | 6 | Not started | T08 |
| F09 | Tool factory | 7 | Not started; Docker installed, engine pending reboot | T15, T16 |
| F10 | Persistent personal intelligence | 4 | Not started | T13 |
| F11 | Shared intelligence | 4 | Not started | T13 |
| F12 | Hybrid intelligence | 4 | Local-only verified; no cloud providers configured | T12, T18 |
| F13 | Continuous projects | 6 | Not started | T09, T10 |
| F14 | Background execution | 6 | Not started | T21 |
| F15 | Self-evaluation | 7 | Not started | T15, T18 |
| F16 | Remote access | 8 | Not started | T20 |
| F17 | Research and deliverables | 6 | Not started | T19 |
| F18 | Control centre | 2 | Not started | T02 |
| F19 | Installer and maintenance | 8 | Not started | T23, T24 |
| F20 | Privacy and security | all | Gateway loopback + token + tool denial verified | T05, T11–T17, T20 |

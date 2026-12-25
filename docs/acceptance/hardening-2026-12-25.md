# Hardening acceptance notes (25 Dec 2026)

Not a numbered roadmap phase. Documents post–Phase 7 fixes that land on `main` with Phases 0–7.

Spec touchpoints: Phase 3 voice/PC control, Phase 4–6 chat as control plane, honesty and tool verification.

## Criteria

| Criterion | What was fixed | How checked |
|---|---|---|
| Self-hearing | Mic echo no longer transcribed as owner speech; barge-in requires owner voiceprint + AEC residual | Unit: `test_asr_clean`, `test_voice_duck`, `test_voice_turns`; live owner setup still required |
| Mid-sentence listen | Longer end-silence and unfinished-clause waits | `void/voice/asr.py`, `voice_service._hear` |
| Deep research abort | No TTS during lookups; cancel no longer mid-`read_page` from false barge | `services/api/runs.py`; manual Deep turns |
| YouTube / Google open | Full `/results`, `/watch`, Music and Google search URLs kept; Chrome loop removed | `tests/test_apps.py`; `void/control/apps.py` |
| Spoken honesty | No invented “video playing” / “Chrome opened” without verified tools | `persona.py`, `assistant.py` RULES, `intent.py` nudge |
| Icons | Full brain contained in favicon/taskbar (margin fit) | `scripts/make_mesh_icon.py`, `make_taskbar_icon.py`; shortcut rewrite |
| Pin / AUMID | Desktop shortcut launches VOID with `VOID.Desktop` | `scripts/make-shortcut.ps1`, `launch.ps1` |

## Out of scope

- Clicking play inside an already-open YouTube page (no in-browser automation).
- Phase 8 phone / installer.
- Full `scripts\test.ps1 -Ui` re-run on this commit (unit suites for apps/voice updated; owner should run the full gate before calling Phase 6 “done”).

## Owner follow-ups

1. Settings → **Teach my voice again** (wipe + full passage + quiet while VOID speaks).
2. Ask: *Open YouTube and show me a video about quantum physics* — expect a results or watch URL, not homepage-only.
3. Unpin stale Electron pins; pin from the desktop **V.O.I.D.** shortcut if the taskbar icon is wrong.

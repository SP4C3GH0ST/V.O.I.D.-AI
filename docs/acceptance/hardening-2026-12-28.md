# Hardening acceptance notes (28 Dec 2026)

Not a numbered roadmap phase. Post–Phase 7 work that lands on `main` after the 25 Dec hardening. Phase 8 (phone access, installer) is still next.

Spec touchpoints: Phase 3 PC control and honesty, Phase 5 specialist tool limits, Phase 2 desktop framing.

## Hierarchy

| Patch | Parent | What landed |
|---|---|---|
| H1 Voice | Phase 3 | Stop-word spotting while VOID speaks; barge-in and echo changes |
| H2 Desktop | Phase 2 | Permissions and IDE screens, app menu, maximize-aware Brain and Persona framing |
| H3 PC hands | Phase 3 | Screen look/click, Chrome control, GREENTEK, volume, Steam, Edge, window tidy |
| H4 General work | Phase 3 + Phase 5 | `run_python`, `run_shell`, `download_file`, `view_image`; screen proof before a success claim |
| H5 Security | Phase 5 + Phase 3 | Shell and screen tools refused to specialists; public HTTPS downloads; images stay inside the workspace; child processes do not inherit VOID secrets |

## Criteria

| Criterion | What changed | How checked |
|---|---|---|
| App tasks are worked out, not scripted per app | No Macro Deck helper. VOID looks, reads files, downloads or draws art, then checks the screen | Code review of `assistant.py` RULES; `tests/test_workbench.py` |
| A click is not success | After screen or code work, a fresh screenshot must show the request done, or VOID says what is still wrong | `assistant.py` screen proof |
| Specialists cannot drive the PC | `run_python`, `run_shell`, `download_file`, `view_image`, `run_script`, screen, lighting, and close tools are absent from `KNOWN_TOOLS` | `tests/test_workbench.py` |
| Downloads | HTTPS only, public addresses only, redirects re-checked, link must already be known this turn, 40 MB cap | `tests/test_workbench.py` |
| Image view | Relative path under the work folder only | `tests/test_workbench.py` |
| Secrets | Child processes get an allowlisted environment; `VOID_*` and cloud keys are absent | `tests/test_workbench.py` |
| Private turns | After notification text is read, shell, code, downloads, and screen tools are refused | `tests/test_workbench.py` |
| Maximized framing | Brain and Persona zoom 1.0 when maximized; compact window unchanged | `NeuralCore.tsx`, `PersonCore.tsx` |

## Dependency and GitHub scan (28 Dec 2026)

- `npm audit --omit=dev`: 0 vulnerabilities (desktop and repo root).
- `pip-audit` against `uv export` of the lockfile: one moderate finding, Pillow 13.0.0 `CVE-2026-137940` (ImageMath divide/modulo can crash on a crafted mode-I TIFF). Patched Pillow 13.1.0 is scheduled for 2 Jan 2027 and is not on PyPI yet. VOID does not call `ImageMath`. Upgrade when 13.1.0 is released.
- GitHub Dependabot alerts, code scanning, and secret scanning are **disabled** on `SP4C3GH0ST/V.O.I.D.-AI`. The token can read the repo but cannot turn those features on. Local scans above were used instead.
- Not committed: `.run/` screenshots, `worker-log.md`, scratch PNGs.

## Out of scope

- Phase 8 phone / installer.
- Full `scripts\test.ps1 -Ui` gate.
- Live proof that a local model finishes a Macro Deck tile edit on its own. The blank ChatGPT tile was left for VOID to edit.
- Known unit failure, unchanged by this work: `tests/test_toolbox.py::test_webpage_ask_writes_html_even_if_the_model_sends_python`.

## Owner follow-ups

1. In the GitHub repo settings, turn on Dependabot alerts, secret scanning, and code scanning if you want GitHub to keep watching after this push.
2. Ask VOID in chat to edit the ChatGPT tile. Do not expect a pre-written tile script.

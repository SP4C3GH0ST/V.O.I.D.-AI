# Security baseline

Normative rules are in [`VOID_BUILD_SPEC.md`](../VOID_BUILD_SPEC.md) §8. This file records what is enforced today and the known gaps.

## Enforced in Phase 0 spike configuration

| Control | Setting | Verified |
|---|---|---|
| Gateway bind | `gateway.bind: "loopback"`, port 18789 | Listener on 127.0.0.1 only |
| Gateway auth | Token, 256-bit random per run, never written to the repo | Unauthenticated request → 401 |
| Host tools | `tools.profile: "minimal"`; deny `group:runtime`, `group:fs`, `group:ui`, `group:automation`, `group:nodes`, `browser`, `sessions_send`; `exec.security: "deny"`; `elevated.enabled: false` | `exec`, `write`, `apply_patch`, `browser`, `computer` → 404 |
| Browser, terminal, discovery | `browser.enabled: false`, `gateway.terminal.enabled: false`, mDNS off, channels skipped | Config validated |
| Cloud egress | Only the local Ollama provider configured | No cloud keys exist |
| Model storage | `E:\ollama-models`, user scope | — |

## Known risks

| Risk | Severity | Mitigation / owner decision |
|---|---|---|
| OpenClaw gateway token is owner-equivalent on HTTP | High | Keep it in Windows Credential Manager; pass only to backend and child process (Phase 1) |
| 17 OpenClaw plugins load by default, including `cua-computer`, `file-transfer`, `github` | Medium | Tools unreachable under deny list; add `plugins.allow` in Phase 1 |
| `/tools/invoke` has no approval prompt | Medium | All host-effect tools denied; VOID broker owns effects |
| UFO confirmation depends on the model labelling actions | High | UFO disabled; only in an isolated account/VM with whole-task approval |
| Local models mis-select tools | Medium | VOID creates workers deterministically; model spawn denied |
| AIRI default avatars and Live2D/Spine runtimes are not MIT | Legal | Do not ship; original procedural core only |
| Spike state (`spikes/.openclaw-state`) contains session transcripts of synthetic prompts | Low | Git-ignored; deletable |

## Reporting

Personal project; record findings in `docs/PROGRESS.md` and fix before the next gate.

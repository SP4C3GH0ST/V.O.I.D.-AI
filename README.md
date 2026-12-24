# V.O.I.D. — Virtual Orchestration Intelligence Daemon

A local-first Windows personal intelligence environment: chat and voice, a reactive 3D identity, agents and workflows that persist across restarts, and every side effect gated by owner-approved policy.

**Status:** Phase 1 (runnable foundation) is complete: a desktop chat with a local model through OpenClaw, an authenticated loopback API and a default-deny policy core. Phase 2 (3D neural core, primary screens, tray and ambient orb) is built and awaiting gate review.

- Build specification: [`VOID_BUILD_SPEC.md`](VOID_BUILD_SPEC.md)
- Progress and next steps: [`docs/PROGRESS.md`](docs/PROGRESS.md)
- Runtime decision: [`docs/adr/ADR-001-runtime.md`](docs/adr/ADR-001-runtime.md)
- Evidence: [Phase 0](docs/acceptance/phase0-spike.md), [Phase 1](docs/acceptance/phase1.md), [Phase 2](docs/acceptance/phase2.md)
- Operations and troubleshooting: [`docs/OPERATIONS.md`](docs/OPERATIONS.md)

## Run

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\setup.ps1   # once
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1     # start V.O.I.D.
```

Requires Windows 11, Node 26.15+, uv, Docker Desktop, Ollama with `gemma4:12b`, and an NVIDIA GPU. See [`docs/OPERATIONS.md`](docs/OPERATIONS.md).

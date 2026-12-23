# V.O.I.D. — Virtual Orchestration Intelligence Daemon

A local-first Windows personal intelligence environment: chat and voice, a reactive 3D identity, agents and workflows that persist across restarts, and every side effect gated by owner-approved policy.

**Status:** Phase 0 (research and compatibility spike) is complete and approved. Phase 1 is next. There is no application to run yet.

- Build specification: [`VOID_BUILD_SPEC.md`](VOID_BUILD_SPEC.md)
- Progress and next steps: [`docs/PROGRESS.md`](docs/PROGRESS.md)
- Runtime decision: [`docs/adr/ADR-001-runtime.md`](docs/adr/ADR-001-runtime.md)
- Phase 0 evidence: [`docs/acceptance/phase0-spike.md`](docs/acceptance/phase0-spike.md)
- Operations and smoke test: [`docs/OPERATIONS.md`](docs/OPERATIONS.md)

## Quick check

```powershell
powershell -ExecutionPolicy RemoteSigned -File .\scripts\phase0-smoke.ps1
```

Requires Node 26.15+, uv, Ollama with `qwen3:8b`, and an NVIDIA GPU. See [`docs/OPERATIONS.md`](docs/OPERATIONS.md).

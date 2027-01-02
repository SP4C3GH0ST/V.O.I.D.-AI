# Phase 4 acceptance: memory and model routing

Recorded retrospectively at commit `d007362` (24 Dec 2026), which passed: pytest 142 passed / 1 skipped, UI harness 23 passed / 9 skipped, vitest 40, TypeScript clean. Live voice/chat were NOT RUN for this phase.

Spec reference: `VOID_BUILD_SPEC.md` Phase 4 (canonical pgvector memory, scopes and grants, model router with privacy modes).

| Criterion | Evidence | Result |
|---|---|---|
| Memory CRUD with scopes and grants | `tests/test_memory_and_router.py::test_pgvector_memory_crud_scopes_grants_and_secret_rejection`; Memory screen in the UI harness | PASS |
| Secret-looking content blocked | `looks_like_secret` unit tests (passwords, API keys, private keys) | PASS |
| Router privacy (`local_only` blocks cloud, no fallback) | `test_router_blocks_cloud_in_local_only_mode_with_no_fallback`, including the low-VRAM case | PASS |
| VRAM/cost-aware routing | Router unit tests | PASS |
| Ollama reachable after reboot | `scripts/lib.ps1` `Start-OllamaIfNeeded` + launcher splash wait (owner-reported bug, fixed in `d007362`). A cold-boot timing measurement was NOT RUN | PARTIAL |

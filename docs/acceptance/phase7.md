# Phase 7 acceptance: tool factory, sandbox, skills, evaluator

Gate: `scripts\test.ps1` — all green (ruff; mypy strict, 104 files; pytest 249 passed / 1 skipped; TypeScript clean; vitest 40).

Spec reference: `VOID_BUILD_SPEC.md` Phase 7 (missing-capability detector, versioned tool proposals, Docker-isolated generate/test, content hashes, activation/rollback, deterministic evaluator, learned skill drafts). Gate tests **T15–T18** and **T11** (sandbox).

| Criterion | Evidence | Result |
|---|---|---|
| T15 — Tool factory | Propose `csv.summarize` → sandbox adversarial suite → draft denied on execute → activate with `content_hash` → run → propose v2 → rollback to prior version (`test_t15_propose_activate_execute_rollback`) | PASS |
| T16 — Sandbox | Host path read, credential env, outbound network blocked inside `--network=none` container (`test_t16_sandbox_blocks_host_network_credentials`) | PASS |
| T17 — Hash-bound activation | Activate with wrong `content_hash` → 409; correct hash binds activation (`test_t15_…`) | PASS |
| T18 — Failed sandbox never activates | Forced sandbox failure stores `failed`; activate → 409 (`test_t18_failed_sandbox_does_not_activate`) | PASS |
| T11 — Stop-all kills sandbox | `POST /v1/runs/stop-all` removes in-flight sandbox job and force-removes its container (`test_t11_stop_all_kills_sandbox_container`) | PASS |
| Factory validation | Unknown templates, network capabilities, path escapes, secrets rejected (`tests/test_phase7_units.py`) | PASS |
| Static scan | Demo tool clean; `subprocess`/`socket`/`ctypes`/credential env banned | PASS |
| Evaluator | Deterministic checks; model notes cannot override failure; skill drafts refuse policy/auth steps | PASS |
| Desktop Tools screen | Factory catalog, propose, report, Activate/Rollback, execute active tool (`Tools.tsx` + bridge channels) | Built |
| Skills | Successful factory run drafts a skill candidate; owner activates via `/v1/skills/{id}/activate` | PASS (draft path) |

**Out of scope this phase:** OpenHands worker, Phase 8 mobile/installer, letting generated tools edit VOID source/credentials/policy.

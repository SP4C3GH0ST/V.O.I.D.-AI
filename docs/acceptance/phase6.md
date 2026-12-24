# Phase 6 acceptance: process factory and durable background projects

Verified on 24 Dec 2026: ruff lint/format clean; mypy strict clean (80 files); pytest 181 passed / 1 skipped; desktop build, TypeScript, and vitest 40/40 clean; Playwright `e2e/projects.spec.ts` passed (including axe accessibility checks). Live voice/chat NOT RUN this phase (voice/chat runtime unchanged).

Spec reference: `VOID_BUILD_SPEC.md` Phase 6 (validated DAG plans, task state machine, PostgreSQL worker leases, durable checkpoints, separate effect ledger, approval interrupts, single durable scheduler, restart recovery).

| Criterion | Evidence | Result |
|---|---|---|
| Validated DAG + cycle/secret rejection | `tests/test_project_dag.py` (`validate_dag`, topological order, cycle/self-loop/unknown-node/secret rejection) | PASS |
| T08–T10 — multi-agent cited report with owner approval interrupt & real artifact | `tests/integration/test_phase6_projects.py::test_demo_report_approval_interrupt_artifact_and_effect_ledger` + `apps/desktop/e2e/projects.spec.ts` | PASS |
| T19 — kill/restart recovery from confirmed checkpoint | `test_crash_recovery_resumes_from_checkpoint_without_rerun_or_double_send`: expired worker lease reclaimed on startup; completed `research` checkpoint NOT re-executed (`attempts == 1`, saved output preserved) | PASS |
| T21 — effect ledger prevents double sends & never auto-retries uncertain effects | `test_uncertain_effect_never_auto_retries`: `UNCERTAIN` effect fails closed on resume with no retry and no duplicate artifact | PASS |
| T24 — single durable scheduler with DST/timezones & overlap prevention | `test_next_weekly_run_handles_dst_and_invalid_timezone` (spring-forward EDT verified) + `test_scheduler_prevents_overlapping_runs` | PASS |
| Live-model end-to-end cited report quality | Tested with labelled fixture runtime in integration/e2e; live Ollama multi-step report quality NOT RUN | NOT RUN |

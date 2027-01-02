# Phase 6 acceptance: background projects

**Status: built and pushed; the gate has not fully passed.** T19 was not run, and T08, T10, T21 and, since January 2027, T24 are partial.

**Correction, 24 December 2026:** the first version of this page gave several tests the wrong numbers: crash recovery was listed as T19, uncertain effects as T21 and the scheduler as T24. That made the phase look complete. The numbers below follow `VOID_BUILD_SPEC.md` §8.2.

Test run: ruff, mypy, pytest 216 passed / 1 skipped, desktop build, TypeScript, vitest 40, UI harness 26 passed.

| Test | Evidence | Result |
|---|---|---|
| T08 graph | `tests/test_project_dag.py`: order, cycles, unknown steps, secrets. `test_demo_report_approval_interrupt_artifact_and_effect_ledger`: five steps with the owner's approval and a real file. Steps run one at a time, so no parallel research | PARTIAL |
| T09 crash recovery | `test_crash_recovery_resumes_from_checkpoint_without_rerun_or_double_send`: the finished step is not repeated. `test_closing_void_keeps_a_run_which_goes_on_at_the_next_start`. `test_a_long_step_keeps_its_lease_and_a_dead_worker_is_replaced_while_running`. The worker's death is simulated in the database; the process itself was not killed | PASS, simulated |
| T10 uncertain effect | `test_uncertain_effect_never_auto_retries`: the run stops and nothing is repeated. The owner cannot yet resolve it in the app | PARTIAL |
| T19 cited report | Only with the labelled test model | NOT RUN |
| T21 schedules | `test_next_weekly_run_handles_dst_and_invalid_timezone`, `test_scheduler_prevents_overlapping_runs`, `test_a_schedule_can_be_listed_and_turned_off`; UI harness `projects.spec.ts`. A restart at the moment a run starts is not tested | PARTIAL |
| T24 backup restore | `scripts/backup-db.ps1` writes backups; no restore was tried. Added on 2 January 2027: one was restored into a separate database, and all 19 tables had the same content. Files that V.O.I.D. made are not in a backup | NOT RUN then, PARTIAL since |

## Faults fixed after the first version

- Closing V.O.I.D. marked running projects as cancelled. They now keep their state and go on at the next start.
- Abandoned runs were found only at startup. They are now looked for every 15 seconds.
- The 30-second lease was not renewed during a step, which can take 5 minutes. It is now renewed every 10 seconds, and a worker that has lost its lease stops.
- A step cut off by a restart counted as a failed attempt. It no longer does.
- Weekly schedules could be created in the app but not seen or turned off. The Projects screen now does both.

- A task the owner started asked for approval again and stayed "ready to run" after it ran (H15). It now runs to the end, and `test_dialogue.py` and `projects.spec.ts` check that.
- Every save format was written three times with the same text (H15).

## Still open

- `agent_id` on a step and `autostart` on a project are stored but have no effect.
- LangGraph is not used, although the spec names it: [ADR-002](../adr/ADR-002-own-loop-and-executor.md).

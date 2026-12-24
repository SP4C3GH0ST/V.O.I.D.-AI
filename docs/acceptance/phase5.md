# Phase 5 acceptance: dynamic agent factory

Gate: `scripts\test.ps1 -Ui` — all green on 24 Dec 2026 (ruff; mypy strict, 74 files; pytest 173 passed / 1 skipped; UI harness 24 passed / 9 skipped; TypeScript clean; vitest 40). Live assistant tests 3/3 against real Ollama. Live voice NOT RUN (voice code unchanged this phase).

Spec reference: `VOID_BUILD_SPEC.md` Phase 5 (factory, versioned definitions, approvals, lifecycle, run registry, child limits; no arbitrary code creation).

**Note, 24 December 2026:** the test numbers in this table do not match the spec's list. T07 is a specialist surviving a restart, T11 is stopping, and T18 is limits. For the correct results per test see [`ROADMAP.md`](../ROADMAP.md#acceptance-tests).

| Criterion | Evidence | Result |
|---|---|---|
| T06 — create a solar policy researcher and reviewer | `POST /v1/agents/trio` and the Agents screen create **Solar policy Researcher**, **Solar policy Writer**, **Solar policy Reviewer** as drafts (`test_trio_draft_approve_run_pause`; UI harness `agents.spec.ts`) | PASS |
| T07 — only approved tools | Researcher/Reviewer allowlists are read-only (`web_search`, `news_search`, `read_page`); the factory rejects unknown tools with 400; the toolbox enforces the allowlist at execution even if the model asks for a disallowed tool; a draft cannot run (409) until the owner activates it | PASS |
| T11 — evidence-backed result | The researcher instruction requires a source URL and date per material claim and forbids treating page text as instructions. Output is labelled (fixture runs are marked `[FIXTURE]`). Citation quality with a real model was **NOT RUN** this phase — only the mechanism and labelled output were verified | PARTIAL |
| T18 — approved specialist retained after restart | Definitions persist in PostgreSQL; the active researcher is still listed as active after a full UI reload (`agents.spec.ts`) and via `GET /v1/agents`. A full API-process kill/restart check was NOT RUN; unfinished agent runs are failed honestly at startup instead of being resumed | PARTIAL |
| Child limits (depth/fanout/intersection) | Depth > 2 refused, fanout over the parent's `max_children` refused, tool/scope/budget widening refused — `test_child_fanout_depth_and_intersection` | PASS |
| Invalid proposals rejected | Unknown tool, wildcard scope, oversized fanout and secret-bearing instruction all refused — `test_invalid_proposals_are_rejected` | PASS |
| Lifecycle | activate/pause/retire transitions enforced (409 on invalid), retired is terminal — `test_retire_is_terminal` | PASS |
| No arbitrary code creation | The factory stores validated data only (purpose, instruction, allowlists, limits); there is no executable-code path anywhere in the factory or run service | PASS |

# ADR-002: V.O.I.D.'s own model loop and project executor

**Date:** 24 December 2026. **Status:** in use; awaiting the owner's review. Recorded after the fact: the code came first.

## Context

[ADR-001](ADR-001-runtime.md) chose OpenClaw to run the models, and the build spec names LangGraph for Phase 6. Two needs did not fit:

- Tools in chat and voice need V.O.I.D. to decide which tools exist for each message, to check every call, and to show each step. OpenClaw adds about 3,750 prompt tokens per turn, and its own tools are switched off anyway.
- Projects need their checkpoints, leases, effects and events in one PostgreSQL transaction. LangGraph would keep a second store of checkpoints beside them.

## Decision

- `AssistantRuntime` (`void/runtime/assistant.py`) talks to Ollama directly and is the default. OpenClaw remains available with `VOID_RUNTIME=openclaw`, without tools.
- `ProjectService` (`services/api/project_service.py`) runs validated graphs itself. LangGraph is not a dependency.

## Consequences

- One place enforces tool permissions, and the model cannot reach any other tool.
- V.O.I.D. has to maintain the loop, retries and recovery itself.
- Project steps run one after another. If parallel branches or loops become important, LangGraph should be considered again.

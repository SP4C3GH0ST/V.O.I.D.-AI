"""Typed VOID contracts shared by the API, persistence and runtime layers (spec section 5)."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = 1


def utcnow() -> datetime:
    return datetime.now(UTC)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def terminal(self) -> bool:
        return self in (RunStatus.SUCCEEDED, RunStatus.FAILED, RunStatus.CANCELLED)


class EventType(StrEnum):
    CONVERSATION_USER_SUBMITTED = "conversation.user_submitted"
    MODEL_STREAM_DELTA = "model.stream.delta"
    MODEL_STREAM_COMPLETED = "model.stream.completed"
    RUN_STATE_CHANGED = "run.state.changed"
    SYSTEM_DEGRADED = "system.degraded"
    SYSTEM_STOPPED = "system.stopped"


class Sensitivity(StrEnum):
    PUBLIC = "public"
    PRIVATE = "private"


class Conversation(Strict):
    id: UUID
    principal_id: str
    runtime_session_ref: str
    title: str | None = None
    pinned: bool = False
    created_at: datetime
    updated_at: datetime


class Run(Strict):
    id: UUID
    conversation_id: UUID
    status: RunStatus
    model: str
    runtime: str
    error: str | None = None
    usage: dict[str, Any] | None = None
    created_at: datetime
    started_at: datetime | None = None
    ended_at: datetime | None = None


class Event(Strict):
    schema_version: int = SCHEMA_VERSION
    seq: int
    id: UUID
    timestamp: datetime
    type: EventType
    actor: str
    correlation_id: UUID | None = None
    conversation_id: UUID | None = None
    run_id: UUID | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    sensitivity: Sensitivity = Sensitivity.PRIVATE


class PolicyDecisionKind(StrEnum):
    ALLOW = "allow"
    DENY = "deny"


class AuditRecord(Strict):
    id: UUID = Field(default_factory=uuid4)
    timestamp: datetime = Field(default_factory=utcnow)
    actor: str
    action: str
    scope: str
    policy_decision: PolicyDecisionKind
    result: Literal["ok", "error", "denied"]
    redacted_summary: str


class ComponentHealth(Strict):
    name: str
    status: Literal["ok", "degraded", "down", "disabled"]
    detail: str | None = None


class Health(Strict):
    status: Literal["ok", "degraded"]
    components: list[ComponentHealth]


class Capability(Strict):
    name: str
    available: bool
    reason: str | None = None
    version: str | None = None


class Capabilities(Strict):
    runtime: str
    runtime_is_fixture: bool
    privacy_mode: str
    default_model: str
    allowed_models: list[str]
    items: list[Capability]

"""SQLAlchemy tables. PostgreSQL is the canonical store for VOID-owned state."""

from __future__ import annotations

from datetime import datetime
from typing import Any, ClassVar
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    type_annotation_map: ClassVar[dict[Any, Any]] = {
        dict[str, Any]: JSONB,
        list[str]: JSONB,
        datetime: DateTime(timezone=True),
    }


class ConversationRow(Base):
    __tablename__ = "conversations"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    principal_id: Mapped[str] = mapped_column(String(128))
    runtime_session_ref: Mapped[str] = mapped_column(String(256), unique=True)
    title: Mapped[str | None] = mapped_column(String(120))
    pinned: Mapped[bool] = mapped_column(server_default=false())
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]


class RunRow(Base):
    __tablename__ = "runs"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(128))
    runtime: Mapped[str] = mapped_column(String(32))
    error: Mapped[str | None] = mapped_column(Text)
    usage: Mapped[dict[str, Any] | None]
    created_at: Mapped[datetime]
    started_at: Mapped[datetime | None]
    ended_at: Mapped[datetime | None]

    __table_args__ = (Index("ix_runs_conversation", "conversation_id"), Index("ix_runs_status", "status"))


class EventRow(Base):
    __tablename__ = "events"

    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    id: Mapped[UUID] = mapped_column(unique=True)
    schema_version: Mapped[int]
    timestamp: Mapped[datetime]
    type: Mapped[str] = mapped_column(String(64))
    actor: Mapped[str] = mapped_column(String(128))
    correlation_id: Mapped[UUID | None]
    conversation_id: Mapped[UUID | None] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    run_id: Mapped[UUID | None] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    payload: Mapped[dict[str, Any]]
    sensitivity: Mapped[str] = mapped_column(String(16))

    __table_args__ = (Index("ix_events_conversation_seq", "conversation_id", "seq"),)


class ApprovalRow(Base):
    __tablename__ = "approvals"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    principal_id: Mapped[str] = mapped_column(String(128))
    tool: Mapped[str] = mapped_column(String(64))
    tool_version: Mapped[int] = mapped_column(Integer)
    args: Mapped[dict[str, Any]]
    args_hash: Mapped[str] = mapped_column(String(64))
    preview: Mapped[str] = mapped_column(Text)
    risk: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime]
    decided_at: Mapped[datetime | None]
    executed_at: Mapped[datetime | None]

    __table_args__ = (Index("ix_approvals_principal_status", "principal_id", "status"),)


class AuditRow(Base):
    __tablename__ = "audit_records"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    timestamp: Mapped[datetime]
    actor: Mapped[str] = mapped_column(String(128))
    action: Mapped[str] = mapped_column(String(64))
    scope: Mapped[str] = mapped_column(String(256))
    policy_decision: Mapped[str] = mapped_column(String(16))
    result: Mapped[str] = mapped_column(String(16))
    redacted_summary: Mapped[str] = mapped_column(Text)

    __table_args__ = (Index("ix_audit_timestamp", "timestamp"),)


class AgentDefinitionRow(Base):
    """One immutable version of a specialist definition. Status moves; content never changes."""

    __tablename__ = "agent_definitions"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    principal_id: Mapped[str] = mapped_column(String(128))
    name: Mapped[str] = mapped_column(String(80))
    version: Mapped[int] = mapped_column(Integer)
    purpose: Mapped[str] = mapped_column(Text)
    instruction: Mapped[str] = mapped_column(Text)
    model_policy_id: Mapped[str] = mapped_column(String(128))
    model: Mapped[str] = mapped_column(String(128))
    tool_allowlist: Mapped[list[str]]
    memory_scopes: Mapped[list[str]]
    timeout_seconds: Mapped[int] = mapped_column(Integer)
    max_steps: Mapped[int] = mapped_column(Integer)
    max_children: Mapped[int] = mapped_column(Integer)
    cost_budget_usd: Mapped[float] = mapped_column()
    lifecycle: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    created_by: Mapped[str] = mapped_column(String(128))
    approved_at: Mapped[datetime | None]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    __table_args__ = (
        Index("ix_agent_definitions_principal", "principal_id", "name", "version", unique=True),
        Index("ix_agent_definitions_status", "principal_id", "status"),
    )


class AgentRunRow(Base):
    """One bounded execution of an agent definition. VOID owns the run; the runtime only produces output."""

    __tablename__ = "agent_runs"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    definition_id: Mapped[UUID] = mapped_column(ForeignKey("agent_definitions.id", ondelete="CASCADE"))
    definition_version: Mapped[int] = mapped_column(Integer)
    principal_id: Mapped[str] = mapped_column(String(128))
    parent_run_id: Mapped[UUID | None] = mapped_column(ForeignKey("agent_runs.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(128))
    input_text: Mapped[str] = mapped_column(Text)
    output_text: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    usage: Mapped[dict[str, Any] | None]
    depth: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime]
    started_at: Mapped[datetime | None]
    ended_at: Mapped[datetime | None]

    __table_args__ = (
        Index("ix_agent_runs_definition", "definition_id"),
        Index("ix_agent_runs_principal_status", "principal_id", "status"),
        Index("ix_agent_runs_parent", "parent_run_id"),
    )


class ProjectPlanRow(Base):
    """Validated DAG project plan. Editable while draft; immutable once active."""

    __tablename__ = "project_plans"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    principal_id: Mapped[str] = mapped_column(String(128))
    name: Mapped[str] = mapped_column(String(120))
    version: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(Text)
    nodes: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    edges: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16))
    autostart: Mapped[bool]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    __table_args__ = (
        Index("ix_project_plans_principal", "principal_id", "name", "version", unique=True),
        Index("ix_project_plans_status", "principal_id", "status"),
    )


class ProjectRunRow(Base):
    """One durable execution of a project plan with a PostgreSQL worker lease."""

    __tablename__ = "project_runs"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("project_plans.id", ondelete="CASCADE"))
    project_version: Mapped[int] = mapped_column(Integer)
    principal_id: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(32))
    lease_owner: Mapped[str | None] = mapped_column(String(128))
    lease_expires_at: Mapped[datetime | None]
    artifacts: Mapped[list[str]]
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime]
    started_at: Mapped[datetime | None]
    ended_at: Mapped[datetime | None]

    __table_args__ = (
        Index("ix_project_runs_project", "project_id"),
        Index("ix_project_runs_status_lease", "status", "lease_expires_at"),
    )


class ProjectCheckpointRow(Base):
    """Durable per-node checkpoint so a killed worker resumes without re-running confirmed nodes."""

    __tablename__ = "project_checkpoints"

    project_run_id: Mapped[UUID] = mapped_column(
        ForeignKey("project_runs.id", ondelete="CASCADE"), primary_key=True
    )
    node_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    kind: Mapped[str] = mapped_column(String(24))
    title: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(32))
    attempts: Mapped[int] = mapped_column(Integer)
    output_text: Mapped[str | None] = mapped_column(Text)
    artifact_path: Mapped[str | None] = mapped_column(String(400))
    error: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime]


class EffectLedgerRow(Base):
    """Separate effect ledger: unique idempotency_key prevents double sends; uncertain effects never auto-retry."""

    __tablename__ = "effect_ledger"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    project_run_id: Mapped[UUID] = mapped_column(ForeignKey("project_runs.id", ondelete="CASCADE"))
    node_id: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str] = mapped_column(String(160), unique=True)
    effect_kind: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24))
    summary: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    __table_args__ = (Index("ix_effect_ledger_run", "project_run_id"),)


class ProjectScheduleRow(Base):
    """Single durable scheduler table; overlap prevention checks active project_runs before firing."""

    __tablename__ = "project_schedules"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("project_plans.id", ondelete="CASCADE"))
    principal_id: Mapped[str] = mapped_column(String(128))
    timezone: Mapped[str] = mapped_column(String(64))
    weekday: Mapped[int] = mapped_column(Integer)
    hour: Mapped[int] = mapped_column(Integer)
    minute: Mapped[int] = mapped_column(Integer)
    enabled: Mapped[bool]
    next_run_at: Mapped[datetime]
    last_run_id: Mapped[UUID | None] = mapped_column(ForeignKey("project_runs.id", ondelete="SET NULL"))
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    __table_args__ = (Index("ix_project_schedules_due", "enabled", "next_run_at"),)


class ToolDefinitionRow(Base):
    """Immutable versioned factory tool. Status may change; content fields do not."""

    __tablename__ = "tool_definitions"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    principal_id: Mapped[str] = mapped_column(String(128))
    name: Mapped[str] = mapped_column(String(128))
    version: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(Text)
    input_schema_json: Mapped[str] = mapped_column(Text)
    output_schema_json: Mapped[str] = mapped_column(Text)
    executable_ref: Mapped[str] = mapped_column(String(512))
    content_hash: Mapped[str] = mapped_column(String(128))
    required_capabilities_json: Mapped[str] = mapped_column(Text)
    effect_class: Mapped[str] = mapped_column(String(32))
    sandbox_profile: Mapped[str] = mapped_column(String(32))
    test_report_artifact: Mapped[str | None] = mapped_column(String(512), nullable=True)
    license_ref: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(24))
    created_by: Mapped[str] = mapped_column(String(128))
    approved_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    __table_args__ = (
        UniqueConstraint("name", "version", name="uq_tool_definitions_name_version"),
        Index("ix_tool_definitions_name_status", "name", "status"),
        Index("ix_tool_definitions_principal", "principal_id"),
    )


class ToolTestReportRow(Base):
    __tablename__ = "tool_test_reports"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    definition_id: Mapped[UUID] = mapped_column(ForeignKey("tool_definitions.id", ondelete="CASCADE"))
    passed: Mapped[bool]
    summary: Mapped[str] = mapped_column(Text)
    cases_json: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime]

    __table_args__ = (Index("ix_tool_test_reports_definition", "definition_id"),)


class SkillDefinitionRow(Base):
    __tablename__ = "skill_definitions"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    principal_id: Mapped[str] = mapped_column(String(128))
    name: Mapped[str] = mapped_column(String(128))
    version: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(Text)
    steps_json: Mapped[str] = mapped_column(Text)
    evidence_refs_json: Mapped[str] = mapped_column(Text)
    source_tool: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(24))
    created_by: Mapped[str] = mapped_column(String(128))
    approved_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    __table_args__ = (
        UniqueConstraint("name", "version", name="uq_skill_definitions_name_version"),
        Index("ix_skill_definitions_name_status", "name", "status"),
    )

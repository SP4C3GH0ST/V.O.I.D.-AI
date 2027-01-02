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
    MODEL_THINKING_DELTA = "model.thinking.delta"
    MODEL_THINKING = "model.thinking"
    RUN_STAGE = "run.stage"
    RUN_STATE_CHANGED = "run.state.changed"
    SYSTEM_DEGRADED = "system.degraded"
    SYSTEM_STOPPED = "system.stopped"
    SYSTEM_POWER = "system.power"
    NOTICE_ARRIVED = "notice.arrived"
    APPROVAL_REQUESTED = "approval.requested"
    APPROVAL_DECIDED = "approval.decided"
    TOOL_STARTED = "tool.started"
    TOOL_EXECUTED = "tool.executed"
    TOOL_DENIED = "tool.denied"
    VOICE_STATE_CHANGED = "voice.state_changed"
    VOICE_MOUTH = "voice.mouth"
    MEMORY_UPDATED = "memory.updated"
    AGENT_PROPOSED = "agent.proposed"
    AGENT_UPDATED = "agent.updated"
    AGENT_RUN_STARTED = "agent.run.started"
    AGENT_RUN_FINISHED = "agent.run.finished"
    PROJECT_UPDATED = "project.updated"
    PROJECT_RUN_STARTED = "project.run.started"
    PROJECT_NODE_UPDATED = "project.node.updated"
    PROJECT_RUN_FINISHED = "project.run.finished"
    PROJECT_STEP = "project.step"
    TOOL_FACTORY_UPDATED = "tool.factory.updated"
    TOOL_SANDBOX_FINISHED = "tool.sandbox.finished"
    SKILL_UPDATED = "skill.updated"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    DENIED = "denied"
    CONSUMED = "consumed"
    EXPIRED = "expired"
    REVOKED = "revoked"


class RiskLevel(StrEnum):
    """Spec 8.1: R0 read-only, R1 reversible workspace write, R2 sensitive effect needing exact approval."""

    R0 = "R0"
    R1 = "R1"
    R2 = "R2"


class Approval(Strict):
    """One proposed action, bound to the exact tool version and arguments the owner saw."""

    id: UUID = Field(default_factory=uuid4)
    principal_id: str
    tool: str
    tool_version: int
    args: dict[str, Any] = Field(default_factory=dict)
    args_hash: str
    preview: str
    risk: RiskLevel
    status: ApprovalStatus
    created_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime
    decided_at: datetime | None = None
    executed_at: datetime | None = None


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


class UsableModel(Strict):
    """A model that the owner can choose in the chat."""

    id: str
    name: str
    """What the owner reads instead of the id."""
    kind: Literal["talk", "picture", "video"]
    about: str = ""
    ready: bool = True
    """False: it has to be fetched first."""
    usual: bool = False
    """V.O.I.D. takes this one when nothing is chosen."""
    heavy: bool = False
    """Larger than the graphics card: it loads and works more slowly."""
    size: int = 0
    longest_s: float = 0.0
    """The longest video it makes here, in seconds."""


class Capabilities(Strict):
    runtime: str
    runtime_is_fixture: bool
    privacy_mode: str
    default_model: str
    allowed_models: list[str]
    models: list[UsableModel] = Field(default_factory=list)
    quick_first: bool = False
    """No graphics card that could carry a model: replies start in "Quick" until the owner chooses."""
    items: list[Capability]


class MemoryKind(StrEnum):
    FACT = "fact"
    PREFERENCE = "preference"
    NOTE = "note"
    DECISION = "decision"


class MemoryPrivacy(StrEnum):
    PRIVATE = "private"
    SHARED = "shared"


class MemoryItem(Strict):
    id: UUID
    principal_id: str
    scope: str
    kind: MemoryKind
    content: str
    source: str
    privacy: MemoryPrivacy
    created_at: datetime
    updated_at: datetime
    score: float | None = None


class MemoryGrant(Strict):
    id: UUID
    principal_id: str
    from_scope: str
    to_scope: str
    created_at: datetime


class AgentLifecycle(StrEnum):
    """Temporary specialists run once inside approved caps; persistent ones need owner activation."""

    TEMPORARY = "temporary"
    PERSISTENT = "persistent"


class AgentStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    PAUSED = "paused"
    RETIRED = "retired"


class AgentDefinition(Strict):
    """One immutable, versioned specialist definition (spec section 5). Approved versions never change."""

    id: UUID
    principal_id: str
    name: str
    version: int
    purpose: str
    instruction: str
    model_policy_id: str
    model: str
    tool_allowlist: list[str]
    memory_scopes: list[str]
    timeout_seconds: int
    max_steps: int
    max_children: int
    cost_budget_usd: float
    lifecycle: AgentLifecycle
    status: AgentStatus
    created_by: str
    approved_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class AgentRunRecord(Strict):
    """One bounded execution of an agent definition, owned and recorded by VOID itself."""

    id: UUID
    definition_id: UUID
    definition_version: int
    principal_id: str
    parent_run_id: UUID | None = None
    status: RunStatus
    model: str
    input_text: str
    output_text: str | None = None
    error: str | None = None
    usage: dict[str, Any] | None = None
    depth: int = 0
    created_at: datetime
    started_at: datetime | None = None
    ended_at: datetime | None = None


class ProjectStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    PAUSED = "paused"
    ARCHIVED = "archived"


class NodeKind(StrEnum):
    """Approved DAG node kinds (spec Phase 6). No arbitrary code execution."""

    AGENT = "agent"
    APPROVAL = "approval"
    ARTIFACT = "artifact"
    NOTIFY = "notify"


class NodeStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def terminal(self) -> bool:
        return self in (NodeStatus.SUCCEEDED, NodeStatus.FAILED, NodeStatus.CANCELLED)


class EffectStatus(StrEnum):
    """Effect ledger states: uncertain external effects are NEVER auto-retried."""

    PENDING = "pending"
    CONFIRMED = "confirmed"
    UNCERTAIN = "uncertain"
    FAILED = "failed"


class ProjectNodeSpec(Strict):
    id: str
    kind: NodeKind
    title: str
    prompt: str = ""
    agent_id: UUID | None = None
    max_retries: int = 1
    effect_key: str | None = None


class ProjectEdgeSpec(Strict):
    source: str
    target: str


class ProjectPlan(Strict):
    id: UUID
    principal_id: str
    name: str
    version: int
    description: str
    nodes: list[ProjectNodeSpec]
    edges: list[ProjectEdgeSpec]
    status: ProjectStatus
    autostart: bool = False
    created_at: datetime
    updated_at: datetime


class ProjectNodeState(Strict):
    node_id: str
    kind: NodeKind
    title: str
    status: NodeStatus
    attempts: int = 0
    output_text: str | None = None
    artifact_path: str | None = None
    error: str | None = None
    updated_at: datetime | None = None


class EffectLedgerEntry(Strict):
    id: UUID
    project_run_id: UUID
    node_id: str
    idempotency_key: str
    effect_kind: str
    status: EffectStatus
    summary: str
    created_at: datetime
    updated_at: datetime


class ProjectRunRecord(Strict):
    id: UUID
    project_id: UUID
    project_version: int
    principal_id: str
    status: NodeStatus
    lease_owner: str | None = None
    lease_expires_at: datetime | None = None
    node_states: list[ProjectNodeState]
    effects: list[EffectLedgerEntry] = Field(default_factory=list)
    artifacts: list[str] = Field(default_factory=list)
    error: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    ended_at: datetime | None = None


class ProjectSchedule(Strict):
    id: UUID
    project_id: UUID
    principal_id: str
    timezone: str
    weekday: int
    hour: int
    minute: int
    enabled: bool
    next_run_at: datetime
    last_run_id: UUID | None = None
    created_at: datetime
    updated_at: datetime


class ToolStatus(StrEnum):
    DRAFT = "draft"
    TESTING = "testing"
    ACTIVE = "active"
    PAUSED = "paused"
    RETIRED = "retired"
    FAILED = "failed"


class EffectClass(StrEnum):
    """What a factory tool is allowed to touch. Network is never granted in Phase 7."""

    WORKSPACE_READ = "workspace_read"
    WORKSPACE_WRITE = "workspace_write"
    COMPUTE = "compute"


class SandboxProfile(StrEnum):
    NONE = "none"
    DOCKER_ISOLATED = "docker_isolated"


class ToolDefinition(Strict):
    """One immutable versioned tool (spec §5). Content never edits; status moves."""

    id: UUID
    principal_id: str
    name: str
    version: int
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    executable_ref: str
    content_hash: str
    required_capabilities: list[str]
    effect_class: EffectClass
    sandbox_profile: SandboxProfile
    test_report_artifact: str | None = None
    license_ref: str = "owner-generated"
    status: ToolStatus
    created_by: str
    approved_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ToolTestReport(Strict):
    id: UUID
    definition_id: UUID
    passed: bool
    summary: str
    cases: list[dict[str, Any]]
    content_hash: str
    created_at: datetime


class SkillStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    PAUSED = "paused"
    RETIRED = "retired"


class SkillDefinition(Strict):
    """A reviewed reusable procedure extracted from a successful run. Never edits policy code."""

    id: UUID
    principal_id: str
    name: str
    version: int
    description: str
    steps: list[dict[str, Any]]
    evidence_refs: list[str]
    source_tool: str | None = None
    status: SkillStatus
    created_by: str
    approved_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

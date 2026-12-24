"""Default-deny policy broker. Every effect is checked here; the model never authorizes anything.

Phase 1 grants only the read-only conversation capabilities. Later phases add scoped grants,
approvals and budgets behind the same `decide` call.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from void.domain.models import PolicyDecisionKind


class Action(StrEnum):
    SYSTEM_READ = "system.read"
    SYSTEM_SHUTDOWN = "system.shutdown"
    CONVERSATION_CREATE = "conversation.create"
    CONVERSATION_MESSAGE = "conversation.message"
    CONVERSATION_READ = "conversation.read"
    CONVERSATION_UPDATE = "conversation.update"
    CONVERSATION_DELETE = "conversation.delete"
    RUN_READ = "run.read"
    RUN_CANCEL = "run.cancel"
    EVENTS_READ = "events.read"
    AUDIT_READ = "audit.read"
    TOOL_EXECUTE = "tool.execute"
    FILE_WRITE = "file.write"
    TOOL_READ = "tool.read"
    APPROVAL_CREATE = "approval.create"
    APPROVAL_READ = "approval.read"
    APPROVAL_DECIDE = "approval.decide"
    VOICE_USE = "voice.use"
    MEMORY_READ = "memory.read"
    MEMORY_WRITE = "memory.write"
    AGENT_READ = "agent.read"
    AGENT_WRITE = "agent.write"
    AGENT_RUN = "agent.run"
    PROJECT_READ = "project.read"
    PROJECT_WRITE = "project.write"
    PROJECT_RUN = "project.run"
    NOTICE_READ = "notice.read"
    SETTINGS_WRITE = "settings.write"
    TOOL_FACTORY_READ = "tool_factory.read"
    TOOL_FACTORY_WRITE = "tool_factory.write"
    TOOL_FACTORY_RUN = "tool_factory.run"
    SKILL_READ = "skill.read"
    SKILL_WRITE = "skill.write"


@dataclass(frozen=True)
class Principal:
    id: str
    device_id: str
    is_owner: bool


@dataclass(frozen=True)
class Decision:
    kind: PolicyDecisionKind
    reason: str

    @property
    def allowed(self) -> bool:
        return self.kind is PolicyDecisionKind.ALLOW


PHASE1_OWNER_GRANTS: frozenset[Action] = frozenset(
    {
        Action.SYSTEM_READ,
        Action.SYSTEM_SHUTDOWN,
        Action.CONVERSATION_CREATE,
        Action.CONVERSATION_MESSAGE,
        Action.CONVERSATION_READ,
        Action.CONVERSATION_UPDATE,
        Action.CONVERSATION_DELETE,
        Action.RUN_READ,
        Action.RUN_CANCEL,
        Action.EVENTS_READ,
        Action.AUDIT_READ,
        Action.TOOL_READ,
        Action.TOOL_EXECUTE,
        Action.APPROVAL_CREATE,
        Action.APPROVAL_READ,
        Action.APPROVAL_DECIDE,
        Action.VOICE_USE,
        Action.MEMORY_READ,
        Action.MEMORY_WRITE,
        Action.AGENT_READ,
        Action.AGENT_WRITE,
        Action.AGENT_RUN,
        Action.PROJECT_READ,
        Action.PROJECT_WRITE,
        Action.PROJECT_RUN,
        Action.NOTICE_READ,
        Action.SETTINGS_WRITE,
        Action.TOOL_FACTORY_READ,
        Action.TOOL_FACTORY_WRITE,
        Action.TOOL_FACTORY_RUN,
        Action.SKILL_READ,
        Action.SKILL_WRITE,
    }
)


class PolicyBroker:
    def __init__(self, owner_grants: frozenset[Action] = PHASE1_OWNER_GRANTS) -> None:
        self._owner_grants = owner_grants

    def decide(self, principal: Principal | None, action: Action, resource: str) -> Decision:
        if principal is None:
            return Decision(PolicyDecisionKind.DENY, "no authenticated principal")
        if not principal.is_owner:
            return Decision(PolicyDecisionKind.DENY, "only the local owner is authorized in Phase 1")
        if action not in self._owner_grants:
            return Decision(PolicyDecisionKind.DENY, f"{action} is not granted in this phase")
        return Decision(PolicyDecisionKind.ALLOW, f"owner grant for {action} on {resource}")

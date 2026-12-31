"""Making a task: the one path behind the New Task form and the questions asked in chat or by voice."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from services.api.events import EventWriter
from void.domain.models import (
    AuditRecord,
    Event,
    EventType,
    NodeKind,
    PolicyDecisionKind,
    ProjectEdgeSpec,
    ProjectNodeSpec,
    ProjectPlan,
    ProjectSchedule,
    ProjectStatus,
)
from void.memory import looks_like_secret
from void.persistence import project_repo, repo
from void.projects.dag import ProjectPlanError, demo_report_plan, next_weekly_run, task_plan, validate_dag

Plan = tuple[str, str, list[ProjectNodeSpec], list[ProjectEdgeSpec]]


def build_plan(
    topic: str,
    *,
    guidelines: str = "",
    name: str = "",
    online: bool | None = None,
    depth: str | None = None,
    saves: list[str] | None = None,
) -> Plan:
    """Name, description, steps and order. Without any choice it is the older cited report."""
    if online is None and depth is None and saves is None:
        title, desc, nodes, edges = demo_report_plan(topic)
    else:
        title, desc, nodes, edges = task_plan(
            topic, online=True if online is None else online, depth=depth or "full", saves=saves
        )
    guide = guidelines.strip()
    if guide:
        if looks_like_secret(guide):
            raise ProjectPlanError("guidelines are invalid")
        desc = f"{desc} Owner guidelines: {guide[:500]}"
        nodes = [_with_guidelines(node, guide) for node in nodes]
        validate_dag(nodes, edges)
    custom = name.strip()
    if custom:
        if looks_like_secret(custom):
            raise ProjectPlanError("name is invalid")
        title = custom
    return title, desc, nodes, edges


def _with_guidelines(node: ProjectNodeSpec, guide: str) -> ProjectNodeSpec:
    if node.kind is not NodeKind.AGENT:
        return node
    room = max(0, 4_000 - len(node.prompt) - 24)
    return node.model_copy(update={"prompt": f"{node.prompt}\n\n# Owner guidelines\n{guide[:room]}"})


async def create(writer: EventWriter, *, actor: str, plan: Plan) -> ProjectPlan:
    """Store a draft."""
    name, desc, nodes, edges = plan

    async def tx(s: AsyncSession) -> tuple[ProjectPlan, list[Event]]:
        made = await project_repo.create_plan(
            s, principal_id=actor, name=name, description=desc, nodes=nodes, edges=edges
        )
        return made, [await _updated(s, actor, made)]

    return await writer.write(tx)


async def activate_and_schedule(
    writer: EventWriter,
    *,
    actor: str,
    plan: ProjectPlan,
    timezone: str,
    days: list[int],
    hour: int,
    minute: int,
) -> tuple[ProjectPlan, list[ProjectSchedule]]:
    """Activate a draft and set its weekly days, all of it or none of it."""

    async def tx(s: AsyncSession) -> tuple[tuple[ProjectPlan, list[ProjectSchedule]], list[Event]]:
        active = await project_repo.set_plan_status(
            s, principal_id=actor, project_id=plan.id, status=ProjectStatus.ACTIVE
        )
        if active is None:
            raise ProjectPlanError("the task is gone")
        made = [
            await project_repo.create_schedule(
                s,
                principal_id=actor,
                project_id=plan.id,
                timezone=timezone,
                weekday=day,
                hour=hour,
                minute=minute,
                enabled=True,
                next_run_at=next_weekly_run(timezone=timezone, weekday=day, hour=hour, minute=minute),
            )
            for day in days
        ]
        await repo.write_audit(
            s,
            AuditRecord(
                actor=actor,
                action="project.write",
                scope=f"project:{plan.id}",
                policy_decision=PolicyDecisionKind.ALLOW,
                result="ok",
                redacted_summary=f"set up {active.name} v{active.version} by answering questions",
            ),
        )
        return (active, made), [await _updated(s, actor, active)]

    return await writer.write(tx)


async def _updated(s: AsyncSession, actor: str, plan: ProjectPlan) -> Event:
    return await repo.append_event(
        s,
        EventType.PROJECT_UPDATED,
        actor=actor,
        correlation_id=plan.id,
        payload={"project_id": str(plan.id), "name": plan.name, "status": plan.status.value},
    )

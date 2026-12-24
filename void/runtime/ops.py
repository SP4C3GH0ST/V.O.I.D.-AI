"""Sync operations the chat toolbox uses for memory, projects, agents, and workflows.

Runs inside the tool worker thread (`asyncio.to_thread`), so each call owns a short event loop.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Coroutine
from typing import Any, TypeVar, cast
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from void.agents import propose_trio
from void.domain.models import (
    AgentStatus,
    MemoryKind,
    MemoryPrivacy,
    NodeKind,
    ProjectNodeSpec,
    ProjectStatus,
)
from void.persistence import agent_repo, memory_repo, project_repo
from void.projects.dag import ProjectPlanError, demo_report_plan, validate_dag

log = logging.getLogger("void.ops")

PRINCIPAL = "owner"
T = TypeVar("T")


class ChatOps:
    """What chat can do beyond files and web search — the tabs, reachable by voice."""

    def __init__(
        self,
        sm: async_sessionmaker[AsyncSession],
        *,
        default_model: str,
        projects: Any = None,
        agents: Any = None,
    ) -> None:
        self._sm = sm
        self._default_model = default_model
        self._projects = projects
        self._agents = agents

    def _run(self, coro: Coroutine[Any, Any, T] | Awaitable[T]) -> T:
        return asyncio.run(cast(Coroutine[Any, Any, T], coro))

    def remember(self, content: str, *, scope: str = "global") -> str:
        async def go() -> str:
            async with self._sm.begin() as s:
                item = await memory_repo.create_memory(
                    s,
                    principal_id=PRINCIPAL,
                    content=content,
                    scope=scope or "global",
                    kind=MemoryKind.FACT,
                    source="chat",
                    privacy=MemoryPrivacy.PRIVATE,
                )
                return f"Remembered ({item.scope}): {item.content[:200]}"

        try:
            return self._run(go())
        except memory_repo.MemoryRejected as e:
            return f"FAILED: {e}"

    def recall(self, query: str, *, limit: int = 5) -> str:
        async def go() -> str:
            async with self._sm() as s:
                items = await memory_repo.search_memories(s, principal_id=PRINCIPAL, query=query, limit=limit)
            if not items:
                return "No matching memories."
            return "\n".join(f"- [{m.scope}] {m.content}" for m in items)

        return self._run(go())

    def list_memories(self, *, limit: int = 12) -> str:
        async def go() -> str:
            async with self._sm() as s:
                items = await memory_repo.list_memories(s, principal_id=PRINCIPAL, limit=limit)
            if not items:
                return "Memory is empty."
            return "\n".join(f"- [{m.scope}] {m.content[:160]}" for m in items)

        return self._run(go())

    def relevant_memories(self, query: str, *, limit: int = 6) -> list[str]:
        """For prompt injection — empty list on failure."""

        async def go() -> list[str]:
            async with self._sm() as s:
                items = await memory_repo.search_memories(s, principal_id=PRINCIPAL, query=query, limit=limit)
            return [m.content for m in items if m.content.strip()]

        try:
            return self._run(go())
        except Exception:
            log.exception("memory recall for prompt failed")
            return []

    def create_guided_project(self, topic: str, guidelines: str) -> str:
        """Draft a cited-report project whose research/review prompts include the owner's specs."""
        clean = topic.strip() or "project"
        guide = guidelines.strip()
        try:
            name, desc, nodes, edges = demo_report_plan(clean)
        except ProjectPlanError as e:
            return f"FAILED: {e}"
        if guide:
            desc = f"{desc} Owner guidelines: {guide[:500]}"
            rebuilt: list[ProjectNodeSpec] = []
            for node in nodes:
                if node.kind is NodeKind.AGENT:
                    rebuilt.append(
                        ProjectNodeSpec(
                            id=node.id,
                            kind=node.kind,
                            title=node.title,
                            prompt=f"{node.prompt}\n\n# Owner guidelines\n{guide[:3_500]}",
                            max_retries=node.max_retries,
                            effect_key=node.effect_key,
                        )
                    )
                else:
                    rebuilt.append(node)
            nodes = rebuilt
            try:
                validate_dag(nodes, edges)
            except ProjectPlanError as e:
                return f"FAILED: {e}"

        async def go() -> str:
            async with self._sm.begin() as s:
                plan = await project_repo.create_plan(
                    s,
                    principal_id=PRINCIPAL,
                    name=name,
                    description=desc,
                    nodes=nodes,
                    edges=edges,
                )
                return (
                    f"Draft project '{plan.name}' (id {plan.id}). "
                    "Activate it, then run it — or ask me to activate and run it."
                )

        return self._run(go())

    def list_projects(self) -> str:
        async def go() -> str:
            async with self._sm() as s:
                plans = await project_repo.list_plans(s, principal_id=PRINCIPAL, limit=40)
            if not plans:
                return "No projects yet."
            lines = []
            for p in plans:
                steps = " → ".join(n.title for n in p.nodes[:6])
                lines.append(f"- {p.name} [{p.status.value}] id={p.id}\n  {steps}")
            return "\n".join(lines)

        return self._run(go())

    def activate_project(self, project_id: str) -> str:
        async def go() -> str:
            async with self._sm.begin() as s:
                plan = await project_repo.set_plan_status(
                    s,
                    principal_id=PRINCIPAL,
                    project_id=UUID(project_id.strip()),
                    status=ProjectStatus.ACTIVE,
                )
            if plan is None:
                return "FAILED: project not found or cannot activate from its current status"
            return f"Activated '{plan.name}'."

        try:
            return self._run(go())
        except Exception as e:
            return f"FAILED: {e}"

    def run_project(self, project_id: str) -> str:
        if self._projects is None:
            return "FAILED: project worker is not available"

        async def go() -> str:
            async with self._sm() as s:
                plan = await project_repo.get_plan(
                    s, principal_id=PRINCIPAL, project_id=UUID(project_id.strip())
                )
            if plan is None:
                return "FAILED: project not found"
            if plan.status is not ProjectStatus.ACTIVE:
                return f"FAILED: project is {plan.status.value}; activate it first"
            run = await self._projects.start_run(principal_id=PRINCIPAL, plan=plan)
            return f"Started run {run.id} for '{plan.name}' (status {run.status.value})."

        try:
            return self._run(go())
        except Exception as e:
            return f"FAILED: {e}"

    def list_workflows(self) -> str:
        async def go() -> str:
            async with self._sm() as s:
                plans = await project_repo.list_plans(s, principal_id=PRINCIPAL, limit=40)
                runs = await project_repo.list_project_runs(s, principal_id=PRINCIPAL, limit=15)
                sched_lines: list[str] = []
                for p in plans:
                    for sch in await project_repo.list_schedules(s, principal_id=PRINCIPAL, project_id=p.id):
                        sched_lines.append(
                            f"- {p.name}: {'on' if sch.enabled else 'off'} "
                            f"weekday={sch.weekday} {sch.hour:02d}:{sch.minute:02d} ({sch.timezone})"
                        )
            active = [p for p in plans if p.status is ProjectStatus.ACTIVE]
            active_lines = [f"- {p.name} ({len(p.nodes)} steps)" for p in active] or ["- none"]
            run_lines = [f"- {r.status.value} project={r.project_id} id={r.id}" for r in runs[:8]] or [
                "- none"
            ]
            parts = [
                f"Active workflows: {len(active)}",
                *active_lines,
                "Schedules:",
                *(sched_lines or ["- none"]),
                "Recent runs:",
                *run_lines,
            ]
            return "\n".join(parts)

        return self._run(go())

    def propose_agent_trio(self, topic: str) -> str:
        try:
            specs = propose_trio(topic)
        except Exception as e:
            return f"FAILED: {e}"

        async def go() -> str:
            names: list[str] = []
            async with self._sm.begin() as s:
                for spec in specs:
                    definition = await agent_repo.create_definition(
                        s,
                        principal_id=PRINCIPAL,
                        created_by=PRINCIPAL,
                        spec=spec,
                        default_model=self._default_model,
                    )
                    names.append(f"{definition.name} (draft id={definition.id})")
            return (
                "Proposed agent trio as drafts:\n"
                + "\n".join(f"- {n}" for n in names)
                + "\nActivate one when you want it to run."
            )

        return self._run(go())

    def list_agents(self) -> str:
        async def go() -> str:
            async with self._sm() as s:
                defs = await agent_repo.list_definitions(s, principal_id=PRINCIPAL, limit=40)
            if not defs:
                return "No agents yet."
            return "\n".join(f"- {d.name} [{d.status.value}] v{d.version} id={d.id}" for d in defs)

        return self._run(go())

    def activate_agent(self, agent_id: str) -> str:
        async def go() -> str:
            async with self._sm.begin() as s:
                definition = await agent_repo.set_definition_status(
                    s,
                    principal_id=PRINCIPAL,
                    definition_id=UUID(agent_id.strip()),
                    status=AgentStatus.ACTIVE,
                )
            if definition is None:
                return "FAILED: agent not found or cannot activate"
            return f"Activated agent '{definition.name}'."

        try:
            return self._run(go())
        except Exception as e:
            return f"FAILED: {e}"

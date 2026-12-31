"""Sync operations the chat toolbox uses for memory, projects, agents, and workflows.

Runs inside the tool worker thread (`asyncio.to_thread`), so each call owns a short event loop.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable, Coroutine
from typing import Any, TypeVar, cast
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from void.agents import propose_trio
from void.domain.models import (
    AgentStatus,
    MemoryItem,
    MemoryKind,
    NodeKind,
    ProjectNodeSpec,
    ProjectStatus,
)
from void.persistence import agent_repo, memory_repo, project_repo, speech_repo
from void.personal import habits
from void.personal.profile import learn_address
from void.projects.dag import ProjectPlanError, demo_report_plan, validate_dag
from void.runtime.disclosure import is_pc_control_topic, with_access
from void.voice import lexicon

log = logging.getLogger("void.ops")

PRINCIPAL = "owner"
MEMORY_CHARS = 5_000
"""What goes into every turn. With more than this, wishes come first, then what fits the question, then the newest."""
_SMALL = {
    "the",
    "that",
    "and",
    "for",
    "you",
    "about",
    "forget",
    "delete",
    "remove",
    "memory",
    "saved",
    "please",
    "from",
}
T = TypeVar("T")
EmitMemory = Callable[[dict[str, Any]], None]


def memory_category(*, scope: str, kind: str, source: str = "") -> str:
    """UI tag family for memory.updated toasts."""
    sc = (scope or "").strip().lower()
    kd = (kind or "").strip().lower()
    src = (source or "").strip().lower()
    if sc in {"speech", "voice"} or kd in {"speech", "voice"} or "speech" in sc:
        return "speech"
    if "voice" in sc:
        return "voice"
    if sc == "routine" or kd == "routine" or "workflow" in sc:
        return "workflow"
    if "research" in sc or kd == "research":
        return "research"
    if src == "agent" or sc.startswith("agent") or "agentic" in sc:
        return "agentic"
    return "memory"


LEARNED = "learned"
"""The source of what V.O.I.D. picked up by itself, as the Memory page shows it."""


def memory_label(category: str, *, learned: bool = False) -> str:
    what = "" if category == "memory" else f"{category.upper()} "
    return f"{what}MEMORY {'LEARNED' if learned else 'UPDATED'}"


def fitting(items: list[MemoryItem], query: str, room: int = MEMORY_CHARS) -> list[MemoryItem]:
    """The memories for one turn, in their own order: all of them while they fit, else the ones that matter most."""
    items = [m for m in items if m.content.strip()]
    if sum(len(m.content) + 4 for m in items) <= room:
        return items
    asked = {w for w in re.findall(r"[^\W_]{3,}", query.casefold()) if w not in _SMALL}

    def weight(at: int) -> tuple[bool, int, int]:
        item = items[at]
        words = set(re.findall(r"[^\W_]{3,}", item.content.casefold()))
        standing = item.kind is MemoryKind.PREFERENCE or item.scope in {"persona", "safety"}
        return not (standing or asked & words), -len(asked & words), at

    kept: set[int] = set()
    for at in sorted(range(len(items)), key=weight):
        if (room := room - len(items[at].content) - 4) < 0:
            break
        kept.add(at)
    return [m for at, m in enumerate(items) if at in kept]


class ChatOps:
    """What chat can do beyond files and web search — the tabs, reachable by voice."""

    def __init__(
        self,
        sm: async_sessionmaker[AsyncSession],
        *,
        default_model: str,
        projects: Any = None,
        agents: Any = None,
        emit_memory: EmitMemory | None = None,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        self._sm = sm
        self._default_model = default_model
        self._projects = projects
        self._agents = agents
        self._emit_memory = emit_memory
        # Main API loop — required on Windows so psycopg never hits ProactorEventLoop via asyncio.run.
        self._loop = loop

    def _notify_memory(self, payload: dict[str, Any]) -> None:
        if self._emit_memory is None:
            return
        try:
            self._emit_memory(payload)
        except Exception:
            log.exception("memory.updated emit failed")

    def _run(self, coro: Coroutine[Any, Any, T] | Awaitable[T]) -> T:
        work = cast(Coroutine[Any, Any, T], coro)
        loop = self._loop
        if loop is not None and loop.is_running():
            return asyncio.run_coroutine_threadsafe(work, loop).result(timeout=120)
        return asyncio.run(work)

    def remember(
        self,
        content: str,
        *,
        scope: str = "global",
        kind: str = "fact",
        folder: str = "",
        source: str = "chat",
        replaces: UUID | None = None,
    ) -> str:
        """Keep a fact. `folder`: where it belongs, when that is known already; else its own words decide."""
        kinds = {
            "fact": MemoryKind.FACT,
            "preference": MemoryKind.PREFERENCE,
            "note": MemoryKind.NOTE,
            "decision": MemoryKind.DECISION,
            "routine": MemoryKind.DECISION,
        }
        mem_kind = kinds.get((kind or "fact").strip().lower(), MemoryKind.FACT)
        from void.personal.classify import classify_memory

        asked_scope = "routine" if (kind or "").lower() == "routine" else (scope or "global")
        use_scope = classify_memory(
            content, kind=kind or "fact", scope=folder or asked_scope, use_model=not folder
        )

        if source == "chat":
            # "Call me boss" is used in the next sentence already, not only when the model reads its memories.
            learn_address(content)
            habits.learn_window(content)

        async def go() -> str:
            async with self._sm() as s:
                try:
                    item, what = await memory_repo.save_memory(
                        s,
                        principal_id=PRINCIPAL,
                        content=content,
                        scope=use_scope,
                        kind=mem_kind,
                        source=source,
                        replaces=replaces,
                    )
                    await s.commit()
                    if what == "known":
                        return f"Already remembered ({item.scope}): {item.content[:200]}"
                    label = "routine" if use_scope == "routine" else item.scope
                    cat = memory_category(scope=use_scope, kind=kind or "fact", source=source)
                    self._notify_memory(
                        {
                            "action": what,
                            "category": cat,
                            "label": memory_label(cat, learned=source == LEARNED),
                            "memory_id": str(item.id),
                            "scope": item.scope,
                            "kind": item.kind.value if hasattr(item.kind, "value") else str(item.kind),
                            "source": source,
                            "preview": item.content[:120],
                        }
                    )
                    return f"Remembered ({label}): {item.content[:200]}"
                except Exception:
                    await s.rollback()
                    raise

        try:
            return self._run(go())
        except memory_repo.MemoryRejected as e:
            return f"FAILED: {e}"

    def correct_speech(self, heard: str, meant: str) -> str:
        """Store a mishearing so future ASR uses the owner's wording."""

        async def go() -> str:
            async with self._sm() as s:
                try:
                    row = await speech_repo.upsert_correction(s, heard=heard, meant=meant, source="owner")
                    await s.commit()
                except Exception:
                    await s.rollback()
                    raise
            lexicon.note(row["heard"], row["meant"])
            self._notify_memory(
                {
                    "action": "speech",
                    "category": "speech",
                    "label": "SPEECH MEMORY UPDATED",
                    "speech_id": row.get("id"),
                    "heard": row["heard"],
                    "meant": row["meant"],
                    "hits": row["hits"],
                    "preview": f'"{row["heard"]}" → "{row["meant"]}"',
                }
            )
            return (
                f'Learned speech: when I hear "{row["heard"]}", '
                f'I will take "{row["meant"]}" (x{row["hits"]}).'
            )

        try:
            return self._run(go())
        except ValueError as e:
            return f"FAILED: {e}"
        except Exception as e:
            log.exception("correct_speech failed")
            return f"FAILED: could not save speech correction ({type(e).__name__})"

    def list_speech_corrections(self, *, limit: int = 20) -> str:
        async def go() -> str:
            async with self._sm() as s:
                rows = await speech_repo.list_corrections(s, limit=limit)
            if not rows:
                return "No speech corrections yet. Tell me when I mishear you."
            return "\n".join(f'- heard "{r["heard"]}" -> "{r["meant"]}" (x{r["hits"]})' for r in rows)

        return self._run(go())

    def refresh_lexicon(self) -> int:
        """Reload the speech map from Postgres into the live ASR lexicon."""

        async def go() -> int:
            async with self._sm() as s:
                rows = await speech_repo.list_corrections(s, limit=400)
            lexicon.load([(r["heard"], r["meant"], r["hits"]) for r in rows])
            return len(rows)

        try:
            return self._run(go())
        except Exception:
            log.exception("lexicon refresh failed")
            return 0

    def forget(self, query: str) -> str:
        """Remove the one memory that is meant. Several that fit are listed instead, so none is lost by a guess."""

        def words(text: str) -> set[str]:
            return {w for w in re.findall(r"[a-z0-9]{3,}", text.lower()) if w not in _SMALL}

        wanted = words(query)

        async def go() -> str:
            async with self._sm() as s:
                items = await memory_repo.list_memories(s, principal_id=PRINCIPAL, limit=500)
                scored = sorted(
                    ((len(wanted & words(m.content)) / max(1, len(wanted)), m) for m in items),
                    key=lambda pair: -pair[0],
                )
                close = [m for score, m in scored if score >= 0.6 and score >= scored[0][0] - 0.1]
                if not close:
                    return "FAILED: no saved memory says that."
                if len(close) > 1:
                    listed = "\n".join(f"- {m.content[:160]}" for m in close[:6])
                    return f"FAILED: several memories fit. Ask which one is meant:\n{listed}"
                gone = close[0]
                await memory_repo.delete_memory(s, principal_id=PRINCIPAL, memory_id=gone.id)
                await s.commit()
            self._notify_memory(
                {
                    "category": "memory",
                    "scope": gone.scope,
                    "action": "deleted",
                    "label": "MEMORY UPDATED",
                    "memory_id": str(gone.id),
                }
            )
            if re.search(
                r"\b(?:call|address)(?:ed)?\s+(?:me|them|the\s+owner|as)\b", gone.content, re.IGNORECASE
            ):
                learn_address("stop calling me that")
            habits.unlearn_window(gone.content)
            return f"Forgot: {gone.content[:200]}"

        return self._run(go())

    def remember_routine(self, content: str) -> str:
        return self.remember(content, scope="routine", kind="routine")

    def recall(self, query: str, *, limit: int = 5) -> str:
        async def go() -> str:
            async with self._sm() as s:
                items = await memory_repo.search_memories(s, principal_id=PRINCIPAL, query=query, limit=limit)
            if not items:
                return "No matching memories."
            return "\n".join(f"- [{m.scope}] {m.content}" for m in items)

        return self._run(go())

    def list_memories(self, *, limit: int = 100) -> str:
        async def go() -> str:
            async with self._sm() as s:
                items = await memory_repo.list_memories(s, principal_id=PRINCIPAL, limit=limit)
            if not items:
                return "Memory is empty."
            return "\n".join(f"- [{m.scope}] {m.content[:160]}" for m in items)

        return self._run(go())

    def relevant_memories(self, query: str, *, limit: int = 6) -> list[str]:
        """Standing memories for every turn, grouped by folder."""

        async def go() -> list[str]:
            async with self._sm() as s:
                items = await memory_repo.list_memories(s, principal_id=PRINCIPAL, limit=500)
            grouped: dict[str, list[str]] = {}
            for item in fitting(items, query):
                grouped.setdefault(item.scope or "notes", []).append(item.content.strip())
            lines: list[str] = []
            for folder, rows in grouped.items():
                lines.append(f"[{folder}]")
                lines.extend(f"- {row}" for row in rows)
            return lines

        try:
            return self._run(go())
        except Exception:
            log.exception("memory recall for prompt failed")
            return []

    def classify_memories(self) -> int:
        """Move memories that still sit in the catch-all folder into the folder that fits."""
        from void.personal.classify import classify_memory

        async def go() -> int:
            changed = 0
            async with self._sm() as s:
                items = await memory_repo.list_memories(s, principal_id=PRINCIPAL, limit=500)
                for item in items:
                    folder = classify_memory(
                        item.content, kind=item.kind.value, scope=item.scope, use_model=False
                    )
                    if folder != item.scope:
                        await memory_repo.update_memory(
                            s, principal_id=PRINCIPAL, memory_id=item.id, scope=folder
                        )
                        changed += 1
                if changed:
                    await s.commit()
            return changed

        try:
            return self._run(go())
        except Exception:
            log.exception("memory classification failed")
            return 0

    def create_guided_project(self, topic: str, guidelines: str) -> str:
        """Draft a cited-report project whose research/review prompts include the owner's specs."""
        clean = topic.strip() or "project"
        guide = guidelines.strip()
        if is_pc_control_topic(f"{clean} {guide}"):
            return (
                "FAILED: brightness, sound, and microphone are PC controls, not a research report. "
                "Use read_peripherals, set_brightness, set_volume, or set_microphone."
            )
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
            async with self._sm() as s:
                try:
                    plan = await project_repo.create_plan(
                        s,
                        principal_id=PRINCIPAL,
                        name=name,
                        description=desc,
                        nodes=nodes,
                        edges=edges,
                    )
                    await s.commit()
                    return with_access(
                        f"Draft project '{plan.name}' (id {plan.id}). "
                        "You can activate and run it from this chat."
                    )
                except Exception:
                    await s.rollback()
                    raise

        try:
            return self._run(go())
        except Exception as e:
            log.exception("create_project failed")
            return f"FAILED: Creating a project failed ({type(e).__name__}: {e})"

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
            return with_access("\n".join(lines))

        return self._run(go())

    def activate_project(self, project_id: str) -> str:
        async def go() -> str:
            async with self._sm() as s:
                try:
                    plan = await project_repo.set_plan_status(
                        s,
                        principal_id=PRINCIPAL,
                        project_id=UUID(project_id.strip()),
                        status=ProjectStatus.ACTIVE,
                    )
                    await s.commit()
                except Exception:
                    await s.rollback()
                    raise
            if plan is None:
                return "FAILED: project not found or cannot activate from its current status"
            return with_access(f"Activated '{plan.name}'. You can run it from this chat.")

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
            return with_access(
                f"Started run {run.id} for '{plan.name}' (status {run.status.value}). "
                "Approval, if needed, appears in this chat."
            )

        try:
            return self._run(go())
        except Exception as e:
            from services.api.project_service import ProjectRunRejected

            if isinstance(e, ProjectRunRejected):
                return f"FAILED: {e}"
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
            return with_access("\n".join(parts))

        return self._run(go())

    def propose_agent_trio(self, topic: str) -> str:
        from void.agents.factory import ProposalRejected

        if is_pc_control_topic(topic):
            return (
                "FAILED: brightness, sound, and microphone are PC controls, not a research team. "
                "Use read_peripherals, set_brightness, set_volume, or set_microphone."
            )

        try:
            specs = propose_trio(topic)
        except ProposalRejected as e:
            return f"FAILED: {e}"
        except Exception as e:
            log.exception("propose_agents failed")
            return f"FAILED: could not propose agents ({type(e).__name__})"

        async def go() -> str:
            names: list[str] = []
            async with self._sm() as s:
                try:
                    for spec in specs:
                        definition = await agent_repo.create_definition(
                            s,
                            principal_id=PRINCIPAL,
                            created_by=PRINCIPAL,
                            spec=spec,
                            default_model=self._default_model,
                        )
                        names.append(f"{definition.name} (draft id={definition.id})")
                    await s.commit()
                except Exception:
                    await s.rollback()
                    raise
            return with_access(
                "Proposed agent trio as drafts:\n"
                + "\n".join(f"- {n}" for n in names)
                + "\nYou can activate them from this chat, or ask me to create the project and run it."
            )

        try:
            return self._run(go())
        except Exception as e:
            log.exception("propose_agents persist failed")
            return f"FAILED: could not save agent drafts ({type(e).__name__}: {e})"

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
            async with self._sm() as s:
                try:
                    definition = await agent_repo.set_definition_status(
                        s,
                        principal_id=PRINCIPAL,
                        definition_id=UUID(agent_id.strip()),
                        status=AgentStatus.ACTIVE,
                    )
                    await s.commit()
                except Exception:
                    await s.rollback()
                    raise
            if definition is None:
                return "FAILED: agent not found or cannot activate"
            return f"Activated agent '{definition.name}'."

        try:
            return self._run(go())
        except Exception as e:
            return f"FAILED: {e}"

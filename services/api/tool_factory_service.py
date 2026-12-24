"""Tool factory service: propose → sandbox generate/test → activate / pause / retire / rollback.

Only active hashed versions are executable. Failed sandbox runs never activate. Stop-all kills containers.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from services.api.events import EventWriter
from void.domain.models import (
    Event,
    EventType,
    SkillDefinition,
    SkillStatus,
    ToolDefinition,
    ToolStatus,
    ToolTestReport,
)
from void.persistence import tool_repo
from void.tools.evaluate import evaluate_skill_candidate, evaluate_tool_activation
from void.tools.factory import ToolProposalRejected, ToolProposalSpec, validate_proposal
from void.tools.sandbox import SandboxError, SandboxRunner, get_sandbox_runner

log = logging.getLogger("void.tools.factory")

ACTOR_VOID = "void"


class ToolFactoryRejected(ValueError):
    """Owner-safe rejection for factory or lifecycle operations."""


class ToolFactoryService:
    def __init__(self, writer: EventWriter, sandbox: SandboxRunner | None = None) -> None:
        self._writer = writer
        self._sandbox = sandbox or get_sandbox_runner()

    @property
    def sandbox(self) -> SandboxRunner:
        return self._sandbox

    async def list_tools(self, principal_id: str) -> list[ToolDefinition]:
        async with self._writer.sm() as s:
            return await tool_repo.list_definitions(s, principal_id=principal_id)

    async def get_tool(self, principal_id: str, definition_id: UUID) -> ToolDefinition | None:
        async with self._writer.sm() as s:
            return await tool_repo.get_definition(s, principal_id=principal_id, definition_id=definition_id)

    async def list_skills(self, principal_id: str) -> list[SkillDefinition]:
        async with self._writer.sm() as s:
            return await tool_repo.list_skills(s, principal_id=principal_id)

    async def propose(
        self,
        *,
        principal_id: str,
        created_by: str,
        name: str,
        description: str,
        **kwargs: Any,
    ) -> tuple[ToolDefinition, ToolTestReport | None]:
        """Validate, generate in sandbox, store draft with test report. Failed tests → status failed."""
        try:
            spec = validate_proposal(name=name, description=description, **kwargs)
        except ToolProposalRejected as e:
            raise ToolFactoryRejected(str(e)) from e

        try:
            result = await self._sandbox.run_csv_factory_tests(tool_name=spec.name)
        except SandboxError as e:
            raise ToolFactoryRejected(str(e)) from e

        status = ToolStatus.DRAFT if result.ok else ToolStatus.FAILED
        executable_ref = result.artifact_path or f"sandbox:{result.run_id}"

        async def tx(s: AsyncSession) -> tuple[tuple[ToolDefinition, ToolTestReport | None], list[Event]]:
            definition = await tool_repo.create_definition(
                s,
                principal_id=principal_id,
                created_by=created_by,
                spec=spec,
                content_hash=result.content_hash,
                executable_ref=executable_ref,
                status=status,
            )
            report: ToolTestReport | None = None
            if result.cases or result.summary:
                report = await tool_repo.attach_test_report(
                    s,
                    definition_id=definition.id,
                    passed=result.ok,
                    summary=result.summary,
                    cases=result.cases,
                    content_hash=result.content_hash,
                )
                if result.artifact_path:
                    definition = (
                        await tool_repo.set_definition_status(
                            s,
                            principal_id=principal_id,
                            definition_id=definition.id,
                            status=status,
                            test_report_artifact=result.artifact_path,
                        )
                        or definition
                    )
            event = await _factory_event(
                s,
                definition,
                "proposed",
                {"passed": result.ok, "summary": result.summary, "hash": result.content_hash},
            )
            return (definition, report), [event]

        return await self._writer.write(tx)

    async def activate(
        self, *, principal_id: str, definition_id: UUID, expected_hash: str | None = None
    ) -> ToolDefinition:
        async with self._writer.sm() as s:
            definition = await tool_repo.get_definition(
                s, principal_id=principal_id, definition_id=definition_id
            )
            report = await tool_repo.latest_report(s, definition_id=definition_id) if definition else None

        if definition is None:
            raise ToolFactoryRejected("tool definition not found")
        if definition.status is ToolStatus.RETIRED:
            raise ToolFactoryRejected("retired tools cannot be activated")
        if definition.status is ToolStatus.FAILED:
            raise ToolFactoryRejected("failed sandbox tools cannot be activated")
        if definition.status is ToolStatus.ACTIVE:
            return definition

        from pathlib import Path

        artifact_ok = bool(definition.executable_ref) and (
            definition.executable_ref.startswith("sandbox:")
            or await asyncio.to_thread(Path(definition.executable_ref).is_file)
        )
        eval_report = evaluate_tool_activation(
            artifact_exists=artifact_ok,
            content_hash=definition.content_hash,
            expected_hash=expected_hash or definition.content_hash,
            test_passed=bool(report and report.passed),
            test_case_count=len(report.cases) if report else 0,
            schema_valid=bool(definition.input_schema and definition.output_schema),
        )
        if not eval_report.passed:
            failed = [c.name for c in eval_report.checks if not c.passed]
            raise ToolFactoryRejected(f"activation blocked by evaluator: {', '.join(failed)}")

        async def tx(s: AsyncSession) -> tuple[ToolDefinition, list[Event]]:
            await tool_repo.pause_other_active(
                s, principal_id=principal_id, name=definition.name, keep_id=definition.id
            )
            updated = await tool_repo.set_definition_status(
                s,
                principal_id=principal_id,
                definition_id=definition_id,
                status=ToolStatus.ACTIVE,
                expected_hash=expected_hash or definition.content_hash,
            )
            if updated is None:
                raise ToolFactoryRejected("tool definition not found")
            event = await _factory_event(s, updated, "activated", {"hash": updated.content_hash})
            return updated, [event]

        try:
            return await self._writer.write(tx)
        except ValueError as e:
            raise ToolFactoryRejected(str(e)) from e

    async def pause(self, *, principal_id: str, definition_id: UUID) -> ToolDefinition:
        return await self._set_status(principal_id, definition_id, ToolStatus.PAUSED, "paused")

    async def retire(self, *, principal_id: str, definition_id: UUID) -> ToolDefinition:
        return await self._set_status(principal_id, definition_id, ToolStatus.RETIRED, "retired")

    async def rollback(self, *, principal_id: str, name: str, to_version: int) -> ToolDefinition:
        """Activate a prior version (by pausing current active and activating the target)."""
        async with self._writer.sm() as s:
            all_defs = await tool_repo.list_definitions(s, principal_id=principal_id)
        matches = [d for d in all_defs if d.name == name and d.version == to_version]
        if not matches:
            raise ToolFactoryRejected(f"no version {to_version} of {name!r}")
        target = matches[0]
        if target.status is ToolStatus.FAILED:
            raise ToolFactoryRejected("cannot rollback to a failed version")
        return await self.activate(
            principal_id=principal_id,
            definition_id=target.id,
            expected_hash=target.content_hash,
        )

    async def run_sandbox_test(self, *, principal_id: str, definition_id: UUID) -> ToolTestReport:
        async with self._writer.sm() as s:
            definition = await tool_repo.get_definition(
                s, principal_id=principal_id, definition_id=definition_id
            )
        if definition is None:
            raise ToolFactoryRejected("tool definition not found")
        try:
            result = await self._sandbox.run_csv_factory_tests(tool_name=definition.name)
        except SandboxError as e:
            raise ToolFactoryRejected(str(e)) from e

        async def tx(s: AsyncSession) -> tuple[ToolTestReport, list[Event]]:
            report = await tool_repo.attach_test_report(
                s,
                definition_id=definition.id,
                passed=result.ok,
                summary=result.summary,
                cases=result.cases,
                content_hash=result.content_hash,
            )
            event = await _factory_event(
                s, definition, "sandbox_tested", {"passed": result.ok, "summary": result.summary}
            )
            return report, [event]

        return await self._writer.write(tx)

    async def execute_active(self, *, principal_id: str, name: str, args: dict[str, Any]) -> dict[str, Any]:
        """Execute only an active hashed version. Draft/retired → rejected."""
        async with self._writer.sm() as s:
            definition = await tool_repo.get_active_by_name(s, principal_id=principal_id, name=name)
        if definition is None:
            raise ToolFactoryRejected(f"no active tool named {name!r}")
        if definition.status is not ToolStatus.ACTIVE:
            raise ToolFactoryRejected(f"tool {name!r} is {definition.status.value}, not active")
        try:
            result = await self._sandbox.execute_tool(
                artifact_path=definition.executable_ref,
                content_hash=definition.content_hash,
                args=args,
            )
        except SandboxError as e:
            raise ToolFactoryRejected(str(e)) from e
        if not result.ok:
            raise ToolFactoryRejected(result.summary)
        payload = result.cases[0].get("result") if result.cases else {"summary": result.summary}

        # On success, draft a skill candidate (owner activates separately).
        await self._maybe_skill_draft(
            principal_id=principal_id,
            tool_name=name,
            evidence_refs=[definition.content_hash, result.run_id],
            result=payload if isinstance(payload, dict) else {},
        )
        return payload if isinstance(payload, dict) else {"result": payload}

    async def activate_skill(self, *, principal_id: str, skill_id: UUID) -> SkillDefinition:
        async def tx(s: AsyncSession) -> tuple[SkillDefinition, list[Event]]:
            from void.persistence import repo

            skill = await tool_repo.get_skill(s, principal_id=principal_id, skill_id=skill_id)
            if skill is None:
                raise ToolFactoryRejected("skill not found")
            if skill.status is SkillStatus.RETIRED:
                raise ToolFactoryRejected("retired skills cannot be activated")
            updated = await tool_repo.set_skill_status(
                s, principal_id=principal_id, skill_id=skill_id, status=SkillStatus.ACTIVE
            )
            if updated is None:
                raise ToolFactoryRejected("skill not found")
            event = await repo.append_event(
                s,
                EventType.SKILL_UPDATED,
                actor=ACTOR_VOID,
                correlation_id=updated.id,
                payload={
                    "skill_id": str(updated.id),
                    "name": updated.name,
                    "version": updated.version,
                    "action": "activated",
                },
            )
            return updated, [event]

        return await self._writer.write(tx)

    async def cancel_all_sandboxes(self) -> list[str]:
        return await self._sandbox.cancel_all()

    async def _set_status(
        self, principal_id: str, definition_id: UUID, status: ToolStatus, action: str
    ) -> ToolDefinition:
        async def tx(s: AsyncSession) -> tuple[ToolDefinition, list[Event]]:
            current = await tool_repo.get_definition(
                s, principal_id=principal_id, definition_id=definition_id
            )
            if current is None:
                raise ToolFactoryRejected("tool definition not found")
            if current.status is ToolStatus.RETIRED and status is not ToolStatus.RETIRED:
                raise ToolFactoryRejected("retired tools have no further transitions")
            updated = await tool_repo.set_definition_status(
                s, principal_id=principal_id, definition_id=definition_id, status=status
            )
            if updated is None:
                raise ToolFactoryRejected("tool definition not found")
            event = await _factory_event(s, updated, action, {})
            return updated, [event]

        return await self._writer.write(tx)

    async def _maybe_skill_draft(
        self,
        *,
        principal_id: str,
        tool_name: str,
        evidence_refs: list[str],
        result: dict[str, Any],
    ) -> SkillDefinition | None:
        steps: list[dict[str, Any]] = [
            {"action": "resolve_workspace_csv", "input": "path"},
            {"action": "summarize_columns", "output_keys": list(result.get("columns") or [])},
            {"action": "return_summary", "rows": result.get("rows")},
        ]
        report = evaluate_skill_candidate(
            tool_name=tool_name, run_ok=True, evidence_refs=evidence_refs, steps=steps
        )
        if not report.passed:
            return None

        async def tx(s: AsyncSession) -> tuple[SkillDefinition, list[Event]]:
            from void.persistence import repo

            skill = await tool_repo.create_skill(
                s,
                principal_id=principal_id,
                created_by=ACTOR_VOID,
                name=f"{tool_name}.procedure",
                description=f"Reviewed procedure for repeating {tool_name} successfully.",
                steps=steps,
                evidence_refs=evidence_refs,
                source_tool=tool_name,
            )
            event = await repo.append_event(
                s,
                EventType.SKILL_UPDATED,
                actor=ACTOR_VOID,
                correlation_id=skill.id,
                payload={
                    "skill_id": str(skill.id),
                    "name": skill.name,
                    "version": skill.version,
                    "action": "drafted",
                    "status": skill.status.value,
                },
            )
            return skill, [event]

        return await self._writer.write(tx)


async def _factory_event(
    s: AsyncSession, definition: ToolDefinition, action: str, extra: dict[str, Any]
) -> Event:
    from void.persistence import repo

    return await repo.append_event(
        s,
        EventType.TOOL_FACTORY_UPDATED,
        actor=ACTOR_VOID,
        correlation_id=definition.id,
        payload={
            "definition_id": str(definition.id),
            "name": definition.name,
            "version": definition.version,
            "status": definition.status.value,
            "action": action,
            **extra,
        },
    )


# Re-export for callers that validate before calling propose.
__all__ = [
    "ToolFactoryRejected",
    "ToolFactoryService",
    "ToolProposalSpec",
    "validate_proposal",
]

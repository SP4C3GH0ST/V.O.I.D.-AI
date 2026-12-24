"""PostgreSQL persistence for factory tools, test reports, and learned skills."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from void.domain.models import (
    EffectClass,
    SandboxProfile,
    SkillDefinition,
    SkillStatus,
    ToolDefinition,
    ToolStatus,
    ToolTestReport,
    utcnow,
)
from void.persistence.tables import SkillDefinitionRow, ToolDefinitionRow, ToolTestReportRow
from void.tools.factory import ToolProposalSpec


def _tool(row: ToolDefinitionRow) -> ToolDefinition:
    return ToolDefinition(
        id=row.id,
        principal_id=row.principal_id,
        name=row.name,
        version=row.version,
        description=row.description,
        input_schema=json.loads(row.input_schema_json),
        output_schema=json.loads(row.output_schema_json),
        executable_ref=row.executable_ref,
        content_hash=row.content_hash,
        required_capabilities=json.loads(row.required_capabilities_json),
        effect_class=EffectClass(row.effect_class),
        sandbox_profile=SandboxProfile(row.sandbox_profile),
        test_report_artifact=row.test_report_artifact,
        license_ref=row.license_ref,
        status=ToolStatus(row.status),
        created_by=row.created_by,
        approved_at=row.approved_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _report(row: ToolTestReportRow) -> ToolTestReport:
    return ToolTestReport(
        id=row.id,
        definition_id=row.definition_id,
        passed=row.passed,
        summary=row.summary,
        cases=json.loads(row.cases_json),
        content_hash=row.content_hash,
        created_at=row.created_at,
    )


def _skill(row: SkillDefinitionRow) -> SkillDefinition:
    return SkillDefinition(
        id=row.id,
        principal_id=row.principal_id,
        name=row.name,
        version=row.version,
        description=row.description,
        steps=json.loads(row.steps_json),
        evidence_refs=json.loads(row.evidence_refs_json),
        source_tool=row.source_tool,
        status=SkillStatus(row.status),
        created_by=row.created_by,
        approved_at=row.approved_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


async def create_definition(
    s: AsyncSession,
    *,
    principal_id: str,
    created_by: str,
    spec: ToolProposalSpec,
    content_hash: str,
    executable_ref: str,
    status: ToolStatus = ToolStatus.DRAFT,
) -> ToolDefinition:
    highest = await s.scalar(
        select(func.max(ToolDefinitionRow.version)).where(
            ToolDefinitionRow.principal_id == principal_id,
            ToolDefinitionRow.name == spec.name,
        )
    )
    now = utcnow()
    row = ToolDefinitionRow(
        id=uuid4(),
        principal_id=principal_id,
        name=spec.name,
        version=int(highest or 0) + 1,
        description=spec.description,
        input_schema_json=json.dumps(spec.input_schema, sort_keys=True),
        output_schema_json=json.dumps(spec.output_schema, sort_keys=True),
        executable_ref=executable_ref,
        content_hash=content_hash,
        required_capabilities_json=json.dumps(list(spec.required_capabilities)),
        effect_class=spec.effect_class.value,
        sandbox_profile=spec.sandbox_profile.value,
        test_report_artifact=None,
        license_ref=spec.license_ref,
        status=status.value,
        created_by=created_by,
        approved_at=None,
        created_at=now,
        updated_at=now,
    )
    s.add(row)
    await s.flush()
    return _tool(row)


async def get_definition(s: AsyncSession, *, principal_id: str, definition_id: UUID) -> ToolDefinition | None:
    row = await s.get(ToolDefinitionRow, definition_id)
    if row is None or row.principal_id != principal_id:
        return None
    return _tool(row)


async def get_active_by_name(s: AsyncSession, *, principal_id: str, name: str) -> ToolDefinition | None:
    row = await s.scalar(
        select(ToolDefinitionRow)
        .where(
            ToolDefinitionRow.principal_id == principal_id,
            ToolDefinitionRow.name == name,
            ToolDefinitionRow.status == ToolStatus.ACTIVE.value,
        )
        .order_by(ToolDefinitionRow.version.desc())
        .limit(1)
    )
    return _tool(row) if row else None


async def list_definitions(s: AsyncSession, *, principal_id: str, limit: int = 100) -> list[ToolDefinition]:
    rows = await s.scalars(
        select(ToolDefinitionRow)
        .where(ToolDefinitionRow.principal_id == principal_id)
        .order_by(ToolDefinitionRow.name, ToolDefinitionRow.version.desc())
        .limit(max(1, min(limit, 500)))
    )
    return [_tool(r) for r in rows]


async def set_definition_status(
    s: AsyncSession,
    *,
    principal_id: str,
    definition_id: UUID,
    status: ToolStatus,
    test_report_artifact: str | None = None,
    expected_hash: str | None = None,
) -> ToolDefinition | None:
    """Move lifecycle status only. Activation may bind to content_hash."""
    row = await s.scalar(
        select(ToolDefinitionRow)
        .where(ToolDefinitionRow.id == definition_id, ToolDefinitionRow.principal_id == principal_id)
        .with_for_update()
    )
    if row is None:
        return None
    if expected_hash is not None and row.content_hash != expected_hash:
        raise ValueError("content_hash mismatch: tool content changed since review")
    row.status = status.value
    row.updated_at = utcnow()
    if status is ToolStatus.ACTIVE and row.approved_at is None:
        row.approved_at = row.updated_at
    if test_report_artifact is not None:
        row.test_report_artifact = test_report_artifact
    await s.flush()
    return _tool(row)


async def pause_other_active(s: AsyncSession, *, principal_id: str, name: str, keep_id: UUID) -> None:
    """When activating a version, pause every other active version of the same tool name."""
    await s.execute(
        update(ToolDefinitionRow)
        .where(
            ToolDefinitionRow.principal_id == principal_id,
            ToolDefinitionRow.name == name,
            ToolDefinitionRow.status == ToolStatus.ACTIVE.value,
            ToolDefinitionRow.id != keep_id,
        )
        .values(status=ToolStatus.PAUSED.value, updated_at=utcnow())
    )


async def attach_test_report(
    s: AsyncSession,
    *,
    definition_id: UUID,
    passed: bool,
    summary: str,
    cases: list[dict[str, Any]],
    content_hash: str,
) -> ToolTestReport:
    row = ToolTestReportRow(
        id=uuid4(),
        definition_id=definition_id,
        passed=passed,
        summary=summary,
        cases_json=json.dumps(cases),
        content_hash=content_hash,
        created_at=utcnow(),
    )
    s.add(row)
    await s.flush()
    return _report(row)


async def latest_report(s: AsyncSession, *, definition_id: UUID) -> ToolTestReport | None:
    row = await s.scalar(
        select(ToolTestReportRow)
        .where(ToolTestReportRow.definition_id == definition_id)
        .order_by(ToolTestReportRow.created_at.desc())
        .limit(1)
    )
    return _report(row) if row else None


async def create_skill(
    s: AsyncSession,
    *,
    principal_id: str,
    created_by: str,
    name: str,
    description: str,
    steps: list[dict[str, Any]],
    evidence_refs: list[str],
    source_tool: str | None,
) -> SkillDefinition:
    highest = await s.scalar(
        select(func.max(SkillDefinitionRow.version)).where(
            SkillDefinitionRow.principal_id == principal_id,
            SkillDefinitionRow.name == name,
        )
    )
    now = utcnow()
    row = SkillDefinitionRow(
        id=uuid4(),
        principal_id=principal_id,
        name=name,
        version=int(highest or 0) + 1,
        description=description,
        steps_json=json.dumps(steps),
        evidence_refs_json=json.dumps(evidence_refs),
        source_tool=source_tool,
        status=SkillStatus.DRAFT.value,
        created_by=created_by,
        approved_at=None,
        created_at=now,
        updated_at=now,
    )
    s.add(row)
    await s.flush()
    return _skill(row)


async def get_skill(s: AsyncSession, *, principal_id: str, skill_id: UUID) -> SkillDefinition | None:
    row = await s.get(SkillDefinitionRow, skill_id)
    if row is None or row.principal_id != principal_id:
        return None
    return _skill(row)


async def list_skills(s: AsyncSession, *, principal_id: str, limit: int = 100) -> list[SkillDefinition]:
    rows = await s.scalars(
        select(SkillDefinitionRow)
        .where(SkillDefinitionRow.principal_id == principal_id)
        .order_by(SkillDefinitionRow.name, SkillDefinitionRow.version.desc())
        .limit(max(1, min(limit, 500)))
    )
    return [_skill(r) for r in rows]


async def set_skill_status(
    s: AsyncSession,
    *,
    principal_id: str,
    skill_id: UUID,
    status: SkillStatus,
) -> SkillDefinition | None:
    row = await s.scalar(
        select(SkillDefinitionRow)
        .where(SkillDefinitionRow.id == skill_id, SkillDefinitionRow.principal_id == principal_id)
        .with_for_update()
    )
    if row is None:
        return None
    row.status = status.value
    row.updated_at = utcnow()
    if status is SkillStatus.ACTIVE and row.approved_at is None:
        row.approved_at = row.updated_at
    await s.flush()
    return _skill(row)

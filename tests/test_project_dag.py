"""Phase 6 unit tests: DAG validation, topological ordering, cycle detection, and DST-safe weekly scheduling."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from void.domain.models import NodeKind, ProjectEdgeSpec, ProjectNodeSpec
from void.projects.dag import (
    DEPTHS,
    SAVES,
    ProjectPlanError,
    demo_report_plan,
    next_weekly_run,
    owner_made,
    task_plan,
    validate_dag,
)


def test_validate_dag_orders_topologically() -> None:
    nodes = [
        ProjectNodeSpec(id="c", kind=NodeKind.NOTIFY, title="Notify"),
        ProjectNodeSpec(id="a", kind=NodeKind.AGENT, title="Research"),
        ProjectNodeSpec(id="b", kind=NodeKind.ARTIFACT, title="Write"),
    ]
    edges = [
        ProjectEdgeSpec(source="a", target="b"),
        ProjectEdgeSpec(source="b", target="c"),
    ]
    ordered = validate_dag(nodes, edges)
    assert [n.id for n in ordered] == ["a", "b", "c"]


def test_validate_dag_rejects_cycles_and_invalid_plans() -> None:
    a = ProjectNodeSpec(id="a", kind=NodeKind.AGENT, title="A")
    b = ProjectNodeSpec(id="b", kind=NodeKind.AGENT, title="B")

    with pytest.raises(ProjectPlanError, match="cycle"):
        validate_dag(
            [a, b], [ProjectEdgeSpec(source="a", target="b"), ProjectEdgeSpec(source="b", target="a")]
        )

    with pytest.raises(ProjectPlanError, match="self-loop"):
        validate_dag([a], [ProjectEdgeSpec(source="a", target="a")])

    with pytest.raises(ProjectPlanError, match="unknown"):
        validate_dag([a], [ProjectEdgeSpec(source="a", target="missing")])

    with pytest.raises(ProjectPlanError, match="passwords"):
        validate_dag(
            [ProjectNodeSpec(id="a", kind=NodeKind.AGENT, title="A", prompt="password = hunter2")], []
        )

    with pytest.raises(ProjectPlanError, match="at least one"):
        validate_dag([], [])


def test_demo_report_plan_is_valid_five_node_dag() -> None:
    name, desc, nodes, edges = demo_report_plan("Indian renewable energy")
    assert "Indian renewable energy" in name
    assert desc
    ordered = validate_dag(nodes, edges)
    assert [n.id for n in ordered] == [
        "research",
        "review",
        "approve_publish",
        "write_artifact",
        "notify_done",
    ]


def test_task_plan_depth_saves_and_offline_thesis() -> None:
    _name, desc, nodes, edges = task_plan(
        "solar policy", online=True, depth="medium", saves=["note", "docx", "sheet"]
    )
    assert "medium" in desc
    ids = [n.id for n in nodes]
    # Filling in and activating the task is the approval, so it does not stop again before saving.
    assert ids[:2] == ["research", "review"] and "approve_publish" not in ids
    assert owner_made(nodes)
    assert not owner_made(demo_report_plan("solar policy")[2])
    assert "write_note" in ids and "write_docx" in ids and "write_sheet" in ids
    assert "write_ppt" not in ids
    validate_dag(nodes, edges)
    with pytest.raises(ProjectPlanError, match="thesis"):
        task_plan("solar policy", online=False, depth="thesis")
    with pytest.raises(ProjectPlanError, match="unknown save format"):
        task_plan("solar policy", online=True, depth="brief", saves=["stone tablet"])


def test_next_weekly_run_handles_dst_and_invalid_timezone() -> None:
    # Just before US spring-forward DST (2026-03-08 02:00 America/New_York)
    before_dst = datetime(2026, 3, 7, 15, 0, tzinfo=UTC)
    nxt = next_weekly_run(timezone="America/New_York", weekday=6, hour=9, minute=0, after=before_dst)
    # Sunday 2026-03-08 09:00 EDT is 13:00 UTC (UTC-4 after spring forward)
    assert nxt == datetime(2026, 3, 8, 13, 0, tzinfo=UTC)

    with pytest.raises(ProjectPlanError, match="timezone"):
        next_weekly_run(timezone="Not/A_Zone", weekday=0, hour=9, minute=0)


@pytest.mark.parametrize("depth", DEPTHS)
def test_every_depth_saves_in_every_format(depth: str) -> None:
    _name, _desc, nodes, _edges = task_plan("solar policy", depth=depth, saves=list(SAVES))
    effects = {n.id: n.effect_key for n in nodes if (n.effect_key or "").startswith("save_")}
    assert effects["write_artifact"] == "save_artifact" and effects["write_pdf"] == "save_pdf"
    assert len(effects) == len(SAVES)
    nodes = task_plan("solar policy", depth=depth)[2]
    assert [n.effect_key for n in nodes if n.kind is NodeKind.ARTIFACT] == ["save_artifact"]

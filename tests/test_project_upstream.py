"""Artifact nodes must receive research/review text, not only the approval stub."""

from services.api.project_service import ProjectService
from void.domain.models import NodeKind
from void.projects.dag import demo_report_plan, dependencies_of


def test_artifact_upstream_includes_research_not_just_approval() -> None:
    _title, _desc, nodes, edges = demo_report_plan("solar policy")
    deps = dependencies_of(edges)
    outputs = {
        "research": "Solar roofs grew 12% in 2025. Source: https://example.com/a",
        "review": "## Solar policy\n\nSolar roofs grew 12% in 2025 ([source](https://example.com/a)).",
        "approve_publish": "Approved by owner.",
    }
    text = ProjectService._upstream_context("write_artifact", deps, outputs, nodes)
    assert "12%" in text
    assert "example.com" in text
    assert "Approved by owner" not in text


def test_demo_plan_has_artifact_after_approval() -> None:
    _title, _desc, nodes, edges = demo_report_plan("widgets")
    kinds = {n.id: n.kind for n in nodes}
    assert kinds["write_artifact"] is NodeKind.ARTIFACT
    assert any(e.source == "approve_publish" and e.target == "write_artifact" for e in edges)

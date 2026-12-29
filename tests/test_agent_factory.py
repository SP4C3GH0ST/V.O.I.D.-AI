"""Phase 5 factory rules: fail-closed validation, the trio template, and child intersections."""

from __future__ import annotations

import math

import pytest

from void.agents.factory import (
    READ_ONLY_TOOLS,
    ProposalRejected,
    ProposalSpec,
    intersect_child,
    propose_trio,
    validate_proposal,
)
from void.domain.models import AgentLifecycle


def _valid(**overrides: object) -> ProposalSpec:
    base: dict[str, object] = {
        "name": "Solar Researcher",
        "purpose": "Research solar policy from public sources.",
        "instruction": "Cite every claim with a URL and date.",
        "tool_allowlist": ["web_search", "read_page"],
        "memory_scopes": ["project:solar-policy"],
        "lifecycle": AgentLifecycle.PERSISTENT,
    }
    base.update(overrides)
    return validate_proposal(**base)  # type: ignore[arg-type]


def test_valid_proposal_passes_and_dedupes_tools() -> None:
    spec = _valid(tool_allowlist=["read_page", "web_search", "read_page"])
    assert spec.tool_allowlist == ("read_page", "web_search")
    assert spec.memory_scopes == ("project:solar-policy",)


@pytest.mark.parametrize(
    "overrides",
    [
        {"tool_allowlist": ["shell"]},
        {"tool_allowlist": ["run_code"]},
        {"tool_allowlist": []},
        {"memory_scopes": ["*"]},
        {"memory_scopes": ["all"]},
        {"memory_scopes": ["project:*"]},
        {"memory_scopes": ["secret-scope"]},
        {"timeout_seconds": 0},
        {"timeout_seconds": 601},
        {"max_steps": 0},
        {"max_steps": 13},
        {"max_children": 4},
        {"max_children": -1},
        {"cost_budget_usd": -1.0},
        {"cost_budget_usd": 11.0},
        {"cost_budget_usd": math.inf},
        {"cost_budget_usd": math.nan},
        {"name": ""},
        {"name": "bad/name"},
        {"purpose": ""},
        {"instruction": ""},
        {"instruction": "the api key is sk-1234567890abcdef please use it"},
        {"instruction": "password = hunter2"},
    ],
)
def test_invalid_proposals_are_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(ProposalRejected):
        _valid(**overrides)


def test_trio_roles_and_tools() -> None:
    trio = propose_trio("solar policy")
    assert [d.name for d in trio] == [
        "Solar policy Researcher",
        "Solar policy Writer",
        "Solar policy Reviewer",
    ]
    researcher, writer, reviewer = trio
    assert set(researcher.tool_allowlist) <= READ_ONLY_TOOLS
    assert set(writer.tool_allowlist) == {"create_document", "read_page"}
    assert set(reviewer.tool_allowlist) <= READ_ONLY_TOOLS
    for spec in trio:
        assert spec.lifecycle is AgentLifecycle.PERSISTENT
        assert spec.memory_scopes == ("project:solar-policy",)
        assert spec.max_children == 0
        assert "untrusted" in spec.instruction or spec is not researcher


def test_trio_names_stay_within_eighty_characters() -> None:
    topic = "Acme Monitor Brightness Automation and a very long owner guideline title here"
    trio = propose_trio(topic)
    assert all(len(spec.name) <= 80 for spec in trio)


def test_trio_rejects_empty_topic() -> None:
    with pytest.raises(ProposalRejected):
        propose_trio("  ")


def test_child_intersection_narrows_and_rejects_widening() -> None:
    tools, scopes, budget = intersect_child(
        parent_tools=["web_search", "read_page", "create_document"],
        parent_scopes=["project:solar", "global"],
        parent_budget_usd=2.0,
        child_tools=["read_page"],
        child_scopes=["project:solar"],
        child_budget_usd=1.0,
    )
    assert tools == ("read_page",)
    assert scopes == ("project:solar",)
    assert budget == 1.0

    with pytest.raises(ProposalRejected):
        intersect_child(
            parent_tools=["read_page"],
            parent_scopes=["global"],
            parent_budget_usd=0.0,
            child_tools=["create_document"],
            child_scopes=["global"],
            child_budget_usd=0.0,
        )
    with pytest.raises(ProposalRejected):
        intersect_child(
            parent_tools=["read_page"],
            parent_scopes=["global"],
            parent_budget_usd=0.0,
            child_tools=["read_page"],
            child_scopes=["project:other"],
            child_budget_usd=0.0,
        )
    with pytest.raises(ProposalRejected):
        intersect_child(
            parent_tools=["read_page"],
            parent_scopes=["global"],
            parent_budget_usd=1.0,
            child_tools=["read_page"],
            child_scopes=["global"],
            child_budget_usd=5.0,
        )

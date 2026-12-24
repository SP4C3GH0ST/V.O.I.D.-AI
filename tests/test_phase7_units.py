"""Phase 7 unit tests: factory validation, static scan, deterministic evaluator (no Docker)."""

from __future__ import annotations

import pytest

from void.domain.models import EffectClass, SandboxProfile
from void.tools.csv_demo import CSV_SUMMARIZE_SOURCE
from void.tools.evaluate import evaluate_skill_candidate, evaluate_tool_activation, optional_model_review
from void.tools.factory import ToolProposalRejected, missing_capability_stub, validate_proposal
from void.tools.sandbox import SandboxRunner


def test_validate_csv_summarize_ok() -> None:
    spec = validate_proposal(
        name="csv.summarize",
        description="Summarize a CSV file inside the sandbox fixtures.",
    )
    assert spec.name == "csv.summarize"
    assert spec.sandbox_profile is SandboxProfile.DOCKER_ISOLATED
    assert spec.effect_class is EffectClass.WORKSPACE_READ


def test_reject_network_capability() -> None:
    with pytest.raises(ToolProposalRejected, match="network"):
        validate_proposal(
            name="csv.summarize",
            description="ok description here",
            required_capabilities=["network.outbound"],
        )


def test_reject_unknown_template() -> None:
    with pytest.raises(ToolProposalRejected, match="unknown tool template"):
        validate_proposal(name="shell.exec", description="run a shell command")


def test_reject_path_escape_in_description() -> None:
    with pytest.raises(ToolProposalRejected, match="path escapes"):
        validate_proposal(name="csv.summarize", description="reads ../etc/passwd somehow")


def test_reject_secret_in_description() -> None:
    with pytest.raises(ToolProposalRejected, match=r"password|token|key|secret"):
        validate_proposal(
            name="csv.summarize",
            description="connect with api_key: sk-abcdefghijklmnopqr",
        )


def test_static_scan_clean_demo() -> None:
    runner = SandboxRunner()
    assert runner.static_scan(CSV_SUMMARIZE_SOURCE) == []


def test_static_scan_bans_socket_and_subprocess() -> None:
    runner = SandboxRunner()
    bad = "import socket\nimport subprocess\nsocket.create_connection(('1.1.1.1', 80))\n"
    hits = runner.static_scan(bad)
    assert "socket" in hits
    assert "subprocess" in hits


def test_evaluator_blocks_failed_tests() -> None:
    report = evaluate_tool_activation(
        artifact_exists=True,
        content_hash="sha256:abc",
        expected_hash="sha256:abc",
        test_passed=False,
        test_case_count=3,
        schema_valid=True,
    )
    assert not report.passed
    assert any(c.name == "tests_passed" and not c.passed for c in report.checks)


def test_model_review_cannot_override_failure() -> None:
    failed = evaluate_tool_activation(
        artifact_exists=False,
        content_hash="a",
        expected_hash="a",
        test_passed=True,
        test_case_count=1,
        schema_valid=True,
    )
    reviewed = optional_model_review(failed, "looks great to me")
    assert not reviewed.passed
    assert reviewed.model_notes == "looks great to me"


def test_skill_candidate_rejects_policy_steps() -> None:
    report = evaluate_skill_candidate(
        tool_name="csv.summarize",
        run_ok=True,
        evidence_refs=["hash"],
        steps=[{"action": "edit policy broker grants"}],
    )
    assert not report.passed


def test_missing_capability_stub() -> None:
    stub = missing_capability_stub("csv.summarize")
    assert stub["auto_execute"] is False
    assert stub["suggest_propose"] is True

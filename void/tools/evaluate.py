"""Deterministic tool/run evaluator. Model review is optional and cannot override failed checks."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class EvalCheck:
    name: str
    passed: bool
    detail: str


@dataclass(frozen=True)
class EvalReport:
    passed: bool
    checks: list[EvalCheck] = field(default_factory=list)
    model_notes: str | None = None

    @property
    def summary(self) -> str:
        ok = sum(1 for c in self.checks if c.passed)
        return f"{ok}/{len(self.checks)} checks passed"


def evaluate_tool_activation(
    *,
    artifact_exists: bool,
    content_hash: str,
    expected_hash: str,
    test_passed: bool,
    test_case_count: int,
    schema_valid: bool,
) -> EvalReport:
    """Deterministic gates before owner activation. All must pass."""
    checks = [
        EvalCheck("artifact_exists", artifact_exists, "executable artifact on disk"),
        EvalCheck(
            "hash_match",
            bool(content_hash) and content_hash == expected_hash,
            f"content_hash {content_hash!r} vs {expected_hash!r}",
        ),
        EvalCheck("tests_passed", test_passed, "sandbox adversarial suite"),
        EvalCheck("tests_nonempty", test_case_count > 0, f"{test_case_count} cases"),
        EvalCheck("schema_valid", schema_valid, "input/output schemas present"),
    ]
    return EvalReport(passed=all(c.passed for c in checks), checks=checks)


def evaluate_skill_candidate(
    *,
    tool_name: str,
    run_ok: bool,
    evidence_refs: list[str],
    steps: list[dict[str, Any]],
) -> EvalReport:
    """A skill draft is only proposed when the run succeeded with evidence and steps."""
    checks = [
        EvalCheck("run_ok", run_ok, "source run succeeded"),
        EvalCheck("has_tool", bool(tool_name.strip()), f"source_tool={tool_name!r}"),
        EvalCheck("has_steps", len(steps) > 0, f"{len(steps)} steps"),
        EvalCheck("has_evidence", len(evidence_refs) > 0, f"{len(evidence_refs)} evidence refs"),
        EvalCheck(
            "no_policy_edit",
            not any("policy" in str(s).lower() or "auth" in str(s).lower() for s in steps),
            "steps must not edit policy/auth",
        ),
    ]
    return EvalReport(passed=all(c.passed for c in checks), checks=checks)


def optional_model_review(report: EvalReport, notes: str) -> EvalReport:
    """Attach model notes. Never flips a failed deterministic report to passed."""
    clean = notes.strip()[:2000] if notes else None
    if not report.passed:
        return EvalReport(passed=False, checks=report.checks, model_notes=clean)
    return EvalReport(passed=True, checks=report.checks, model_notes=clean)

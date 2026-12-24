"""Tool Factory: validates proposals. Rejects secrets, network profiles, path escapes, unbounded resources.

A proposal is plain data (schemas, effect class, sandbox profile). Generation happens only in the sandbox.
Approved definitions are immutable; changes are new versions. Activation binds to content_hash.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from void.domain.models import EffectClass, SandboxProfile
from void.memory import looks_like_secret

MAX_NAME_CHARS = 80
MAX_DESCRIPTION_CHARS = 500
MAX_SCHEMA_CHARS = 8_000
MAX_CAPABILITIES = 8
ALLOWED_NAMES = frozenset({"csv.summarize"})
_NAME = re.compile(r"[a-z][a-z0-9_.]{1,79}")
_PATH_ESCAPE = re.compile(r"(?:\.\./|\.\.\\|/etc/|/windows/|c:\\\\|%localappdata%|%userprofile%)", re.I)


class ToolProposalRejected(ValueError):
    """The proposal broke a factory rule. Safe to show to the owner."""


@dataclass(frozen=True)
class ToolProposalSpec:
    """A validated tool proposal, ready to generate and store as a draft."""

    name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    required_capabilities: tuple[str, ...]
    effect_class: EffectClass
    sandbox_profile: SandboxProfile
    license_ref: str
    source_hint: str


def _clean_text(value: str, field: str, max_chars: int) -> str:
    clean = value.strip()
    if not clean:
        raise ToolProposalRejected(f"{field} must not be empty")
    if len(clean) > max_chars:
        raise ToolProposalRejected(f"{field} exceeds {max_chars} characters")
    if looks_like_secret(clean):
        raise ToolProposalRejected(f"{field} must not contain passwords, tokens, or keys")
    if _PATH_ESCAPE.search(clean):
        raise ToolProposalRejected(f"{field} must not contain host path escapes")
    return clean


def _validate_schema(schema: dict[str, Any], field: str) -> dict[str, Any]:
    try:
        encoded = json.dumps(schema, sort_keys=True)
    except (TypeError, ValueError) as e:
        raise ToolProposalRejected(f"{field} must be JSON-serializable") from e
    if len(encoded) > MAX_SCHEMA_CHARS:
        raise ToolProposalRejected(f"{field} exceeds {MAX_SCHEMA_CHARS} characters")
    if looks_like_secret(encoded):
        raise ToolProposalRejected(f"{field} must not contain secrets")
    if _PATH_ESCAPE.search(encoded):
        raise ToolProposalRejected(f"{field} must not contain host path escapes")
    if not isinstance(schema, dict) or "type" not in schema:
        raise ToolProposalRejected(f"{field} must be an object schema with a type")
    return schema


def validate_proposal(
    *,
    name: str,
    description: str,
    input_schema: dict[str, Any] | None = None,
    output_schema: dict[str, Any] | None = None,
    required_capabilities: list[str] | None = None,
    effect_class: EffectClass | str = EffectClass.WORKSPACE_READ,
    sandbox_profile: SandboxProfile | str = SandboxProfile.DOCKER_ISOLATED,
    license_ref: str = "owner-generated",
    source_hint: str = "",
) -> ToolProposalSpec:
    """Validate a proposal against factory caps. Raises ToolProposalRejected with an owner-safe reason."""
    clean_name = _clean_text(name, "name", MAX_NAME_CHARS).lower()
    if not _NAME.fullmatch(clean_name):
        raise ToolProposalRejected("name must be dotted lowercase (e.g. csv.summarize)")
    if clean_name not in ALLOWED_NAMES:
        allowed = ", ".join(sorted(ALLOWED_NAMES))
        raise ToolProposalRejected(f"unknown tool template {clean_name!r}; Phase 7 allows: {allowed}")

    clean_description = _clean_text(description, "description", MAX_DESCRIPTION_CHARS)
    clean_license = _clean_text(license_ref, "license_ref", 128)
    clean_hint = source_hint.strip()
    if clean_hint:
        clean_hint = _clean_text(clean_hint, "source_hint", 2000)

    if isinstance(effect_class, str):
        try:
            effect = EffectClass(effect_class)
        except ValueError as e:
            raise ToolProposalRejected(f"unknown effect_class {effect_class!r}") from e
    else:
        effect = effect_class

    if isinstance(sandbox_profile, str):
        try:
            profile = SandboxProfile(sandbox_profile)
        except ValueError as e:
            raise ToolProposalRejected(f"unknown sandbox_profile {sandbox_profile!r}") from e
    else:
        profile = sandbox_profile

    # Network-requiring profiles are never granted in Phase 7.
    if profile is SandboxProfile.NONE and effect is not EffectClass.COMPUTE:
        raise ToolProposalRejected("sandbox_profile none is only allowed for pure compute stubs")
    if profile is not SandboxProfile.DOCKER_ISOLATED:
        raise ToolProposalRejected("Phase 7 generated tools must use docker_isolated sandbox")

    caps = tuple(dict.fromkeys(c.strip() for c in (required_capabilities or []) if c.strip()))
    if len(caps) > MAX_CAPABILITIES:
        raise ToolProposalRejected(f"required_capabilities exceeds {MAX_CAPABILITIES}")
    for cap in caps:
        if looks_like_secret(cap) or _PATH_ESCAPE.search(cap):
            raise ToolProposalRejected(f"invalid capability {cap!r}")
        if "network" in cap.lower() or "socket" in cap.lower():
            raise ToolProposalRejected("network capabilities are not granted to factory tools")

    default_in = {
        "type": "object",
        "properties": {"path": {"type": "string", "description": "Workspace-relative CSV path"}},
        "required": ["path"],
        "additionalProperties": False,
    }
    default_out = {
        "type": "object",
        "properties": {
            "rows": {"type": "integer"},
            "columns": {"type": "array", "items": {"type": "string"}},
            "summary": {"type": "object"},
        },
        "required": ["rows", "columns", "summary"],
    }

    return ToolProposalSpec(
        name=clean_name,
        description=clean_description,
        input_schema=_validate_schema(input_schema or default_in, "input_schema"),
        output_schema=_validate_schema(output_schema or default_out, "output_schema"),
        required_capabilities=caps,
        effect_class=effect,
        sandbox_profile=profile,
        license_ref=clean_license,
        source_hint=clean_hint,
    )


def missing_capability_stub(tool_name: str) -> dict[str, Any]:
    """Structured proposal stub when a toolbox/agent asks for an unavailable tool. Never auto-executes."""
    name = tool_name.strip().lower()
    return {
        "kind": "missing_capability",
        "requested_tool": name,
        "message": f"No registered tool named {name!r}. Propose one via the tool factory if it is an allowed template.",
        "auto_execute": False,
        "suggest_propose": name in ALLOWED_NAMES,
    }

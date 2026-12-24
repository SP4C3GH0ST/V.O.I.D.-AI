"""Parse and repair model tool-call arguments. Ollama sometimes emits almost-JSON (bare =formulas, trailing commas)."""

from __future__ import annotations

import json
import re
from typing import Any


def parse_tool_args(raw: Any) -> dict[str, Any]:
    """Return a dict of tool arguments. Empty dict when nothing usable can be recovered."""
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str):
        return {}
    text = raw.strip()
    if not text:
        return {}
    for candidate in (text, _repair(text)):
        try:
            value = json.loads(candidate)
        except (json.JSONDecodeError, TypeError, ValueError):
            continue
        if isinstance(value, dict):
            return value
    return {}


def _repair(text: str) -> str:
    """Best-effort fixes for common local-model tool JSON mistakes."""
    fixed = text
    # Python-style True/False/None
    fixed = re.sub(r"\bTrue\b", "true", fixed)
    fixed = re.sub(r"\bFalse\b", "false", fixed)
    fixed = re.sub(r"\bNone\b", "null", fixed)
    # Trailing commas before } or ]
    fixed = re.sub(r",(\s*[}\]])", r"\1", fixed)
    # Bare Excel formulas after [ or , : =SUM(B2:B4) or =B2-B3 → quoted strings
    fixed = re.sub(
        r"([\[,]\s*)(=[A-Za-z0-9_$:,.()+\-*/%<>=& ]+)",
        lambda m: m.group(1) + json.dumps(m.group(2).rstrip()),
        fixed,
    )
    # Single-quoted strings → double-quoted (simple cases)
    if "'" in fixed and '"' not in fixed:
        fixed = fixed.replace("'", '"')
    return fixed

"""Exact action binding (spec 8.1, T17). Pure functions: no I/O, nothing here authorizes by itself."""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from typing import Any

APPROVAL_TTL = timedelta(minutes=5)


def canonical_args(args: dict[str, Any]) -> str:
    """Stable rendering of tool arguments. Key order and whitespace never affect the hash."""
    return json.dumps(args, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def approval_hash(tool: str, version: int, args: dict[str, Any]) -> str:
    """Bind an approval to one tool, one version and one exact argument set."""
    material = f"{tool}@v{version}\n{canonical_args(args)}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()

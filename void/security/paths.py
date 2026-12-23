"""Resolve untrusted relative paths inside an approved workspace root, failing closed (spec 7.2, T05).

Rejected: absolute and drive-relative paths, UNC and device paths, parent traversal, alternate data
streams, Windows reserved device names, trailing dots/spaces, and any symlink, junction or other
reparse point anywhere between the root and the target (whether or not it exists yet).
"""

from __future__ import annotations

import os
import re
import stat
from pathlib import Path, PureWindowsPath

_RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³])(\..*)?$", re.IGNORECASE)
_FORBIDDEN_CHARS = set('<>:"|?*') | {chr(c) for c in range(32)}
MAX_RELATIVE_LENGTH = 400


class PathPolicyError(ValueError):
    """The requested path is outside the workspace or uses a forbidden form."""


def _is_reparse_point(p: Path) -> bool:
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        return False
    attrs = getattr(st, "st_file_attributes", 0)
    return bool(attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT) or stat.S_ISLNK(st.st_mode)


def _validate_component(part: str) -> None:
    if part in ("", ".", ".."):
        raise PathPolicyError("Empty, '.' or '..' path components are not allowed")
    if any(ch in _FORBIDDEN_CHARS for ch in part):
        raise PathPolicyError(f"Forbidden character in path component {part!r}")
    if part != part.rstrip(" ."):
        raise PathPolicyError(f"Path component {part!r} ends with a dot or space")
    if _RESERVED.match(part):
        raise PathPolicyError(f"{part!r} is a reserved Windows device name")


def resolve_in_workspace(root: Path, relative: str) -> Path:
    """Return the absolute path for `relative` under `root`, or raise PathPolicyError."""
    if not isinstance(relative, str) or not relative or len(relative) > MAX_RELATIVE_LENGTH:
        raise PathPolicyError("Path must be a non-empty string of reasonable length")
    if relative.startswith(("\\\\", "//")):
        raise PathPolicyError("UNC and device paths are not allowed")
    win = PureWindowsPath(relative)
    if win.drive or win.root or relative.startswith(("/", "\\")):
        raise PathPolicyError("Absolute or drive-relative paths are not allowed")

    parts = [p for p in re.split(r"[\\/]", relative)]
    for part in parts:
        _validate_component(part)

    if not root.is_absolute():
        raise PathPolicyError("Workspace root must be absolute")
    if _is_reparse_point(root):
        raise PathPolicyError("Workspace root must not itself be a link or junction")
    real_root = Path(os.path.realpath(root))

    current = real_root
    for part in parts:
        current = current / part
        if _is_reparse_point(current):
            raise PathPolicyError(f"Path passes through a link or junction at {part!r}")

    resolved = Path(os.path.realpath(current))
    try:
        resolved.relative_to(real_root)
    except ValueError as e:
        raise PathPolicyError("Resolved path escapes the workspace root") from e
    if os.path.normcase(str(resolved)) != os.path.normcase(str(current)):
        raise PathPolicyError("Path resolves to a different location than requested")
    return resolved

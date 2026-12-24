"""Phase 3 pure units: exact action binding, tool schemas, SSRF guard, audio resampling."""

from pathlib import Path

import numpy as np
import pytest

from void.control.approvals import approval_hash, canonical_args
from void.control.tools import ToolValidationError, preview_tool
from void.control.web import WebToolError, validate_public_url
from void.voice.asr import resample_to_16k


def test_hash_is_stable_and_order_insensitive() -> None:
    a = approval_hash("files.write_spreadsheet", 1, {"b": 2, "a": [1, 2]})
    b = approval_hash("files.write_spreadsheet", 1, {"a": [1, 2], "b": 2})
    assert a == b and len(a) == 64
    assert canonical_args({"b": 2, "a": 1}) == '{"a":1,"b":2}'


def test_hash_changes_with_tool_version_and_args() -> None:
    base = approval_hash("windows.open_notepad", 1, {"path": "a.txt", "text": "x"})
    assert base != approval_hash("windows.open_notepad", 2, {"path": "a.txt", "text": "x"})
    assert base != approval_hash("windows.open_notepad", 1, {"path": "a.txt", "text": "y"})
    assert base != approval_hash("windows.screenshot", 1, {"path": "a.txt", "text": "x"})


def test_unknown_tool_and_extra_keys_rejected(tmp_path: Path) -> None:
    with pytest.raises(ToolValidationError):
        preview_tool("shell.run", {"command": "calc"}, tmp_path)
    with pytest.raises(ToolValidationError):
        preview_tool("windows.open_notepad", {"path": "a.txt", "text": "x", "shell": True}, tmp_path)


def test_path_traversal_and_absolute_paths_rejected(tmp_path: Path) -> None:
    for bad in ("../evil.txt", "a/../../evil.txt", "C:/evil.txt", "/evil.txt", "a\\..\\evil.txt"):
        with pytest.raises(ToolValidationError):
            preview_tool("windows.open_notepad", {"path": bad, "text": "x"}, tmp_path)


def test_wrong_extension_rejected(tmp_path: Path) -> None:
    with pytest.raises(ToolValidationError):
        preview_tool("windows.open_notepad", {"path": "notes.md", "text": "x"}, tmp_path)
    with pytest.raises(ToolValidationError):
        preview_tool(
            "files.write_spreadsheet", {"path": "a.csv", "sheet": "S", "headers": ["A"], "rows": []}, tmp_path
        )


def test_spreadsheet_schema_caps(tmp_path: Path) -> None:
    base = {"path": "a.xlsx", "sheet": "S", "headers": ["A"], "rows": [[1]]}
    with pytest.raises(ToolValidationError):
        preview_tool("files.write_spreadsheet", {**base, "headers": []}, tmp_path)
    with pytest.raises(ToolValidationError):
        preview_tool("files.write_spreadsheet", {**base, "rows": [[float("nan")]]}, tmp_path)
    with pytest.raises(ToolValidationError):
        preview_tool("files.write_spreadsheet", {**base, "sheet": "bad/name"}, tmp_path)
    prepared = preview_tool("files.write_spreadsheet", base, tmp_path)
    assert prepared.tool.risk.value == "R1" and prepared.tool.requires_approval


def test_public_url_guard() -> None:
    assert validate_public_url("https://example.com/path?q=1#frag") == "https://example.com/path?q=1"
    for bad in (
        "http://example.com",
        "https://127.0.0.1/admin",
        "https://10.0.0.5/x",
        "https://192.168.1.1/x",
        "https://[::1]/x",
        "https://user:pass@example.com/",
        "https://example.com:8443/",
        "file:///etc/passwd",
    ):
        with pytest.raises(WebToolError):
            validate_public_url(bad)


def test_resample_lengths() -> None:
    samples = np.zeros(22050, dtype=np.float32)
    out = resample_to_16k(samples, 22050)
    assert len(out) == 16000 and out.dtype == np.float32
    assert len(resample_to_16k(samples[:100], 16000)) == 100
    assert len(resample_to_16k(np.zeros(0, dtype=np.float32), 44100)) == 0

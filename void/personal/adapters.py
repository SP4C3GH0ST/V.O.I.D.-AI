"""This PC's lighting and other app adapters. They live outside the product repo."""

from __future__ import annotations

import ast
import importlib.util
import json
import re
from pathlib import Path
from types import ModuleType
from typing import Any

from void.personal.profile import personal_dir

MAX_ADAPTER_CHARS = 40_000
_NAME = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
_ALLOWED_IMPORTS = {
    "json",
    "os",
    "re",
    "time",
    "tempfile",
    "pathlib",
    "base64",
    "typing",
    "dataclasses",
    "__future__",
}
_ALLOWED_FROM = {
    "void.control": {"hands", "ocr"},
    "PIL": {"Image"},
    "pathlib": {"Path"},
    "typing": {"Any"},
}
_BANNED = (
    "subprocess",
    "socket",
    "ctypes",
    "multiprocessing",
    "os.system",
    "os.popen",
    "os.remove",
    "os.unlink",
    "os.rmdir",
    "shutil",
    "eval(",
    "exec(",
    "__import__",
    "winreg",
    "pickle",
    "importlib",
    "requests",
    "httpx",
    "urllib",
    "C:\\Windows",
    "AppData\\Local\\VOID",
)


class AdapterError(ValueError):
    """Safe to show the owner."""


def adapters_dir() -> Path:
    folder = personal_dir() / "adapters"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def key_for(app: str) -> str:
    key = re.sub(r"[^a-z0-9]+", "", (app or "").casefold())
    if not _NAME.match(key):
        raise AdapterError("use a short adapter name of letters and numbers")
    return key


def scan(source: str) -> None:
    text = source or ""
    if not text.strip():
        raise AdapterError("the adapter is empty")
    if len(text) > MAX_ADAPTER_CHARS:
        raise AdapterError("the adapter is too long")
    low = text.lower()
    for banned in _BANNED:
        if banned.lower() in low:
            raise AdapterError(f"personal adapters cannot use {banned}")
    try:
        tree = ast.parse(text)
    except SyntaxError as e:
        raise AdapterError(f"the adapter is not valid Python: {e.msg}") from e
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root not in _ALLOWED_IMPORTS:
                    raise AdapterError(f"personal adapters cannot import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            allowed = _ALLOWED_FROM.get(module)
            if allowed is None and module.split(".")[0] not in _ALLOWED_IMPORTS:
                raise AdapterError(f"personal adapters cannot import from {module or 'that module'}")
            if allowed is not None:
                for alias in node.names:
                    if alias.name not in allowed:
                        raise AdapterError(f"personal adapters cannot import {module}.{alias.name}")
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in {"exec", "eval", "open"}
        ):
            if node.func.id in {"exec", "eval"}:
                raise AdapterError("personal adapters cannot run dynamic code")


def save_adapter(name: str, source: str, *, purpose: str = "") -> dict[str, str]:
    key = key_for(name)
    scan(source)
    path = adapters_dir() / f"{key}.py"
    path.write_text(source, encoding="utf-8")
    meta = {"name": key, "purpose": (purpose or "").strip()[:300], "path": str(path)}
    (adapters_dir() / f"{key}.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def list_adapters() -> list[dict[str, str]]:
    rows = []
    for path in sorted(adapters_dir().glob("*.py")):
        meta_path = path.with_suffix(".json")
        purpose = ""
        if meta_path.is_file():
            try:
                data = json.loads(meta_path.read_text(encoding="utf-8"))
                purpose = str((data or {}).get("purpose") or "")
            except (OSError, json.JSONDecodeError):
                purpose = ""
        rows.append({"name": path.stem, "purpose": purpose})
    return rows


def load(name: str) -> ModuleType:
    key = key_for(name)
    path = adapters_dir() / f"{key}.py"
    if not path.is_file():
        raise AdapterError(f"no personal adapter named {key}")
    source = path.read_text(encoding="utf-8")
    scan(source)
    spec = importlib.util.spec_from_file_location(f"void_personal_adapter_{key}", path)
    if spec is None or spec.loader is None:
        raise AdapterError(f"could not load personal adapter {key}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def lighting() -> tuple[Any, str]:
    from void.personal.profile import lighting_app

    app = lighting_app()
    if not app:
        raise AdapterError("no lighting app is set for this PC")
    return load(app), app

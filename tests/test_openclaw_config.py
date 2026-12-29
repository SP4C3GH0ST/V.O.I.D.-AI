"""T12 (Phase 1 part): local_only produces a config that can only reach local Ollama."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from void.runtime.openclaw_config import TOKEN_ENV, build_config, write_config
from void.settings import Settings


def _settings(tmp_path: Path, **kw: object) -> Settings:
    return Settings(data_dir=tmp_path, **kw)  # type: ignore[arg-type]


def test_only_ollama_provider_on_loopback(tmp_path: Path) -> None:
    cfg = build_config(_settings(tmp_path))
    providers = cfg["models"]["providers"]
    assert list(providers) == ["ollama", "ollama-quick"]
    for p in providers.values():
        assert p["api"] == "ollama" and p["baseUrl"] == "http://127.0.0.1:11434"
        assert all(m["compat"]["supportsTools"] is False for m in p["models"])
    assert all(m["reasoning"] is True for m in providers["ollama"]["models"])
    assert all(m["reasoning"] is False for m in providers["ollama-quick"]["models"])
    assert providers["ollama"]["baseUrl"] == "http://127.0.0.1:11434"
    assert [m["id"] for m in providers["ollama"]["models"]] == [
        "gemma4:12b",
        "qwen3:8b",
        "qwen3:14b",
        "gpt-oss:20b",
    ]
    assert all(m["compat"]["supportsTools"] is False for m in providers["ollama"]["models"])
    assert cfg["plugins"]["allow"] == ["ollama"]
    assert cfg["plugins"]["slots"]["memory"] == "none"
    assert "skill-workshop" in cfg["plugins"]["deny"]
    assert "ollama" not in cfg["plugins"]["deny"]
    assert cfg["agents"]["defaults"]["model"]["primary"] == "ollama/gemma4:12b"


def test_no_outbound_update_or_catalog_requests(tmp_path: Path) -> None:
    cfg = build_config(_settings(tmp_path))
    assert cfg["update"]["checkOnStart"] is False
    assert cfg["models"]["catalogRefresh"]["enabled"] is False


def test_gateway_locked_to_loopback_and_token_not_inlined(tmp_path: Path) -> None:
    s = _settings(tmp_path)
    cfg = build_config(s)
    assert cfg["gateway"]["bind"] == "loopback"
    assert cfg["gateway"]["auth"] == {"mode": "token", "token": "${" + TOKEN_ENV + "}"}
    assert cfg["gateway"]["terminal"]["enabled"] is False
    assert cfg["discovery"]["mdns"]["mode"] == "off"
    write_config(s)
    text = s.openclaw_config_path.read_text(encoding="utf-8")
    assert json.loads(text) == cfg
    assert "${OPENCLAW_GATEWAY_TOKEN}" in text


def test_host_effect_tools_denied(tmp_path: Path) -> None:
    tools = build_config(_settings(tmp_path))["tools"]
    for group in (
        "group:runtime",
        "group:fs",
        "group:ui",
        "group:automation",
        "group:nodes",
        "group:web",
    ):
        assert group in tools["deny"]
    for tool in ("sessions_spawn", "sessions_send", "subagents", "conversations_send"):
        assert tool in tools["deny"]
    assert "session_status" not in tools["deny"]
    assert tools["profile"] == "minimal"
    assert tools["exec"]["security"] == "deny"
    assert tools["elevated"]["enabled"] is False
    assert build_config(_settings(tmp_path))["browser"]["enabled"] is False


def test_void_owns_workspace_persona(tmp_path: Path) -> None:
    s = _settings(tmp_path)
    ws = s.openclaw_workspace_dir
    ws.mkdir(parents=True)
    (ws / "BOOTSTRAP.md").write_text("ask the user to name you; use image_generate", encoding="utf-8")
    (ws / "SOUL.md").write_text("stock template", encoding="utf-8")
    write_config(s)
    assert build_config(s)["agents"]["defaults"]["skipBootstrap"] is True
    assert not (ws / "BOOTSTRAP.md").exists()
    assert "V.O.I.D." in (ws / "IDENTITY.md").read_text(encoding="utf-8")
    assert "stock template" not in (ws / "SOUL.md").read_text(encoding="utf-8")
    agents = (ws / "AGENTS.md").read_text(encoding="utf-8")
    assert "generate or edit images" in agents
    assert "no tools" in agents


@pytest.mark.parametrize(
    "kw",
    [
        {"allowed_local_models": ("ollama/qwen3:8b", "openai/gpt-5"), "default_model": "ollama/qwen3:8b"},
        {"allowed_local_models": ("ollama/",), "default_model": "ollama/"},
        {"default_model": "anthropic/claude"},
        {"ollama_base_url": "http://192.168.1.20:11434"},
        {"ollama_base_url": "https://ollama.com"},
        {"bind": "0.0.0.0"},  # noqa: S104
        {"privacy_mode": "cloud"},
    ],
)
def test_non_local_settings_rejected(tmp_path: Path, kw: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        _settings(tmp_path, **kw)

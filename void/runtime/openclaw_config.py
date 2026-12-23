"""Generates the OpenClaw gateway config VOID supervises. The token is referenced, never written.

Phase 1 is chat only: local Ollama is the sole provider, only the Ollama plugin loads, model tool calling
is off and every host-effect tool group is denied as a second layer. Update checks and the hosted model
catalog refresh are off so the gateway makes no outbound requests.
"""

from __future__ import annotations

import json
import os
from typing import Any

from void.runtime.persona import write_persona
from void.settings import Settings

TOKEN_ENV = "OPENCLAW_GATEWAY_TOKEN"  # noqa: S105
CONTEXT_TOKENS = 32768

DENIED_PLUGINS = ("skill-workshop", "memory-core", "github")

DENIED_TOOLS = (
    "group:automation",
    "group:runtime",
    "group:fs",
    "group:ui",
    "group:nodes",
    "group:web",
    "group:memory",
    "group:messaging",
    "group:media",
    "group:agents",
    "group:github",
    "group:plugins",
    "browser",
    # group:sessions minus session_status, which the supervisor's readiness probe needs.
    "sessions_spawn",
    "sessions_send",
    "sessions_yield",
    "sessions_create",
    "subagents",
    "agents_wait",
    "conversations_send",
    "conversations_turn",
    "suggest_task",
)


def build_config(settings: Settings) -> dict[str, Any]:
    models = [m.removeprefix("ollama/") for m in settings.allowed_local_models]
    return {
        "gateway": {
            "mode": "local",
            "bind": "loopback",
            "port": settings.openclaw_port,
            "auth": {"mode": "token", "token": "${" + TOKEN_ENV + "}"},
            "terminal": {"enabled": False},
            "http": {"endpoints": {"chatCompletions": {"enabled": True}}},
        },
        "discovery": {"mdns": {"mode": "off"}},
        "update": {"checkOnStart": False},
        # Without this marker OpenClaw treats the file as pre-2026.10, ignores skill-workshop policy and adds it
        # to `plugins.allow` on startup.
        "meta": {"migrations": {"skillWorkshopPlugin": True}},
        "plugins": {
            "enabled": True,
            "allow": ["ollama"],
            "deny": list(DENIED_PLUGINS),
            "slots": {"memory": "none"},
        },
        "models": {
            "catalogRefresh": {"enabled": False},
            "providers": {
                "ollama": {
                    "baseUrl": settings.ollama_base_url,
                    "apiKey": "ollama-local",
                    "api": "ollama",
                    "timeoutSeconds": int(settings.run_timeout_s),
                    "models": [
                        {
                            "id": m,
                            "name": m,
                            "contextTokens": CONTEXT_TOKENS,
                            "params": {"num_ctx": CONTEXT_TOKENS, "keep_alive": "15m"},
                            "compat": {"supportsTools": False},
                        }
                        for m in models
                    ],
                }
            },
        },
        "agents": {
            "defaults": {
                "model": {"primary": settings.default_model},
                "workspace": str(settings.openclaw_workspace_dir),
                # VOID writes its own persona files (void.runtime.persona); OpenClaw's templates are not seeded.
                "skipBootstrap": True,
            }
        },
        "tools": {
            "profile": "minimal",
            "deny": list(DENIED_TOOLS),
            "fs": {"workspaceOnly": True},
            "exec": {"security": "deny", "ask": "always"},
            "elevated": {"enabled": False},
            "sessions": {"visibility": "agent"},
            "agentToAgent": {"enabled": False},
        },
        "browser": {"enabled": False},
    }


def write_config(settings: Settings) -> None:
    path = settings.openclaw_config_path
    path.parent.mkdir(parents=True, exist_ok=True)
    settings.openclaw_state_dir.mkdir(parents=True, exist_ok=True)
    write_persona(settings.openclaw_workspace_dir)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(build_config(settings), indent=2), encoding="utf-8")
    os.replace(tmp, path)

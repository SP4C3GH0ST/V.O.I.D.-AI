"""Runtime configuration. Values come from environment variables prefixed VOID_; secrets never do."""

from __future__ import annotations

import json
import os
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from void.updates import PAGE as UPDATE_PAGE


class RuntimeKind(StrEnum):
    ASSISTANT = "assistant"
    OPENCLAW = "openclaw"
    FIXTURE = "fixture"


def _default_data_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "VOID"


def _default_workspace_dir() -> Path:
    """Owner-visible files (docs, sheets, notes) land in the folder chosen in the setup program, or Downloads\\VOID."""
    usual = Path.home() / "Downloads" / "VOID"
    try:
        chosen = json.loads((_default_data_dir() / "personal" / "files.json").read_text(encoding="utf-8"))
        folder = Path(str(chosen["folder"]))
    except (OSError, ValueError, KeyError, TypeError):
        return usual
    # A drive that is not plugged in today must not keep V.O.I.D. from starting.
    return folder if folder.is_absolute() and Path(folder.anchor).exists() else usual


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="VOID_", extra="ignore")

    env: Literal["development", "test", "production"] = "development"
    bind: str = "127.0.0.1"
    api_port: int = 8765
    data_dir: Path = Field(default_factory=_default_data_dir)
    workspace_root: Path | None = None

    db_host: str = "127.0.0.1"
    # The start script passes another one when this is taken. Not a high port: Windows reserves blocks of those.
    db_port: int = 25432
    db_name: str = "void"
    db_user: str = "void"

    runtime: RuntimeKind = RuntimeKind.ASSISTANT
    privacy_mode: Literal["local_only"] = "local_only"
    default_model: str = "ollama/gemma4:12b"
    allowed_local_models: tuple[str, ...] = (
        "ollama/gemma4:12b",
        "ollama/qwen3:8b",
        "ollama/qwen3:14b",
        "ollama/gpt-oss:20b",
    )

    # Answers while a game or an editor needs the GPU.
    low_power_model: str = "ollama/qwen3:8b"
    # Watches GPU load and notifications. Off in tests, which must not react to the owner's own PC.
    companion: bool = True

    # Where new versions are announced. Tests have a page of their own on this PC.
    update_page: str = UPDATE_PAGE

    # Phase 7 tool factory (propose/generate in Docker sandbox). Endpoints still require owner auth + activation.
    enable_tool_factory: bool = True

    ollama_base_url: str = "http://127.0.0.1:11434"
    openclaw_port: int = 18789
    openclaw_install_dir: Path = Path(__file__).resolve().parent.parent / "runtime" / "openclaw"
    openclaw_start_timeout_s: float = 90.0
    # A cold gpt-oss load from the models disk can take several minutes before the first token.
    run_timeout_s: float = 1_200.0
    """A reply ends when it has not reached its next step for this long."""
    max_message_chars: int = 48_000
    max_concurrent_runs: int = 2
    max_request_bytes: int = 64_000

    # Local speech recognition (Phase 3). Folders come from Settings on this PC; see `asr_root`.
    asr_model: str = "large-v3-turbo"
    # Runs on the processor, while the GPU is needed elsewhere.
    asr_low_power_model: str = "small.en"
    asr_model_root: Path | None = None
    # Kokoro speech output; without its files the Windows voices are used. See scripts/setup_voice.py.
    # Kokoro voices joined with "+" are blended.
    tts_voice: str = "bm_george"
    tts_model_root: Path | None = None
    # Tells the owner's voice from V.O.I.D.'s own. See scripts/setup_voice.py.
    speaker_model_root: Path | None = None

    @field_validator("bind")
    @classmethod
    def _loopback_only(cls, v: str) -> str:
        if v not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("VOID binds to loopback only until authenticated remote mode exists (Phase 8)")
        return v

    @field_validator("ollama_base_url")
    @classmethod
    def _ollama_loopback(cls, v: str) -> str:
        host = urlsplit(v).hostname
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("local_only privacy mode requires a loopback Ollama URL")
        return v.rstrip("/")

    @field_validator("update_page")
    @classmethod
    def _own_page_only(cls, v: str) -> str:
        if v != UPDATE_PAGE and urlsplit(v).hostname != "127.0.0.1":
            raise ValueError("new versions of V.O.I.D. come only from its own page on GitHub")
        return v

    @model_validator(mode="after")
    def _local_models_only(self) -> Settings:
        bad = [
            m for m in self.allowed_local_models if not m.startswith("ollama/") or len(m) <= len("ollama/")
        ]
        if bad:
            raise ValueError(f"local_only privacy mode allows only ollama/* models, got {bad}")
        for name in ("default_model", "low_power_model"):
            if getattr(self, name) not in self.allowed_local_models:
                raise ValueError(f"{name} must be one of allowed_local_models")
        return self

    @property
    def openclaw_base_url(self) -> str:
        return f"http://127.0.0.1:{self.openclaw_port}"

    @property
    def openclaw_state_dir(self) -> Path:
        return self.data_dir / "openclaw" / "state"

    @property
    def openclaw_config_path(self) -> Path:
        return self.data_dir / "openclaw" / "openclaw.json"

    @property
    def openclaw_workspace_dir(self) -> Path:
        return self.data_dir / "openclaw" / "workspace"

    @property
    def log_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def workspace_dir(self) -> Path:
        """Owner-visible artifacts (docs, sheets, notes). Defaults to Downloads\\VOID."""
        return self.workspace_root or _default_workspace_dir()

    def _model_root(self, kind: str, override: Path | None) -> Path:
        if override is not None:
            return override
        try:
            from void.personal.models import folder_for

            found = folder_for(kind)
            if found is not None:
                return found
        except Exception:  # noqa: S110
            pass
        return self.data_dir / "models" / kind

    @property
    def asr_root(self) -> Path:
        return self._model_root("whisper", self.asr_model_root)

    @property
    def tts_root(self) -> Path:
        return self._model_root("kokoro", self.tts_model_root)

    @property
    def speaker_root(self) -> Path:
        return self._model_root("speaker", self.speaker_model_root)

    @property
    def voice_profile_path(self) -> Path:
        return self.data_dir / "voice" / "profile.npz"


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    try:
        from void.personal.profile import load_profile

        voice = str((load_profile().get("persona") or {}).get("voice") or "").strip()
        if voice:
            settings.tts_voice = voice
    except Exception:  # noqa: S110
        pass
    return settings

"""V.O.I.D. local API. Loopback only; every request needs the per-launch owner token and passes the policy broker."""

from __future__ import annotations

import asyncio
import base64
import hmac
import io
import json
import logging
import os
import time
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from fastapi.responses import JSONResponse
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from services.api import tasks
from services.api.agent_service import AgentCapacity, AgentRunRejected, AgentService
from services.api.companion import Companion, CompanionOut, Preferences
from services.api.dialogue import Dialogue
from services.api.events import EventBus, EventWriter, SubscriberOverflow
from services.api.learner import Learner
from services.api.project_service import ProjectRunRejected, ProjectService
from services.api.runs import ACTOR_VOID, ConversationGone, RunCapacity, RunConflict, RunManager
from services.api.tool_factory_service import ToolFactoryRejected, ToolFactoryService
from services.api.voice_service import VoiceBusy, VoiceError, VoiceMuted, VoiceService
from void.agents.factory import ProposalRejected, propose_trio, validate_proposal
from void.control import documents
from void.control.approvals import APPROVAL_TTL, approval_hash
from void.control.tools import (
    TOOLS,
    PreparedTool,
    ToolRunError,
    ToolValidationError,
    execute_tool,
    preview_tool,
)
from void.domain.models import (
    AgentDefinition,
    AgentLifecycle,
    AgentRunRecord,
    AgentStatus,
    Approval,
    ApprovalStatus,
    AuditRecord,
    Capabilities,
    Capability,
    ComponentHealth,
    Conversation,
    Event,
    EventType,
    Health,
    MemoryGrant,
    MemoryItem,
    MemoryKind,
    MemoryPrivacy,
    NodeStatus,
    PolicyDecisionKind,
    ProjectEdgeSpec,
    ProjectNodeSpec,
    ProjectPlan,
    ProjectRunRecord,
    ProjectSchedule,
    ProjectStatus,
    Run,
    RunStatus,
    SkillDefinition,
    ToolDefinition,
    ToolTestReport,
    UsableModel,
    utcnow,
)
from void.models import suite
from void.models.adding import Adder, look
from void.models.choice import load_choices, save_choice
from void.models.collection import weights_of
from void.models.conductor import CLEARLY_BETTER, Conductor
from void.models.facts import Facts
from void.models.fetch import Fetcher, FetchError
from void.models.fetch import store as model_store
from void.models.learned import Measured
from void.models.newest import newest
from void.models.optimise import OptimiseError, Optimiser
from void.models.pc import country, quick_first, slow, this_pc, volume
from void.models.shelf import book, called, names, worth
from void.models.tune import WINDOW
from void.persistence import agent_repo, memory_repo, project_repo, repo, speech_repo, tool_repo
from void.persistence.db import make_engine, make_sessionmaker
from void.personal import habits
from void.personal.profile import address, learn_address
from void.pictures.catalog import PictureModel
from void.pictures.engine import EngineError
from void.pictures.library import LibraryError
from void.pictures.studio import Studio
from void.pictures.wish import Wanted
from void.projects import ProjectPlanError, next_weekly_run, validate_dag
from void.runtime import greeting
from void.runtime.assistant import AssistantRuntime
from void.runtime.base import AgentRuntime, RuntimeError_, RuntimeUnavailable
from void.runtime.coding import CodeContext
from void.runtime.fixture import FixtureRuntime
from void.runtime.openclaw import OpenClawRuntime
from void.runtime.ops import ChatOps, memory_category, memory_label
from void.runtime.router import ModelRouter, ModelSpec
from void.runtime.supervisor import GatewaySupervisor
from void.security.paths import PathPolicyError, resolve_in_workspace
from void.security.policy import Action, PolicyBroker, Principal
from void.settings import RuntimeKind, Settings
from void.tools.sandbox import SandboxRunner
from void.updates import UpdateError, Updates
from void.version import VERSION
from void.voice import spotter

log = logging.getLogger("void.api")

MIN_TOKEN_CHARS = 32
MAX_VIDEO_BYTES = 120_000_000
WARM_ORDER = "warm-model.json"
STARTED = "VOID_WARMING"
"""The start script names here the model that it told Ollama to load."""
SPEECH_WAITS_S = 90.0
"""So long speech recognition leaves a slow drive to the first language model."""
NEWS_FRESH = timedelta(hours=12)
OWNER = Principal(id="owner", device_id="desktop", is_owner=True)
LOOPBACK_HOSTS = ["127.0.0.1", "localhost", "::1", "[::1]"]
WS_POLICY_VIOLATION = 1008
WS_TRY_AGAIN = 1013
REPLAY_PAGE = 1000


class MessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1)
    model: str | None = None
    reasoning: bool = True
    spoken: bool = False
    # Deep mode: research first (even when spoken). Label and planner must match the composer.
    deep: bool = False
    # Deep: look things up with this model, then write the answer with `model`. Same model is fine.
    research_model: str | None = None
    # The owner's time zone, for a schedule set in the conversation.
    timezone: str | None = Field(default=None, max_length=64)
    # The folder and file that are open in Code while this is asked.
    code: CodeContext | None = None
    # "Picture" or "Video" is on beside the message box: the text describes what to make.
    make: Wanted | None = None


class GreetingOut(BaseModel):
    """How a new chat or a voice conversation opens."""

    heading: str
    hello: str
    line: str
    news: str | None = None
    """One thing that really happened, such as a task that finished. None when there is nothing."""


class ConversationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str | None = Field(default=None, min_length=1, max_length=120)
    pinned: bool | None = None


class SubmitOut(BaseModel):
    run: Run
    conversation: Conversation


class EventHead(BaseModel):
    seq: int


class StopOut(BaseModel):
    cancelled_runs: list[UUID]


class ToolPreviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool: str = Field(min_length=1, max_length=64)
    args: dict[str, Any] = Field(default_factory=dict)


class ToolExecuteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool: str = Field(min_length=1, max_length=64)
    args: dict[str, Any] = Field(default_factory=dict)
    approval_id: UUID | None = None


class ToolInfoOut(BaseModel):
    name: str
    version: int
    risk: str
    requires_approval: bool
    description: str


class ToolPreviewOut(BaseModel):
    tool: str
    version: int
    risk: str
    requires_approval: bool
    preview: str
    args_hash: str
    approval: Approval | None = None


class ToolOutcomeOut(BaseModel):
    tool: str
    summary: str
    verified: bool
    detail: dict[str, Any]
    approval_id: UUID | None = None


class ApprovalDecideIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approve: bool


class SpeakIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=8_000)


class MuteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    muted: bool


class MemoryCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(min_length=1, max_length=2_000)
    scope: str = Field(default="global", min_length=1, max_length=128)
    kind: MemoryKind = MemoryKind.FACT
    source: str = Field(default="owner", min_length=1, max_length=256)
    privacy: MemoryPrivacy = MemoryPrivacy.PRIVATE


class MemoryPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str | None = Field(default=None, min_length=1, max_length=2_000)
    scope: str | None = Field(default=None, min_length=1, max_length=128)
    kind: MemoryKind | None = None
    privacy: MemoryPrivacy | None = None


class MemoryGrantIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    from_scope: str = Field(min_length=1, max_length=128)
    to_scope: str = Field(min_length=1, max_length=128)


class SpeechCorrectionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    heard: str
    meant: str
    hits: int
    source: str = "owner"
    updated_at: str


class SpeechCorrectionPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    meant: str = Field(min_length=1, max_length=500)


class ModelCatalogOut(BaseModel):
    privacy_mode: str
    default_model: str
    models: list[dict[str, Any]]


class AgentProposalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    purpose: str = Field(min_length=1, max_length=500)
    instruction: str = Field(min_length=1, max_length=4_000)
    tool_allowlist: list[str] = Field(min_length=1, max_length=16)
    memory_scopes: list[str] = Field(default_factory=list, max_length=16)
    lifecycle: AgentLifecycle = AgentLifecycle.PERSISTENT
    timeout_seconds: int = Field(default=300, ge=1, le=600)
    max_steps: int = Field(default=6, ge=1, le=12)
    max_children: int = Field(default=0, ge=0, le=3)
    cost_budget_usd: float = Field(default=0.0, ge=0.0, le=10.0)
    model_policy_id: str = Field(default="local-default", max_length=128)
    model: str = Field(default="", max_length=128)


class AgentTrioIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: str = Field(min_length=1, max_length=120)


class AgentRunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    input_text: str = Field(min_length=1, max_length=20_000)
    parent_run_id: UUID | None = None
    child_tools: list[str] | None = Field(default=None, max_length=16)
    child_scopes: list[str] | None = Field(default=None, max_length=16)
    child_budget_usd: float | None = Field(default=None, ge=0.0, le=10.0)


class ProjectCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1_000)
    nodes: list[ProjectNodeSpec] = Field(min_length=1, max_length=24)
    edges: list[ProjectEdgeSpec] = Field(default_factory=list, max_length=64)
    autostart: bool = False


class ProjectPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str | None = Field(default=None, max_length=1_000)
    nodes: list[ProjectNodeSpec] | None = Field(default=None, max_length=24)
    edges: list[ProjectEdgeSpec] | None = Field(default=None, max_length=64)
    autostart: bool | None = None


class ProjectDemoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: str = Field(default="solar policy", min_length=1, max_length=120)
    guidelines: str = Field(default="", max_length=3_500)
    name: str = Field(default="", max_length=120)
    online: bool | None = None
    depth: str | None = Field(default=None, max_length=16)
    saves: list[str] | None = None


class ProjectScheduleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    timezone: str = Field(default="UTC", min_length=1, max_length=64)
    weekday: int = Field(default=0, ge=0, le=6)
    hour: int = Field(default=9, ge=0, le=23)
    minute: int = Field(default=0, ge=0, le=59)
    enabled: bool = False


class ScheduleToggleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


class ToolFactoryProposeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=500)
    effect_class: str = Field(default="workspace_read", max_length=32)
    sandbox_profile: str = Field(default="docker_isolated", max_length=32)
    license_ref: str = Field(default="owner-generated", max_length=128)
    source_hint: str = Field(default="", max_length=2000)


class ToolFactoryActivateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content_hash: str | None = Field(default=None, max_length=128)


class ToolFactoryRollbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    to_version: int = Field(ge=1, le=10_000)


class ToolFactoryExecuteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    args: dict[str, Any] = Field(default_factory=dict)


class ToolFactoryProposeOut(BaseModel):
    definition: ToolDefinition
    report: ToolTestReport | None = None


class VoiceStatusOut(BaseModel):
    muted: bool
    listening: bool
    speaking: bool
    microphone: str | None
    asr_model: str
    asr_available: bool
    tts_voice: str
    tts_available: bool
    knows_owner: bool
    """The owner's voice was learned, so talking over a reply works."""
    voices: list[str] = []
    """Allowed people. Always includes `owner` when knows_owner is true."""
    can_learn: bool
    check: str | None = None
    """What the last voice-test step found."""
    check_ok: bool | None = None
    """Whether that step went well."""


class VoicePersonIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=40)


class TurnIn(BaseModel):
    conversation: bool = False
    """Keep the microphone open afterwards, so the reply can be interrupted by talking."""


class ListenOut(BaseModel):
    text: str


class TurnOut(BaseModel):
    text: str
    ended: Literal["speech", "silence", "cancelled"]
    speaker: str | None = None
    """Who said it, when V.O.I.D. knows the voice. `owner` for the owner."""


class FileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=400)


class FileWriteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=400)
    text: str = Field(max_length=200_000)


class FileImportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    data_base64: str = Field(min_length=1, max_length=12_000_000)


class CodeEditIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=400)
    text: str = Field(max_length=400_000)
    # The first and last line that may change, counted from 1.
    start: int = Field(alias="from", ge=1)
    end: int = Field(alias="to", ge=1)
    ask: str = Field(min_length=1, max_length=4_000)
    model: str = Field(default="auto", max_length=128)


class CodeEditOut(BaseModel):
    text: str


class FileTreeOut(BaseModel):
    root: str
    entries: list[dict[str, str]]


class FileOpenOut(BaseModel):
    opened: bool


class FileRevealOut(BaseModel):
    revealed: bool
    location: str


class FilePreviewOut(BaseModel):
    path: str
    location: str
    name: str
    kind: Literal["text", "image", "table", "office", "file"]
    text: str | None = None
    data_url: str | None = None


class FileRenderOut(BaseModel):
    html: str
    """The file as a page that loads nothing from the network."""


class FileRunOut(BaseModel):
    ok: bool
    code: int
    stdout: str
    stderr: str
    name: str


class PictureEngineOut(BaseModel):
    name: str
    version: str
    licence: str
    page: str
    size: int
    installed: bool


class PictureTargetOut(BaseModel):
    path: str
    free: int
    slow: bool


class PictureModelOut(BaseModel):
    id: str
    kind: Literal["picture", "video"]
    name: str
    maker: str
    about: str
    licence: str
    licence_url: str
    terms: str
    """What the licence asks. Empty when every use is free."""
    size: int
    to_fetch: int
    """Bytes still missing on this PC."""
    ready: bool
    used: bool
    """This one makes the pictures, or the videos."""
    allowed: bool
    """The licence covers the country this PC is set to."""
    fits: bool
    card_gb: float
    folder: str
    own: bool
    """It lies in V.O.I.D.'s own folder, not in another program's."""
    slow: bool
    targets: list[PictureTargetOut]


class PictureWorkOut(BaseModel):
    what: str
    model: str
    done: int
    total: int
    error: str
    finished: bool


class PicturesOut(BaseModel):
    supported: bool
    engine: PictureEngineOut
    models: list[PictureModelOut]
    work: PictureWorkOut | None


class UpdateResultOut(BaseModel):
    version: str
    ok: bool
    message: str


class UpdatesOut(BaseModel):
    version: str
    """The one that is running."""
    state: Literal["current", "available", "fetching", "ready"]
    when: Literal["", "now", "close"]
    """What the owner chose."""
    asks: bool
    """Whether the owner shall be asked now. Not after "later", for a day."""
    new_version: str
    title: str
    notes: str
    page: str
    done: int
    size: int
    """In bytes. 0 when the new version comes through Git."""
    looking: bool
    look_daily: bool
    looked_at: float
    problem: str
    last: UpdateResultOut | None
    """How the last update went, until the owner has read it."""


class UpdateChoiceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    when: Literal["now", "close", "later"]


class UpdateLookIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    daily: bool


class PictureFolderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(min_length=1, max_length=60)
    folder: str = Field(default="", max_length=400)
    keep: bool = False
    """Only a second copy, on a faster drive."""


class PcOut(BaseModel):
    card: str
    card_gb: float
    memory_gb: float


class ChoiceOut(BaseModel):
    id: str
    name: str


class RoleOut(BaseModel):
    id: str
    label: str
    choice: str
    """The owner's pick. Empty: V.O.I.D. picks."""
    now: str
    """Who does it at the moment. Empty when no model here can."""
    options: list[ChoiceOut]


class ShelfOut(BaseModel):
    id: str
    name: str
    maker: str
    about: str
    gb: float
    licence: str
    licence_url: str
    page: str
    installed: bool
    fits: Literal["card", "shared", "no"]
    advised: list[str]
    """What V.O.I.D. would take it for on this PC."""


class FetchOut(BaseModel):
    model: str
    done: int
    total: int
    error: str
    finished: bool


class TunedOut(BaseModel):
    """What "Optimise" found out about a model on this PC."""

    at: str
    load_s: float
    writes: float
    """Tokens a second. 0 for a model that does not write."""
    marks: dict[str, float]
    """Kind of work to 0 (cannot) to 1 (all right)."""


class ModelItemOut(BaseModel):
    id: str
    kind: Literal["talk", "picture", "video", "hearing", "voice", "voiceprint", "search"]
    group: str
    name: str
    path: str
    size: int
    used_for: list[str]
    can: list[str]
    fits: Literal["card", "shared", "no", ""]
    slow: bool
    licence: str
    tuned: TunedOut | None
    optimise: bool


class OptimiseOut(BaseModel):
    models: list[str]
    now: str
    step: str
    done: int
    total: int
    error: str
    finished: bool
    results: dict[str, str]


class AddingOut(BaseModel):
    what: str
    done: int
    total: int
    error: str
    finished: bool
    note: str


class NewModelOut(BaseModel):
    id: str
    name: str
    gb: float
    why: str
    licence: str
    about: str
    page: str


class NewestOut(BaseModel):
    """Models that came out after the ones V.O.I.D. was tried with, and fit this PC."""

    at: float
    models: list[NewModelOut]
    error: str


class SuiteOut(BaseModel):
    pc: PcOut
    reachable: bool
    """Ollama answers."""
    items: list[ModelItemOut]
    """Every model on this PC, whatever it does."""
    roles: list[RoleOut]
    shelf: list[ShelfOut]
    work: FetchOut | None
    optimise: OptimiseOut | None
    adding: AddingOut | None


class ModelPathIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=2, max_length=1_000)


class LookOut(BaseModel):
    """What a file or folder turned out to be, before anything is done with it."""

    kind: Literal["language", "store", "pictures", "hearing", "voice", "voiceprint", "unknown"]
    title: str
    detail: str
    name: str
    size: int
    others: list[str]
    """More models in the same folder."""


class OptimiseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    models: list[str] = Field(default_factory=list, max_length=60)
    """Empty: all that are here."""


class ChooseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str = Field(min_length=1, max_length=20)
    model: str = Field(default="", max_length=160)


class FetchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(min_length=1, max_length=200)


class ImageOut(BaseModel):
    data_url: str


class ModelWarmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(min_length=1, max_length=128)


class ModelWarmOut(BaseModel):
    model: str
    warming: bool


class ComingOut(BaseModel):
    """A stronger model on its way from the drive."""

    name: str
    work: str
    seconds: int
    percent: int
    ready: bool
    picked: bool = False
    """The owner picked it in the chat."""


class ReadyOut(BaseModel):
    ready: bool
    chat: bool
    speech: bool
    warming: list[str] = Field(default_factory=list)
    detail: str = ""
    stand_in: str = ""
    """Who answers until the usual model is here. Empty when nobody has to."""
    coming: ComingOut | None = None


class OverviewOut(BaseModel):
    """What the bell, the inbox, the status bar and the Tasks page all need, in one answer."""

    conversations: int
    projects: list[ProjectPlan]
    runs: list[ProjectRunRecord]
    schedules: list[ProjectSchedule]


class NoticeTextOut(BaseModel):
    app: str
    title: str
    text: str


class VoiceActionOut(BaseModel):
    speaking: bool = False
    listening: bool = False


@dataclass
class AppState:
    settings: Settings
    token: str
    engine: AsyncEngine
    sm: async_sessionmaker[AsyncSession]
    runtime: AgentRuntime
    supervisor: GatewaySupervisor | None
    bus: EventBus
    writer: EventWriter
    runs: RunManager
    agents: AgentService
    projects: ProjectService
    tools_factory: ToolFactoryService
    broker: PolicyBroker
    voice: VoiceService
    companion: Companion
    dialogue: Dialogue
    pictures: Studio
    fetcher: Fetcher
    adder: Adder
    optimiser: Optimiser
    updates: Updates
    conductor: Conductor | None = None
    ops: ChatOps | None = None
    learner: Learner | None = None
    usual_model: str = ""
    """The configured talking model, taken again when the owner's pick is gone."""
    usual_light: str = ""
    runtime_error: str | None = None
    warm_tasks: set[asyncio.Task[None]] = field(default_factory=set)
    warming_models: set[str] = field(default_factory=set)
    ready_models: set[str] = field(default_factory=set)
    boot_started_at: float = 0.0
    greeted: deque[str] = field(default_factory=lambda: deque(maxlen=5))
    """The lines used lately, so a new chat does not open with the same one."""


def build_runtime(
    settings: Settings, gateway_token: str | None, sm: async_sessionmaker[AsyncSession]
) -> tuple[AgentRuntime, GatewaySupervisor | None]:
    if settings.runtime is RuntimeKind.ASSISTANT:

        async def load_history(session_ref: str) -> list[dict[str, Any]]:
            async with sm() as s:
                return [dict(turn) for turn in await repo.chat_turns(s, session_ref)]

        assistant = AssistantRuntime(
            settings.ollama_base_url,
            settings.allowed_local_models,
            settings.workspace_dir,
            load_history,
            run_timeout_s=settings.run_timeout_s,
        )
        return assistant, None
    if settings.runtime is RuntimeKind.FIXTURE:
        return FixtureRuntime(settings.allowed_local_models), None
    if not gateway_token:
        raise RuntimeError("OpenClaw runtime needs the gateway token from Windows Credential Manager")
    runtime = OpenClawRuntime(
        settings.openclaw_base_url,
        gateway_token,
        settings.allowed_local_models,
        run_timeout_s=settings.run_timeout_s,
    )
    return runtime, GatewaySupervisor(settings, gateway_token)


def create_app(
    settings: Settings,
    *,
    api_token: str,
    db_password: str,
    db_name: str | None = None,
    runtime: AgentRuntime | None = None,
    gateway_token: str | None = None,
    request_shutdown: Callable[[], None] | None = None,
    preload: bool = False,
) -> FastAPI:
    if len(api_token) < MIN_TOKEN_CHARS:
        raise RuntimeError("VOID_API_TOKEN is missing or too short; start VOID with scripts/dev.ps1")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            from void.personal.profile import ensure_seeded

            ensure_seeded()
        except Exception:
            log.exception("personal profile seed failed")
        engine = make_engine(settings, db_password, db_name)
        sm = make_sessionmaker(engine)
        rt, supervisor = (
            (runtime, None) if runtime is not None else build_runtime(settings, gateway_token, sm)
        )
        bus = EventBus()
        writer = EventWriter(sm, bus)
        voice = VoiceService(writer, settings)
        pictures = Studio(settings.data_dir)
        if isinstance(rt, AssistantRuntime):
            rt.bind_gpu_room(voice.room_for_model)
            rt.bind_pictures(pictures)
        runs = RunManager(
            writer,
            rt,
            max_concurrent=settings.max_concurrent_runs,
            timeout_s=settings.run_timeout_s,
            voice=voice,
        )
        projects = ProjectService(
            writer,
            rt,
            default_model=settings.default_model,
            workspace_dir=settings.workspace_dir,
        )
        conductor: Conductor | None = None
        if isinstance(rt, AssistantRuntime):
            conductor = rt.conductor = Conductor(
                rt,
                this_pc,
                lambda name: weights_of(model_store(), name),
                busy=lambda: _at_work(state),
                resting=lambda: state.companion.low_power,
                drive_needed=lambda: not voice.speech_ready() or state.pictures.painting,
            )
        state = AppState(
            settings=settings,
            token=api_token,
            engine=engine,
            sm=sm,
            runtime=rt,
            supervisor=supervisor,
            bus=bus,
            writer=writer,
            runs=runs,
            companion=Companion(writer, settings, voice, rt, lambda: runs.active),
            agents=AgentService(
                writer,
                rt,
                max_concurrent=settings.max_concurrent_runs,
                router=ModelRouter(privacy_mode=settings.privacy_mode),
                default_model=settings.default_model,
            ),
            projects=projects,
            tools_factory=ToolFactoryService(
                writer,
                sandbox=SandboxRunner(
                    root=settings.data_dir / "sandbox",
                    workspace_dir=settings.workspace_dir,
                    artifacts_dir=settings.data_dir / "tool_artifacts",
                    env=settings.env,
                ),
            ),
            broker=PolicyBroker(),
            voice=voice,
            dialogue=Dialogue(sm, writer, projects),
            pictures=pictures,
            fetcher=Fetcher(settings.ollama_base_url, lambda: fetched()),
            adder=Adder(settings.ollama_base_url, model_store, lambda: fetched()),
            optimiser=Optimiser(
                settings.ollama_base_url,
                facts=rt.know_all if isinstance(rt, AssistantRuntime) else _no_facts,
                pc=this_pc,
                room=rt.clear_gpu if isinstance(rt, AssistantRuntime) else _nothing,
                near=lambda name: conductor.near(name) if conductor is not None else _nothing(),
                settle=lambda name: conductor.settle(name) if conductor is not None else _nothing(),
                busy=lambda: _too_busy(state),
                done=lambda: _optimised(state),
                other=lambda name, say: _measure_picture(state, name, say),
            ),
            updates=Updates(settings.data_dir / "update", page=settings.update_page),
            usual_model=settings.default_model,
            usual_light=settings.low_power_model,
            conductor=conductor,
        )

        def fetched() -> None:
            if isinstance(rt, AssistantRuntime):
                rt.look_again()
            task = asyncio.create_task(_settle_models(state), name="settle-models")
            state.warm_tasks.add(task)
            task.add_done_callback(state.warm_tasks.discard)

        state.voice.attach_loop()
        voice.on_interrupt = state.runs.cancel_spoken
        state.dialogue.notices = state.companion
        learner: Learner | None = None
        if isinstance(rt, AssistantRuntime):
            loop = asyncio.get_running_loop()

            def emit_memory(payload: dict[str, Any]) -> None:
                async def push() -> None:
                    async def tx(s: AsyncSession) -> tuple[None, list[Event]]:
                        ev = await repo.append_event(
                            s,
                            EventType.MEMORY_UPDATED,
                            actor="owner",
                            payload=payload,
                        )
                        return None, [ev]

                    await writer.write(tx)

                asyncio.run_coroutine_threadsafe(push(), loop)

            ops = ChatOps(
                sm,
                default_model=settings.default_model,
                projects=state.projects,
                agents=state.agents,
                emit_memory=emit_memory,
                loop=loop,
            )
            rt.bind_ops(ops)
            # Load lexicon on this loop (never ops.refresh_lexicon() here — that would deadlock).
            from void.voice import lexicon as speech_lexicon

            async with sm() as lex_s:
                lex_rows = await speech_repo.list_corrections(lex_s, limit=400)
            speech_lexicon.load([(r["heard"], r["meant"], r["hits"]) for r in lex_rows])
            voice.teach_speech = ops.correct_speech
            learner = Learner(
                sm,
                rt,
                ops,
                model=settings.default_model,
                data_dir=settings.data_dir,
                allowed=lambda: state.companion.preferences.learn,
                busy=lambda: bool(
                    runs.active
                    or projects.active
                    or state.agents.active
                    or state.companion.low_power
                    or voice.in_use
                    # Learning would fetch the talking model onto the card in the middle of its way here.
                    or (conductor is not None and conductor.stand_in)
                ),
            )
            try:
                from void.personal.profile import ensure_seeded, seed_persona_from_memories

                ensure_seeded()
                from void.personal.classify import classify_memory

                async with sm() as mem_s:
                    memories = await memory_repo.list_memories(mem_s, principal_id="owner", limit=500)
                    seed_persona_from_memories([m.content for m in memories])
                    for item in memories:
                        folder = classify_memory(
                            item.content, kind=item.kind.value, scope=item.scope, use_model=False
                        )
                        if folder != item.scope:
                            await memory_repo.update_memory(
                                mem_s, principal_id="owner", memory_id=item.id, scope=folder
                            )
                    await mem_s.commit()
            except Exception:
                log.exception("personal profile setup failed")
            state.ops, state.learner = ops, learner
        state.runs.talk = state.dialogue
        await _settle_models(state)
        settings.workspace_dir.mkdir(parents=True, exist_ok=True)
        app.state.void = state
        warming: asyncio.Task[None] | None = None
        speech: asyncio.Task[None] | None = None
        if preload:
            if conductor is not None and await asyncio.to_thread(_share_a_slow_drive, settings):
                speech = asyncio.create_task(_speech_afterwards(state, conductor), name="speech-afterwards")
            else:
                voice.preload()

            if conductor is not None:
                # Always boot the default model. Deep loads a second model later, in the background,
                # and must not hold the loading screen.
                state.boot_started_at = time.monotonic()
                conductor.already = {os.environ[STARTED]} if os.environ.get(STARTED) else set()
                warming = asyncio.create_task(_bring_talker(state, conductor))
        await _fail_orphaned_runs(state)
        await state.agents.fail_orphaned()
        await state.projects.reclaim()
        state.projects.start_scheduler()
        if preload and settings.companion:
            state.companion.start()
            if learner is not None:
                learner.start()
        starter: asyncio.Task[None] | None = None
        if supervisor is not None and isinstance(rt, OpenClawRuntime):
            starter = asyncio.create_task(_start_gateway(state, supervisor, rt))
        recover: asyncio.Task[None] | None = None
        if isinstance(rt, AssistantRuntime):
            recover = asyncio.create_task(_ollama_recover(state, rt), name="ollama-recover")
        watch: asyncio.Task[None] | None = None
        if preload and conductor is not None:
            watch = asyncio.create_task(conductor.watch(), name="back-to-talking")
        newer: asyncio.Task[None] | None = None
        if preload and settings.companion:
            newer = asyncio.create_task(state.updates.watch(), name="new-versions")
        try:
            yield
        finally:
            if watch is not None:
                watch.cancel()
            if newer is not None:
                newer.cancel()
            await state.updates.cancel()
            if starter is not None:
                starter.cancel()
            if recover is not None:
                recover.cancel()
            if warming is not None:
                warming.cancel()
            if speech is not None:
                speech.cancel()
            if conductor is not None:
                await conductor.stop()
            if learner is not None:
                await learner.shutdown()
            await state.companion.shutdown()
            await state.projects.shutdown()
            await state.agents.shutdown()
            await state.runs.shutdown()
            await state.voice.shutdown()
            await state.fetcher.cancel()
            await state.adder.cancel()
            await state.optimiser.cancel()
            await pictures.shutdown()
            if isinstance(rt, AssistantRuntime):
                await rt.leave()
            await rt.aclose()
            if supervisor is not None:
                await asyncio.to_thread(supervisor.stop)
            await engine.dispose()

    app = FastAPI(title="V.O.I.D. API", version=VERSION, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=LOOPBACK_HOSTS)
    app.add_middleware(BodyLimitMiddleware, max_bytes=settings.max_request_bytes, import_max=12_000_000)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse({"detail": "internal error"}, status_code=500)

    _routes(app)

    @app.post("/v1/system/shutdown", status_code=status.HTTP_202_ACCEPTED)
    async def shutdown(
        request: Request, p: Annotated[Principal, Depends(authorize(Action.SYSTEM_SHUTDOWN))]
    ) -> dict[str, bool]:
        if request_shutdown is None:
            raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, "shutdown is not available in this process")
        await _audit(
            _state(request),
            p.id,
            Action.SYSTEM_SHUTDOWN,
            "api",
            PolicyDecisionKind.ALLOW,
            "ok",
            "graceful shutdown requested",
        )
        request_shutdown()
        return {"accepted": True}

    return app


async def _fail_orphaned_runs(state: AppState) -> None:
    async def tx(s: AsyncSession) -> tuple[None, list[Event]]:
        events: list[Event] = []
        for run_id in await repo.fail_unfinished_runs(s, "VOID API restarted before the run finished"):
            run = await repo.get_run(s, run_id)
            assert run is not None
            events.append(
                await repo.append_event(
                    s,
                    EventType.RUN_STATE_CHANGED,
                    actor=ACTOR_VOID,
                    conversation_id=run.conversation_id,
                    run_id=run.id,
                    correlation_id=run.id,
                    payload={"status": RunStatus.FAILED.value, "error": run.error},
                )
            )
        return None, events

    await state.writer.write(tx)


async def _start_gateway(state: AppState, supervisor: GatewaySupervisor, rt: OpenClawRuntime) -> None:
    try:
        await asyncio.to_thread(supervisor.start)
        await supervisor.wait_ready(rt)
        state.runtime_error = None
        log.info("OpenClaw gateway ready")
    except RuntimeUnavailable as e:
        detail = str(e)
        state.runtime_error = detail
        log.error("OpenClaw gateway unavailable: %s", detail)

        async def tx(s: AsyncSession) -> tuple[None, list[Event]]:
            ev = await repo.append_event(
                s,
                EventType.SYSTEM_DEGRADED,
                actor=ACTOR_VOID,
                payload={"component": "runtime", "detail": detail},
            )
            return None, [ev]

        await state.writer.write(tx)


async def _prepare_tool(
    st: AppState, p: Principal, tool: str, args: dict[str, Any], action: Action
) -> PreparedTool:
    try:
        return preview_tool(tool, args, st.settings.workspace_dir)
    except (ToolValidationError, ValueError) as e:
        await _audit(
            st,
            p.id,
            action,
            f"tool:{tool}",
            PolicyDecisionKind.ALLOW,
            "denied",
            f"invalid arguments: {str(e)[:200]}",
        )
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from e


async def _task_news(st: AppState, principal_id: str) -> str | None:
    """The newest task that finished while nobody was looking, told once."""
    async with st.sm() as s:
        runs = await project_repo.list_project_runs(s, principal_id=principal_id, limit=5)
        done = next((r for r in runs if r.status is NodeStatus.SUCCEEDED and r.ended_at is not None), None)
        if done is None or done.ended_at is None or utcnow() - done.ended_at > NEWS_FRESH:
            return None
        plan = await project_repo.get_plan(s, principal_id=principal_id, project_id=done.project_id)
    if plan is None or not await asyncio.to_thread(habits.first_time_told, str(done.id)):
        return None
    return f"\u201c{plan.name}\u201d finished at {done.ended_at.astimezone():%H:%M}."


async def _usable_models(st: AppState) -> set[str]:
    """Every model Ollama has here. The configured ones while Ollama cannot be asked."""
    rt = st.runtime
    here = await rt.installed_ids() if isinstance(rt, AssistantRuntime) else set()
    return here or set(st.settings.allowed_local_models)


async def _models_to_choose(st: AppState) -> list[UsableModel]:
    """What the list under the message box shows: language models, and those for pictures and videos."""
    here = sorted(await _usable_models(st))
    rt = st.runtime
    facts = await rt.know_all() if isinstance(rt, AssistantRuntime) else {}
    pc, readable = await asyncio.to_thread(this_pc), names(here)

    def talks(model: str) -> UsableModel | None:
        name = model.removeprefix("ollama/")
        known, listed = facts.get(name), book(name)
        if known is not None and known.known and not known.talks:
            return None
        return UsableModel(
            id=model,
            name=readable[model],
            kind="talk",
            about=listed.about if listed else "",
            usual=model == st.settings.default_model,
            heavy=known is not None and bool(pc.card_gb) and known.fits(pc, WINDOW) != "card",
            size=known.size if known is not None else 0,
        )

    makes = await asyncio.to_thread(st.pictures.listed)
    return [m for m in map(talks, here) if m is not None] + [UsableModel.model_validate(m) for m in makes]


async def _speech_afterwards(st: AppState, conductor: Conductor) -> None:
    """Speech recognition comes once a model answers. From one slow drive, two at once take many times longer."""
    until = time.monotonic() + SPEECH_WAITS_S
    while time.monotonic() < until and not conductor.answering:
        if st.settings.default_model in st.ready_models or await conductor.models.loaded_on_gpu():
            break
        await asyncio.sleep(1.0)
    st.voice.preload()


async def _bring_talker(st: AppState, conductor: Conductor) -> None:
    """Load the talking model, and one that answers sooner when that takes long."""
    model = st.settings.default_model
    if model not in await _usable_models(st):
        return
    st.warming_models.add(model)
    try:
        await conductor.begin(model.removeprefix("ollama/"))
        st.ready_models.add(model)
    finally:
        st.warming_models.discard(model)


def _at_work(st: AppState) -> bool:
    """Something is being answered, said, worked on or measured right now."""
    return bool(
        st.runs.active or st.projects.active or st.agents.active or st.voice.in_use or st.optimiser.running
    )


async def _settle_models(st: AppState) -> None:
    """Who talks on this PC: the owner's pick, the usual model, or the best one that is here. Also for busy times."""
    rt = st.runtime
    if not isinstance(rt, AssistantRuntime):
        return
    here = await rt.installed_ids()
    picked = await asyncio.to_thread(load_choices)
    measured = await rt.measured()

    def shown(role: str, model: str) -> float:
        """What "Optimise" says about this model at this work. 0 when it was not tried."""
        found = measured.get(model.removeprefix("ollama/"))
        return (worth(role, found) if found else None) or 0.0

    async def settled(role: str, usual: str) -> str:
        mine = f"ollama/{picked.get(role, '')}"
        if mine in here:
            return mine
        if usual not in here and here:
            return await rt.model_for(role)
        # Another one takes over only when both were tried here, and it did clearly better.
        if was := shown(role, usual):
            other = await rt.model_for(role)
            if shown(role, other) - was >= CLEARLY_BETTER:
                return other
        return usual

    st.settings.default_model = chat = await settled("chat", st.usual_model or st.settings.default_model)
    st.settings.low_power_model = await settled("light", st.usual_light or st.settings.low_power_model)
    st.agents.default_model = st.projects.default_model = chat
    if st.ops is not None:
        st.ops.default_model = chat
    if st.learner is not None:
        st.learner.model = chat
    if chat in here and st.conductor is not None:
        name = chat.removeprefix("ollama/")
        st.conductor.talker = name
        first = await st.conductor.first_to_load(name)
        order = json.dumps(await rt.load_order(first) | {"then": name})
        await asyncio.to_thread(_keep_warm_order, st.settings.data_dir / WARM_ORDER, order)


def _share_a_slow_drive(settings: Settings) -> bool:
    """Speech recognition and the language models lie on the same slow drive."""
    speech, talk = settings.asr_root, model_store()
    return talk is not None and slow(speech) and volume(speech) == volume(talk)


async def _no_facts() -> dict[str, Facts | None]:
    return {}


async def _nothing() -> None:
    return None


def _place(typed: str) -> Path:
    """A path as people paste it: in quotation marks, or with %USERPROFILE% in it. Only on this PC's own drives."""
    path = Path(os.path.expandvars(typed.strip().strip('"').strip()))
    if not path.is_absolute() or str(path).startswith(("\\\\", "//")):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Name the whole path on this PC, such as D:\\Models\\model.gguf",
        )
    return path


def _coming(conductor: Conductor | None) -> ComingOut | None:
    now = conductor.news if conductor is not None else None
    if now is None:
        return None
    return ComingOut(
        name=called(now.model),
        work=now.work,
        picked=conductor is not None and now.model == conductor.wish,
        seconds=round(now.left_s),
        percent=round(100 * now.done / now.total) if now.total else 0,
        ready=bool(now.ready_at),
    )


def _too_busy(st: AppState) -> str:
    """Why models cannot be measured now, in words for the owner. Empty when they can."""
    if st.companion.low_power:
        return "Another program needs the graphics card now. Try again when it is closed."
    if st.runs.active or st.agents.active:
        return "V.O.I.D. is still working on something. Try again when it is done."
    if st.voice.in_use:
        return "You are talking with V.O.I.D. Try again after that."
    return ""


async def _measure_picture(st: AppState, name: str, say: Callable[[str], None]) -> Measured:
    model = st.pictures.model(name)
    if model is None:
        raise OptimiseError("This model cannot be measured.")
    if isinstance(st.runtime, AssistantRuntime):
        await st.runtime.clear_gpu()
    try:
        return await st.pictures.measure(model, say)
    except EngineError as e:
        raise OptimiseError(str(e)) from e


async def _optimised(st: AppState) -> None:
    """New marks can change who does what. The talking model then comes back onto the graphics card."""
    await _settle_models(st)
    rt = st.runtime
    if isinstance(rt, AssistantRuntime):
        back = st.conductor.begin if st.conductor is not None else rt.back_to_chat
        name = st.settings.default_model.removeprefix("ollama/")
        task = asyncio.create_task(back(name), name="back-to-talking")
        st.warm_tasks.add(task)
        task.add_done_callback(st.warm_tasks.discard)


def _keep_warm_order(path: Path, order: str) -> None:
    """The start script loads the model with this while the database still comes up."""
    try:
        if not path.is_file() or path.read_text(encoding="utf-8") != order:
            path.write_text(order, encoding="utf-8")
    except OSError as e:
        log.info("the start script loads the usual model: %s", type(e).__name__)


def _state(request: Request) -> AppState:
    st: AppState = request.app.state.void
    return st


def _token_ok(st: AppState, header: str | None) -> bool:
    if not header or not header.startswith("Bearer "):
        return False
    return hmac.compare_digest(header[7:].encode(), st.token.encode())


async def _audit(
    st: AppState,
    actor: str,
    action: Action,
    scope: str,
    decision: PolicyDecisionKind,
    result: Literal["ok", "error", "denied"],
    summary: str,
) -> None:
    record = AuditRecord(
        actor=actor,
        action=action.value,
        scope=scope,
        policy_decision=decision,
        result=result,
        redacted_summary=summary,
    )
    async with st.sm.begin() as s:
        await repo.write_audit(s, record)


def authorize(action: Action) -> Callable[[Request], Awaitable[Principal]]:
    async def dep(request: Request) -> Principal:
        st = _state(request)
        principal = OWNER if _token_ok(st, request.headers.get("authorization")) else None
        decision = st.broker.decide(principal, action, request.url.path)
        if not decision.allowed:
            await _audit(
                st,
                principal.id if principal else "anonymous",
                action,
                request.url.path,
                PolicyDecisionKind.DENY,
                "denied",
                decision.reason,
            )
            if principal is None:
                raise HTTPException(status.HTTP_401_UNAUTHORIZED, "authentication required")
            raise HTTPException(status.HTTP_403_FORBIDDEN, decision.reason)
        assert principal is not None
        return principal

    return dep


def _routes(app: FastAPI) -> None:
    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/v1/health", response_model=Health)
    async def health(
        request: Request, _: Annotated[Principal, Depends(authorize(Action.SYSTEM_READ))]
    ) -> Health:
        st = _state(request)
        components = [
            await _db_health(st),
            await st.runtime.health(),
            ComponentHealth(
                name="voice",
                status="ok" if st.voice.status()["asr_available"] else "disabled",
                detail=st.settings.asr_model if st.voice.status()["asr_available"] else "ASR unavailable",
            ),
        ]
        if st.runtime_error and components[1].status != "ok":
            components[1] = ComponentHealth(name="runtime", status="down", detail=st.runtime_error)
        overall = "ok" if all(c.status == "ok" for c in components) else "degraded"
        return Health(status=overall, components=components)

    @app.get("/v1/capabilities", response_model=Capabilities)
    async def capabilities(
        request: Request, _: Annotated[Principal, Depends(authorize(Action.SYSTEM_READ))]
    ) -> Capabilities:
        st = _state(request)
        rt_health = await st.runtime.health()
        return Capabilities(
            runtime=st.runtime.name,
            runtime_is_fixture=st.runtime.is_fixture,
            privacy_mode=st.settings.privacy_mode,
            default_model=st.settings.default_model,
            allowed_models=sorted(await _usable_models(st)),
            models=await _models_to_choose(st),
            quick_first=quick_first(await asyncio.to_thread(this_pc)),
            items=[
                Capability(
                    name="chat",
                    available=rt_health.status == "ok",
                    reason=None if rt_health.status == "ok" else rt_health.detail,
                ),
                Capability(
                    name="memory",
                    available=True,
                    reason="remember/recall from chat; also browse on the Memory screen",
                ),
                Capability(
                    name="tools",
                    available=True,
                    reason="web search and new files from chat; overwriting a file needs owner approval",
                ),
                Capability(
                    name="agents",
                    available=True,
                    reason="propose/activate agents from chat",
                ),
                Capability(
                    name="projects",
                    available=True,
                    reason="create/run projects and workflows from chat with optional guidelines",
                ),
                Capability(
                    name="tool_factory",
                    available=st.settings.enable_tool_factory,
                    reason=None
                    if st.settings.enable_tool_factory
                    else "tool factory disabled (VOID_ENABLE_TOOL_FACTORY=false)",
                ),
                Capability(
                    name="desktop_control",
                    available=False,
                    reason="UFO disabled (ENABLE_UFO=false): no test account yet; making and opening files works",
                ),
                Capability(
                    name="voice",
                    available=bool(st.voice.status()["asr_available"]),
                    reason=None
                    if st.voice.status()["asr_available"]
                    else "speech recognition unavailable; local speech output still works",
                ),
                Capability(
                    name="avatar",
                    available=False,
                    reason="talking face arrives in Phase 9",
                ),
                Capability(name="remote_access", available=False, reason="arrives in Phase 8"),
            ],
        )

    @app.post("/v1/conversations", response_model=Conversation, status_code=status.HTTP_201_CREATED)
    async def create_conversation(
        request: Request, p: Annotated[Principal, Depends(authorize(Action.CONVERSATION_CREATE))]
    ) -> Conversation:
        st = _state(request)
        async with st.sm.begin() as s:
            conv = await repo.create_conversation(s, p.id)
        await _audit(
            st,
            p.id,
            Action.CONVERSATION_CREATE,
            f"conversation:{conv.id}",
            PolicyDecisionKind.ALLOW,
            "ok",
            "conversation created",
        )
        return conv

    @app.get("/v1/conversations", response_model=list[Conversation])
    async def list_conversations(
        request: Request,
        p: Annotated[Principal, Depends(authorize(Action.CONVERSATION_READ))],
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        q: Annotated[str | None, Query(max_length=200)] = None,
    ) -> list[Conversation]:
        async with _state(request).sm() as s:
            return await repo.list_conversations(s, p.id, limit, q.strip() if q else None)

    @app.get("/v1/conversations/{conversation_id}", response_model=Conversation)
    async def get_conversation(
        request: Request,
        conversation_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.CONVERSATION_READ))],
    ) -> Conversation:
        return await _owned_conversation(_state(request), conversation_id, p)

    @app.patch("/v1/conversations/{conversation_id}", response_model=Conversation)
    async def update_conversation(
        request: Request,
        conversation_id: UUID,
        body: ConversationPatch,
        p: Annotated[Principal, Depends(authorize(Action.CONVERSATION_UPDATE))],
    ) -> Conversation:
        st = _state(request)
        await _owned_conversation(st, conversation_id, p)
        async with st.sm.begin() as s:
            conv = await repo.update_conversation(s, conversation_id, title=body.title, pinned=body.pinned)
        if conv is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "conversation not found")
        await _audit(
            st,
            p.id,
            Action.CONVERSATION_UPDATE,
            f"conversation:{conversation_id}",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"changed: {', '.join(sorted(body.model_fields_set)) or 'nothing'}",
        )
        return conv

    @app.delete("/v1/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
    async def delete_conversation(
        request: Request,
        conversation_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.CONVERSATION_DELETE))],
    ) -> None:
        st = _state(request)
        await _owned_conversation(st, conversation_id, p)
        async with st.sm.begin() as s:
            # Lock first, so a message submitted at the same moment either blocks the delete or gets a 404.
            await repo.update_conversation(s, conversation_id)
            if await repo.active_run_for_conversation(s, conversation_id) is not None:
                raise HTTPException(
                    status.HTTP_409_CONFLICT, "stop the reply before deleting this conversation"
                )
            await repo.delete_conversation(s, conversation_id)
        await _audit(
            st,
            p.id,
            Action.CONVERSATION_DELETE,
            f"conversation:{conversation_id}",
            PolicyDecisionKind.ALLOW,
            "ok",
            "conversation deleted with its runs and events",
        )

    @app.get("/v1/conversations/{conversation_id}/history", response_model=list[Event])
    async def conversation_history(
        request: Request,
        conversation_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.CONVERSATION_READ))],
        limit: Annotated[int, Query(ge=1, le=5000)] = 2000,
    ) -> list[Event]:
        st = _state(request)
        await _owned_conversation(st, conversation_id, p)
        async with st.sm() as s:
            return await repo.conversation_history(s, conversation_id, limit)

    @app.post(
        "/v1/conversations/{conversation_id}/messages",
        response_model=SubmitOut,
        status_code=status.HTTP_202_ACCEPTED,
    )
    async def submit_message(
        request: Request,
        conversation_id: UUID,
        body: MessageIn,
        p: Annotated[Principal, Depends(authorize(Action.CONVERSATION_MESSAGE))],
    ) -> SubmitOut:
        st = _state(request)
        conv = await _owned_conversation(st, conversation_id, p)
        scope = f"conversation:{conv.id}"
        model = body.model or st.settings.default_model
        usable = await _usable_models(st)
        auto = model in {"auto", "ollama/auto"}
        if not auto and model not in usable:
            await _audit(
                st,
                p.id,
                Action.CONVERSATION_MESSAGE,
                scope,
                PolicyDecisionKind.DENY,
                "denied",
                f"model {model!r} is not installed locally",
            )
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "model is not installed locally")
        if auto:
            model = "auto"
        research = body.research_model
        # Spoken Deep must keep research — stripping it forced Quick labels and skipped lookups.
        if research is not None and research not in usable and research not in {"auto", "ollama/auto"}:
            research = None
        if len(body.text) > st.settings.max_message_chars:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "message too long")
        model = st.companion.model_for(model, body.spoken)
        if body.timezone:
            st.dialogue.use_timezone(body.timezone)
        deep = bool(body.deep) or (research is not None and research != model)
        if deep and research is None:
            research = model
        # An answer comes before measuring.
        await st.optimiser.cancel("Stopped, because you asked me something. What was finished is kept.")
        try:
            run, conv = await st.runs.submit(
                conv,
                p.id,
                body.text,
                model,
                reasoning=body.reasoning if not deep else True,
                spoken=body.spoken,
                research_model=research,
                deep=deep,
                code=body.code,
                wanted=body.make,
            )
        except ConversationGone:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "conversation not found") from None
        except RunConflict:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "a run is already active in this conversation"
            ) from None
        except RunCapacity:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many active runs") from None
        await _audit(
            st,
            p.id,
            Action.CONVERSATION_MESSAGE,
            scope,
            PolicyDecisionKind.ALLOW,
            "ok",
            f"run {run.id} queued ({len(body.text)} chars, {model}, reasoning={body.reasoning})",
        )
        return SubmitOut(run=run, conversation=conv)

    @app.get("/v1/companion", response_model=CompanionOut)
    async def companion_status(
        request: Request, _: Annotated[Principal, Depends(authorize(Action.SYSTEM_READ))]
    ) -> CompanionOut:
        """Power mode, and which apps have notifications. Never what a notification says."""
        return _state(request).companion.status()

    @app.put("/v1/companion", response_model=CompanionOut)
    async def companion_change(
        request: Request,
        body: Preferences,
        p: Annotated[Principal, Depends(authorize(Action.SETTINGS_WRITE))],
    ) -> CompanionOut:
        st = _state(request)
        out = await st.companion.change(body)
        await _audit(
            st,
            p.id,
            Action.SETTINGS_WRITE,
            "companion",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"power={body.power}, announce={body.announce}, listen_for_answer={body.listen_for_answer}, "
            f"learn={body.learn}",
        )
        return out

    @app.post("/v1/notices/clear", response_model=CompanionOut)
    async def notices_clear(
        request: Request, _: Annotated[Principal, Depends(authorize(Action.NOTICE_READ))]
    ) -> CompanionOut:
        return _state(request).companion.clear()

    @app.post("/v1/notices/{notice_id}/reveal", response_model=NoticeTextOut)
    async def notice_reveal(
        request: Request, notice_id: int, _: Annotated[Principal, Depends(authorize(Action.NOTICE_READ))]
    ) -> NoticeTextOut:
        found = await _state(request).companion.reveal(notice_id, "opened on screen")
        if found is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "that notification is gone")
        return NoticeTextOut(app=found.app, title=found.title, text=found.text)

    @app.get("/v1/runs", response_model=list[Run])
    async def list_active_runs(
        request: Request, p: Annotated[Principal, Depends(authorize(Action.RUN_READ))]
    ) -> list[Run]:
        async with _state(request).sm() as s:
            return await repo.list_active_runs(s, p.id)

    @app.post("/v1/runs/stop-all", response_model=StopOut, status_code=status.HTTP_202_ACCEPTED)
    async def stop_all_runs(
        request: Request, p: Annotated[Principal, Depends(authorize(Action.RUN_CANCEL))]
    ) -> StopOut:
        st = _state(request)
        await st.voice.cancel()
        stopped = await st.runs.stop_all(p.id)
        agent_stopped = await st.agents.cancel_all()
        await st.projects.cancel_all()
        sandbox_killed = await st.tools_factory.cancel_all_sandboxes()
        await _audit(
            st,
            p.id,
            Action.RUN_CANCEL,
            "runs:*",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"stop: {len(stopped)} run(s), {len(agent_stopped)} agent run(s), "
            f"{len(sandbox_killed)} sandbox job(s)",
        )
        return StopOut(cancelled_runs=stopped)

    @app.get("/v1/runs/{run_id}", response_model=Run)
    async def get_run(
        request: Request, run_id: UUID, p: Annotated[Principal, Depends(authorize(Action.RUN_READ))]
    ) -> Run:
        return await _owned_run(_state(request), run_id, p)

    @app.post("/v1/runs/{run_id}/cancel", response_model=Run, status_code=status.HTTP_202_ACCEPTED)
    async def cancel_run(
        request: Request, run_id: UUID, p: Annotated[Principal, Depends(authorize(Action.RUN_CANCEL))]
    ) -> Run:
        st = _state(request)
        run = await _owned_run(st, run_id, p)
        cancelled = st.runs.cancel(run.id)
        await _audit(
            st,
            p.id,
            Action.RUN_CANCEL,
            f"run:{run.id}",
            PolicyDecisionKind.ALLOW,
            "ok",
            "cancel requested" if cancelled else f"run already {run.status.value}",
        )
        if not cancelled and not run.status.terminal:
            raise HTTPException(status.HTTP_409_CONFLICT, "run is not executing in this API process")
        return run

    @app.get("/v1/events", response_model=list[Event])
    async def list_events(
        request: Request,
        _: Annotated[Principal, Depends(authorize(Action.EVENTS_READ))],
        since: Annotated[int, Query(ge=0)] = 0,
        conversation_id: UUID | None = None,
        limit: Annotated[int, Query(ge=1, le=1000)] = 500,
    ) -> list[Event]:
        async with _state(request).sm() as s:
            return await repo.events_since(s, since, conversation_id=conversation_id, limit=limit)

    @app.get("/v1/audit", response_model=list[AuditRecord])
    async def list_audit(
        request: Request,
        _: Annotated[Principal, Depends(authorize(Action.AUDIT_READ))],
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ) -> list[AuditRecord]:
        async with _state(request).sm() as s:
            return await repo.list_audit(s, limit)

    @app.get("/v1/events/head", response_model=EventHead)
    async def events_head(
        request: Request, _: Annotated[Principal, Depends(authorize(Action.EVENTS_READ))]
    ) -> EventHead:
        async with _state(request).sm() as s:
            return EventHead(seq=await repo.latest_seq(s))

    @app.get("/v1/tools", response_model=list[ToolInfoOut])
    async def list_tools(
        request: Request, _: Annotated[Principal, Depends(authorize(Action.TOOL_READ))]
    ) -> list[ToolInfoOut]:
        return [
            ToolInfoOut(
                name=t.name,
                version=t.version,
                risk=t.risk.value,
                requires_approval=t.requires_approval,
                description=t.description,
            )
            for t in TOOLS.values()
        ]

    @app.post("/v1/tools/preview", response_model=ToolPreviewOut)
    async def preview_tool_route(
        request: Request,
        body: ToolPreviewIn,
        p: Annotated[Principal, Depends(authorize(Action.APPROVAL_CREATE))],
    ) -> ToolPreviewOut:
        st = _state(request)
        prepared = await _prepare_tool(st, p, body.tool, body.args, Action.APPROVAL_CREATE)
        digest = approval_hash(prepared.tool.name, prepared.tool.version, prepared.args)
        approval: Approval | None = None
        if prepared.tool.requires_approval:

            async def tx(s: AsyncSession) -> tuple[Approval, list[Event]]:
                created = await repo.create_approval(
                    s,
                    principal_id=p.id,
                    tool=prepared.tool.name,
                    tool_version=prepared.tool.version,
                    args=prepared.args,
                    args_hash=digest,
                    preview=prepared.preview_text,
                    risk=prepared.tool.risk,
                    expires_at=utcnow() + APPROVAL_TTL,
                )
                event = await repo.append_event(
                    s,
                    EventType.APPROVAL_REQUESTED,
                    actor=p.id,
                    payload={
                        "approval_id": str(created.id),
                        "tool": created.tool,
                        "risk": created.risk.value,
                    },
                )
                return created, [event]

            approval = await st.writer.write(tx)
        await _audit(
            st,
            p.id,
            Action.APPROVAL_CREATE,
            f"tool:{prepared.tool.name}",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"preview {prepared.tool.risk.value} "
            f"({'approval ' + str(approval.id) if approval else 'no approval needed'})",
        )
        return ToolPreviewOut(
            tool=prepared.tool.name,
            version=prepared.tool.version,
            risk=prepared.tool.risk.value,
            requires_approval=prepared.tool.requires_approval,
            preview=prepared.preview_text,
            args_hash=digest,
            approval=approval,
        )

    @app.post("/v1/tools/execute", response_model=ToolOutcomeOut)
    async def execute_tool_route(
        request: Request,
        body: ToolExecuteIn,
        p: Annotated[Principal, Depends(authorize(Action.TOOL_EXECUTE))],
    ) -> ToolOutcomeOut:
        st = _state(request)
        prepared = await _prepare_tool(st, p, body.tool, body.args, Action.TOOL_EXECUTE)
        digest = approval_hash(prepared.tool.name, prepared.tool.version, prepared.args)
        used_approval: UUID | None = None
        if prepared.tool.requires_approval:
            if body.approval_id is None:
                await _audit(
                    st,
                    p.id,
                    Action.TOOL_EXECUTE,
                    f"tool:{body.tool}",
                    PolicyDecisionKind.ALLOW,
                    "denied",
                    "approval required",
                )
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "approval required: preview the action and approve it first",
                )

            async def consume_tx(s: AsyncSession) -> tuple[tuple[Approval | None, str], list[Event]]:
                existing = await repo.get_approval(s, body.approval_id)  # type: ignore[arg-type]
                if existing is not None and existing.principal_id != p.id:
                    return (None, "not_found"), []
                approval, verdict = await repo.consume_approval(s, body.approval_id, digest)  # type: ignore[arg-type]
                if verdict == "ok":
                    return (approval, verdict), []
                events = []
                if verdict in ("mismatch", "expired") and approval is not None:
                    events.append(
                        await repo.append_event(
                            s,
                            EventType.TOOL_DENIED,
                            actor=p.id,
                            payload={"tool": body.tool, "reason": verdict, "approval_id": str(approval.id)},
                        )
                    )
                return (approval, verdict), events

            (approval, verdict) = await st.writer.write(consume_tx)
            if verdict == "not_found":
                raise HTTPException(status.HTTP_404_NOT_FOUND, "approval not found")
            if verdict != "ok":
                assert approval is not None
                await _audit(
                    st,
                    p.id,
                    Action.TOOL_EXECUTE,
                    f"tool:{body.tool}",
                    PolicyDecisionKind.ALLOW,
                    "denied",
                    f"approval {verdict} for {body.tool}",
                )
                messages = {
                    "mismatch": "arguments do not match the approved preview; the approval was invalidated",
                    "expired": "approval expired",
                    "not_approved": f"approval is {approval.status.value}, not approved",
                }
                raise HTTPException(status.HTTP_409_CONFLICT, messages.get(verdict, verdict))
            used_approval = approval.id if approval else None
        try:
            outcome = await asyncio.to_thread(
                execute_tool, prepared.tool.name, prepared.args, st.settings.workspace_dir
            )
            summary, verified, detail = outcome.summary, outcome.verified, outcome.detail
        except ToolRunError as e:
            summary, verified, detail = str(e), False, {}

        async def tx(s: AsyncSession) -> tuple[None, list[Event]]:
            event = await repo.append_event(
                s,
                EventType.TOOL_EXECUTED,
                actor=p.id,
                payload={
                    "tool": prepared.tool.name,
                    "verified": verified,
                    "approval_id": str(used_approval) if used_approval else None,
                },
            )
            return None, [event]

        await st.writer.write(tx)
        await _audit(
            st,
            p.id,
            Action.TOOL_EXECUTE,
            f"tool:{prepared.tool.name}",
            PolicyDecisionKind.ALLOW,
            "ok" if verified else "error",
            f"{prepared.tool.name}: {summary[:200]}",
        )
        return ToolOutcomeOut(
            tool=prepared.tool.name,
            summary=summary,
            verified=verified,
            detail=dict(detail),
            approval_id=used_approval,
        )

    @app.get("/v1/files/tree", response_model=FileTreeOut)
    async def list_workspace_tree(
        request: Request, _: Annotated[Principal, Depends(authorize(Action.TOOL_READ))]
    ) -> FileTreeOut:
        st = _state(request)
        entries = await asyncio.to_thread(documents.list_tree, st.settings.workspace_dir)
        return FileTreeOut(root=str(st.settings.workspace_dir.resolve()), entries=entries)

    @app.post("/v1/code/edit", response_model=CodeEditOut)
    async def edit_code(
        request: Request,
        body: CodeEditIn,
        _: Annotated[Principal, Depends(authorize(Action.CONVERSATION_MESSAGE))],
    ) -> CodeEditOut:
        """New text for the selected lines. Nothing is written: the owner sees it beside the old text first."""
        rt = _state(request).runtime
        if not isinstance(rt, AssistantRuntime):
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "editing needs the local model")
        try:
            text = await rt.edit_code(body.model, body.path, body.text, body.start, body.end, body.ask)
        except RuntimeError_ as e:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e)) from e
        return CodeEditOut(text=text)

    @app.post("/v1/files/write", response_model=FilePreviewOut)
    async def write_workspace_file(
        request: Request, body: FileWriteIn, p: Annotated[Principal, Depends(authorize(Action.TOOL_EXECUTE))]
    ) -> FilePreviewOut:
        st = _state(request)
        try:
            path = await asyncio.to_thread(
                documents.write_workspace_file, st.settings.workspace_dir, body.path, body.text
            )
        except (ValueError, OSError) as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "this file cannot be saved") from e
        kind, text = await asyncio.to_thread(documents.read_preview, path)
        rel = str(path.relative_to(st.settings.workspace_dir.resolve())).replace("\\", "/")
        await _audit(
            st, p.id, Action.TOOL_EXECUTE, "file:write", PolicyDecisionKind.ALLOW, "ok", f"save {path.suffix}"
        )
        return FilePreviewOut(path=rel, location=str(path), name=path.name, kind=kind, text=text)

    @app.post("/v1/files/import", response_model=FilePreviewOut)
    async def import_owner_file(
        request: Request, body: FileImportIn, p: Annotated[Principal, Depends(authorize(Action.TOOL_EXECUTE))]
    ) -> FilePreviewOut:
        import base64

        st = _state(request)
        try:
            raw = base64.b64decode(body.data_base64, validate=True)
            path = await asyncio.to_thread(
                documents.import_owner_file, st.settings.workspace_dir, body.name, raw
            )
        except (ValueError, OSError) as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "this file cannot be attached") from e
        kind, text = await asyncio.to_thread(documents.read_preview, path)
        rel = str(path.relative_to(st.settings.workspace_dir.resolve())).replace("\\", "/")
        await _audit(
            st,
            p.id,
            Action.TOOL_EXECUTE,
            "file:import",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"import {path.suffix}",
        )
        return FilePreviewOut(path=rel, location=str(path), name=path.name, kind=kind, text=text)

    @app.post("/v1/files/run", response_model=FileRunOut)
    async def run_workspace_file(
        request: Request, body: FileIn, p: Annotated[Principal, Depends(authorize(Action.TOOL_EXECUTE))]
    ) -> FileRunOut:
        from void.control.scripts import ScriptError, run_file

        st = _state(request)
        path = _workspace_file(st, body.path)
        try:
            result = await asyncio.to_thread(run_file, st.settings.workspace_dir, path)
        except ScriptError as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from e
        await _audit(
            st, p.id, Action.TOOL_EXECUTE, "file:run", PolicyDecisionKind.ALLOW, "ok", f"run {path.suffix}"
        )
        return FileRunOut(
            ok=bool(result["ok"]),
            code=int(result["code"]),
            stdout=str(result["stdout"]),
            stderr=str(result["stderr"]),
            name=str(result["name"]),
        )

    @app.post("/v1/files/mkdir", response_model=FileRevealOut)
    async def make_workspace_folder(
        request: Request, body: FileIn, p: Annotated[Principal, Depends(authorize(Action.TOOL_EXECUTE))]
    ) -> FileRevealOut:
        st = _state(request)
        try:
            path = await asyncio.to_thread(
                documents.make_workspace_folder, st.settings.workspace_dir, body.path
            )
        except (ValueError, OSError) as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "this folder cannot be created") from e
        await _audit(
            st, p.id, Action.TOOL_EXECUTE, "file:mkdir", PolicyDecisionKind.ALLOW, "ok", "create folder"
        )
        return FileRevealOut(revealed=True, location=str(path))

    @app.post("/v1/files/open", response_model=FileOpenOut)
    async def open_workspace_file(
        request: Request, body: FileIn, p: Annotated[Principal, Depends(authorize(Action.TOOL_EXECUTE))]
    ) -> FileOpenOut:
        st = _state(request)
        path = _workspace_file(st, body.path)
        try:
            opened = await asyncio.to_thread(documents.open_file, st.settings.workspace_dir, path)
        except (ValueError, OSError) as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "this file cannot be opened") from e
        await _audit(
            st,
            p.id,
            Action.TOOL_EXECUTE,
            "file:open",
            PolicyDecisionKind.ALLOW,
            "ok" if opened else "error",
            f"open {path.suffix} file",
        )
        return FileOpenOut(opened=opened)

    @app.post("/v1/files/reveal", response_model=FileRevealOut)
    async def reveal_workspace_file(
        request: Request, body: FileIn, p: Annotated[Principal, Depends(authorize(Action.TOOL_READ))]
    ) -> FileRevealOut:
        st = _state(request)
        path = _workspace_file(st, body.path)
        try:
            await asyncio.to_thread(documents.reveal_file, st.settings.workspace_dir, path)
        except (ValueError, OSError) as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "this file cannot be shown") from e
        await _audit(
            st, p.id, Action.TOOL_READ, "file:reveal", PolicyDecisionKind.ALLOW, "ok", "show file in Explorer"
        )
        return FileRevealOut(revealed=True, location=str(path))

    @app.post("/v1/files/preview", response_model=FilePreviewOut)
    async def preview_workspace_file(
        request: Request, body: FileIn, _: Annotated[Principal, Depends(authorize(Action.TOOL_READ))]
    ) -> FilePreviewOut:
        st = _state(request)
        path = _workspace_file(st, body.path)
        kind, text = await asyncio.to_thread(documents.read_preview, path)
        data_url = None
        if kind == "image":
            data_url = await asyncio.to_thread(_preview_image, path)
        rel = str(path.relative_to(st.settings.workspace_dir.resolve())).replace("\\", "/")
        return FilePreviewOut(
            path=rel, location=str(path), name=path.name, kind=kind, text=text, data_url=data_url
        )

    @app.post("/v1/files/render", response_model=FileRenderOut)
    async def render_workspace_file(
        request: Request, body: FileIn, _: Annotated[Principal, Depends(authorize(Action.TOOL_READ))]
    ) -> FileRenderOut:
        """Slides, documents, workbooks, PDFs, pictures, code and pages, each as it looks, for the artifact pane."""
        from void.studio.render import render

        path = _workspace_file(_state(request), body.path)
        try:
            return FileRenderOut(html=await asyncio.to_thread(render, path))
        except OSError as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "this file cannot be read") from e

    @app.post("/v1/files/image", response_model=ImageOut)
    async def workspace_image(
        request: Request, body: FileIn, _: Annotated[Principal, Depends(authorize(Action.TOOL_READ))]
    ) -> ImageOut:
        path = _workspace_file(_state(request), body.path)
        if path.suffix.lower() != ".png":
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "only VOID's PNG images can be shown")
        return ImageOut(data_url=await asyncio.to_thread(_preview_image, path))

    @app.post("/v1/files/video", response_model=ImageOut)
    async def workspace_video(
        request: Request, body: FileIn, _: Annotated[Principal, Depends(authorize(Action.TOOL_READ))]
    ) -> ImageOut:
        path = _workspace_file(_state(request), body.path)
        if path.suffix.lower() != ".mp4":
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "only VOID's MP4 videos can be shown")
        if path.stat().st_size > MAX_VIDEO_BYTES:
            raise HTTPException(
                status.HTTP_413_CONTENT_TOO_LARGE,
                "this video is too large for the chat; open it in its own app",
            )
        held = base64.b64encode(await asyncio.to_thread(path.read_bytes)).decode()
        return ImageOut(data_url=f"data:video/mp4;base64,{held}")

    @app.get("/v1/access/apps")
    async def list_access_apps(
        request: Request,
        p: Annotated[Principal, Depends(authorize(Action.APPROVAL_READ))],
    ) -> dict[str, object]:
        """Installed Start-menu apps with grant status — Permissions tab."""
        from void.control import access as access_ctl

        _ = p
        _ = request
        return await asyncio.to_thread(access_ctl.list_installed_with_access)

    @app.get("/v1/access/grants")
    async def list_access_grants(
        request: Request,
        p: Annotated[Principal, Depends(authorize(Action.APPROVAL_READ))],
    ) -> list[dict[str, object]]:
        from void.control import access as access_ctl

        _ = p
        _ = request
        return access_ctl.list_grants()

    @app.patch("/v1/access/policy")
    async def patch_access_policy(
        request: Request,
        body: dict[str, object],
        p: Annotated[Principal, Depends(authorize(Action.APPROVAL_DECIDE))],
    ) -> dict[str, object]:
        from void.control import access as access_ctl

        st = _state(request)
        kwargs: dict[str, bool] = {}
        for key in ("require_grant", "focus_only_when_asked", "never_interrupt_fullscreen"):
            if key in body:
                kwargs[key] = bool(body[key])
        pol = access_ctl.set_policy(**kwargs) if kwargs else access_ctl.policy()
        await _audit(
            st,
            p.id,
            Action.APPROVAL_DECIDE,
            "access:policy",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"updated access policy {pol}",
        )
        return dict(pol)

    @app.post("/v1/access/grants")
    async def create_access_grant(
        request: Request,
        body: dict[str, object],
        p: Annotated[Principal, Depends(authorize(Action.APPROVAL_DECIDE))],
    ) -> dict[str, object]:
        from void.control import access as access_ctl

        st = _state(request)
        app_name = str(body.get("app") or "").strip()
        if not app_name:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "app required")
        forever = body.get("forever", True) is not False
        granted = access_ctl.grant(app_name, forever=bool(forever))
        await _audit(
            st,
            p.id,
            Action.APPROVAL_DECIDE,
            f"access:{granted['app']}",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"granted forever access to {granted['app']}"
            if forever
            else f"granted access to {granted['app']}",
        )
        return granted

    @app.delete("/v1/access/grants/{app_name}")
    async def delete_access_grant(
        request: Request,
        app_name: str,
        p: Annotated[Principal, Depends(authorize(Action.APPROVAL_DECIDE))],
    ) -> dict[str, object]:
        from void.control import access as access_ctl

        st = _state(request)
        ok = access_ctl.revoke(app_name)
        if not ok:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "grant not found")
        await _audit(
            st,
            p.id,
            Action.APPROVAL_DECIDE,
            f"access:{app_name}",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"revoked access to {app_name}",
        )
        return {"revoked": True, "app": app_name}

    @app.get("/v1/approvals", response_model=list[Approval])
    async def list_approvals(
        request: Request,
        p: Annotated[Principal, Depends(authorize(Action.APPROVAL_READ))],
        limit: Annotated[int, Query(ge=1, le=200)] = 100,
    ) -> list[Approval]:
        async with _state(request).sm() as s:
            return await repo.list_approvals(s, p.id, limit)

    @app.post("/v1/approvals/{approval_id}/decide", response_model=Approval)
    async def decide_approval_route(
        request: Request,
        approval_id: UUID,
        body: ApprovalDecideIn,
        p: Annotated[Principal, Depends(authorize(Action.APPROVAL_DECIDE))],
    ) -> Approval:
        st = _state(request)

        async def tx(s: AsyncSession) -> tuple[tuple[Approval | None, bool], list[Event]]:
            existing = await repo.get_approval(s, approval_id)
            if existing is None or existing.principal_id != p.id:
                return (None, False), []
            if existing.status is not ApprovalStatus.PENDING:
                return (existing, False), []
            decided = await repo.decide_approval(s, approval_id, body.approve)
            assert decided is not None
            event = await repo.append_event(
                s,
                EventType.APPROVAL_DECIDED,
                actor=p.id,
                payload={
                    "approval_id": str(decided.id),
                    "decision": decided.status.value,
                    "tool": decided.tool,
                },
            )
            return (decided, True), [event]

        (approval, changed) = await st.writer.write(tx)
        if approval is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "approval not found")
        if not changed:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"approval already decided ({approval.status.value})"
            )
        await _audit(
            st,
            p.id,
            Action.APPROVAL_DECIDE,
            f"approval:{approval.id}",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"{approval.status.value} {approval.tool}",
        )
        return approval

    @app.post("/v1/approvals/{approval_id}/revoke", response_model=Approval)
    async def revoke_approval_route(
        request: Request,
        approval_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.APPROVAL_DECIDE))],
    ) -> Approval:
        st = _state(request)

        async def tx(s: AsyncSession) -> tuple[tuple[Approval | None, bool], list[Event]]:
            existing = await repo.get_approval(s, approval_id)
            if existing is None or existing.principal_id != p.id:
                return (None, False), []
            if existing.status is not ApprovalStatus.APPROVED:
                return (existing, False), []
            revoked = await repo.revoke_approval(s, approval_id)
            assert revoked is not None
            event = await repo.append_event(
                s,
                EventType.APPROVAL_DECIDED,
                actor=p.id,
                payload={
                    "approval_id": str(revoked.id),
                    "decision": revoked.status.value,
                    "tool": revoked.tool,
                },
            )
            return (revoked, revoked.status is ApprovalStatus.REVOKED), [event]

        (approval, changed) = await st.writer.write(tx)
        if approval is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "approval not found")
        if not changed:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"only an approved approval can be revoked (now {approval.status.value})",
            )
        await _audit(
            st,
            p.id,
            Action.APPROVAL_DECIDE,
            f"approval:{approval.id}",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"revoked {approval.tool}",
        )
        return approval

    @app.get("/v1/greeting", response_model=GreetingOut)
    async def greet(
        request: Request, p: Annotated[Principal, Depends(authorize(Action.CONVERSATION_READ))]
    ) -> GreetingOut:
        st = _state(request)
        now = datetime.now().astimezone()
        said = greeting.line(now, st.greeted)
        st.greeted.append(said)
        return GreetingOut(
            heading=greeting.heading(now),
            hello=greeting.hello(now, address()),
            line=said,
            news=await _task_news(st, p.id),
        )

    @app.get("/v1/voice/status", response_model=VoiceStatusOut)
    async def voice_status(
        request: Request, _: Annotated[Principal, Depends(authorize(Action.VOICE_USE))]
    ) -> VoiceStatusOut:
        return VoiceStatusOut(**_state(request).voice.status())

    @app.post("/v1/voice/speak", response_model=VoiceActionOut)
    async def voice_speak(
        request: Request, body: SpeakIn, p: Annotated[Principal, Depends(authorize(Action.VOICE_USE))]
    ) -> VoiceActionOut:
        st = _state(request)
        try:
            await st.voice.speak(body.text)
        except VoiceMuted as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
        except VoiceBusy as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
        await _audit(
            st,
            p.id,
            Action.VOICE_USE,
            "voice:speak",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"speaking {len(body.text)} chars",
        )
        return VoiceActionOut(speaking=True)

    @app.post("/v1/voice/stop", response_model=VoiceActionOut)
    async def voice_stop(
        request: Request, p: Annotated[Principal, Depends(authorize(Action.VOICE_USE))]
    ) -> VoiceActionOut:
        st = _state(request)
        await st.voice.stop_speaking()
        await st.runs.cancel_spoken()
        await _audit(
            st, p.id, Action.VOICE_USE, "voice:stop", PolicyDecisionKind.ALLOW, "ok", "speech stopped"
        )
        return VoiceActionOut(speaking=False)

    @app.post("/v1/voice/listen/start", response_model=VoiceActionOut)
    async def voice_listen_start(
        request: Request, p: Annotated[Principal, Depends(authorize(Action.VOICE_USE))]
    ) -> VoiceActionOut:
        st = _state(request)
        try:
            await st.voice.listen_start()
        except (VoiceMuted, VoiceBusy) as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
        except VoiceError as e:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e)) from e
        await _audit(
            st,
            p.id,
            Action.VOICE_USE,
            "voice:listen",
            PolicyDecisionKind.ALLOW,
            "ok",
            "listening started (push-to-talk)",
        )
        return VoiceActionOut(listening=True)

    @app.post("/v1/voice/listen/stop", response_model=ListenOut)
    async def voice_listen_stop(
        request: Request, p: Annotated[Principal, Depends(authorize(Action.VOICE_USE))]
    ) -> ListenOut:
        st = _state(request)
        try:
            text = await st.voice.listen_stop()
        except (VoiceMuted, VoiceBusy) as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
        except VoiceError as e:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e)) from e
        await _audit(
            st,
            p.id,
            Action.VOICE_USE,
            "voice:listen",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"transcribed {len(text)} chars",
        )
        return ListenOut(text=text)

    @app.post("/v1/voice/turn", response_model=TurnOut)
    async def voice_turn(
        request: Request,
        p: Annotated[Principal, Depends(authorize(Action.VOICE_USE))],
        body: TurnIn | None = None,
    ) -> TurnOut:
        """Hands-free: listen until the owner pauses, then transcribe. Holds the request for up to a minute."""
        st = _state(request)
        try:
            text, ended = await st.voice.listen_turn(conversation=body is not None and body.conversation)
        except (VoiceMuted, VoiceBusy) as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
        except VoiceError as e:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e)) from e
        await _audit(
            st,
            p.id,
            Action.VOICE_USE,
            "voice:turn",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"hands-free turn ended by {ended}, {len(text)} chars",
        )
        return TurnOut.model_validate(
            {"text": text, "ended": ended, "speaker": st.voice.last_speaker if text else None}
        )

    @app.post("/v1/voice/cancel", response_model=VoiceActionOut)
    async def voice_cancel(
        request: Request, p: Annotated[Principal, Depends(authorize(Action.VOICE_USE))]
    ) -> VoiceActionOut:
        st = _state(request)
        await st.voice.cancel()
        await _audit(
            st,
            p.id,
            Action.VOICE_USE,
            "voice:cancel",
            PolicyDecisionKind.ALLOW,
            "ok",
            "voice conversation ended",
        )
        return VoiceActionOut()

    @app.post("/v1/voice/profile/{step}", response_model=VoiceStatusOut)
    async def voice_profile_learn(
        request: Request,
        step: Literal["owner", "commands", "own", "stoptest", "who", "finish"],
        p: Annotated[Principal, Depends(authorize(Action.VOICE_USE))],
    ) -> VoiceStatusOut:
        """Voice test: the owner reads aloud, says the orders, V.O.I.D. hears itself, then the owner talks over it.
        `who` tells whose voice a sentence is.

        `finish` is the Done button: it ends the read in progress once enough was heard.
        """
        st = _state(request)
        if step == "finish":
            st.voice.finish_step()
            return VoiceStatusOut(**st.voice.status())
        steps = {
            "owner": st.voice.learn_owner,
            "commands": st.voice.learn_commands,
            "own": st.voice.learn_own,
            "stoptest": st.voice.stop_test,
            "who": st.voice.who_is_it,
        }
        try:
            done = await steps[step]()
        except (VoiceMuted, VoiceBusy) as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
        except VoiceError as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
        if not done:
            raise HTTPException(status.HTTP_409_CONFLICT, "voice setup was stopped")
        await _audit(
            st,
            p.id,
            Action.VOICE_USE,
            "voice:profile",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"voice setup step {step} done; no recording kept",
        )
        return VoiceStatusOut(**st.voice.status())

    @app.delete("/v1/voice/profile", response_model=VoiceStatusOut)
    async def voice_profile_forget(
        request: Request, p: Annotated[Principal, Depends(authorize(Action.VOICE_USE))]
    ) -> VoiceStatusOut:
        st = _state(request)
        await st.voice.forget_owner()
        await _audit(
            st,
            p.id,
            Action.VOICE_USE,
            "voice:profile",
            PolicyDecisionKind.ALLOW,
            "ok",
            "learned voice deleted",
        )
        return VoiceStatusOut(**st.voice.status())

    @app.post("/v1/voice/voices", response_model=VoiceStatusOut)
    async def voice_add_person(
        request: Request,
        body: VoicePersonIn,
        p: Annotated[Principal, Depends(authorize(Action.VOICE_USE))],
    ) -> VoiceStatusOut:
        """Add another allowed voice. The person reads aloud for about a minute; no recording is kept."""
        st = _state(request)
        try:
            done = await st.voice.learn_person(body.name)
        except (VoiceMuted, VoiceBusy) as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
        except VoiceError as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
        if not done:
            raise HTTPException(status.HTTP_409_CONFLICT, "voice setup was stopped")
        await _audit(
            st,
            p.id,
            Action.VOICE_USE,
            "voice:voices",
            PolicyDecisionKind.ALLOW,
            "ok",
            "extra voice learned; no recording kept",
        )
        return VoiceStatusOut(**st.voice.status())

    @app.delete("/v1/voice/voices/{name}", response_model=VoiceStatusOut)
    async def voice_remove_person(
        request: Request, name: str, p: Annotated[Principal, Depends(authorize(Action.VOICE_USE))]
    ) -> VoiceStatusOut:
        st = _state(request)
        try:
            await st.voice.forget_person(name)
        except VoiceError as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
        await _audit(
            st,
            p.id,
            Action.VOICE_USE,
            "voice:voices",
            PolicyDecisionKind.ALLOW,
            "ok",
            "extra voice forgotten",
        )
        return VoiceStatusOut(**st.voice.status())

    @app.post("/v1/voice/mute", response_model=VoiceStatusOut)
    async def voice_mute(
        request: Request, body: MuteIn, p: Annotated[Principal, Depends(authorize(Action.VOICE_USE))]
    ) -> VoiceStatusOut:
        st = _state(request)
        status = await st.voice.set_muted(body.muted)
        await _audit(
            st, p.id, Action.VOICE_USE, "voice:mute", PolicyDecisionKind.ALLOW, "ok", f"muted={body.muted}"
        )
        return VoiceStatusOut(**status)

    @app.get("/v1/memories", response_model=list[MemoryItem])
    async def list_memories(
        request: Request,
        p: Annotated[Principal, Depends(authorize(Action.MEMORY_READ))],
        q: Annotated[str | None, Query(max_length=200)] = None,
        scope: Annotated[str | None, Query(max_length=128)] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 100,
    ) -> list[MemoryItem]:
        st = _state(request)
        async with st.sm() as s:
            if q and q.strip():
                return await memory_repo.search_memories(
                    s, principal_id=p.id, query=q.strip(), scope=scope, limit=min(limit, 10)
                )
            return await memory_repo.list_memories(s, principal_id=p.id, scope=scope, limit=limit)

    @app.post("/v1/memories", response_model=MemoryItem, status_code=status.HTTP_201_CREATED)
    async def create_memory(
        request: Request,
        body: MemoryCreateIn,
        p: Annotated[Principal, Depends(authorize(Action.MEMORY_WRITE))],
    ) -> MemoryItem:
        st = _state(request)

        async def tx(s: AsyncSession) -> tuple[MemoryItem, list[Event]]:
            from void.personal.classify import folder_for

            item = await memory_repo.create_memory(
                s,
                principal_id=p.id,
                content=body.content,
                scope=folder_for(body.content, kind=body.kind.value, scope=body.scope),
                kind=body.kind,
                source=body.source,
                privacy=body.privacy,
            )
            cat = memory_category(scope=item.scope, kind=item.kind.value, source=item.source)
            ev = await repo.append_event(
                s,
                EventType.MEMORY_UPDATED,
                actor=p.id,
                payload={
                    "action": "created",
                    "category": cat,
                    "label": memory_label(cat),
                    "memory_id": str(item.id),
                    "scope": item.scope,
                    "kind": item.kind.value,
                    "source": item.source,
                    "preview": item.content[:120],
                },
            )
            return item, [ev]

        try:
            item = await st.writer.write(tx)
        except memory_repo.MemoryRejected as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
        learn_address(item.content)
        habits.learn_window(item.content)
        await _audit(
            st,
            p.id,
            Action.MEMORY_WRITE,
            f"memory:{item.scope}",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"created memory {item.id} ({len(item.content)} chars)",
        )
        return item

    @app.patch("/v1/memories/{memory_id}", response_model=MemoryItem)
    async def patch_memory(
        request: Request,
        memory_id: UUID,
        body: MemoryPatchIn,
        p: Annotated[Principal, Depends(authorize(Action.MEMORY_WRITE))],
    ) -> MemoryItem:
        st = _state(request)

        async def tx(s: AsyncSession) -> tuple[MemoryItem | None, list[Event]]:
            item = await memory_repo.update_memory(
                s,
                principal_id=p.id,
                memory_id=memory_id,
                content=body.content,
                scope=body.scope,
                kind=body.kind,
                privacy=body.privacy,
            )
            if item is None:
                return None, []
            cat = memory_category(scope=item.scope, kind=item.kind.value, source=item.source)
            ev = await repo.append_event(
                s,
                EventType.MEMORY_UPDATED,
                actor=p.id,
                payload={
                    "action": "updated",
                    "category": cat,
                    "label": memory_label(cat),
                    "memory_id": str(item.id),
                    "scope": item.scope,
                    "kind": item.kind.value,
                    "source": item.source,
                    "preview": item.content[:120],
                },
            )
            return item, [ev]

        try:
            item = await st.writer.write(tx)
        except memory_repo.MemoryRejected as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
        if item is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "memory not found")
        learn_address(item.content)
        habits.learn_window(item.content)
        await _audit(
            st,
            p.id,
            Action.MEMORY_WRITE,
            f"memory:{item.scope}",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"updated memory {item.id}",
        )
        return item

    @app.delete("/v1/memories/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
    async def delete_memory(
        request: Request,
        memory_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.MEMORY_WRITE))],
    ) -> None:
        st = _state(request)

        async def tx(s: AsyncSession) -> tuple[str | None, list[Event]]:
            deleted = await memory_repo.delete_memory(s, principal_id=p.id, memory_id=memory_id)
            if deleted is None:
                return None, []
            ev = await repo.append_event(
                s,
                EventType.MEMORY_UPDATED,
                actor=p.id,
                payload={
                    "action": "deleted",
                    "category": "memory",
                    "label": "MEMORY UPDATED",
                    "memory_id": str(memory_id),
                },
            )
            return deleted, [ev]

        gone = await st.writer.write(tx)
        if gone is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "memory not found")
        habits.unlearn_window(gone)
        await _audit(
            st,
            p.id,
            Action.MEMORY_WRITE,
            f"memory:{memory_id}",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"deleted memory {memory_id}",
        )

    @app.get("/v1/speech/corrections", response_model=list[SpeechCorrectionOut])
    async def list_speech_corrections(
        request: Request,
        p: Annotated[Principal, Depends(authorize(Action.MEMORY_READ))],
        limit: Annotated[int, Query(ge=1, le=400)] = 200,
    ) -> list[SpeechCorrectionOut]:
        st = _state(request)
        async with st.writer.sm() as s:
            rows = await speech_repo.list_corrections(s, principal_id=p.id, limit=limit)
        return [SpeechCorrectionOut(**r) for r in rows]

    @app.patch("/v1/speech/corrections/{correction_id}", response_model=SpeechCorrectionOut)
    async def patch_speech_correction(
        request: Request,
        correction_id: UUID,
        body: SpeechCorrectionPatchIn,
        p: Annotated[Principal, Depends(authorize(Action.MEMORY_WRITE))],
    ) -> SpeechCorrectionOut:
        st = _state(request)

        async def tx(s: AsyncSession) -> tuple[dict[str, Any] | None, list[Event]]:
            row = await speech_repo.update_correction(
                s, correction_id=str(correction_id), meant=body.meant, principal_id=p.id
            )
            if row is None:
                return None, []
            ev = await repo.append_event(
                s,
                EventType.MEMORY_UPDATED,
                actor=p.id,
                payload={
                    "action": "speech",
                    "category": "speech",
                    "label": "SPEECH MEMORY UPDATED",
                    "speech_id": row["id"],
                    "heard": row["heard"],
                    "meant": row["meant"],
                    "preview": f'"{row["heard"]}" → "{row["meant"]}"',
                },
            )
            return row, [ev]

        try:
            row = await st.writer.write(tx)
        except ValueError as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "speech correction not found")
        from void.voice import lexicon

        lexicon.note(row["heard"], row["meant"])
        await _audit(
            st,
            p.id,
            Action.MEMORY_WRITE,
            "speech:lexicon",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"updated speech correction {correction_id}",
        )
        return SpeechCorrectionOut(**row)

    @app.delete("/v1/speech/corrections/{correction_id}", status_code=status.HTTP_204_NO_CONTENT)
    async def delete_speech_correction(
        request: Request,
        correction_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.MEMORY_WRITE))],
    ) -> None:
        st = _state(request)

        async def tx(s: AsyncSession) -> tuple[bool, list[Event]]:
            deleted = await speech_repo.delete_correction(
                s, correction_id=str(correction_id), principal_id=p.id
            )
            if not deleted:
                return False, []
            ev = await repo.append_event(
                s,
                EventType.MEMORY_UPDATED,
                actor=p.id,
                payload={
                    "action": "speech",
                    "category": "speech",
                    "label": "SPEECH MEMORY UPDATED",
                    "speech_id": str(correction_id),
                    "preview": "correction removed",
                },
            )
            return True, [ev]

        if not await st.writer.write(tx):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "speech correction not found")
        from void.voice import lexicon

        async with st.writer.sm() as s:
            rows = await speech_repo.list_corrections(s, principal_id=p.id, limit=400)
        lexicon.load([(r["heard"], r["meant"], r["hits"]) for r in rows])
        await _audit(
            st,
            p.id,
            Action.MEMORY_WRITE,
            "speech:lexicon",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"deleted speech correction {correction_id}",
        )

    @app.get("/v1/memories/grants", response_model=list[MemoryGrant])
    async def list_memory_grants(
        request: Request, p: Annotated[Principal, Depends(authorize(Action.MEMORY_READ))]
    ) -> list[MemoryGrant]:
        async with _state(request).sm() as s:
            return await memory_repo.list_memory_grants(s, principal_id=p.id)

    @app.post("/v1/memories/grants", response_model=MemoryGrant, status_code=status.HTTP_201_CREATED)
    async def create_memory_grant(
        request: Request,
        body: MemoryGrantIn,
        p: Annotated[Principal, Depends(authorize(Action.MEMORY_WRITE))],
    ) -> MemoryGrant:
        st = _state(request)
        async with st.sm() as s:
            grant = await memory_repo.grant_memory_share(
                s, principal_id=p.id, from_scope=body.from_scope, to_scope=body.to_scope
            )
            await s.commit()
        await _audit(
            st,
            p.id,
            Action.MEMORY_WRITE,
            f"memory:grant:{body.from_scope}->{body.to_scope}",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"granted {body.from_scope} to {body.to_scope}",
        )
        return grant

    @app.get("/v1/agents", response_model=list[AgentDefinition])
    async def list_agents(
        request: Request,
        p: Annotated[Principal, Depends(authorize(Action.AGENT_READ))],
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ) -> list[AgentDefinition]:
        async with _state(request).sm() as s:
            return await agent_repo.list_definitions(s, principal_id=p.id, limit=limit)

    @app.post("/v1/agents/proposals", response_model=AgentDefinition, status_code=status.HTTP_201_CREATED)
    async def propose_agent(
        request: Request,
        body: AgentProposalIn,
        p: Annotated[Principal, Depends(authorize(Action.AGENT_WRITE))],
    ) -> AgentDefinition:
        """The factory validates the proposal; nothing runs until the owner activates the draft."""
        st = _state(request)
        try:
            spec = validate_proposal(
                name=body.name,
                purpose=body.purpose,
                instruction=body.instruction,
                tool_allowlist=body.tool_allowlist,
                memory_scopes=body.memory_scopes,
                lifecycle=body.lifecycle,
                timeout_seconds=body.timeout_seconds,
                max_steps=body.max_steps,
                max_children=body.max_children,
                cost_budget_usd=body.cost_budget_usd,
                model_policy_id=body.model_policy_id,
                model=body.model,
            )
        except ProposalRejected as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e

        async def tx(s: AsyncSession) -> tuple[AgentDefinition, list[Event]]:
            definition = await agent_repo.create_definition(
                s, principal_id=p.id, created_by=p.id, spec=spec, default_model=st.settings.default_model
            )
            ev = await repo.append_event(
                s,
                EventType.AGENT_PROPOSED,
                actor=p.id,
                correlation_id=definition.id,
                payload={
                    "definition_id": str(definition.id),
                    "name": definition.name,
                    "version": definition.version,
                    "lifecycle": definition.lifecycle.value,
                    "tools": definition.tool_allowlist,
                },
            )
            return definition, [ev]

        definition = await st.writer.write(tx)
        await _audit(
            st,
            p.id,
            Action.AGENT_WRITE,
            f"agent:{definition.id}",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"proposed {definition.name} v{definition.version} (draft)",
        )
        return definition

    @app.post("/v1/agents/trio", response_model=list[AgentDefinition], status_code=status.HTTP_201_CREATED)
    async def propose_agent_trio(
        request: Request,
        body: AgentTrioIn,
        p: Annotated[Principal, Depends(authorize(Action.AGENT_WRITE))],
    ) -> list[AgentDefinition]:
        """Design the read-only Researcher/Writer/Reviewer trio for a topic. All start as drafts."""
        st = _state(request)
        try:
            specs = propose_trio(body.topic)
        except ProposalRejected as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e

        async def tx(s: AsyncSession) -> tuple[list[AgentDefinition], list[Event]]:
            created: list[AgentDefinition] = []
            events: list[Event] = []
            for spec in specs:
                definition = await agent_repo.create_definition(
                    s, principal_id=p.id, created_by=p.id, spec=spec, default_model=st.settings.default_model
                )
                created.append(definition)
                events.append(
                    await repo.append_event(
                        s,
                        EventType.AGENT_PROPOSED,
                        actor=p.id,
                        correlation_id=definition.id,
                        payload={
                            "definition_id": str(definition.id),
                            "name": definition.name,
                            "version": definition.version,
                            "lifecycle": definition.lifecycle.value,
                            "tools": definition.tool_allowlist,
                        },
                    )
                )
            return created, events

        definitions = await st.writer.write(tx)
        await _audit(
            st,
            p.id,
            Action.AGENT_WRITE,
            "agent:trio",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"proposed trio for {body.topic!r}: " + ", ".join(d.name for d in definitions),
        )
        return definitions

    @app.get("/v1/agents/{agent_id}", response_model=AgentDefinition)
    async def get_agent(
        request: Request,
        agent_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.AGENT_READ))],
    ) -> AgentDefinition:
        return await _owned_definition(_state(request), agent_id, p)

    @app.post("/v1/agents/{agent_id}/activate", response_model=AgentDefinition)
    async def activate_agent(
        request: Request,
        agent_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.AGENT_WRITE))],
    ) -> AgentDefinition:
        return await _agent_lifecycle(request, agent_id, p, AgentStatus.ACTIVE, "activate")

    @app.post("/v1/agents/{agent_id}/pause", response_model=AgentDefinition)
    async def pause_agent(
        request: Request,
        agent_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.AGENT_WRITE))],
    ) -> AgentDefinition:
        return await _agent_lifecycle(request, agent_id, p, AgentStatus.PAUSED, "pause")

    @app.post("/v1/agents/{agent_id}/retire", response_model=AgentDefinition)
    async def retire_agent(
        request: Request,
        agent_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.AGENT_WRITE))],
    ) -> AgentDefinition:
        return await _agent_lifecycle(request, agent_id, p, AgentStatus.RETIRED, "retire")

    @app.post(
        "/v1/agents/{agent_id}/runs", response_model=AgentRunRecord, status_code=status.HTTP_201_CREATED
    )
    async def start_agent_run(
        request: Request,
        agent_id: UUID,
        body: AgentRunIn,
        p: Annotated[Principal, Depends(authorize(Action.AGENT_RUN))],
    ) -> AgentRunRecord:
        st = _state(request)
        definition = await _owned_definition(st, agent_id, p)
        parent_run: AgentRunRecord | None = None
        parent_definition: AgentDefinition | None = None
        if body.parent_run_id is not None:
            parent_run = await _owned_agent_run(st, body.parent_run_id, p)
            parent_definition = await _owned_definition(st, parent_run.definition_id, p)
        try:
            run = await st.agents.start_run(
                principal_id=p.id,
                definition=definition,
                input_text=body.input_text,
                parent_run=parent_run,
                parent_definition=parent_definition,
                child_tools=body.child_tools,
                child_scopes=body.child_scopes,
                child_budget_usd=body.child_budget_usd,
            )
        except AgentCapacity as e:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "agent runs are at capacity; try again shortly"
            ) from e
        except AgentRunRejected as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
        await _audit(
            st,
            p.id,
            Action.AGENT_RUN,
            f"agent-run:{run.id}",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"started {definition.name} v{definition.version} on {run.model}",
        )
        return run

    @app.get("/v1/agent-runs", response_model=list[AgentRunRecord])
    async def list_agent_runs_ep(
        request: Request,
        p: Annotated[Principal, Depends(authorize(Action.AGENT_READ))],
        definition_id: UUID | None = None,
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ) -> list[AgentRunRecord]:
        async with _state(request).sm() as s:
            return await agent_repo.list_agent_runs(
                s, principal_id=p.id, definition_id=definition_id, limit=limit
            )

    @app.get("/v1/agent-runs/{run_id}", response_model=AgentRunRecord)
    async def get_agent_run_ep(
        request: Request,
        run_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.AGENT_READ))],
    ) -> AgentRunRecord:
        return await _owned_agent_run(_state(request), run_id, p)

    @app.post(
        "/v1/agent-runs/{run_id}/cancel", response_model=AgentRunRecord, status_code=status.HTTP_202_ACCEPTED
    )
    async def cancel_agent_run_ep(
        request: Request,
        run_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.AGENT_RUN))],
    ) -> AgentRunRecord:
        st = _state(request)
        run = await _owned_agent_run(st, run_id, p)
        st.agents.cancel(run.id)
        await _audit(
            st,
            p.id,
            Action.AGENT_RUN,
            f"agent-run:{run.id}",
            PolicyDecisionKind.ALLOW,
            "ok",
            "cancel requested",
        )
        return await _owned_agent_run(st, run_id, p)

    def _require_tool_factory(st: AppState) -> None:
        if not st.settings.enable_tool_factory:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "tool factory disabled (VOID_ENABLE_TOOL_FACTORY=false)",
            )

    @app.get("/v1/tool-factory", response_model=list[ToolDefinition])
    async def list_factory_tools(
        request: Request,
        p: Annotated[Principal, Depends(authorize(Action.TOOL_FACTORY_READ))],
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ) -> list[ToolDefinition]:
        st = _state(request)
        _require_tool_factory(st)
        async with st.sm() as s:
            return await tool_repo.list_definitions(s, principal_id=p.id, limit=limit)

    @app.post(
        "/v1/tool-factory/proposals",
        response_model=ToolFactoryProposeOut,
        status_code=status.HTTP_201_CREATED,
    )
    async def propose_factory_tool(
        request: Request,
        body: ToolFactoryProposeIn,
        p: Annotated[Principal, Depends(authorize(Action.TOOL_FACTORY_WRITE))],
    ) -> ToolFactoryProposeOut:
        st = _state(request)
        _require_tool_factory(st)
        try:
            definition, report = await st.tools_factory.propose(
                principal_id=p.id,
                created_by=p.id,
                name=body.name,
                description=body.description,
                effect_class=body.effect_class,
                sandbox_profile=body.sandbox_profile,
                license_ref=body.license_ref,
                source_hint=body.source_hint,
            )
        except ToolFactoryRejected as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
        await _audit(
            st,
            p.id,
            Action.TOOL_FACTORY_WRITE,
            f"tool:{definition.id}",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"proposed {definition.name} v{definition.version} ({definition.status.value})",
        )
        return ToolFactoryProposeOut(definition=definition, report=report)

    @app.get("/v1/tool-factory/{tool_id}", response_model=ToolDefinition)
    async def get_factory_tool(
        request: Request,
        tool_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.TOOL_FACTORY_READ))],
    ) -> ToolDefinition:
        st = _state(request)
        _require_tool_factory(st)
        found = await st.tools_factory.get_tool(p.id, tool_id)
        if found is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "tool definition not found")
        return found

    @app.get("/v1/tool-factory/{tool_id}/report", response_model=ToolTestReport | None)
    async def get_factory_tool_report(
        request: Request,
        tool_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.TOOL_FACTORY_READ))],
    ) -> ToolTestReport | None:
        st = _state(request)
        _require_tool_factory(st)
        async with st.sm() as s:
            definition = await tool_repo.get_definition(s, principal_id=p.id, definition_id=tool_id)
            if definition is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "tool definition not found")
            return await tool_repo.latest_report(s, definition_id=tool_id)

    @app.post("/v1/tool-factory/{tool_id}/activate", response_model=ToolDefinition)
    async def activate_factory_tool(
        request: Request,
        tool_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.TOOL_FACTORY_WRITE))],
        body: ToolFactoryActivateIn | None = None,
    ) -> ToolDefinition:
        st = _state(request)
        _require_tool_factory(st)
        try:
            updated = await st.tools_factory.activate(
                principal_id=p.id,
                definition_id=tool_id,
                expected_hash=body.content_hash if body else None,
            )
        except ToolFactoryRejected as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
        await _audit(
            st,
            p.id,
            Action.TOOL_FACTORY_WRITE,
            f"tool:{updated.id}",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"activated {updated.name} v{updated.version} hash={updated.content_hash}",
        )
        return updated

    @app.post("/v1/tool-factory/{tool_id}/pause", response_model=ToolDefinition)
    async def pause_factory_tool(
        request: Request,
        tool_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.TOOL_FACTORY_WRITE))],
    ) -> ToolDefinition:
        st = _state(request)
        _require_tool_factory(st)
        try:
            updated = await st.tools_factory.pause(principal_id=p.id, definition_id=tool_id)
        except ToolFactoryRejected as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
        return updated

    @app.post("/v1/tool-factory/{tool_id}/retire", response_model=ToolDefinition)
    async def retire_factory_tool(
        request: Request,
        tool_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.TOOL_FACTORY_WRITE))],
    ) -> ToolDefinition:
        st = _state(request)
        _require_tool_factory(st)
        try:
            updated = await st.tools_factory.retire(principal_id=p.id, definition_id=tool_id)
        except ToolFactoryRejected as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
        return updated

    @app.post("/v1/tool-factory/rollback", response_model=ToolDefinition)
    async def rollback_factory_tool(
        request: Request,
        body: ToolFactoryRollbackIn,
        p: Annotated[Principal, Depends(authorize(Action.TOOL_FACTORY_WRITE))],
    ) -> ToolDefinition:
        st = _state(request)
        _require_tool_factory(st)
        try:
            updated = await st.tools_factory.rollback(
                principal_id=p.id, name=body.name, to_version=body.to_version
            )
        except ToolFactoryRejected as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
        await _audit(
            st,
            p.id,
            Action.TOOL_FACTORY_WRITE,
            f"tool:{updated.id}",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"rollback {updated.name} -> v{updated.version}",
        )
        return updated

    @app.post("/v1/tool-factory/{tool_id}/sandbox-test", response_model=ToolTestReport)
    async def run_factory_sandbox_test(
        request: Request,
        tool_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.TOOL_FACTORY_WRITE))],
    ) -> ToolTestReport:
        st = _state(request)
        _require_tool_factory(st)
        try:
            return await st.tools_factory.run_sandbox_test(principal_id=p.id, definition_id=tool_id)
        except ToolFactoryRejected as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e

    @app.post("/v1/tool-factory/execute")
    async def execute_factory_tool(
        request: Request,
        body: ToolFactoryExecuteIn,
        p: Annotated[Principal, Depends(authorize(Action.TOOL_FACTORY_RUN))],
    ) -> dict[str, Any]:
        st = _state(request)
        _require_tool_factory(st)
        try:
            result = await st.tools_factory.execute_active(principal_id=p.id, name=body.name, args=body.args)
        except ToolFactoryRejected as e:
            raise HTTPException(status.HTTP_403_FORBIDDEN, str(e)) from e
        await _audit(
            st,
            p.id,
            Action.TOOL_FACTORY_RUN,
            f"tool:{body.name}",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"executed active {body.name}",
        )
        return result

    @app.get("/v1/skills", response_model=list[SkillDefinition])
    async def list_skills_ep(
        request: Request,
        p: Annotated[Principal, Depends(authorize(Action.SKILL_READ))],
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ) -> list[SkillDefinition]:
        st = _state(request)
        _require_tool_factory(st)
        async with st.sm() as s:
            return await tool_repo.list_skills(s, principal_id=p.id, limit=limit)

    @app.post("/v1/skills/{skill_id}/activate", response_model=SkillDefinition)
    async def activate_skill_ep(
        request: Request,
        skill_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.SKILL_WRITE))],
    ) -> SkillDefinition:
        st = _state(request)
        _require_tool_factory(st)
        try:
            return await st.tools_factory.activate_skill(principal_id=p.id, skill_id=skill_id)
        except ToolFactoryRejected as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e

    @app.get("/v1/overview", response_model=OverviewOut)
    async def overview(
        request: Request,
        p: Annotated[Principal, Depends(authorize(Action.PROJECT_READ))],
    ) -> OverviewOut:
        async with _state(request).sm() as s:
            return OverviewOut(
                conversations=await repo.count_conversations(s, p.id),
                projects=await project_repo.list_plans(s, principal_id=p.id),
                runs=await project_repo.list_project_runs(s, principal_id=p.id),
                schedules=await project_repo.list_schedules(s, principal_id=p.id),
            )

    @app.get("/v1/projects", response_model=list[ProjectPlan])
    async def list_projects(
        request: Request,
        p: Annotated[Principal, Depends(authorize(Action.PROJECT_READ))],
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ) -> list[ProjectPlan]:
        async with _state(request).sm() as s:
            return await project_repo.list_plans(s, principal_id=p.id, limit=limit)

    @app.post("/v1/projects", response_model=ProjectPlan, status_code=status.HTTP_201_CREATED)
    async def create_project(
        request: Request,
        body: ProjectCreateIn,
        p: Annotated[Principal, Depends(authorize(Action.PROJECT_WRITE))],
    ) -> ProjectPlan:
        st = _state(request)
        try:
            validate_dag(body.nodes, body.edges)
        except ProjectPlanError as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e

        async def tx(s: AsyncSession) -> tuple[ProjectPlan, list[Event]]:
            plan = await project_repo.create_plan(
                s,
                principal_id=p.id,
                name=body.name.strip(),
                description=body.description.strip(),
                nodes=body.nodes,
                edges=body.edges,
                autostart=body.autostart,
            )
            ev = await repo.append_event(
                s,
                EventType.PROJECT_UPDATED,
                actor=p.id,
                correlation_id=plan.id,
                payload={"project_id": str(plan.id), "name": plan.name, "status": plan.status.value},
            )
            return plan, [ev]

        plan = await st.writer.write(tx)
        await _audit(
            st,
            p.id,
            Action.PROJECT_WRITE,
            f"project:{plan.id}",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"created project {plan.name} v{plan.version}",
        )
        return plan

    @app.post("/v1/projects/demo-report", response_model=ProjectPlan, status_code=status.HTTP_201_CREATED)
    async def create_demo_report_project(
        request: Request,
        body: ProjectDemoIn,
        p: Annotated[Principal, Depends(authorize(Action.PROJECT_WRITE))],
    ) -> ProjectPlan:
        st = _state(request)
        try:
            built = tasks.build_plan(
                body.topic,
                guidelines=body.guidelines,
                name=body.name,
                online=body.online,
                depth=body.depth,
                saves=body.saves,
            )
        except ProjectPlanError as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
        plan = await tasks.create(st.writer, actor=p.id, plan=built)
        await _audit(
            st,
            p.id,
            Action.PROJECT_WRITE,
            f"project:{plan.id}",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"created demo report project {plan.name}",
        )
        return plan

    @app.get("/v1/projects/{project_id}", response_model=ProjectPlan)
    async def get_project(
        request: Request,
        project_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.PROJECT_READ))],
    ) -> ProjectPlan:
        return await _owned_project(_state(request), project_id, p)

    @app.patch("/v1/projects/{project_id}", response_model=ProjectPlan)
    async def patch_project(
        request: Request,
        project_id: UUID,
        body: ProjectPatchIn,
        p: Annotated[Principal, Depends(authorize(Action.PROJECT_WRITE))],
    ) -> ProjectPlan:
        st = _state(request)
        current = await _owned_project(st, project_id, p)
        nodes = body.nodes if body.nodes is not None else current.nodes
        edges = body.edges if body.edges is not None else current.edges
        try:
            validate_dag(nodes, edges)
        except ProjectPlanError as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e

        async def tx(s: AsyncSession) -> tuple[ProjectPlan | None, list[Event]]:
            updated = await project_repo.update_draft_plan(
                s,
                principal_id=p.id,
                project_id=project_id,
                description=body.description.strip() if body.description is not None else None,
                nodes=body.nodes,
                edges=body.edges,
                autostart=body.autostart,
            )
            if updated is None:
                return None, []
            ev = await repo.append_event(
                s,
                EventType.PROJECT_UPDATED,
                actor=p.id,
                correlation_id=updated.id,
                payload={"project_id": str(updated.id), "status": updated.status.value},
            )
            return updated, [ev]

        try:
            updated = await st.writer.write(tx)
        except ValueError as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
        if updated is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "project not found")
        return updated

    @app.post("/v1/projects/{project_id}/activate", response_model=ProjectPlan)
    async def activate_project(
        request: Request,
        project_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.PROJECT_WRITE))],
    ) -> ProjectPlan:
        return await _project_lifecycle(request, project_id, p, ProjectStatus.ACTIVE, "activate")

    @app.post("/v1/projects/{project_id}/pause", response_model=ProjectPlan)
    async def pause_project(
        request: Request,
        project_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.PROJECT_WRITE))],
    ) -> ProjectPlan:
        return await _project_lifecycle(request, project_id, p, ProjectStatus.PAUSED, "pause")

    @app.post("/v1/projects/{project_id}/archive", response_model=ProjectPlan)
    async def archive_project(
        request: Request,
        project_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.PROJECT_WRITE))],
    ) -> ProjectPlan:
        return await _project_lifecycle(request, project_id, p, ProjectStatus.ARCHIVED, "archive")

    @app.post(
        "/v1/projects/{project_id}/runs", response_model=ProjectRunRecord, status_code=status.HTTP_201_CREATED
    )
    async def start_project_run(
        request: Request,
        project_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.PROJECT_RUN))],
        approved: Annotated[
            bool, Query(description="The owner pressed Run: do not stop again for approval")
        ] = False,
    ) -> ProjectRunRecord:
        st = _state(request)
        plan = await _owned_project(st, project_id, p)
        try:
            run = await st.projects.start_run(principal_id=p.id, plan=plan, approved=approved)
        except ProjectRunRejected as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
        await _audit(
            st,
            p.id,
            Action.PROJECT_RUN,
            f"project-run:{run.id}",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"started project {plan.name} v{plan.version}",
        )
        return run

    @app.get("/v1/project-runs", response_model=list[ProjectRunRecord])
    async def list_project_runs_ep(
        request: Request,
        p: Annotated[Principal, Depends(authorize(Action.PROJECT_READ))],
        project_id: UUID | None = None,
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ) -> list[ProjectRunRecord]:
        async with _state(request).sm() as s:
            return await project_repo.list_project_runs(
                s, principal_id=p.id, project_id=project_id, limit=limit
            )

    @app.get("/v1/project-runs/{run_id}", response_model=ProjectRunRecord)
    async def get_project_run_ep(
        request: Request,
        run_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.PROJECT_READ))],
    ) -> ProjectRunRecord:
        return await _owned_project_run(_state(request), run_id, p)

    @app.post(
        "/v1/project-runs/{run_id}/cancel",
        response_model=ProjectRunRecord,
        status_code=status.HTTP_202_ACCEPTED,
    )
    async def cancel_project_run_ep(
        request: Request,
        run_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.PROJECT_RUN))],
    ) -> ProjectRunRecord:
        st = _state(request)
        await _owned_project_run(st, run_id, p)
        st.projects.cancel(run_id)
        async with st.sm.begin() as s:
            await project_repo.set_run_status(
                s, run_id=run_id, status=NodeStatus.CANCELLED, error="cancelled"
            )
            await project_repo.cancel_open_checkpoints(s, run_id=run_id)
        return await _owned_project_run(st, run_id, p)

    @app.post("/v1/project-runs/{run_id}/approve/{node_id}", response_model=ProjectRunRecord)
    async def approve_project_node_ep(
        request: Request,
        run_id: UUID,
        node_id: str,
        body: ApprovalDecideIn,
        p: Annotated[Principal, Depends(authorize(Action.APPROVAL_DECIDE))],
    ) -> ProjectRunRecord:
        st = _state(request)
        try:
            updated = await st.projects.approve_node(
                principal_id=p.id, run_id=run_id, node_id=node_id, approve=body.approve
            )
        except ProjectRunRejected as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
        await _audit(
            st,
            p.id,
            Action.APPROVAL_DECIDE,
            f"project-run:{run_id}:{node_id}",
            PolicyDecisionKind.ALLOW,
            "ok",
            f"{'approved' if body.approve else 'denied'} project node {node_id}",
        )
        return updated

    @app.post("/v1/project-runs/{run_id}/resume", response_model=ProjectRunRecord)
    async def resume_project_run_ep(
        request: Request,
        run_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.PROJECT_RUN))],
    ) -> ProjectRunRecord:
        st = _state(request)
        try:
            return await st.projects.resume_run(principal_id=p.id, run_id=run_id)
        except ProjectRunRejected as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e

    @app.get("/v1/projects/{project_id}/schedules", response_model=list[ProjectSchedule])
    async def list_project_schedules_ep(
        request: Request,
        project_id: UUID,
        p: Annotated[Principal, Depends(authorize(Action.PROJECT_READ))],
    ) -> list[ProjectSchedule]:
        st = _state(request)
        await _owned_project(st, project_id, p)
        async with st.sm() as s:
            return await project_repo.list_schedules(s, principal_id=p.id, project_id=project_id)

    @app.post(
        "/v1/projects/{project_id}/schedules",
        response_model=ProjectSchedule,
        status_code=status.HTTP_201_CREATED,
    )
    async def create_project_schedule_ep(
        request: Request,
        project_id: UUID,
        body: ProjectScheduleIn,
        p: Annotated[Principal, Depends(authorize(Action.PROJECT_WRITE))],
    ) -> ProjectSchedule:
        st = _state(request)
        await _owned_project(st, project_id, p)
        try:
            next_at = next_weekly_run(
                timezone=body.timezone, weekday=body.weekday, hour=body.hour, minute=body.minute
            )
        except ProjectPlanError as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
        async with st.sm.begin() as s:
            sched = await project_repo.create_schedule(
                s,
                principal_id=p.id,
                project_id=project_id,
                timezone=body.timezone,
                weekday=body.weekday,
                hour=body.hour,
                minute=body.minute,
                enabled=body.enabled,
                next_run_at=next_at,
            )
        return sched

    @app.post("/v1/project-schedules/{schedule_id}/toggle", response_model=ProjectSchedule)
    async def toggle_project_schedule_ep(
        request: Request,
        schedule_id: UUID,
        body: ScheduleToggleIn,
        p: Annotated[Principal, Depends(authorize(Action.PROJECT_WRITE))],
    ) -> ProjectSchedule:
        st = _state(request)
        async with st.sm() as s:
            scheds = await project_repo.list_schedules(s, principal_id=p.id)
        existing = next((x for x in scheds if x.id == schedule_id), None)
        if existing is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "schedule not found")
        next_at = next_weekly_run(
            timezone=existing.timezone,
            weekday=existing.weekday,
            hour=existing.hour,
            minute=existing.minute,
        )
        async with st.sm.begin() as s:
            updated = await project_repo.toggle_schedule(
                s, principal_id=p.id, schedule_id=schedule_id, enabled=body.enabled, next_run_at=next_at
            )
        if updated is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "schedule not found")
        return updated

    @app.get("/v1/personal/models")
    async def personal_models(
        request: Request, _: Annotated[Principal, Depends(authorize(Action.SYSTEM_READ))]
    ) -> dict[str, Any]:
        from void.personal.models import status as model_status

        return model_status()

    @app.put("/v1/personal/models")
    async def personal_models_save(
        request: Request,
        body: dict[str, str],
        p: Annotated[Principal, Depends(authorize(Action.SETTINGS_WRITE))],
    ) -> dict[str, Any]:
        from void.personal.models import save_models
        from void.personal.models import status as model_status

        try:
            save_models(body)
        except ValueError as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
        await _audit(
            _state(request),
            p.id,
            Action.SETTINGS_WRITE,
            "personal:models",
            PolicyDecisionKind.ALLOW,
            "ok",
            "model folders updated",
        )
        out = model_status()
        out["restart_required"] = True
        return out

    @app.post("/v1/personal/models/search")
    async def personal_models_search(
        request: Request, _: Annotated[Principal, Depends(authorize(Action.SYSTEM_READ))]
    ) -> dict[str, Any]:
        from void.personal.models import discover
        from void.personal.models import status as model_status

        found = discover()
        out = model_status()
        out["suggested"] = found
        return out

    @app.get("/v1/pictures", response_model=PicturesOut)
    async def pictures_status(
        request: Request, _: Annotated[Principal, Depends(authorize(Action.SYSTEM_READ))]
    ) -> dict[str, Any]:
        return await asyncio.to_thread(_state(request).pictures.status)

    async def _picture_work(
        request: Request, p: Principal, what: str, start: Callable[[], object]
    ) -> dict[str, Any]:
        st = _state(request)
        try:
            start()
        except LibraryError as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
        await _audit(st, p.id, Action.SETTINGS_WRITE, "pictures", PolicyDecisionKind.ALLOW, "ok", what)
        return await asyncio.to_thread(st.pictures.status)

    def _picture_model(studio: Studio, name: str) -> PictureModel:
        model = studio.model(name)
        if model is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "there is no such model")
        return model

    @app.post("/v1/pictures/setup", response_model=PicturesOut)
    async def pictures_setup(
        request: Request,
        body: PictureFolderIn,
        p: Annotated[Principal, Depends(authorize(Action.SETTINGS_WRITE))],
    ) -> dict[str, Any]:
        studio = _state(request).pictures
        model = _picture_model(studio, body.model)
        to = Path(body.folder) if body.folder else None
        if country() in model.barred:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, "the licence of this model leaves this country out"
            )
        if to is not None and to not in await asyncio.to_thread(studio.places_for, model):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "that folder cannot take the model")
        return await _picture_work(request, p, f"fetching {model.name}", lambda: studio.set_up(model, to))

    @app.post("/v1/pictures/move", response_model=PicturesOut)
    async def pictures_move(
        request: Request,
        body: PictureFolderIn,
        p: Annotated[Principal, Depends(authorize(Action.SETTINGS_WRITE))],
    ) -> dict[str, Any]:
        if not body.folder:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "say which folder")
        studio, to = _state(request).pictures, Path(body.folder)
        model = _picture_model(studio, body.model)
        what = f"{'copying' if body.keep else 'moving'} {model.name}"
        return await _picture_work(request, p, what, lambda: studio.move(model, to, keep=body.keep))

    @app.post("/v1/pictures/cancel", response_model=PicturesOut)
    async def pictures_cancel(
        request: Request, _: Annotated[Principal, Depends(authorize(Action.SETTINGS_WRITE))]
    ) -> dict[str, Any]:
        studio = _state(request).pictures
        await studio.cancel()
        return await asyncio.to_thread(studio.status)

    @app.get("/v1/updates", response_model=UpdatesOut)
    async def updates_status(
        request: Request, _: Annotated[Principal, Depends(authorize(Action.SYSTEM_READ))]
    ) -> dict[str, Any]:
        return _state(request).updates.status()

    @app.post("/v1/updates/look", response_model=UpdatesOut)
    async def updates_look(
        request: Request, _: Annotated[Principal, Depends(authorize(Action.SETTINGS_WRITE))]
    ) -> dict[str, Any]:
        updates = _state(request).updates
        try:
            await updates.look()
        except UpdateError as e:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e)) from e
        return updates.status()

    @app.post("/v1/updates/choose", response_model=UpdatesOut)
    async def updates_choose(
        request: Request,
        body: UpdateChoiceIn,
        p: Annotated[Principal, Depends(authorize(Action.SETTINGS_WRITE))],
    ) -> dict[str, Any]:
        st = _state(request)
        try:
            await st.updates.choose(body.when)
        except UpdateError as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
        told = st.updates.status()
        what = f"version {told['new_version']}: {body.when}"
        await _audit(st, p.id, Action.SETTINGS_WRITE, "updates", PolicyDecisionKind.ALLOW, "ok", what)
        return told

    @app.put("/v1/updates/daily", response_model=UpdatesOut)
    async def updates_daily(
        request: Request,
        body: UpdateLookIn,
        _: Annotated[Principal, Depends(authorize(Action.SETTINGS_WRITE))],
    ) -> dict[str, Any]:
        updates = _state(request).updates
        updates.set_daily(body.daily)
        return updates.status()

    @app.post("/v1/updates/seen", response_model=UpdatesOut)
    async def updates_seen(
        request: Request, _: Annotated[Principal, Depends(authorize(Action.SETTINGS_WRITE))]
    ) -> dict[str, Any]:
        updates = _state(request).updates
        updates.seen()
        return updates.status()

    looking = asyncio.Lock()

    async def _suite(st: AppState) -> SuiteOut:
        rt = st.runtime
        facts = await rt.know_all() if isinstance(rt, AssistantRuntime) else {}
        reachable = (await rt.health()).status != "down"
        studio = await asyncio.to_thread(st.pictures.status)
        hears = {
            st.settings.asr_model: "Hearing what you say",
            st.settings.asr_low_power_model: "Hearing while a game needs the card",
            spotter.MODEL: "Noticing that you speak",
        }
        made = await asyncio.to_thread(suite.overview, facts if reachable else {}, studio["models"], hears)
        long_work = {
            "work": st.fetcher.work,
            "adding": st.adder.work,
            "optimise": st.optimiser.work,
        }
        told = {name: asdict(work) if work else None for name, work in long_work.items()}
        return SuiteOut.model_validate({**made, **told, "reachable": reachable})

    @app.get("/v1/models/suite", response_model=SuiteOut)
    async def model_suite(
        request: Request, _: Annotated[Principal, Depends(authorize(Action.SYSTEM_READ))]
    ) -> SuiteOut:
        """Which model does what on this PC, and which others are worth having."""
        return await _suite(_state(request))

    @app.get("/v1/models/newest", response_model=NewestOut)
    async def newest_models(
        request: Request, _: Annotated[Principal, Depends(authorize(Action.SETTINGS_WRITE))]
    ) -> dict[str, Any]:
        """Asks the public library of Ollama, at most once a day."""
        cache = _state(request).settings.data_dir / "newest-models.json"
        async with looking:
            pc = await asyncio.to_thread(this_pc)
            return asdict(await asyncio.to_thread(newest, cache, pc))

    @app.post("/v1/models/choose", response_model=SuiteOut)
    async def choose_model(
        request: Request,
        body: ChooseIn,
        p: Annotated[Principal, Depends(authorize(Action.SETTINGS_WRITE))],
    ) -> SuiteOut:
        st = _state(request)
        role = next((r for r in (await _suite(st)).roles if r.id == body.role), None)
        if role is None or (body.model and body.model not in {o.id for o in role.options}):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "that model cannot do this here")
        await asyncio.to_thread(save_choice, body.role, body.model)
        await _settle_models(st)
        what = f"{body.role}: {body.model or 'left to V.O.I.D.'}"
        await _audit(st, p.id, Action.SETTINGS_WRITE, "models", PolicyDecisionKind.ALLOW, "ok", what)
        return await _suite(st)

    @app.post("/v1/models/fetch", response_model=SuiteOut)
    async def fetch_model(
        request: Request,
        body: FetchIn,
        p: Annotated[Principal, Depends(authorize(Action.SETTINGS_WRITE))],
    ) -> SuiteOut:
        st = _state(request)
        try:
            work = st.fetcher.start(body.model)
        except FetchError as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
        what = f"fetching {work.model}"
        await _audit(st, p.id, Action.SETTINGS_WRITE, "models", PolicyDecisionKind.ALLOW, "ok", what)
        return await _suite(st)

    @app.post("/v1/models/cancel", response_model=SuiteOut)
    async def cancel_fetch(
        request: Request, _: Annotated[Principal, Depends(authorize(Action.SETTINGS_WRITE))]
    ) -> SuiteOut:
        st = _state(request)
        await st.fetcher.cancel()
        return await _suite(st)

    @app.post("/v1/models/look", response_model=LookOut)
    async def look_at_model(
        body: ModelPathIn, _: Annotated[Principal, Depends(authorize(Action.SETTINGS_WRITE))]
    ) -> LookOut:
        """What kind of model lies at a place on this PC. Nothing is changed."""
        found = await asyncio.to_thread(look, _place(body.path))
        return LookOut(
            kind=found.kind,
            title=found.title,
            detail=found.detail,
            name=found.name,
            size=found.size,
            others=[str(p) for p in found.others],
        )

    @app.post("/v1/models/add", response_model=SuiteOut)
    async def add_model(
        request: Request,
        body: ModelPathIn,
        p: Annotated[Principal, Depends(authorize(Action.SETTINGS_WRITE))],
    ) -> SuiteOut:
        st = _state(request)
        found = await asyncio.to_thread(look, _place(body.path))
        try:
            st.adder.start(found)
        except FetchError as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
        what = f"adding {found.title}"
        await _audit(st, p.id, Action.SETTINGS_WRITE, "models", PolicyDecisionKind.ALLOW, "ok", what)
        return await _suite(st)

    @app.post("/v1/models/optimise", response_model=SuiteOut)
    async def optimise_models(
        request: Request,
        body: OptimiseIn,
        p: Annotated[Principal, Depends(authorize(Action.SETTINGS_WRITE))],
    ) -> SuiteOut:
        """Find out how fast and how good models are on this PC, and keep what suits each best."""
        st = _state(request)
        able = [i.id for i in (await _suite(st)).items if i.optimise]
        if unknown := [m for m in body.models if m not in able]:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"cannot optimise {unknown[0]}")
        try:
            st.optimiser.start(body.models or able)
        except OptimiseError as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
        what = f"optimising {len(body.models or able)} models"
        await _audit(st, p.id, Action.SETTINGS_WRITE, "models", PolicyDecisionKind.ALLOW, "ok", what)
        return await _suite(st)

    @app.post("/v1/models/stop", response_model=SuiteOut)
    async def stop_model_work(
        request: Request, _: Annotated[Principal, Depends(authorize(Action.SETTINGS_WRITE))]
    ) -> SuiteOut:
        """Stop adding or optimising. What was finished stays."""
        st = _state(request)
        await st.adder.cancel()
        await st.optimiser.cancel()
        return await _suite(st)

    @app.get("/v1/models", response_model=ModelCatalogOut)
    async def list_models(
        request: Request, _: Annotated[Principal, Depends(authorize(Action.SYSTEM_READ))]
    ) -> ModelCatalogOut:
        st = _state(request)
        installed = await _usable_models(st)
        known = {m.id: m for m in ModelRouter(privacy_mode=st.settings.privacy_mode).catalog}
        specs = [
            known.get(mid)
            or ModelSpec(id=mid, provider="ollama", local=True, vram_gb=0.0, context_tokens=12_288)
            for mid in sorted(installed)
        ]
        catalog = tuple(s for s in specs if s is not None) or tuple(known.values())
        router = ModelRouter(privacy_mode=st.settings.privacy_mode, catalog=catalog)
        return ModelCatalogOut(
            privacy_mode=st.settings.privacy_mode,
            default_model=st.settings.default_model,
            models=router.list_models(),
        )

    @app.post("/v1/models/warm", response_model=ModelWarmOut)
    async def warm_model(
        request: Request,
        body: ModelWarmIn,
        _: Annotated[Principal, Depends(authorize(Action.SYSTEM_READ))],
    ) -> ModelWarmOut:
        """The owner picked this model in the chat: it comes in the background while another one answers."""
        st = _state(request)
        if body.model in ("auto", "ollama/auto"):
            if st.conductor is not None and not st.companion.low_power:
                st.conductor.pick("")
            return ModelWarmOut(model="auto", warming=False)
        name = body.model.removeprefix("ollama/")
        model = body.model if body.model.startswith("ollama/") else f"ollama/{name}"
        if model not in await _usable_models(st):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "model is not installed locally")

        rt = st.runtime
        if not isinstance(rt, AssistantRuntime):
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE, "model warmup needs the assistant runtime"
            )

        if st.conductor is not None:
            here = name in await rt.loaded_on_gpu()
            if not st.companion.low_power:
                st.conductor.pick(name)
            return ModelWarmOut(model=model, warming=not here and not st.companion.low_power)

        if model in st.ready_models:
            return ModelWarmOut(model=model, warming=False)
        if model in st.warming_models:
            return ModelWarmOut(model=model, warming=True)

        # Never background-warm a second big model while the boot/answer model is the chat path —
        # Ollama will evict it and the next reply waits minutes on USB.
        boot = st.settings.default_model
        if model != boot and boot in st.ready_models and st.warming_models:
            return ModelWarmOut(model=model, warming=False)

        st.warming_models.add(model)

        async def load() -> None:
            try:
                await rt.warm_up(model)
                st.ready_models.add(model)
            finally:
                st.warming_models.discard(model)

        task = asyncio.create_task(load(), name=f"warm-{name}")
        st.warm_tasks.add(task)
        task.add_done_callback(st.warm_tasks.discard)
        return ModelWarmOut(model=model, warming=True)

    @app.get("/v1/ready", response_model=ReadyOut)
    async def ready_status(
        request: Request, _: Annotated[Principal, Depends(authorize(Action.SYSTEM_READ))]
    ) -> ReadyOut:
        """Whether chat and speech are warm enough to use. The desktop shows a loading screen until ready."""
        st = _state(request)
        speech = st.voice.speech_ready()
        # Default model holds the loading screen briefly. Speech/Deep warm in the background.
        # After 20s, open anyway so a slow disk or Ollama update cannot trap the owner.
        gate = st.settings.default_model
        conductor = st.conductor
        standing_in = conductor is not None and conductor.answering
        blocking = gate in st.warming_models and gate not in st.ready_models and not standing_in
        # What comes while somebody else answers holds nothing up.
        warming_ids = set() if standing_in else {m.removeprefix("ollama/") for m in st.warming_models}
        rt = st.runtime
        if isinstance(rt, AssistantRuntime):
            warming_ids |= {m.removeprefix("ollama/") for m in rt.loading_models}
        warming = sorted(called(m) for m in warming_ids)
        waited = time.monotonic() - st.boot_started_at if st.boot_started_at else 0.0
        # Soft-open quickly so an Ollama update / slow USB disk cannot trap the owner.
        soft = blocking and waited >= 8.0
        chat = not blocking
        ready = chat or soft
        shown = " and ".join(warming)
        if warming and chat:
            detail = f"Loading {shown}"
        elif chat and speech:
            detail = "Ready"
        elif chat:
            detail = "Ready · speech still warming"
        elif soft:
            detail = f"Still loading {shown or 'models'} — opened early"
        elif warming:
            detail = f"Loading {shown}"
        else:
            detail = "Loading models"
        return ReadyOut(
            ready=ready,
            chat=chat,
            speech=speech,
            warming=warming,
            detail=detail,
            stand_in=called(conductor.stand_in)
            if conductor is not None and standing_in and not conductor.switching
            else "",
            coming=_coming(conductor),
        )

    @app.websocket("/v1/events")
    async def events_ws(websocket: WebSocket, since: Annotated[int, Query(ge=0)] = 0) -> None:
        st: AppState = websocket.app.state.void
        principal = OWNER if _token_ok(st, websocket.headers.get("authorization")) else None
        decision = st.broker.decide(principal, Action.EVENTS_READ, "/v1/events")
        if not decision.allowed:
            await _audit(
                st,
                "anonymous" if principal is None else principal.id,
                Action.EVENTS_READ,
                "/v1/events",
                PolicyDecisionKind.DENY,
                "denied",
                decision.reason,
            )
            await websocket.close(code=WS_POLICY_VIOLATION)
            return
        await websocket.accept()
        pump = asyncio.create_task(_pump_events(st, websocket, since))
        watch = asyncio.create_task(_until_client_closes(websocket))
        done, pending = await asyncio.wait({pump, watch}, return_when=asyncio.FIRST_COMPLETED)
        for t in pending:
            t.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for t in done:
            if (
                not t.cancelled()
                and (exc := t.exception()) is not None
                and not isinstance(exc, WebSocketDisconnect)
            ):
                raise exc


async def _until_client_closes(websocket: WebSocket) -> None:
    while True:
        msg = await websocket.receive()
        if msg["type"] == "websocket.disconnect":
            return


async def _pump_events(st: AppState, websocket: WebSocket, since: int) -> None:
    """Subscribe first, then replay from the database, then stream live events not already sent."""
    try:
        async with st.bus.subscribe() as sub:
            last = since
            while True:
                async with st.sm() as s:
                    page = await repo.events_since(s, last, limit=REPLAY_PAGE)
                for e in page:
                    await websocket.send_text(_frame(e))
                    last = e.seq
                if len(page) < REPLAY_PAGE:
                    break
            await websocket.send_text(f'{{"type":"replay.complete","seq":{last}}}')
            while True:
                e = await sub.get()
                if e.seq <= last:
                    continue
                await websocket.send_text(_frame(e))
                last = e.seq
    except SubscriberOverflow:
        await websocket.close(code=WS_TRY_AGAIN, reason="replay required")


def _frame(e: Event) -> str:
    return '{"type":"event","event":' + e.model_dump_json() + "}"


async def _db_health(st: AppState) -> ComponentHealth:
    try:
        async with asyncio.timeout(3):
            async with st.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        return ComponentHealth(name="database", status="ok")
    except Exception as e:
        return ComponentHealth(name="database", status="down", detail=type(e).__name__)


async def _ollama_recover(st: AppState, rt: AssistantRuntime) -> None:
    """Keep VOID up while Ollama restarts (updates). Only the model path goes dark, then re-warms."""
    was_down = False
    while True:
        try:
            await asyncio.sleep(4.0)
            health = await rt.health()
            down = health.status == "down"
            if down:
                if not was_down:
                    log.info("Ollama unreachable — VOID stays up; waiting for it to boot")
                    st.ready_models.clear()
                    st.runtime_error = health.detail
                was_down = True
                continue
            st.runtime_error = None
            if was_down:
                log.info("Ollama is back — reloading the default model")
                was_down = False
                rt.look_again()
                await _settle_models(st)
                model = st.settings.default_model
                if st.conductor is not None and not {model} & (st.warming_models | st.ready_models):
                    task = asyncio.create_task(_bring_talker(st, st.conductor), name=f"recover-{model}")
                    st.warm_tasks.add(task)
                    task.add_done_callback(st.warm_tasks.discard)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("ollama recover loop failed")
            await asyncio.sleep(8.0)


def _workspace_file(st: AppState, relative: str) -> Path:
    try:
        path = resolve_in_workspace(st.settings.workspace_dir, relative)
    except PathPolicyError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from e
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "the file is no longer there")
    return path


def _preview_image(path: Path) -> str:
    """A smaller JPEG for the chat; the full-size PNG stays in the workspace."""
    with Image.open(path) as image:
        small = image.convert("RGB")
        small.thumbnail((1920, 1200))
        out = io.BytesIO()
        small.save(out, format="JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


async def _owned_conversation(st: AppState, conversation_id: UUID, p: Principal) -> Conversation:
    async with st.sm() as s:
        conv = await repo.get_conversation(s, conversation_id)
    if conv is None or conv.principal_id != p.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "conversation not found")
    return conv


async def _owned_run(st: AppState, run_id: UUID, p: Principal) -> Run:
    async with st.sm() as s:
        run = await repo.get_run(s, run_id)
        conv = await repo.get_conversation(s, run.conversation_id) if run else None
    if run is None or conv is None or conv.principal_id != p.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "run not found")
    return run


async def _owned_definition(st: AppState, definition_id: UUID, p: Principal) -> AgentDefinition:
    async with st.sm() as s:
        definition = await agent_repo.get_definition(s, principal_id=p.id, definition_id=definition_id)
    if definition is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "agent definition not found")
    return definition


async def _owned_agent_run(st: AppState, run_id: UUID, p: Principal) -> AgentRunRecord:
    async with st.sm() as s:
        run = await agent_repo.get_agent_run(s, principal_id=p.id, run_id=run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "agent run not found")
    return run


_AGENT_TRANSITIONS: dict[AgentStatus, frozenset[AgentStatus]] = {
    AgentStatus.ACTIVE: frozenset({AgentStatus.DRAFT, AgentStatus.PAUSED}),
    AgentStatus.PAUSED: frozenset({AgentStatus.ACTIVE}),
    AgentStatus.RETIRED: frozenset({AgentStatus.DRAFT, AgentStatus.ACTIVE, AgentStatus.PAUSED}),
}


async def _agent_lifecycle(
    request: Request, agent_id: UUID, p: Principal, target: AgentStatus, verb: str
) -> AgentDefinition:
    st = _state(request)
    current = await _owned_definition(st, agent_id, p)
    if current.status is AgentStatus.RETIRED or current.status not in _AGENT_TRANSITIONS[target]:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"cannot {verb} an agent that is {current.status.value}",
        )

    async def tx(s: AsyncSession) -> tuple[AgentDefinition | None, list[Event]]:
        updated = await agent_repo.set_definition_status(
            s, principal_id=p.id, definition_id=agent_id, status=target
        )
        if updated is None:
            return None, []
        ev = await repo.append_event(
            s,
            EventType.AGENT_UPDATED,
            actor=p.id,
            correlation_id=updated.id,
            payload={
                "definition_id": str(updated.id),
                "name": updated.name,
                "version": updated.version,
                "status": target.value,
            },
        )
        return updated, [ev]

    updated = await st.writer.write(tx)
    if updated is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "agent definition not found")
    await _audit(
        st,
        p.id,
        Action.AGENT_WRITE,
        f"agent:{updated.id}",
        PolicyDecisionKind.ALLOW,
        "ok",
        f"{verb}: {updated.name} v{updated.version} -> {target.value}",
    )
    return updated


async def _owned_project(st: AppState, project_id: UUID, p: Principal) -> ProjectPlan:
    async with st.sm() as s:
        plan = await project_repo.get_plan(s, principal_id=p.id, project_id=project_id)
    if plan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "project not found")
    return plan


async def _owned_project_run(st: AppState, run_id: UUID, p: Principal) -> ProjectRunRecord:
    async with st.sm() as s:
        run = await project_repo.get_project_run(s, principal_id=p.id, run_id=run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "project run not found")
    return run


_PROJECT_TRANSITIONS: dict[ProjectStatus, frozenset[ProjectStatus]] = {
    ProjectStatus.ACTIVE: frozenset({ProjectStatus.DRAFT, ProjectStatus.PAUSED}),
    ProjectStatus.PAUSED: frozenset({ProjectStatus.ACTIVE}),
    ProjectStatus.ARCHIVED: frozenset({ProjectStatus.DRAFT, ProjectStatus.ACTIVE, ProjectStatus.PAUSED}),
}


async def _project_lifecycle(
    request: Request, project_id: UUID, p: Principal, target: ProjectStatus, verb: str
) -> ProjectPlan:
    st = _state(request)
    current = await _owned_project(st, project_id, p)
    if current.status is ProjectStatus.ARCHIVED or current.status not in _PROJECT_TRANSITIONS[target]:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"cannot {verb} a project that is {current.status.value}",
        )

    async def tx(s: AsyncSession) -> tuple[ProjectPlan | None, list[Event]]:
        updated = await project_repo.set_plan_status(
            s, principal_id=p.id, project_id=project_id, status=target
        )
        if updated is None:
            return None, []
        ev = await repo.append_event(
            s,
            EventType.PROJECT_UPDATED,
            actor=p.id,
            correlation_id=updated.id,
            payload={"project_id": str(updated.id), "status": target.value},
        )
        return updated, [ev]

    updated = await st.writer.write(tx)
    if updated is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "project not found")
    await _audit(
        st,
        p.id,
        Action.PROJECT_WRITE,
        f"project:{updated.id}",
        PolicyDecisionKind.ALLOW,
        "ok",
        f"{verb}: {updated.name} v{updated.version} -> {target.value}",
    )
    return updated


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, max_bytes: int, import_max: int = 12_000_000) -> None:
        self.app = app
        self.max_bytes = max_bytes
        self.import_max = import_max

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = self.import_max if scope.get("path") == "/v1/files/import" else self.max_bytes
        declared = dict(scope.get("headers") or []).get(b"content-length")
        if declared is not None and (not declared.isdigit() or int(declared) > limit):
            await JSONResponse({"detail": "request body too large"}, status_code=413)(scope, receive, send)
            return
        seen = 0

        async def limited() -> Message:
            nonlocal seen
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > limit:
                    raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "request body too large")
            return msg

        await self.app(scope, limited, send)

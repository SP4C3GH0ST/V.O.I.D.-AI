# ruff: noqa: F811  (the imported `api` fixture intentionally shares its name with test parameters)
"""Phase 3 gate behaviours over real HTTP against PostgreSQL: T04, T05 (extended), T11 (tool paths),
T17 approvals, voice mute, and a real local SAPI -> faster-whisper voice round trip."""

import asyncio
import json
import sys
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image
from sqlalchemy import update

from services.api import voice_service
from tests.integration.test_api import Api, _read_until, _ws, api  # noqa: F401  (fixture re-exported for this module)
from void.control.notices import Notice
from void.persistence.tables import ApprovalRow
from void.runtime.base import Chunk, Completed, ToolFinished, ToolStarted
from void.runtime.fixture import FixtureRuntime
from void.settings import Settings
from void.voice import TalkingOver, spotter
from void.voice.asr import asr_available, transcribe_wav
from void.voice.tts import speak_to_wav

pytestmark = pytest.mark.integration
# GitHub runs this folder on Linux; these four drive the real Windows desktop and voice.
windows_desktop = pytest.mark.skipif(sys.platform != "win32", reason="needs a Windows desktop")

NOTEPAD: dict[str, Any] = {
    "tool": "windows.open_notepad",
    "args": {"path": "notes/hello.txt", "text": "Hello from VOID Phase 3."},
}
SHEET: dict[str, Any] = {
    "tool": "files.write_spreadsheet",
    "args": {
        "path": "data/table.xlsx",
        "sheet": "Items",
        "headers": ["Item", "Qty"],
        "rows": [["Apples", 3], ["Pears", 5]],
    },
}


async def _preview(api: Api, payload: dict[str, Any]) -> dict[str, Any]:
    r = await api.http.post("/v1/tools/preview", json=payload)
    assert r.status_code == 200, r.text
    result: dict[str, Any] = r.json()
    return result


async def _decide(api: Api, approval_id: str, approve: bool) -> Any:
    return await api.http.post(f"/v1/approvals/{approval_id}/decide", json={"approve": approve})


async def _execute(api: Api, payload: dict[str, Any], approval_id: Any = None) -> Any:
    body = {**payload, **({"approval_id": approval_id} if approval_id else {})}
    return await api.http.post("/v1/tools/execute", json=body)


async def _approved(api: Api, payload: dict[str, Any]) -> str:
    preview = await _preview(api, payload)
    assert preview["requires_approval"] is True and preview["approval"]["status"] == "pending"
    approval_id = str(preview["approval"]["id"])
    r = await _decide(api, approval_id, True)
    assert r.status_code == 200 and r.json()["status"] == "approved"
    return approval_id


@windows_desktop
async def test_t04_notepad_writes_and_verifies(api: Api) -> None:
    preview = await _preview(api, NOTEPAD)
    approval_id = str(preview["approval"]["id"])
    # Nothing runs before the owner approves.
    assert (await _execute(api, NOTEPAD, approval_id)).status_code == 409
    assert (await _decide(api, approval_id, True)).status_code == 200
    r = await _execute(api, NOTEPAD, approval_id)
    assert r.status_code == 200, r.text
    outcome = r.json()
    assert outcome["verified"] is True and outcome["detail"]["path"] == "notes/hello.txt"
    assert outcome["detail"]["notepad_open"] is True


async def test_t17_changed_args_after_approval_are_denied_and_invalidated(api: Api) -> None:
    approval_id = await _approved(api, SHEET)
    tampered = {"tool": SHEET["tool"], "args": {**SHEET["args"], "rows": [["Evil", 99]]}}
    assert (await _execute(api, tampered, approval_id)).status_code == 409
    approvals = (await api.http.get("/v1/approvals")).json()
    mine = next(a for a in approvals if a["id"] == approval_id)
    assert mine["status"] == "denied"  # invalidated: the correct args cannot resurrect it
    assert (await _execute(api, SHEET, approval_id)).status_code == 409


async def test_approval_replay_revoke_and_expiry(api: Api) -> None:
    first = await _approved(api, NOTEPAD)
    r = await api.http.post(f"/v1/approvals/{first}/revoke")
    assert r.status_code == 200 and r.json()["status"] == "revoked"
    assert (await _execute(api, NOTEPAD, first)).status_code == 409

    second = await _approved(api, NOTEPAD)
    assert (await _execute(api, NOTEPAD, second)).status_code == 200
    assert (await _execute(api, NOTEPAD, second)).status_code == 409  # single use

    third = await _approved(api, SHEET)
    async with api.sm.begin() as s:
        await s.execute(
            update(ApprovalRow)
            .where(ApprovalRow.id == third)
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    assert (await _execute(api, SHEET, third)).status_code == 409


async def test_spreadsheet_write_and_verify(api: Api) -> None:
    approval_id = await _approved(api, SHEET)
    r = await _execute(api, SHEET, approval_id)
    assert r.status_code == 200, r.text
    outcome = r.json()
    assert outcome["verified"] is True and outcome["detail"]["rows"] == 2 and outcome["detail"]["bytes"] > 0


@windows_desktop
async def test_screenshot_needs_approval_and_verifies(api: Api) -> None:
    payload = {"tool": "windows.screenshot", "args": {"path": "shots/screen.png"}}
    preview = await _preview(api, payload)
    assert preview["risk"] == "R2"
    approval_id = str(preview["approval"]["id"])
    assert (await _decide(api, approval_id, True)).status_code == 200
    r = await _execute(api, payload, approval_id)
    assert r.status_code == 200, r.text
    outcome = r.json()
    assert outcome["detail"]["width"] > 0 and outcome["detail"]["bytes"] > 0
    assert "width" in outcome["detail"] and "pixels" not in json.dumps(
        outcome
    )  # metadata only, never the image


@windows_desktop
async def test_r0_tools_run_without_approval(api: Api) -> None:
    r = await _execute(api, {"tool": "windows.list_windows", "args": {}})
    assert r.status_code == 200, r.text
    assert r.json()["verified"] is True and isinstance(r.json()["detail"]["windows"], list)


async def test_t05_traversal_and_unknown_tool_denied(api: Api) -> None:
    for payload in (
        {"tool": "windows.open_notepad", "args": {"path": "../evil.txt", "text": "x"}},
        {"tool": "windows.open_notepad", "args": {"path": "C:/evil.txt", "text": "x"}},
        {"tool": "shell.run", "args": {"command": "calc"}},
    ):
        assert (await api.http.post("/v1/tools/preview", json=payload)).status_code == 422


async def test_tool_events_reach_subscribers(api: Api) -> None:
    async with await _ws(api) as ws:
        approval_id = await _approved(api, SHEET)
        assert (await _execute(api, SHEET, approval_id)).status_code == 200
        seen: list[str] = []
        deadline = asyncio.get_running_loop().time() + 10
        while asyncio.get_running_loop().time() < deadline and "tool.executed" not in seen:
            frame = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
            if frame["type"] == "event":
                seen.append(frame["event"]["type"])
    assert seen.index("approval.requested") < seen.index("approval.decided") < seen.index("tool.executed")


async def test_voice_status_and_mute(api: Api) -> None:
    status = (await api.http.get("/v1/voice/status")).json()
    assert status["tts_available"] is True and status["asr_model"]
    muted = await api.http.post("/v1/voice/mute", json={"muted": True})
    assert muted.json()["muted"] is True
    assert (await api.http.post("/v1/voice/speak", json={"text": "hello"})).status_code == 409
    assert (await api.http.post("/v1/voice/listen/start")).status_code == 409
    unmuted = await api.http.post("/v1/voice/mute", json={"muted": False})
    assert unmuted.json()["muted"] is False


@windows_desktop
@pytest.mark.skipif(not asr_available(), reason="faster-whisper/sounddevice not installed")
def test_voice_round_trip_sapi_to_whisper(tmp_path: Path) -> None:
    wav = tmp_path / "speech.wav"
    speak_to_wav("Hello from Void. This is a local speech test.", wav)
    text = transcribe_wav(wav, Settings().asr_root, Settings().asr_model)
    assert "speech test" in text.lower()


async def test_chat_tools_are_recorded_as_events_and_audit(api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    async def stream(_self: Any, **_kw: Any) -> AsyncIterator[Chunk]:
        yield ToolStarted("c1", "create_note", "Writing a note")
        yield ToolFinished("c1", "create_note", "private-name.txt: created", True, {"opened": True})
        yield Completed("Done")

    monkeypatch.setattr(FixtureRuntime, "stream", stream)
    conv = (await api.http.post("/v1/conversations")).json()["id"]
    async with await _ws(api) as ws:
        run = (await api.http.post(f"/v1/conversations/{conv}/messages", json={"text": "note"})).json()[
            "run"
        ]["id"]
        events = await _read_until(ws, run)
    tools = [e for e in events if e["type"].startswith("tool.")]
    assert [e["type"] for e in tools] == ["tool.started", "tool.executed"]
    assert all(e["run_id"] == run and e["conversation_id"] == conv for e in tools)
    audit = json.dumps((await api.http.get("/v1/audit")).json())
    assert "tool:create_note" in audit and "private-name" not in audit


async def test_file_endpoints_stay_inside_the_workspace(api: Api, tmp_path: Path) -> None:
    (tmp_path / "secret.txt").write_text("x")
    Image.new("RGB", (40, 20)).save(tmp_path / "workspace" / "shot.png")
    for path in ("../secret.txt", str(tmp_path / "secret.txt"), "missing.txt"):
        assert 400 <= (await api.http.post("/v1/files/open", json={"path": path})).status_code < 500
        assert 400 <= (await api.http.post("/v1/files/image", json={"path": path})).status_code < 500
    image = await api.http.post("/v1/files/image", json={"path": "shot.png"})
    assert image.status_code == 200 and image.json()["data_url"].startswith("data:image/jpeg;base64,")


async def test_any_saved_file_can_be_shown_beside_the_chat(api: Api, tmp_path: Path) -> None:
    from void.studio import make

    space = tmp_path / "workspace"
    report = "# Tides\n\n## Why they move\n\nThe moon pulls the sea.\n\n- Spring tide\n- Neap tide\n"
    story = make.from_text("Tides", report)
    kinds = {"pptx": "deck", "docx": "word", "txt": "text"}
    if sys.platform == "win32":  # printed by the browser that comes with Windows
        kinds["pdf"] = "pdf"
    made = [space / "made" / f"Tides.{ending}" for ending in kinds]
    made[0].parent.mkdir()
    for path, kind in zip(made, kinds.values(), strict=True):
        assert make.write(path, kind, story)
    (space / "note.py").write_text("print('hi')", encoding="utf-8")
    Image.new("RGB", (40, 20)).save(space / "shot.png")
    for name in [*(p.relative_to(space).as_posix() for p in made), "note.py", "shot.png"]:
        shown = await api.http.post("/v1/files/render", json={"path": name})
        assert shown.status_code == 200, (name, shown.text)
        assert "<html" in shown.json()["html"].casefold()
    outside = await api.http.post("/v1/files/render", json={"path": "../secret.txt"})
    assert 400 <= outside.status_code < 500


async def test_the_bell_can_be_cleared_and_one_call_fills_the_shell(api: Api) -> None:
    companion = api.app.state.void.companion
    companion._notices = {7: Notice(7, "WhatsApp", True, datetime.now(UTC))}
    assert [n["id"] for n in (await api.http.get("/v1/companion")).json()["notices"]] == [7]
    assert (await api.http.post("/v1/notices/clear")).json()["notices"] == []
    companion._notices = {}
    everything = (await api.http.get("/v1/overview")).json()
    assert set(everything) == {"conversations", "projects", "runs", "schedules"}


class _SilentRecorder:
    """No microphone in tests: always silent."""

    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self.started = asyncio.Event()
        self.open = False

    def start(self, **_kw: Any) -> None:
        self.open = True
        self._loop.call_soon_threadsafe(self.started.set)

    def snapshot(self) -> Any:
        return np.zeros(0, dtype=np.float32)

    @property
    def recording(self) -> bool:
        return self.open

    def drop_before(self, sample: int) -> None:
        pass

    def stop(self) -> Any:
        self.open = False
        return self.snapshot()


class _TalkingRecorder(_SilentRecorder):
    """Always holds two seconds of sound; what it says is decided by the test."""

    def snapshot(self) -> Any:
        return np.zeros(32_000, dtype=np.float32)


def _speaking_without_spotter(monkeypatch: pytest.MonkeyPatch, voice: Any, *, speaking: list[bool]) -> None:
    """V.O.I.D. is talking, past its opening second, and the main recognizer listens for orders."""
    monkeypatch.setattr(type(voice._speaker), "speaking", property(lambda _self: speaking[0]))
    monkeypatch.setattr(voice_service, "SPEECH_GRACE_S", 0.0)
    monkeypatch.setattr(spotter, "on_gpu", lambda: False)
    monkeypatch.setattr(spotter, "available", lambda _root: False)
    # Its voice is in the room the whole time, although no sound card plays it here.
    monkeypatch.setattr(voice._echo, "clear_for", lambda: 0.0)


async def test_an_order_to_stop_ends_the_reply_and_starts_the_next_turn(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorder = _TalkingRecorder(asyncio.get_running_loop())
    voice = api.app.state.void.voice
    interrupted = asyncio.Event()
    echo = [("the", 0.0, 0.2), ("moons", 0.2, 0.5)]
    mic: list[Any] = [echo]
    states: list[dict[str, Any]] = []
    write = voice._write

    async def record(kind: Any, payload: dict[str, Any]) -> None:
        states.append(payload)
        await write(kind, payload)

    async def on_interrupt() -> None:
        interrupted.set()

    monkeypatch.setattr(voice, "_recorder", recorder)
    monkeypatch.setattr(voice, "_asr_available", True)
    monkeypatch.setattr(voice, "_write", record)
    monkeypatch.setattr(voice, "on_interrupt", on_interrupt)
    monkeypatch.setattr(voice, "preload", lambda: None)
    for said in ("aloud", "said_since"):
        monkeypatch.setattr(
            voice._speaker, said, lambda *_a: "Saturn has many moons, and the largest is Titan."
        )
    monkeypatch.setattr(voice_service, "WATCH_EVERY_S", 0.01)
    monkeypatch.setattr(voice_service, "wait_for_turn", lambda _snapshot, _cancel, **_k: True)
    monkeypatch.setattr(voice_service, "transcribe_samples", lambda *_a, **_k: "Tell me about Saturn.")
    monkeypatch.setattr(voice_service, "transcribe_words", lambda *_a, **_k: mic[0])
    monkeypatch.setattr(voice_service, "voice_in", lambda _audio: True)
    monkeypatch.setattr(voice, "_profile", None)
    speaking = [False]
    _speaking_without_spotter(monkeypatch, voice, speaking=speaking)

    assert await voice.listen_turn(conversation=True) == ("Tell me about Saturn.", "speech")
    assert recorder.open and not voice.status()["listening"]
    voice._replying = speaking[0] = True
    await asyncio.sleep(0.15)
    assert not interrupted.is_set(), "its own echo must not stop it"
    # Without the owner's voiceprint only an order cuts in: other talk in the room does not.
    mic[0] = [*echo, ("no", 0.6, 0.8), ("what", 0.8, 1.0), ("about", 1.0, 1.2), ("Mars", 1.2, 1.5)]
    await asyncio.sleep(0.15)
    assert not interrupted.is_set(), "ordinary talk is not an order"
    mic[0] = [*echo, ("stop", 0.6, 0.9)]
    await asyncio.wait_for(interrupted.wait(), timeout=5)
    speaking[0] = False
    assert {"state": "idle", "interrupted": True} in states
    assert (await voice.listen_turn(conversation=True))[1] == "speech"

    # A conversation nobody continues closes its own microphone.
    monkeypatch.setattr(voice_service, "ABANDONED_S", 0.05)
    for _ in range(200):
        if not recorder.open:
            break
        await asyncio.sleep(0.01)
    assert not recorder.open


async def test_a_notification_is_opened_only_on_request_and_audited_without_its_text(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    from void.control import notices

    text = notices.NoticeText("WhatsApp", "Asha", "the surprise party is at eight")
    monkeypatch.setattr(notices, "read", lambda notice_id: text if notice_id == 7 else None)
    assert (await api.http.post("/v1/notices/8/reveal")).status_code == 404
    shown = await api.http.post("/v1/notices/7/reveal")
    assert shown.json() == {"app": "WhatsApp", "title": "Asha", "text": text.text}
    assert (
        await api.http.post("/v1/notices/7/reveal", headers={"Authorization": "Bearer wrong"})
    ).status_code == 401
    audit = (await api.http.get("/v1/audit")).text
    assert "notification from WhatsApp read" in audit and "Asha" not in audit and "surprise" not in audit
    bad = {"power": "turbo", "announce": True, "listen_for_answer": True}
    assert (await api.http.put("/v1/companion", json=bad)).status_code == 422


async def test_its_own_garbled_voice_never_interrupts_it(api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    """The owner's case of 2026-12-24: speaker beside the microphone, and an echo too garbled to match the reply."""
    recorder = _TalkingRecorder(asyncio.get_running_loop())
    voice = api.app.state.void.voice
    interrupted: list[bool] = []
    garbled = [("I", 0.0, 0.2), ("can", 0.2, 0.4), ("send", 0.4, 0.7), ("you", 0.7, 0.9), ("back", 0.9, 1.2)]

    class Profile:
        margin_now: float | None = -0.4
        owner = None

        def margin(self, _audio: Any) -> float | None:
            return self.margin_now

    async def on_interrupt() -> None:
        interrupted.append(True)

    monkeypatch.setattr(voice, "_recorder", recorder)
    monkeypatch.setattr(voice, "_asr_available", True)
    monkeypatch.setattr(voice, "on_interrupt", on_interrupt)
    monkeypatch.setattr(voice, "preload", lambda: None)
    monkeypatch.setattr(voice._speaker, "aloud", lambda *_a: "I find the present company agreeable.")
    monkeypatch.setattr(type(voice._speaker), "silent_for", property(lambda _self: 0.0))
    monkeypatch.setattr(voice_service, "WATCH_EVERY_S", 0.01)
    monkeypatch.setattr(voice_service, "TAIL_S", 0.01)
    monkeypatch.setattr(voice_service, "wait_for_turn", lambda _snapshot, _cancel, **_k: True)
    monkeypatch.setattr(voice_service, "transcribe_samples", lambda *_a, **_k: "Hi, how are you?")
    monkeypatch.setattr(voice_service, "transcribe_words", lambda *_a, **_k: garbled)
    monkeypatch.setattr(voice_service, "voice_in", lambda _audio: True)
    speaking = [False]
    _speaking_without_spotter(monkeypatch, voice, speaking=speaking)
    try:
        for profile in (None, Profile()):
            monkeypatch.setattr(voice, "_profile", None)
            monkeypatch.setattr(type(voice._speaker), "silent_for", property(lambda _self: 9.0))
            await voice.listen_turn(conversation=True)
            monkeypatch.setattr(voice, "_profile", profile)
            monkeypatch.setattr(type(voice._speaker), "silent_for", property(lambda _self: 0.0))
            voice._replying = speaking[0] = True
            await asyncio.sleep(0.3)
            assert not interrupted, f"interrupted itself (voice known: {profile is not None})"
            if profile is not None:
                # The same words in the owner's voice do interrupt.
                profile.margin_now = TalkingOver.MOST
                for _ in range(200):
                    if interrupted:
                        break
                    await asyncio.sleep(0.03)
                assert interrupted
            speaking[0] = False
    finally:
        monkeypatch.setattr(type(voice._speaker), "silent_for", property(lambda _self: 9.0))
        await voice.cancel()


@pytest.mark.skipif(not asr_available(), reason="faster-whisper/sounddevice not installed")
async def test_a_conversation_ended_right_after_the_greeting_does_not_hang(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorder = _SilentRecorder(asyncio.get_running_loop())
    voice = api.app.state.void.voice
    monkeypatch.setattr(voice, "_recorder", recorder)
    monkeypatch.setattr(voice, "preload", lambda: None)
    ended = time.monotonic()
    monkeypatch.setattr(type(voice._speaker), "silent_for", property(lambda _self: time.monotonic() - ended))
    turn = asyncio.create_task(voice.listen_turn(conversation=True))
    await asyncio.wait_for(recorder.started.wait(), timeout=5)
    await asyncio.sleep(0.05)  # the room is still settling
    await voice.cancel()
    assert await asyncio.wait_for(turn, timeout=5) == ("", "cancelled")
    assert not recorder.open and voice.status()["listening"] is False


@pytest.mark.skipif(not asr_available(), reason="faster-whisper/sounddevice not installed")
@pytest.mark.parametrize(
    "path, body", [("voice/cancel", None), ("voice/mute", {"muted": True}), ("runs/stop-all", None)]
)
async def test_a_hands_free_turn_ends_and_releases_the_microphone(
    api: Api, monkeypatch: pytest.MonkeyPatch, path: str, body: Any
) -> None:
    recorder = _SilentRecorder(asyncio.get_running_loop())
    voice = api.app.state.void.voice
    monkeypatch.setattr(voice, "_recorder", recorder)
    monkeypatch.setattr(voice, "preload", lambda: None)  # shutting down would wait for the model
    turn = asyncio.create_task(api.http.post("/v1/voice/turn"))
    try:
        await asyncio.wait_for(recorder.started.wait(), timeout=5)
        for _ in range(50):
            if voice._turn is not None:
                break
            await asyncio.sleep(0.01)
        assert (await api.http.post("/v1/voice/turn")).status_code == 409
        assert (await api.http.post("/v1/voice/listen/stop")).status_code == 409
        assert (await api.http.post(f"/v1/{path}", json=body)).status_code < 300
        assert (await turn).json() == {"text": "", "ended": "cancelled", "speaker": None}
        assert not recorder.open and voice.status()["listening"] is False
    finally:
        if not turn.done():
            await api.http.post("/v1/voice/cancel")
            await turn


async def test_a_spoken_reply_is_voiced_as_it_is_written_and_can_be_interrupted(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    said: list[str] = []
    ends: list[bool] = []
    voice = api.app.state.void.voice

    async def begin() -> None:
        said.clear()

    async def end(*, completed: bool) -> None:
        ends.append(completed)

    monkeypatch.setattr(voice, "begin_reply", begin)
    monkeypatch.setattr(voice, "feed_reply", said.append)
    monkeypatch.setattr(voice, "end_reply", end)
    conv = (await api.http.post("/v1/conversations")).json()["id"]
    url = f"/v1/conversations/{conv}/messages"
    async with await _ws(api) as ws:
        run = (await api.http.post(url, json={"text": "one two", "spoken": True})).json()["run"]["id"]
        done = await _read_until(ws, run)
        written = next(e for e in done if e["type"] == "model.stream.completed")["payload"]["text"]
        assert "".join(said) == written and len(said) > 1
        run = (await api.http.post(url, json={"text": "word " * 200, "spoken": True})).json()["run"]["id"]
        assert (await api.http.post("/v1/voice/stop")).status_code == 200
        assert (await _read_until(ws, run))[-1]["payload"]["status"] == "cancelled"
    assert ends == [True, False]
    # The chat is free again as soon as the interruption returns.
    assert (await api.http.post(url, json={"text": "next"})).status_code == 202

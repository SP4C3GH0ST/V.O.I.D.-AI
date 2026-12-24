# ruff: noqa: F811  (the imported `api` fixture intentionally shares its name with test parameters)
"""Phase 3 gate behaviours over real HTTP against PostgreSQL: T04, T05 (extended), T11 (tool paths),
T17 approvals, voice mute, and a real local SAPI -> faster-whisper voice round trip."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import update

from tests.integration.test_api import Api, _ws, api  # noqa: F401  (fixture re-exported for this module)
from void.persistence.tables import ApprovalRow
from void.settings import Settings
from void.voice.asr import asr_available, transcribe_wav
from void.voice.tts import speak_to_wav

pytestmark = pytest.mark.integration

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


@pytest.mark.skipif(not asr_available(), reason="faster-whisper/sounddevice not installed")
def test_voice_round_trip_sapi_to_whisper(tmp_path: Path) -> None:
    wav = tmp_path / "speech.wav"
    speak_to_wav("Hello from Void. This is a local speech test.", wav)
    text = transcribe_wav(wav, Settings().asr_root, Settings().asr_model)
    assert "speech test" in text.lower()

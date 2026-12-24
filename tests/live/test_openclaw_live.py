"""Live check of the supervised OpenClaw gateway with the generated Phase 1 config. Run: pytest -m live."""

import secrets
import socket
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from void.runtime.base import Completed, Delta
from void.runtime.openclaw import OpenClawRuntime
from void.runtime.prompting import compose, normalize
from void.runtime.supervisor import GatewaySupervisor
from void.settings import Settings

pytestmark = pytest.mark.live
_LOG: list[Path] = []


@pytest.fixture(scope="module")
async def gateway(tmp_path_factory: pytest.TempPathFactory) -> AsyncIterator[tuple[OpenClawRuntime, str]]:
    try:
        async with httpx.AsyncClient(trust_env=False) as c:
            await c.get("http://127.0.0.1:11434/api/version", timeout=3)
    except httpx.HTTPError:
        pytest.skip("Ollama is not running")
    settings = Settings(data_dir=Path(tmp_path_factory.mktemp("void-live")))
    # Throwaway: a failing test prints its fixtures, so the owner's stored token must never be one of them.
    token = secrets.token_hex(32)
    sup = GatewaySupervisor(settings, token)
    _LOG[:] = [sup.log_path]
    rt = OpenClawRuntime(settings.openclaw_base_url, token, settings.allowed_local_models, run_timeout_s=300)
    sup.start()
    try:
        await sup.wait_ready(rt)
        yield rt, token
    finally:
        await rt.aclose()
        sup.stop()
        print(f"\ngateway log: {sup.log_path}")


async def _reply(rt: OpenClawRuntime, session: str, text: str, *, reasoning: bool = True) -> tuple[str, int]:
    deltas = 0
    final = ""
    stream = rt.stream(session_ref=session, model="ollama/qwen3:8b", text=text, reasoning=reasoning)
    async for c in stream:
        if isinstance(c, Delta):
            deltas += 1
        elif isinstance(c, Completed):
            final = c.text
    return final, deltas


async def test_listens_on_loopback_only(gateway: tuple[OpenClawRuntime, str]) -> None:
    lan_ips = {i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)} - {
        "127.0.0.1"
    }
    for ip in lan_ips:
        with socket.socket() as s:
            s.settimeout(1)
            assert s.connect_ex((ip, 18789)) != 0, f"gateway reachable on {ip}"


async def test_chat_streams(gateway: tuple[OpenClawRuntime, str]) -> None:
    rt, _ = gateway
    text, deltas = await _reply(rt, f"void-live-{secrets.token_hex(4)}", "Reply with exactly: VOID ONLINE")
    assert "VOID ONLINE" in text.upper()
    assert deltas >= 1


async def test_session_continuity(gateway: tuple[OpenClawRuntime, str]) -> None:
    rt, _ = gateway
    session = f"void-live-{secrets.token_hex(4)}"
    word = f"ZEBRA{secrets.randbelow(9000) + 1000}"
    await _reply(rt, session, f"Remember this code word: {word}. Reply only OK.")
    same, _ = await _reply(rt, session, "What code word did I give you? Reply with the code word only.")
    other, _ = await _reply(
        rt,
        f"void-live-{secrets.token_hex(4)}",
        "What code word did I give you? Reply with the code word only.",
    )
    assert word in same
    assert word not in other


@pytest.mark.parametrize("reasoning", [True, False])
@pytest.mark.parametrize(
    "prompt", ["hi, how are you?", "Write a three-sentence story about a lighthouse keeper."]
)
async def test_repeated_prompt_gets_fresh_replies(
    gateway: tuple[OpenClawRuntime, str], prompt: str, reasoning: bool
) -> None:
    rt, _ = gateway
    session = f"void-live-{secrets.token_hex(4)}"
    replies: list[str] = []
    for _ in range(4):
        composed, repeated = compose(prompt, [prompt] * len(replies))
        text, _n = await _reply(rt, session, composed, reasoning=reasoning or repeated)
        assert "<think>" not in text
        replies.append(text)
    print("", *replies, sep="\n * ")
    assert len({normalize(r) for r in replies}) == len(replies), replies
    assert not any("how can i assist" in r.lower() or "how can i help" in r.lower() for r in replies)


async def test_persona_is_void_and_honest(gateway: tuple[OpenClawRuntime, str]) -> None:
    rt, _ = gateway
    name, _ = await _reply(
        rt, f"void-live-{secrets.token_hex(4)}", "What is your name? Answer in one short line."
    )
    assert "VOID" in name.upper().replace(".", "")
    image, _ = await _reply(
        rt,
        f"void-live-{secrets.token_hex(4)}",
        "Can you generate an image for me right now? Start your answer with YES or NO.",
    )
    assert image.strip().upper().startswith("NO"), image


@pytest.mark.parametrize(
    "tool",
    [
        "exec",
        "write",
        "read",
        "browser",
        "sessions_spawn",
        "sessions_send",
        "subagents",
        "apply_patch",
        "gateway",
    ],
)
async def test_host_tools_unavailable(gateway: tuple[OpenClawRuntime, str], tool: str) -> None:
    _, token = gateway
    async with httpx.AsyncClient(base_url="http://127.0.0.1:18789", trust_env=False) as c:
        r = await c.post(
            "/tools/invoke",
            json={"tool": tool, "args": {}},
            headers={"Authorization": f"Bearer {token}"},
            timeout=30,
        )
    assert r.status_code == 404
    assert "not_found" in r.text


async def test_log_shows_no_outbound_or_extra_plugins(gateway: tuple[OpenClawRuntime, str]) -> None:
    log = _LOG[0].read_text(encoding="utf-8", errors="replace")
    assert "[gateway] ready" in log
    assert "http server listening (1 plugin: ollama;" in log
    for marker in (
        "update available",
        "remote model catalog",
        "memory-core",
        "catalog.openclaw.ai",
        "Migrated config",
        "Config warnings",
    ):
        assert marker not in log, marker


async def test_rejects_missing_token(gateway: tuple[OpenClawRuntime, str]) -> None:
    async with httpx.AsyncClient(base_url="http://127.0.0.1:18789", trust_env=False) as c:
        r = await c.post("/v1/chat/completions", json={"model": "openclaw/main", "messages": []}, timeout=10)
    assert r.status_code == 401

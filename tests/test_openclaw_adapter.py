"""T25: the runtime adapter degrades visibly, retries within its limit and never fabricates output."""

import json
from collections.abc import Callable

import httpx
import pytest

from void.runtime.base import Completed, Delta, ModelNotAllowed, RuntimeError_, RuntimeUnavailable
from void.runtime.fixture import FIXTURE_PREFIX, FixtureRuntime
from void.runtime.openclaw import OpenClawRuntime

MODELS = ("ollama/qwen3:8b", "ollama/qwen3:14b")
TOKEN = "test-gateway-token"


def _sse(*contents: str, done: bool = True, usage: dict[str, int] | None = None) -> bytes:
    lines = [
        "data: " + json.dumps({"choices": [{"index": 0, "delta": {"content": c}}]}) + "\n\n" for c in contents
    ]
    if usage:
        lines.append("data: " + json.dumps({"choices": [], "usage": usage}) + "\n\n")
    if done:
        lines.append("data: [DONE]\n\n")
    return "".join(lines).encode()


def _runtime(handler: Callable[[httpx.Request], httpx.Response], max_retries: int = 2) -> OpenClawRuntime:
    return OpenClawRuntime(
        "http://127.0.0.1:18789",
        TOKEN,
        MODELS,
        max_retries=max_retries,
        retry_backoff_s=0,
        transport=httpx.MockTransport(handler),
    )


async def _collect(rt: OpenClawRuntime | FixtureRuntime, model: str = MODELS[0]) -> list[Delta | Completed]:
    return [c async for c in rt.stream(session_ref="void-conv-1", model=model, text="hello")]


async def test_streams_and_sends_session_and_model() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, content=_sse("Hel", "lo", usage={"total_tokens": 7}))

    chunks = await _collect(_runtime(handler), model="ollama/qwen3:14b")
    assert chunks == [Delta("Hel"), Delta("lo"), Completed("Hello", {"total_tokens": 7})]
    body = json.loads(seen[0].content)
    assert body["user"] == "void-conv-1"
    assert body["model"] == "openclaw/main"
    assert body["stream"] is True
    assert seen[0].headers["x-openclaw-model"] == "ollama/qwen3:14b"
    assert seen[0].headers["authorization"] == f"Bearer {TOKEN}"


async def test_quick_replies_use_the_non_reasoning_provider() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, content=_sse("ok"))

    rt = _runtime(handler)
    async for _ in rt.stream(session_ref="s", model=MODELS[0], text="hi", reasoning=False):
        pass
    assert seen[0].headers["x-openclaw-model"] == "ollama-quick/qwen3:8b"
    assert json.loads(seen[0].content)["messages"] == [{"role": "user", "content": "hi"}]


async def test_retries_503_then_succeeds() -> None:
    calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(503) if calls < 3 else httpx.Response(200, content=_sse("ok"))

    assert (await _collect(_runtime(handler)))[-1] == Completed("ok", None)
    assert calls == 3


async def test_gives_up_after_retry_limit_without_output() -> None:
    calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(503)

    chunks: list[Delta | Completed] = []
    with pytest.raises(RuntimeUnavailable):
        async for c in _runtime(handler, max_retries=2).stream(session_ref="s", model=MODELS[0], text="x"):
            chunks.append(c)
    assert calls == 3
    assert chunks == []


async def test_connection_refused_is_unavailable() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=req)

    with pytest.raises(RuntimeUnavailable):
        await _collect(_runtime(handler, max_retries=1))
    health = await _runtime(handler).health()
    assert health.status == "down"
    assert TOKEN not in (health.detail or "")


async def test_partial_stream_is_not_retried_or_completed() -> None:
    calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, content=_sse("partial", done=False))

    chunks: list[Delta | Completed] = []
    with pytest.raises(RuntimeError_) as exc:
        async for c in _runtime(handler).stream(session_ref="s", model=MODELS[0], text="x"):
            chunks.append(c)
    assert calls == 1
    assert chunks == [Delta("partial")]
    assert "partial output" in str(exc.value)


async def test_auth_failure_not_retried_and_token_not_leaked() -> None:
    calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(401, json={"error": "unauthorized"})

    with pytest.raises(RuntimeError_) as exc:
        await _collect(_runtime(handler))
    assert calls == 1
    assert not isinstance(exc.value, RuntimeUnavailable)
    assert TOKEN not in str(exc.value)


async def test_stream_error_object_raises() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b'data: {"error": {"message": "model crashed"}}\n\n')

    with pytest.raises(RuntimeError_, match="model crashed"):
        await _collect(_runtime(handler))


async def test_health_reports_degraded_while_starting() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/tools/invoke"
        return httpx.Response(400)

    health = await _runtime(handler).health()
    assert health.status == "degraded"


@pytest.mark.parametrize("model", ["openai/gpt-5", "ollama/llama3:70b", "qwen3:8b"])
async def test_model_outside_allowlist_rejected_before_any_request(model: str) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        raise AssertionError("no request may be sent")

    with pytest.raises(ModelNotAllowed):
        await _collect(_runtime(handler), model=model)
    with pytest.raises(ModelNotAllowed):
        await _collect(FixtureRuntime(MODELS, delay_s=0), model=model)


async def test_fixture_runtime_is_labelled() -> None:
    rt = FixtureRuntime(MODELS, delay_s=0)
    chunks = await _collect(rt)
    assert rt.is_fixture
    assert isinstance(chunks[-1], Completed)
    assert chunks[-1].text.startswith(FIXTURE_PREFIX)
    assert "".join(c.text for c in chunks if isinstance(c, Delta)) == chunks[-1].text
    assert "fixture" in ((await rt.health()).detail or "")

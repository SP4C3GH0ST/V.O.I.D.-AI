"""OpenClaw gateway adapter over its OpenAI-compatible HTTP endpoint (ADR-001, Phase 0 evidence).

Session continuity uses the `user` field; the model is chosen with `x-openclaw-model`. Closing the HTTP
stream cancels the gateway run. Retries happen only before any output arrived, so text is never duplicated
or invented.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from void.domain.models import ComponentHealth
from void.pictures.wish import Wanted
from void.runtime.base import Chunk, Completed, Delta, ModelNotAllowed, RuntimeError_, RuntimeUnavailable
from void.runtime.coding import CodeContext
from void.runtime.openclaw_config import QUICK_PROVIDER

AGENT_TARGET = "openclaw/main"
RETRYABLE_STATUS = frozenset({502, 503, 504})


class OpenClawRuntime:
    name = "openclaw"
    is_fixture = False

    def __init__(
        self,
        base_url: str,
        token: str,
        allowed_models: tuple[str, ...],
        *,
        run_timeout_s: float = 600.0,
        max_retries: int = 2,
        retry_backoff_s: float = 1.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._allowed = allowed_models
        self._max_retries = max_retries
        self._backoff = retry_backoff_s
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=httpx.Timeout(connect=5.0, read=run_timeout_s, write=30.0, pool=5.0),
            transport=transport,
            trust_env=False,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def health(self) -> ComponentHealth:
        try:
            r = await self._client.post(
                "/tools/invoke", json={"tool": "session_status", "args": {}}, timeout=5.0
            )
        except httpx.HTTPError as e:
            return ComponentHealth(
                name="runtime", status="down", detail=f"gateway unreachable: {type(e).__name__}"
            )
        if r.status_code == 200:
            return ComponentHealth(name="runtime", status="ok", detail="openclaw gateway ready")
        return ComponentHealth(
            name="runtime", status="degraded", detail=f"gateway not ready (HTTP {r.status_code})"
        )

    async def stream(
        self,
        *,
        session_ref: str,
        model: str,
        text: str,
        reasoning: bool = True,
        allowed_tools: Any = None,
        extra_instruction: str | None = None,
        max_steps: int | None = None,
        owner_text: str | None = None,
        spoken: bool = False,
        research_model: str | None = None,
        code: CodeContext | None = None,
        wanted: Wanted | None = None,
    ) -> AsyncIterator[Chunk]:
        if wanted is not None:
            raise RuntimeError_("pictures and videos are made by the local assistant, not by OpenClaw")
        if allowed_tools is not None or extra_instruction is not None or max_steps is not None:
            raise RuntimeError_(
                "restricted agent runs are not supported by the OpenClaw runtime; use the local assistant"
            )
        if model not in self._allowed:
            raise ModelNotAllowed(f"model {model!r} is not allowed in local_only mode")
        body = {
            "model": AGENT_TARGET,
            "user": session_ref,
            "stream": True,
            "messages": [{"role": "user", "content": text}],
        }
        target = model if reasoning else f"{QUICK_PROVIDER}/{model.removeprefix('ollama/')}"
        headers = {"x-openclaw-model": target}
        attempt = 0
        while True:
            emitted = False
            try:
                async with self._client.stream(
                    "POST", "/v1/chat/completions", json=body, headers=headers
                ) as response:
                    if response.status_code != 200:
                        await response.aread()
                        raise _status_error(response.status_code)
                    async for chunk in _parse_sse(response):
                        emitted = emitted or isinstance(chunk, Delta)
                        yield chunk
                return
            except (
                httpx.ConnectError,
                httpx.ConnectTimeout,
                httpx.RemoteProtocolError,
                httpx.ReadError,
            ) as e:
                failure: RuntimeError_ = RuntimeUnavailable(f"gateway connection failed: {type(e).__name__}")
            except httpx.ReadTimeout:
                raise RuntimeError_("gateway stopped sending output (read timeout)") from None
            except RuntimeUnavailable as e:
                failure = e
            if emitted or attempt >= self._max_retries:
                if emitted:
                    raise RuntimeError_(f"stream interrupted after partial output: {failure}") from None
                raise failure
            attempt += 1
            await asyncio.sleep(self._backoff * attempt)


def _status_error(status: int) -> RuntimeError_:
    if status in RETRYABLE_STATUS:
        return RuntimeUnavailable(f"gateway not ready (HTTP {status})")
    if status in (401, 403):
        return RuntimeError_(f"gateway rejected VOID's credentials (HTTP {status})")
    return RuntimeError_(f"gateway returned HTTP {status}")


async def _parse_sse(response: httpx.Response) -> AsyncIterator[Chunk]:
    parts: list[str] = []
    usage: dict[str, Any] | None = None
    async for line in response.aiter_lines():
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            yield Completed("".join(parts), usage)
            return
        try:
            obj = json.loads(data)
        except json.JSONDecodeError:
            raise RuntimeError_("gateway sent malformed stream data") from None
        if isinstance(obj.get("error"), dict):
            raise RuntimeError_(f"gateway error: {str(obj['error'].get('message', 'unknown'))[:300]}")
        if obj.get("usage"):
            usage = obj["usage"]
        for choice in obj.get("choices") or []:
            content = (choice.get("delta") or {}).get("content")
            if content:
                parts.append(content)
                yield Delta(content)
    raise RuntimeUnavailable("gateway stream ended before completion")

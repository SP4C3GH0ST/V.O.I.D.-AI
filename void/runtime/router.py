"""Phase 4 provider catalog and local/cloud model router.

Enforces privacy mode (local_only blocks all cloud models with no fallback), capability requirements,
VRAM budget, and per-run cost limits.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


class RoutingError(RuntimeError):
    """Base error when no model satisfies the routing policy."""


class CloudBlockedError(RoutingError):
    """A cloud model was requested or needed while privacy_mode is local_only."""


@dataclass(frozen=True)
class ModelSpec:
    id: str
    provider: Literal["ollama", "openai", "anthropic"]
    local: bool
    vram_gb: float
    context_tokens: int
    supports_tools: bool = True
    supports_reasoning: bool = True
    cost_per_1k_in_usd: float = 0.0
    cost_per_1k_out_usd: float = 0.0


@dataclass(frozen=True)
class RouteRequest:
    preferred_model: str | None = None
    needs_tools: bool = False
    needs_reasoning: bool = False
    available_vram_gb: float = 16.0
    max_cost_usd: float = 0.0
    estimated_tokens: int = 2000


@dataclass(frozen=True)
class RouteDecision:
    model: ModelSpec
    reason: str
    estimated_cost_usd: float = 0.0


DEFAULT_CATALOG: tuple[ModelSpec, ...] = (
    ModelSpec(
        id="ollama/gemma4:12b",
        provider="ollama",
        local=True,
        vram_gb=9.0,
        context_tokens=32_768,
        supports_tools=True,
        supports_reasoning=True,
    ),
    ModelSpec(
        id="ollama/qwen3:8b",
        provider="ollama",
        local=True,
        vram_gb=5.5,
        context_tokens=16_384,
        supports_tools=True,
        supports_reasoning=True,
    ),
    ModelSpec(
        id="ollama/qwen3:14b",
        provider="ollama",
        local=True,
        vram_gb=9.5,
        context_tokens=16_384,
        supports_tools=True,
        supports_reasoning=True,
    ),
    ModelSpec(
        id="openai/gpt-4.1",
        provider="openai",
        local=False,
        vram_gb=0.0,
        context_tokens=128_000,
        supports_tools=True,
        supports_reasoning=True,
        cost_per_1k_in_usd=0.002,
        cost_per_1k_out_usd=0.008,
    ),
    ModelSpec(
        id="anthropic/claude-sonnet-4",
        provider="anthropic",
        local=False,
        vram_gb=0.0,
        context_tokens=200_000,
        supports_tools=True,
        supports_reasoning=True,
        cost_per_1k_in_usd=0.003,
        cost_per_1k_out_usd=0.015,
    ),
)


@dataclass
class ModelRouter:
    privacy_mode: Literal["local_only", "hybrid"] = "local_only"
    catalog: tuple[ModelSpec, ...] = DEFAULT_CATALOG
    usage_by_model: dict[str, int] = field(default_factory=dict)

    def estimate_cost(self, spec: ModelSpec, tokens: int) -> float:
        if spec.local:
            return 0.0
        half = tokens / 2000.0
        return round(half * spec.cost_per_1k_in_usd + half * spec.cost_per_1k_out_usd, 6)

    def record_usage(self, model_id: str, total_tokens: int) -> None:
        self.usage_by_model[model_id] = self.usage_by_model.get(model_id, 0) + max(0, total_tokens)

    def list_models(self) -> list[dict[str, object]]:
        out: list[dict[str, object]] = []
        for m in self.catalog:
            blocked = self.privacy_mode == "local_only" and not m.local
            out.append(
                {
                    "id": m.id,
                    "provider": m.provider,
                    "local": m.local,
                    "vram_gb": m.vram_gb,
                    "context_tokens": m.context_tokens,
                    "supports_tools": m.supports_tools,
                    "supports_reasoning": m.supports_reasoning,
                    "allowed": not blocked,
                    "blocked_reason": "blocked in local_only mode" if blocked else None,
                    "tokens_used": self.usage_by_model.get(m.id, 0),
                }
            )
        return out

    def route(self, req: RouteRequest) -> RouteDecision:
        if req.preferred_model:
            spec = next((m for m in self.catalog if m.id == req.preferred_model), None)
            if spec is None and req.preferred_model.startswith("ollama/"):
                # Any open model the owner fetched. How well it fits the graphics card is `void.models`' business.
                spec = ModelSpec(req.preferred_model, "ollama", True, vram_gb=0.0, context_tokens=12_288)
            if spec is None:
                raise RoutingError(f"model {req.preferred_model!r} is not in the catalog")
            if self.privacy_mode == "local_only" and not spec.local:
                raise CloudBlockedError(f"cloud model {spec.id!r} is blocked in local_only mode")
            cost = self.estimate_cost(spec, req.estimated_tokens)
            if not spec.local and cost > req.max_cost_usd:
                raise RoutingError(f"estimated cost ${cost:.4f} exceeds limit ${req.max_cost_usd:.4f}")
            if spec.local and spec.vram_gb > req.available_vram_gb:
                raise RoutingError(
                    f"model {spec.id!r} needs {spec.vram_gb} GB VRAM, only {req.available_vram_gb} GB free"
                )
            return RouteDecision(model=spec, reason="preferred model allowed", estimated_cost_usd=cost)

        candidates = [
            m
            for m in self.catalog
            if (m.local or self.privacy_mode != "local_only")
            and (not req.needs_tools or m.supports_tools)
            and (not req.needs_reasoning or m.supports_reasoning)
            and (not m.local or m.vram_gb <= req.available_vram_gb)
            and (m.local or self.estimate_cost(m, req.estimated_tokens) <= req.max_cost_usd)
        ]
        if not candidates:
            if self.privacy_mode == "local_only":
                raise CloudBlockedError(
                    "no local model fits the request, and cloud fallback is blocked in local_only mode"
                )
            raise RoutingError("no model satisfies the request constraints")
        # Prefer local models first, then higher capability (more VRAM/context).
        candidates.sort(key=lambda m: (not m.local, -m.vram_gb, m.id))
        chosen = candidates[0]
        return RouteDecision(
            model=chosen,
            reason="best local match" if chosen.local else "cloud match within cost limit",
            estimated_cost_usd=self.estimate_cost(chosen, req.estimated_tokens),
        )

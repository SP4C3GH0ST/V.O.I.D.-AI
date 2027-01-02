"""What Ollama tells about a model: what it can do, how large it is, and what its maker set for it.

Nothing here knows a model by name, so an old, a small and a huge one are all read the same way.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from void.models.pc import DESKTOP_GB, GB, Pc

Fit = str
"""`card`: whole on the graphics card. `shared`: partly in the PC's memory, slower. `no`: more than this PC has."""

SCRATCH_GB = 0.7
"""What the runner needs beside the weights and the conversation."""
BRIM_GB = 1.5
"""What stays free on the graphics card beside a model that is too large for it: for whatever is opened meanwhile, and
because layers are not all of one size."""


@dataclass(frozen=True)
class Facts:
    name: str
    size: int = 0
    """The file, in bytes: close to what the weights take in memory."""
    resting: int = 0
    """The part of it that stays on the drive while the model works."""
    beside: int = 0
    """The part of it that stays in the PC's memory, even when all the rest is on the graphics card."""
    family: str = ""
    parameters: float = 0.0
    """In billions."""
    quantisation: str = ""
    abilities: frozenset[str] = frozenset()
    """As Ollama says it: completion, tools, vision, thinking, embedding, ..."""
    known: bool = False
    """False when Ollama gave no abilities, as an old version does. Then nothing is ruled out."""
    context: int = 0
    """The longest conversation the model was made for, in tokens. 0 when it is not said."""
    sparse: bool = False
    """A mixture of experts: only a small part works on each word, so it stays quick partly in the PC's memory."""
    per_token: int = 0
    """What each token of the conversation costs in memory, in bytes."""
    fixed: int = 0
    """What a conversation costs however long it is, for layers that look back only a little."""
    layers: int = 0
    """How many layers it has. 0 when it is not said."""
    settings: Mapping[str, str] = field(default_factory=dict)
    """The maker's own settings, which Ollama uses unless it is told otherwise."""
    advised: Mapping[str, float] = field(default_factory=dict)
    """More of the maker's settings, written in the file of the model. Ollama does not look there."""
    licence: str = ""

    @property
    def tools(self) -> bool:
        return not self.known or "tools" in self.abilities

    @property
    def vision(self) -> bool:
        return "vision" in self.abilities

    @property
    def thinking(self) -> bool:
        return not self.known or "thinking" in self.abilities

    @property
    def talks(self) -> bool:
        """It answers in words. An embedding model does not."""
        return not self.known or "completion" in self.abilities

    def needs_gb(self, window: int) -> float:
        return (self.size - self.resting + self.fixed + self.per_token * window) / GB + SCRATCH_GB

    def card_needs_gb(self, window: int) -> float:
        """What the graphics card has to hold for the model to run at its full speed."""
        return self.needs_gb(window) - self.beside / GB

    def layers_on_card(self, pc: Pc, window: int) -> int:
        """How many layers go on the graphics card of a model that is too large for it. -1: Ollama decides.

        A driver tells Ollama how much a program may take, not how much is free. Ollama then fills the card over the
        brim, Windows moves pieces to and fro, and the model gets ten times slower.
        """
        if not self.layers or pc.cards > 1 or pc.card_gb <= 0 or self.fits(pc, window) == "card":
            return -1
        weights = (self.size - self.resting - self.beside) / GB
        room = pc.card_gb - DESKTOP_GB - BRIM_GB - (self.card_needs_gb(window) - weights)
        return max(0, min(self.layers, int(self.layers * room / weights))) if weights > 0 else -1

    def heavy(self, pc: Pc, window: int) -> bool:
        """It is shared, and takes more than half of the PC's memory. Then it must not be held there twice."""
        return self.fits(pc, window) != "card" and self.needs_gb(window) > pc.memory_gb / 2

    def fits(self, pc: Pc, window: int) -> Fit:
        card = max(0.0, pc.card_gb - DESKTOP_GB)
        if self.card_needs_gb(window) <= card:
            return "card"
        # Windows and V.O.I.D. itself need their part of the PC's memory.
        return "shared" if self.needs_gb(window) <= card + max(0.0, pc.memory_gb - 8.0) * 0.8 else "no"


_LICENCES = (
    (r"apache license|^\s*apache-2\.0\s*$", "Apache 2.0"),
    (r"^\s*mit(?: license|\s*$)|permission is hereby granted, free of charge", "MIT"),
    (r"llama ([\d.]+)[^\n]{0,40}community license", "Llama {0} Community License"),
    (r"gemma terms of use", "Gemma Terms of Use"),
    (r"openmdw", "OpenMDW"),
)


def licence_name(text: str) -> str:
    """A short name for a licence text, or its first line."""
    head = text[:4_000]
    for pattern, name in _LICENCES:
        if found := re.search(pattern, head, re.IGNORECASE | re.MULTILINE):
            return name.format(*found.groups())
    first = next((line.strip(" #*=-") for line in head.splitlines() if line.strip(" #*=-")), "")
    return first[:80]


def _number(value: object) -> int:
    return int(value) if isinstance(value, int | float) and not isinstance(value, bool) else 0


def _settings(text: object) -> dict[str, str]:
    """`temperature   0.6` in lines, as Ollama prints it."""
    found: dict[str, str] = {}
    for line in str(text or "").splitlines():
        key, _, value = line.strip().partition(" ")
        if key and value.strip():
            found[key] = value.strip().strip('"')
    return found


_IN_THE_FILE = {
    "temp": "temperature", "top_k": "top_k", "top_p": "top_p", "min_p": "min_p",
    "penalty_repeat": "repeat_penalty", "penalty_last_n": "repeat_last_n",
}  # fmt: skip


def _advised(info: Mapping[str, Any], settings: Mapping[str, str]) -> dict[str, float]:
    found = {ours: info.get(f"general.sampling.{theirs}") for theirs, ours in _IN_THE_FILE.items()}
    return {
        k: v
        for k, v in found.items()
        if isinstance(v, int | float) and not isinstance(v, bool) and k not in settings
    }


def _conversation(info: Mapping[str, Any], arch: str) -> tuple[int, int]:
    """Bytes per token of conversation, and bytes that come once. (0, 0) when the file does not say enough."""

    def told(name: str) -> Any:
        return info.get(f"{arch}.{name}")

    layers, heads = _number(told("block_count")), told("attention.head_count")
    keys = told("attention.head_count_kv")
    if keys is None:
        keys = heads
    if not layers or keys is None:
        return 0, 0
    first = _number(heads[0] if isinstance(heads, list) and heads else heads)
    width = _number(told("embedding_length")) // first if first else 0
    long = _number(told("attention.key_length") or width) + _number(told("attention.value_length") or width)
    short = _number(told("attention.key_length_swa")) + _number(told("attention.value_length_swa")) or long
    each = keys if isinstance(keys, list) else [keys] * layers
    near, back = told("attention.sliding_window_pattern"), _number(told("attention.sliding_window"))
    nearby = near if isinstance(near, list) and back else []
    per_token = fixed = 0
    for layer, count in enumerate(each[:layers]):
        # Two bytes for each number that is kept.
        if layer < len(nearby) and nearby[layer]:
            fixed += 2 * _number(count) * short * back
        else:
            per_token += 2 * _number(count) * long
    return per_token, fixed


def read_facts(name: str, shown: Mapping[str, Any], size: int = 0) -> Facts:
    """From Ollama's answer to `/api/show`. What is missing there stays at its harmless default."""
    details = shown.get("details") or {}
    info = shown.get("model_info") or {}
    arch = str(info.get("general.architecture") or details.get("family") or "")
    abilities = frozenset(str(a) for a in shown.get("capabilities") or ())
    count = _number(info.get("general.parameter_count")) / 1e9
    if not count and (said := re.match(r"([\d.]+)\s*([BM])", str(details.get("parameter_size") or ""))):
        count = float(said[1]) / (1 if said[2] == "B" else 1000)
    per_token, fixed = _conversation(info, arch)
    settings = _settings(shown.get("parameters"))
    return Facts(
        name=name,
        size=size,
        family=str(details.get("family") or arch),
        parameters=round(count, 2),
        quantisation=str(details.get("quantization_level") or ""),
        abilities=abilities,
        known=bool(abilities),
        context=_number(info.get(f"{arch}.context_length")),
        sparse=_number(info.get(f"{arch}.expert_count")) > 1,
        per_token=per_token,
        fixed=fixed,
        layers=_number(info.get(f"{arch}.block_count")),
        settings=settings,
        advised=_advised(info, settings),
        licence=licence_name(str(shown.get("license") or info.get("general.license") or "")),
    )

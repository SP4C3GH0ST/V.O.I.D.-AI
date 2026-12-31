"""How a model runs best on this PC. Works for any model Ollama can load, from what the model itself says.

The maker's own settings are kept wherever V.O.I.D. has no measured reason for others.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from void.models.facts import Facts
from void.models.pc import DESKTOP_GB, Pc

WINDOW = 12_288
"""Tokens of one conversation: a researched answer with its sources fits, and the model stays on a 16 GB card."""
SMALLEST = 2_048
LISTENING_GB = 1.7
"""What speech recognition keeps of the graphics card while it waits."""
WARMTH = 0.7
MEASURED = frozenset({"gemma4:12b", "qwen3:8b", "qwen3:14b", "gpt-oss:20b"})
"""V.O.I.D.'s tone was tuned with these at WARMTH. Every other model talks at the warmth its maker chose."""


@dataclass(frozen=True)
class Tune:
    window: int = WINDOW
    options: Mapping[str, Any] = field(default_factory=lambda: {"temperature": WARMTH})
    tools: bool = True
    thinking: bool = True
    reach: int = 0
    """The longest conversation the model was made for. 0 when it is not known."""
    large: bool = False
    """It needs the graphics card for itself: speech recognition makes room while it works."""

    def for_ollama(self, asked: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """The options of one request. What the request itself asks for wins, but not beyond the model's reach."""
        options = {"num_ctx": self.window} | dict(self.options) | dict(asked or {})
        if self.reach:
            options["num_ctx"] = min(int(options["num_ctx"]), max(SMALLEST, self.reach))
        return options


def tune(facts: Facts | None, pc: Pc, window: int = WINDOW) -> Tune:
    """`facts` is None for a model Ollama says nothing about: then the settings V.O.I.D. always used."""
    if facts is None:
        return Tune(window=window)
    if facts.context:
        window = max(SMALLEST, min(window, facts.context))
    options: dict[str, Any] = {}
    if facts.name in MEASURED or "temperature" not in facts.settings:
        options["temperature"] = WARMTH
    fit = facts.fits(pc, window)
    if fit != "card" and "draft_num_predict" in facts.settings:
        # Guessing words ahead needs room on the card, and without room it costs more than it saves.
        options["draft_num_predict"] = 0
    crowded = pc.card_gb > 0 and facts.needs_gb(window) + LISTENING_GB > pc.card_gb - DESKTOP_GB
    return Tune(window, options, facts.tools, facts.thinking, facts.context, crowded)

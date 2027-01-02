"""How a model runs best on this PC. Works for any model Ollama can load, from what the model itself says.

The maker's own settings are kept wherever V.O.I.D. has no measured reason for others.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from void.models.facts import Facts
from void.models.learned import Measured, signature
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


def tune(facts: Facts | None, pc: Pc, window: int = WINDOW, measured: Measured | None = None) -> Tune:
    """`facts` is None for a model Ollama says nothing about: then the settings V.O.I.D. always used.

    `measured` is what "Optimise" found out about it. It counts only for this PC and this very file.
    """
    if facts is None:
        return Tune(window=window)
    if measured is not None and measured.for_pc != signature(facts, pc):
        measured = None
    if measured is not None and measured.window:
        window = min(window, measured.window)
    if facts.context:
        window = max(SMALLEST, min(window, facts.context))
    options: dict[str, Any] = dict(facts.advised)
    if facts.name in MEASURED or "temperature" not in {**facts.settings, **facts.advised}:
        options["temperature"] = WARMTH
    fit = facts.fits(pc, window)
    if fit != "card" and "draft_num_predict" in facts.settings:
        # Guessing words ahead needs room on the card, and without room it costs more than it saves.
        options["draft_num_predict"] = 0
    if (layers := facts.layers_on_card(pc, window)) >= 0:
        options["num_gpu"] = layers
    if fit != "card" and pc.fast:
        # All cores wait for the slowest one: the small ones hold the others up.
        options["num_thread"] = pc.fast
    if facts.resting or facts.heavy(pc, window):
        # Only then the table stays on the drive, and the rest is used where Windows keeps the file anyway. Ollama would
        # otherwise make a copy of its own on Windows, and with that the PC runs out of memory.
        options["use_mmap"] = True
    if measured is not None:
        options |= measured.options
    crowded = pc.card_gb > 0 and facts.card_needs_gb(window) + LISTENING_GB > pc.card_gb - DESKTOP_GB
    return Tune(window, options, facts.tools, facts.thinking, facts.context, crowded)

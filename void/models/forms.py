"""An answer in a fixed form, from models that need to be told about the form in words.

Ollama holds a model to a form while it writes. Some models are kept from it: their first words are taken for thoughts,
although they have none, and the form never begins. They keep to it once it is also described in the question.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from void.models.facts import Facts

IN_WORDS = "\n\nAnswer with one JSON object and nothing else, without a code fence. It must follow this JSON schema:\n"


def may_miss(facts: Facts | None) -> bool:
    """True when thoughts in place of the form would be a mistake: the model is known not to have any."""
    return facts is not None and facts.known and not facts.thinking


def spelled_out(messages: Sequence[Mapping[str, Any]], form: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The same conversation, with the form described at the end of the last question."""
    told = [dict(m) for m in messages]
    words = IN_WORDS + json.dumps(form, ensure_ascii=False)
    for message in reversed(told):
        if message.get("role") == "user":
            message["content"] = f"{message.get('content') or ''}{words}"
            return told
    return [*told, {"role": "user", "content": words.strip()}]

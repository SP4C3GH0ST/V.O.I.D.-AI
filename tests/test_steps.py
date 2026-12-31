"""What a step shows in chat, and what is kept of it for the next time."""

from __future__ import annotations

import pytest

from void.runtime import steps
from void.runtime.base import Completed, Delta, Stage, Thinking, ToolFinished, ToolStarted
from void.runtime.fixture import FixtureRuntime
from void.runtime.toolbox import ToolResult

KEY = "sk-proj-" + "a1B2" * 12


@pytest.mark.parametrize(
    ("tool", "args", "shown"),
    [
        ("web_search", {"query": "tide  tables"}, "tide tables"),
        ("read_page", {"url": "https://www.example.com/a/b?token=1"}, "example.com/a/b"),
        ("run_python", {"code": "print(1)", "name": "x"}, "print(1)"),
        ("set_volume", {"level": 40, "mute": True}, "40"),
        ("remember", {"content": KEY}, ""),
        ("screen_see", {}, ""),
    ],
)
def test_the_target_is_short_plain_and_never_a_secret(tool: str, args: dict[str, object], shown: str) -> None:
    assert steps.target(tool, args) == shown


def test_long_targets_and_results_are_cut() -> None:
    assert len(steps.target("web_search", {"query": "word " * 100})) <= steps.TARGET_CHARS
    assert steps.output("run_python", "x" * 9_000).endswith("\n\u2026")


def test_only_results_the_owner_may_read_are_shown() -> None:
    assert steps.output("run_python", "[VOID: say this briefly]\n42") == "42"
    assert steps.output("run_python", f"key {KEY}") == ""
    for private in ("recall_memory", "check_notifications", "screen_read"):
        assert steps.output(private, "something private") == ""


def test_the_picture_for_the_model_is_not_kept() -> None:
    done = steps.finished(
        "c1", "screen_see", ToolResult("Looked", True, "", {"image_b64": "AAAA", "app": "Paint"})
    )
    assert done.detail == {"app": "Paint"} and (done.call_id, done.tool, done.verified) == (
        "c1",
        "screen_see",
        True,
    )


def test_only_steps_worth_repeating_are_kept_for_the_next_time() -> None:
    assert steps.worked("app_search", {"query": "adobe"}, "5 results") == "app_search 'adobe': 5 results"
    assert steps.worked("screen_see", {}, "Looked") == ""
    assert steps.worked("screen_click_at", {"x": 5}, "Clicked the control at 5, 9") == ""


async def test_the_test_reply_shows_every_kind_of_step() -> None:
    chunks = [
        c
        async for c in FixtureRuntime(("ollama/gemma4:12b",), delay_s=0).stream(
            session_ref="s1", model="ollama/gemma4:12b", text="show the steps"
        )
    ]
    kinds = {type(c) for c in chunks}
    assert {Stage, Thinking, ToolStarted, ToolFinished, Delta, Completed} <= kinds
    ids = [c.call_id for c in chunks if isinstance(c, ToolStarted)]
    assert ids == [c.call_id for c in chunks if isinstance(c, ToolFinished)] and len(ids) == 3
    assert {c.verified for c in chunks if isinstance(c, ToolFinished)} == {True, False}
    last = chunks[-1]
    assert isinstance(last, Completed) and len(last.extra["options"]) == 2

"""Setting up a task by answering one question at a time, in chat or by voice."""

from __future__ import annotations

from typing import Any

import pytest

from void.projects import interview
from void.projects.interview import Turn, answer, parse_days, parse_time, parse_topic, start, wants_task


def talk(*said: str, address: str = "sir") -> Turn:
    turn = start(said[0], address)
    assert turn is not None
    for line in said[1:]:
        assert turn.state is not None, f"the interview was over before {line!r}"
        turn = answer(turn.state, line, address)
    return turn


def draft(turn: Turn) -> dict[str, Any]:
    assert turn.create is not None
    return turn.create.as_dict()


@pytest.mark.parametrize(
    "text",
    [
        "schedule a task",
        "Schedule a task.",
        "Hey VOID, can you schedule a task for me?",
        "I want to schedule a task",
        "create a new task about solar policy",
        "please make a weekly task on Formula 1",
        "set up another task",
        "let's create a task",
        "I need a new task",
        "Create a cited report project on battery prices",
        "start a new task",
        "make a task about Python",
    ],
)
def test_a_request_for_a_task_starts_the_questions(text: str) -> None:
    assert wants_task(text)


@pytest.mark.parametrize(
    "text",
    [
        "what tasks do I have?",
        "how do I create a task in C#",
        "run the solar policy task",
        "start the solar policy task",
        "create a spreadsheet of my tasks",
        "write a python function to schedule a task",
        "create a task list",
        "open task manager",
        "is the task done?",
        "propose agents and create a project",
        "the task you made yesterday was good",
        "remind me what a task is",
        "schedule",
    ],
)
def test_talking_about_tasks_does_not(text: str) -> None:
    assert not wants_task(text)


def test_every_question_is_asked_in_order() -> None:
    turn = start("schedule a task", "sir")
    assert turn is not None
    assert "topic" in turn.say and "sir" in turn.say
    seen = []
    for line in ("solar policy", "skip", "skip", "online", "medium", "no", "the usual"):
        assert turn.state is not None
        seen.append(turn.state["step"])
        turn = answer(turn.state, line, "sir")
    assert seen == ["topic", "name", "guidelines", "online", "depth", "schedule", "saves"]
    assert turn.state is not None and turn.state["step"] == "confirm"
    assert "solar policy" in turn.say and "Medium" in turn.say


def test_the_name_is_optional_and_the_question_says_so() -> None:
    turn = talk("schedule a task", "solar policy")
    assert "optional" in turn.say and "unnamed" in turn.say
    assert draft(talk("schedule a task", "solar policy", "leave it unnamed", "skip", "online", "brief", "no",
                      "usual", "run it"))["name"] == ""  # fmt: skip
    assert draft(talk("schedule a task", "solar policy", "call it Sun Watch", "skip", "online", "brief", "no",
                      "usual", "run it"))["name"] == "Sun Watch"  # fmt: skip


def test_a_weekly_task_with_spoken_days_and_time() -> None:
    done = talk(
        "schedule a task", "it should be about Formula 1 news", "no name", "skip", "online research", "deep",
        "Monday and Thursday at half past nine", "word and slides", "activate it",
    )  # fmt: skip
    made = draft(done)
    assert made["topic"] == "Formula 1 news"
    assert made["days"] == [0, 3]
    assert (made["hour"], made["minute"]) == (9, 30)
    assert made["depth"] == "deep"
    assert made["saves"] == ["docx", "ppt"]
    assert done.run is False


def test_days_without_a_time_are_followed_by_the_time() -> None:
    turn = talk("schedule a task", "solar", "skip", "skip", "online", "brief", "every weekday")
    assert turn.state is not None and turn.state["step"] == "time"
    turn = answer(turn.state, "nine", "sir")
    assert turn.state is not None
    assert turn.state["draft"]["hour"] == 9 and turn.state["draft"]["days"] == [0, 1, 2, 3, 4]


def test_a_time_without_days_asks_for_the_days() -> None:
    turn = talk("schedule a task", "solar", "skip", "skip", "online", "brief", "at 7 pm")
    assert turn.state is not None and turn.state["step"] == "schedule"
    turn = answer(turn.state, "sundays", "sir")
    assert turn.state is not None
    assert turn.state["draft"]["days"] == [6] and turn.state["draft"]["hour"] == 19


def test_what_was_already_said_is_not_asked_again() -> None:
    turn = start("schedule a deep online task about electric cars every Monday at 8 am", "sir")
    assert turn is not None and turn.state is not None
    made = turn.state["draft"]
    assert made["topic"] == "electric cars"
    assert made["depth"] == "deep" and made["online"] is True
    assert made["days"] == [0] and made["hour"] == 8
    assert turn.state["step"] == "name"
    for line in ("skip", "skip"):
        assert turn.state is not None
        turn = answer(turn.state, line, "sir")
    assert turn.state is not None and turn.state["step"] == "saves"


def test_one_answer_can_settle_several_questions() -> None:
    turn = talk("schedule a task", "solar", "skip", "skip", "online, medium, every day at 6 in the evening")
    assert turn.state is not None and turn.state["step"] == "saves"
    assert turn.state["draft"]["hour"] == 18


def test_a_topic_is_never_mistaken_for_an_answer_to_something_else() -> None:
    turn = talk("schedule a task", "the best web search engines")
    assert turn.state is not None
    assert turn.state["draft"] == {"topic": "the best web search engines"}


@pytest.mark.parametrize("line", ["cancel", "never mind", "stop", "that will be all", "forget it, sir"])
def test_the_owner_can_drop_it_at_any_question(line: str) -> None:
    for before in ([], ["solar"], ["solar", "skip", "skip"], ["solar", "skip", "skip", "online", "brief"]):
        turn = talk("schedule a task", *before, line)
        assert turn.state is None and turn.create is None
        assert "No task was made" in turn.say


def test_back_returns_to_the_question_before() -> None:
    turn = talk("schedule a task", "solar", "skip", "skip", "online", "brief", "go back")
    assert turn.state is not None and turn.state["step"] == "depth"


def test_thesis_needs_online_research() -> None:
    turn = talk("schedule a task", "solar", "skip", "skip", "offline")
    assert "Thesis" not in turn.options
    turn = answer(turn.state or {}, "thesis", "sir")
    assert turn.state is not None and turn.state["step"] == "depth"
    assert "needs online" in turn.say


def test_every_format_is_offered_and_several_can_be_named_at_once() -> None:
    turn = talk("schedule a task", "solar", "skip", "skip", "online", "brief", "no")
    assert turn.options == ("Artifact", "Word", "PDF", "PowerPoint", "Excel", "Text file", "All of them")
    some = answer(turn.state or {}, "word and powerpoint and pdf", "sir")
    assert some.state is not None and some.state["draft"]["saves"] == ["docx", "pdf", "ppt"]
    usual = answer(turn.state or {}, "the usual", "sir")
    assert usual.state is not None and usual.state["draft"]["saves"] == ["artifact"]


def test_yes_runs_a_task_that_has_no_schedule_and_only_activates_one_that_has() -> None:
    assert (
        talk("schedule a task", "solar", "skip", "skip", "online", "brief", "no", "usual", "yes").run is True
    )
    timed = talk("schedule a task", "solar", "skip", "skip", "online", "brief", "daily at 9", "usual", "yes")
    assert timed.create is not None and timed.run is False
    both = talk("schedule a task", "solar", "skip", "skip", "online", "brief", "daily at 9", "usual",
                "activate and run")  # fmt: skip
    assert both.run is True


def test_an_answer_can_be_changed_at_the_end() -> None:
    ready = talk("schedule a task", "solar", "skip", "skip", "online", "brief", "no", "usual")
    asked = answer(ready.state or {}, "change the depth", "sir")
    assert asked.state is not None and asked.state["step"] == "depth"
    direct = answer(ready.state or {}, "make it deep instead", "sir")
    assert direct.state is not None and direct.state["draft"]["depth"] == "deep"


def test_an_unclear_answer_is_asked_again_and_never_traps_the_owner() -> None:
    turn = talk("schedule a task", "solar", "skip", "skip")
    first = answer(turn.state or {}, "purple", "sir")
    assert first.state is not None and first.state["step"] == "online" and "did not catch" in first.say
    second = answer(first.state, "what is the weather like", "sir")
    assert second.state is not None and "cancel" in second.say
    assert answer(second.state, "open the calculator", "sir").leave is True


def test_secrets_are_not_kept() -> None:
    turn = talk("schedule a task", "solar", "skip", "use password=hunter2secret for the site")
    assert turn.state is not None and "guidelines" not in turn.state["draft"]


def test_no_address_reads_naturally() -> None:
    turn = start("schedule a task", "")
    assert turn is not None
    assert "sir" not in turn.say and ", ?" not in turn.say and " ." not in turn.say


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("every day", [0, 1, 2, 3, 4, 5, 6]),
        ("Monday to Friday", [0, 1, 2, 3, 4]),
        ("weekends", [5, 6]),
        ("tue and thu", [1, 3]),
        ("friday to monday", [0, 4, 5, 6]),
        ("whenever", None),
        ("I sat down in the sun", [5, 6]),
    ],
)
def test_days(text: str, expected: list[int] | None) -> None:
    assert parse_days(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("at 9", (9, 0)),
        ("9:45", (9, 45)),
        ("9.30 pm", (21, 30)),
        ("at nine thirty", (9, 30)),
        ("quarter to six in the evening", (17, 45)),
        ("at eight in the morning", (8, 0)),
        ("noon", (12, 0)),
        ("midnight", (0, 0)),
        ("12 am", (0, 0)),
        ("12 p.m.", (12, 0)),
        ("18:05", (18, 5)),
        ("seven o'clock", (7, 0)),
    ],
)
def test_times(text: str, expected: tuple[int, int]) -> None:
    assert parse_time(text, alone=True) == expected


def test_a_number_that_is_not_a_time_is_ignored() -> None:
    assert parse_time("the top 10 cars of 2026") is None
    assert parse_time("write 500 words") is None


@pytest.mark.parametrize(
    ("said", "topic"),
    [
        ("Solar policy.", "Solar policy"),
        ("The topic should be solar policy, please", "solar policy"),
        ("it's about the history of tea", "the history of tea"),
        ("let's do electric cars", "electric cars"),
        ("on-device AI", "on-device AI"),
        ("research into sleep", "sleep"),
    ],
)
def test_topics(said: str, topic: str) -> None:
    assert parse_topic(said) == topic


def test_a_long_brief_keeps_every_word() -> None:
    brief = "compare every electric car sold in India by price, range, charging speed and service cost, " * 3
    turn = talk("schedule a task", brief)
    assert turn.state is not None
    assert len(turn.state["draft"]["topic"]) <= interview.TOPIC_CHARS
    assert "service cost" in turn.state["draft"]["guidelines"]

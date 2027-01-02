"""Sums are worked out by V.O.I.D. and not guessed by the model."""

from __future__ import annotations

import json

import pytest

from void.runtime import reckon, research


@pytest.mark.parametrize(
    ("text", "result"),
    [
        ("What is 17 percent of 2,340?", "17% of 2,340 = 397.8"),
        ("what's 12.5% of $80", "12.5% of 80 = 10"),
        ("2340 minus 15 %", "2340 - 15% = 1,989"),
        ("100 plus 19 percent", "100 + 19% = 119"),
        ("How much is 1234 * 56?", "1234 * 56 = 69,104"),
        ("12 x 12", "12 * 12 = 144"),
        ("what is 7 times 8 plus 2", "7 * 8 + 2 = 58"),
        ("(3 + 4) * 2", "(3 + 4) * 2 = 14"),
        ("0.1 + 0.2", "0.1 + 0.2 = 0.3"),
        ("10 / 4 please", "10 / 4 = 2.5"),
        ("2 ^ 10 + 0", "2 ^ 10 + 0 = 1,024"),
    ],
)
def test_it_is_exact(text: str, result: str) -> None:
    assert reckon.sums(text) == [result]
    assert result in reckon.note(text)


@pytest.mark.parametrize(
    "text",
    [
        "My meeting starts at 14:30 and takes 95 minutes.",
        "What happened on 2024-12-25?",
        "call 555-1234",
        "open 24/7",
        "version 3.5.2",
        "Hello, how are you?",
        "see https://example.org/2024/12/25",
        "5 / 0",
        "9 ** 9 ** 9 ** 9",
        "chapters 3 and 4",
    ],
)
def test_what_is_no_sum_is_left_alone(text: str) -> None:
    assert reckon.sums(text) == [] and reckon.note(text) == ""


@pytest.mark.parametrize(
    "text",
    [
        "Now translate that into German.",
        "translate this: good morning",
        "Shorter.",
        "in French please",
        "make it simpler",
        "Summarise your last answer",
        "rewrite this text in plain words",
        "a bit longer",
    ],
)
def test_words_in_the_chat_need_no_search(text: str) -> None:
    assert research.on_hand(text)


@pytest.mark.parametrize(
    "text",
    [
        "Summarise this week's news",
        "what is the weather in Berlin",
        "Translate this page https://example.org",
        "who won in 2025",
        "make a report on tea",
        "write this up with the latest figures from the web",
        "make it a spreadsheet of today's news",
    ],
)
def test_what_needs_a_look_is_still_looked_up(text: str) -> None:
    assert not research.on_hand(text)


@pytest.mark.parametrize(
    "text",
    [
        "The north gate counted 4,120 people, the river gate 2,880. How many came through both gates together?",
        "I earn 5000 and spend 1,250 on rent and 430 on food. How much is left?",
        "Dinner was 96 euros and we are 4. What does it cost per person?",
        "Anna is 41 and Ben is 17. What is the difference?",
    ],
)
def test_questions_that_have_to_be_calculated(text: str) -> None:
    assert reckon.to_work_out(text)


@pytest.mark.parametrize(
    "text",
    [
        "What is 17 percent of 2,340?",
        "Who won the cup in 1998 and in 2014?",
        "Let us work together on this",
        "My meeting starts at 14:30 and takes 95 minutes. When does it end?",
    ],
)
def test_questions_that_need_no_calculation_of_their_own(text: str) -> None:
    assert not reckon.to_work_out(text)


def test_only_a_calculation_with_the_numbers_of_the_text_counts() -> None:
    text = "The north gate counted 4,120 people and the river gate 2,880, a quarter of them pupils. How many together?"

    def told(*calculations: str) -> str:
        return reckon.worked_out(json.dumps({"calculations": calculations}), text)

    assert "4,120 + 2,880 = 7,000" in told("4120 + 2880") and "digits, as 7,000" in told(
        "4,120+2,880 = 6,990"
    )
    assert "(4,120 + 2,880) / 4 = 1,750" in told("(4120 + 2880) \u00f7 4")
    for wrong in (
        "",
        "7000",
        "4120 + 2990",
        "4120 / 0",
        "4120 +",
        "add them",
        "__import__('os')",
        "4120 ** 9 ** 9",
    ):
        assert told(wrong) == "", wrong
    assert reckon.worked_out("no form", text) == "" == told()
    both = told("4120 - 2880", "1240 / 4")
    assert "4,120 - 2,880 = 1,240; 1,240 / 4 = 310" in both and "as 1,240 and 310" in both
    assert told("4120 + 2880", "7000 * 13.5") == "", "one that is made up spoils the rest"

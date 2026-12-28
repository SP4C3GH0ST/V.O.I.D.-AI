"""Whisper slip repair for greetings and short voice commands."""

from void.runtime.file_intent import correct_asr
from void.voice.repair import repair_transcript, snap_phrase


def test_ill_see_you_becomes_how_are_you() -> None:
    assert correct_asr("I'll see you.") == "How are you?"
    assert correct_asr("I see you") == "How are you?"
    assert correct_asr("Hi, I'll see you.") == "Hi. How are you?"


def test_repeated_open_chrome_is_dropped() -> None:
    assert repair_transcript("Open Chrome " * 12) == ""
    assert repair_transcript("You can see it " * 20) == ""


def test_how_are_you_stays() -> None:
    assert "how are you" in correct_asr("How are you?").casefold()


def test_echo_said_is_stripped() -> None:
    said = "You appear to be in a state of composed focus, sir."
    assert repair_transcript(said, said=said) == ""
    # Owner barge-in after a reply must survive echo stripping.
    kept = repair_transcript("How are you?", said=said)
    assert "how are you" in kept.casefold()
    after = repair_transcript(f"{said} How are you?", said=said)
    assert "how are you" in after.casefold()


def test_thank_you_echo_after_welcome_is_dropped() -> None:
    said = "You are most welcome, sir. It is a pleasure to be of service this morning."
    assert repair_transcript("Thank you.", said=said) == ""
    assert repair_transcript("Thanks", said=said) == ""
    # Real owner thank-you after a short factual reply still lands.
    assert "thank" in repair_transcript("Thank you.", said="The race is on Sunday.").casefold()


def test_mangled_content_echo_is_dropped() -> None:
    said = (
        "I have opened Microsoft Word and composed a brief treatise on the evolution of "
        "personal computing for you, sir."
    )
    assert repair_transcript("Microcomputing.", said=said) == ""
    assert repair_transcript("personal computing", said=said) == ""


def test_agentec_becomes_agentic() -> None:
    out = correct_asr("Do Agentec AI research on F1 and MotoGP")
    assert "agentic" in out.casefold()
    assert "motogp" in out.casefold().replace(" ", "")


def test_folder_phrase() -> None:
    out = correct_asr("Show it in the folder. Thank you.")
    assert "folder" in out.casefold()


def test_snap_how_are_you() -> None:
    assert snap_phrase("how are you") == "How are you?"


def test_at_least_not_students() -> None:
    out = correct_asr("Like. 10 events. I think. students.")
    assert "at least" in out.casefold()
    assert "student" not in out.casefold()


def test_staccato_news_request() -> None:
    out = correct_asr("Can you tell me. All the. Significant news. That has happened today.")
    assert "significant news" in out.casefold()
    assert out.count(".") <= 2

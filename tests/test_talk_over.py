"""Talking over V.O.I.D.: it notices a second voice, falls silent, and knows an order from an echo."""

from typing import Any

import numpy as np
import pytest

from void.voice.barge import (
    Doubt,
    Ordered,
    agree,
    from_order,
    interruption,
    made_up,
    meant_for_void,
    mostly_new,
    order_given,
    someone_else,
)
from void.voice.clearer import Clearer, RoomFilter
from void.voice.echo import BLOCK, RATE, EchoPath
from void.voice.tts import Speaker, word_start


def _voice(seconds: float, seed: int, pitch: float) -> np.ndarray:
    """Something like speech: a buzzing tone with moving formants, in syllables."""
    rng = np.random.default_rng(seed)
    n = int(seconds * RATE)
    t = np.arange(n) / RATE
    f0 = pitch * (1 + 0.08 * np.sin(2 * np.pi * 0.7 * t + seed))
    phase = 2 * np.pi * np.cumsum(f0) / RATE
    syllable = np.repeat(rng.integers(0, 4, int(seconds * 5) + 1), RATE // 5)[:n]
    loud = np.repeat(rng.uniform(0.3, 1.0, int(seconds * 5) + 1), RATE // 5)[:n]
    sound = np.zeros(n)
    for h in range(1, int(5000 / pitch)):
        first, second = 350 + 150 * syllable, 1100 + 500 * syllable
        near = np.exp(-(((h * f0 - first) / 300) ** 2)) + 0.6 * np.exp(-(((h * f0 - second) / 500) ** 2))
        sound += np.sin(h * phase) * (near + 0.05)
    sound += 0.4 * rng.normal(0, 1, n)  # breath
    sound *= np.convolve(loud, np.ones(800) / 800, "same")
    return np.asarray(0.1 * sound / (np.sqrt(np.mean(sound**2)) + 1e-9), dtype=np.float32)


@pytest.fixture(scope="module")
def room() -> tuple[EchoPath, np.ndarray, list[float]]:
    """V.O.I.D. talks for 26 seconds in a room, and someone else at 20 seconds, a quarter as loud."""
    own, other = _voice(26, 1, 210), _voice(3, 7, 110)
    ring = np.zeros(int(0.2 * RATE))
    rng = np.random.default_rng(0)
    ring[:] = rng.normal(0, 1, len(ring)) * np.exp(-np.arange(len(ring)) / (0.04 * RATE)) * 0.05
    ring[0] = 1.0
    late = int(0.2 * RATE)
    mic = np.concatenate([np.zeros(late), np.convolve(np.tanh(2 * own) / 2, ring)])[: 26 * RATE]
    mic = mic + rng.normal(0, 0.0005, len(mic))
    mic[20 * RATE : 23 * RATE] += 0.3 * other
    path = EchoPath()
    path.start()
    path.played(own, RATE, 100.0)
    soft, suspicion = [], []
    for i in range(0, len(mic) - BLOCK, BLOCK):
        heard = mic[i : i + BLOCK].astype(np.float32)
        soft.append(path.clean_both(heard, 100 + (i + BLOCK) / RATE)[1])
        suspicion.append(path.suspicion())
    return path, np.concatenate(soft), suspicion


def test_a_second_voice_is_noticed_under_its_own(room: tuple[EchoPath, np.ndarray, list[float]]) -> None:
    path, _soft, suspicion = room
    doubt, held = Doubt(), []
    for i, level in enumerate(suspicion):
        if doubt.someone(level, i * 0.02):
            held.append(i * 0.02)
            doubt.nobody(i * 0.02)
    assert path.knows_room()
    assert any(20.0 < at < 21.5 for at in held), held
    # Its own voice alone gives it pause at most now and then, once it knows the room.
    assert sum(8.0 < at < 20.0 for at in held) <= 1, held


def test_the_other_voice_stays_clear_while_its_own_is_taken_out(
    room: tuple[EchoPath, np.ndarray, list[float]],
) -> None:
    _path, soft, _suspicion = room

    def level(a: float, b: float) -> float:
        return float(np.sqrt(np.mean(soft[int(a * RATE) : int(b * RATE)] ** 2)))

    assert level(20.3, 22.8) > 3 * level(12, 19)


def test_the_room_filter_learns_an_echo_and_forgets_a_moved_speaker() -> None:
    own = _voice(8, 3, 180)
    heard = 0.5 * np.concatenate([np.zeros(400, dtype=np.float32), own])[: len(own)]
    room = RoomFilter()

    def left(part: slice) -> float:
        return float(np.sqrt(np.mean(np.concatenate(rest)[part] ** 2)))

    rest = [room.step(heard[i : i + BLOCK], own[i : i + BLOCK]) for i in range(0, len(own) - BLOCK, BLOCK)]
    assert left(slice(6 * RATE, None)) < 0.2 * float(np.sqrt(np.mean(heard[6 * RATE :] ** 2)))
    room.forget()
    rest = [room.step(heard[:BLOCK], own[:BLOCK])]
    assert np.allclose(rest[0], heard[:BLOCK])


def test_sound_is_neither_lost_nor_doubled_when_nothing_plays() -> None:
    clearer = Clearer()
    assert clearer.works, "the network ships with V.O.I.D."
    sound = _voice(2, 5, 150)
    quiet = np.zeros(BLOCK, dtype=np.float32)
    out = np.concatenate(
        [clearer.look(sound[i : i + BLOCK], quiet, False)[1] for i in range(0, len(sound) - BLOCK, BLOCK)]
    )
    late = 448
    assert np.allclose(out[late:], sound[: len(out) - late], atol=1e-6)


def test_a_slow_pc_goes_on_without_the_network(monkeypatch: pytest.MonkeyPatch) -> None:
    clearer = Clearer()
    for _ in range(250):
        clearer._judge(0.001)
    assert clearer.works
    for _ in range(250):
        clearer._judge(0.019)
    assert not clearer.works
    block = np.ones(BLOCK, dtype=np.float32)
    assert clearer.look(block, block, True)[1] is None
    # It may only have been busy, so the next conversation gets another try.
    clearer.reset()
    assert clearer.works


def test_a_click_is_not_a_voice_and_false_alarms_make_it_calmer() -> None:
    doubt = Doubt()
    assert not doubt.someone(1.5, 10.0) and not doubt.someone(0.2, 10.05)
    assert not doubt.someone(1.5, 10.1) and doubt.someone(1.5, 10.3)
    doubt.nobody(10.3)
    assert not doubt.someone(3.0, 10.5), "it has just looked"
    assert doubt.level > Doubt.NOTICE
    doubt.new_reply()
    assert doubt.level == Doubt.NOTICE
    doubt.stranger(20.0)
    assert not doubt.someone(3.0, 24.0), "people who talk to each other are left alone for a while"


def words(text: str) -> list[tuple[str, float, float]]:
    return [(w, i * 0.3, i * 0.3 + 0.3) for i, w in enumerate(text.split())]


def test_what_is_made_up_from_noise_is_read_differently_each_time() -> None:
    assert agree(words("Tell me about Mars instead"), words("Tell me about Mars instead."))
    assert not agree(words("Open Microsoft Word. Thank you."), [])
    assert not agree(words("Open Microsoft Word. Thank you."), words("See you soon"))


def test_an_order_with_new_words_after_it_is_no_echo() -> None:
    said = "he climbed two hundred steps to light the great lamp"
    assert not (interruption(words("Stop."), said) or (0, False))[1]
    assert interruption(words("Stop the recording."), said) == (0.0, True)


@pytest.mark.parametrize(
    "text", ["by the second stop", "I'll stop running.", "I can't stop it.", "time to wait"]
)
def test_a_sentence_with_stop_in_it_is_no_order(text: str) -> None:
    assert not (interruption(words(text), "They fight valiantly beside the river") or (0, False))[1]


@pytest.mark.parametrize(
    "text", ["VOID, stop.", "No, wait!", "Okay, enough.", "I said stop.", "Please stop talking."]
)
def test_an_order_may_be_led_in(text: str) -> None:
    assert (interruption(words(text), "They fight valiantly beside the river") or (0, False))[1]


def test_what_follows_an_order_belongs_to_it() -> None:
    assert from_order("and the lamp stop the recording") == "stop the recording"
    assert from_order("Tell me about Saturn.") == "Tell me about Saturn."


@pytest.mark.parametrize(
    "text", ["Stop the recording.", "no, wait", "actually, make it blue", "VOID, are you there?"]
)
def test_orders_and_changes_of_mind_reach_it_while_it_works(text: str) -> None:
    assert meant_for_void(text, known=False)


def test_people_talking_to_each_other_do_not_throw_its_work_away() -> None:
    assert not meant_for_void("Did you see the match last night?", known=False)
    assert meant_for_void("Use the blue one for the title", known=True)
    assert not meant_for_void("Hm.", known=True)


class _Stream:
    latency = 0.0

    def __init__(self, speaker: Speaker) -> None:
        self.speaker, self.out = speaker, []  # type: ignore[var-annotated]

    def write(self, piece: np.ndarray) -> None:
        self.out.append(piece[:, 0])


def test_it_falls_silent_mid_sentence_and_goes_on_from_the_word(tmp_path: Any) -> None:
    rate = 1000
    speaker = Speaker(tmp_path, "nobody")
    speaker._audible.set()
    # Two words with a gap between them.
    word, gap = np.full(400, 0.5, dtype=np.float32), np.zeros(200, dtype=np.float32)
    sentence = np.concatenate([word, gap, word])
    stream = _Stream(speaker)
    write = stream.write

    def held_in_the_second_word(piece: np.ndarray) -> None:
        write(piece)
        if len(stream.out) == 16:  # 0.8 s: in the middle of the second word
            speaker.hold()
            assert speaker.held
        elif len(stream.out) == 24:
            speaker.go_on()

    stream.write = held_in_the_second_word  # type: ignore[method-assign]
    speaker._write_audio(stream, sentence, rate, speaker._stop, due=[0.0])
    out = np.concatenate(stream.out)
    assert np.abs(out[900:1150]).max() == 0, "silent while it is held"
    assert out[-300:].min() == pytest.approx(0.5), "the volume is the same as before"
    # The word that was cut is said again from its start.
    assert int((out > 0.4).sum()) > 2 * 400


def test_the_cut_word_is_found_and_a_pause_is_left_as_it_is() -> None:
    sound = np.concatenate([np.full(500, 0.5), np.zeros(200), np.full(500, 0.5)]).astype(np.float32)
    assert 480 <= word_start(sound, 900, 1000) <= 720
    assert word_start(np.zeros(900, dtype=np.float32), 800, 1000) == 800


def test_only_words_said_a_moment_ago_can_be_an_echo(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    speaker = Speaker(tmp_path, "nobody")
    now = 1000.0
    monkeypatch.setattr("void.voice.tts.time.monotonic", lambda: now)
    long_ago = "Every evening he climbed two hundred steps to light the lamp."
    speaker._aloud = [(long_ago, now - 4.0), ("Then the rain came and it went dark.", now + 0.2)]
    said = speaker.said_since(2.0)
    assert "steps" not in said and "dark" in said
    assert not (interruption(words("Stop."), speaker.aloud(12)) or (0, False))[1], "steps sounds like stop"
    assert interruption(words("Stop."), said) == (0.0, True)


def test_what_is_left_of_its_own_sentence_is_not_someone_else() -> None:
    said = "every evening he climbed two hundred steps to light the lamp, and he climbed them again to put it out."
    assert not mostly_new(words("Again. You took that."), said)
    assert mostly_new(words("No. Actually."), said)
    assert mostly_new(words("Tell me about volcanoes instead."), said)
    assert mostly_new(words("What about the ships that never came back?"), said)


def test_what_the_recognizer_finds_in_noise_never_cuts_a_reply() -> None:
    """Measured in a long story that was cut short although nobody had said a word."""
    said = "He had been gone for five hours. That was the way back."
    for text in ("Thank you.", "Thank you. Thank you.", "Bye-bye.", "Okay.", "Let's go.", "Oh, yeah."):
        assert made_up(words(text)), text
        assert not someone_else(words(text), words(text), said, certain=0.9, noticed_s=0.9), text
    assert made_up([])
    for text in ("Thank you, that is enough.", "Go back.", "No.", "Okay, skip this part."):
        assert not made_up(words(text)), text


def test_a_short_remark_counts_when_it_was_heard_clearly() -> None:
    said = "They brought the stones home and Bruce put on the glove."
    remark, vague = words("Skip this part."), words("You're rocking.")
    assert someone_else(remark, remark, said, certain=0.9, noticed_s=0.2)
    assert someone_else(words("No."), words("No."), said, certain=0.8, noticed_s=0.3)
    enough = words("That is enough.")
    assert someone_else(enough, enough, "That is roughly what lithium does.", certain=0.8, noticed_s=0.6)
    # Too little of anybody, or two readings that differ.
    assert not someone_else(remark, remark, said, certain=0.9, noticed_s=0.1)
    assert not someone_else(remark, words("Kiss the bard."), said, certain=0.9, noticed_s=0.5)
    # Its own echo, misheard: never read with certainty. Read well, it is what was said.
    assert not someone_else(vague, vague, said, certain=0.34, noticed_s=0.5)
    assert not someone_else(
        words("Brought the stones."), words("Brought the stones."), said, certain=0.9, noticed_s=0.5
    )
    # A mumbled remark needs more of a voice.
    assert someone_else(remark, remark, said, certain=0.55, noticed_s=0.4)
    assert not someone_else(remark, remark, said, certain=0.55, noticed_s=0.3)


def test_an_order_read_once_without_certainty_must_still_be_there_a_moment_later() -> None:
    ear = Ordered()
    assert ear.look(True, 0.9, 0.0, 0.0), "read with certainty"
    ear = Ordered()
    assert ear.look(True, 0.3, 0.25, 0.0), "a second voice was noticed too"
    ear = Ordered()
    assert not ear.look(True, 0.4, 0.1, 0.0) and not ear.look(True, 0.4, 0.1, 0.16)
    assert ear.look(True, 0.4, 0.1, 0.32), "it is still there"
    # Imagined: there and gone, and the next one starts from nothing.
    ear = Ordered()
    assert not ear.look(True, 0.4, 0.0, 0.0) and not ear.look(False, 0.0, 0.0, 0.16)
    assert not ear.look(True, 0.4, 0.0, 0.32)


def test_an_order_is_confirmed_by_certainty_or_by_a_second_voice() -> None:
    """Measured in a long story: "Stop it." was imagined twice in the same moment, with nobody there."""
    said, stop = "Then Sam, and Wanda, and the king.", words("Stop it.")
    assert order_given(stop, said, certain=0.8, noticed_s=0.0)
    assert order_given(stop, said, certain=0.4, noticed_s=0.3)
    assert not order_given(stop, said, certain=0.47, noticed_s=0.02)
    assert not order_given(words("Go back."), said, certain=0.9, noticed_s=0.9), "a remark, but no order"

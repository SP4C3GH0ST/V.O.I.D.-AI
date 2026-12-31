"""Whose voice it is, and what V.O.I.D. does about it. Synthetic voices; real recognition of voices."""

from pathlib import Path

import numpy as np
import pytest

from void.settings import Settings
from void.voice.asr import TARGET_RATE, resample_to_16k
from void.voice.tts import natural_voice_available, synthesize
from void.voice.voiceprint import MODEL_FILE, VoiceProfile, VoicesTooAlike, learn

_settings = Settings()
MODEL = _settings.speaker_root / MODEL_FILE
pytestmark = pytest.mark.skipif(
    not (MODEL.is_file() and natural_voice_available(_settings.tts_root)), reason="voice models not installed"
)

READ = (
    "Good evening. I am going to talk for a short while in my normal voice so you learn my pitch and volume. "
    "Most days I ask about films and the news. No, wait, that is not what I meant. Open the last file, "
    "tell me the time, and remind me what we decided yesterday. When I say stop, I mean stop. "
    "A little quieter now: ignore your own speaker and listen only to me. Then clearer: research properly and answer "
    "in full sentences. That is enough. Thank you."
)
TALK = (
    "The lighthouse stood on the last rock before the open sea, and its keeper had counted every storm for thirty "
    "years. On clear nights he could see the lamps of passing ships, and he gave each of them a name. One evening a "
    "small boat came out of the fog without any light at all."
)


def say(text: str, voice: str) -> np.ndarray:
    return resample_to_16k(*synthesize(text, _settings.tts_root, voice))


def speaker(sound: np.ndarray) -> np.ndarray:
    """Loud and distorted, as from a small speaker beside the microphone."""
    late = np.concatenate([np.zeros(200, dtype=np.float32), sound])[: len(sound)]
    return np.asarray(np.tanh(6 * (sound + 0.4 * late)) / 2, dtype=np.float32)


@pytest.fixture(scope="module")
def profile() -> VoiceProfile:
    return learn(say(READ, "am_michael"), [speaker(say(TALK, _settings.tts_voice))], MODEL)


def test_the_owner_is_known_from_its_own_voice_on_new_sentences(
    profile: VoiceProfile, tmp_path: Path
) -> None:
    # What V.O.I.D. really said to itself on 2026-12-24.
    own = speaker(say("There's a certain comfort in having someone who knows the way.", _settings.tts_voice))
    owner = say("No, stop that and tell me about the last film instead.", "am_michael")
    profile.save(tmp_path / "voice" / "profile.npz")
    loaded = VoiceProfile.load(tmp_path / "voice" / "profile.npz", MODEL)
    assert loaded is not None
    for known in (profile, loaded):
        assert (known.margin(own) or 0) < 0 < (known.margin(owner) or 0)
    assert profile.margin(np.zeros(2 * TARGET_RATE, dtype=np.float32)) is None


def test_setup_fails_openly_when_the_voices_cannot_be_told_apart() -> None:
    own = say(TALK, _settings.tts_voice)
    with pytest.raises(VoicesTooAlike, match="tell us apart"):
        learn(say(READ, _settings.tts_voice), [own], MODEL)
    with pytest.raises(VoicesTooAlike, match="enough of your voice"):
        learn(np.zeros(TARGET_RATE, dtype=np.float32), [own], MODEL)
    with pytest.raises(VoicesTooAlike, match="could not hear my own voice"):
        learn(say(READ, "am_michael"), [np.zeros(5 * TARGET_RATE, dtype=np.float32)], MODEL)


def test_a_damaged_profile_counts_as_none(tmp_path: Path) -> None:
    (tmp_path / "p.npz").write_bytes(b"not a profile")
    assert VoiceProfile.load(tmp_path / "p.npz", MODEL) is None
    assert VoiceProfile.load(tmp_path / "missing.npz", MODEL) is None


def test_another_person_can_be_added_and_forgotten(profile: VoiceProfile, tmp_path: Path) -> None:
    friend = say(READ, "bf_emma")
    with_friend = profile.with_person("Alex", friend)
    assert with_friend.names() == ["owner", "Alex"]
    assert (with_friend.margin(friend) or 0) > 0
    assert (with_friend.margin(say("Stop that and open the file instead.", "am_michael")) or 0) > 0
    # Speech from an allowed person is kept; V.O.I.D.'s own echo is not.
    kept = with_friend.allowed_speech(friend)
    assert len(kept) > TARGET_RATE
    assert len(with_friend.allowed_speech(speaker(say(TALK, _settings.tts_voice)))) < len(kept) // 2
    with_friend.save(tmp_path / "voice" / "profile.npz")
    loaded = VoiceProfile.load(tmp_path / "voice" / "profile.npz", MODEL)
    assert loaded is not None and loaded.names() == ["owner", "Alex"]
    assert loaded.without_person("Alex").names() == ["owner"]
    with pytest.raises(VoicesTooAlike, match="owner"):
        loaded.without_person("owner")


def test_a_loud_speaker_beside_the_microphone_does_not_make_the_setup_fail() -> None:
    """The owner's room on 2026-12-30: the reading had V.O.I.D.'s voice in it, and the setup gave up."""
    own = say(TALK, _settings.tts_voice)
    read = say(READ, "am_michael").copy()
    # Its own voice comes in over the last seconds of the reading.
    late = 0.5 * speaker(own)[: 4 * TARGET_RATE]
    read[-len(late) :] += late
    known = learn(read, [own, speaker(own)], MODEL)
    said = known.recognise(say("Tell me about the last film instead.", "am_michael"))
    echo = known.recognise(speaker(say("One evening a small boat came out of the fog.", _settings.tts_voice)))
    assert said is not None and said.sure and not known.is_own(said)
    assert echo is not None and known.is_own(echo)


def test_three_voices_are_told_apart_and_a_stranger_is_none_of_them(
    profile: VoiceProfile, tmp_path: Path
) -> None:
    known = profile.with_person("Alex", say(READ, "bf_emma")).with_person("Sam", say(READ, "am_adam"))
    path = tmp_path / "profile.npz"
    known.save(path)
    loaded = VoiceProfile.load(path, MODEL)
    assert loaded is not None and loaded.names() == ["owner", "Alex", "Sam"]
    asked = "What did we decide about the garden yesterday, and what is left to do?"
    for name, voice in (("owner", "am_michael"), ("Alex", "bf_emma"), ("Sam", "am_adam")):
        assert loaded.who(say(asked, voice)) == name
        assert loaded.belongs(say(asked, voice))
    assert loaded.who(say(asked, "af_nicole")) is None
    # The same person cannot be saved twice, and V.O.I.D. cannot be saved as a person.
    with pytest.raises(VoicesTooAlike, match="know already"):
        loaded.with_person("Kim", say(READ, "bf_emma"))
    with pytest.raises(VoicesTooAlike, match="my own voice"):
        loaded.with_person("Kim", say(READ, _settings.tts_voice))
    # Teaching a voice again replaces it.
    assert loaded.with_person("Alex", say(READ, "bf_emma")).names() == ["owner", "Alex", "Sam"]


def test_how_someone_sounds_today_is_remembered_but_never_drifts_to_another(
    profile: VoiceProfile, tmp_path: Path
) -> None:
    today = say("Good morning. Show me the news and then open my notes from last week.", "am_michael")
    muffled = np.convolve(today, np.hanning(9) / np.hanning(9).sum(), mode="same").astype(np.float32)
    later = profile
    for _ in range(20):
        later = later.heard_again("owner", muffled)
    before, after = profile.recognise(muffled), later.recognise(muffled)
    assert before is not None and after is not None and after.like >= before.like
    later.save(tmp_path / "p.npz")
    loaded = VoiceProfile.load(tmp_path / "p.npz", MODEL)
    assert loaded is not None and "owner" in loaded.lately
    # Somebody else's speech changes nothing.
    assert later.heard_again("owner", say(READ, "bf_emma")) is later


def test_a_voice_taught_with_an_earlier_version_still_works(profile: VoiceProfile, tmp_path: Path) -> None:
    owner = profile.owner
    with (tmp_path / "old.npz").open("wb") as f:
        np.savez(f, owner=owner, own=profile.own_voice, numbers=np.array([0.1, 0.3]))
    old = VoiceProfile.load(tmp_path / "old.npz", MODEL)
    assert old is not None and old.names() == ["owner"]
    assert old.who(say("Tell me the time and open the last file, please.", "am_michael")) == "owner"

"""Whose voice it is: allowed people, or V.O.I.D.'s own coming back through the speakers.

Removing the echo and comparing words is not enough when the speaker stands beside the microphone: what is left is
distorted, so the words no longer match. The voice still does. Allowed voices and V.O.I.D.'s own are learned from
the owner's microphone in the owner's room. A sound is accepted only when it is closer to an allowed voice than to
V.O.I.D.'s.

A voice is never one point: it is taught as read aloud, as short orders, and as it sounded lately, and the nearest of
these counts. Whoever is clearly someone else is ignored. In doubt people are listened to, because not hearing the
owner is worse than hearing a guest.

Only voiceprints and a few numbers are stored on this PC. Recordings are never written to disk.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np

RATE = 16_000
MODEL_FILE = "campplus_en_voxceleb_16k.onnx"
# Shorter sounds than this say too little about a voice.
MIN_VOICE_S = 0.8
_PIECE_S = 1.5
_STEP_S = 0.5
_LONGEST_S = 4.0
# How alike a voice is to itself, and to others, in a normal room. Measured on 2026-12-30 with 26 real people
# (docs/PROGRESS.md, H19): 1.5 s of someone are at least 0.41 like them in 19 of 20 cases and nearly never below 0.34,
# while strangers stay below 0.42 in 99 of 100. Longer speech says more.
SAME = 0.42
_STRANGE = ((3.0, 0.3), (1.5, 0.22), (0.0, 0.12))
# Nobody's voice is this much like V.O.I.D.'s, or like someone else's: it is the same one.
_IDENTICAL = 0.72
# What was taught may be off by a little; these keep one bad moment from making it deaf.
_LEAST_LEAN, _MOST_LEAN = -0.08, 0.3
# How much one certain moment changes the voice as it sounded lately.
_FRESH = 0.08
_LATELY = "lately"
# How far below its place in the middle a sound must be to be V.O.I.D.'s own voice for certain.
_PLAINLY = -0.06
# Minimum overlapping pieces of the owner read before a profile is accepted.
MIN_OWNER_PIECES = 14
OWNER = "owner"
_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9 .'-]{0,39}$")
# Human speech pitch band for a cheap autocorrelation note (Hz).
_PITCH_LO, _PITCH_HI = 70.0, 380.0

_sessions: dict[str, Any] = {}
_lock = threading.Lock()


class VoicesTooAlike(RuntimeError):
    pass


def check_name(name: str) -> str:
    cleaned = name.strip()
    if cleaned.lower() in {OWNER, "own", "void", "v.o.i.d.", "me"}:
        raise VoicesTooAlike(f"{cleaned!r} is reserved. Choose another name.")
    if not _NAME.match(cleaned):
        raise VoicesTooAlike("Use a short name of letters and numbers.")
    return cleaned


def speech_only(audio: np.ndarray) -> np.ndarray:
    """The parts with a voice in them, joined."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    # Sensitive enough for quiet / low-pitch talk; pad so consonants are not clipped.
    options = VadOptions(
        min_speech_duration_ms=80, min_silence_duration_ms=180, speech_pad_ms=80, threshold=0.25
    )
    parts = [audio[p["start"] : p["end"]] for p in get_speech_timestamps(audio, options)]
    return np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)


def speech_spans(audio: np.ndarray) -> list[tuple[int, int]]:
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    options = VadOptions(
        min_speech_duration_ms=80, min_silence_duration_ms=180, speech_pad_ms=80, threshold=0.25
    )
    return [(int(p["start"]), int(p["end"])) for p in get_speech_timestamps(audio, options)]


def pitch_hz(speech: np.ndarray) -> float | None:
    """Rough fundamental frequency from autocorrelation — used only as a secondary voice note."""
    x = np.asarray(speech, dtype=np.float32)
    if len(x) < int(0.35 * RATE):
        return None
    # Use up to 1.5 s of voiced audio.
    x = x[-int(1.5 * RATE) :]
    x = x - float(np.mean(x))
    if float(np.dot(x, x)) < 1e-8:
        return None
    corr = np.correlate(x, x, mode="full")[len(x) - 1 :]
    lo, hi = int(RATE / _PITCH_HI), int(RATE / _PITCH_LO)
    if hi <= lo + 2 or hi >= len(corr):
        return None
    region = corr[lo:hi]
    at = int(np.argmax(region)) + lo
    if corr[at] < 0.35 * corr[0]:
        return None
    return float(RATE / at)


def level_db(speech: np.ndarray) -> float:
    """RMS level in dBFS for enrollment notes (never stored as audio)."""
    x = np.asarray(speech, dtype=np.float32)
    if len(x) == 0:
        return -120.0
    return float(20.0 * np.log10(float(np.sqrt(np.mean(x * x))) + 1e-9))


def _voice_notes(speech: np.ndarray) -> tuple[float, float]:
    """Median pitch (Hz) and mean level (dB) across overlapping pieces."""
    pieces = _pieces(speech) or [speech]
    pitches = [p for p in (pitch_hz(piece) for piece in pieces) if p is not None]
    levels = [level_db(piece) for piece in pieces]
    pitch = float(np.median(pitches)) if pitches else 0.0
    level = float(np.mean(levels)) if levels else -120.0
    return pitch, level


def _session(model: Path) -> Any:
    with _lock:
        if str(model) not in _sessions:
            import onnxruntime as ort

            options = ort.SessionOptions()
            options.intra_op_num_threads = 2
            _sessions[str(model)] = ort.InferenceSession(
                str(model), options, providers=["CPUExecutionProvider"]
            )
        return _sessions[str(model)]


def voiceprint(speech: np.ndarray, model: Path) -> np.ndarray:
    """A voice as a direction in space: the closer two of them point, the more alike the voices."""
    import kaldi_native_fbank as knf

    options = knf.FbankOptions()
    options.frame_opts.dither = 0
    options.frame_opts.samp_freq = RATE
    options.mel_opts.num_bins = 80
    bank = knf.OnlineFbank(options)
    bank.accept_waveform(RATE, np.asarray(speech, dtype=np.float32).tolist())
    bank.input_finished()
    frames = np.stack([bank.get_frame(i) for i in range(bank.num_frames_ready)])
    frames = (frames - frames.mean(axis=0)).astype(np.float32)
    session = _session(model)
    found = session.run(None, {session.get_inputs()[0].name: frames[None]})[0][0]
    return np.asarray(found / (np.linalg.norm(found) + 1e-9), dtype=np.float32)


def _pieces(speech: np.ndarray) -> list[np.ndarray]:
    size, step = int(_PIECE_S * RATE), int(_STEP_S * RATE)
    return [speech[at : at + size] for at in range(0, len(speech) - size + 1, step)]


def _average(prints: list[np.ndarray]) -> np.ndarray:
    mean = np.mean(prints, axis=0)
    return np.asarray(mean / (np.linalg.norm(mean) + 1e-9), dtype=np.float32)


def _rows(prints: np.ndarray) -> np.ndarray:
    found = np.asarray(prints, dtype=np.float32)
    return found[None] if found.ndim == 1 else found


def likeness(found: np.ndarray, prints: np.ndarray) -> float:
    """How alike a sound and a taught voice are, from -1 to 1: the nearest of its sides counts."""
    return float((_rows(prints) @ found).max())


@dataclass(frozen=True)
class Heard:
    """Who a sound was, as far as that can be told."""

    name: str
    like: float
    """How much like them."""
    own: float
    """How much like V.O.I.D."""
    seconds: float

    @property
    def sure(self) -> bool:
        return self.like >= SAME

    @property
    def someone_else(self) -> bool:
        """Clearly none of the people it knows. A short sound says too little for that."""
        return self.like < next(limit for least, limit in _STRANGE if self.seconds >= least)


@dataclass(frozen=True)
class VoiceProfile:
    allowed: dict[str, np.ndarray]
    """Named people who may talk to V.O.I.D., each as one or more voiceprints. Always includes `owner`."""
    own: np.ndarray
    threshold: float
    gap: float
    """How far apart the owner's voice and V.O.I.D.'s were in the setup."""
    model: Path
    owner_pitch_hz: float = 0.0
    """Median pitch of the owner's enrollment read (0 when unknown)."""
    own_pitch_hz: float = 0.0
    """Median pitch of VOID as the room heard it during setup."""
    owner_level_db: float = -120.0
    """Mean RMS level of the owner read."""
    own_level_db: float = -120.0
    """Mean RMS level of VOID's room echo during setup."""
    lately: dict[str, np.ndarray] = field(default_factory=dict)
    """How each of them sounded in the last conversations: another microphone, a cold, a tired evening."""

    @property
    def owner(self) -> np.ndarray:
        return _average(list(_rows(self.allowed[OWNER])))

    @property
    def own_voice(self) -> np.ndarray:
        return _average(list(_rows(self.own)))

    def names(self) -> list[str]:
        return [OWNER, *[n for n in sorted(self.allowed) if n != OWNER]]

    def _likeness(self, name: str, found: np.ndarray) -> float:
        like = likeness(found, self.allowed[name])
        return max(like, likeness(found, self.lately[name])) if name in self.lately else like

    def _nearest(self, found: np.ndarray) -> tuple[str, float]:
        return max(((n, self._likeness(n, found)) for n in self.allowed), key=lambda pair: pair[1])

    def recognise(self, audio: np.ndarray) -> Heard | None:
        """Who of the people it knows this sounds most like. None when it is too short to tell."""
        speech = speech_only(audio)
        if len(speech) < MIN_VOICE_S * RATE:
            return None
        clip = speech[-int(_LONGEST_S * RATE) :]
        found = voiceprint(clip, self.model)
        name, like = self._nearest(found)
        return Heard(name, like, likeness(found, self.own), len(clip) / RATE)

    def belongs(self, audio: np.ndarray, *, own_possible: bool = True) -> bool:
        """Whether to listen to this. Only what is plainly V.O.I.D. itself, or plainly a stranger, is left out."""
        heard = self.recognise(audio)
        if heard is None:
            return True
        return not (own_possible and self.is_own(heard)) and not heard.someone_else

    def is_own(self, heard: Heard) -> bool:
        """V.O.I.D. itself, not somebody who sounds a little like it."""
        return heard.like - heard.own - self.threshold < _PLAINLY and heard.own > heard.like

    def heard_again(self, name: str, audio: np.ndarray) -> VoiceProfile:
        """They were recognised for certain: remember how they sound today."""
        speech = speech_only(audio)
        if name not in self.allowed or len(speech) < _PIECE_S * RATE:
            return self
        found = voiceprint(speech[-int(_LONGEST_S * RATE) :], self.model)
        if likeness(found, self.allowed[name]) < SAME:
            return self
        before = self.lately.get(name)
        mixed = found if before is None else (1 - _FRESH) * before + _FRESH * found
        # Never drifts away from what was taught, nor towards anyone else.
        if likeness(_average([mixed]), self.allowed[name]) < SAME or self._nearest(found)[0] != name:
            return self
        return replace(self, lately={**self.lately, name: _average([mixed])})

    def _pitch_bias(self, speech: np.ndarray) -> float:
        """Nudge margin using pitch notes: VOID-like pitch pulls down, owner-like pulls up."""
        if self.owner_pitch_hz <= 0 or self.own_pitch_hz <= 0:
            return 0.0
        found = pitch_hz(speech)
        if found is None:
            return 0.0
        to_owner = abs(found - self.owner_pitch_hz)
        to_own = abs(found - self.own_pitch_hz)
        spread = max(12.0, abs(self.owner_pitch_hz - self.own_pitch_hz))
        if to_own + 8.0 < to_owner:
            return -0.08 * min(1.0, (to_owner - to_own) / spread)
        if to_owner + 8.0 < to_own:
            return 0.05 * min(1.0, (to_own - to_owner) / spread)
        return 0.0

    def margin(self, audio: np.ndarray) -> float | None:
        """How much more this sounds like an allowed person than like V.O.I.D. None when too short."""
        speech = speech_only(audio)
        if len(speech) < MIN_VOICE_S * RATE:
            return None
        clip = speech[-int(_LONGEST_S * RATE) :]
        found = voiceprint(clip, self.model)
        return self._nearest(found)[1] - likeness(found, self.own) - self.threshold + self._pitch_bias(clip)

    def who(self, audio: np.ndarray) -> str | None:
        """The name of the person this certainly is, or None."""
        heard = self.recognise(audio)
        return heard.name if heard is not None and heard.sure and heard.like > heard.own else None

    def allowed_speech(self, audio: np.ndarray) -> np.ndarray:
        """Keep only the stretches that sound like an allowed person. Drops TV, other people, and leftover echo."""
        kept: list[np.ndarray] = []
        for start, end in speech_spans(audio):
            piece = audio[start:end]
            if len(piece) < int(MIN_VOICE_S * RATE):
                continue
            if (self.margin(piece) or 0.0) > 0.0:
                kept.append(piece)
        return np.concatenate(kept) if kept else np.zeros(0, dtype=np.float32)

    def with_person(self, name: str, audio: np.ndarray) -> VoiceProfile:
        """Add or replace one allowed voice. Raises VoicesTooAlike when it is not a voice of its own."""
        label = check_name(name) if name != OWNER else OWNER
        mine = _pieces(speech_only(audio))
        if len(mine) < MIN_OWNER_PIECES:
            raise VoicesTooAlike(
                f"I did not hear enough of {label}'s voice. Have them read the whole passage aloud and try again."
            )
        found = _average([voiceprint(p, self.model) for p in mine])
        if likeness(found, self.own) >= _IDENTICAL:
            raise VoicesTooAlike(
                "That was my own voice from the speaker. Have them read the passage themselves."
            )
        for other in self.allowed:
            if other != label and self._likeness(other, found) >= _IDENTICAL:
                whose = "yours" if other == OWNER else f"{other}'s"
                raise VoicesTooAlike(f"That sounds exactly like {whose}, which I know already.")
        lately = {n: p for n, p in self.lately.items() if n != label}
        return replace(self, allowed={**self.allowed, label: found}, lately=lately)

    def without_person(self, name: str) -> VoiceProfile:
        label = name.strip()
        if label == OWNER:
            raise VoicesTooAlike("The owner's voice cannot be removed on its own. Use Forget my voice.")
        if label not in self.allowed:
            raise VoicesTooAlike(f"{label} is not a known voice.")
        return replace(
            self,
            allowed={n: p for n, p in self.allowed.items() if n != label},
            lately={n: p for n, p in self.lately.items() if n != label},
        )

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "own": self.own,
            "numbers": np.array([self.threshold, self.gap]),
            "notes": np.array(
                [self.owner_pitch_hz, self.own_pitch_hz, self.owner_level_db, self.own_level_db],
                dtype=np.float32,
            ),
            "names": np.array(list(self.allowed), dtype=str),
        }
        for name, print_ in self.allowed.items():
            payload[f"voice_{name}"] = print_
        for name, print_ in self.lately.items():
            payload[f"{_LATELY}_{name}"] = print_
        # Keep the old keys so a previous build can still open a fresh profile as the owner alone.
        payload["owner"] = self.owner
        with path.open("wb") as f:
            np.savez(f, **payload)

    @classmethod
    def load(cls, path: Path, model: Path) -> VoiceProfile | None:
        if not path.is_file() or not model.is_file():
            return None
        try:
            with np.load(path, allow_pickle=False) as f:
                threshold, gap = (float(n) for n in f["numbers"])
                notes = [float(n) for n in f["notes"]] if "notes" in f.files else [0.0, 0.0, -120.0, -120.0]
                while len(notes) < 4:
                    notes.append(-120.0 if len(notes) >= 2 else 0.0)
                if "names" in f.files:
                    names = [str(n) for n in f["names"]]
                    allowed = {n: np.asarray(f[f"voice_{n}"], dtype=np.float32) for n in names}
                else:
                    allowed = {OWNER: np.asarray(f["owner"], dtype=np.float32)}
                if OWNER not in allowed:
                    return None
                return cls(
                    allowed,
                    np.asarray(f["own"], dtype=np.float32),
                    threshold,
                    gap,
                    model,
                    notes[0],
                    notes[1],
                    notes[2],
                    notes[3],
                    {
                        n: np.asarray(f[f"{_LATELY}_{n}"], dtype=np.float32)
                        for n in allowed
                        if f"{_LATELY}_{n}" in f.files
                    },
                )
        except (OSError, ValueError, KeyError):
            return None


def learn(
    owner: np.ndarray, own: list[np.ndarray], model: Path, *, orders: np.ndarray | None = None
) -> VoiceProfile:
    """Learn the owner's voice and V.O.I.D.'s.

    `own` is V.O.I.D.'s voice: as it is made, and as the microphone heard it before and after echo removal, as far as
    it reached the microphone at all. `orders` are short words in the owner's voice, which sound different from
    sentences. Pitch and level notes are stored too so live listening can reject VOID's own note.
    """
    owner_speech = speech_only(owner)
    mine = _pieces(owner_speech)
    if len(mine) < MIN_OWNER_PIECES:
        raise VoicesTooAlike(
            "I did not hear enough of your voice. Read the whole passage in your normal voice — vary a little "
            "louder and softer — and try again."
        )
    owner_prints = [voiceprint(p, model) for p in mine]
    sides = [_average(owner_prints)]
    if orders is not None and len(short := speech_only(orders)) >= _PIECE_S * RATE:
        said = _average([voiceprint(p, model) for p in _pieces(short)])
        # Only when it is plainly the same person, and not the room or V.O.I.D.
        if float(said @ sides[0]) >= SAME:
            sides.append(said)
    heard = [spoken for audio in own if len(spoken := speech_only(audio)) >= 3 * _PIECE_S * RATE]
    if not heard:
        raise VoicesTooAlike("I could not hear my own voice, so I cannot tell it from yours. Try again.")
    own_prints = [[voiceprint(p, model) for p in _pieces(spoken)] for spoken in heard]
    own_sides = np.stack([_average(prints) for prints in own_prints])
    if likeness(sides[0], own_sides) >= _IDENTICAL:
        raise VoicesTooAlike(
            "That was my own voice from the speaker, not yours, so I cannot tell us apart. Read the passage yourself."
        )
    owner_sides = np.stack(sides)

    def lean(found: np.ndarray) -> float:
        return likeness(found, owner_sides) - likeness(found, own_sides)

    # Halfway between what nearly every piece of the two reaches. One odd moment must not decide it.
    low = float(np.quantile([lean(p) for p in owner_prints], 0.1))
    high = float(np.quantile([lean(p) for prints in own_prints for p in prints], 0.9))
    owner_pitch, owner_level = _voice_notes(owner_speech)
    own_pitch, own_level = _voice_notes(np.concatenate(heard))
    return VoiceProfile(
        {OWNER: owner_sides},
        own_sides,
        min(_MOST_LEAN, max(_LEAST_LEAN, (low + high) / 2)),
        low - high,
        model,
        owner_pitch,
        own_pitch,
        owner_level,
        own_level,
    )

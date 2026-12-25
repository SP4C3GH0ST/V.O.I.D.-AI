"""Whose voice it is: allowed people, or V.O.I.D.'s own coming back through the speakers.

Removing the echo and comparing words is not enough when the speaker stands beside the microphone: what is left is
distorted, so the words no longer match. The voice still does. Allowed voices and V.O.I.D.'s own are learned from
the owner's microphone in the owner's room. A sound is accepted only when it is closer to an allowed voice than to
V.O.I.D.'s.

Only voiceprints and a threshold are stored on this PC. Recordings are never written to disk.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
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
# How far apart the two voices must be in the setup itself before talking over a reply is allowed.
MIN_GAP = 0.14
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


@dataclass(frozen=True)
class VoiceProfile:
    allowed: dict[str, np.ndarray]
    """Named people who may talk to V.O.I.D. Always includes `owner`."""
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

    @property
    def owner(self) -> np.ndarray:
        return self.allowed[OWNER]

    def names(self) -> list[str]:
        return [OWNER, *[n for n in sorted(self.allowed) if n != OWNER]]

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
        best = max(float(found @ print_) for print_ in self.allowed.values())
        return best - float(found @ self.own) - self.threshold + self._pitch_bias(clip)

    def who(self, audio: np.ndarray) -> str | None:
        """The allowed name this sounds most like, or None."""
        speech = speech_only(audio)
        if len(speech) < MIN_VOICE_S * RATE:
            return None
        found = voiceprint(speech[-int(_LONGEST_S * RATE) :], self.model)
        name, score = max(
            ((n, float(found @ print_)) for n, print_ in self.allowed.items()), key=lambda pair: pair[1]
        )
        if score - float(found @ self.own) - self.threshold + self._pitch_bias(speech) <= 0:
            return None
        return name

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
        """Add or replace one allowed voice. Raises VoicesTooAlike when it cannot be told from V.O.I.D."""
        label = check_name(name) if name != OWNER else OWNER
        mine = _pieces(speech_only(audio))
        if len(mine) < MIN_OWNER_PIECES:
            raise VoicesTooAlike(
                f"I did not hear enough of {label}'s voice. Have them read the whole passage aloud and try again."
            )
        print_ = _average([voiceprint(p, self.model) for p in mine])
        gap = float(print_ @ print_ - print_ @ self.own)
        if gap < MIN_GAP + self.threshold:
            raise VoicesTooAlike(
                f"I could not tell {label}'s voice from mine reliably here. Try again further from the speaker."
            )
        return VoiceProfile(
            {**self.allowed, label: print_},
            self.own,
            self.threshold,
            self.gap,
            self.model,
            self.owner_pitch_hz,
            self.own_pitch_hz,
            self.owner_level_db,
            self.own_level_db,
        )

    def without_person(self, name: str) -> VoiceProfile:
        label = name.strip()
        if label == OWNER:
            raise VoicesTooAlike("The owner's voice cannot be removed on its own. Use Forget my voice.")
        if label not in self.allowed:
            raise VoicesTooAlike(f"{label} is not a known voice.")
        left = {n: p for n, p in self.allowed.items() if n != label}
        return VoiceProfile(
            left,
            self.own,
            self.threshold,
            self.gap,
            self.model,
            self.owner_pitch_hz,
            self.own_pitch_hz,
            self.owner_level_db,
            self.own_level_db,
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
                )
        except (OSError, ValueError, KeyError):
            return None


def learn(owner: np.ndarray, own: list[np.ndarray], model: Path) -> VoiceProfile:
    """Learn the owner's voice and V.O.I.D.'s, and check on parts kept aside that they really can be told apart.

    `own` is V.O.I.D.'s voice as the microphone heard it, before and after echo removal.
    Pitch and level notes are stored too so live listening can reject VOID's own note.
    """
    owner_speech = speech_only(owner)
    mine = _pieces(owner_speech)
    heard = [_pieces(speech_only(audio)) for audio in own]
    if len(mine) < MIN_OWNER_PIECES:
        raise VoicesTooAlike(
            "I did not hear enough of your voice. Read the whole passage in your normal voice — vary a little "
            "louder and softer — and try again."
        )
    if len(heard[0]) < 9:
        raise VoicesTooAlike(
            "The microphone barely hears my voice from the speaker, so there is nothing to tell apart. "
            "Turn the speaker up to its normal volume and try again."
        )
    kept = len(mine) * 2 // 3
    owner_prints = [voiceprint(p, model) for p in mine]
    own_prints = [voiceprint(p, model) for p in heard[0]]
    split = len(own_prints) * 2 // 3
    # Pieces overlap, so the ones next to the cut are left out of the check.
    owner_print, own_print = _average(owner_prints[:kept]), _average(own_prints[:split])
    checks = own_prints[split + 2 :] + [voiceprint(p, model) for rest in heard[1:] for p in rest]

    def score(found: np.ndarray) -> float:
        return float(found @ owner_print - found @ own_print)

    lowest = min(score(p) for p in owner_prints[kept + 2 :] or owner_prints[-1:])
    highest = max(score(p) for p in checks or own_prints[-1:])
    gap = lowest - highest
    if gap < MIN_GAP:
        raise VoicesTooAlike(
            "I could not tell our voices apart reliably here. Try again with the speaker further from the "
            "microphone or quieter, and stay silent while I talk."
        )
    owner_pitch, owner_level = _voice_notes(owner_speech)
    own_bits = [speech_only(a) for a in own]
    own_bits = [b for b in own_bits if len(b)]
    own_joined = np.concatenate(own_bits) if own_bits else owner_speech
    own_pitch, own_level = _voice_notes(own_joined)
    return VoiceProfile(
        {OWNER: owner_print},
        own_print,
        (lowest + highest) / 2,
        gap,
        model,
        owner_pitch,
        own_pitch,
        owner_level,
        own_level,
    )

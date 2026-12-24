"""Whose voice it is: the owner's, or V.O.I.D.'s own coming back through the speakers.

Removing the echo and comparing words is not enough when the speaker stands beside the microphone: what is left is
distorted, so the words no longer match. The voice still does. Both voices are learned from the owner's own
microphone in the owner's own room, and a sound counts as the owner only when it is closer to theirs.

Only two lists of numbers and a threshold are stored, on this PC. Recordings are never written to disk.
"""

from __future__ import annotations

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
MIN_GAP = 0.12

_sessions: dict[str, Any] = {}
_lock = threading.Lock()


class VoicesTooAlike(RuntimeError):
    pass


def speech_only(audio: np.ndarray) -> np.ndarray:
    """The parts with a voice in them, joined."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    options = VadOptions(min_speech_duration_ms=130, min_silence_duration_ms=200, speech_pad_ms=30)
    parts = [audio[p["start"] : p["end"]] for p in get_speech_timestamps(audio, options)]
    return np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)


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
    owner: np.ndarray
    own: np.ndarray
    threshold: float
    gap: float
    """How far apart the two voices were in the setup."""
    model: Path

    def margin(self, audio: np.ndarray) -> float | None:
        """How much more this sounds like the owner than like V.O.I.D., from 0 up. None when it is too short."""
        speech = speech_only(audio)
        if len(speech) < MIN_VOICE_S * RATE:
            return None
        found = voiceprint(speech[-int(_LONGEST_S * RATE) :], self.model)
        return float(found @ self.owner - found @ self.own) - self.threshold

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as f:
            np.savez(f, owner=self.owner, own=self.own, numbers=np.array([self.threshold, self.gap]))

    @classmethod
    def load(cls, path: Path, model: Path) -> VoiceProfile | None:
        if not path.is_file() or not model.is_file():
            return None
        try:
            with np.load(path, allow_pickle=False) as f:
                threshold, gap = (float(n) for n in f["numbers"])
                return cls(f["owner"], f["own"], threshold, gap, model)
        except (OSError, ValueError, KeyError):
            return None


def learn(owner: np.ndarray, own: list[np.ndarray], model: Path) -> VoiceProfile:
    """Learn both voices, and check on parts kept aside that they really can be told apart.

    `own` is V.O.I.D.'s voice as the microphone heard it, before and after echo removal.
    """
    mine = _pieces(speech_only(owner))
    heard = [_pieces(speech_only(audio)) for audio in own]
    if len(mine) < 9:
        raise VoicesTooAlike("I did not hear enough of your voice. Read the sentences aloud and try again.")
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
    return VoiceProfile(owner_print, own_print, (lowest + highest) / 2, gap, model)

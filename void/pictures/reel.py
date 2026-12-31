"""Turns what the engine filmed into a file that every player, phone and browser opens."""

from __future__ import annotations

import io
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import av
import numpy as np
from av.audio.resampler import AudioResampler

LOUD = 0.8
"""The loudest moment of a video's sound, of 1.0."""
MOST = 8.0
"""A scene that is meant to be still is not blown up to full loudness."""


@dataclass(frozen=True)
class Reel:
    seconds: float
    width: int
    height: int
    sound: bool


class ReelError(Exception):
    """The video could not be read or written."""


def _gain(filmed: bytes) -> float:
    """How much louder the sound has to be: the model's own is often hardly to be heard."""
    with av.open(io.BytesIO(filmed), "r") as source:
        if not source.streams.audio:
            return 1.0
        even = AudioResampler(format="fltp", layout="stereo", rate=48_000)
        peak = max((_peak(f) for frame in source.decode(audio=0) for f in even.resample(frame)), default=0.0)
    return min(MOST, max(1.0, LOUD / peak)) if peak > 0 else 1.0


def _peak(frame: av.AudioFrame) -> float:
    return float(np.abs(frame.to_ndarray()).max(initial=0.0))


def _louder(frames: list[av.AudioFrame], gain: float) -> Iterator[av.AudioFrame]:
    for frame in frames:
        if gain == 1.0:
            yield frame
            continue
        louder = av.AudioFrame.from_ndarray(
            (frame.to_ndarray() * gain).astype(np.float32), format="fltp", layout="stereo"
        )
        louder.sample_rate, louder.pts, louder.time_base = frame.sample_rate, frame.pts, frame.time_base
        yield louder


def finish(filmed: bytes, to: Path, title: str, note: str) -> Reel:
    """An MP4 with H.264 pictures and AAC sound. `note` says in the file itself who made it."""
    try:
        gain = _gain(filmed)
        with (
            av.open(io.BytesIO(filmed), "r") as source,
            av.open(str(to), "w", options={"movflags": "+faststart"}) as target,
        ):
            target.metadata.update({"title": title, "comment": note})
            seen = source.streams.video[0]
            shown = target.add_stream("libx264", rate=seen.average_rate or 24)
            picture = shown.codec_context
            picture.width, picture.height = seen.codec_context.width, seen.codec_context.height
            picture.pix_fmt = "yuv420p"
            picture.options = {"crf": "15", "preset": "medium"}
            heard = source.streams.audio[0] if source.streams.audio else None
            spoken = target.add_stream("aac", rate=48_000) if heard is not None else None
            if spoken is not None:
                spoken.codec_context.bit_rate = 192_000
                spoken.codec_context.layout = "stereo"
            even = AudioResampler(format="fltp", layout="stereo", rate=48_000)
            for packet in source.demux([s for s in (seen, heard) if s is not None]):
                for frame in packet.decode():
                    if isinstance(frame, av.VideoFrame):
                        frame.pict_type = av.video.frame.PictureType.NONE
                        target.mux(shown.encode(frame))
                    elif isinstance(frame, av.AudioFrame) and spoken is not None:
                        for piece in _louder(even.resample(frame), gain):
                            target.mux(spoken.encode(piece))
            target.mux(shown.encode(None))
            if spoken is not None:
                for piece in _louder(even.resample(None), gain):
                    target.mux(spoken.encode(piece))
                target.mux(spoken.encode(None))
    except (av.FFmpegError, IndexError, OSError, ValueError) as e:
        raise ReelError(f"the video could not be put together ({type(e).__name__})") from e
    return look(to)


def look(path: Path) -> Reel:
    """Opens the finished file again and reads it to its end: what plays here plays elsewhere too."""
    try:
        with av.open(str(path), "r") as source:
            seen = source.streams.video[0]
            frames = sum(1 for _ in source.decode(seen))
            rate = float(seen.average_rate or 24)
            width, height = seen.codec_context.width, seen.codec_context.height
            sound = bool(source.streams.audio)
    except (av.FFmpegError, IndexError, OSError) as e:
        raise ReelError("the video did not open again") from e
    if not frames:
        raise ReelError("the video is empty")
    return Reel(frames / rate, width, height, sound)

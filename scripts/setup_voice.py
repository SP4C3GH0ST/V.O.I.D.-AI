"""Download the speech, voice-recognition and speech-recognition models. The first two are checked against pinned
hashes; the Whisper models come from Hugging Face, which checks each file it downloads."""

from __future__ import annotations

import hashlib
import os
import urllib.request
from pathlib import Path

from void.settings import get_settings
from void.voice import spotter
from void.voice.voiceprint import MODEL_FILE

BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = {
    "kokoro-v1.0.onnx": "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}
# CAM++ from the 3D-Speaker project, as published by sherpa-onnx (the tag is spelled like this upstream).
SPEAKER_URL = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/"
    "3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx"
)
SPEAKER_HASH = "98daf9bcf1c8abf3db374fec4c27a5eda7c58705bb3f180d057b085a72a88bb5"


def digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def main() -> None:
    settings = get_settings()
    wanted = [(settings.tts_root / name, BASE + name, expected) for name, expected in FILES.items()]
    wanted.append((settings.speaker_root / MODEL_FILE, SPEAKER_URL, SPEAKER_HASH))
    for target, url, expected in wanted:
        name = target.name
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            print(f"downloading {name} ...")
            part = target.with_suffix(".part")
            urllib.request.urlretrieve(url, part)  # noqa: S310
            if digest(part) != expected:
                part.unlink()
                raise SystemExit(f"{name}: downloaded file does not match the pinned hash")
            os.replace(part, target)
        elif digest(target) != expected:
            raise SystemExit(f"{name}: file on disk does not match the pinned hash")
        print(f"{name}: ok")
    for name in (settings.asr_model, settings.asr_low_power_model, spotter.MODEL):
        fetch_whisper(name, settings.asr_root)


def fetch_whisper(name: str, root: Path) -> None:
    """Fetch a speech-recognition model now, so the first spoken sentence does not wait for it."""
    from faster_whisper.utils import download_model

    root.mkdir(parents=True, exist_ok=True)
    try:
        download_model(name, local_files_only=True, cache_dir=str(root))
    except Exception:
        print(f"downloading whisper {name} ...")
        download_model(name, cache_dir=str(root))
    print(f"whisper {name}: ok")


if __name__ == "__main__":
    main()

"""Phase 3 local voice: Windows SAPI speech out, faster-whisper speech in. Nothing leaves the PC."""

from void.voice.asr import Recorder, asr_available, device_name, transcribe_samples, transcribe_wav
from void.voice.tts import Speaker, speak_to_wav

__all__ = [
    "Recorder",
    "Speaker",
    "asr_available",
    "device_name",
    "speak_to_wav",
    "transcribe_samples",
    "transcribe_wav",
]

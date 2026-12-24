"""Phase 3 local voice: Kokoro or Windows speech out, faster-whisper speech in. Nothing leaves the PC."""

from void.voice.asr import (
    Recorder,
    asr_available,
    device_name,
    transcribe_samples,
    transcribe_wav,
    transcribe_words,
    voice_in,
    wait_for_turn,
    warm_up,
)
from void.voice.barge import interruption, unfinished, without_echo
from void.voice.echo import EchoPath
from void.voice.mouth import MOUTH_FPS
from void.voice.tts import Speaker, speak_to_wav

__all__ = [
    "MOUTH_FPS",
    "EchoPath",
    "Recorder",
    "Speaker",
    "asr_available",
    "device_name",
    "interruption",
    "speak_to_wav",
    "transcribe_samples",
    "transcribe_wav",
    "transcribe_words",
    "unfinished",
    "voice_in",
    "wait_for_turn",
    "warm_up",
    "without_echo",
]

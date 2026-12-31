"""Phase 3 local voice: Kokoro or Windows speech out, faster-whisper speech in. Nothing leaves the PC."""

from void.voice.asr import (
    Recorder,
    asr_available,
    device_name,
    release_gpu,
    spare_gpu,
    transcribe_samples,
    transcribe_wav,
    transcribe_words,
    voice_in,
    wait_for_turn,
    warm_up,
)
from void.voice.barge import TalkingOver, answer_to, interruption, unfinished, without_echo
from void.voice.echo import EchoPath
from void.voice.mouth import MOUTH_FPS
from void.voice.tts import Speaker, speak_to_wav
from void.voice.voiceprint import MODEL_FILE, VoiceProfile, VoicesTooAlike, learn, speech_only, speech_spans

__all__ = [
    "MODEL_FILE",
    "MOUTH_FPS",
    "EchoPath",
    "Recorder",
    "Speaker",
    "TalkingOver",
    "VoiceProfile",
    "VoicesTooAlike",
    "answer_to",
    "asr_available",
    "device_name",
    "interruption",
    "learn",
    "release_gpu",
    "spare_gpu",
    "speak_to_wav",
    "speech_only",
    "speech_spans",
    "transcribe_samples",
    "transcribe_wav",
    "transcribe_words",
    "unfinished",
    "voice_in",
    "wait_for_turn",
    "warm_up",
    "without_echo",
]

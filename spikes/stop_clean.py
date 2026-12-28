"""Which small recognizer setup hears a clean, short "stop" reliably (after ducking)?"""

import time

import numpy as np
from faster_whisper import WhisperModel

from void.settings import Settings
from void.voice.asr import resample_to_16k
from void.voice.tts import synthesize

s = Settings()
clips = []
for voice in ("am_adam", "am_michael", "bm_lewis", "bf_emma", "af_heart"):
    for word in ("Stop.", "Stop!", "Wait.", "Hold on.", "VOID, stop.", "Okay stop."):
        a, r = synthesize(word, s.tts_root, voice)
        a = resample_to_16k(a, r)
        rng = np.random.default_rng(0)
        residual = 0.02 * rng.standard_normal(int(1.6 * 16000)).astype(np.float32)
        at = int(0.4 * 16000)
        mix = residual.copy()
        mix[at : at + len(a)] += a[: len(mix) - at] * 0.3
        clips.append((voice, word, mix))

for name, kw in [
    ("tiny.en plain", {}),
    ("tiny.en hot", {"hotwords": "stop wait hold on cancel enough"}),
    ("small.en plain", {}),
    ("small.en hot", {"hotwords": "stop wait hold on cancel enough"}),
]:
    model = WhisperModel(
        name.split()[0], device="cpu", compute_type="int8", cpu_threads=4, download_root=str(s.asr_root),
        local_files_only=True,
    )
    hits, total_ms = 0, 0.0
    for voice, word, mix in clips:
        peak = float(np.max(np.abs(mix)))
        t = time.perf_counter()
        segs, _ = model.transcribe(
            mix * (0.9 / peak), beam_size=1, language="en", vad_filter=False, condition_on_previous_text=False,
            without_timestamps=True, temperature=0.0, **kw,
        )
        text = " ".join(x.text for x in segs).lower()
        total_ms += (time.perf_counter() - t) * 1000
        want = [w for w in ("stop", "wait", "hold") if w in word.lower()][0]
        ok = want in text
        hits += ok
        if not ok:
            print(f"  miss {name}: {voice} {word!r} -> {text!r}")
    print(f"{name:16s} {hits}/{len(clips)}  avg {total_ms / len(clips):.0f}ms")

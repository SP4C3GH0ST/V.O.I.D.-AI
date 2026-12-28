"""Offline check: does the stop listener hear a quiet "stop" under V.O.I.D.'s loud voice?"""

import time

import numpy as np

from void.settings import Settings
from void.voice import spotter
from void.voice.asr import resample_to_16k
from void.voice.barge import interruption
from void.voice.tts import synthesize

s = Settings()
said = (
    "I have successfully navigated to the search results for the series, and the browser is now focused on the "
    "page where you can select the specific episode you wish to view."
)
echo, rate = synthesize(said, s.tts_root, s.tts_voice)
echo = resample_to_16k(echo, rate)
rng = np.random.default_rng(1)
results = []
for voice in ("am_adam", "am_michael", "bm_lewis"):
    for word in ("Stop.", "Stop!", "Wait.", "Hold on."):
        owner, r = synthesize(word, s.tts_root, voice)
        owner = resample_to_16k(owner, r)
        for rel_db in (-99, 12, 6, 0):
            # Echo after cancellation sits ~12 dB under the mic; owner at rel_db under the echo.
            residual = echo * 10 ** (-12 / 20) * (0.0 if rel_db == -99 else 1.0)
            rel_db = 0 if rel_db == -99 else rel_db
            at = int(3.0 * 16000)
            mix = residual[: at + 24000].copy()
            piece = owner * 10 ** (-12 / 20) * 10 ** (rel_db / 20)
            mix[at : at + len(piece)] += piece
            mix += 0.002 * rng.standard_normal(len(mix)).astype(np.float32)
            window = mix[: at + len(piece) + 4000]
            t = time.perf_counter()
            heard = spotter.listen(s.asr_root, window).result()
            ms = (time.perf_counter() - t) * 1000
            hit = interruption(heard, said)
            ok = hit is not None and hit[1]
            results.append(ok)
            print(f"{voice:10s} {word:9s} {rel_db:4d} dB  {'STOP' if ok else '----'}  {ms:4.0f}ms  {heard}")
# False-positive check: echo alone must never stop.
fp = 0
for start in range(0, len(echo) - 24000, 8000):
    heard = spotter.listen(s.asr_root, echo[start : start + 24000] * 0.25).result()
    if (h := interruption(heard, said)) is not None and h[1]:
        fp += 1
        print("FALSE STOP on echo:", heard)
print(f"hit rate {sum(results)}/{len(results)}, false stops on echo: {fp}")

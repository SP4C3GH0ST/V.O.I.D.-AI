"""The live stop listener on the main GPU model: loads it like the app does, then reads a clean "stop"."""

import time

import numpy as np

from void.settings import Settings
from void.voice import asr, spotter
from void.voice.asr import resample_to_16k
from void.voice.barge import interruption
from void.voice.tts import synthesize

s = Settings()
asr.warm_up(s.asr_root, s.asr_model).result()
print("main model on GPU:", spotter.on_gpu())
a, r = synthesize("Stop.", s.tts_root, "am_michael")
clip = np.concatenate([np.zeros(8000, np.float32), resample_to_16k(a, r) * 0.3, np.zeros(4000, np.float32)])
for _ in range(3):
    t = time.perf_counter()
    heard = spotter.listen(s.asr_root, clip).result()
    print(f"{(time.perf_counter() - t) * 1000:.0f} ms", heard, interruption(heard, "the weather looks dry"))

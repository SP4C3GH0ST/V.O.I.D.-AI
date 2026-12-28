"""Hotwords make the spotter keen on "stop": check V.O.I.D.'s own echo never sounds like an order."""

import numpy as np

from void.settings import Settings
from void.voice import spotter
from void.voice.asr import resample_to_16k
from void.voice.barge import interruption
from void.voice.echo import BLOCK, RATE, EchoPath
from void.voice.tts import synthesize

s = Settings()
lines = [
    "I'll stop by the store page and check whether the game is still on sale before you buy it.",
    "Wait a moment while the search results load; the page is still loading the posters.",
    "Hold on, the browser shows a subscribe button, and I will not press anything that charges you.",
    "Cancel culture is a phrase people use online, and opinions about it differ quite a lot.",
    "The download finished. Your files are in the Downloads folder, sorted by date as usual.",
    "Quiet hours begin at ten; I will keep notifications silent until then, as you asked.",
]
rng = np.random.default_rng(5)
rir = np.zeros(int(0.12 * RATE), dtype=np.float32)
rir[int(0.004 * RATE)] = 1.0
tail = rng.standard_normal(len(rir) - int(0.006 * RATE)).astype(np.float32)
rir[int(0.006 * RATE) :] += 0.25 * tail * np.exp(-np.arange(len(tail)) / (0.03 * RATE))

looks = falses = 0
for said in lines:
    reply, r = synthesize(said, s.tts_root, s.tts_voice)
    reply = resample_to_16k(reply, r)
    for late, level in ((0.05, 0.45), (0.35, 0.8)):
        echo = np.tanh(2.2 * np.convolve(reply, rir)[: len(reply)]) / 2.2
        mic = np.zeros(len(reply) + RATE // 2, dtype=np.float32)
        st = int(late * RATE)
        mic[st : st + len(echo)] += level * echo[: len(mic) - st]
        mic += 0.003 * rng.standard_normal(len(mic)).astype(np.float32)
        path = EchoPath()
        path.played(reply, RATE, 100.0)
        soft = np.concatenate(
            [path.clean_both(mic[i : i + BLOCK], 100 + (i + BLOCK) / RATE)[1] for i in range(0, len(mic) - BLOCK, BLOCK)]
        )
        for end in range(RATE, len(soft), RATE // 4):
            heard = spotter.listen(s.asr_root, soft[:end]).result()
            looks += 1
            hit = interruption(heard, said) if heard else None
            if hit is not None and hit[1] is True:
                falses += 1
                print("FALSE STOP:", said[:40], "|", " ".join(w for w, *_ in heard))
print(f"{falses} false orders in {looks} looks")

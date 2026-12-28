"""Second reply through the same EchoPath (no reset between turns) vs. a fresh one, and the lead time."""

import sys

import numpy as np

from void.settings import Settings
from void.voice import echo as echo_mod
from void.voice.asr import resample_to_16k
from void.voice.echo import BLOCK, RATE, EchoPath
from void.voice.tts import synthesize

s = Settings()
rng = np.random.default_rng(2)
rir = np.zeros(int(0.12 * RATE), dtype=np.float32)
rir[int(0.004 * RATE)] = 1.0
tail = rng.standard_normal(len(rir) - int(0.006 * RATE)).astype(np.float32)
rir[int(0.006 * RATE) :] += 0.25 * tail * np.exp(-np.arange(len(tail)) / (0.03 * RATE))


def tts(text: str) -> np.ndarray:
    a, r = synthesize(text, s.tts_root, s.tts_voice)
    return resample_to_16k(a, r)


first = tts(
    "Here is what I found about the race this weekend. The weather looks dry on Saturday, but rain is likely on "
    "Sunday afternoon, which could change the tyre strategy for most of the teams on the grid."
)
second = tts(
    "The film runs for two hours and twelve minutes. It is available in high definition, and the second part "
    "follows straight after, if you want to keep watching tonight."
)
LATE = int(0.40 * RATE)


def mic_for(reply: np.ndarray) -> np.ndarray:
    e = np.tanh(2.2 * np.convolve(reply, rir)[: len(reply)]) / 2.2
    mic = np.zeros(len(reply) + RATE, dtype=np.float32)
    mic[LATE : LATE + len(e)] += 0.45 * e[: len(mic) - LATE]
    return mic + 0.003 * rng.standard_normal(len(mic)).astype(np.float32)


def db(x: np.ndarray) -> float:
    return 10 * np.log10(float(np.mean(x**2)) + 1e-12)


def play(path: EchoPath, reply: np.ndarray, at: float) -> np.ndarray:
    mic = mic_for(reply)
    path.played(reply, RATE, at)
    return np.concatenate(
        [path.clean_both(mic[i : i + BLOCK], at + (i + BLOCK) / RATE)[1] for i in range(0, len(mic) - BLOCK, BLOCK)]
    ), mic


for lead in (0.06, 0.02):
    echo_mod.LEAD_S = lead
    for reset in (True, False):
        path = EchoPath()
        out1, mic1 = play(path, first, 100.0)
        if reset:
            path.start()
        # A few seconds of silence between the replies, as in a conversation.
        quiet = 0.003 * rng.standard_normal(3 * RATE).astype(np.float32)
        t0 = 100.0 + len(mic1) / RATE
        for i in range(0, len(quiet) - BLOCK, BLOCK):
            path.clean_both(quiet[i : i + BLOCK], t0 + (i + BLOCK) / RATE)
        out2, mic2 = play(path, second, t0 + 3.0)
        rows = [f"{db(out2[int(t * RATE):int((t + 1) * RATE)]) - db(mic2[int(t * RATE):int((t + 1) * RATE)]):+.0f}"
                for t in range(0, 6)]
        print(f"lead {lead * 1000:.0f} ms, {'reset' if reset else 'kept '} between replies: second reply, echo removed "
              f"per second (dB) {' '.join(rows)}", flush=True)
sys.exit(0)

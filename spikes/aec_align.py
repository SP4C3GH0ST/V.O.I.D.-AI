"""Echo left over time: V.O.I.D.'s EchoPath vs. the same canceller with the reference lined up by hand."""

import numpy as np
from pywebrtc_audio import AudioProcessor

from void.settings import Settings
from void.voice.asr import resample_to_16k
from void.voice.echo import BLOCK, RATE, EchoPath
from void.voice.tts import synthesize

s = Settings()
rng = np.random.default_rng(2)
rir = np.zeros(int(0.12 * RATE), dtype=np.float32)
rir[int(0.004 * RATE)] = 1.0
tail = rng.standard_normal(len(rir) - int(0.006 * RATE)).astype(np.float32)
rir[int(0.006 * RATE) :] += 0.25 * tail * np.exp(-np.arange(len(tail)) / (0.03 * RATE))
a, r = synthesize(
    "Here is what I found about the race this weekend. The weather looks dry on Saturday, but rain is likely on "
    "Sunday afternoon, which could change the tyre strategy for most of the teams on the grid. Qualifying starts at "
    "three in the afternoon local time, and the race itself begins at two on Sunday.",
    s.tts_root,
    s.tts_voice,
)
reply = resample_to_16k(a, r)


def db(x: np.ndarray) -> float:
    return 10 * np.log10(float(np.mean(x**2)) + 1e-12)


for late_s in (0.05, 0.35, 0.45):
    LATE = int(late_s * RATE)
    echo = np.tanh(2.2 * np.convolve(reply, rir)[: len(reply)]) / 2.2
    mic = np.zeros(len(reply) + RATE, dtype=np.float32)
    mic[LATE : LATE + len(echo)] += 0.45 * echo[: len(mic) - LATE]
    mic += 0.003 * rng.standard_normal(len(mic)).astype(np.float32)

    path = EchoPath()
    path.played(reply, RATE, 100.0)
    ours = np.concatenate(
        [path.clean_both(mic[i : i + BLOCK], 100 + (i + BLOCK) / RATE)[1] for i in range(0, len(mic) - BLOCK, BLOCK)]
    )
    found_late = path._late

    p = AudioProcessor(sample_rate=RATE, echo_cancellation=True, noise_suppression=True)
    far_all = np.zeros(len(mic) + RATE, dtype=np.float32)
    far_all[: len(reply)] = reply
    hand = []
    for i in range(0, len(mic) - BLOCK, BLOCK):
        j = i - LATE + int(0.02 * RATE)
        far = far_all[j : j + BLOCK] if j >= 0 else np.zeros(BLOCK, np.float32)
        hand.append(np.asarray(p.process(mic[i : i + BLOCK].copy(), far.copy()), dtype=np.float32))
    hand = np.concatenate(hand)

    print(f"\nspeaker {late_s * 1000:.0f} ms late; EchoPath found {found_late * 1000:.0f} ms (+{60} ms lead)")
    for t in np.arange(0.0, len(reply) / RATE, 1.0):
        sl = slice(int(t * RATE), int((t + 1) * RATE))
        print(
            f"  {t:4.1f}s mic {db(mic[sl]):6.1f} dB | EchoPath left {db(ours[sl]):6.1f} | lined up by hand {db(hand[sl]):6.1f}"
        )

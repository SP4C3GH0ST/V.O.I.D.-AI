"""How much of the owner's voice survives WebRTC while V.O.I.D. talks (double-talk), per processing choice."""

import numpy as np
from pywebrtc_audio import AudioProcessor

from void.settings import Settings
from void.voice.asr import resample_to_16k
from void.voice.echo import BLOCK, RATE
from void.voice.tts import synthesize

s = Settings()
rng = np.random.default_rng(2)
rir = np.zeros(int(0.12 * RATE), dtype=np.float32)
rir[int(0.004 * RATE)] = 1.0
tail = rng.standard_normal(len(rir) - int(0.006 * RATE)).astype(np.float32)
rir[int(0.006 * RATE) :] += 0.25 * tail * np.exp(-np.arange(len(tail)) / (0.03 * RATE))


def tts(text: str, voice: str) -> np.ndarray:
    a, r = synthesize(text, s.tts_root, voice)
    return resample_to_16k(a, r)


reply = tts(
    "Here is what I found about the race this weekend. The weather looks dry on Saturday, but rain is likely on "
    "Sunday afternoon, which could change the tyre strategy for most of the teams on the grid.",
    s.tts_voice,
)
owner = tts("Stop. Wait, hold on, stop it.", "am_michael")
LATE = int(0.35 * RATE)
echo = np.tanh(2.2 * np.convolve(reply, rir)[: len(reply)]) / 2.2
base = np.zeros(len(reply) + RATE, dtype=np.float32)
base[LATE : LATE + len(echo)] += 0.45 * echo[: len(base) - LATE]
noise = 0.003 * rng.standard_normal(len(base)).astype(np.float32)
far_all = np.zeros(len(base), dtype=np.float32)
far_all[: len(reply)] = reply
AT = int(4 * RATE)


def run(mic: np.ndarray, **kw: object) -> np.ndarray:
    p = AudioProcessor(sample_rate=RATE, **kw)
    out = []
    for i in range(0, len(mic) - BLOCK, BLOCK):
        far = np.zeros(BLOCK, dtype=np.float32)
        j = i - LATE + int(0.06 * RATE)
        if 0 <= j < len(far_all) - BLOCK:
            far = far_all[j : j + BLOCK]
        out.append(np.asarray(p.process(mic[i : i + BLOCK].copy(), far.copy()), dtype=np.float32))
    return np.concatenate(out)


def db(x: np.ndarray) -> float:
    return 10 * np.log10(float(np.mean(x**2)) + 1e-12)


for owner_db in (-6.0, -12.0, -18.0):
    loud = float(np.sqrt(np.mean((0.45 * echo) ** 2)))
    g = loud * 10 ** (owner_db / 20) / float(np.sqrt(np.mean(owner[np.abs(owner) > 0.01] ** 2)))
    own = np.zeros_like(base)
    own[AT : AT + len(owner)] = g * owner
    region = slice(AT, AT + len(owner))
    print(f"\nowner {owner_db:+.0f} dB under raw echo: in mic owner {db(own[region]):.1f} dB, echo {db(base[region]):.1f} dB")
    for name, kw in (
        ("AEC+NS (now)", {"echo_cancellation": True, "noise_suppression": True}),
        ("AEC only", {"echo_cancellation": True}),
    ):
        mixed = run(base + own + noise, **kw)
        alone = run(base + noise, **kw)
        n = min(len(mixed), len(alone))
        owner_left = mixed[:n] - alone[:n]
        r = slice(AT, min(n, AT + len(owner)))
        print(
            f"  {name:13s} owner kept {db(owner_left[r]) - db(own[r]):+.1f} dB | echo left {db(alone[r]):.1f} dB "
            f"| owner-to-echo after {db(owner_left[r]) - db(alone[r]):+.1f} dB (before {db(own[r]) - db(base[r]):+.1f})"
        )

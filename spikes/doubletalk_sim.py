"""Simulated room through the real WebRTC canceller: does the owner's "stop" stand out over V.O.I.D.'s echo?

Prints the out/in energy ratio over time and what the spotter hears in the soft stream.
"""

import numpy as np

from void.settings import Settings
from void.voice import spotter
from void.voice.asr import resample_to_16k
from void.voice.barge import interruption
from void.voice.echo import BLOCK, RATE, EchoPath
from void.voice.tts import synthesize

s = Settings()
said = (
    "I have successfully navigated to the search results for the series, and the browser is now focused on the "
    "page where you can select the specific episode you wish to view. It appears we are one click away."
)
reply, r = synthesize(said, s.tts_root, s.tts_voice)
reply = resample_to_16k(reply, r)
stop, r2 = synthesize("Stop.", s.tts_root, "am_michael")
stop = resample_to_16k(stop, r2)

rir = np.zeros(int(0.12 * RATE), dtype=np.float32)
rng = np.random.default_rng(3)
rir[int(0.004 * RATE)] = 1.0
tail = rng.standard_normal(len(rir) - int(0.006 * RATE)).astype(np.float32)
rir[int(0.006 * RATE) :] += 0.25 * tail * np.exp(-np.arange(len(tail)) / (0.03 * RATE))

for owner_db in (-6.0, -12.0, -18.0):
    late = 0.35  # Bluetooth-ish delay
    total = len(reply) + int(2 * RATE)
    mic = np.zeros(total, dtype=np.float32)
    echo = np.convolve(reply, rir)[: len(reply)]
    echo = np.tanh(2.2 * echo) / 2.2  # small speaker distortion
    start = int(late * RATE)
    mic[start : start + len(echo)] += 0.45 * echo[: total - start]  # about -13 dB at the mic, like the logs
    at = int(4.0 * RATE)
    loud_echo = float(np.sqrt(np.mean((0.45 * echo) ** 2)))
    gain = loud_echo * 10 ** (owner_db / 20) / float(np.sqrt(np.mean(stop[np.abs(stop) > 0.01] ** 2)))
    mic[at : at + len(stop)] += gain * stop
    mic += 0.003 * rng.standard_normal(total).astype(np.float32)

    path = EchoPath()
    path.played(reply, RATE, 100.0)
    soft_parts, ratios = [], []
    for i in range(0, total - BLOCK, BLOCK):
        g, soft = path.clean_both(mic[i : i + BLOCK], 100 + (i + BLOCK) / RATE)
        soft_parts.append(soft)
        ratios.append(path.talk_over() if hasattr(path, "talk_over") else 0.0)
    soft = np.concatenate(soft_parts)
    rms = lambda x: 20 * np.log10(float(np.sqrt(np.mean(x**2))) + 1e-9)  # noqa: E731
    print(f"\nowner {owner_db:+.0f} dB vs raw echo | mic {rms(mic[RATE:at]):.0f} dB, after AEC "
          f"{rms(soft[RATE:at]):.0f} dB, owner region after AEC {rms(soft[at:at+len(stop)]):.0f} dB")
    t = np.arange(len(ratios)) * BLOCK / RATE
    arr = np.array(ratios)
    owner_sel = (t >= at / RATE) & (t < at / RATE + len(stop) / RATE)
    other = (t > 1.0) & ~owner_sel & (t < len(reply) / RATE)
    for thr in (3, 4, 6):
        # A trigger = 3 looks in a row above thr (looks every 2 blocks = 40 ms).
        looks = arr[::2] > thr
        runs = np.convolve(looks.astype(int), np.ones(3, dtype=int), "same") >= 3
        tt = t[::2]
        own = runs[(tt >= at / RATE) & (tt < at / RATE + len(stop) / RATE)].any()
        false = runs[(tt > 1.0) & ~((tt >= at / RATE) & (tt < at / RATE + len(stop) / RATE)) & (tt < len(reply) / RATE)].mean()
        print(f"  thr {thr}: owner caught={own}, false-trigger fraction={false:.3f}")
    print(f"  median outside={np.median(arr[other]):.2f} p95 outside={np.percentile(arr[other], 95):.2f} "
          f"max in owner={arr[owner_sel].max():.2f}")
    window = soft[: at + len(stop) + int(0.25 * RATE)]
    heard = spotter.listen(s.asr_root, window).result()
    print("  spotter:", heard, "->", interruption(heard, said))

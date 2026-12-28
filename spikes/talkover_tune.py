"""Talk-over detector tuning: owner caught (any phrase, any level) vs. false pauses per minute of V.O.I.D. alone."""

import numpy as np

from void.settings import Settings
from void.voice.asr import resample_to_16k
from void.voice.echo import BLOCK, RATE, EchoPath
from void.voice.tts import synthesize

s = Settings()
rng = np.random.default_rng(7)


def make_rir() -> np.ndarray:
    rir = np.zeros(int(0.15 * RATE), dtype=np.float32)
    rir[int(0.004 * RATE)] = 1.0
    tail = rng.standard_normal(len(rir) - int(0.006 * RATE)).astype(np.float32)
    rir[int(0.006 * RATE) :] += 0.3 * tail * np.exp(-np.arange(len(tail)) / (rng.uniform(0.02, 0.05) * RATE))
    return rir


def tts(text: str, voice: str) -> np.ndarray:
    a, r = synthesize(text, s.tts_root, voice)
    return resample_to_16k(a, r)


def run(reply: np.ndarray, owner: np.ndarray | None, at_s: float, db: float, late: float, drive: float):
    rir = make_rir()
    e = np.tanh(drive * np.convolve(reply, rir)[: len(reply)]) / drive
    mic = np.zeros(len(reply) + RATE, dtype=np.float32)
    st = int(late * RATE)
    mic[st : st + len(e)] += 0.45 * e[: len(mic) - st]
    if owner is not None:
        loud = float(np.sqrt(np.mean((0.45 * e) ** 2)))
        g = loud * 10 ** (db / 20) / float(np.sqrt(np.mean(owner[np.abs(owner) > 0.01] ** 2)))
        at = int(at_s * RATE)
        mic[at : at + len(owner)] += g * owner[: len(mic) - at]
    mic += 0.003 * rng.standard_normal(len(mic)).astype(np.float32)
    path = EchoPath()
    path.played(reply, RATE, 100.0)
    over = []
    for i in range(0, len(mic) - BLOCK, BLOCK):
        path.clean_both(mic[i : i + BLOCK], 100 + (i + BLOCK) / RATE)
        over.append(path.talk_over())
    return np.array(over), len(reply) / RATE


replies = [
    tts(t, s.tts_voice)
    for t in (
        "Here is what I found about the race this weekend. The weather looks dry on Saturday, but rain is likely on "
        "Sunday afternoon, which could change the tyre strategy for most of the teams on the grid.",
        "I'll stop by the store page and check whether the game is still on sale before you buy it. Hold on, the "
        "browser shows a subscribe button, and I will not press anything that charges you.",
        "The film runs for two hours and twelve minutes, and it is available in high definition. Quiet hours begin "
        "at ten; I will keep notifications silent until then, as you asked.",
        "Searching for Harry Potter on JioHotstar now. The results show the eight films and the official podcast, "
        "but no series episodes yet. Opening the first film will need a subscription.",
    )
]
owners = [tts(w, v) for w in ("Stop.", "Wait.", "Hold on.", "Void, stop.", "No, the other one.")
          for v in ("am_michael", "bm_george", "am_adam", "af_heart")]

echo_only = []
for r in replies:
    for late, drive in ((0.05, 1.0), (0.4, 2.2), (0.45, 1.5)):
        echo_only.append(run(r, None, 0, 0, late, drive))
owner_runs = []
for k, o in enumerate(owners):
    for db in (-6.0, -12.0, -18.0):
        r = replies[k % len(replies)]
        at = float(rng.uniform(1.0, len(r) / RATE - 1.5))
        late, drive = ((0.05, 1.0), (0.4, 2.2), (0.45, 1.5))[k % 3]
        over, _ = run(r, o, at, db, late, drive)
        owner_runs.append((db, over, at, at + len(o) / RATE))

grace = int(0.5 * RATE / BLOCK)
for thr in (4.0, 6.0, 8.0, 12.0):
    for n in (4, 6, 8):
        events, minutes = 0, 0.0
        for over, dur in echo_only:
            hot = over[grace:] > thr
            run_len, fired = 0, 0
            for h in hot:
                run_len = run_len + 1 if h else 0
                if run_len == n:
                    fired += 1
            events += fired
            minutes += dur / 60
        caught = {-6.0: 0, -12.0: 0, -18.0: 0}
        delays = []
        for db, over, a, b in owner_runs:
            hot = over > thr
            run_len = 0
            for i, h in enumerate(hot):
                run_len = run_len + 1 if h else 0
                t = i * BLOCK / RATE
                if run_len == n and a - 0.1 <= t <= b + 0.5:
                    caught[db] += 1
                    delays.append(t - a)
                    break
        total = sum(caught.values())
        print(f"thr {thr:4.1f} n {n} ({n * 20} ms): owner {total}/{len(owner_runs)} {caught} "
              f"onset->pause {np.median(delays) if delays else float('nan'):.2f}s | false pauses {events / minutes:.1f}/min",
              flush=True)

"""Spotter variants over the real canceller: owner orders heard under echo vs. orders faked by echo alone."""

import sys

import numpy as np

from void.settings import Settings
from void.voice import spotter
from void.voice.asr import resample_to_16k
from void.voice.barge import interruption
from void.voice.echo import BLOCK, RATE, EchoPath
from void.voice.tts import synthesize

s = Settings()
rng = np.random.default_rng(5)
rir = np.zeros(int(0.12 * RATE), dtype=np.float32)
rir[int(0.004 * RATE)] = 1.0
tail = rng.standard_normal(len(rir) - int(0.006 * RATE)).astype(np.float32)
rir[int(0.006 * RATE) :] += 0.25 * tail * np.exp(-np.arange(len(tail)) / (0.03 * RATE))


def tts(text: str, voice: str) -> np.ndarray:
    a, r = synthesize(text, s.tts_root, voice)
    return resample_to_16k(a, r)


def room(reply: np.ndarray, late: float, level: float, extra: int) -> tuple[np.ndarray, float]:
    echo = np.tanh(2.2 * np.convolve(reply, rir)[: len(reply)]) / 2.2
    mic = np.zeros(len(reply) + extra, dtype=np.float32)
    st = int(late * RATE)
    mic[st : st + len(echo)] += level * echo[: len(mic) - st]
    mic += 0.003 * rng.standard_normal(len(mic)).astype(np.float32)
    return mic, float(np.sqrt(np.mean((level * echo) ** 2)))


def cancel(reply: np.ndarray, mic: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    path = EchoPath()
    path.played(reply, RATE, 100.0)
    parts, over = [], []
    for i in range(0, len(mic) - BLOCK, BLOCK):
        parts.append(path.clean_both(mic[i : i + BLOCK], 100 + (i + BLOCK) / RATE)[1])
        over.append(path.talk_over())
    return np.concatenate(parts), np.repeat(np.array(over), BLOCK)


def gate(over: np.ndarray, end: int) -> float:
    return float(np.max(over[max(0, end - int(1.6 * RATE)) : end], initial=0.0))


said = (
    "I have navigated to the search results for the series, and the browser is now focused on the page where you "
    "can select the episode you wish to view. It appears we are one click away from playback starting."
)
reply = tts(said, s.tts_voice)
orders = {w: [tts(w, v) for v in ("am_michael", "bm_george")] for w in ("Stop.", "Wait.", "Hold on.", "Stop it.")}
false_lines = [
    "I'll stop by the store page and check whether the game is still on sale before you buy it.",
    "Hold on, the browser shows a subscribe button, and I will not press anything that charges you.",
    "Quiet hours begin at ten; I will keep notifications silent until then, as you asked.",
    "Cancel culture is a phrase people use online, and opinions about it differ quite a lot.",
]
false_soft = []
for line in false_lines:
    r = tts(line, s.tts_voice)
    for late, level in ((0.05, 0.45), (0.35, 0.8)):
        mic, _ = room(r, late, level, RATE // 2)
        false_soft.append((line, cancel(r, mic)))

hit_soft = []
for word, clips in orders.items():
    for clip in clips:
        for db in (-6.0, -12.0, -18.0):
            for onset in (3.0, 6.0):
                mic, loud = room(reply, 0.35, 0.45, RATE)
                g = loud * 10 ** (db / 20) / float(np.sqrt(np.mean(clip[np.abs(clip) > 0.01] ** 2)))
                at = int(onset * RATE)
                mic[at : at + len(clip)] += g * clip
                hit_soft.append((word, db, cancel(reply, mic), at + len(clip)))

import time

HOT = "stop wait hold on cancel enough quiet"
variants = [(m, d, h) for m, d in (("tiny.en", "cpu"), ("small.en", "cuda"), ("distil-large-v3", "cuda"),
                                     ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", "cuda"))
            for h in (None, HOT)]
only = sys.argv[1:]
for model, device, hot in variants:
    if only and not any(o in model for o in only):
        continue
    spotter.MODEL, spotter.DEVICE, spotter.HOTWORDS, spotter._model = model, device, hot, None
    spotter.listen(s.asr_root, np.zeros(RATE, dtype=np.float32)).result()
    hits, by_db, gates_hit, took = 0, {}, [], []
    for word, db, (soft, over), end in hit_soft:
        got = False
        for extra in (0.0, 0.25, 0.5):
            e = end + int(extra * RATE)
            t0 = time.perf_counter()
            heard = spotter.listen(s.asr_root, soft[:e]).result()
            took.append(time.perf_counter() - t0)
            h = interruption(heard, said) if heard else None
            if h is not None and h[1] is True:
                got = True
                gates_hit.append(gate(over, e))
                break
        hits += got
        by_db[db] = by_db.get(db, 0) + got
    falses, looks, gates_false = 0, 0, []
    for line, (soft, over) in false_soft:
        for end in range(RATE, len(soft), RATE // 4):
            heard = spotter.listen(s.asr_root, soft[:end]).result()
            looks += 1
            h = interruption(heard, line) if heard else None
            if h is not None and h[1] is True:
                falses += 1
                gates_false.append(gate(over, end))
    print(f"{model[-24:]:24s} {device:4s} hot={'y' if hot else 'n'} hits {hits}/{len(hit_soft)} {by_db} "
          f"false {falses}/{looks} {np.mean(took) * 1000:.0f}ms | gate on hits {sorted(round(g, 1) for g in gates_hit)[:6]}"
          f" gate on falses {sorted(round(g, 1) for g in gates_false)}", flush=True)
sys.exit(0)

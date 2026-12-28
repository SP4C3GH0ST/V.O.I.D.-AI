"""Plain spotters (no hotwords) looking as often as they would live: real orders caught vs. echo-made ones."""

import numpy as np

from void.settings import Settings
from void.voice import spotter
from void.voice.asr import resample_to_16k
from void.voice.barge import interruption
from void.voice.echo import BLOCK, RATE, EchoPath
from void.voice.tts import synthesize

s = Settings()
rng = np.random.default_rng(11)
rir = np.zeros(int(0.12 * RATE), dtype=np.float32)
rir[int(0.004 * RATE)] = 1.0
tail = rng.standard_normal(len(rir) - int(0.006 * RATE)).astype(np.float32)
rir[int(0.006 * RATE) :] += 0.25 * tail * np.exp(-np.arange(len(tail)) / (0.03 * RATE))


def tts(text: str, voice: str) -> np.ndarray:
    a, r = synthesize(text, s.tts_root, voice)
    return resample_to_16k(a, r)


def room(reply: np.ndarray, level: float, extra: int) -> tuple[np.ndarray, float]:
    echo = np.tanh(2.2 * np.convolve(reply, rir)[: len(reply)]) / 2.2
    mic = np.zeros(len(reply) + extra, dtype=np.float32)
    st = int(0.35 * RATE)
    mic[st : st + len(echo)] += level * echo[: len(mic) - st]
    mic += 0.003 * rng.standard_normal(len(mic)).astype(np.float32)
    return mic, float(np.sqrt(np.mean((level * echo) ** 2)))


def cancel(reply: np.ndarray, mic: np.ndarray) -> np.ndarray:
    path = EchoPath()
    path.played(reply, RATE, 100.0)
    return np.concatenate(
        [path.clean_both(mic[i : i + BLOCK], 100 + (i + BLOCK) / RATE)[1] for i in range(0, len(mic) - BLOCK, BLOCK)]
    )


said = (
    "Here is what I found about the race this weekend. The weather looks dry on Saturday, but rain is likely on "
    "Sunday afternoon, which could change the tyre strategy for most of the teams on the grid."
)
reply = tts(said, s.tts_voice)
cases = []
for word in ("Stop.", "Wait.", "Hold on.", "Void, stop.", "Stop it."):
    for voice in ("am_michael", "bm_george", "am_adam"):
        clip = tts(word, voice)
        for db in (-6.0, -12.0, -18.0):
            onset = float(rng.uniform(1.5, 8.0))
            mic, loud = room(reply, 0.45, RATE)
            g = loud * 10 ** (db / 20) / float(np.sqrt(np.mean(clip[np.abs(clip) > 0.01] ** 2)))
            at = int(onset * RATE)
            mic[at : at + len(clip)] += g * clip
            cases.append((db, cancel(reply, mic), at, at + len(clip)))
false_soft = []
for line in (
    "I'll stop by the store page and check whether the game is still on sale before you buy it.",
    "Hold on, the browser shows a subscribe button, and I will not press anything that charges you.",
    "Quiet hours begin at ten; I will keep notifications silent until then, as you asked.",
    "Cancel culture is a phrase people use online, and opinions about it differ quite a lot.",
    "Wait a moment while the search results load; the page is still loading the posters.",
    "Stopping the download now would lose the progress, so I will let it finish in the background.",
):
    r = tts(line, s.tts_voice)
    for level in (0.45, 0.8):
        mic, _ = room(r, level, RATE // 2)
        false_soft.append((line, cancel(r, mic)))

results = {}
for model in ("small.en", "mobiuslabsgmbh/faster-whisper-large-v3-turbo"):
    spotter.MODEL, spotter.DEVICE, spotter.HOTWORDS, spotter._model = model, "cuda", None, None
    step = 0.05 if model == "small.en" else 0.09
    caught = []
    for db, soft, at, end in cases:
        when = None
        t = at + int(0.25 * RATE)
        while t < end + int(0.8 * RATE) and t <= len(soft):
            heard = spotter.listen(s.asr_root, soft[:t]).result()
            h = interruption(heard, said) if heard else None
            if h is not None and h[1] is True:
                when = (t - end) / RATE
                break
            t += int(step * RATE)
        caught.append((db, when))
    falses = looks = 0
    for line, soft in false_soft:
        for t in range(RATE, len(soft), int(step * RATE)):
            heard = spotter.listen(s.asr_root, soft[:t]).result()
            looks += 1
            h = interruption(heard, line) if heard else None
            if h is not None and h[1] is True:
                falses += 1
                print("  FALSE", model[-10:], line[:30], "|", " ".join(w for w, *_ in heard))
    results[model] = caught
    by = {db: sum(1 for d, w in caught if d == db and w is not None) for db in (-6.0, -12.0, -18.0)}
    lat = [w for _, w in caught if w is not None]
    print(f"{model[-24:]:24s} caught {len(lat)}/{len(caught)} {by} after word end median {np.median(lat):+.2f}s "
          f"| false {falses}/{looks}", flush=True)
a, b = results.values()
both = sum(1 for x, y in zip(a, b, strict=True) if x[1] is not None or y[1] is not None)
print(f"either model: {both}/{len(a)}")

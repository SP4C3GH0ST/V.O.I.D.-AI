"""sherpa-onnx keyword spotter on the same simulated room: real orders caught vs. orders made up from echo."""

import os
import time
from pathlib import Path

import numpy as np
import sherpa_onnx

from void.settings import Settings
from void.voice.asr import resample_to_16k
from void.voice.barge import interruption
from void.voice.echo import BLOCK, RATE, EchoPath
from void.voice.tts import synthesize

KWS = Path(os.environ.get("OLLAMA_MODELS", r"C:\ollama-models"), r"kws\sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01")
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
    "Here is what I found about the race this weekend. The weather looks dry on Saturday.",
    "The film runs for two hours and twelve minutes, and it is available in high definition.",
):
    r = tts(line, s.tts_voice)
    for level in (0.45, 0.8):
        mic, _ = room(r, level, RATE // 2)
        false_soft.append((line, cancel(r, mic)))
clean_owner = [tts(w, v) * 0.3 for w in ("Stop.", "Wait.", "Hold on.", "Void, stop.") for v in ("am_michael", "bm_george")]

raw = ["STOP", "WAIT", "HOLD ON", "VOID STOP", "STOP IT", "STOP STOP"]


def spotter(threshold: float, score: float) -> sherpa_onnx.KeywordSpotter:
    import sentencepiece as spm

    sp = spm.SentencePieceProcessor(model_file=str(KWS / "bpe.model"))
    lines = [sp.encode(w, out_type=str) for w in raw]
    path = KWS / "void_keywords.txt"
    path.write_text(
        "\n".join(f"{' '.join(t)} @{w.replace(' ', '_')}" for t, w in zip(lines, raw, strict=True)) + "\n",
        encoding="utf-8",
    )
    return sherpa_onnx.KeywordSpotter(
        tokens=str(KWS / "tokens.txt"),
        encoder=str(KWS / "encoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx"),
        decoder=str(KWS / "decoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx"),
        joiner=str(KWS / "joiner-epoch-12-avg-2-chunk-16-left-64.int8.onnx"),
        keywords_file=str(path),
        num_threads=1,
        keywords_threshold=threshold,
        keywords_score=score,
        num_trailing_blanks=1,
    )


def events(kws: sherpa_onnx.KeywordSpotter, audio: np.ndarray) -> list[tuple[str, float]]:
    stream = kws.create_stream()
    found = []
    step = RATE // 25
    for i in range(0, len(audio), step):
        stream.accept_waveform(RATE, audio[i : i + step])
        while kws.is_ready(stream):
            kws.decode_stream(stream)
            got = kws.get_result(stream)
            if got:
                found.append((got, (i + step) / RATE))
                kws.reset_stream(stream)
    return found


def order(keyword: str, text: str) -> bool:
    h = interruption([(w.lower(), 0.0, 0.0) for w in keyword.split("_")], text)
    return h is not None and h[1] is True


for threshold in (0.15, 0.2, 0.25, 0.3, 0.35):
    for score in (1.0, 1.5, 2.0):
        kws = spotter(threshold, score)
        t0 = time.perf_counter()
        hit, delays, by = 0, [], {-6.0: 0, -12.0: 0, -18.0: 0}
        for db, soft, at, end in cases:
            ok = [t for k, t in events(kws, soft) if at / RATE <= t <= end / RATE + 0.8 and order(k, said)]
            if ok:
                hit += 1
                by[db] += 1
                delays.append(ok[0] - end / RATE)
        falses = []
        secs = 0.0
        for line, soft in false_soft:
            secs += len(soft) / RATE
            falses += [(line[:25], k) for k, _ in events(kws, soft) if order(k, line)]
        for _db, soft, at, end in cases:  # the echo outside the owner's word counts too
            outside = np.concatenate([soft[: max(0, at - RATE // 4)], soft[end + RATE :]])
            secs += len(outside) / RATE
            falses += [("reply", k) for k, _ in events(kws, outside) if order(k, said)]
        clean = sum(1 for c in clean_owner if any(order(k, "") for k, _ in events(kws, np.concatenate([c, np.zeros(RATE // 2, np.float32)]))))
        rt = (time.perf_counter() - t0) / (secs + sum(len(c[1]) for c in cases) / RATE)
        print(
            f"thr {threshold:.2f} score {score:.1f}: owner over echo {hit}/{len(cases)} {by} "
            f"delay {np.median(delays) if delays else float('nan'):+.2f}s | clean {clean}/{len(clean_owner)} | "
            f"false {len(falses)} in {secs:.0f}s of echo {falses[:3]} | rtf {rt:.3f}",
            flush=True,
        )

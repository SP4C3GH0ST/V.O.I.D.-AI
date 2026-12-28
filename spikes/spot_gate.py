"""Can the voiceprint veto hotword-made false stops while keeping the owner's real ones?

Enrols a stand-in owner (a different TTS voice) and V.O.I.D. through the simulated room, as setup would, then
prints the voiceprint margin for every order the eager (hotword) spotter proposes, real and fake.
"""

import sys

import numpy as np

from services.api.voice_service import SAMPLE
from void.settings import Settings
from void.voice import spotter
from void.voice.asr import resample_to_16k
from void.voice.barge import interruption
from void.voice.echo import BLOCK, RATE, EchoPath
from void.voice.tts import synthesize
from void.voice.voiceprint import MODEL_FILE, learn

s = Settings()
model = s.speaker_root / MODEL_FILE
rng = np.random.default_rng(5)
rir = np.zeros(int(0.12 * RATE), dtype=np.float32)
rir[int(0.004 * RATE)] = 1.0
tail = rng.standard_normal(len(rir) - int(0.006 * RATE)).astype(np.float32)
rir[int(0.006 * RATE) :] += 0.25 * tail * np.exp(-np.arange(len(tail)) / (0.03 * RATE))
OWNER_VOICE = "am_michael"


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


def cancel(reply: np.ndarray, mic: np.ndarray) -> np.ndarray:
    path = EchoPath()
    path.played(reply, RATE, 100.0)
    return np.concatenate(
        [path.clean_both(mic[i : i + BLOCK], 100 + (i + BLOCK) / RATE)[1] for i in range(0, len(mic) - BLOCK, BLOCK)]
    )


passage = (
    "Good evening. I am going to talk for about half a minute in my normal speaking voice, so you learn exactly how I "
    "sound. Most days I ask about films, the news, and whatever I am working on. Sometimes I change my mind in the "
    "middle of a sentence, and then I say: no, wait, that is not what I meant. Open the last file, tell me the time, "
    "and remind me what we decided yesterday. I want you to ignore your own speaker completely and listen only to me. "
    "Formula One versus MotoGP, research that properly, remember my preferences, and answer in full sentences."
)
owner_read = tts(passage, OWNER_VOICE) * 0.3
own_reply = tts(SAMPLE, s.tts_voice)
own_mic, _ = room(own_reply, 0.35, 0.45, RATE)
profile = learn(owner_read, [own_mic, cancel(own_reply, own_mic)], model)
print(f"profile gap {profile.gap:.2f} threshold {profile.threshold:.2f}", flush=True)

said = (
    "I have navigated to the search results for the series, and the browser is now focused on the page where you "
    "can select the episode you wish to view. It appears we are one click away from playback starting."
)
reply = tts(said, s.tts_voice)
hits_audio = []
for word in ("Stop.", "Wait.", "Hold on.", "Stop it.", "Void, stop."):
    clip = tts(word, OWNER_VOICE)
    for db in (-6.0, -12.0, -18.0):
        for onset in (2.5, 5.0, 7.5):
            mic, loud = room(reply, 0.35, 0.45, RATE)
            g = loud * 10 ** (db / 20) / float(np.sqrt(np.mean(clip[np.abs(clip) > 0.01] ** 2)))
            at = int(onset * RATE)
            mic[at : at + len(clip)] += g * clip
            hits_audio.append((word, db, cancel(reply, mic), at + len(clip)))
false_audio = []
for line in (
    "I'll stop by the store page and check whether the game is still on sale before you buy it.",
    "Hold on, the browser shows a subscribe button, and I will not press anything that charges you.",
    "Quiet hours begin at ten; I will keep notifications silent until then, as you asked.",
    "Cancel culture is a phrase people use online, and opinions about it differ quite a lot.",
    "Wait a moment while the search results load; the page is still loading the posters.",
):
    r = tts(line, s.tts_voice)
    for late, level in ((0.05, 0.45), (0.35, 0.8)):
        mic, _ = room(r, late, level, RATE // 2)
        false_audio.append((line, cancel(r, mic)))


def decode(audio: np.ndarray, hot: str | None) -> tuple[list[tuple[str, float, float]], float, float]:
    m = spotter._load(s.asr_root)
    clip = spotter._level(audio[-int(spotter.WINDOW_S * RATE) :])
    segs, _ = m.transcribe(clip, beam_size=1, language="en", vad_filter=False, condition_on_previous_text=False,
                           without_timestamps=True, temperature=0.0, hotwords=hot)
    segs = list(segs)
    words = [(w, 0.0, 0.0) for sg in segs for w in sg.text.split()]
    lp = min((sg.avg_logprob for sg in segs), default=0.0)
    ns = max((sg.no_speech_prob for sg in segs), default=1.0)
    return words, lp, ns


def features(audio: np.ndarray, text: str, end: int) -> tuple[float, float, int, bool]:
    _, lp, ns = decode(audio[:end], spotter.HOTWORDS)
    again = 0
    for step in (0.15, 0.3, 0.45):
        w, *_ = decode(audio[: end + int(step * RATE)], spotter.HOTWORDS)
        h = interruption(w, text) if w else None
        again += h is not None and h[1] is True
    w, *_ = decode(audio[:end], None)
    h = interruption(w, text) if w else None
    return lp, ns, again, h is not None and h[1] is True


def margins(audio: np.ndarray) -> tuple[float, float]:
    a = profile.margin(audio[-int(1.2 * RATE) :])
    b = profile.margin(audio[-int(1.6 * RATE) :])
    return (-9.0 if a is None else a, -9.0 if b is None else b)


model_name = sys.argv[1] if len(sys.argv) > 1 else "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
spotter.MODEL, spotter.DEVICE, spotter.HOTWORDS, spotter._model = model_name, "cuda", spotter.HOTWORDS, None
real, fake = [], []
missed = 0
for word, db, soft, end in hits_audio:
    got = None
    for extra in (0.0, 0.2, 0.4, 0.6):
        e = end + int(extra * RATE)
        heard = spotter.listen(s.asr_root, soft[:e]).result()
        h = interruption(heard, said) if heard else None
        if h is not None and h[1] is True:
            got = features(soft, said, e)
            break
    if got is None:
        missed += 1
    else:
        real.append((word, db, got))
for line, soft in false_audio:
    for end in range(RATE, len(soft), RATE // 5):
        heard = spotter.listen(s.asr_root, soft[:end]).result()
        h = interruption(heard, line) if heard else None
        if h is not None and h[1] is True:
            fake.append((line[:20], " ".join(w for w, *_ in heard), features(soft, line, end)))
print(f"proposed real {len(real)}/{len(hits_audio)}, fake {len(fake)}")
for name, rows in (("REAL", real), ("FAKE", fake)):
    for a, b, (lp, ns, again, plain) in rows:
        print(f"{name} {a!s:22.22} {b!s:28.28} logprob {lp:+.2f} nospeech {ns:.2f} again {again}/3 plain {plain}")


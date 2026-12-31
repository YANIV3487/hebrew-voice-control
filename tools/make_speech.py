"""Record app/models/speech.npz, everything that voice.py can say in Hebrew.

    python tools/make_speech.py FOLDER          (run it again after changing PHRASES)

FOLDER holds, from huggingface.co:
    shaul.onnx, shaul.json   OpenVoiceOS-Model-Exports/vits-he_il-shaul-phonikud  (model, config)
    phonikud.onnx            Phonikud/phonikud-onnx  (phonikud-1.0.int8.onnx)
    tinyasr/                 the tinyasr folder of the portable app, for checking
Needs: pip install phonikud phonikud-onnx onnxruntime num2words
Each phrase is recorded a few times, and the take that TinyASR understands best is kept.
"""
import json
import os
import re
import sys
from multiprocessing import Pool

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
import voice as v  # noqa: E402

TAKES, SPEED, SLOW = 5, 1.05, 1.3        # larger = slower; single short words need more time
# Said otherwise than the automatic pronunciation
SOUNDS = {
    "אמור לחץ ואת המספר": "ʔemˈoʁ leχˈats veʔˈet hamispˈaʁ", "אמור כן או לא": "ʔemˈoʁ kˈen ʔˈo lˈo",
    "קיובייס": "kjˈubejs", "ווינאמפ": "vˈinamp", "כרום": "kʁˈom", "אדג'": "ʔˈedʒ",
    "ברייב": "bʁˈejv", "אודסיטי": "ʔodˈasiti", "ספוטיפיי": "spˈotifaj", "פיירפוקס": "fˈajeʁfoks",
    "וורד": "vˈoʁd", "אקסל": "ʔˈeksel", "אאוטלוק": "ʔˈawtluk", "וואטסאפ": "vˈotsap",
    "יוטיוב": "jutjˈub", "ג'ימייל": "dʒˈimejl", "פייסבוק": "fˈejsbuk", "גוגל": "ɡˈuɡel",
    "TinyASR": "tˈajni ʔˈej ʔˈes ʔˈaʁ", "Zipformer": "zˈipfoʁmeʁ", "צייר": "tsajˈaʁ",
    "דפדפן": "dafdefˈan", "4": "ʔaʁbˈa", "ו4": "veʔaʁbˈa", "10": "ʔˈeseʁ", "ו10": "veʔˈeseʁ",
    "Windows חסם את הפעולה": "vˈindows χasˈam ʔˈet hapeʔulˈa",
}


def written(key):
    """'7' -> 'שבע', 'ו7' -> 'ושבע', 'ה7' -> 'השבעה'."""
    from num2words import num2words
    m = re.fullmatch(r"([וה]?)(\d+)", key)
    if not m:
        return key
    kind, n = m[1], int(m[2])
    if kind == "ה":
        units = "אחד שניים שלושה ארבעה חמישה שישה שבעה שמונה תשעה".split()
        teens = ["עשרה", "אחד עשר", "שנים עשר"] + [f"{u} עשר" for u in units[2:]]
        tens = {2: "עשרים", 3: "שלושים"}
        if n < 10:
            return "ה" + units[n - 1]
        if n < 20:
            return "ה" + teens[n - 10]
        return "ה" + tens[n // 10] + (f" ו{units[n % 10 - 1]}" if n % 10 else "")
    word = num2words(n, lang="he")
    if kind == "ו" and n > 20 and n % 10:       # "עשר, עשרים וחמש", not "ועשרים וחמש"
        return word
    return kind + word


def setup(folder):
    global tts, ids, marks, phonemize, asr
    import onnxruntime as ort
    from phonikud import phonemize
    from phonikud_onnx import Phonikud
    o = ort.SessionOptions()
    o.intra_op_num_threads = 1
    path = lambda n: os.path.join(folder, n)
    tts = ort.InferenceSession(path("shaul.onnx"), o, providers=["CPUExecutionProvider"])
    ids = json.load(open(path("shaul.json"), encoding="utf-8"))["phoneme_id_map"]
    marks = Phonikud(path("phonikud.onnx"))
    asr = v.TinyASR(path("tinyasr"))


def take(sounds, speed):
    seq = [1, 0]
    for ch in sounds:
        seq += [ids[ch], 0]
    feed = {"input": np.array([seq + [2]], "int64"),
            "input_lengths": np.array([len(seq) + 1], "int64"),
            "scales": np.array([0.4, speed, 0.5], "float32")}
    a = tts.run(None, feed)[0].squeeze()
    a = a / np.abs(a).max()
    loud = np.nonzero(np.abs(a) > 0.02)[0]
    a = a[max(0, loud[0] - 300):loud[-1] + 900]
    rms = np.sqrt(np.mean(a[np.abs(a) > 0.05] ** 2))
    a = np.clip(a * min(0.16 / rms, 0.9), -1, 1)
    fade = np.minimum(1, np.minimum(np.arange(len(a)), np.arange(len(a))[::-1]) / 200)
    return a * fade


def record(key):
    text = written(key)
    sounds = SOUNDS.get(key) or phonemize(marks.add_diacritics(text))
    best = None
    for _ in range(TAKES):
        a = take(sounds, SLOW if len(text) < 7 and key != v.LISTENING_WORD else SPEED)
        n = int(len(a) * v.RATE / v.SPEECH_RATE)
        heard = asr.transcribe(np.concatenate([
            np.zeros(4000), np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a) * 3,
            np.zeros(4000)]).clip(-1, 1).astype("float32"))
        said = v.norm(heard)
        digits = re.sub(r"\D", "", key)
        score = max(v.fuzz.ratio(said, v.norm(text)), 100 * (bool(digits) and digits in said.split()))
        if best is None or score > best[0]:
            best = (score, heard, a)
        if score == 100:
            break
    return key, text, sounds, best[0], best[1], (best[2] * 32767).astype("<i2")


if __name__ == "__main__":
    with Pool(4, setup, sys.argv[1:2]) as pool:
        out = pool.map(record, v.recorded_phrases(), chunksize=4)
    for key, text, sounds, score, heard, _ in out:
        if score < 75:
            print(f"check: {key} | {text} | {sounds} | heard {heard!r}")
    np.savez_compressed(os.path.join(ROOT, "app", "models", "speech.npz"), **{o[0]: o[5] for o in out})
    print(len(out), "phrases,", round(sum(len(o[5]) for o in out) / v.SPEECH_RATE), "seconds, average score",
          round(sum(o[3] for o in out) / len(out)))

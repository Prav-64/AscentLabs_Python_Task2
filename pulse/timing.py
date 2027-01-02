"""Hierarchical online timing model + compact pure-NumPy MLP for lyric pacing.

Predicts relative line durations from text features (blending a small trained
2-layer MLP with per-script online Huber ridge regression) and adapts online
from played songs including optional audio vocal/beat alignment parameters.
"""
from dataclasses import dataclass, field
import json
import logging
import math
import os
import re
import threading
from statistics import median
from typing import Any

from pulse.config import DATA_DIR

log = logging.getLogger(__name__)

MODEL_PATH = os.path.join(DATA_DIR, "timing.json")
MLP_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "timing_mlp.json")
# base, syllables, words, pauses, elongated vowels/tails, ad-lib words, stanza end
PRIOR = [0.24, 0.085, 0.015, 0.14, 0.09, -0.02, 0.34]
SCRIPTS = ("latin", "indic", "cjk")
PULL_GLOBAL = 18.0
PULL_SCRIPT = 14.0
HUBER_DELTA = 0.6
DECAY = 0.995
@dataclass
class _TimingState:
    model: dict[str, Any] | None = None
    mlp_data: Any = False
    cached_weights: dict[str, list[float]] = field(default_factory=dict)


_lock = threading.Lock()
_state = _TimingState()
_cached_weights = _state.cached_weights

_PAREN_RE = re.compile(r"\(([^)]*)\)")
_CONTRACTION_RE = re.compile(r"['’](s|t|m|d|re|ve|ll)\b")
_LATIN_WORD_RE = re.compile(r"[a-z]+")
_VOWEL_GROUP_RE = re.compile(r"[aeiouy]+")
_ELONG_RE = re.compile(r"([aeiouy])\1{2,}|([a-z])\2{2,}\b")
_PAUSE_RE = re.compile(r"[,;:—–…]|(?<!\d)[.!?]+(?=\s+\S)")
_DIGITS_RE = re.compile(r"\d+")
_NON_LYRIC_RE = re.compile(r"^(\[.*\]|\((music|instrumental|applause|intro|outro)\)|[♪♫♬\s\-–—.]+)$", re.I)


def _latin_syllables(word: str) -> int:
    n = len(_VOWEL_GROUP_RE.findall(word))
    if n > 1 and word.endswith("e") and not (len(word) > 2 and word.endswith("le") and word[-3] not in "aeiouy"):
        n -= 1
    return max(1, n)


def _indic_syllables(text: str) -> int:
    count = 0
    virama = False
    for ch in text:
        cp = ord(ch)
        if 0x0900 <= cp <= 0x097F:
            if cp == 0x094D:
                virama = True
            elif 0x0904 <= cp <= 0x0914 or 0x0915 <= cp <= 0x0939 or 0x0958 <= cp <= 0x0961:
                if not virama:
                    count += 1
                virama = False
            elif cp == 0x093C:
                continue
            else:
                virama = False
        elif 0x0A00 <= cp <= 0x0A7F:
            if cp == 0x0A4D:
                virama = True
            elif 0x0A05 <= cp <= 0x0A14 or 0x0A15 <= cp <= 0x0A39 or 0x0A59 <= cp <= 0x0A5E:
                if not virama:
                    count += 1
                virama = False
            elif cp == 0x0A3C:
                continue
            else:
                virama = False
        else:
            virama = False
    return count


def _cjk_syllables(text: str) -> int:
    return sum(1 for ch in text if 0x4E00 <= ord(ch) <= 0x9FFF or 0x3040 <= ord(ch) <= 0x30FF or 0xAC00 <= ord(ch) <= 0xD7AF)


def detect_script(text: str) -> str:
    indic = cjk = latin = 0
    for ch in text:
        cp = ord(ch)
        if 0x0900 <= cp <= 0x0A7F:
            indic += 1
        elif 0x4E00 <= cp <= 0x9FFF or 0x3040 <= cp <= 0x30FF or 0xAC00 <= ord(ch) <= 0xD7AF:
            cjk += 1
        elif 0x61 <= (cp | 32) <= 0x7A:
            latin += 1
    if indic >= max(latin, cjk) and indic > 0:
        return "indic"
    if cjk >= max(latin, indic) and cjk > 0:
        return "cjk"
    return "latin"


def syllable_count(line: str) -> int:
    low = _CONTRACTION_RE.sub("", line.lower())
    total = sum(_latin_syllables(w) for w in _LATIN_WORD_RE.findall(low))
    total += _indic_syllables(low)
    total += _cjk_syllables(low)
    for num in _DIGITS_RE.findall(low):
        total += min(4, max(1, len(num)))
    return total


def is_lyric_line(text: str) -> bool:
    s = text.strip()
    return bool(s) and not _NON_LYRIC_RE.match(s)


def features(line: str, stanza_end: bool) -> list[float]:
    low = line.lower()
    adlibs = " ".join(_PAREN_RE.findall(low))
    main = _PAREN_RE.sub(" ", low)
    syllables = syllable_count(main) + 0.6 * syllable_count(adlibs)
    words = len(main.split())
    adlib_words = len(adlibs.split())
    pauses = min(4.0, float(len(_PAUSE_RE.findall(low))))
    elongated = min(3.0, float(len(_ELONG_RE.findall(low))))
    return [1.0, float(syllables), float(words), pauses, elongated, float(adlib_words), float(stanza_end)]


def mlp_features(line: str, stanza_end: bool, pos_frac: float, is_repeat: bool, script: str) -> list[float]:
    base = features(line, stanza_end)
    syll = base[1]
    return [
        syll,
        math.log1p(max(0.0, syll)),
        base[2],
        base[3],
        base[4],
        base[5],
        base[6],
        max(0.0, min(1.0, float(pos_frac))),
        1.0 if is_repeat else 0.0,
        1.0 if script == "indic" else 0.0,
    ]


def mlp_features_14(line: str, stanza_end: bool, pos_frac: float, is_repeat: bool, script: str, mean_syll: float) -> list[float]:
    base = features(line, stanza_end)
    syll = base[1]
    words = max(1.0, base[2])
    return [
        syll,
        math.log1p(max(0.0, syll)),
        base[2],
        min(12.0, len(line.strip()) / words),
        base[3],
        base[4],
        base[5],
        base[5] / words,
        base[6],
        max(0.0, min(1.0, float(pos_frac))),
        1.0 if is_repeat else 0.0,
        1.0 if base[2] <= 3.0 else 0.0,
        max(0.1, min(4.0, syll / max(1.0, mean_syll))),
        1.0 if script == "indic" else (0.5 if script == "cjk" else 0.0),
    ]


def _load_mlp():
    if _state.mlp_data is False:
        try:
            with open(MLP_PATH, encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict) and {"w1", "b1", "w2", "b2", "mean", "std"} <= raw.keys():
                _state.mlp_data = raw
            else:
                _state.mlp_data = None
        except (OSError, ValueError):
            _state.mlp_data = None
    return _state.mlp_data


def reload_mlp():
    with _lock:
        _state.mlp_data = False
        _load_mlp()


def _blank_bucket() -> dict:
    n = len(PRIOR)
    return {"xx": [[0.0] * n for _ in range(n)], "xy": [0.0] * n, "songs": 0, "mae": 0.0}


def _blank() -> dict:
    return {
        "version": 2,
        "global": _blank_bucket(),
        "scripts": {s: _blank_bucket() for s in SCRIPTS},
        "intro": 0.07,
        "outro": 0.05,
        "align": {},
        "seen": [],
    }


def _bucket_ok(b) -> bool:
    n = len(PRIOR)
    if not isinstance(b, dict):
        return False
    xx, xy = b.get("xx"), b.get("xy")
    return (isinstance(xx, list) and isinstance(xy, list) and len(xy) == n
            and len(xx) == n and all(isinstance(r, list) and len(r) == n for r in xx))


def _compatible(data) -> bool:
    if not isinstance(data, dict) or data.get("version") != 2:
        return False
    scripts = data.get("scripts")
    return _bucket_ok(data.get("global")) and isinstance(scripts, dict) and all(_bucket_ok(scripts.get(s)) for s in SCRIPTS)


def _load() -> dict:
    if _state.model is None:
        try:
            with open(MODEL_PATH, encoding="utf-8") as f:
                raw = json.load(f)
            _state.model = {**_blank(), **raw} if _compatible(raw) else _blank()
        except (OSError, ValueError):
            _state.model = _blank()
    return _state.model


def _solve(a: list, b: list) -> list:
    n = len(b)
    rows = [r[:] + [v] for r, v in zip(a, b)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(rows[r][c]))
        if piv != c:
            rows[c], rows[piv] = rows[piv], rows[c]
        diag = rows[c][c]
        if abs(diag) < 1e-12:
            continue
        for r in range(c + 1, n):
            k = rows[r][c] / diag
            rows[r] = [x - k * y for x, y in zip(rows[r], rows[c])]
    out = [0.0] * n
    for r in reversed(range(n)):
        diag = rows[r][r]
        out[r] = 0.0 if abs(diag) < 1e-12 else (rows[r][n] - sum(rows[r][c] * out[c] for c in range(r + 1, n))) / diag
    return out


def _fit_bucket(bucket: dict, prior: list[float], pull: float) -> list[float]:
    a = [[v + (pull if i == j else 0.0) for j, v in enumerate(row)] for i, row in enumerate(bucket["xx"])]
    return _solve(a, [v + pull * p for v, p in zip(bucket["xy"], prior)])


def weights(script: str = "global") -> list[float]:
    with _lock:
        if script in _cached_weights:
            return _cached_weights[script]
        m = _load()
        base = _cached_weights.get("global")
        if base is None:
            base = _fit_bucket(m["global"], PRIOR, PULL_GLOBAL)
            _cached_weights["global"] = base
        if script not in SCRIPTS:
            return base
        fitted = _fit_bucket(m["scripts"][script], base, PULL_SCRIPT)
        _cached_weights[script] = fitted
        return fitted


def predict_weights(words: list[str], rests: list[int], script: str = "global") -> list[float]:
    """Blend the compact trained MLP with the user's live hierarchical online ridge model."""
    n = len(words)
    if not n:
        return []
    w = weights(script)
    lin = [max(0.2, sum(a * b for a, b in zip(w, features(word, rest > 0)))) for word, rest in zip(words, rests)]
    mlp = _load_mlp()
    if not mlp:
        return lin
    import numpy as np
    use_v2 = len(mlp["mean"]) == 14
    mean_syll = max(1.0, sum(features(w, r > 0)[1] for w, r in zip(words, rests)) / n) if use_v2 else 1.0
    seen: dict[str, int] = {}
    rows = []
    for i, (word, rest) in enumerate(zip(words, rests)):
        norm = " ".join(word.casefold().split())
        rep = norm in seen
        seen[norm] = seen.get(norm, 0) + 1
        if use_v2:
            rows.append(mlp_features_14(word, rest > 0, i / max(1, n - 1), rep, script, mean_syll))
        else:
            rows.append(mlp_features(word, rest > 0, i / max(1, n - 1), rep, script))
    x = np.asarray(rows, dtype=np.float32)
    mean = np.asarray(mlp["mean"], dtype=np.float32)
    std = np.maximum(np.asarray(mlp["std"], dtype=np.float32), 1e-4)
    w1 = np.asarray(mlp["w1"], dtype=np.float32)
    b1 = np.asarray(mlp["b1"], dtype=np.float32)
    w2 = np.asarray(mlp["w2"], dtype=np.float32)
    b2 = float(mlp["b2"])
    h = np.tanh(((x - mean) / std) @ w1 + b1)
    pred = np.maximum(0.2, h @ w2 + b2).tolist()
    # as user plays more songs in this script, shift more blend weight onto their personal online model
    with _lock:
        songs = _load()["scripts"].get(script, {}).get("songs", 0)
    online_w = min(0.55, 0.22 + 0.015 * songs)
    return [max(0.2, (1.0 - online_w) * p + online_w * lin_val) for p, lin_val in zip(pred, lin)]


def vocal_model() -> dict | None:
    with _lock:
        mlp = _load_mlp()
    vm = mlp.get("vocal") if isinstance(mlp, dict) else None
    return vm if isinstance(vm, dict) else None


def align_params() -> dict:
    with _lock:
        m = _load()
        mlp = _load_mlp()
        base = dict(mlp.get("align", {})) if isinstance(mlp, dict) else {}
        base.update(m.get("align") or {})
        return base


def intro() -> float:
    with _lock:
        return _load()["intro"]


def outro() -> float:
    with _lock:
        return _load().get("outro", 0.05)


def stats() -> dict:
    with _lock:
        m = _load()
        mlp = _load_mlp()
        return {
            "songs": m["global"]["songs"],
            "mae": round(m["global"]["mae"], 4),
            "intro": round(m["intro"], 4),
            "outro": round(m.get("outro", 0.05), 4),
            "mlp_ready": bool(mlp),
            "mlp_songs": mlp.get("train_songs", 0) if isinstance(mlp, dict) else 0,
            "mlp_cv_mae": round(mlp.get("cv_mae", 0.0), 4) if isinstance(mlp, dict) else 0.0,
            "scripts": {s: {"songs": m["scripts"][s]["songs"], "mae": round(m["scripts"][s]["mae"], 4)} for s in SCRIPTS},
        }


def _update_bucket(bucket: dict, samples: list[tuple[list[float], float]], prior_w: list[float]):
    if bucket["songs"] >= 80:
        for i in range(len(PRIOR)):
            bucket["xy"][i] *= DECAY
            for j in range(len(PRIOR)):
                bucket["xx"][i][j] *= DECAY
    err_sum = 0.0
    for x, y in samples:
        pred = sum(a * b for a, b in zip(prior_w, x))
        err = abs(y - pred)
        err_sum += err
        h = 1.0 if err <= HUBER_DELTA else HUBER_DELTA / err
        hx = [h * xi for xi in x]
        for i, hxi in enumerate(hx):
            bucket["xy"][i] += hxi * y
            for j, xj in enumerate(x):
                bucket["xx"][i][j] += hxi * xj
    bucket["songs"] += 1
    song_mae = err_sum / len(samples)
    alpha = 1.0 / min(bucket["songs"], 25)
    bucket["mae"] += (song_mae - bucket["mae"]) * alpha


def learn(lines: list, duration: float, audio_env: dict | None = None):
    """Update the online timing model (and vocal/beat entry offset when audio is available)."""
    sung = []
    for a, b in zip(lines, lines[1:]):
        if not is_lyric_line(a["text"]):
            continue
        gap = b["t"] - a["t"]
        if gap > 0.3:
            sung.append((a["text"], gap, not is_lyric_line(b["text"])))
    if len(sung) < 8 or duration < 30:
        return
    usual = median(gap for _, gap, _ in sung)
    sung = [x for x in sung if x[1] < usual * 2.5]
    if len(sung) < 6:
        return
    mean = sum(gap for _, gap, _ in sung) / len(sung)
    key = f"{len(lines)}:{lines[0]['t']}:{lines[-1]['t']}"
    script = detect_script(" ".join(text for text, _, _ in sung))
    samples = [(features(text, end), max(0.2, min(3.0, gap / mean))) for text, gap, end in sung]
    with _lock:
        m = _load()
        if key in m["seen"]:
            return
        g_prior = _cached_weights.get("global") or _fit_bucket(m["global"], PRIOR, PULL_GLOBAL)
        s_prior = _cached_weights.get(script) or _fit_bucket(m["scripts"][script], g_prior, PULL_SCRIPT)
        _update_bucket(m["global"], samples, g_prior)
        _update_bucket(m["scripts"][script], samples, s_prior)
        step = min(m["global"]["songs"] + 4, 50)
        first = max(0.01, min(lines[0]["t"] / duration, 0.25))
        m["intro"] += (first - m["intro"]) / step
        tail_end = lines[-1]["t"] + usual
        if 0.0 < tail_end < duration:
            tail = max(0.01, min((duration - tail_end) / duration, 0.25))
            m["outro"] = m.get("outro", 0.05) + (tail - m.get("outro", 0.05)) / step
        # refine beat/vocal entry timing offset from real synced lyrics paired with audio
        if audio_env is not None:
            import numpy as np
            fps = audio_env["fps"]
            entry = audio_env["entry"]
            offsets = []
            for item in lines:
                if not is_lyric_line(item["text"]):
                    continue
                t0 = float(item["t"])
                lo = max(0, int((t0 - 0.5) * fps))
                hi = min(len(entry) - 1, int((t0 + 0.5) * fps))
                if hi > lo:
                    peak = lo + int(np.argmax(entry[lo:hi + 1]))
                    if float(entry[peak]) >= 0.45:
                        offsets.append(t0 - peak / fps)
            if len(offsets) >= 4:
                med_off = max(-0.25, min(0.35, float(median(offsets))))
                cur = dict(m.get("align") or {})
                old_off = float(cur.get("entry_offset", 0.05))
                cur["entry_offset"] = round(old_off + (med_off - old_off) * 0.20, 4)
                m["align"] = cur
        m["seen"] = (m["seen"] + [key])[-500:]
        _cached_weights.clear()
        try:
            os.makedirs(os.path.dirname(MODEL_PATH), exist_ok=True)
            with open(MODEL_PATH + ".tmp", "w", encoding="utf-8") as f:
                json.dump(m, f)
            os.replace(MODEL_PATH + ".tmp", MODEL_PATH)
        except OSError:
            log.debug("could not save timing model", exc_info=True)

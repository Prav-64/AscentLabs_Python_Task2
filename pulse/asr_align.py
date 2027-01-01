"""Optional multilingual forced lyric aligner powered by faster-whisper (CTranslate2).

Transcribes audio directly (99 languages + bilingual code-switching) into word-level
timestamps, matches words across scripts via a universal phonetic skeleton (Latin,
Devanagari, Gurmukhi, Bengali, Gujarati, CJK, Arabic, Cyrillic), aligns monotonically
with global DP, and caches results locally in .cache/<key>.asr.json for 0 ms replays.
"""
import difflib
import hashlib
import json
import logging
import os
import re
import threading
import time
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from pulse.config import CACHE_DIR
from pulse.util import track_hash

log = logging.getLogger(__name__)

def _default_model() -> str:
    env = os.environ.get("PULSE_ASR_MODEL", "").strip()
    if env:
        return env
    try:
        import ctranslate2
        return "small" if ctranslate2.get_cuda_device_count() > 0 else "base"
    except Exception:
        return "base"


IDLE_UNLOAD_S = 90.0
_WORD_RE = re.compile(r"[^\s\.,!?;:\"'`()\[\]{}<>/\\|—–…♪♫♬-]+")

_INDIC_MAP = {
    0x02: "n",
    0x04: "a", 0x05: "a", 0x06: "a", 0x07: "i", 0x08: "i", 0x09: "u", 0x0A: "u",
    0x0B: "r", 0x0F: "e", 0x10: "e", 0x13: "o", 0x14: "o",
    0x15: "k", 0x16: "k", 0x17: "g", 0x18: "g", 0x19: "n",
    0x1A: "c", 0x1B: "c", 0x1C: "j", 0x1D: "j", 0x1E: "n",
    0x1F: "t", 0x20: "t", 0x21: "d", 0x22: "d", 0x23: "n",
    0x24: "t", 0x25: "t", 0x26: "d", 0x27: "d", 0x28: "n", 0x29: "n",
    0x2A: "p", 0x2B: "p", 0x2C: "b", 0x2D: "b", 0x2E: "m",
    0x2F: "y", 0x30: "r", 0x31: "r", 0x32: "l", 0x33: "l", 0x34: "l",
    0x35: "v", 0x36: "s", 0x37: "s", 0x38: "s", 0x39: "h",
    0x3E: "a", 0x3F: "i", 0x40: "i", 0x41: "u", 0x42: "u", 0x43: "r",
    0x47: "e", 0x48: "e", 0x4B: "o", 0x4C: "o",
    0x58: "k", 0x59: "k", 0x5A: "g", 0x5B: "j", 0x5C: "d", 0x5D: "d", 0x5E: "p", 0x5F: "y",
}

_ARABIC_MAP = {
    "ا": "a", "آ": "a", "أ": "a", "إ": "i", "ب": "b", "پ": "p", "ت": "t", "ٹ": "t",
    "ث": "s", "ج": "j", "چ": "c", "ح": "h", "خ": "k", "د": "d", "ڈ": "d", "ذ": "s",
    "ر": "r", "ڑ": "r", "ز": "s", "ژ": "s", "س": "s", "ش": "s", "ص": "s", "ض": "s",
    "ط": "t", "ظ": "s", "ع": "a", "غ": "g", "ف": "f", "ق": "k", "ک": "k", "ك": "k",
    "گ": "g", "ل": "l", "م": "m", "ن": "n", "ں": "n", "و": "u", "ہ": "h", "ھ": "h",
    "ه": "h", "ء": "", "ی": "i", "ي": "i", "ے": "e", "ة": "t",
}

@dataclass
class _AsrState:
    model: Any = None
    model_info: str = ""
    last_used: float = 0.0
    unload_timer: threading.Timer | None = None
    model_name: str = os.environ.get("PULSE_ASR_MODEL", "").strip() or "small"
    model_resolved: bool = False


_lock = threading.Lock()
_state = _AsrState()


@lru_cache(maxsize=1)
def available() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except Exception:
        return False


def cache_path(uid: str, plain_lyrics: str) -> str:
    th = hashlib.sha1(plain_lyrics.encode("utf-8", errors="ignore"), usedforsecurity=False).hexdigest()[:12]
    return os.path.join(CACHE_DIR, f"{track_hash(uid)}.{th}.asr.json")


def load_cached(uid: str, plain_lyrics: str) -> list[dict] | None:
    path = cache_path(uid, plain_lyrics)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        lines = data.get("lines") if isinstance(data, dict) else None
        if isinstance(lines, list) and lines and all("t" in x and "text" in x for x in lines):
            return lines
    except (OSError, ValueError):
        pass
    return None


def _save_cached(uid: str, plain_lyrics: str, lines: list[dict], meta: dict):
    path = cache_path(uid, plain_lyrics)
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"lines": lines, **meta}, f, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError:
        log.debug("could not cache asr alignment", exc_info=True)


def skeleton(word: str) -> str:
    """Map Latin, Indic (Hindi/Punjabi/Bengali/Gujarati), and other scripts to a comparable key."""
    norm = unicodedata.normalize("NFKD", (word or "").lower())
    out = []
    for ch in norm:
        cp = ord(ch)
        if unicodedata.combining(ch):
            continue
        # Align Devanagari (0900), Bengali (0980), Gurmukhi (0A00), and Gujarati (0A80) offsets
        if 0x0900 <= cp <= 0x0AFF:
            mapped = _INDIC_MAP.get(cp & 0x7F)
            if mapped:
                out.append(mapped)
        elif ch in _ARABIC_MAP:
            out.append(_ARABIC_MAP[ch])
        elif ch.isalnum():
            if ch in "w":
                out.append("v")
            elif ch in "cq":
                out.append("k")
            elif ch == "z":
                out.append("s")
            else:
                out.append(ch)
    raw = "".join(out).replace("ph", "f")
    # Collapse consecutive duplicates ("kamrre" -> "kamre")
    dedup: list[str] = []
    for ch in raw:
        if not dedup or dedup[-1] != ch:
            dedup.append(ch)
    return "".join(dedup)


def _consonants(sk: str) -> str:
    return "".join(ch for ch in sk if ch not in "aeiou") or sk


def _sim(a: str, b: str, ac: str, bc: str, aset: frozenset, bset: frozenset) -> float:
    if not a or not b:
        return -0.5
    if a == b:
        return 3.0
    la, lb = len(a), len(b)
    if la >= 2 and lb >= 2 and ac == bc and len(ac) >= 2:
        return 2.4
    # Fast reject avoids expensive SequenceMatcher calls on unrelated words
    if abs(la - lb) > max(2, min(la, lb)) or not (aset & bset):
        return -0.55
    r = difflib.SequenceMatcher(None, a, b).ratio()
    if r >= 0.72:
        return 2.3 * r
    if r >= 0.50:
        return 1.0 * r
    return -0.55


def _lower_thread_priority():
    """Keep the AI worker below audio/UI thread priority so playback and animations never stutter."""
    if os.name != "nt":
        return
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.SetThreadPriority(k32.GetCurrentThread(), -1)  # THREAD_PRIORITY_BELOW_NORMAL
    except (OSError, AttributeError):
        log.debug("could not lower asr thread priority", exc_info=True)


def _unload_later():
    with _lock:
        if _state.model is not None and time.monotonic() - _state.last_used >= IDLE_UNLOAD_S - 1.0:
            _state.model = None
            _state.unload_timer = None
            import gc
            gc.collect()
            log.info("unloaded whisper model to free VRAM/RAM")
        elif _state.model is not None:
            _state.unload_timer = threading.Timer(IDLE_UNLOAD_S, _unload_later)
            _state.unload_timer.daemon = True
            _state.unload_timer.start()


def _register_cuda_dlls():
    """Add pip-installed nvidia/*/bin DLL directories on Windows so CTranslate2 finds cublas/cudnn."""
    if os.name != "nt":
        return
    import glob
    import site
    roots = list(site.getsitepackages()) + [site.getusersitepackages()]
    for root in roots:
        for dll_dir in glob.glob(os.path.join(root, "nvidia", "*", "bin")):
            if os.path.isdir(dll_dir):
                try:
                    os.add_dll_directory(dll_dir)
                except OSError:
                    pass
                if dll_dir not in os.environ.get("PATH", ""):
                    os.environ["PATH"] = dll_dir + os.pathsep + os.environ.get("PATH", "")


def _get_model(force_cpu: bool = False):
    with _lock:
        _state.last_used = time.monotonic()
        if _state.model is not None and not force_cpu:
            return _state.model
        if force_cpu and _state.model is not None and ":cpu:" in _state.model_info:
            return _state.model
        _register_cuda_dlls()
        from faster_whisper import WhisperModel
        import ctranslate2
        if not _state.model_resolved:
            _state.model_name = _default_model()
            _state.model_resolved = True
        candidates = []
        if not force_cpu and ctranslate2.get_cuda_device_count() > 0:
            candidates += [("cuda", "float16"), ("cuda", "int8_float16"), ("cuda", "int8")]
        candidates += [("cpu", "int8")]
        last_err = None
        for dev, ctype in candidates:
            try:
                log.info("loading faster-whisper '%s' on %s (%s)", _state.model_name, dev, ctype)
                _state.model = WhisperModel(_state.model_name, device=dev, compute_type=ctype, cpu_threads=max(1, min(4, (os.cpu_count() or 4) // 2)))
                _state.model_info = f"{_state.model_name}:{dev}:{ctype}"
                if _state.unload_timer is not None:
                    _state.unload_timer.cancel()
                _state.unload_timer = threading.Timer(IDLE_UNLOAD_S, _unload_later)
                _state.unload_timer.daemon = True
                _state.unload_timer.start()
                return _state.model
            except Exception as exc:
                last_err = exc
                log.warning("faster-whisper failed on %s/%s: %s", dev, ctype, exc)
        raise RuntimeError(f"Could not load faster-whisper: {last_err}")


def _pcm_to_16k_mono(raw_int16: bytes, rate: int = 48000):
    """Chunked int16 stereo -> 16 kHz float32 mono conversion (avoids giant intermediate arrays)."""
    import numpy as np
    n_stereo = len(raw_int16) // 4
    pcm = np.frombuffer(raw_int16, dtype=np.int16, count=n_stereo * 2).reshape(n_stereo, 2)
    ds = rate // 16000
    if ds > 1 and rate == ds * 16000:
        out_n = n_stereo // ds
        out = np.empty(out_n, dtype=np.float32)
        step = 16000 * 10  # 10 s chunks (~1.9 MB working set)
        scale = np.float32(0.5 / (32768.0 * ds))
        for s0 in range(0, out_n, step):
            s1 = min(out_n, s0 + step)
            blk = pcm[s0 * ds:s1 * ds].reshape(s1 - s0, ds, 2)
            out[s0:s1] = blk.sum(axis=(1, 2), dtype=np.int32).astype(np.float32) * scale
        return out
    mono = pcm.mean(axis=1, dtype=np.float32) * np.float32(1.0 / 32768.0)
    if rate == 16000:
        return mono
    new_len = max(1, int(round(mono.size * 16000.0 / rate)))
    x_old = np.linspace(0.0, 1.0, mono.size, dtype=np.float32)
    x_new = np.linspace(0.0, 1.0, new_len, dtype=np.float32)
    return np.interp(x_new, x_old, mono).astype(np.float32)


def transcribe_words(audio_16k, prompt: str = "", language: str | None = None, vad_filter: bool = False) -> tuple[list[tuple[float, float, str]], str]:
    def run_once(model):
        with _lock:
            _state.last_used = time.monotonic()
            segments, info = model.transcribe(
                audio_16k,
                language=language,
                initial_prompt=prompt or None,
                word_timestamps=True,
                condition_on_previous_text=False,
                vad_filter=vad_filter,
                beam_size=1,
                temperature=0.0,
                repetition_penalty=1.1,
                no_repeat_ngram_size=3,
                no_speech_threshold=0.95,
                log_prob_threshold=None,
                compression_ratio_threshold=2.8,
            )
            words = []
            for seg in segments:
                for w in (seg.words or []):
                    txt = (w.word or "").strip()
                    if txt and w.end >= w.start:
                        words.append((float(w.start), float(w.end), txt))
            return words, getattr(info, "language", "") or ""

    try:
        return run_once(_get_model())
    except RuntimeError as exc:
        if "cuda" in _state.model_info and any(k in str(exc).lower() for k in ("cublas", "cudnn", "cuda")):
            log.warning("CUDA runtime missing (%s); falling back to CPU int8", exc)
            return run_once(_get_model(force_cpu=True))
        raise


_HINGLISH_STOP = {
    "hai", "hain", "nahi", "nahin", "mein", "main", "mera", "meri", "mere", "tera", "teri", "tere",
    "tujhe", "mujhe", "hum", "tum", "kya", "kyu", "kyun", "dil", "pyaar", "pyar", "lag", "gayi",
    "gayee", "gaya", "raat", "zindagi", "jaane", "aaj", "abhi", "kar", "karo", "karta", "wala",
    "wali", "yeh", "woh", "toh", "bhi", "aur", "koi", "bina", "sath", "saath", "chal",
}
_LATIN_DIACRITIC_LANGS = (
    ("pt", set("ãõç")),
    ("es", set("ñ¿¡")),
    ("fr", set("œæèêçùûî")),
    ("de", set("äöüß")),
    ("tr", set("ğıİşŞ")),
)


def _hint_latin_lang(plain_lyrics: str) -> str | None:
    low = plain_lyrics.lower()
    words = _WORD_RE.findall(low)
    if words:
        hinglish = sum(1 for w in words if w in _HINGLISH_STOP)
        if hinglish >= 4 and hinglish / max(1, len(words)) >= 0.06:
            return "hi"
    chars = set(low)
    # Check Portuguese/Spanish/French markers before generic auto-detect.
    for code, marks in _LATIN_DIACRITIC_LANGS:
        hits = sum(low.count(m) for m in marks)
        if hits >= 2:
            return code
    if any(w in ("voce", "você", "nao", "não", "mais", "com", "vai", "pra", "tudo", "meu", "seu") for w in words):
        pt_hits = sum(1 for w in words if w in ("voce", "você", "nao", "não", "mais", "vai", "pra", "com", "vem", "meu", "seu", "da", "do", "no", "na"))
        if pt_hits >= 5 and pt_hits / max(1, len(words)) >= 0.07:
            return "pt"
    es_hits = sum(1 for w in words if w in ("que", "con", "por", "para", "como", "pero", "te", "tu", "mi", "cuando", "quiero", "noche", "solo", "corazon", "estoy", "conocí"))
    if es_hits >= 5 and es_hits / max(1, len(words)) >= 0.07:
        return "es"
    if "ç" in chars and ("é" in chars or "ê" in chars):
        return "pt"
    return None


def _detect_langs(plain_lyrics: str) -> list[str | None]:
    """Return Whisper language codes covering every major script present (handles bilingual code-switching)."""
    counts: dict[str, int] = {}
    for ch in plain_lyrics:
        cp = ord(ch)
        if 0x0900 <= cp <= 0x097F:
            counts["hi"] = counts.get("hi", 0) + 1
        elif 0x0A00 <= cp <= 0x0A7F:
            counts["pa"] = counts.get("pa", 0) + 1
        elif 0x0980 <= cp <= 0x09FF:
            counts["bn"] = counts.get("bn", 0) + 1
        elif 0x0A80 <= cp <= 0x0AFF:
            counts["gu"] = counts.get("gu", 0) + 1
        elif 0x0B80 <= cp <= 0x0BFF:
            counts["ta"] = counts.get("ta", 0) + 1
        elif 0x0C00 <= cp <= 0x0C7F:
            counts["te"] = counts.get("te", 0) + 1
        elif 0x0600 <= cp <= 0x06FF:
            counts["ar"] = counts.get("ar", 0) + 1
        elif 0x0400 <= cp <= 0x04FF:
            counts["ru"] = counts.get("ru", 0) + 1
        elif 0x3040 <= cp <= 0x30FF:
            counts["ja"] = counts.get("ja", 0) + 1
        elif 0xAC00 <= cp <= 0xD7AF:
            counts["ko"] = counts.get("ko", 0) + 1
        elif 0x4E00 <= cp <= 0x9FFF:
            counts["zh"] = counts.get("zh", 0) + 1
        elif 0x61 <= (cp | 32) <= 0x7A:
            counts["latin"] = counts.get("latin", 0) + 1
    non_latin = [(c, lg) for lg, c in counts.items() if lg != "latin" and c >= 6]
    if not non_latin:
        hint = _hint_latin_lang(plain_lyrics)
        return [hint] if hint else [None]
    non_latin.sort(reverse=True)
    top_lang = non_latin[0][1]
    if top_lang == "zh" and counts.get("ja", 0) >= 8:
        top_lang = "ja"
    if counts.get("latin", 0) >= 40:
        # Bilingual track (e.g. English + Hindi/Punjabi): anchor the Latin pass explicitly so intros don't guess te/ml.
        hint = _hint_latin_lang(plain_lyrics) or "en"
        return [hint, top_lang] if hint != top_lang else [top_lang]
    return [top_lang]


def _align_sequence(lyric_words: list[tuple[int, str, str]], asr_words: list[tuple[float, float, str, str, str]]) -> dict[int, tuple[float, float, float]]:
    """Global monotonic Needleman-Wunsch alignment mapping lyric word index -> (t0, t1, score)."""
    m, n = len(lyric_words), len(asr_words)
    if not m or not n:
        return {}
    gap_l, gap_a = -0.45, -0.45
    l_sk = [w[1] for w in lyric_words]
    l_cs = [w[2] for w in lyric_words]
    l_set = [frozenset(w[1]) for w in lyric_words]
    a_sk = [w[3] for w in asr_words]
    a_cs = [w[4] for w in asr_words]
    a_set = [frozenset(w[3]) for w in asr_words]

    # yield the GIL every 16 rows so audio and UI stay smooth
    sim_cache: dict[tuple[str, str], float] = {}
    dp = [[0.0] * (n + 1) for _ in range(m + 1)]
    bt = [bytearray(n + 1) for _ in range(m + 1)]  # 1=diag, 2=up (skip lyric), 3=left (skip asr)
    sim_rows = [[0.0] * n for _ in range(m)]
    for i in range(1, m + 1):
        dp[i][0] = i * gap_l
        bt[i][0] = 2
    for j in range(1, n + 1):
        dp[0][j] = j * gap_a
        bt[0][j] = 3
    for i in range(1, m + 1):
        if (i & 15) == 0:
            time.sleep(0)
        row = dp[i]
        prow = dp[i - 1]
        brow = bt[i]
        srow = sim_rows[i - 1]
        la, lc, ls = l_sk[i - 1], l_cs[i - 1], l_set[i - 1]
        for j in range(1, n + 1):
            b = a_sk[j - 1]
            key = (la, b)
            sv = sim_cache.get(key)
            if sv is None:
                sv = _sim(la, b, lc, a_cs[j - 1], ls, a_set[j - 1])
                sim_cache[key] = sv
            srow[j - 1] = sv
            sc = prow[j - 1] + sv
            up = prow[j] + gap_l
            lf = row[j - 1] + gap_a
            if sc >= up and sc >= lf:
                row[j] = sc
                brow[j] = 1
            elif up >= lf:
                row[j] = up
                brow[j] = 2
            else:
                row[j] = lf
                brow[j] = 3

    matches: dict[int, tuple[float, float, float]] = {}
    i, j = m, n
    while i > 0 and j > 0:
        move = bt[i][j]
        if move == 1:
            sim_v = sim_rows[i - 1][j - 1]
            if sim_v >= 0.65:
                matches[i - 1] = (asr_words[j - 1][0], asr_words[j - 1][1], sim_v)
            i -= 1
            j -= 1
        elif move == 2:
            i -= 1
        else:
            j -= 1
    return matches


def _build_line_times(lines: list[str], lyric_words: list[tuple[int, str, str]], matches: dict[int, tuple[float, float, float]], duration: float) -> tuple[list[dict], float]:
    n_lines = len(lines)
    by_line: list[list[tuple[int, float, float, float]]] = [[] for _ in range(n_lines)]
    for wi, (li, _, _) in enumerate(lyric_words):
        if wi in matches:
            t0, t1, sc = matches[wi]
            by_line[li].append((wi, t0, t1, sc))

    line_first_wi = [-1] * n_lines
    for wi, (li, _, _) in enumerate(lyric_words):
        if line_first_wi[li] < 0:
            line_first_wi[li] = wi

    anchors: list[tuple[int, float, float]] = []
    for li in range(n_lines):
        hits = by_line[li]
        if not hits:
            continue
        strong = [h for h in hits if h[3] >= 1.9]
        total_sc = sum(h[3] for h in hits)
        # Require either >=2 matched words or one strong word (>=4 chars) to avoid single-filler false jumps
        if len(hits) < 2 and not (strong and len(lyric_words[strong[0][0]][1]) >= 4):
            continue
        pick = min(strong or hits, key=lambda x: x[0])
        wi, t0, _, _ = pick
        offset_w = max(0, wi - line_first_wi[li])
        est = max(0.0, t0 - offset_w * 0.24)
        anchors.append((li, est, total_sc))

    # Drop impossible outlier anchors whose word jump compresses a multi-word line below 0.25s/line
    pruned: list[tuple[int, float]] = []
    for li, est, sc in anchors:
        if pruned:
            pli, pt = pruned[-1]
            min_dt = max(0.35, (li - pli) * 0.55)
            if est - pt < min_dt and sc < 4.5:
                continue
        pruned.append((li, est))

    times: list[float | None] = [None] * n_lines
    for li, est in pruned:
        times[li] = est
    anchors_clean = pruned
    match_frac = len(anchors_clean) / max(1, n_lines)
    if not anchors_clean:
        return [], 0.0

    # Interpolate any unmatched line smoothly between verified neighbor anchors
    for li in range(n_lines):
        if times[li] is not None:
            continue
        prev = next(((ai, at) for ai, at in reversed(anchors_clean) if ai < li), None)
        nxt = next(((ai, at) for ai, at in anchors_clean if ai > li), None)
        if prev and nxt:
            frac = (li - prev[0]) / (nxt[0] - prev[0])
            times[li] = prev[1] + frac * (nxt[1] - prev[1])
        elif nxt:
            times[li] = max(0.0, nxt[1] - (nxt[0] - li) * 2.8)
        elif prev:
            times[li] = min(max(0.0, duration - 1.0), prev[1] + (li - prev[0]) * 2.8)

    out = []
    prev_t = -1.0
    for li, txt in enumerate(lines):
        raw_t = times[li]
        base_t = prev_t + 0.15 if raw_t is None else float(raw_t)
        t = max(prev_t + 0.15, round(max(0.0, min(max(0.5, duration - 0.3), base_t)), 2))
        prev_t = t
        out.append({"t": t, "text": txt})
    return out, match_frac


def _line_is_non_latin(text: str) -> bool:
    non_lat = sum(1 for ch in text if ord(ch) >= 0x0400)
    lat = sum(1 for ch in text if 0x61 <= (ord(ch) | 32) <= 0x7A)
    return non_lat > lat and non_lat >= 2


def align_audio_to_lyrics(raw_int16: bytes, plain_lyrics: str, duration: float, uid: str = "", rate: int = 48000, use_cache: bool = True, vad_filter: bool = False) -> tuple[list[dict], dict]:
    """Align plain lyrics in any language to raw stereo int16 PCM via faster-whisper word DP."""
    if not raw_int16 or not plain_lyrics.strip():
        return [], {"ok": False, "reason": "empty"}
    if use_cache and uid:
        cached = load_cached(uid, plain_lyrics)
        if cached:
            return cached, {"ok": True, "cached": True, "match_frac": 1.0}
    if not available():
        return [], {"ok": False, "reason": "not_installed"}

    lines = [ln.strip() for ln in plain_lyrics.splitlines() if ln.strip()]
    if len(lines) < 2:
        return [], {"ok": False, "reason": "too_short"}

    lyric_words: list[tuple[int, str, str]] = []
    for li, txt in enumerate(lines):
        for w in _WORD_RE.findall(txt):
            sk = skeleton(w)
            if sk:
                lyric_words.append((li, sk, _consonants(sk)))

    langs = _detect_langs(plain_lyrics)

    _lower_thread_priority()
    t_start = time.perf_counter()
    audio_16k = _pcm_to_16k_mono(raw_int16, rate)
    det_langs = []
    matches: dict[int, tuple[float, float, float]] = {}
    total_asr = 0

    def run_pass(pass_langs: list[str | None], use_vad: bool):
        asr_rows = []
        used_langs = []
        for target_lang in pass_langs:
            raw_words, dl = transcribe_words(audio_16k, prompt="", language=target_lang, vad_filter=use_vad)
            if dl:
                used_langs.append(target_lang or dl)
            keep_nl = (len(pass_langs) == 2 and target_lang == pass_langs[1])
            keep_lat = (len(pass_langs) == 2 and target_lang == pass_langs[0])
            for t0, t1, w in raw_words:
                sk = skeleton(w)
                if not sk:
                    continue
                w_nl = _line_is_non_latin(w)
                if keep_nl and not w_nl:
                    continue
                if keep_lat and w_nl:
                    continue
                asr_rows.append((t0, t1, w, sk, _consonants(sk), w_nl))
        asr_rows.sort(key=lambda x: x[0])
        clean = [(x[0], x[1], x[2], x[3], x[4]) for x in asr_rows]
        m = _align_sequence(lyric_words, clean)
        a, mf = _build_line_times(lines, lyric_words, m, duration or (audio_16k.size / 16000.0))
        return a, mf, m, len(asr_rows), used_langs

    # Align all lyric words against one unified timeline so bilingual mixed lines anchor each other.
    aligned, match_frac, matches, total_asr, det_langs = run_pass(langs, vad_filter)

    # Music intros can fool Whisper's auto language detector into an unrelated language (e.g. km/ja/ru on Latin lyrics).
    # Retry with explicit "en" (and "hi" for Romanized Indic) keeping VAD off so loud beats don't drop singing.
    is_latin_only = not any(_line_is_non_latin(ln) for ln in lines)
    if is_latin_only and match_frac < 0.25:
        tried = set(det_langs) | set(langs)
        fallbacks = [lg for lg in ("en", "hi") if lg not in tried]
        for fb_lang in fallbacks:
            fb_aligned, fb_mf, fb_m, fb_n, fb_dl = run_pass([fb_lang], False)
            if fb_mf > match_frac:
                aligned, match_frac, matches, total_asr, det_langs = fb_aligned, fb_mf, fb_m, fb_n, fb_dl
            if match_frac >= 0.35:
                break

    elapsed = time.perf_counter() - t_start

    ok = len(aligned) == len(lines) and match_frac >= 0.20
    meta = {
        "ok": ok,
        "cached": False,
        "model": _state.model_info,
        "lang": "+".join(dict.fromkeys(det_langs)),
        "asr_words": total_asr,
        "matched_words": len(matches),
        "match_frac": round(match_frac, 3),
        "elapsed_s": round(elapsed, 2),
    }
    if ok and use_cache and uid:
        _save_cached(uid, plain_lyrics, aligned, meta)
    return (aligned if ok else []), meta

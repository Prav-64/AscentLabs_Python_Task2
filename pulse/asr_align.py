"""Optional multilingual forced lyric aligner powered by faster-whisper (CTranslate2).

Transcribes audio directly (99 languages + bilingual code-switching) into word-level
timestamps, matches words across scripts via a universal phonetic skeleton (Latin,
Devanagari, Gurmukhi, Bengali, Gujarati, CJK, Arabic, Cyrillic), aligns monotonically
with global DP, and caches results locally in .cache/<key>.asr.json for 0 ms replays.
"""
import hashlib
import json
import logging
import os
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from pulse.asr_dp import (
    _WORD_RE, _align_sequence, _build_line_times, _consonants, _detect_langs,
    _hint_latin_lang as _hint_latin_lang, _line_is_non_latin, _sim as _sim, skeleton,
)
from pulse.config import CACHE_DIR
from pulse.util import track_hash

log = logging.getLogger(__name__)

def _default_model() -> str:
    env = os.environ.get("PULSE_ASR_MODEL", "").strip()
    if env:
        return env
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() > 0:
            return "small"
    except Exception:
        pass
    # Keep CPU runs snappy on low-end laptops (tiny ~75 MB vs base ~145 MB).
    return "tiny" if (os.cpu_count() or 2) <= 4 else "base"


IDLE_UNLOAD_S = 90.0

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
        from faster_whisper import WhisperModel
        import ctranslate2
        has_cuda = not force_cpu and ctranslate2.get_cuda_device_count() > 0
        if has_cuda:
            _register_cuda_dlls()
        if not _state.model_resolved:
            _state.model_name = _default_model()
            _state.model_resolved = True
        candidates = []
        if has_cuda:
            candidates += [("cuda", "float16"), ("cuda", "int8_float16"), ("cuda", "int8")]
        candidates += [("cpu", "int8")]
        threads = max(1, min(4, (os.cpu_count() or 2) - 1))
        last_err = None
        for dev, ctype in candidates:
            try:
                log.info("loading faster-whisper '%s' on %s (%s)", _state.model_name, dev, ctype)
                _state.model = WhisperModel(_state.model_name, device=dev, compute_type=ctype, cpu_threads=threads)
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


def _trim_edges(audio_16k, sr: int = 16000):
    """Trim leading and trailing silence in pure NumPy so CPU Whisper skips dead intros/outros."""
    import numpy as np
    hop = sr // 20  # 50 ms windows
    n_win = audio_16k.size // hop
    if n_win < 40:
        return audio_16k, 0.0
    frames = audio_16k[:n_win * hop].reshape(n_win, hop)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    peak = float(np.max(rms))
    if peak < 1e-4:
        return audio_16k, 0.0
    active = np.flatnonzero(rms >= max(0.008, peak * 0.04))
    if active.size == 0:
        return audio_16k, 0.0
    pad = 10  # 0.5 s breathing room on each edge
    i0 = max(0, int(active[0]) - pad)
    i1 = min(n_win, int(active[-1]) + 1 + pad)
    if i0 <= 4 and i1 >= n_win - 4:
        return audio_16k, 0.0
    return audio_16k[i0 * hop:i1 * hop], (i0 * hop) / float(sr)


def transcribe_words(audio_16k, prompt: str = "", language: str | None = None, vad_filter: bool = False) -> tuple[list[tuple[float, float, str]], str]:
    trimmed, offset_s = _trim_edges(audio_16k)

    def run_once(model):
        with _lock:
            _state.last_used = time.monotonic()
            segments, info = model.transcribe(
                trimmed,
                language=language,
                initial_prompt=prompt or None,
                word_timestamps=True,
                condition_on_previous_text=False,
                vad_filter=vad_filter,
                beam_size=1,
                best_of=1,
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
                        words.append((float(w.start) + offset_s, float(w.end) + offset_s, txt))
            return words, getattr(info, "language", "") or ""

    try:
        return run_once(_get_model())
    except RuntimeError as exc:
        if "cuda" in _state.model_info and any(k in str(exc).lower() for k in ("cublas", "cudnn", "cuda")):
            log.warning("CUDA runtime missing (%s); falling back to CPU int8", exc)
            return run_once(_get_model(force_cpu=True))
        raise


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

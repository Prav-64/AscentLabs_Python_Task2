import logging
from bisect import bisect_right
from dataclasses import dataclass, field
import hashlib
import http.client
import json
import math
import os
import re
import threading
import time
from functools import lru_cache
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from pulse import timing
from pulse.config import APP_UA, CACHE_RANGES, PAREN_RE

log = logging.getLogger(__name__)

ERRORS = (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, RuntimeError,
          http.client.HTTPException)


def safe_urlopen(url: str, *, headers: dict[str, str] | None = None, timeout: float = 10.0):
    scheme = urlparse(url).scheme.lower()
    if scheme not in ("http", "https"):
        raise ValueError(f"Unsupported URL scheme: {scheme!r}")
    req = Request(url, headers=headers or {"User-Agent": APP_UA})
    return urlopen(req, timeout=timeout)

def eq_freqs(n: int) -> list[int]:
    n = max(5, min(10, int(n)))
    lo, hi = math.log10(32.0), math.log10(16000.0)
    return [int(round(10 ** (lo + (hi - lo) * i / (n - 1)))) for i in range(n)]

def fmt_freq(f: int) -> str:
    return f"{f / 1000:.1f}k".replace(".0k", "k") if f >= 1000 else str(f)

def resample_curve(vals: list[float], n: int) -> list[float]:
    n = max(5, min(10, int(n)))
    if not vals:
        return [0.0] * n
    if len(vals) == n:
        return [round(float(v), 1) for v in vals]
    m = len(vals)
    out = []
    for i in range(n):
        pos = i * (m - 1) / (n - 1)
        lo = int(math.floor(pos))
        hi = min(m - 1, lo + 1)
        frac = pos - lo
        out.append(round(vals[lo] * (1 - frac) + vals[hi] * frac, 1))
    return out

@lru_cache(maxsize=16384)
def track_hash(title: str) -> str:
    return hashlib.sha1(title.strip().lower().encode(), usedforsecurity=False).hexdigest()[:16]

ARTIST_SPLIT_RE = re.compile(r",|&| x |\bfeat\.?\s|\bft\.?\s", re.IGNORECASE)

def artist_parts(artist: str) -> tuple[str, ...]:
    parts = {p.strip() for p in ARTIST_SPLIT_RE.split((artist or "").replace(" - Topic", "").casefold()) if p.strip()}
    return tuple(sorted(parts))

def split_artists(artist: str) -> list[str]:
    seen, out = set(), []
    for part in ARTIST_SPLIT_RE.split((artist or "").replace(" - Topic", "")):
        name = part.strip()
        key = name.casefold()
        if name and key not in seen:
            seen.add(key)
            out.append(name)
    return out

def has_artist(artists: str, target: str) -> bool:
    wanted = (target or "").replace(" - Topic", "").strip().casefold()
    return bool(wanted) and wanted in artist_parts(artists)

def clean_title(title: str) -> str:
    return re.sub(r"\s+", " ", PAREN_RE.sub("", title)).strip().lower()

PROFANE_RE = re.compile(r"\b(\w*fuck\w*|bitch\w*|gmfu|stfu)\b", re.I)

@lru_cache(maxsize=2048)
def is_profane(text: str) -> bool:
    return bool(PROFANE_RE.search(text or ""))

def is_explicit_item(obj: dict) -> bool:
    if obj.get("isExplicit"):
        return True
    return any("explicit" in str(b).lower() for b in (obj.get("badges") or []))

def is_playlist_link(text: str) -> bool:
    return "list=" in text or "youtube.com/playlist" in text

def fmt_time(sec: float) -> str:
    s = max(0, int(sec))
    return f"{s // 60}:{s % 60:02d}"

def fmt_bytes(n: float) -> str:
    if n < 1024:
        return f"{int(n)} B"
    if n < 1048576:
        return f"{n / 1024:.1f} KB"
    if n < 1073741824:
        return f"{n / 1048576:.1f} MB"
    return f"{n / 1073741824:.2f} GB"

def parse_duration(val) -> float:
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str) and ":" in val:
        p = [int(x) for x in val.split(":") if x.isdigit()]
        if len(p) == 2:
            return float(p[0] * 60 + p[1])
        if len(p) == 3:
            return float(p[0] * 3600 + p[1] * 60 + p[2])
    return 0.0

STAMP_RE = re.compile(r"\[(\d{1,3}):(\d{2}(?:[.:]\d{1,3})?)\]")
OFFSET_RE = re.compile(r"\[offset:\s*([+-]?\d+)\]", re.I)
LINK_RE = re.compile(r'"?(?:file:|https?://|[A-Za-z]:[\\/]|\\\\|/(?:home|Users)/)')

def parse_lrc(text: str) -> list[dict]:
    lines: list[dict] = []
    shift_match = OFFSET_RE.search(text)
    shift = int(shift_match[1]) / 1000 if shift_match else 0.0
    for ln in text.splitlines():
        stamps = STAMP_RE.findall(ln)
        words = re.sub(r"<[\d:.]+>", "", STAMP_RE.sub("", ln)).strip()
        if words:
            lines += [{"t": round(max(0.0, int(m) * 60 + float(s.replace(":", ".")) - shift), 2), "text": words} for m, s in stamps]
    return sorted(lines, key=lambda x: x["t"])

def only_links(text: str) -> bool:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return bool(lines) and sum(bool(LINK_RE.match(ln)) for ln in lines) * 2 >= len(lines)

def line_at(times: list, at: float, hint: int = -1) -> int:
    # normal playback is on the same line or the next one, so try those before searching
    for i in (hint, hint + 1):
        if -1 <= i < len(times) and (i < 0 or times[i] <= at) and (i + 1 >= len(times) or at < times[i + 1]):
            return i
    return bisect_right(times, at) - 1


def spread_lines(text: str, duration: float, audio_pcm: bytes | None = None) -> list[dict]:
    """Predict line times using the compact MLP + online model, snapped to vocals/beats when audio is ready."""
    words: list[str] = []
    rests: list[int] = []
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln or (ln.startswith("[") and ln.endswith("]")) or re.fullmatch(r"(verse|chorus|bridge|intro|outro|hook|pre-?chorus)\s*\d*\s*:", ln, re.I):
            if rests:
                rests[-1] = 1
        elif timing.is_lyric_line(ln):
            words.append(ln)
            rests.append(0)
    if len(words) < 4 or duration < 30:
        return []
    script = timing.detect_script(" ".join(words))
    rel = timing.predict_weights(words, rests[:-1] + [0], script)
    if audio_pcm:
        from pulse import align
        env = align.analyze_pcm(audio_pcm, vocal_model=timing.vocal_model())
        if env is not None:
            return align.align_lines(words, rel, duration, env, timing.intro(), timing.outro(), timing.align_params())
    start = min(duration * timing.intro(), 30)
    end = duration - min(duration * timing.outro(), 30)
    if end <= start + 1.0:
        start, end = duration * 0.05, duration * 0.95
    at, step, lines = start, (end - start) / sum(rel), []
    for word, weight in zip(words, rel):
        lines.append({"t": round(at, 2), "text": word})
        at += weight * step
    return lines

class YtdlpLogger:
    def debug(self, msg): pass
    def info(self, msg): pass
    def error(self, msg): pass
    @staticmethod
    def warning(msg):
        if "JavaScript runtime" in msg or "challenge" in msg:
            log.warning("yt-dlp: %s", msg)

@dataclass
class _WriteState:
    written: dict = field(default_factory=dict)


_write_state = _WriteState()
_written_lock = threading.Lock()


def write_json(path: str, data, **options):
    temp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        text = json.dumps(data, **options)
        digest = hash(text)
        with _written_lock:
            if os.path.exists(path) and _write_state.written.get(path) == (digest, os.stat(path).st_mtime_ns):
                return
        with open(temp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(temp, path)
        mtime = os.stat(path).st_mtime_ns
        with _written_lock:
            _write_state.written[path] = (digest, mtime)
    except OSError as exc:
        try:
            if os.path.exists(temp):
                os.remove(temp)
        except OSError:
            pass
        log.warning("save failed for %s: %s", path, exc)
        raise

def _set_aside(path: str):
    try:
        os.replace(path, f"{path}.{int(time.time())}.corrupt")
        log.warning("damaged file set aside: %s", path)
    except OSError:
        log.debug("could not move corrupt file aside: %s", path, exc_info=True)

def read_json(path: str, default):
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except OSError:
        return default
    except (ValueError, RecursionError):
        _set_aside(path)
        return default
    if isinstance(default, (dict, list)) and not isinstance(data, type(default)):
        _set_aside(path)
        return default
    return data

def number(value, default=0.0, low=0.0, high=1e12) -> float:
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return max(low, min(high, value)) if math.isfinite(value) else default

def hd_art(url: str) -> str:
    """YouTube Music covers come at whatever size the address asks for, so ask for a sharp one."""
    return re.sub(r"=w\d+-h\d+", "=w800-h800", url)

def clean_prefs(prefs: dict, defaults: dict) -> dict:
    limits = {"vividness": (0, 1), "viz_gain": (0, 1), "viz_alpha": (0.2, 1), "viz_count": (8, 64), "viz_width": (0.4, 0.95), "blur": (0, 1), "anim": (0, 3), "radius": (5, 25),
              "volume": (0, 1), "aura_smooth": (0, 0.2), "aura_gain": (0.2, 1.5), "pos": (0, 1e7), "side_share": (0.16, 0.32), "player_share": (0.3, 0.68)}
    out = {}
    for key, value in prefs.items():
        if key in limits:
            value = number(value, None, *limits[key])
            if value is None:
                continue
        elif key == "color":
            if not (isinstance(value, str) and re.fullmatch(r"(#[0-9a-fA-F]{6})?", value)):
                continue
        elif key == "eq":
            if not (isinstance(value, list) and 5 <= len(value) <= 10):
                continue
            value = [number(v, 0.0, -12, 12) for v in value]
        elif key in CACHE_RANGES:
            from pulse.limits import is_valid_limit
            if not is_valid_limit(key, value):
                continue
        elif (
            (key in defaults and not isinstance(value, type(defaults[key])))
            or (key in ("last", "list_name", "cache_level") and not isinstance(value, str))
        ):
            continue
        out[key] = value
    return out

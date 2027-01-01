import logging
from bisect import bisect_right
import colorsys
import hashlib
import http.client
import io
import json
import math
import os
import re
import threading
import time
from functools import lru_cache
from typing import Any, cast
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from PIL import Image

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

@lru_cache(maxsize=1024)
def hex_rgba(col: str, a: int = 255) -> tuple[int, int, int, int]:
    c = col.lstrip("#")
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), a)

def hex_colorref(col: str) -> int:
    r, g, b, _ = hex_rgba(col)
    return r | (g << 8) | (b << 16)

def hsv_hex(h: float, s: float, v: float) -> str:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}"

def fallback_seed(key: str) -> tuple[int, int, int]:
    h = int(track_hash(key)[:4], 16) / 65535.0
    r, g, b = colorsys.hsv_to_rgb(h, 0.52, 0.78)
    return (int(r * 255), int(g * 255), int(b * 255))

@lru_cache(maxsize=8)
def cover_palette(raw: bytes | None, seed: tuple) -> list[str]:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    img = QImage.fromData(raw) if raw else QImage()
    if img.isNull():
        return [f"#{seed[0]:02x}{seed[1]:02x}{seed[2]:02x}"] * 4
    img = img.scaled(48, 48, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    import numpy as np

    img = img.convertToFormat(QImage.Format.Format_RGB888)
    raw8 = np.frombuffer(img.constBits(), np.uint8).reshape(48, img.bytesPerLine())[:, :144].reshape(-1, 3)
    # the same rounding as QColor.redF()
    rgb = ((raw8.astype(np.float32) * np.float32(257)) / np.float32(65535)).astype(np.float64)
    r, g, b = rgb.T
    v = rgb.max(1)
    spread = v - rgb.min(1)
    s = spread / np.maximum(v, 1e-12)
    keep = (s >= 0.18) & (v >= 0.2)
    r, g, b, v, s, spread = r[keep], g[keep], b[keep], v[keep], s[keep], spread[keep]
    rc, gc, bc = (v - r) / spread, (v - g) / spread, (v - b) / spread
    h = np.where(r == v, bc - gc, np.where(g == v, 2.0 + rc - bc, 4.0 + gc - rc))
    slots = ((h / 6.0) % 1.0 * 24 + 0.5).astype(np.intp) % 24
    weight = s * v
    sums = np.stack([np.bincount(slots, w, 24) for w in (weight, r * weight, g * weight, b * weight)], 1)
    found = {i: row for i, row in enumerate(sums.tolist()) if row[0] > 0}
    total = sum(slot[0] for slot in found.values())
    if total < 25:
        return ["#d8d8d8", "#b4b4b4", "#d8d8d8", "#b4b4b4"]
    out = []
    for weight, r, g, b in sorted(found.values(), reverse=True)[:4]:
        if weight < total * 0.04:
            break
        h, s, v = colorsys.rgb_to_hsv(r / weight, g / weight, b / weight)
        r, g, b = colorsys.hsv_to_rgb(h, s, max(0.75, v))
        out.append(f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}")
    return (out * 4)[:4]

@lru_cache(maxsize=64)
def extract_seed_color(raw: bytes | None, key: str) -> tuple[int, int, int]:
    if raw:
        try:
            im = Image.open(io.BytesIO(raw)).convert("RGB").resize((36, 36), Image.Resampling.BILINEAR)
            pixels = im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata()
            bins = [[0.0, 0.0, 0.0, 0.0] for _ in range(24)]
            coloured = 0
            for r, g, b in cast(Any, pixels):
                h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
                if v < 0.14 or v > 0.96 or s < 0.16:
                    continue
                coloured += 1
                w = (s ** 1.65) * (0.45 + 0.55 * (1.0 - abs(v - 0.62)))
                slot = bins[int(h * 24) % 24]
                slot[0] += w
                slot[1] += r * w
                slot[2] += g * w
                slot[3] += b * w
            best = max(bins, key=lambda x: x[0])
            if best[0] > 0.5 and coloured > 36 * 36 * 0.05:
                return (int(best[1] / best[0]), int(best[2] / best[0]), int(best[3] / best[0]))
            return (150, 150, 150)
        except ERRORS:
            log.debug("ignored", exc_info=True)
    return fallback_seed(key)

def theme_palette(colors: list[str], mode: str = "Dynamic", vivid: float = 0.65, pick: str = "") -> list[str]:
    """Adjust visualizer and aura hues so every theme mode drives them consistently."""
    base = (list(colors) * 4)[:4] if colors else ["#d8d8d8", "#b8b8b8", "#d8d8d8", "#b8b8b8"]
    v = max(0.0, min(1.0, float(vivid)))
    if mode == "Mono":
        shades = []
        for hx in base:
            r, g, b, _ = hex_rgba(hx)
            lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
            gray = int(round(max(0.60, min(0.95, 0.56 + 0.38 * lum)) * 255))
            shades.append(f"#{gray:02x}{gray:02x}{gray:02x}")
        return shades
    out = []
    for idx, hx in enumerate(base):
        src = pick if (pick and idx == 0) else hx
        r, g, b, _ = hex_rgba(src)
        h, s, val = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        if mode == "Expressive":
            s = min(1.0, max(0.28, s) * (0.95 + 0.55 * v)) if s >= 0.06 else 0.0
            val = max(0.84, min(1.0, val * 1.08 + 0.06 * v))
        elif mode == "AMOLED":
            s = min(0.96, max(0.22, s) * (0.85 + 0.45 * v)) if s >= 0.06 else 0.0
            val = max(0.88, min(1.0, val * 1.12 + 0.08))
        else:
            s = min(0.88, s * (0.65 + 0.45 * v))
            val = max(0.74, min(0.96, val))
        out.append(hsv_hex(h, s, val))
    return out


def build_theme(rgb: tuple[int, int, int], vivid: float = 0.65, mode: str = "Dynamic") -> dict[str, str]:
    h, s, _ = colorsys.rgb_to_hsv(rgb[0] / 255, rgb[1] / 255, rgb[2] / 255)
    v = max(0.0, min(1.0, vivid))
    sat = s
    grey = s < 0.08
    if grey:
        v = 0.0
    # a grey has no real hue (it reads as 0, which is red), so it must not be saturated in any mode
    if grey or mode == "Mono":
        base_s = acc_s = 0.0
    elif mode == "Expressive":
        base_s, acc_s = (0.20 + 0.56 * v) * max(0.50, s), min(1.0, 0.48 + 0.52 * v)
    elif mode == "AMOLED":
        base_s, acc_s = (0.06 + 0.18 * v) * max(0.40, s), min(0.96, 0.38 + 0.58 * v)
    else:
        base_s, acc_s = (0.08 + 0.30 * v) * max(0.35, s), min(0.84, 0.22 + 0.52 * v)

    acc_s = min(acc_s, sat * (1.35 if mode in ("Expressive", "AMOLED") else 1.2))

    bg_v = 0.00 if mode == "AMOLED" else (0.060 + 0.030 * v if mode == "Expressive" else 0.068 + 0.022 * v)
    card_v = 0.048 if mode == "AMOLED" else (0.118 + 0.042 * v if mode == "Expressive" else 0.112 + 0.032 * v)
    field_v = 0.105 if mode == "AMOLED" else (0.180 + 0.045 * v if mode == "Expressive" else 0.168 + 0.036 * v)
    acc_v = 0.92 + 0.08 * v if mode in ("AMOLED", "Expressive") else 0.86 + 0.12 * v

    return {
        "bg": "#000000" if mode == "AMOLED" else hsv_hex(h, base_s * 0.88, bg_v),
        "card": hsv_hex(h, base_s, card_v),
        "field": hsv_hex(h, base_s * 1.05, field_v),
        "hover": hsv_hex(h, base_s * 1.05, field_v + 0.060),
        "line": hsv_hex(h, base_s * (0.95 if mode == "AMOLED" else 0.85), field_v + (0.110 if mode == "AMOLED" else 0.095)),
        "accent": "#e8e8e8" if mode == "Mono" else hsv_hex(h, acc_s, acc_v),
        "accent_hi": "#ffffff" if mode == "Mono" else hsv_hex(h, acc_s * 0.80, min(1.0, acc_v + 0.06)),
        "on_accent": "#111111" if mode == "Mono" else hsv_hex(h, acc_s * 0.65, 0.10),
        "tonal": hsv_hex(h, 0.0 if mode == "Mono" else acc_s * 0.72, 0.24 if mode == "Mono" else 0.22 + 0.12 * v),
        "tonal_hi": hsv_hex(h, 0.0 if mode == "Mono" else acc_s * 0.72, 0.32 if mode == "Mono" else 0.30 + 0.12 * v),
        "on_tonal": "#f5f5f5" if mode == "Mono" else hsv_hex(h, acc_s * 0.16, 0.96),
        "text": "#f5f3f8" if mode != "Mono" else "#f4f4f4",
        "muted": "#c3bfcc" if mode != "Mono" else "#bcbcbc",
        "dim": "#8d8897" if mode != "Mono" else "#848484",
    }

class YtdlpLogger:
    def debug(self, msg): pass
    def info(self, msg): pass
    def error(self, msg): pass
    @staticmethod
    def warning(msg):
        if "JavaScript runtime" in msg or "challenge" in msg:
            print(f"[yt-dlp] {msg}")

_written: dict = {}
_written_lock = threading.Lock()


def write_json(path: str, data, **options):
    temp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        text = json.dumps(data, **options)
        digest = hash(text)
        with _written_lock:
            if os.path.exists(path) and _written.get(path) == (digest, os.stat(path).st_mtime_ns):
                return
        with open(temp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(temp, path)
        mtime = os.stat(path).st_mtime_ns
        with _written_lock:
            _written[path] = (digest, mtime)
    except OSError as exc:
        try:
            if os.path.exists(temp):
                os.remove(temp)
        except OSError:
            pass
        print(f"[Save] {path}: {exc}")

def _set_aside(path: str):
    try:
        os.replace(path, f"{path}.{int(time.time())}.corrupt")
        print(f"[Data] Damaged file set aside: {path}")
    except OSError:
        log.debug("ignored", exc_info=True)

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
        elif key in defaults and not isinstance(value, type(defaults[key])):
            continue
        elif key in ("last", "list_name", "cache_level") and not isinstance(value, str):
            continue
        out[key] = value
    return out

def blend(a, b, t):
    x, y = hex_rgba(a), hex_rgba(b)
    r, g, b = (int(x[i] + (y[i] - x[i]) * t) for i in range(3))
    return f"#{r:02x}{g:02x}{b:02x}"

import colorsys
import io
import logging
from functools import lru_cache
from typing import Any, cast

from PIL import Image

from pulse.util import ERRORS, track_hash

log = logging.getLogger(__name__)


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
    # Match QColor.redF() rounding.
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
            gray = round(max(0.60, min(0.95, 0.56 + 0.38 * lum)) * 255)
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
        elif mode == "Midnight":
            s = min(0.72, s * (0.50 + 0.35 * v)) if s >= 0.06 else 0.0
            val = max(0.72, min(0.92, val * 0.92 + 0.06))
        elif mode == "Soft":
            s = min(0.48, s * (0.34 + 0.24 * v)) if s >= 0.06 else 0.0
            val = max(0.78, min(0.93, val * 0.90 + 0.10))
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
    if mode == "Midnight":
        surf_h = 0.62
        surf_s = 0.30 + 0.16 * v
        acc_s = 0.0 if grey else min(0.68, max(0.28, sat * (0.75 + 0.30 * v)))
        acc_v = 0.84 + 0.12 * v
        bg_v, card_v, field_v = 0.072, 0.118, 0.172
        return {
            "bg": hsv_hex(surf_h, surf_s * 0.95, bg_v),
            "card": hsv_hex(surf_h, surf_s, card_v),
            "field": hsv_hex(surf_h, surf_s * 1.05, field_v),
            "hover": hsv_hex(surf_h, surf_s * 1.05, field_v + 0.058),
            "line": hsv_hex(surf_h, surf_s * 0.85, field_v + 0.095),
            "accent": "#c8d6f5" if grey else hsv_hex(h, acc_s, acc_v),
            "accent_hi": "#e5edff" if grey else hsv_hex(h, acc_s * 0.78, min(1.0, acc_v + 0.07)),
            "on_accent": "#101622" if grey else hsv_hex(h, acc_s * 0.65, 0.10),
            "tonal": hsv_hex(surf_h if grey else h, 0.22 if grey else acc_s * 0.65, 0.24),
            "tonal_hi": hsv_hex(surf_h if grey else h, 0.22 if grey else acc_s * 0.65, 0.32),
            "on_tonal": "#eef2fb" if grey else hsv_hex(h, acc_s * 0.14, 0.96),
            "text": "#eef1f8",
            "muted": "#b4bdd2",
            "dim": "#7f89a1",
        }
    if mode == "Soft":
        base_s = 0.0 if grey else (0.06 + 0.12 * v) * max(0.35, s)
        acc_s = 0.0 if grey else min(0.52, sat * (0.55 + 0.30 * v))
        bg_v, card_v, field_v = 0.105, 0.148, 0.200
        acc_v = 0.86 + 0.08 * v
        return {
            "bg": hsv_hex(h, base_s * 0.8, bg_v),
            "card": hsv_hex(h, base_s, card_v),
            "field": hsv_hex(h, base_s * 1.05, field_v),
            "hover": hsv_hex(h, base_s * 1.05, field_v + 0.052),
            "line": hsv_hex(h, base_s * 0.75, field_v + 0.085),
            "accent": "#dedae3" if grey else hsv_hex(h, acc_s, acc_v),
            "accent_hi": "#f2eff5" if grey else hsv_hex(h, acc_s * 0.75, min(1.0, acc_v + 0.06)),
            "on_accent": "#1a181e",
            "tonal": hsv_hex(h, 0.0 if grey else acc_s * 0.55, 0.26),
            "tonal_hi": hsv_hex(h, 0.0 if grey else acc_s * 0.55, 0.33),
            "on_tonal": "#f2f0f4",
            "text": "#f1eff4",
            "muted": "#beb9c6",
            "dim": "#8c8696",
        }
    # A grey has no real hue (it reads as 0, which is red), so keep it neutral in every mode.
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


def blend(a: str, b: str, t: float) -> str:
    x, y = hex_rgba(a), hex_rgba(b)
    r, g, b_ = (int(x[i] + (y[i] - x[i]) * t) for i in range(3))
    return f"#{r:02x}{g:02x}{b_:02x}"

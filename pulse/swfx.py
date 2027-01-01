import math
import numpy as np

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QUrl, Slot
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtQml import qmlRegisterType
from PySide6.QtQuick import QQuickPaintedItem

_registered = False


def register():
    global _registered
    if not _registered:
        qmlRegisterType(SwBackdrop, "Pulse", 1, 0, "SwBackdrop")
        qmlRegisterType(SwViz, "Pulse", 1, 0, "SwViz")
        _registered = True


def _qcolor(hx: str, fallback: str = "#101014") -> QColor:
    c = QColor(hx)
    return c if c.isValid() else QColor(fallback)


def _ign(h: int, w: int) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    return (np.mod(52.9829189 * np.mod(xx * 0.06711056 + yy * 0.00583715, 1.0), 1.0) - 0.5)


def _radial_sprite(size: int, hx: str, peak_alpha: float) -> QImage:
    size = max(32, int(size))
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    dx = (xx + 0.5) / size - 0.5
    dy = (yy + 0.5) / size - 0.5
    r2 = (dx * dx + dy * dy) * 4.0
    fall = np.exp(-3.2 * r2) * np.clip((1.0 - r2) * 2.2, 0.0, 1.0)
    alpha = np.clip(fall * peak_alpha, 0.0, 1.0)
    # IGN dither kills concentric 8-bit rings on soft Software-mode radial glows
    d = _ign(size, size) * (1.0 / 255.0) * (alpha > 0.004)
    c = _qcolor(hx, "#888888")
    buf = np.empty((size, size, 4), dtype=np.uint8)
    buf[..., 0] = np.clip((c.blue() * alpha + d * 255.0), 0, 255).astype(np.uint8)
    buf[..., 1] = np.clip((c.green() * alpha + d * 255.0), 0, 255).astype(np.uint8)
    buf[..., 2] = np.clip((c.red() * alpha + d * 255.0), 0, 255).astype(np.uint8)
    buf[..., 3] = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)
    return QImage(buf.data, size, size, size * 4, QImage.Format.Format_ARGB32_Premultiplied).copy()


def _cover_sdf_sprites(cx, cy, bw, bh, reach, rise, corner, hues) -> list[tuple[QRectF, QImage]]:
    # half-res rounded-box SDF split into 4 smoothly-weighted hollow side masks (zero corner seams)
    box_w = bw + 2.0 * reach
    box_h = bh + 2.0 * rise
    scale = 0.5
    sw = max(32, int(round(box_w * scale)))
    sh = max(32, int(round(box_h * scale)))
    tuck = max(box_w, box_h) / 64.0
    hbw = max(1.0, bw * 0.5 - tuck)
    hbh = max(1.0, bh * 0.5 - tuck)
    cr = max(2.0, corner - tuck)
    rw = max(1.0, reach)
    rh = max(1.0, rise)
    x0 = cx - box_w * 0.5
    y0 = cy - box_h * 0.5

    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    px = (xx + 0.5) / scale - box_w * 0.5
    py = (yy + 0.5) / scale - box_h * 0.5
    ox = np.sign(px) * np.maximum(np.abs(px) - hbw + cr, 0.0)
    oy = np.sign(py) * np.maximum(np.abs(py) - hbh + cr, 0.0)
    ln = np.sqrt(ox * ox + oy * oy)
    d = ln - cr
    u = np.maximum(d, 0.0) * np.sqrt((ox / rw) ** 2 + (oy / rh) ** 2) / np.maximum(ln, 0.001)
    mask = (d > -1.0) & (u < 1.0)
    depth = np.clip(u, 0.0, 1.0) / 0.48
    s_u = np.clip((1.0 - u) / 0.4, 0.0, 1.0)
    s_u = s_u * s_u * (3.0 - 2.0 * s_u)
    s_d = np.clip((d + 1.0) / 1.5, 0.0, 1.0)
    s_d = s_d * s_d * (3.0 - 2.0 * s_d)
    base_a = np.where(mask, np.exp(-depth * depth) * 0.62 * s_u * s_d, 0.0).astype(np.float32)

    nx = px / hbw
    ny = py / hbh
    wx = np.power(nx, 6)
    wy = np.power(ny, 6)
    ws = np.maximum(wx + wy, 1e-6)
    wx /= ws
    wy /= ws
    weights = (
        wy * (ny >= 0.0),
        wx * (nx <= 0.0),
        wx * (nx >= 0.0),
        wy * (ny <= 0.0),
    )
    gn = _ign(sh, sw)
    out = []
    for side_w, hx in zip(weights, hues):
        a = base_a * side_w
        nz = a > 0.004
        if not np.any(nz):
            out.append((QRectF(), QImage()))
            continue
        ys, xs = np.nonzero(nz)
        r0, r1 = int(ys.min()), int(ys.max()) + 1
        c0, c1 = int(xs.min()), int(xs.max()) + 1
        sub_a = a[r0:r1, c0:c1]
        sub_n = gn[r0:r1, c0:c1] * (sub_a > 0.004)
        col = _qcolor(hx, "#888888")
        ch, cw = r1 - r0, c1 - c0
        buf = np.empty((ch, cw, 4), dtype=np.uint8)
        buf[..., 0] = np.clip(col.blue() * sub_a + sub_n, 0, 255).astype(np.uint8)
        buf[..., 1] = np.clip(col.green() * sub_a + sub_n, 0, 255).astype(np.uint8)
        buf[..., 2] = np.clip(col.red() * sub_a + sub_n, 0, 255).astype(np.uint8)
        buf[..., 3] = np.clip(sub_a * 255.0, 0, 255).astype(np.uint8)
        dest = QRectF(x0 + c0 / scale, y0 + r0 / scale, cw / scale, ch / scale)
        out.append((dest, QImage(buf.data, cw, ch, cw * 4, QImage.Format.Format_ARGB32_Premultiplied).copy()))
    return out


class SwBackdrop(QQuickPaintedItem):
    """Low-res cached RGB32 backdrop with seamless additive SDF Cover and drifting Ambient/Glow sprites."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setOpaquePainting(True)
        self.setAntialiasing(False)
        self.setSmooth(False)
        self.setRenderTarget(QQuickPaintedItem.RenderTarget.Image)
        self._tex_size = QSize(0, 0)
        self._bg_key = None
        self._bg_img: QImage | None = None
        self._bg_color = QColor("#101014")
        self._aura_key = None
        self._sprites: list[tuple[QRectF, QImage]] = []
        self._mode = ""
        self._active = False
        self._gain = 1.0
        self._opacity = 1.0
        self._phase = 0.0
        self._levels = (0.0, 0.0, 0.0, 0.0, 0.0)
        self._cover = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 18.0)
        self._hues = ("#888888",) * 4
        self._dirty_prev: QRect | None = None
        self._full_dirty = True
        self._is_dark = True

    def _sync_tex_size(self, w: int, h: int):
        # Soft blurred backdrop + aura never need 2x HiDPI; cap width at 960px to cut Software blit ~16x
        scale = min(1.0, 960.0 / max(1, w))
        sz = QSize(max(1, int(round(w * scale))), max(1, int(round(h * scale))))
        if sz != self._tex_size:
            self._tex_size = sz
            self.setTextureSize(sz)

    def _rebuild_bg(self, w: int, h: int, bg_url: str, bg_hex: str, tonal_hex: str, glassy: bool, coverbg: bool):
        self._sync_tex_size(w, h)
        self._bg_color = _qcolor(bg_hex)
        self._is_dark = (self._bg_color.red() * 0.299 + self._bg_color.green() * 0.587 + self._bg_color.blue() * 0.114) < 128
        tw, th = self._tex_size.width(), self._tex_size.height()
        img = QImage(tw, th, QImage.Format.Format_RGB32)
        img.fill(self._bg_color)
        p = QPainter(img)
        if glassy:
            if coverbg and bg_url:
                local = QUrl(bg_url).toLocalFile()
                src = QImage(local) if local else QImage()
                if not src.isNull():
                    scaled = src.scaled(tw, th, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                        Qt.TransformationMode.SmoothTransformation)
                    sx, sy = (scaled.width() - tw) // 2, (scaled.height() - th) // 2
                    p.drawImage(0, 0, scaled, sx, sy, tw, th)
            else:
                tg = QLinearGradient(0, 0, 0, th)
                tg.setColorAt(0.0, _qcolor(tonal_hex, bg_hex))
                tg.setColorAt(1.0, self._bg_color)
                p.setOpacity(0.55)
                p.fillRect(0, 0, tw, th, tg)
        p.end()
        self._bg_img = img
        self._dirty_prev = None
        self._full_dirty = True

    def _rebuild_sprites(self, w: int, h: int):
        mode = self._mode
        hues = self._hues
        if mode == "Cover":
            cx, cy, bw, bh, reach, rise, _, corner = self._cover
            self._sprites = _cover_sdf_sprites(cx, cy, bw, bh, reach, rise, corner, hues)
        elif mode == "Ambient":
            sz = max(140, min(280, int(min(w, h) * 0.36)))
            self._sprites = [(QRectF(0, 0, sz * 1.9, sz * 1.9), _radial_sprite(sz, hx, peak))
                             for hx, peak in zip(hues, (0.36, 0.43, 0.32, 0.42))]
        elif mode == "Glow":
            sz = max(160, min(320, int(min(w, h) * 0.42)))
            self._sprites = [(QRectF(0, 0, sz * 1.9, sz * 1.9), _radial_sprite(sz, hx, 0.46)) for hx in hues]
        else:
            self._sprites = []
        self._dirty_prev = None
        self._full_dirty = True

    def _sprite_positions(self, w: int, h: int):
        ph = self._phase
        if self._mode == "Ambient":
            return (
                (0.12 + 0.07 * math.sin(ph), 0.14 + 0.06 * math.cos(ph * 1.3), 0.34 + 0.22 * self._levels[4]),
                (0.08 + 0.08 * math.sin(ph + 2.1), 0.86 + 0.05 * math.cos(ph * 1.7 + 1.0), 0.38 + 0.30 * self._levels[0]),
                (0.88 + 0.06 * math.sin(ph + 3.4), 0.18 + 0.07 * math.cos(ph * 1.5 + 2.0), 0.30 + 0.20 * self._levels[1]),
                (0.90 + 0.07 * math.sin(ph + 4.9), 0.84 + 0.06 * math.cos(ph * 1.2 + 3.1), 0.36 + 0.28 * self._levels[0]),
            )
        return (
            (0.10 + 0.05 * math.sin(ph), 0.08 + 0.05 * math.cos(ph), 0.34 + 0.32 * self._levels[0]),
            (0.05 + 0.05 * math.sin(ph + 1.7), 0.75 + 0.05 * math.cos(ph + 3.4), 0.34 + 0.34 * self._levels[0]),
            (0.52 + 0.05 * math.sin(ph + 3.1), 0.42 + 0.05 * math.cos(ph + 6.2), 0.28 + 0.24 * self._levels[1]),
            (0.98 + 0.05 * math.sin(ph + 4.6), 0.55 + 0.05 * math.cos(ph + 9.2), 0.34 + 0.32 * self._levels[0]),
        )

    def _aura_bounds(self, w: int, h: int) -> QRect:
        if not self._sprites:
            return QRect()
        if self._mode == "Cover":
            box = QRectF()
            for dest, sp in self._sprites:
                if not sp.isNull():
                    box = box.united(dest)
            return box.toAlignedRect().intersected(QRect(0, 0, w, h))
        box = QRectF()
        for (dest, _), (fx, fy, _) in zip(self._sprites, self._sprite_positions(w, h)):
            dw, dh = dest.width(), dest.height()
            box = box.united(QRectF(fx * w - dw * 0.5, fy * h - dh * 0.5, dw, dh))
        return box.toAlignedRect().intersected(QRect(0, 0, w, h))

    @Slot(str, str, str, bool, bool)
    def configure(self, bg_url: str, bg_hex: str, tonal_hex: str, glassy: bool, coverbg: bool):
        w, h = max(1, int(self.width())), max(1, int(self.height()))
        key = (w, h, bg_url, bg_hex, tonal_hex, bool(glassy), bool(coverbg))
        if key == self._bg_key:
            return
        self._bg_key = key
        self._rebuild_bg(w, h, bg_url, bg_hex, tonal_hex, bool(glassy), bool(coverbg))
        self.update()

    @Slot(str, bool, str, str, str, str, float, float, float, "QVariantList", float, float, float, float, float, float, float, float)
    def setAura(self, mode, active, c0, c1, c2, c3, gain, aura_op, phase, levels, cx, cy, bw, bh, reach, rise, top_fade, corner):
        w, h = max(1, int(self.width())), max(1, int(self.height()))
        lv = tuple(float(levels[i]) if i < len(levels) else 0.0 for i in range(5))
        hues = (c0, c1, c2, c3)
        cover = (float(cx), float(cy), float(bw), float(bh), float(reach), float(rise), float(top_fade), float(corner))
        akey = (w, h, mode, hues, int(cx), int(cy), int(bw), int(bh), int(reach), int(rise), int(corner))
        dirty = (
            bool(active) != self._active
            or mode != self._mode
            or abs(float(gain) - self._gain) > 0.015
            or abs(float(aura_op) - self._opacity) > 0.015
            or abs(float(phase) - self._phase) > 0.02
            or lv != self._levels
            or akey != self._aura_key
        )
        if not dirty:
            return
        prev_rect = self._dirty_prev
        prev_mode = self._mode
        self._mode = mode
        self._active = bool(active)
        self._gain = float(gain)
        self._opacity = float(aura_op)
        self._phase = float(phase)
        self._levels = lv
        self._hues = hues
        self._cover = cover
        if self._active and akey != self._aura_key:
            self._aura_key = akey
            self._rebuild_sprites(w, h)
        cur_rect = self._aura_bounds(w, h) if self._active else QRect()
        full = self._full_dirty or (mode != prev_mode)
        self._full_dirty = False
        dirty_rect = prev_rect.united(cur_rect) if (prev_rect and not prev_rect.isEmpty()) else cur_rect
        self._dirty_prev = cur_rect if not cur_rect.isEmpty() else None
        if full or dirty_rect.isEmpty():
            self.update()
        else:
            self.update(dirty_rect)

    def paint(self, painter: QPainter):
        w, h = max(1, int(self.width())), max(1, int(self.height()))
        if self._bg_img is None:
            if self._bg_key:
                _, _, bg_url, bg_hex, tonal_hex, glassy, coverbg = self._bg_key
                self._bg_key = (w, h, bg_url, bg_hex, tonal_hex, glassy, coverbg)
                self._rebuild_bg(w, h, bg_url, bg_hex, tonal_hex, glassy, coverbg)
            else:
                painter.fillRect(0, 0, w, h, self._bg_color)
                return
        bg_img = self._bg_img
        if bg_img is None:
            painter.fillRect(0, 0, w, h, self._bg_color)
            return
        clip = painter.clipBoundingRect().toAlignedRect().intersected(QRect(0, 0, w, h))
        if clip.isEmpty():
            clip = QRect(0, 0, w, h)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        sx = bg_img.width() / w
        sy = bg_img.height() / h
        src = QRectF(clip.x() * sx, clip.y() * sy, clip.width() * sx, clip.height() * sy)
        painter.drawImage(QRectF(clip), bg_img, src)
        if not self._active or self._opacity <= 0.01 or not self._sprites:
            return
        bass, voice, west, east, air = self._levels
        op_base = self._opacity * min(1.15, self._gain)
        blend = QPainter.CompositionMode.CompositionMode_Plus if self._is_dark else QPainter.CompositionMode.CompositionMode_SourceOver
        painter.setCompositionMode(blend)
        if self._mode == "Cover":
            side_ops = (
                min(1.0, (0.30 + 0.55 * bass + 0.14 * voice) * op_base),
                min(1.0, (0.28 + 0.45 * west + 0.12 * voice) * op_base),
                min(1.0, (0.28 + 0.45 * east + 0.12 * voice) * op_base),
                min(1.0, (0.28 + 0.45 * air + 0.12 * voice) * op_base),
            )
            for (dest, sp), alpha in zip(self._sprites, side_ops):
                if alpha > 0.01 and not sp.isNull():
                    painter.setOpacity(alpha)
                    painter.drawImage(dest, sp)
            return
        for (dest, sp), (fx, fy, amp) in zip(self._sprites, self._sprite_positions(w, h)):
            alpha = min(0.85, amp * op_base)
            if alpha > 0.01:
                dw, dh = dest.width(), dest.height()
                painter.setOpacity(alpha)
                painter.drawImage(QRectF(fx * w - dw * 0.5, fy * h - dh * 0.5, dw, dh), sp)


class SwViz(QQuickPaintedItem):
    """Single-node QPainter visualizer for Software mode (replaces 32-64 QML Rectangles & PathSvg Shape)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setOpaquePainting(False)
        self.setAntialiasing(True)
        self.setRenderTarget(QQuickPaintedItem.RenderTarget.Image)
        self._mode = 0
        self._levels: list[float] = []
        self._trail: list[float] = []
        self._count = 32
        self._gap = 3.0
        self._smooth_w = 0.25
        self._dip = 0.0
        self._float_amt = 0.5
        self._tint = QColor("#e8c068")
        self._fill = QColor(232, 192, 104, 76)
        self._pad_bot = 0.0

    @Slot(int, "QVariantList", "QVariantList", int, float, float, float, float, str, float)
    def load(self, mode, levels, trail, count, gap_px, smooth_w, dip, float_amt, tint_hex, pad_bot):
        self._mode = int(mode)
        self._levels = [float(x) for x in levels]
        self._trail = [float(x) for x in trail]
        self._count = max(2, int(count))
        self._gap = float(gap_px)
        self._smooth_w = float(smooth_w)
        self._dip = float(dip)
        self._float_amt = float(float_amt)
        c = _qcolor(tint_hex, "#e8c068")
        if c != self._tint:
            self._tint = c
            self._fill = QColor(c.red(), c.green(), c.blue(), 76)
        self._pad_bot = float(pad_bot)
        self.update()

    def paint(self, painter: QPainter):
        n = self._count
        vals = self._levels
        if not vals:
            return
        w = float(self.width())
        h = max(4.0, float(self.height()) - self._pad_bot)
        reach = max(0.0, h - 4.0)
        slot = w / n
        if self._mode == 3:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            base = h - 4.0
            pts = []
            for i in range(n):
                raw = vals[i] if i < len(vals) else 0.0
                e = min(1.0, min(i, n - 1 - i) / 4.0)
                taper = e * e * (3.0 - 2.0 * e)
                pts.append(raw * taper * base)
            s = self._smooth_w
            c_w = 1.0 - 2.0 * s
            smoothed = [s * pts[max(0, i - 1)] + c_w * pts[i] + s * pts[min(n - 1, i + 1)] for i in range(n)]
            path = QPainterPath(QPointF(0.0, base))
            px, py = 0.0, base
            for i, amp in enumerate(smoothed):
                x = (i + 0.5) * slot
                y = base - max(0.0, min(base, amp))
                path.quadTo(px, py, (px + x) * 0.5, (py + y) * 0.5)
                px, py = x, y
            path.quadTo(px, py, w, base)
            line = QPainterPath(path)
            path.closeSubpath()
            painter.fillPath(path, self._fill)
            painter.setPen(QPen(self._tint, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawPath(line)
            return

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, self._mode == 1)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._tint)
        if self._mode == 0:
            pitch = max(1, int(slot))
            gap = 3.0 if self._gap < 0 else self._gap
            bar_gap = min(gap, pitch // 2)
            bar_w = max(1.0, pitch - bar_gap)
            start_x = math.floor((w - pitch * n + bar_gap) * 0.5)
            rad = min(2.0, bar_w * 0.5)
            trails = self._trail
            fm2 = self._float_amt * 2.0
            for i in range(n):
                lv = vals[i] if i < len(vals) else 0.0
                tr = trails[i] if i < len(trails) else 0.0
                bh = round(4.0 + lv * reach)
                drift = (lv - tr) * reach * fm2
                y = h - bh + round(max(bh - h, min(self._dip, drift)))
                painter.drawRoundedRect(QRectF(start_x + i * pitch, y, bar_w, bh), rad, rad)
        else:
            space = min(3.0, slot * 0.3) if self._gap < 0 else min(self._gap, slot * 0.5)
            sw = max(1.0, math.floor(slot - space))
            rad = sw * 0.5 if self._mode == 1 else min(3.0, sw * 0.5)
            for i in range(n):
                lv = vals[i] if i < len(vals) else 0.0
                amp = round(4.0 + lv * reach)
                x = round(i * slot)
                if self._mode == 1:
                    y = round(h - max(sw, amp))
                    painter.drawEllipse(QRectF(x, y, sw, sw))
                else:
                    y = round((h - amp) * 0.5)
                    painter.drawRoundedRect(QRectF(x, y, sw, amp), rad, rad)

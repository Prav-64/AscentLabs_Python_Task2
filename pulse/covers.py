import hashlib
import http.client
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from PySide6.QtCore import QRectF, Qt, QUrl
from PySide6.QtGui import QBrush, QColor, QImage, QLinearGradient, QPainter

from pulse.config import APP_UA, CACHE_DIR
from pulse.util import safe_urlopen

ROUNDED_DIR = os.path.join(CACHE_DIR, "rounded")
BLUR_SIZE = 14
DOWNLOAD_TIMEOUT = 8
MAX_ROUNDED_BYTES = 50 << 20

@dataclass
class _CoverState:
    waiting: set[str] = field(default_factory=set)
    trim_saves: int = 0
    trim_bytes: int = -1


downloads = ThreadPoolExecutor(max_workers=4, thread_name_prefix="covers")
_state = _CoverState()
waiting = _state.waiting
_lock = threading.Lock()


def _trim_rounded(added: int = 0):
    with _lock:
        if _state.trim_bytes >= 0:
            _state.trim_bytes += added
            _state.trim_saves += 1
            if _state.trim_saves < 16 and _state.trim_bytes <= MAX_ROUNDED_BYTES:
                return
        _state.trim_saves = 0
    if not os.path.isdir(ROUNDED_DIR):
        with _lock:
            _state.trim_bytes = 0
        return
    files = []
    total = 0
    for entry in os.scandir(ROUNDED_DIR):
        try:
            if entry.is_file() and entry.name.endswith(".png"):
                st = entry.stat()
                total += st.st_size
                files.append((st.st_mtime, st.st_size, entry.path))
        except OSError:
            pass
    if total > MAX_ROUNDED_BYTES:
        for _, size, path in sorted(files):
            if total <= MAX_ROUNDED_BYTES:
                break
            try:
                os.remove(path)
                total -= size
            except OSError:
                pass
    with _lock:
        _state.trim_bytes = total


def round_image(image, width, height, radius, soft):
    if soft:
        image = image.scaled(BLUR_SIZE, BLUR_SIZE, Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    image = image.scaled(width, height, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                         Qt.TransformationMode.SmoothTransformation)
    left = (image.width() - width) // 2
    top = (image.height() - height) // 2
    image = image.copy(left, top, width, height)

    result = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(image))
    painter.drawRoundedRect(QRectF(0, 0, width, height), radius, radius)
    painter.end()
    return result


def save_rounded(image, path, width, height, radius, soft):
    if image.isNull():
        return False
    os.makedirs(ROUNDED_DIR, exist_ok=True)
    part = f"{path}.{threading.get_ident()}.part.png"
    if not round_image(image, width, height, radius, soft).save(part):
        try:
            if os.path.exists(part):
                os.remove(part)
        except OSError:
            pass
        return False
    os.replace(part, path)
    _trim_rounded()
    return True


def _round_local(local_path, source, path, width, height, radius, soft, on_ready):
    saved = False
    try:
        saved = save_rounded(QImage(local_path), path, width, height, radius, soft)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"[Cover] {error}")
    finally:
        with _lock:
            waiting.discard(path)
    if saved:
        on_ready(source)


def download_and_round(source, path, width, height, radius, soft, on_ready):
    saved = False
    try:
        with safe_urlopen(source, headers={"User-Agent": APP_UA}, timeout=DOWNLOAD_TIMEOUT) as response:
            image = QImage.fromData(response.read())
        saved = save_rounded(image, path, width, height, radius, soft)
    except (OSError, ValueError, RuntimeError, http.client.HTTPException) as error:
        print(f"[Cover] {error}")
    finally:
        with _lock:
            waiting.discard(path)
    if saved:
        on_ready(source)


def _make_backdrop(image, blur, bg_hex, surface, mono=False, mode="Dynamic"):
    if image.isNull():
        return QImage()
    # shrink twice for a quick soft blur on the cpu
    size = max(8, int(round(36 - max(0.0, min(1.0, blur)) * 24)))
    small = image.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                         Qt.TransformationMode.SmoothTransformation)
    left = (small.width() - size) // 2
    top = (small.height() - size) // 2
    small = small.copy(left, top, size, size)
    if mono or mode == "Mono":
        small = small.convertToFormat(QImage.Format.Format_Grayscale8)
    out = small.scaled(96, 96, Qt.AspectRatioMode.IgnoreAspectRatio,
                       Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    bg = QColor(bg_hex)
    painter = QPainter(out)
    painter.setPen(Qt.PenStyle.NoPen)
    glass = surface == "Glass"
    if mode in ("Midnight", "Soft"):
        a0, a1, a2 = (165, 200, 232) if glass else (192, 218, 240)
    elif mode == "AMOLED":
        a0, a1, a2 = (170, 210, 242) if glass else (198, 224, 246)
    else:
        a0, a1, a2 = (138, 178, 220) if glass else (168, 198, 232)
    grad = QLinearGradient(0, 0, 0, 96)
    grad.setColorAt(0.0, QColor(bg.red(), bg.green(), bg.blue(), a0))
    grad.setColorAt(0.5, QColor(bg.red(), bg.green(), bg.blue(), a1))
    grad.setColorAt(1.0, QColor(bg.red(), bg.green(), bg.blue(), a2))
    painter.fillRect(0, 0, 96, 96, grad)
    painter.end()
    return out


def _open_image_source(source: str) -> QImage:
    url = QUrl(source)
    if url.isLocalFile():
        return QImage(url.toLocalFile())
    if os.path.isfile(source):
        return QImage(source)
    if source.startswith("http"):
        with safe_urlopen(source, headers={"User-Agent": APP_UA}, timeout=DOWNLOAD_TIMEOUT) as response:
            return QImage.fromData(response.read())
    return QImage()


def _backdrop_worker(source, path, blur, bg_hex, surface, on_ready, mono=False, mode="Dynamic"):
    saved = False
    try:
        img = _open_image_source(source)
        result = _make_backdrop(img, blur, bg_hex, surface, mono=mono, mode=mode)
        if not result.isNull():
            os.makedirs(ROUNDED_DIR, exist_ok=True)
            part = f"{path}.{threading.get_ident()}.part.png"
            if result.save(part):
                added = os.path.getsize(part)
                os.replace(part, path)
                _trim_rounded(added)
                saved = True
    except (OSError, ValueError, RuntimeError, http.client.HTTPException) as error:
        print(f"[Backdrop] {error}")
    finally:
        with _lock:
            waiting.discard(path)
    if saved:
        on_ready(source)


def backdrop_file(source, blur, bg_hex, surface, on_ready, mode="Dynamic"):
    if not source:
        return ""
    mono = mode == "Mono"
    key = f"bg|{source}|{round(float(blur), 2)}|{bg_hex}|{surface}|{mode}"
    path = os.path.join(ROUNDED_DIR, hashlib.md5(key.encode(), usedforsecurity=False).hexdigest() + ".png")
    if os.path.exists(path):
        return QUrl.fromLocalFile(path).toString()
    with _lock:
        if path in waiting:
            return ""
        waiting.add(path)
    downloads.submit(_backdrop_worker, source, path, float(blur), bg_hex, surface, on_ready, mono, mode)
    return ""


def rounded_file(source, width, height, radius, soft, on_ready):
    if width < 1 or height < 1:
        return source
    key = f"{source}|{width}|{height}|{radius}|{soft}"
    path = os.path.join(ROUNDED_DIR, hashlib.md5(key.encode(), usedforsecurity=False).hexdigest() + ".png")
    if os.path.exists(path):
        return QUrl.fromLocalFile(path).toString()
    url = QUrl(source)
    with _lock:
        if path in waiting:
            return ""
        if url.isLocalFile():
            waiting.add(path)
            downloads.submit(_round_local, url.toLocalFile(), source, path, width, height, radius, soft, on_ready)
            return ""
        if os.path.isfile(source):
            waiting.add(path)
            downloads.submit(_round_local, source, source, path, width, height, radius, soft, on_ready)
            return ""
        if source.startswith("http"):
            waiting.add(path)
            downloads.submit(download_and_round, source, path, width, height, radius, soft, on_ready)
            return ""
    return source

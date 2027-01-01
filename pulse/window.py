import ctypes
import os
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QPoint, QTimer, Qt, QUrl
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPixmap, QPolygon

from pulse.config import CACHE_DIR
from pulse.theme import hex_colorref

def make_icon(style, color, path):
    if style == "Custom" and os.path.isfile(path) and not QIcon(path).isNull():
        return QIcon(path)
    pm = QPixmap(256, 256)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    if style == "Disc":
        p.drawEllipse(4, 4, 248, 248)
        p.setBrush(QColor("#111111"))
        p.drawEllipse(84, 84, 88, 88)
        p.setBrush(QColor(color))
        p.drawEllipse(114, 114, 28, 28)
    elif style == "Wave":
        for x, h in ((19, 236), (79, 144), (139, 236), (199, 172)):
            p.drawRoundedRect(x, 128 - h // 2, 38, h, 19, 19)
    else:
        p.drawEllipse(30, 168, 84, 68)
        p.drawEllipse(148, 140, 84, 68)
        p.drawRect(90, 52, 24, 150)
        p.drawRect(208, 24, 24, 150)
        p.drawPolygon(QPolygon([QPoint(90, 52), QPoint(232, 24), QPoint(232, 72), QPoint(90, 100)]))
    p.end()
    icon = QIcon()
    for n in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        icon.addPixmap(pm.scaled(n, n, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation))
    return icon

class _PLACEMENT(ctypes.Structure):
    _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("showCmd", wintypes.UINT),
                ("ptMinPosition", wintypes.POINT), ("ptMaxPosition", wintypes.POINT), ("rcNormalPosition", wintypes.RECT)]


_win_dlls: dict[str, object] = {}


def _dlls():
    if not _win_dlls:
        u = ctypes.WinDLL("user32")
        u.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.DefWindowProcW.restype = ctypes.c_ssize_t
        u.FillRect.argtypes = [wintypes.HDC, ctypes.c_void_p, ctypes.c_void_p]
        u.GetForegroundWindow.restype = wintypes.HWND
        u.GetWindowPlacement.argtypes = [wintypes.HWND, ctypes.POINTER(_PLACEMENT)]
        u.SetClassLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
        u.SetClassLongPtrW.restype = ctypes.c_void_p
        gdi = ctypes.WinDLL("gdi32")
        gdi.CreateSolidBrush.restype = ctypes.c_void_p
        gdi.DeleteObject.argtypes = [ctypes.c_void_p]
        dwm = ctypes.WinDLL("dwmapi")
        _win_dlls["u"], _win_dlls["gdi"], _win_dlls["dwm"] = u, gdi, dwm
    return _win_dlls["u"], _win_dlls["gdi"], _win_dlls["dwm"]


class Frame(QAbstractNativeEventFilter):
    def __init__(self, hwnd, bg_hex="#101014"):
        super().__init__()
        self.tries, self.check, self.sizing = 0, None, False
        self.hwnd = hwnd
        self.u, self.gdi, _ = _dlls()
        self.bg_brush = self.gdi.CreateSolidBrush(hex_colorref(bg_hex))

    def set_bg(self, bg_hex):
        old = self.bg_brush
        self.bg_brush = self.gdi.CreateSolidBrush(hex_colorref(bg_hex))
        if old:
            self.gdi.DeleteObject(old)

    def nativeEventFilter(self, kind, message):
        msg = wintypes.MSG.from_address(int(message))
        if msg.hWnd != self.hwnd:
            return False, 0
        if msg.message in (0x0231, 0x0232):
            self.sizing = msg.message == 0x0231
            self.window.setProperty("sizing", self.sizing)
        # Skip SIZE_MINIMIZED (wParam==1) so Alt-Tab/minimize never queues a bogus resize sync
        if self.check and (msg.message in (0x0232, 0x02E0) or (msg.message == 0x0005 and msg.wParam != 1)):
            self.check.start()
        if msg.message == 0x0014:
            if not self.u.IsIconic(wintypes.HWND(self.hwnd)):
                rc = wintypes.RECT()
                self.u.GetClientRect(wintypes.HWND(self.hwnd), ctypes.byref(rc))
                self.u.FillRect(wintypes.HDC(msg.wParam), ctypes.byref(rc), self.bg_brush)
            return True, 1
        if msg.message != 0x0083 or not msg.wParam:
            return False, 0
        handle = wintypes.HWND(self.hwnd)
        if self.u.IsIconic(handle):
            return False, 0
        rect = wintypes.RECT.from_address(msg.lParam)
        top = rect.top
        self.u.DefWindowProcW(msg.hWnd, msg.message, msg.wParam, msg.lParam)
        if self.u.IsZoomed(handle):
            dpi = self.u.GetDpiForWindow(handle)
            top += self.u.GetSystemMetricsForDpi(33, dpi) + self.u.GetSystemMetricsForDpi(92, dpi)
        rect.top = top
        return True, 0


def own_frame(app, window, bg_hex):
    hwnd = int(window.winId())
    u, _, _ = _dlls()
    frame = Frame(hwnd, bg_hex)
    frame.window = window
    app.installNativeEventFilter(frame)
    handle = wintypes.HWND(hwnd)
    style = u.GetWindowLongW(handle, -16)
    u.SetWindowLongW(handle, -16, ctypes.c_long(style & ~0x00080000))
    u.SetWindowPos(handle, None, 0, 0, 0, 0, 0x0027)
    frame.check = QTimer(window)
    frame.check.setSingleShot(True)
    frame.check.setInterval(260)
    frame.check.timeout.connect(lambda: fit(window, handle, u, frame))
    for changed in (window.widthChanged, window.heightChanged, window.screenChanged, window.visibilityChanged):
        changed.connect(lambda *_: frame.check.start())
    frame.check.start()
    return frame


def fit(window, handle, u, frame):
    if frame.sizing or not window.isVisible() or u.IsIconic(handle) or u.IsZoomed(handle):
        return
    # Skip while Alt-Tab switcher is active or window is not in SW_SHOWNORMAL state
    fg = u.GetForegroundWindow()
    if fg:
        cls = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(wintypes.HWND(fg), cls, 64)
        if cls.value in ("XamlExplorerHostIslandWindow", "MultitaskingViewFrame"):
            return
    wp = _PLACEMENT(length=ctypes.sizeof(_PLACEMENT))
    if not u.GetWindowPlacement(handle, ctypes.byref(wp)) or wp.showCmd != 1:
        return
    client = wintypes.RECT()
    u.GetClientRect(handle, ctypes.byref(client))
    scale = window.devicePixelRatio()
    wide, tall = round(window.width() * scale), round(window.height() * scale)
    if abs(client.right - wide) <= 2 and abs(client.bottom - tall) <= 2:
        frame.tries = 0
        return
    if frame.tries >= 3:
        return
    frame.tries += 1
    # Single SWP_FRAMECHANGED recomputes non-client bounds without visibly expanding the window
    u.SetWindowPos(handle, None, 0, 0, 0, 0, 0x0037)
    frame.check.start()


_dress_cache: dict[str, object] = {"icon": None, "bg": None}


def dress(window, theme, frame=None):
    icon_key = (theme["icon"], theme["accent"], theme["icon_path"])
    if icon_key != _dress_cache["icon"]:
        _dress_cache["icon"] = icon_key
        icon = make_icon(theme["icon"], theme["accent"], theme["icon_path"])
        QGuiApplication.setWindowIcon(icon)
        window.setIcon(icon)
        logo = os.path.join(CACHE_DIR, "logo.png")
        icon.pixmap(256, 256).save(logo)
        window.setProperty("logo", "")
        window.setProperty("logo", QUrl.fromLocalFile(logo).toString())
    if os.name != "nt" or theme["bg"] == _dress_cache["bg"]:
        return
    _dress_cache["bg"] = theme["bg"]
    if frame is not None:
        frame.set_bg(theme["bg"])
    hwnd = wintypes.HWND(int(window.winId()))
    u, gdi, dwm = _dlls()
    old = u.SetClassLongPtrW(hwnd, -10, gdi.CreateSolidBrush(hex_colorref(theme["bg"])))
    if old:
        gdi.DeleteObject(old)
    margins = (ctypes.c_int * 4)(0, 0, 0, 0)
    dwm.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(margins))
    for attr, value in ((20, 1), (34, hex_colorref(theme["bg"])), (38, 1)):
        n = ctypes.c_int(value)
        dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(n), 4)

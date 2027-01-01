import ctypes
import faulthandler
import gc
import os
import sys
import time

from PySide6.QtCore import QEvent, QObject, QTimer, QUrl
from PySide6.QtGui import QGuiApplication, QSurfaceFormat
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface

from pulse.bridge import Core
from pulse.config import NO_ACCELERATION, OLD_NO_ACCELERATION, PREFS_PATH
from pulse.engine import Engine
from pulse.gpus import adapters
from pulse.ui import MAIN
from pulse.util import read_json
from pulse.window import dress, own_frame


class WindowFilter(QObject):
    def __init__(self, core):
        super().__init__()
        self.core = core

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind == QEvent.Type.KeyRelease and not event.isAutoRepeat():
            self.core.keyUp.emit()
        return kind == QEvent.Type.ContextMenu


def choose_graphics(windows, found):
    prefs = read_json(PREFS_PATH, {})
    mode = prefs.get("render")
    if mode in (NO_ACCELERATION, OLD_NO_ACCELERATION, "Software"):
        QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)
        return NO_ACCELERATION
    gpu_pref = prefs.get("gpu")
    for index, name in found:
        if name == gpu_pref:
            os.environ["QT_D3D_ADAPTER_INDEX"] = str(index)
            print(f"[GPU] adapter {index}: {name}")
    if windows:
        QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Direct3D11)
    return "GPU"


def count_frames(app, root):
    frames = ticks = 0

    def on_frame():
        nonlocal frames
        frames += 1

    def on_tick():
        nonlocal ticks
        ticks += 1

    root.frameSwapped.connect(on_frame)
    root.tick.connect(on_tick)
    meter = QTimer(app)
    meter.setInterval(2000)

    def report():
        nonlocal frames, ticks
        print(f"[Frame] drawn {frames / 2:.0f}/s, clock {ticks / 2:.0f}/s, screen {root.screen().refreshRate():.0f} Hz", flush=True)
        frames = ticks = 0

    meter.timeout.connect(report)
    meter.start()


def run(restart_code):
    faulthandler.enable()
    windows = os.name == "nt"
    if windows:
        ctypes.WinDLL("shell32").SetCurrentProcessExplicitAppUserModelID("PulsePlayer")
        ctypes.WinDLL("kernel32").SetPriorityClass(ctypes.c_void_p(-1), 0x8000)
    found = adapters()
    render = choose_graphics(windows, found)
    surface = QSurfaceFormat()
    surface.setSwapInterval(1)
    surface.setSwapBehavior(QSurfaceFormat.SwapBehavior.DoubleBuffer)
    QSurfaceFormat.setDefaultFormat(surface)
    QQuickWindow.setTextRenderType(QQuickWindow.TextRenderType.NativeTextRendering)
    app = QGuiApplication(sys.argv)
    started = time.perf_counter()
    engine = Engine()
    core = Core(engine)
    ready = time.perf_counter()
    view = QQmlApplicationEngine()
    view.rootContext().setContextProperty("core", core)
    view.rootContext().setContextProperty("renderMode", render)
    view.rootContext().setContextProperty("gpuNames", [name for _, name in found])
    view.rootContext().setContextProperty("gpuStart", core.e.prefs.get("gpu", ""))
    view.rootContext().setContextProperty("ownBar", windows)
    view.load(QUrl.fromLocalFile(MAIN))
    if not view.rootObjects():
        engine.shutdown()
        raise RuntimeError("Interface failed to load, see the message above")
    print(f"[Start] player {ready - started:.1f}s, window {time.perf_counter() - ready:.1f}s", flush=True)
    root = view.rootObjects()[0]
    gc.freeze()
    window_filter = WindowFilter(core)
    root.installEventFilter(window_filter)
    frame = own_frame(app, root, core.theme_colour("bg")) if windows else None

    def restyle():
        dress(root, core.current_theme(), frame)

    timer = QTimer()
    timer.setSingleShot(True)
    timer.setInterval(240)
    timer.timeout.connect(restyle)
    core.themeChanged.connect(timer.start)
    restyle()
    if os.environ.get("PULSE_FPS"):
        count_frames(app, root)
    app.aboutToQuit.connect(lambda: (core.close(), engine.shutdown()))
    code = app.exec()
    core.close()
    engine.shutdown()
    if core.restart:
        code = restart_code + core.wipe
    for stream in (sys.stdout, sys.stderr):
        if stream:
            stream.flush()
    os._exit(code)

import os

_SHELL_OVERLAYS = ("XamlExplorerHostIslandWindow", "MultitaskingViewFrame", "TaskListThumbnailWnd")
_win_probe = None


def _get_probe():
    global _win_probe
    if _win_probe is None:
        import ctypes
        from ctypes import wintypes

        u = ctypes.WinDLL("user32")
        u.WindowFromPoint.argtypes, u.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
        u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        u.GetForegroundWindow.restype = wintypes.HWND
        _win_probe = (ctypes, wintypes, u, ctypes.create_unicode_buffer(64))
    return _win_probe


def window_in_view(window) -> bool:
    """Return False when the top-level window is hidden, minimized, or fully occluded on Windows."""
    if os.name != "nt" or not window:
        return True
    if window.visibility() in (window.Visibility.Minimized, window.Visibility.Hidden):
        return False
    ctypes, wintypes, user32, name_buf = _get_probe()
    hwnd = int(window.winId())
    user32.GetClassNameW(wintypes.HWND(user32.GetForegroundWindow()), name_buf, 64)
    if not user32.IsIconic(hwnd) and name_buf.value in _SHELL_OVERLAYS:
        return True
    rect = wintypes.RECT()
    if user32.IsIconic(hwnd) or not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return False
    wide, tall = rect.right - rect.left - 25, rect.bottom - rect.top - 25
    for col in range(5):
        for row in range(5):
            point = wintypes.POINT(rect.left + 12 + wide * col // 4, rect.top + 12 + tall * row // 4)
            top = user32.WindowFromPoint(point)
            if top and user32.GetAncestor(top, 2) == hwnd:
                return True
    return False

"""WinMM ctypes structures, constants, and cross-platform audio binding."""
import ctypes
import os
from ctypes import wintypes

_INFINITE = 0xFFFFFFFF
_WHDR_DONE = 0x00000001
_WAVE_MAPPER = 0xFFFFFFFF
_CALLBACK_EVENT = 0x00050000
_TIME_MS = 0x0001
_TIME_SAMPLES = 0x0002
_TIME_BYTES = 0x0004
_WM_SLOTS = 12
_WM_BUF = 4096


class _WAVEFORMATEX(ctypes.Structure):
    _layout_ = "ms"
    _pack_ = 1
    _fields_ = [
        ("wFormatTag", wintypes.WORD),
        ("nChannels", wintypes.WORD),
        ("nSamplesPerSec", wintypes.DWORD),
        ("nAvgBytesPerSec", wintypes.DWORD),
        ("nBlockAlign", wintypes.WORD),
        ("wBitsPerSample", wintypes.WORD),
        ("cbSize", wintypes.WORD),
    ]


class _WAVEHDR(ctypes.Structure):
    _fields_ = [
        ("lpData", ctypes.c_void_p),
        ("dwBufferLength", wintypes.DWORD),
        ("dwBytesRecorded", wintypes.DWORD),
        ("dwUser", ctypes.c_size_t),
        ("dwFlags", wintypes.DWORD),
        ("dwLoops", wintypes.DWORD),
        ("lpNext", ctypes.c_void_p),
        ("reserved", ctypes.c_size_t),
    ]


class _MMTIME(ctypes.Structure):
    _fields_ = [("wType", wintypes.UINT), ("cb", wintypes.DWORD), ("_pad", wintypes.DWORD)]


def _bind_winmm():
    if os.name != "nt":
        from pulse import portable
        return portable.bind()
    wm, k32 = ctypes.WinDLL("winmm"), ctypes.WinDLL("kernel32")
    handle, ptr, uint, dword = wintypes.HANDLE, ctypes.c_void_p, wintypes.UINT, wintypes.DWORD
    signatures = {
        "waveOutOpen": [ptr, uint, ptr, ctypes.c_size_t, ctypes.c_size_t, dword],
        "waveOutPrepareHeader": [handle, ptr, uint], "waveOutUnprepareHeader": [handle, ptr, uint],
        "waveOutWrite": [handle, ptr, uint], "waveOutGetPosition": [handle, ptr, uint],
        "waveOutSetVolume": [handle, dword], "waveOutReset": [handle], "waveOutPause": [handle],
        "waveOutRestart": [handle], "waveOutClose": [handle],
    }
    for name, args in signatures.items():
        function = getattr(wm, name)
        function.argtypes, function.restype = args, uint
    for name, args, result in (("CreateEventW", [ptr, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR], handle),
                               ("SetEvent", [handle], wintypes.BOOL), ("CloseHandle", [handle], wintypes.BOOL),
                               ("WaitForSingleObject", [handle, dword], dword)):
        function = getattr(k32, name)
        function.argtypes, function.restype = args, result
    return wm, k32

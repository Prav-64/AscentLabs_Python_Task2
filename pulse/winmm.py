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


def scale_pcm(owner, chunk, n: int | None, np):
    start, target = owner._level, owner._gain()
    owner._level = target
    if start is None:
        start = target
    length = len(chunk) if n is None else n
    if start == target == 1.0:
        return chunk
    if start == target == 0.0:
        return owner._zero_buf[:length] if length <= _WM_BUF else bytes(length)
    samples = np.frombuffer(memoryview(chunk)[:length], np.int16)
    count = len(samples)
    if not count:
        return b""
    if owner._float_scratch is None or len(owner._float_scratch) < count:
        cap = max(count, _WM_BUF // 2)
        owner._float_scratch = np.empty(cap, dtype=np.float32)
        owner._int16_scratch = np.empty(cap, dtype=np.int16)
        owner._ramp_scratch = np.empty(cap, dtype=np.float32)
    fbuf = owner._float_scratch[:count]
    ibuf = owner._int16_scratch[:count]
    np.copyto(fbuf, samples, casting="unsafe")
    if start == target:
        np.multiply(fbuf, target, out=fbuf)
    else:
        frames = count // 2
        rbuf = owner._ramp_scratch[:frames * 2].reshape(frames, 2)
        ramp = np.linspace(start, target, frames, dtype=np.float32)
        rbuf[:, 0] = ramp
        rbuf[:, 1] = ramp
        np.multiply(fbuf, owner._ramp_scratch[:count], out=fbuf)
    np.clip(fbuf, -32768.0, 32767.0, out=fbuf)
    np.copyto(ibuf, fbuf, casting="unsafe")
    return memoryview(ibuf).tobytes()

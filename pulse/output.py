from collections import deque
import logging
import ctypes
import os
import threading
import time
from ctypes import wintypes
from typing import Any

from pulse.audio import Stretch
from pulse.config import GRACE, PCM_RATE, RATE

_INFINITE = 0xFFFFFFFF
_np = None


def _numpy():
    global _np
    if _np is None:
        import numpy as np
        _np = np
    return _np

log = logging.getLogger(__name__)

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

_WHDR_DONE = 0x00000001
_WAVE_MAPPER = 0xFFFFFFFF
_CALLBACK_EVENT = 0x00050000
_TIME_MS = 0x0001
_TIME_SAMPLES = 0x0002
_TIME_BYTES = 0x0004
_WM_SLOTS = 12
_WM_BUF = 4096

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

class Player:
    backend_name = "WinMM 48 kHz" if os.name == "nt" else "PortAudio 48 kHz"

    def __init__(self):
        self.lock = threading.RLock()
        self.source: Any = None
        self.stream: Stretch | None = None
        self.pending: Stretch | None = None
        self.speed = self.want = 1.0
        self.paused = self.started = self.finished = False
        self.waiting = self.alive = True
        self.starved = None
        self.volume = 1.0
        self._level = None
        self._mixer_reset = False
        self.gen = 0
        self._pos = self._base_sec = 0.0
        self._read = self._written = 0
        self._marks: deque[tuple[int, float, float]] = deque()
        self._fade = None
        self._active_dsp = None
        self._pos_snap = (0.0, 0, 1.0, time.monotonic(), False, False)
        self._read_at = time.monotonic()
        self._stage_buf = bytearray(_WM_BUF)
        self._zero_buf = bytes(_WM_BUF)
        self._float_scratch = None
        self._int16_scratch = None
        self._ramp_scratch = None
        self._wm: Any = None
        self._k32: Any = None
        self._ev: Any = None
        self._hwo: Any = None
        self._bufs, self._hdrs = [], []
        self._in_flight = [False] * _WM_SLOTS
        self._open_gen = 0
        self._opening = False
        self._open_fail_count = 0
        self._next_open_at = 0.0
        self._wm, self._k32 = _bind_winmm()
        self._ev = self._k32.CreateEventW(None, False, False, None)
        self._thread = threading.Thread(target=self._wm_loop, daemon=True)
        self._thread.start()

    def _wake(self):
        if self._k32:
            self._k32.SetEvent(self._ev)

    @staticmethod
    def _dsp_sig(speed):
        return round(speed, 3), Stretch.chain(speed)

    def _attach_winmm(self, hwo):
        self._hwo = hwo
        self._bufs = [ctypes.create_string_buffer(_WM_BUF) for _ in range(_WM_SLOTS)]
        self._hdrs = []
        for b in self._bufs:
            hdr = _WAVEHDR()
            hdr.lpData = ctypes.addressof(b)
            hdr.dwBufferLength = _WM_BUF
            self._wm.waveOutPrepareHeader(hwo, ctypes.byref(hdr), ctypes.sizeof(hdr))
            self._hdrs.append(hdr)
        self._in_flight = [False] * _WM_SLOTS
        # gain is applied to the samples, so the mixer only needs clearing once of what older versions left there
        if not self._mixer_reset:
            self._wm.waveOutSetVolume(hwo, 0xFFFFFFFF)
            self._mixer_reset = True

    def _open_winmm(self):
        self._close_winmm()
        wfx = _WAVEFORMATEX(1, 2, RATE, PCM_RATE, 4, 16, 0)
        hwo = wintypes.HANDLE()
        if self._wm.waveOutOpen(ctypes.byref(hwo), getattr(self, "device", _WAVE_MAPPER), ctypes.byref(wfx), int(self._ev), 0, _CALLBACK_EVENT) != 0:
            return
        self._attach_winmm(hwo)
        if self.source and self.waiting and self.starved is None:
            self.starved = time.monotonic()

    def _open_winmm_async(self):
        with self.lock:
            if not self.alive or self._hwo or self._opening:
                return
            now = time.monotonic()
            if now < self._next_open_at:
                return
            self._opening = True
            device = getattr(self, "device", _WAVE_MAPPER)
            gen = self._open_gen
            ev = self._ev
        hwo = wintypes.HANDLE()
        wfx = _WAVEFORMATEX(1, 2, RATE, PCM_RATE, 4, 16, 0)
        opened = False
        try:
            opened = self._wm.waveOutOpen(ctypes.byref(hwo), device, ctypes.byref(wfx), int(ev), 0, _CALLBACK_EVENT) == 0
            if not opened and device != _WAVE_MAPPER:
                opened = self._wm.waveOutOpen(ctypes.byref(hwo), _WAVE_MAPPER, ctypes.byref(wfx), int(ev), 0, _CALLBACK_EVENT) == 0
        finally:
            with self.lock:
                self._opening = False
                if opened:
                    self._open_fail_count = 0
                    self._next_open_at = 0.0
                    if not self.alive or self._hwo or gen != self._open_gen:
                        try:
                            self._wm.waveOutClose(hwo)
                        except OSError:
                            log.debug("ignored", exc_info=True)
                    else:
                        self._attach_winmm(hwo)
                        if self.source and self.waiting and self.starved is None:
                            self.starved = time.monotonic()
                else:
                    self._open_fail_count = min(self._open_fail_count + 1, 5)
                    backoff = (0.1, 0.25, 0.5, 1.0, 1.0)[self._open_fail_count - 1]
                    self._next_open_at = time.monotonic() + backoff

    def _close_winmm(self):
        hwo = self._hwo
        if not hwo:
            return
        try:
            self._wm.waveOutReset(hwo)
            for hdr in self._hdrs:
                self._wm.waveOutUnprepareHeader(hwo, ctypes.byref(hdr), ctypes.sizeof(hdr))
            self._wm.waveOutClose(hwo)
        except OSError:
            log.debug("ignored", exc_info=True)
        self._hwo = None
        self._hdrs = []
        self._bufs = []
        self._in_flight = [False] * _WM_SLOTS

    def _gain(self):
        return 10 ** (2 * (self.volume - 1)) if self.volume > 0 else 0.0

    def _scaled(self, chunk, n: int | None = None):
        start, target = self._level, self._gain()
        self._level = target
        if start is None:
            start = target
        length = len(chunk) if n is None else n
        if start == target == 1.0:
            return chunk
        if start == target == 0.0:
            return self._zero_buf[:length] if length <= _WM_BUF else bytes(length)
        np = _numpy()
        view = memoryview(chunk)[:length]
        samples = np.frombuffer(view, np.int16)
        count = len(samples)
        if not count:
            return b""
        if self._float_scratch is None or len(self._float_scratch) < count:
            cap = max(count, _WM_BUF // 2)
            self._float_scratch = np.empty(cap, dtype=np.float32)
            self._int16_scratch = np.empty(cap, dtype=np.int16)
            self._ramp_scratch = np.empty(cap, dtype=np.float32)
        fbuf = self._float_scratch[:count]
        ibuf = self._int16_scratch[:count]
        np.copyto(fbuf, samples, casting="unsafe")
        if start == target:
            np.multiply(fbuf, target, out=fbuf)
        else:
            frames = count // 2
            rbuf = self._ramp_scratch[:frames * 2].reshape(frames, 2)
            ramp = np.linspace(start, target, frames, dtype=np.float32)
            rbuf[:, 0] = ramp
            rbuf[:, 1] = ramp
            np.multiply(fbuf, self._ramp_scratch[:count], out=fbuf)
        np.clip(fbuf, -32768.0, 32767.0, out=fbuf)
        np.copyto(ibuf, fbuf, casting="unsafe")
        return memoryview(ibuf).tobytes()

    def _drop_streams(self):
        for st in (self.stream, self.pending):
            if st:
                st.close()
        self.stream = self.pending = None

    def _buffer(self):
        if self.stream:
            return self.stream.pcm, self.stream.start, self.stream.done
        return self.source.pcm, 0.0, self.source.done

    def _publish_pos(self, hw_bytes: int = 0):
        self._pos_snap = (self._pos, hw_bytes, self.speed, time.monotonic(), self.started, self.paused)

    def _wm_reset_stream(self, sec):
        self.gen += 1
        if self._hwo:
            self._wm.waveOutReset(self._hwo)
            if self.paused:
                self._wm.waveOutPause(self._hwo)
        self._in_flight = [False] * _WM_SLOTS
        self._drop_streams()
        self._written = 0
        self._marks.clear()
        self._fade = None
        self.speed = self.want
        self._base_sec = sec
        self._pos = sec
        self._read_at = time.monotonic()
        if self.source and Stretch.active(self.speed):
            self.stream = Stretch(self.source, self.speed, sec)
            self._read = 0
        else:
            self._read = int(sec * RATE) * 4
        self._active_dsp = self._dsp_sig(self.speed)
        self.started = False
        self.finished = False
        self.waiting = True
        self.starved = time.monotonic() if (self.source and self._hwo) else None
        if self.stream:
            self.stream.note_read(self._read)
        elif self.source and hasattr(self.source, "note_read"):
            self.source.note_read(self._read)
        self._publish_pos(0)
        self._wake()

    def _wm_hw_pos(self):
        if not self._hwo or not self.started:
            return self._pos
        mmt = _MMTIME(wType=_TIME_BYTES)
        if self._wm.waveOutGetPosition(self._hwo, ctypes.byref(mmt), ctypes.sizeof(mmt)) == 0:
            if mmt.wType == _TIME_BYTES:
                played = mmt.cb / PCM_RATE
                hw_bytes = mmt.cb
            elif mmt.wType == _TIME_SAMPLES:
                played = mmt.cb / RATE
                hw_bytes = int(played * PCM_RATE)
            elif mmt.wType == _TIME_MS:
                played = mmt.cb / 1000.0
                hw_bytes = int(played * PCM_RATE)
            else:
                return self._pos
            while self._marks and hw_bytes >= self._marks[0][0]:
                offset, sec, self.speed = self._marks.popleft()
                self._base_sec = sec - offset / PCM_RATE * self.speed
            cur = self._base_sec + played * self.speed
            now = time.monotonic()
            if cur > self._pos + (now - self._read_at) * self.speed + 1.5:
                self._base_sec -= cur - self._pos
                cur = self._pos
            self._read_at = now
            if cur > self._pos:
                self._pos = cur
            self._publish_pos(hw_bytes)
        return self._pos

    def _wm_handoff(self, new_speed):
        self.want = new_speed
        if not self.source:
            self.speed = new_speed
            return
        spot = self._wm_hw_pos()
        if self.paused or not self.started:
            self._wm_reset_stream(spot)
            return
        new_sig = self._dsp_sig(new_speed)
        if new_sig == self._active_dsp and not self.pending:
            return
        if self.pending:
            self.pending.close()
            self.pending = None
        if Stretch.active(new_speed):
            self.pending = Stretch(self.source, new_speed, spot)
        else:
            self._switch(None, new_speed)
        self._wake()

    def _queued_sec(self):
        """Song time of the next byte to be handed to the device."""
        if self._marks:
            offset, sec, speed = self._marks[-1]
        else:
            offset, sec, speed = 0, self._base_sec, self.speed
        return sec + (self._written - offset) / PCM_RATE * speed

    def _switch(self, stream, speed):
        # queued buffers play out untouched, the first new one is blended with what would have followed
        sec = self._queued_sec()
        buf = self._buffer()[0]
        self._fade = bytes(buf[self._read:self._read + _WM_BUF])
        if self.stream:
            self.stream.close()
        self.stream = stream
        start = stream.start if stream else 0.0
        rate = stream.speed if stream else 1.0
        self._read = int(max(0.0, sec - start) / rate * RATE) * 4
        if stream:
            stream.note_read(self._read)
        self._marks.append((self._written, sec, speed if stream else 1.0))
        self._active_dsp = self._dsp_sig(speed)

    def _blended(self, chunk):
        old, self._fade = self._fade, None
        size = min(len(old), len(chunk)) // 4 * 4
        if not size:
            return chunk
        np = _numpy()
        head = np.frombuffer(chunk[:size], np.int16).reshape(-1, 2)
        tail = np.frombuffer(old[:size], np.int16).reshape(-1, 2)
        ramp = np.linspace(0.0, 1.0, len(head), dtype=np.float32)[:, None]
        return (tail + (head - tail.astype(np.float32)) * ramp).astype(np.int16).tobytes() + chunk[size:]

    def _wm_loop(self):
        self._open_winmm_async()
        while self.alive:
            with self.lock:
                idle = not self.source or self.paused
            self._k32.WaitForSingleObject(self._ev, _INFINITE if idle else 20)
            if not self.alive:
                break
            with self.lock:
                if not self.source or self.paused:
                    continue
                need_open = not self._hwo
            if need_open:
                self._open_winmm_async()
            with self.lock:
                if not self.source or self.paused or not self._hwo:
                    continue

                for i, hdr in enumerate(self._hdrs):
                    if self._in_flight[i] and (hdr.dwFlags & _WHDR_DONE):
                        self._in_flight[i] = False

                if self.pending:
                    ahead = max(0.0, self._queued_sec() - self.pending.start)
                    skip = int(ahead / self.pending.speed * RATE) * 4
                    if len(self.pending.pcm) - skip >= int(PCM_RATE * 0.25) or self.pending.done:
                        stream, self.pending = self.pending, None
                        self._switch(stream, stream.speed)

                self._wm_hw_pos()
                buf, _, done = self._buffer()
                have = len(buf) - self._read

                if self.waiting:
                    need = int(PCM_RATE * (0.35 if self.started else 0.18))
                    if have < need and not (done and have >= 4):
                        if done and have < 4 and not any(self._in_flight):
                            self.finished = True
                            self.starved = None
                        elif self.starved is None:
                            self.starved = time.monotonic()
                        continue
                    self.waiting = False
                    self.starved = None

                for i, hdr in enumerate(self._hdrs):
                    if self._in_flight[i]:
                        continue
                    have = len(buf) - self._read
                    if have < 4:
                        break
                    n = min(have, _WM_BUF) // 4 * 4
                    if n < 4:
                        break
                    if hasattr(buf, "read_into"):
                        got = buf.read_into(self._read, self._stage_buf, n)
                        if got < 4:
                            break
                        n = got // 4 * 4
                        chunk = memoryview(self._stage_buf)[:n]
                    else:
                        chunk = bytes(buf[self._read:self._read + n])
                    if self._fade:
                        chunk = self._blended(bytes(chunk))
                    out_chunk = self._scaled(chunk, n)
                    src = out_chunk if isinstance(out_chunk, bytes) else (ctypes.c_char * n).from_buffer(out_chunk)
                    ctypes.memmove(hdr.lpData, src, n)
                    hdr.dwBufferLength = n
                    hdr.dwFlags &= ~_WHDR_DONE
                    res = self._wm.waveOutWrite(self._hwo, ctypes.byref(hdr), ctypes.sizeof(hdr))
                    if res != 0:
                        self._next_open_at = time.monotonic() + 0.1
                        self._close_winmm()
                        self._open_gen += 1
                        break
                    self._in_flight[i] = True
                    self._read += n
                    self._written += n
                    if self.stream:
                        self.stream.note_read(self._read)
                    elif self.source:
                        self.source.note_read(self._read)
                    self.started = True
                    self.starved = None

                rem = len(buf) - self._read
                if not any(self._in_flight):
                    if done and rem < 4:
                        self.finished = True
                        self.starved = None
                    elif rem < 4:
                        self.waiting = True
                        if self.starved is None:
                            self.starved = time.monotonic()


    def play(self, source, sec=0.0, paused=False, speed=1.0):
        with self.lock:
            self.source, self.paused, self.want = source, paused, speed
            self._wm_reset_stream(sec)

    def seek(self, sec):
        with self.lock:
            self._wm_reset_stream(sec)

    def stop(self):
        with self.lock:
            self.source = None
            self._wm_reset_stream(0.0)

    def pause(self):
        with self.lock:
            self.paused = True
            self._wm_hw_pos()
            if self._hwo:
                self._wm.waveOutPause(self._hwo)

    def resume(self):
        with self.lock:
            if not self.paused:
                return
            spot = self._wm_hw_pos()
            self.paused = False
            # a device left paused can stall or sleep, so carry on with a fresh one
            self._open_gen += 1
            self._next_open_at = 0.0
            self._close_winmm()
            self._wm_reset_stream(spot)

    def set_volume(self, v):
        with self.lock:
            self.volume = max(0.0, min(1.0, v))

    def reopen(self, device=None):
        with self.lock:
            self._open_gen += 1
            self._open_fail_count = 0
            self._next_open_at = 0.0
            self.device = _WAVE_MAPPER if device is None else device
            self._close_winmm()
            self._open_winmm()

    def set_speed(self, speed):
        with self.lock:
            self._wm_handoff(speed)

    def reload_dsp(self):
        with self.lock:
            self._wm_handoff(self.want)

    def position(self):
        # read the latest snapshot written by the audio loop without locking
        pos, _hw, speed, ts, started, paused = self._pos_snap
        if started and not paused and self.source:
            return pos + max(0.0, min(0.25, time.monotonic() - ts)) * speed
        return pos

    def buffering(self):
        starved = self.starved
        return bool(self.source and self._hwo and not self.paused and starved and time.monotonic() - starved > GRACE)

    def shutdown(self):
        self.alive = False
        self._wake()
        thread = getattr(self, "_thread", None)
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=1.5)
        with self.lock:
            self._open_gen += 1
            self.source = None
            self._drop_streams()
            self._close_winmm()
            opening = self._opening
        if self._k32 and not opening and not (thread and thread.is_alive()):
            self._k32.CloseHandle(self._ev)

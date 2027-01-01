import ctypes
import threading
from collections import deque

import numpy as np

from pulse.config import RATE


class Events:
    def __init__(self):
        self.event = threading.Event()

    def CreateEventW(self, *_):
        return 0

    def SetEvent(self, _):
        self.event.set()

    def WaitForSingleObject(self, _, ms):
        self.event.wait(ms / 1000)
        self.event.clear()

    def CloseHandle(self, _):
        pass


class Output:
    def __init__(self, events):
        self.events, self.lock = events, threading.Lock()
        self.queue, self.stream = deque(), None
        self.played, self.volume, self.paused = 0, 1.0, False

    def _fill(self, out, frames, *_):
        need, filled = frames * 4, 0
        out_mv = memoryview(out)
        with self.lock:
            while not self.paused and self.queue and filled < need:
                item = self.queue[0]
                mv, off = item[1], item[2]
                avail = len(mv) - off
                take = min(avail, need - filled)
                out_mv[filled:filled + take] = mv[off:off + take]
                filled += take
                item[2] = off + take
                if item[2] >= len(mv):
                    item[0].dwFlags |= 1
                    self.queue.popleft()
                    self.events.SetEvent(0)
            self.played += filled
        if filled < need:
            out_mv[filled:need] = bytes(need - filled)
        vol = self.volume
        if filled and abs(vol - 1.0) >= 1e-4:
            if vol <= 0.0:
                out_mv[:filled] = bytes(filled)
            else:
                samples = np.frombuffer(out_mv[:filled], np.int16)
                scaled = np.clip(samples.astype(np.float32) * vol, -32768.0, 32767.0).astype(np.int16)
                out_mv[:filled] = scaled.tobytes()

    def waveOutOpen(self, handle, device, *_):
        try:
            import sounddevice
            self.stream = sounddevice.RawOutputStream(samplerate=RATE, channels=2, dtype="int16",
                                                      latency=0.08,
                                                      device=device if 0 <= device < 10000 else None, callback=self._fill)
            self.stream.start()
        except Exception as exc:
            print(f"[Audio] {exc}")
            return 1
        handle._obj.value = 1
        return 0

    def waveOutWrite(self, _, header, __):
        hdr = header._obj
        raw = ctypes.string_at(hdr.lpData, hdr.dwBufferLength)
        with self.lock:
            self.queue.append([hdr, memoryview(raw), 0])
        return 0

    def waveOutGetPosition(self, _, info, __):
        late = int(self.stream.latency * RATE) * 4 if self.stream else 0
        info._obj.wType, info._obj.cb = 4, max(0, self.played - late)
        return 0

    def waveOutReset(self, _):
        with self.lock:
            for hdr, _data, _off in self.queue:
                hdr.dwFlags |= 1
            self.queue.clear()
            self.played, self.paused = 0, False

    def waveOutPause(self, _):
        self.paused = True

    def waveOutRestart(self, _):
        self.paused = False

    def waveOutSetVolume(self, _, value):
        self.volume = (value & 0xFFFF) / 0xFFFF

    def waveOutClose(self, _):
        if self.stream:
            self.stream.close()
            self.stream = None

    def waveOutPrepareHeader(self, *_):
        return 0

    waveOutUnprepareHeader = waveOutPrepareHeader


def bind():
    events = Events()
    return Output(events), events

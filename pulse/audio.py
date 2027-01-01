import logging
import math
import os
import subprocess
import tempfile
import threading
import time

from pulse.config import NO_WIN, PCM_RATE, RATE, ffmpeg_exe
from pulse.util import eq_freqs

from typing import ClassVar

log = logging.getLogger(__name__)

_np = None
_pylibrb = False
_EQ_LOCK = threading.RLock()
_EQ_FFT = 4096
_EQ_HOP = 2048
_EQ_TAPS = 2047
_EQ_HALF = _EQ_TAPS // 2


def _numpy():
    global _np
    if _np is None:
        import numpy as np
        _np = np
    return _np


def _librb():
    global _pylibrb
    if _pylibrb is False:
        try:
            import pylibrb
            _pylibrb = pylibrb
        except ImportError:
            _pylibrb = None
    return _pylibrb


def _biquad_mag(w, kind, freq, gain_db, bw=1.0):
    np = _numpy()
    if abs(gain_db) < 0.05:
        return np.ones_like(w)
    A = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * max(10.0, min(RATE * 0.49, float(freq))) / RATE
    cw, sw = math.cos(w0), math.sin(w0)
    if kind == "peak":
        alpha = sw * math.sinh((math.log(2.0) / 2.0) * bw * w0 / max(sw, 1e-6))
        b0, b1, b2 = 1.0 + alpha * A, -2.0 * cw, 1.0 - alpha * A
        a0, a1, a2 = 1.0 + alpha / A, -2.0 * cw, 1.0 - alpha / A
    else:
        alpha = sw * 0.7071067811865476
        sqA = 2.0 * math.sqrt(A) * alpha
        if kind == "low":
            b0 = A * ((A + 1.0) - (A - 1.0) * cw + sqA)
            b1 = 2.0 * A * ((A - 1.0) - (A + 1.0) * cw)
            b2 = A * ((A + 1.0) - (A - 1.0) * cw - sqA)
            a0 = (A + 1.0) + (A - 1.0) * cw + sqA
            a1 = -2.0 * ((A - 1.0) + (A + 1.0) * cw)
            a2 = (A + 1.0) + (A - 1.0) * cw - sqA
        else:
            b0 = A * ((A + 1.0) + (A - 1.0) * cw + sqA)
            b1 = -2.0 * A * ((A - 1.0) + (A + 1.0) * cw)
            b2 = A * ((A + 1.0) + (A - 1.0) * cw - sqA)
            a0 = (A + 1.0) - (A - 1.0) * cw + sqA
            a1 = 2.0 * ((A - 1.0) - (A + 1.0) * cw)
            a2 = (A + 1.0) - (A - 1.0) * cw - sqA
    z1 = np.exp(-1j * w)
    z2 = z1 * z1
    num = b0 + b1 * z1 + b2 * z2
    den = a0 + a1 * z1 + a2 * z2
    return np.abs(num / den)


def _compile_eq_fir(eq_gains: tuple[float, ...]):
    np = _numpy()
    freqs = eq_freqs(len(eq_gains))
    octaves = round(math.log2(16000 / 32) / (len(freqs) - 1), 2)
    max_boost = max(0.0, *eq_gains)
    w = np.linspace(0.0, math.pi, _EQ_FFT // 2 + 1, dtype=np.float64)
    mag = np.ones(w.shape, dtype=np.float64)
    last = len(freqs) - 1
    for band, gain in enumerate(eq_gains):
        if abs(gain) < 0.1:
            continue
        if band == 0:
            mag *= _biquad_mag(w, "low", freqs[band] * 7 // 2, gain)
        elif band == last:
            mag *= _biquad_mag(w, "high", freqs[band] // 2, gain)
        else:
            mag *= _biquad_mag(w, "peak", freqs[band], gain, octaves)
    # prevent overlapping adjacent bands from piling past the user's max requested dB boost
    if max_boost > 0.0:
        cap = max_boost + 1.0
        db = 20.0 * np.log10(np.maximum(mag, 1e-6))
        over = db > cap * 0.75
        if np.any(over):
            head = cap - cap * 0.75
            db[over] = cap * 0.75 + head * np.tanh((db[over] - cap * 0.75) / max(head, 1e-3))
            mag = 10.0 ** (db / 20.0)
    # moderate headroom trim prevents limiter pumping while keeping vocals loud and bass punchy
    preamp = 10.0 ** ((-min(4.0, 0.35 * max_boost)) / 20.0)
    mag *= preamp
    impulse = np.fft.fftshift(np.fft.irfft(mag, n=_EQ_FFT))
    center = _EQ_FFT // 2
    taps = impulse[center - _EQ_HALF:center + _EQ_HALF + 1] * np.hanning(_EQ_TAPS)
    kernel = np.zeros(_EQ_FFT, dtype=np.float32)
    kernel[:_EQ_TAPS] = taps.astype(np.float32)
    return np.fft.rfft(kernel).astype(np.complex64)[:, None], True

RAW_INT16 = ["-f", "s16le", "-ar", str(RATE), "-ac", "2"]
LIMITER = "alimiter=limit=0.97:attack=7:release=250:level=false"
DITHER = "aresample=osf=s16:dither_method=triangular"

class PcmFile:
    in_ram = True
    RAM_MAX = 64 << 20

    def __init__(self):
        self.lock = threading.Lock()
        self.file = tempfile.SpooledTemporaryFile(max_size=PcmFile.RAM_MAX)
        self.size = 0

    def __len__(self):
        return self.size

    def __getitem__(self, span: slice) -> bytes:
        with self.lock:
            stop = min(self.size, span.stop)
            if self.file.closed or stop <= span.start:
                return b""
            self.file.seek(span.start)
            return self.file.read(stop - span.start)

    def read_into(self, start: int, buf: bytearray, length: int) -> int:
        with self.lock:
            stop = min(self.size, start + length)
            if self.file.closed or stop <= start:
                return 0
            self.file.seek(start)
            return self.file.readinto(memoryview(buf)[:stop - start]) or 0

    def extend(self, data: bytes):
        with self.lock:
            if not self.file.closed:
                self.file.seek(self.size)
                self.file.write(data)
                self.size += len(data)

    def reset(self):
        with self.lock:
            self.size = 0
            if not self.file.closed:
                self.file.seek(0)
                self.file.truncate(0)

    def close(self):
        with self.lock:
            self.size = 0
            self.file.close()


class _RingPcm:
    """Fixed-capacity circular PCM buffer keyed by virtual byte offset."""

    def __init__(self, max_bytes: int = PCM_RATE * 6):
        self.lock = threading.Lock()
        self.max_bytes = max_bytes
        self.base = 0
        self.size = 0
        self.closed = False
        self.buf = bytearray(max_bytes)

    def __len__(self):
        return self.size

    def _copy_out(self, start: int, stop: int, dst=None):
        if self.closed or stop <= start or stop <= self.base:
            return 0 if dst is not None else b""
        start = max(start, self.base)
        n = stop - start
        if n <= 0:
            return 0 if dst is not None else b""
        cap = self.max_bytes
        pos = start % cap
        first = min(n, cap - pos)
        second = n - first
        if dst is not None:
            dst[:first] = self.buf[pos:pos + first]
            if second:
                dst[first:n] = self.buf[:second]
            return n
        if not second:
            return bytes(self.buf[pos:pos + first])
        return bytes(self.buf[pos:pos + first]) + bytes(self.buf[:second])

    def __getitem__(self, span: slice) -> bytes:
        with self.lock:
            return self._copy_out(span.start, min(self.size, span.stop))

    def read_into(self, start: int, dst: bytearray, length: int) -> int:
        with self.lock:
            return self._copy_out(start, min(self.size, start + length), dst)

    def extend(self, data: bytes):
        n = len(data)
        if not n:
            return
        with self.lock:
            if self.closed:
                return
            cap = self.max_bytes
            if n >= cap:
                tail = data[n - cap:]
                end_pos = (self.size + n) % cap
                if end_pos == 0:
                    self.buf[:] = tail
                else:
                    # keep bytes aligned with virtual offset % cap
                    first = cap - end_pos
                    self.buf[end_pos:] = tail[:first]
                    self.buf[:end_pos] = tail[first:]
                self.size += n
                self.base = self.size - cap
                return
            pos = self.size % cap
            first = min(n, cap - pos)
            self.buf[pos:pos + first] = data[:first]
            if first < n:
                self.buf[:n - first] = data[first:]
            self.size += n
            if self.size > cap:
                self.base = self.size - cap

    def reset(self):
        with self.lock:
            self.base = self.size = 0

    def close(self):
        with self.lock:
            self.closed = True
            self.base = self.size = 0
            self.buf = bytearray()


class Feed:
    def __init__(self, data=b"", meta=None, done=False, local_path=""):
        self.lock = threading.Lock()
        self.data = bytearray(data)
        self.local_path = local_path
        self.meta = meta or {}
        self.done = done
        self.error = ""
        self.version = 0
        self.background = False
        self.from_cache = False
        self.cancel = threading.Event()

    def append(self, chunk: bytes):
        if chunk:
            with self.lock:
                self.data.extend(chunk)

    def restart(self):
        with self.lock:
            self.data.clear()
            self.version += 1

    def clear_data(self):
        with self.lock:
            self.data.clear()

    def read_since(self, offset: int, expected_version: int, limit: int = 32768) -> tuple[bytes, int, bool, str]:
        with self.lock:
            if self.version != expected_version:
                return b"", self.version, self.done, self.error
            chunk = bytes(self.data[offset:offset + limit])
            return chunk, self.version, self.done, self.error

    def size(self) -> int:
        with self.lock:
            return len(self.data)

    def snapshot_bytes(self) -> bytes:
        with self.lock:
            return bytes(self.data)


def write_all(pipe, data, stop_event):
    remaining = memoryview(data)
    while remaining and not stop_event.is_set():
        written = pipe.write(remaining)
        if not written:
            break
        remaining = remaining[written:]


class Decoder:
    def __init__(self, feed, key=""):
        self.feed = feed
        self.key = key
        self.pcm = PcmFile()
        self.done = False
        self.proc = None
        self._proc_lock = threading.Lock()
        self.stop = threading.Event()
        self._read_cursor = 0
        self._cond = threading.Condition()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def note_read(self, offset: int):
        if offset > self._read_cursor:
            self._read_cursor = offset
            with self._cond:
                self._cond.notify_all()

    def seconds(self):
        return len(self.pcm) / PCM_RATE

    def close(self):
        self.stop.set()
        with self._cond:
            self._cond.notify_all()
        with self._proc_lock:
            proc = self.proc
            self.proc = None
        if proc:
            try:
                proc.kill()
            except OSError:
                log.debug("ignored", exc_info=True)
            for pipe in (proc.stdin, proc.stdout):
                if pipe:
                    try:
                        pipe.close()
                    except OSError:
                        log.debug("ignored", exc_info=True)
            try:
                proc.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                log.debug("ignored", exc_info=True)
        self.pcm.close()

    @staticmethod
    def _command(source):
        return [ffmpeg_exe(), "-loglevel", "quiet", "-probesize", "32768", "-analyzeduration", "0",
                "-i", source, "-vn", "-af", f"volume=-3dB,{LIMITER}",
                *RAW_INT16, "-flush_packets", "1", "pipe:1"]

    def _write(self, proc, feed, version):
        sent = 0
        try:
            while not self.stop.is_set() and not feed.cancel.is_set():
                chunk, cur_ver, done, error = feed.read_since(sent, version, 32768)
                if cur_ver != version:
                    break
                if chunk:
                    write_all(proc.stdin, chunk, self.stop)
                    sent += len(chunk)
                elif done or error:
                    break
                else:
                    time.sleep(0.015)
        except (OSError, ValueError):
            log.debug("ignored", exc_info=True)
        finally:
            try:
                proc.stdin.close()
            except (OSError, ValueError):
                log.debug("ignored", exc_info=True)

    def _read(self, proc):
        while not self.stop.is_set():
            chunk = proc.stdout.read(65536)
            if not chunk:
                break
            self.pcm.extend(chunk)

    def _spawn(self, args, stdin=None):
        with self._proc_lock:
            if self.stop.is_set():
                return None
            proc = subprocess.Popen(args, stdin=stdin, stdout=subprocess.PIPE,
                                    bufsize=0, creationflags=NO_WIN)
            self.proc = proc
            return proc

    def _run(self):
        feed = self.feed
        try:
            if feed.local_path and os.path.isfile(feed.local_path):
                self.pcm.reset()
                proc = self._spawn(self._command(feed.local_path))
                if proc:
                    self._read(proc)
                    try:
                        proc.kill()
                        proc.wait(timeout=2)
                    except (OSError, subprocess.TimeoutExpired):
                        log.debug("ignored", exc_info=True)
                self.done = True
                return
            early = False
            while not self.stop.is_set():
                version = feed.version
                self.pcm.reset()
                proc = self._spawn(self._command("pipe:0"), stdin=subprocess.PIPE)
                if not proc:
                    break
                threading.Thread(target=self._write, args=(proc, feed, version), daemon=True).start()
                self._read(proc)
                early = not feed.done
                with self._proc_lock:
                    if self.proc is proc:
                        self.proc = None
                try:
                    proc.kill()
                    proc.wait(timeout=2)
                except (OSError, subprocess.TimeoutExpired):
                    log.debug("ignored", exc_info=True)
                while early and not (feed.done or feed.error or feed.cancel.is_set() or self.stop.is_set() or feed.version != version):
                    time.sleep(0.05)
                if feed.version == version:
                    break
            if (early or not self.pcm) and feed.done and not self.stop.is_set():
                self._from_file()
        except (OSError, ValueError) as exc:
            with feed.lock:
                feed.error = str(exc)
        self.done = True

    def _from_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "a")
            with open(path, "wb") as f:
                f.write(self.feed.snapshot_bytes())
            self.pcm.reset()
            proc = self._spawn(self._command(path))
            if not proc:
                return
            try:
                self._read(proc)
            finally:
                with self._proc_lock:
                    if self.proc is proc:
                        self.proc = None
                try:
                    proc.kill()
                    proc.wait(timeout=2)
                except (OSError, subprocess.TimeoutExpired):
                    log.debug("ignored", exc_info=True)


class Stretch:
    eq: ClassVar[list[float]] = [0.0, 0.0, 0.0, 0.0, 0.0]
    _eq_cache_key = None
    _eq_cache_val = None

    def __init__(self, decoder, speed, start):
        self.decoder = decoder
        self.speed = speed
        self.start = start
        self.pcm = _RingPcm()
        self.done = False
        self.proc = None
        self._proc_lock = threading.Lock()
        self.stop = threading.Event()
        self._read_cursor = 0
        self._cond = threading.Condition()
        with _EQ_LOCK:
            self._eq_snapshot = tuple(Stretch.eq)
        threading.Thread(target=self._run, daemon=True).start()

    def note_read(self, offset: int):
        if offset > self._read_cursor:
            self._read_cursor = offset
            with self._cond:
                self._cond.notify_all()
        self.decoder.note_read(int((self.start + max(0, offset) / PCM_RATE * self.speed) * RATE) * 4)

    @classmethod
    def set_eq(cls, gains):
        with _EQ_LOCK:
            cls.eq = [float(g) for g in gains]
            cls._eq_cache_key = None

    @classmethod
    def _eq_kernel(cls, gains: tuple[float, ...]):
        with _EQ_LOCK:
            if cls._eq_cache_key != gains:
                cls._eq_cache_val = _compile_eq_fir(gains)
                cls._eq_cache_key = gains
            return cls._eq_cache_val

    @classmethod
    def has_eq(cls):
        with _EQ_LOCK:
            return any(abs(gain) >= 0.1 for gain in cls.eq)

    @staticmethod
    def changes_speed(speed):
        return abs(speed - 1.0) > 1e-3

    @classmethod
    def active(cls, speed):
        return cls.changes_speed(speed) or cls.has_eq()

    @classmethod
    def chain(cls, speed):
        filters = []
        if cls.changes_speed(speed) and not _librb():
            filters.append(f"atempo={speed}")
        if cls.has_eq():
            filters.extend(cls._eq_filters())
        if not filters:
            return "anull"
        return ",".join(["aformat=sample_fmts=dbl", *filters, DITHER])

    @classmethod
    def _eq_filters(cls):
        frequencies = eq_freqs(len(cls.eq))
        octaves = round(math.log2(16000 / 32) / (len(frequencies) - 1), 2)
        filters = [f"volume={-min(4.0, 0.35 * max(0.0, *cls.eq)):.1f}dB"]
        last_band = len(frequencies) - 1
        for band, gain in enumerate(cls.eq):
            frequency = frequencies[band]
            if abs(gain) < 0.1:
                continue
            if band == 0:
                filters.append(f"lowshelf=f={frequency * 7 // 2}:g={gain:.1f}")
            elif band == last_band:
                filters.append(f"highshelf=f={frequency // 2}:g={gain:.1f}")
            else:
                filters.append(f"equalizer=f={frequency}:t=o:w={octaves}:g={gain:.1f}")
        filters.append(LIMITER)
        return filters

    def close(self):
        self.stop.set()
        with self._cond:
            self._cond.notify_all()
        with self._proc_lock:
            proc = self.proc
            self.proc = None
        if proc:
            try:
                proc.kill()
            except OSError:
                log.debug("ignored", exc_info=True)
            for pipe in (proc.stdin, proc.stdout):
                if pipe:
                    try:
                        pipe.close()
                    except OSError:
                        log.debug("ignored", exc_info=True)
            try:
                proc.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                log.debug("ignored", exc_info=True)
        self.pcm.close()

    def _wait_room(self):
        # Keep <= 3s buffered ahead of playback read cursor inside the compact _RingPcm
        max_ahead = PCM_RATE * 3
        if self.pcm.size - self._read_cursor > max_ahead:
            with self._cond:
                while not self.stop.is_set() and self.pcm.size - self._read_cursor > max_ahead:
                    self._cond.wait(timeout=0.05)

    def _uses_rubberband(self):
        return self.changes_speed(self.speed) and _librb() is not None

    def _stretcher(self):
        if not self._uses_rubberband():
            return None, 0
        pylibrb = _librb()
        np = _numpy()
        options = pylibrb.Option.PROCESS_REALTIME | pylibrb.Option.ENGINE_FINER
        rubberband = pylibrb.RubberBandStretcher(RATE, 2, options, 1 / self.speed)
        rubberband.set_max_process_size(8192)
        padding = rubberband.get_preferred_start_pad()
        if padding:
            rubberband.process(np.zeros((2, padding), np.float32), False)
        return rubberband, rubberband.get_start_delay() * 2  # frames

    @staticmethod
    def _to_int16_bytes(np, samples, lim_state=None):
        if lim_state is not None and len(samples):
            # transparent block peak limiter (instant attack, 220 ms release) avoids waveshaping distortion
            peak = float(np.max(np.abs(samples)))
            cur = lim_state[0]
            target = 0.97 / peak if peak > 0.97 else 1.0
            if target < cur:
                gain = target
            else:
                alpha = 1.0 - math.exp(-len(samples) / (RATE * 0.22))
                gain = cur + (target - cur) * alpha
            lim_state[0] = gain
            if gain < 0.9999:
                np.multiply(samples, gain, out=samples)
        np.clip(samples, -0.97, 0.97, out=samples)
        np.multiply(samples, 32767.0, out=samples)
        return samples.astype(np.int16).tobytes()

    def _run_in_process(self, use_eq: bool, use_rb: bool):
        np = _numpy()
        kernel, use_lim = self._eq_kernel(self._eq_snapshot) if use_eq else (None, False)
        lim_state = [1.0] if use_lim else None
        rubberband, skip_frames = self._stretcher() if use_rb else (None, 0)
        in_buf = np.zeros((_EQ_FFT, 2), dtype=np.float32)
        stage = np.zeros((_EQ_HOP, 2), dtype=np.float32)
        rb_in = np.empty((2, _EQ_HOP), dtype=np.float32) if use_rb else None
        spec_buf = np.empty((_EQ_FFT // 2 + 1, 2), dtype=np.complex64) if (use_eq and hasattr(np.fft, "rfft") and np.__version__.startswith("2.")) else None
        staged = 0
        sent = int(self.start * RATE) * 4
        hop_bytes = _EQ_HOP * 4
        drop_eq = _EQ_HALF if use_eq else 0

        def emit_audio(out_block, end_of_stream=False):
            nonlocal drop_eq, skip_frames
            if drop_eq and len(out_block):
                cut = min(drop_eq, len(out_block))
                drop_eq -= cut
                out_block = out_block[cut:]
            if rubberband:
                n_out = len(out_block)
                if n_out:
                    if n_out <= _EQ_HOP:
                        np.copyto(rb_in[:, :n_out], out_block.T)
                        rubberband.process(rb_in[:, :n_out], end_of_stream)
                    else:
                        rubberband.process(np.ascontiguousarray(out_block.T, dtype=np.float32), end_of_stream)
                elif end_of_stream:
                    rubberband.process(np.zeros((2, 1), np.float32), True)
                ready = rubberband.available()
                if ready <= 0:
                    return
                out_block = np.ascontiguousarray(rubberband.retrieve(ready).T, dtype=np.float32)
                if skip_frames:
                    cut = min(skip_frames, len(out_block))
                    skip_frames -= cut
                    out_block = out_block[cut:]
            if len(out_block):
                self.pcm.extend(self._to_int16_bytes(np, out_block, lim_state))

        def process_hop(count):
            # wait for full hops (or end of song) so short reads don't leave gaps
            in_buf[:_EQ_HOP] = in_buf[_EQ_HOP:]
            in_buf[_EQ_HOP:_EQ_HOP + count] = stage[:count]
            if count < _EQ_HOP:
                in_buf[_EQ_HOP + count:] = 0.0
            spec = np.fft.rfft(in_buf, axis=0, out=spec_buf) if spec_buf is not None else np.fft.rfft(in_buf, axis=0)
            np.multiply(spec, kernel, out=spec)
            return np.fft.irfft(spec, n=_EQ_FFT, axis=0)[_EQ_HOP:_EQ_HOP + count]

        while not self.stop.is_set():
            self._wait_room()
            if self.stop.is_set():
                break
            decoding_over = self.decoder.done or self.decoder.stop.is_set()
            need = (_EQ_HOP - staged) * 4 if use_eq else hop_bytes
            chunk = self.decoder.pcm[sent:sent + need]
            chunk = chunk[:len(chunk) // 4 * 4]
            if chunk:
                sent += len(chunk)
                self.decoder.note_read(sent)
                frames = len(chunk) // 4
                block = np.frombuffer(chunk, np.int16).reshape(-1, 2).astype(np.float32)
                np.multiply(block, 1.0 / 32768.0, out=block)
                if use_eq:
                    stage[staged:staged + frames] = block
                    staged += frames
                    if staged < _EQ_HOP and not decoding_over:
                        continue
                    out_block = process_hop(staged)
                    staged = 0
                    emit_audio(out_block, False)
                else:
                    emit_audio(block, False)
            elif decoding_over:
                if use_eq:
                    if staged:
                        out_block = process_hop(staged)
                        staged = 0
                        emit_audio(out_block, False)
                    in_buf[:_EQ_HOP] = in_buf[_EQ_HOP:]
                    in_buf[_EQ_HOP:] = 0.0
                    spec = np.fft.rfft(in_buf, axis=0)
                    np.multiply(spec, kernel, out=spec)
                    tail = np.fft.irfft(spec, n=_EQ_FFT, axis=0)[_EQ_HOP:_EQ_HOP + _EQ_HALF]
                    emit_audio(tail, True)
                elif rubberband:
                    emit_audio(np.empty((0, 2), dtype=np.float32), True)
                break
            else:
                time.sleep(0.015)

    def _write_fallback(self, proc):
        sent = int(self.start * RATE) * 4
        try:
            while not self.stop.is_set():
                decoding_over = self.decoder.done or self.decoder.stop.is_set()
                chunk = self.decoder.pcm[sent:sent + 16384]
                chunk = chunk[:len(chunk) // 4 * 4]
                if chunk:
                    sent += len(chunk)
                    write_all(proc.stdin, chunk, self.stop)
                elif decoding_over:
                    break
                else:
                    time.sleep(0.015)
        except (OSError, ValueError):
            log.debug("ignored", exc_info=True)
        finally:
            try:
                proc.stdin.close()
            except (OSError, ValueError):
                log.debug("ignored", exc_info=True)

    def _command(self):
        return [ffmpeg_exe(), "-loglevel", "quiet", "-probesize", "32", "-analyzeduration", "0",
                *RAW_INT16, "-i", "pipe:0", "-filter:a", self.chain(self.speed),
                *RAW_INT16, "-flush_packets", "1", "pipe:1"]

    def _run(self):
        if self.stop.is_set():
            self.done = True
            return
        try:
            use_eq = any(abs(g) >= 0.1 for g in self._eq_snapshot)
            use_rb = self._uses_rubberband()
            if use_rb or not self.changes_speed(self.speed):
                self._run_in_process(use_eq, use_rb)
                self.done = True
                return
            # fall back to ffmpeg only when rubber band isn't installed and speed != 1.0
            with self._proc_lock:
                if self.stop.is_set():
                    self.done = True
                    return
                proc = subprocess.Popen(self._command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        bufsize=0, creationflags=NO_WIN)
                self.proc = proc
            threading.Thread(target=self._write_fallback, args=(proc,), daemon=True).start()
            while not self.stop.is_set():
                self._wait_room()
                chunk = proc.stdout.read(65536)
                if not chunk:
                    break
                self.pcm.extend(chunk)
            with self._proc_lock:
                if self.proc is proc:
                    self.proc = None
            try:
                proc.kill()
                proc.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                log.debug("ignored", exc_info=True)
        except (OSError, ValueError, MemoryError):
            log.warning("audio filter stopped", exc_info=True)
        self.done = True

"""Thread-safe PCM buffers, stream feeds, and decoder process shutdown helpers."""
import logging
import subprocess
import tempfile
import threading

from pulse.config import PCM_RATE

log = logging.getLogger(__name__)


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
                    # Keep bytes aligned with virtual offset % cap.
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


def stop_proc(proc: subprocess.Popen | None, wait_timeout: float = 2.0) -> None:
    if not proc:
        return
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
        proc.wait(timeout=wait_timeout)
    except (OSError, subprocess.TimeoutExpired):
        log.debug("ignored", exc_info=True)


def close_decoder(owner) -> None:
    owner.stop.set()
    with owner._cond:
        owner._cond.notify_all()
    with owner._proc_lock:
        proc = owner.proc
        owner.proc = None
    stop_proc(proc)
    owner.pcm.close()

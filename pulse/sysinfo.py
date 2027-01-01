import ctypes
import os
import shutil
import subprocess
import sys
import threading
from ctypes import wintypes
from functools import lru_cache
from typing import Any

from PySide6.QtCore import qVersion
from PySide6.QtQuick import QQuickWindow

from pulse.audio import Stretch
from pulse.util import fmt_bytes


@lru_cache(maxsize=1)
def _win_mem_api() -> tuple[Any, Any, Any, Any]:
    class PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (f"m{i}", ctypes.c_size_t) for i in range(10)
        ] + [("shared", ctypes.c_ulonglong)]

    k = ctypes.WinDLL("kernel32")
    k.GetCurrentProcess.restype = wintypes.HANDLE
    k.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    return (k, k.GetCurrentProcess(), PMC, PMC(cb=ctypes.sizeof(PMC)))


def process_ram_text() -> str:
    if sys.platform != "win32":
        try:
            with open("/proc/self/statm", encoding="ascii") as f:
                rss_pages = int(f.read().split()[1])
            return f"{rss_pages * os.sysconf('SC_PAGE_SIZE') / 1048576:.0f} MB"
        except (OSError, ValueError, AttributeError):
            pass
        try:
            import resource
            rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            mb = rss / 1048576 if sys.platform == "darwin" else rss / 1024
            return f"{mb:.0f} MB"
        except (ImportError, OSError):
            return "n/a"
    k, me, pmc_cls, c = _win_mem_api()
    c.cb = ctypes.sizeof(pmc_cls)
    if k.K32GetProcessMemoryInfo(me, ctypes.byref(c), c.cb):
        return f"{c.m9 / 1048576:.0f} MB"
    c.cb = pmc_cls.m8.offset
    if k.K32GetProcessMemoryInfo(me, ctypes.byref(c), c.cb):
        return f"{c.m1 / 1048576:.0f} MB"
    return "n/a"


def memory_totals() -> tuple[str, str]:
    """Return (free_memory_text, total_memory_text) across Windows, Linux and macOS."""
    if os.name == "nt":
        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("dwLength", wintypes.DWORD),
                ("dwMemoryLoad", wintypes.DWORD),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = MemoryStatus(dwLength=ctypes.sizeof(MemoryStatus))
        if ctypes.WinDLL("kernel32").GlobalMemoryStatusEx(ctypes.byref(status)):
            return fmt_bytes(status.ullAvailPhys), f"of {fmt_bytes(status.ullTotalPhys)}"
        return "n/a", ""
    try:
        info = {}
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 2 and parts[0] in ("MemTotal:", "MemAvailable:"):
                    info[parts[0]] = int(parts[1]) * 1024
        if "MemTotal:" in info and "MemAvailable:" in info:
            return fmt_bytes(info["MemAvailable:"]), f"of {fmt_bytes(info['MemTotal:'])}"
    except (OSError, ValueError):
        pass
    if sys.platform == "darwin":
        try:
            sysctl = shutil.which("sysctl")
            vm_stat = shutil.which("vm_stat")
            if not sysctl or not vm_stat:
                return "n/a", ""
            total = int(subprocess.check_output([sysctl, "-n", "hw.memsize"], text=True, timeout=3).strip())
            vm = subprocess.check_output([vm_stat], text=True, timeout=3)
            page_size = 4096
            pages = 0
            for line in vm.splitlines():
                if "page size of" in line:
                    page_size = int(line.split("page size of")[1].split()[0])
                elif line.startswith(("Pages free:", "Pages inactive:", "Pages speculative:")):
                    pages += int(line.split(":")[1].strip().rstrip("."))
            return fmt_bytes(pages * page_size), f"of {fmt_bytes(total)}"
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return "n/a", ""


def disk_totals(folder: str) -> tuple[str, str]:
    try:
        usage = shutil.disk_usage(folder)
        return fmt_bytes(usage.free), f"of {fmt_bytes(usage.total)}"
    except OSError:
        return "n/a", ""


def usage_snapshot(e) -> dict:
    audio, covers, total = e.cache.usage_stats()
    dec = e.decoder
    meta = dec.feed.meta if dec else {}
    t = e.current()
    active_dl = sum(1 for f in list(e.feeds.values()) if not f.done and not f.error and not f.cancel.is_set())
    pcm_mb = len(dec.pcm) / 1048576 if dec else 0.0
    pcm_sec = dec.seconds() if dec else 0.0
    src = "Idle" if not dec else ("Local File" if dec.feed.local_path else ("Local Cache" if dec.feed.from_cache else "Live Stream"))
    active_eq = sum(1 for g in Stretch.eq if abs(g) >= 0.1)
    gpu = getattr(QQuickWindow.graphicsApi(), "name", "GPU")
    mem_songs, mem_audio = e.cache.ram_usage()
    free_mem, total_mem = memory_totals()
    free_disk, total_disk = disk_totals(e.cache.folder)
    return {
        "ram": process_ram_text(),
        "freeMemory": free_mem,
        "totalMemory": total_mem,
        "freeDisk": free_disk,
        "totalDisk": total_disk,
        "precache": e.precache_status(),
        "memSongs": mem_songs,
        "memAudio": fmt_bytes(mem_audio),
        "songs": len(e.cache.disk_index),
        "lists": len(e.lists()),
        "total": fmt_bytes(total),
        "audio": fmt_bytes(audio),
        "covers": fmt_bytes(covers),
        "extra": fmt_bytes(max(0, total - audio - covers)),
        "share": audio / total if total else 0,
        "coverShare": covers / total if total else 0,
        "netRate": f"{fmt_bytes(e.net_bps)}/s" if e.net_bps >= 512 else "Idle",
        "netTotal": fmt_bytes(e.net_bytes),
        "resolveMs": f"{e.last_resolve_ms} ms" if e.last_resolve_ms else "—",
        "activeDl": active_dl,
        "warmLinks": len(e.links),
        "source": src,
        "codec": f"{meta.get('acodec', 'opus')} / {meta.get('ext', 'webm')} ({meta.get('abr', 128)} kbps)" if dec else "—",
        "protocol": f"{meta.get('protocol', 'https').upper()} • {meta.get('extractor', 'YouTube')}" if dec else "—",
        "videoId": (t.video_id if t and t.video_id else meta.get("video_id", "")) or "—",
        "pcmBuf": f"{pcm_sec:.1f}s ({pcm_mb:.1f} MB) • 48 kHz s16le ({e.player.backend_name})" if dec else f"0.0s ({e.player.backend_name})",
        "dsp": f"{active_eq}/{len(Stretch.eq)} EQ bands • {e.speed}x • {'Built-in DSP' if e.player.stream else 'Direct PCM'}",
        "runtime": f"Python {sys.version.split()[0]} • Qt {qVersion()} ({gpu}) • {threading.active_count()} threads",
    }

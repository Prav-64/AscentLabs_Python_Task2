import ctypes
import os
import shutil
import subprocess


def _linux_adapters():
    exe = shutil.which("nvidia-smi")
    if exe:
        try:
            out = subprocess.check_output(
                [exe, "--query-gpu=name", "--format=csv,noheader"],
                text=True, timeout=3, stderr=subprocess.DEVNULL,
            )
            return [(i, ln.strip()) for i, ln in enumerate(out.splitlines()) if ln.strip()]
        except (OSError, subprocess.SubprocessError):
            pass
    return []


def adapters():
    if os.name != "nt":
        return _linux_adapters()

    class Desc(ctypes.Structure):
        _fields_ = [("name", ctypes.c_wchar * 128), ("ids", ctypes.c_uint * 4), ("memory", ctypes.c_size_t * 3),
                    ("luid", ctypes.c_uint * 2), ("flags", ctypes.c_uint)]

    def call(obj, slot, *args):
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        kinds = [ctypes.c_void_p] + [type(a) if isinstance(a, ctypes.c_uint) else ctypes.c_void_p for a in args]
        return ctypes.WINFUNCTYPE(ctypes.c_long, *kinds)(table[slot])(obj, *args)

    factory, found, i = ctypes.c_void_p(), [], 0
    iid = (ctypes.c_ubyte * 16).from_buffer_copy(bytes.fromhex("78ae0a776ff2ba4da829253c83d1b387"))
    if ctypes.WinDLL("dxgi").CreateDXGIFactory1(iid, ctypes.byref(factory)):
        return []
    adapter = ctypes.c_void_p()
    while not call(factory, 12, ctypes.c_uint(i), ctypes.byref(adapter)):
        desc = Desc()
        call(adapter, 10, ctypes.byref(desc))
        if not desc.flags & 2:
            found.append((i, desc.name))
        call(adapter, 2)
        i += 1
    call(factory, 2)
    return found

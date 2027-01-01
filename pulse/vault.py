import ctypes
import os
import shutil
import threading

from pulse.config import CACHE_DIR, COOKIES_PATH, DATA_DIR

PATH = os.path.join(DATA_DIR, "cookies.dpapi")
MARKER = os.path.join(DATA_DIR, "cookies.keyring")
_memory = ""
_broken = False
_exists: bool | None = None
_lock = threading.Lock()
LOGIN_COOKIES = ("LOGIN_INFO", "__Secure-3PSID", "SID")


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def _dpapi(function: str, data: bytes) -> bytes:
    crypt, kernel = ctypes.WinDLL("crypt32"), ctypes.WinDLL("kernel32")
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    buffers = [ctypes.create_string_buffer(x, len(x)) for x in (data, b"PulsePlayer.cookies")]
    blobs = [_Blob(len(b), ctypes.addressof(b)) for b in buffers]
    out = _Blob()
    if not getattr(crypt, function)(ctypes.byref(blobs[0]), None, ctypes.byref(blobs[1]), None, None, 1, ctypes.byref(out)):
        raise OSError("Windows could not protect the sign-in")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        kernel.LocalFree(out.data)


def save(text: str):
    global _memory, _broken, _exists
    _memory, _broken, _exists = text, False, True
    if os.name == "nt":
        with open(PATH + ".tmp", "wb") as f:
            f.write(_dpapi("CryptProtectData", text.encode()))
        os.replace(PATH + ".tmp", PATH)
        return
    try:
        import keyring
        keyring.set_password("PulsePlayer", "cookies", text)
        with open(MARKER, "w"):
            pass
    except Exception:
        print("[Sign-in] No system keychain: the sign-in lasts until the app closes")


def load() -> str:
    global _memory, _broken
    if not _memory and not _broken:
        try:
            if os.name == "nt":
                with open(PATH, "rb") as f:
                    _memory = _dpapi("CryptUnprotectData", f.read()).decode()
            elif os.path.isfile(MARKER):
                import keyring
                _memory = keyring.get_password("PulsePlayer", "cookies") or ""
        except Exception as exc:
            print(f"[Sign-in] {exc}")
        _broken = not _memory
    return _memory


def exists() -> bool:
    global _exists
    if _memory:
        return True
    if _exists is None:
        _exists = os.path.isfile(PATH if os.name == "nt" else MARKER)
    return _exists


def has_login(text: str) -> bool:
    return any(f"\t{name}\t" in text for name in LOGIN_COOKIES)


def refresh(text: str) -> bool:
    with _lock:
        if not exists() or not has_login(text):
            return False
        if text != load():
            save(text)
        return True


def problem() -> str:
    if not exists():
        return ""
    if not load():
        return "The saved sign-in can't be read on this PC."
    return "" if has_login(_memory) else "YouTube has ended this sign-in."


def clear():
    global _memory, _broken, _exists
    _memory, _broken, _exists = "", False, False
    if os.path.isfile(MARKER):
        try:
            import keyring
            keyring.delete_password("PulsePlayer", "cookies")
        except Exception as exc:
            print(f"[Sign-in] {exc}")
    for path in (PATH, MARKER, COOKIES_PATH, COOKIES_PATH + ".tmp"):
        if os.path.isfile(path):
            os.remove(path)


def migrate():
    shutil.rmtree(os.path.join(CACHE_DIR, "signin-profile"), ignore_errors=True)
    if os.path.isfile(COOKIES_PATH):
        with open(COOKIES_PATH, encoding="utf-8", errors="ignore") as f:
            lines = [x for x in f.read().splitlines() if "youtube.com" in x.split("\t")[0] or x.startswith("# ")]
        save("\n".join(lines) + "\n")
        os.remove(COOKIES_PATH)

import ctypes
import logging
import os
import shutil
import threading
from dataclasses import dataclass

from pulse.config import CACHE_DIR, COOKIES_PATH, DATA_DIR

log = logging.getLogger(__name__)

PATH = os.path.join(DATA_DIR, "cookies.dpapi")
MARKER = os.path.join(DATA_DIR, "cookies.keyring")


@dataclass
class _VaultState:
    memory: str = ""
    broken: bool = False
    exists: bool | None = None


_state = _VaultState()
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


def save(text: str) -> bool:
    with _lock:
        _state.memory, _state.broken, _state.exists = text, False, True
        if os.name == "nt":
            temp = f"{PATH}.{os.getpid()}.{threading.get_ident()}.tmp"
            try:
                with open(temp, "wb") as f:
                    f.write(_dpapi("CryptProtectData", text.encode()))
                os.replace(temp, PATH)
                return True
            except OSError:
                if os.path.exists(temp):
                    try:
                        os.remove(temp)
                    except OSError:
                        pass
                raise
        try:
            import keyring
            keyring.set_password("PulsePlayer", "cookies", text)
            with open(MARKER, "w", encoding="utf-8"):
                pass
            return True
        except Exception as exc:
            log.warning("no system keychain (%s): sign-in lasts until the app closes", exc)
            return False


def load() -> str:
    if not _state.memory and not _state.broken:
        try:
            if os.name == "nt":
                with open(PATH, "rb") as f:
                    _state.memory = _dpapi("CryptUnprotectData", f.read()).decode()
            elif os.path.isfile(MARKER):
                import keyring
                _state.memory = keyring.get_password("PulsePlayer", "cookies") or ""
        except FileNotFoundError:
            _state.broken = True
            return ""
        except Exception as exc:
            log.warning("sign-in load failed: %s", exc)
        _state.broken = not _state.memory
    return _state.memory


def exists() -> bool:
    if _state.memory:
        return True
    if _state.exists is None:
        _state.exists = os.path.isfile(PATH if os.name == "nt" else MARKER)
    return _state.exists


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
    return "" if has_login(_state.memory) else "YouTube has ended this sign-in."


def clear():
    _state.memory, _state.broken, _state.exists = "", False, False
    marker_ok = True
    if os.path.isfile(MARKER):
        try:
            import keyring
            keyring.delete_password("PulsePlayer", "cookies")
        except Exception as exc:
            marker_ok = False
            log.warning("sign-in keyring delete failed: %s", exc)
    paths = [PATH, PATH + ".tmp", COOKIES_PATH, COOKIES_PATH + ".tmp"]
    if marker_ok:
        paths.append(MARKER)
    for path in paths:
        if os.path.isfile(path):
            os.remove(path)


def migrate():
    shutil.rmtree(os.path.join(CACHE_DIR, "signin-profile"), ignore_errors=True)
    if os.path.isfile(COOKIES_PATH):
        with open(COOKIES_PATH, encoding="utf-8", errors="ignore") as f:
            lines = [x for x in f.read().splitlines() if "youtube.com" in x.split("\t")[0] or x.startswith("# ")]
        if save("\n".join(lines) + "\n"):
            os.remove(COOKIES_PATH)

from dataclasses import dataclass, field
import ctypes
import logging
import os
import time

log = logging.getLogger(__name__)


class _Caps(ctypes.Structure):
    _fields_ = [("mid", ctypes.c_uint16), ("pid", ctypes.c_uint16), ("version", ctypes.c_uint32),
                ("name", ctypes.c_wchar * 32), ("formats", ctypes.c_uint32), ("channels", ctypes.c_uint16),
                ("reserved", ctypes.c_uint16), ("support", ctypes.c_uint32)]


def _full_names():
    names = []
    try:
        import sounddevice
        for device in sounddevice.query_devices():
            if device["max_output_channels"] > 0:
                names.append(device["name"])
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        log.debug("sounddevice query failed: %s", error)
    return names


def _complete_name(short_name, full_names):
    best = ""
    for name in full_names:
        if name.startswith(short_name) and len(name) > len(best):
            best = name
    return best or short_name


@dataclass
class _DeviceState:
    cache: dict[str, tuple[dict[str, int], float]] = field(default_factory=dict)


_state = _DeviceState()


def _add_unique(found, name, number):
    key = name if name not in found else f"{name} ({number + 1})"
    found[key] = number


def _add_windows_outputs(found):
    winmm = ctypes.WinDLL("winmm")
    full_names = _full_names()
    for number in range(winmm.waveOutGetNumDevs()):
        caps = _Caps()
        result = winmm.waveOutGetDevCapsW(ctypes.c_size_t(number), ctypes.byref(caps), ctypes.sizeof(caps))
        if result != 0:
            continue
        name = caps.name
        if len(name) >= 31:
            name = _complete_name(name, full_names)
        _add_unique(found, name, number)


def _add_other_outputs(found):
    import sounddevice
    for number, device in enumerate(sounddevice.query_devices()):
        if device["max_output_channels"] > 0:
            _add_unique(found, device["name"], number)


def outputs(force: bool = False):
    cached, at = _state.cache.get("outputs", ({}, 0.0))
    if not force and cached and time.monotonic() - at < 3.0:
        return dict(cached)
    found: dict[str, int] = {}
    try:
        if os.name == "nt":
            _add_windows_outputs(found)
        else:
            _add_other_outputs(found)
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        log.debug("output enumeration failed: %s", error)
    _state.cache["outputs"] = (found, time.monotonic())
    return dict(found)

from dataclasses import dataclass, field
import os
from typing import Any

from pulse.config import CACHE_DIR
from pulse.util import read_json, write_json

KEYS_PATH = os.path.join(CACHE_DIR, "keys.json")
KEYS_VERSION = 2

ACTIONS = (
    ("toggle", "Play / pause", ("Space",)),
    ("next", "Next song", ("N",)),
    ("prev", "Previous song", ("P",)),
    ("back5", "Back 5 s", ("Left",)),
    ("forward5", "Forward 5 s", ("Right",)),
    ("volume_up", "Volume up", ("=", "+")),
    ("volume_down", "Volume down", ("-",)),
    ("mute", "Mute", ("M",)),
    ("slower", "Slower", ("<",)),
    ("faster", "Faster", (">",)),
    ("speed_reset", "Normal speed (1.0x)", ("\\",)),
    ("shuffle", "Shuffle / unshuffle", ("S",)),
    ("repeat", "Repeat", ("R",)),
    ("favourite", "Favourite song", ("F",)),
    ("search", "Search", ("/",)),
    ("help", "Show all keys", ("?",)),
    ("lyrics", "Lyrics", ("L",)),
    ("related", "Related", ("E",)),
    ("playlists", "Playlists", ("Q",)),
    ("dashboard", "Dashboard", ("H",)),
    ("visualizer", "Visualizer (hold: style)", ("V",)),
    ("aura", "Aura (hold: mode)", ("A",)),
    ("theme", "Next theme", ("T",)),
    ("settings", "Settings", ("O",)),
    ("mini_toggle", "Mini / normal window", ("W",)),
    ("fullscreen", "Full screen", ("F11",)),
)
WINDOW_ONLY = ("favourite", "visualizer", "aura", "theme", "lyrics", "related", "playlists", "dashboard", "settings", "mini_toggle", "fullscreen")
FIXED = (
    ("0 – 9", "Jump to 0% – 90%"),
    ("Esc", "Close popup / go back"),
    ("F5", "Reload current song"),
)
RESERVED = ("Esc", "Return", "Enter", "Tab", "F5") + tuple("0123456789")
SHIFTED = {"<": ",", ">": ".", "?": "/", "+": "="}
ARROWS = {"Left": "←", "Right": "→", "Up": "↑", "Down": "↓"}

@dataclass
class _KeyCache:
    stamp: float | None = None
    keys: dict[str, Any] = field(default_factory=dict)


_loaded = _KeyCache()


def bindings():
    # Re-read only when the file changes, so an open terminal picks up edits made in the window.
    try:
        stamp = os.path.getmtime(KEYS_PATH)
    except OSError:
        stamp = 0
    if stamp != _loaded.stamp:
        raw = read_json(KEYS_PATH, {}) if stamp else {}
        saved = raw if isinstance(raw, dict) and raw.get("_version") == KEYS_VERSION else {}
        _loaded.keys = {action: list(saved.get(action, default)) for action, _, default in ACTIONS}
        _loaded.stamp = stamp
    return _loaded.keys


def assign(action, name):
    """Gives a key to one action and takes it from any other. An empty name clears the action."""
    keys = {other: [key for key in found if key != name] for other, found in bindings().items()}
    keys[action] = [name] if name else []
    os.makedirs(CACHE_DIR, exist_ok=True)
    write_json(KEYS_PATH, {"_version": KEYS_VERSION, **keys})
    _loaded.stamp = None


def restore():
    if os.path.exists(KEYS_PATH):
        os.remove(KEYS_PATH)
    _loaded.stamp = None


def show(action):
    return "  ".join(ARROWS.get(name, name.replace("Left", "←").replace("Right", "→")) for name in bindings()[action])


def variants(name):
    # Symbols typed with Shift reach Qt under several names, depending on the keyboard.
    if len(name) == 1 and not name.isalnum():
        if name in SHIFTED:
            return [name, f"Shift+{name}", f"Shift+{SHIFTED[name]}"]
        if name not in SHIFTED.values():
            return [name, f"Shift+{name}"]
    return [name]


def terminal_key(name):
    """The same binding as the terminal reads it, or an empty string if a terminal cannot send it."""
    if name == "Space":
        return " "
    if name in ARROWS:
        return name.lower()
    if name.startswith("Shift+") and len(name) == 7:
        return name[-1].upper()
    return name.lower() if len(name) == 1 else ""


def terminal_action(key):
    for action, names in bindings().items():
        if action not in WINDOW_ONLY and key in [terminal_key(name) for name in names]:
            return action
    return ""

"""Keyboard input, help text, and width-safe clipping helpers for pulse.tui."""
import os
import sys
import unicodedata

from pulse import shortcuts


def key_of(action: str) -> str:
    return (shortcuts.show(action).split() or ["-"])[0]


FIXED_HELP = [
    "  0-9            jump to 0%-90%",
    "",
    "Lists & views",
    "  Tab  o         switch Up next / Playlists",
    "  l              lyrics  (v source · f follow · r refresh)",
    "  e              related songs  (Enter play · a add · w queue 5)",
    "  u  x           start / stop artist radio  (w saves radio)",
    "  h              listening stats  (d reset)",
    "  b              audio & app settings",
    "  ↑ ↓ PgUp PgDn Home End   choose",
    "  Enter          play, or open a playlist",
    "  Esc            go back",
    "",
    "Up next",
    "  [ ]            move song up / down",
    "  c              jump to current song",
    "  f              favourite / unfavourite current song",
    "  d  D           remove chosen / by title",
    "  a              add by name",
    "  Z              cycle sort (A-Z / Z-A / shortest / longest)",
    "  t              cycle find (longest/shortest title or song)",
    "",
    "Playlists",
    "  i  I           import link (new playlist / into queue)",
    "  w              save queue (or active radio) under a name",
    "  p n d          play / new / delete (in Playlists)",
    "",
    "  Paste any music or playlist link at any time to import it.",
    "  q              quit",
]


def help_lines() -> list[str]:
    rows = [
        f"  {shortcuts.show(action):<14} {label.lower()}"
        for action, label, _ in shortcuts.ACTIONS
        if action not in shortcuts.WINDOW_ONLY and action != "help"
    ]
    return ["Playback (change these in the window: Settings › Shortcuts)", *rows, *FIXED_HELP]


def read_keys() -> list[str]:
    if os.name == "nt":
        import msvcrt

        keys, special = [], {"H": "up", "P": "down", "K": "left", "M": "right", "I": "pgup", "Q": "pgdn", "G": "home", "O": "end"}
        while msvcrt.kbhit():
            c = msvcrt.getwch()
            if c in ("\x00", "\xe0"):
                keys.append(special.get(msvcrt.getwch(), ""))
            else:
                keys.append({"\r": "enter", "\x1b": "esc", "\x08": "back", "\x03": "quit"}.get(c, c))
        return keys
    import select

    if not select.select([sys.stdin], [], [], 0)[0]:
        return []
    data = os.read(sys.stdin.fileno(), 1024).decode("utf-8", "ignore")
    codes = {
        "\x1b[A": "up", "\x1b[B": "down", "\x1b[D": "left", "\x1b[C": "right",
        "\x1b[5~": "pgup", "\x1b[6~": "pgdn", "\x1b[H": "home", "\x1b[F": "end",
    }
    keys = []
    while data:
        code = next((c for c in codes if data.startswith(c)), None)
        if code:
            keys.append(codes[code])
            data = data[len(code):]
        else:
            keys.append({"\n": "enter", "\r": "enter", "\x1b": "esc", "\x7f": "back"}.get(data[0], data[0]))
            data = data[1:]
    return keys


def clip(text: str, width: int) -> str:
    chars, used = [], 0
    for ch in text:
        if unicodedata.category(ch) in ("Mn", "Me", "Cf", "Cc"):
            continue
        size = 2 if unicodedata.east_asian_width(ch) in "WF" else 1
        chars.append((ch, size))
        used += size
    if used <= width:
        return "".join(c for c, _ in chars)
    if width < 1:
        return ""
    while chars and used > width - 1:
        used -= chars.pop()[1]
    return "".join(c for c, _ in chars) + "…"

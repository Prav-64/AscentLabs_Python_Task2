import os
import shutil
import signal
import sys
import threading
import unicodedata

from PySide6.QtCore import QCoreApplication, QTimer

from pulse import shortcuts
from pulse.config import CACHE_DIR, CACHE_LEVELS, DEFAULT_VOLUME, EQ_PRESETS, LISTS_PATH, LYRIC_SOURCE_KEYS
from pulse.engine import Engine
from pulse.library import find_extreme
from pulse.util import fmt_time, is_playlist_link, is_profane, line_at

USE_COLOR = not os.environ.get("NO_COLOR")


def key_of(action):
    return (shortcuts.show(action).split() or ["-"])[0]


def help_lines():
    rows = [f"  {shortcuts.show(action):<14} {label.lower()}" for action, label, _ in shortcuts.ACTIONS
            if action not in shortcuts.WINDOW_ONLY and action != "help"]
    return ["Playback (change these in the window: Settings › Shortcuts)", *rows, *FIXED_HELP]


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

if os.name == "nt":
    import msvcrt

    def read_keys():
        keys, special = [], {"H": "up", "P": "down", "K": "left", "M": "right", "I": "pgup", "Q": "pgdn", "G": "home", "O": "end"}
        while msvcrt.kbhit():
            c = msvcrt.getwch()
            if c in ("\x00", "\xe0"):
                keys.append(special.get(msvcrt.getwch(), ""))
            else:
                keys.append({"\r": "enter", "\x1b": "esc", "\x08": "back", "\x03": "quit"}.get(c, c))
        return keys
else:
    import select

    def read_keys():
        if not select.select([sys.stdin], [], [], 0)[0]:
            return []
        data = os.read(sys.stdin.fileno(), 1024).decode("utf-8", "ignore")
        codes = {"\x1b[A": "up", "\x1b[B": "down", "\x1b[D": "left", "\x1b[C": "right",
                 "\x1b[5~": "pgup", "\x1b[6~": "pgdn", "\x1b[H": "home", "\x1b[F": "end"}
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


class Terminal:
    def __init__(self, engine, screen):
        self.e, self.screen = engine, screen
        self.cursor = max(0, engine.current_index)
        self.last_index = engine.current_index
        self.view = "queue"
        self.row = 0
        self.opened, self.found = "", []
        self.related: list[dict] = []
        self.lyric_lines: list[str] = []
        self.lyric_times: list[float] = []
        self.lyric_src_label = ""
        self.lyric_uid = ""
        self.sort_order = 0
        self.extreme_kind = 0
        self.prompt = None
        self.text, self.drawn, self.chord = "", "", False
        self.help, self.help_top, self.muted, self.ticks = False, 0, 0.0, 0
        self.size = None
        self._saved = (None, {})

    def saved_lists(self) -> dict:
        try:
            stamp = os.stat(LISTS_PATH).st_mtime_ns
        except OSError:
            return {}
        if stamp != self._saved[0]:
            self._saved = (stamp, self.e.lists())
        return self._saved[1]

    def current_name(self) -> str:
        if self.e.radio_artist:
            return f"{self.e.radio_artist} Radio" + ("" if self.e._radio_saved else " (unsaved)")
        return self.e.prefs.get("list_name") or ""

    def tag(self, title: str, explicit=False) -> str:
        return f"{title} [E]" if explicit or is_profane(title) else title

    def songs_of(self, name: str) -> list[tuple[str, str]]:
        if name == self.e.prefs.get("list_name") and not self.e.radio_artist:
            return [(self.tag(t.title, self.e.is_explicit(t)), t.artist) for t in self.e.playlist]
        return [(self.tag(s.get("title", ""), s.get("explicit")), s.get("artist", "")) for s in self.saved_lists().get(name, [])]

    def setting_rows(self) -> list[tuple[str, object]]:
        e = self.e
        eq_name = e.prefs.get("eq_preset", "Flat")
        vol_cap = e.pref("vol_guard")
        blk_exp = "On" if e.pref("block_explicit") else "Off"
        l_src = e.pref("lyric_src")
        l_fol = "On" if e.pref("lyric_follow") else "Off"
        disk = "On" if e.cache.disk else "Off"
        return [
            (f"EQ preset: {eq_name}", self.cycle_eq),
            (f"Volume protection (max 80%): {vol_cap}", self.toggle_vol_guard),
            (f"Block explicit songs: {blk_exp}", lambda: self.flip_pref("block_explicit")),
            (f"Cache mode: {e.cache.level}", self.cycle_cache),
            (f"Save cache to disk: {disk}", lambda: e.set_cache_option("cache_disk", not e.cache.disk)),
            (f"Auto-next: {'On' if e.auto_next else 'Off'}", lambda: e.toggle_auto("auto_next")),
            (f"Auto-queue: {'On' if e.auto_queue else 'Off'}", lambda: e.toggle_auto("auto_queue")),
            (f"Lyrics source: {l_src}", self.cycle_lyric_src),
            (f"Lyrics follow: {l_fol}", self.toggle_lyric_follow),
            ("Sign in (age-restricted songs)", e.start_sign_in),
            ("Sign out", e.stop_sign_in),
        ]

    def stats_rows(self) -> list[str]:
        s = self.e.stats.summary()
        out = [
            f"Today: {s['today']}   ·   Last 7 days: {s['week']}   ·   All time: {s['total']}",
            f"Songs played: {s['plays']}   ·   Day streak: {s['streak']}",
            "",
            "Most played:",
        ]
        out += [f"  {r['name']}  ({r['note']})" for r in s["songs"][:8]] or ["  (none yet)"]
        out += ["", "Top artists:"]
        out += [f"  {r['name']}  ({r['note']})" for r in s["artists"][:8]] or ["  (none yet)"]
        return out

    def rows(self) -> list[str]:
        if self.view == "lists":
            current = self.e.prefs.get("list_name") or ""
            return [f"{'♪ ' if n == current else '  '}{n}  ({len(self.songs_of(n))} songs)" for n in sorted(self.saved_lists())]
        if self.view == "songs":
            return [f"{title} — {artist}" for title, artist in self.songs_of(self.opened)]
        if self.view == "results":
            return [f"{self.tag(t['title'], t.get('explicit'))} — {t['artist']}" for t in self.found]
        if self.view == "related":
            return [f"{self.tag(t['title'], t.get('explicit'))} — {t['artist']}" for t in self.related]
        if self.view == "lyrics":
            return list(self.lyric_lines) if self.lyric_lines else ["Loading lyrics..."]
        if self.view == "stats":
            return self.stats_rows()
        if self.view == "settings":
            return [label for label, _ in self.setting_rows()]
        return [
            f"{'♥ ' if self.e.is_favourite(t) else '  '}{self.tag(t.title, t.explicit)} — {t.artist}"
            for t in self.e.playlist
        ]

    def ask(self, label, done):
        self.prompt, self.text = (label, done), ""

    def show(self, view):
        self.view, self.row = view, 0

    def seek(self, step):
        self.e.seek_to(self.e.elapsed() + step)

    def jump(self, tenth):
        self.e.seek_to(self.e.duration * tenth / 10)

    def speed(self, step):
        self.e.set_speed(self.e.speed + step * 0.05)
        self.e.notify(f"Speed {self.e.speed}x")

    def toggle(self):
        e = self.e
        if e.state == "stopped" and e.resume and e.playlist:
            e.play_song(max(0, e.current_index), at=e.resume)
        else:
            e.toggle_play()

    def volume(self, value):
        self.e.set_volume(round(max(0.0, min(1.0, value)), 2))
        self.e.notify(f"Volume {round(self.e.volume * 100)}%")

    def mute(self):
        if self.e.volume > 0:
            self.muted = self.e.volume
            self.volume(0)
        else:
            self.volume(self.muted or DEFAULT_VOLUME)

    def flip_pref(self, key):
        self.e.prefs[key] = not bool(self.e.prefs.get(key))
        self.e.pref_ver += 1
        self.e.save_prefs()

    def toggle_vol_guard(self):
        nxt = "Off" if self.e.pref("vol_guard") == "On" else "On"
        self.e.prefs["vol_guard"] = nxt
        self.e.set_volume(self.e.volume)
        self.e.save_prefs()
        self.e.notify(f"Volume protection: {nxt}")

    def cycle_eq(self):
        names = list(EQ_PRESETS)
        cur = self.e.prefs.get("eq_preset", "Flat")
        nxt = names[(names.index(cur) + 1) % len(names)] if cur in names else names[0]
        self.e.apply_eq_preset(nxt)

    def cycle_cache(self):
        levels = list(CACHE_LEVELS)
        cur = self.e.cache.level
        self.e.set_cache_level(levels[(levels.index(cur) + 1) % len(levels)] if cur in levels else levels[0])

    def cycle_lyric_src(self):
        cur = self.e.pref("lyric_src")
        nxt = LYRIC_SOURCE_KEYS[(LYRIC_SOURCE_KEYS.index(cur) + 1) % len(LYRIC_SOURCE_KEYS)] if cur in LYRIC_SOURCE_KEYS else "Auto"
        self.e.prefs["lyric_src"] = nxt
        self.e.save_prefs()
        self.e.notify(f"Lyrics source: {nxt}")
        if self.view == "lyrics":
            self.load_lyrics(force=True)

    def toggle_lyric_follow(self):
        cur = bool(self.e.pref("lyric_follow"))
        self.e.prefs["lyric_follow"] = not cur
        self.e.save_prefs()
        self.e.notify(f"Lyrics follow: {'On' if not cur else 'Off'}")

    def load_lyrics(self, force=False):
        song = self.e.current()
        if not song:
            self.e.notify("Nothing playing.")
            return
        source = self.e.pref("lyric_src")
        if not force and self.lyric_uid == song.uid and self.lyric_lines:
            self.show("lyrics")
            return
        self.lyric_uid = song.uid
        self.lyric_lines = [f"Loading lyrics ({source})..."]
        self.lyric_times = []
        self.lyric_src_label = ""
        self.show("lyrics")

        def worker():
            data = self.e.local_lyrics(song) if source == "Auto" else None
            if not data:
                data = self.e.fetch_lyrics(song, source)
            self.e.root.after(0, done, song, source, data)

        def done(target, src, data):
            if self.e.current() is not target:
                return
            if not data or (not data.get("lines") and not data.get("plain")):
                self.lyric_lines = [f"No lyrics found ({src}). Press v to try another source."]
                self.lyric_times = []
                self.lyric_src_label = src
                return
            synced = sorted(data.get("lines") or [], key=lambda x: x["t"])
            if synced:
                self.lyric_times = [x["t"] for x in synced]
                self.lyric_lines = [x["text"] for x in synced]
            else:
                self.lyric_times = []
                self.lyric_lines = [ln for ln in (data.get("plain") or "").splitlines()]
            self.lyric_src_label = data.get("source") or src
            self.e.notify(self.lyric_src_label)

        threading.Thread(target=worker, daemon=True).start()

    def load_related(self):
        song = self.e.current()
        if not song:
            self.e.notify("Nothing playing.")
            return
        self.related = []
        self.e.notify(f"Finding songs related to '{song.title}'...")
        self.show("related")

        def worker():
            rows = self.e.fetch_related(song)
            self.e.root.after(0, done, song, rows)

        def done(target, rows):
            if self.e.current() is not target:
                return
            self.related = rows or []
            if not self.related:
                self.e.notify("No related songs found.")
            else:
                self.e.notify("Enter plays, a adds, w queues top 5, Esc goes back")

        threading.Thread(target=worker, daemon=True).start()

    def start_radio(self, artist: str):
        wanted = artist.strip()
        if not wanted:
            song = self.e.current()
            wanted = song.artist.split(", ")[0] if song else ""
        if not wanted:
            return
        self.e.notify(f"Starting {wanted} radio...")

        def worker():
            items = self.e.artist_tracks(wanted)
            self.e.root.after(0, finish, items)

        def finish(items):
            self.e.start_artist_radio(wanted, items)
            if self.e.radio_artist:
                self.show("queue")

        threading.Thread(target=worker, daemon=True).start()

    def stop_radio(self):
        if not self.e.radio_artist:
            self.e.notify("Not in artist radio.")
            return
        if self.e._radio_saved:
            self.e.stop_artist_radio()
            return

        def confirm(answer):
            ans = answer.strip().lower()
            if ans == "save":
                self.e.save_artist_radio()
                self.e.stop_artist_radio()
            elif ans in ("yes", "y"):
                self.e.stop_artist_radio()

        self.ask("Unsaved radio — type 'yes' to discard cache or 'save' to keep: ", confirm)

    def import_link(self, link, into_queue=False, play=False):
        if not link:
            return
        if not is_playlist_link(link):
            self.e.notify("That is not a YouTube playlist link (it needs list=...)")
            return
        self.e.import_yt(link, None if into_queue else "", play)

    def search(self, query):
        if not query:
            return
        if is_playlist_link(query):
            self.import_link(query)
            return
        self.e.notify(f"Searching for '{query}'...")

        def worker():
            found = self.e.search_tracks(query, limit=9)
            self.e.root.after(0, done, found)

        def done(found):
            if not found:
                self.e.notify("Nothing found (check your connection)")
                return
            self.found = found
            self.show("results")
            self.e.notify("Enter plays, a adds to the queue, Esc goes back")

        threading.Thread(target=worker, daemon=True).start()

    def add(self, query):
        if is_playlist_link(query):
            self.import_link(query, into_queue=True)
        elif query:
            self.e.add_song(query)

    def feed(self, keys):
        text = "".join(k for k in keys if len(k) == 1).strip()
        if not self.prompt and len(text) > 12 and is_playlist_link(text):
            self.import_link(text)
            return
        for k in keys:
            self.key(k)

    def key(self, k):
        if k == "quit":
            QCoreApplication.quit()
        elif self.prompt:
            done = self.prompt[1]
            if k == "esc":
                self.prompt = None
            elif k == "enter":
                self.prompt = None
                done(self.text.strip())
            elif k == "back":
                self.text = self.text[:-1]
            elif len(k) == 1 and k.isprintable():
                self.text += k
        elif self.help:
            if k in ("up", "down", "pgup", "pgdn"):
                self.help_top += {"up": -1, "down": 1, "pgup": -10, "pgdn": 10}[k]
            else:
                self.help = False
        elif self.chord:
            self.chord = False
            if k in ("l", "q"):
                self.show("lists" if k == "l" else "queue")
        elif not self.list_key(k):
            self.player_key(k)

    def list_key(self, k) -> bool:
        e, count = self.e, len(self.rows())
        moves = {"up": -1, "down": 1, "pgup": -10, "pgdn": 10, "home": -count, "end": count}
        if k in moves:
            if self.view == "queue":
                self.cursor = max(0, min(count - 1, self.cursor + moves[k]))
            else:
                self.row = max(0, min(max(0, count - 1), self.row + moves[k]))
            return True
        if k in ("\t", "o"):
            self.show("queue" if self.view == "lists" else "lists")
            return True
        if self.view == "queue":
            return self.queue_key(k)
        if self.view == "lyrics":
            return self._lyrics_key(k)
        if self.view == "stats":
            if k in ("esc", "back", "q"):
                self.show("queue")
            elif k == "d":
                self.ask("Reset all listening stats? type yes: ", lambda a: a.lower() == "yes" and (e.stats.reset(), e.notify("Listening stats reset")))
            else:
                return False
            return True
        if self.view == "settings":
            if k in ("esc", "back", "q"):
                self.show("queue")
            elif k == "enter":
                self.setting_rows()[self.row][1]()
            else:
                return False
            return True
        if k in ("esc", "back", "q"):
            self.show("lists" if self.view == "songs" else "queue")
        elif self.view == "lists":
            names = sorted(self.saved_lists())
            name = names[self.row] if self.row < len(names) else ""
            if k == "enter" and name:
                self.opened = name
                self.show("songs")
            elif k == "p" and name:
                e.open_list(name, 0)
                self.show("queue")
            elif k == "n":
                self.ask("New playlist name: ", lambda new: new and e.playlist_op("new", new))
            elif k == "d" and name:
                self.ask(f"Delete '{name}'? type yes: ",
                         lambda answer: answer.lower() == "yes" and e.playlist_op("delete", name))
            else:
                return False
        elif self.view == "related":
            if k == "enter" and self.related:
                e.commit_track(self.related[self.row], play_now=True)
                self.show("queue")
            elif k == "a" and self.related:
                e.commit_track(self.related[self.row])
            elif k == "w" and self.related:
                added = 0
                have = {t.uid.lower() for t in e.playlist}
                for item in self.related:
                    if added >= 5:
                        break
                    cand = e.track_from(item)
                    if cand.uid.lower() not in have and not e.blocked(cand):
                        e.commit_track(item)
                        have.add(cand.uid.lower())
                        added += 1
                e.notify(f"Queued {added} related song{'s' if added != 1 else ''}")
            else:
                return False
        elif k == "enter" and count:
            if self.view == "songs":
                e.open_list(self.opened, self.row)
            else:
                e.commit_track(self.found[self.row], play_now=True)
            self.show("queue")
        elif k == "a" and self.view == "results" and count:
            e.commit_track(self.found[self.row])
        else:
            return False
        return True

    def _lyrics_key(self, k) -> bool:
        if k in ("esc", "back", "q"):
            self.show("queue")
        elif k == "v":
            self.cycle_lyric_src()
        elif k == "f":
            self.toggle_lyric_follow()
        elif k == "r":
            self.load_lyrics(force=True)
        else:
            return False
        return True

    def queue_key(self, k) -> bool:
        e, count = self.e, len(self.e.playlist)
        if k == "enter":
            e.play_song(self.cursor)
        elif k == "d" and count:
            e.remove_song("", self.cursor)
        elif k in ("[", "]"):
            step = -1 if k == "[" else 1
            if 0 <= self.cursor + step < count:
                e.move_track(self.cursor, step)
                self.cursor += step
        elif k == "c":
            self.cursor = e.current_index
        elif k == "t" and count:
            idx = find_extreme(e.playlist, self.extreme_kind)
            label = ("Longest title", "Shortest title", "Longest song", "Shortest song")[self.extreme_kind]
            self.extreme_kind = (self.extreme_kind + 1) % 4
            if idx >= 0:
                self.cursor = idx
                e.notify(f"{label}: '{e.playlist[idx].title}'")
            else:
                e.notify("Song lengths are not known yet")
        else:
            return False
        return True

    def player_key(self, k):
        e = self.e
        actions = {
            "toggle": self.toggle, "next": e.play_next, "prev": e.play_prev,
            "back5": lambda: self.seek(-5), "forward5": lambda: self.seek(5),
            "volume_up": lambda: self.volume(e.volume + 0.05), "volume_down": lambda: self.volume(e.volume - 0.05),
            "mute": self.mute, "repeat": e.cycle_repeat, "shuffle": lambda: e.reorder("shuffle"),
            "slower": lambda: self.speed(-1), "faster": lambda: self.speed(1),
            "speed_reset": lambda: e.set_speed(1.0),
            "search": lambda: self.ask("Search: ", self.search), "help": self.open_help,
        }
        simple = {
            "Z": self._cycle_sort,
            "a": lambda: self.ask("Add song: ", self.add),
            "D": lambda: self.ask("Remove which title: ", lambda q: q and e.remove_song(q)),
            "i": lambda: self.ask("Playlist link: ", self.import_link),
            "I": lambda: self.ask("Link to add to this queue: ", lambda q: self.import_link(q, into_queue=True)),
            "w": lambda: e.save_artist_radio() if e.radio_artist else self.ask("Save queue as: ", lambda name: name and e.playlist_op("save", name)),
            "f": e.toggle_favourite,
            "l": self.load_lyrics,
            "e": self.load_related,
            "u": lambda: self.ask("Artist radio (blank for current artist): ", self.start_radio),
            "x": self.stop_radio,
            "h": lambda: self.show("stats"),
            "b": lambda: self.show("settings"),
        }
        action = shortcuts.terminal_action(k)
        if action:
            actions[action]()
            return
        if k in simple:
            simple[k]()
        elif len(k) == 1 and k in "0123456789":
            self.jump(int(k))
        elif k == "g":
            self.chord = True
        elif k == "q":
            QCoreApplication.quit()

    def _cycle_sort(self):
        self.e.reorder("sort", self.sort_order)
        self.sort_order = (self.sort_order + 1) % 4

    def open_help(self):
        self.help, self.help_top = True, 0

    def next_up(self) -> str:
        e = self.e
        if not e.playlist:
            return "nothing"
        if e.repeat == "one" and e.current():
            return self.tag(e.current().title, e.current().explicit)
        if e.current_index >= len(e.playlist) - 1 and e.repeat == "off":
            return "a similar song" if e.auto_queue else "end of queue"
        for n in range(1, len(e.playlist) + 1):
            song = e.playlist[(e.current_index + n) % len(e.playlist)]
            if not e.blocked(song):
                return self.tag(song.title, song.explicit)
        return "nothing"

    def progress(self, width) -> str:
        e, song = self.e, self.e.current()
        pos = e.elapsed() if e.state != "stopped" else e.resume
        dur = e.duration or (song.duration if song else 0)
        left, right = fmt_time(pos), fmt_time(dur)
        bar = width - len(left) - len(right) - 2
        if bar < 4:
            return f"{left}/{right}"
        at = int(max(0.0, min(1.0, pos / dur)) * (bar - 1)) if dur else 0
        return f"{left} {'━' * at}●{'─' * (bar - at - 1)} {right}"

    def footer(self, width, height) -> list[str]:
        out = []
        if self.prompt:
            label = self.prompt[0]
            room = max(1, width - len(label) - 1)
            out.append(clip(label, max(0, width - 2)) + self.text[-room:] + "_")
        elif height >= 7:
            out.append(self.e.status)
        if height >= 10:
            hint = ""
            for part in (f"{key_of('help')} help", f"{key_of('toggle')} play", "l lyrics", "e related",
                         "f fav", "Tab playlists", f"{key_of('search')} search", "b settings", "q quit"):
                longer = f"{hint} · {part}" if hint else part
                if len(longer) > width:
                    break
                hint = longer
            out.append(hint)
        return out

    def lines(self, width, height) -> list[tuple[str, bool]]:
        e, song = self.e, self.e.current()
        if e.current_index != self.last_index:
            self.cursor = self.last_index = e.current_index
        self.cursor = max(0, min(len(e.playlist) - 1, self.cursor))
        if self.help:
            body = help_lines() + ["", "↑ ↓ scroll, any other key returns."]
            self.help_top = max(0, min(len(body) - height, self.help_top))
            return [(line, False) for line in body[self.help_top:self.help_top + height]]
        icon = {"playing": "▶", "paused": "‖", "loading": "…", "stopped": "■"}.get(e.state, " ")
        top = []
        if height >= 12:
            shuf = " · shuffled" if e.shuffled else ""
            top.append(f"PULSE PLAYER  ·  {self.current_name() or 'My queue'}  ·  {len(e.playlist)} songs{shuf}")
        if height >= 16:
            top.append("")
        top.append(f"{icon} {self.tag(song.title, song.explicit) if song else 'Nothing selected'}")
        if height >= 9:
            top.append(f"  {e.artist_text(song) if song else ''}")
        top.append(self.progress(width))
        if height >= 14:
            top.append(f"vol {round(e.volume * 100)}% · repeat {e.repeat} · {e.speed}x · auto-next "
                       f"{'on' if e.auto_next else 'off'} · auto-queue {'on' if e.auto_queue else 'off'}")
        if height >= 8:
            top.append(f"Next up: {self.next_up()}")
        if height >= 12:
            top.append("")
        rows = self.rows()
        playing = -1
        if self.view == "queue":
            cursor, playing = self.cursor, e.current_index
        elif self.view == "lyrics" and self.lyric_times and e.pref("lyric_follow"):
            cursor = max(0, line_at(self.lyric_times, e.elapsed() + 0.12))
            playing = cursor
        else:
            self.row = cursor = max(0, min(len(rows) - 1, self.row))
            if self.view == "songs" and self.opened == e.prefs.get("list_name") and not e.radio_artist:
                playing = e.current_index
        if height >= 6:
            headers = {
                "queue": "[Up next]  Playlists",
                "lists": "Up next  [Playlists]   Enter open · p play · n new · d delete",
                "songs": f"Playlists › {self.opened}   Enter play · Esc back",
                "results": "Search results   Enter play · a add · Esc back",
                "related": "Related songs   Enter play · a add · w queue 5 · Esc back",
                "lyrics": f"Lyrics ({self.lyric_src_label or e.prefs.get('lyric_src', 'Auto')})   v source · f follow · r refresh · Esc back",
                "stats": "Listening stats   d reset · Esc back",
                "settings": "Audio & settings   Enter change · Esc back",
            }
            top.append(headers[self.view])
        bottom = self.footer(width, height)
        out = [(line, False) for line in top[:max(0, height - len(bottom))]]
        room = max(0, height - len(out) - len(bottom))
        if not rows and room:
            empty = ("No saved playlists: i imports a link, w saves this queue." if self.view == "lists"
                     else "Empty: / searches, i imports a playlist link.")
            out.append((empty, False))
            room -= 1
        first = max(0, min(cursor - room // 2, len(rows) - room))
        shown = rows[first:first + room]
        for i, text in enumerate(shown, first):
            if self.view in ("lists", "lyrics", "stats", "settings"):
                number = ""
            else:
                number = f"{'♪' if i == playing else ' '} {i + 1:>3}. "
            mark = i == cursor and self.view != "stats" and not (self.view == "lyrics" and not self.lyric_times)
            out.append((f"{'>' if mark else ' '} {number}{text}", mark))
        out += [("", False)] * (height - len(out) - len(bottom))
        return out + [(line, False) for line in bottom]

    def draw(self):
        size = shutil.get_terminal_size((90, 30))
        width, height = max(1, size.columns - 1), max(1, size.lines)
        rows = []
        for idx, (text, mark) in enumerate(self.lines(width, height)[:height]):
            clipped = clip(text, width)
            if mark:
                rows.append("\x1b[7;1m" + clipped + "\x1b[0m\x1b[K")
            elif USE_COLOR and idx == 0 and clipped.startswith("PULSE PLAYER"):
                rows.append("\x1b[1;35m" + clipped + "\x1b[0m\x1b[K")
            elif USE_COLOR and clipped.startswith(("▶", "‖", "…")):
                rows.append("\x1b[1;36m" + clipped + "\x1b[0m\x1b[K")
            elif USE_COLOR and idx == height - 1:
                rows.append("\x1b[2m" + clipped + "\x1b[0m\x1b[K")
            else:
                rows.append(clipped + "\x1b[0m\x1b[K")
        frame = "\x1b[H" + "\n".join(rows) + "\x1b[J"
        if size != self.size:
            self.size, self.drawn = size, ""
            self.screen.write("\x1b[2J")
        if frame != self.drawn:
            self.drawn = frame
            self.screen.write(frame)
            self.screen.flush()

    def tick(self):
        keys = read_keys()
        if keys:
            self.feed(keys)
            self.draw()
        self.ticks += 1
        if self.e.state != "stopped":
            self.e.resume = 0.0
            if self.ticks % 170 == 0:
                self.e.save_prefs()


def run(links=(), list_name: str = "", play: bool = False):
    app = QCoreApplication.instance() or QCoreApplication(sys.argv[:1])
    screen, errors = sys.stdout, sys.stderr
    if hasattr(screen, "reconfigure"):
        screen.reconfigure(encoding="utf-8", errors="replace")
    saved = None
    termios_mod = None
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32")
        handle = kernel.GetStdHandle(-11)
        mode = wintypes.DWORD()
        if handle and kernel.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel.SetConsoleMode(handle, mode.value | 0x0004)
    else:
        import termios as termios_mod
        import tty
        saved = termios_mod.tcgetattr(sys.stdin)
        tty.setcbreak(sys.stdin)
    os.makedirs(CACHE_DIR, exist_ok=True)
    log = open(os.path.join(CACHE_DIR, "cli.log"), "w", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = log
    screen.write("\x1b[?1049h\x1b[?25l")
    engine = None
    try:
        engine = Engine()
        ui = Terminal(engine, screen)
        if list_name:
            engine.open_list(list_name, 0 if play and not links else -1)
        for number, link in enumerate(links):
            ui.import_link(link, play=play and number == 0)
        if play and not links and not list_name:
            ui.toggle()
        for name in ("SIGINT", "SIGTERM", "SIGHUP"):
            if hasattr(signal, name):
                signal.signal(getattr(signal, name), lambda *_: app.quit())
        timers = []
        for interval, job in ((30, ui.tick), (200, ui.draw)):
            timer = QTimer()
            timer.timeout.connect(job)
            timer.start(interval)
            timers.append(timer)
        ui.draw()
        app.exec()
    finally:
        screen.write("\x1b[?25h\x1b[?1049l")
        screen.flush()
        if engine:
            engine.shutdown()
        sys.stdout, sys.stderr = screen, errors
        log.close()
        if saved and termios_mod is not None:
            termios_mod.tcsetattr(sys.stdin, termios_mod.TCSADRAIN, saved)
    print("Playlist saved. Bye!")

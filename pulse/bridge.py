import ctypes
import logging
import os
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes
from dataclasses import asdict
from typing import Any, ClassVar

from PySide6.QtCore import Property, QAbstractListModel, QElapsedTimer, QModelIndex, QObject, QPointF, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QCursor, QFontDatabase, QGuiApplication, QKeySequence
from PySide6.QtQml import QQmlPropertyMap

from pulse import asr_align, shortcuts, swfx, sysinfo, vault
from pulse.audio import Stretch
from pulse.config import (
    APP_NAME, CACHE_LEVELS, CACHE_OPTIONS, COSTS, DEFAULT_FONT, DEFAULT_VOLUME, EQ_PRESETS, FONT_SCALES,
    FONTS, GENERIC_ARTISTS, MONO_FONT, PAGES, PREF_DEFAULTS, RATE,
    THEMES, UI_OPTIONS,
)
from pulse.covers import backdrop_file, rounded_file
from pulse.devices import outputs
from pulse.library import FAVOURITES, clean_tracks, find_extreme, fold, matches, score_match
from pulse.links import is_link, normalize_link
from pulse.lyrics_ctrl import LyricsController
from pulse.signin import signed_in
from pulse.util import (
    artist_parts, blend, build_theme, cover_palette, eq_freqs, fallback_seed,
    fmt_freq, fmt_time, hd_art, hex_rgba, is_profane,
    only_links, resample_curve, theme_palette, track_hash,
)

SKIP = object()

log = logging.getLogger(__name__)


class TrackModel(QAbstractListModel):
    KEYS = ("title", "artist", "dur", "art", "explicit", "cached")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[dict] = []

    def rowCount(self, parent=None):
        return 0 if parent and parent.isValid() else len(self.rows)

    def roleNames(self):
        return {Qt.ItemDataRole.UserRole + i: key.encode() for i, key in enumerate(self.KEYS)}

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        key = role - Qt.ItemDataRole.UserRole
        return self.rows[index.row()][self.KEYS[key]] if index.isValid() and 0 <= key < len(self.KEYS) else None

    def set_row(self, i, row):
        self.rows[i] = row
        self.dataChanged.emit(self.index(i), self.index(i))

    def update(self, rows: list[dict]):
        old, new = len(self.rows), len(rows)
        if new < old:
            self.beginRemoveRows(QModelIndex(), new, old - 1)
            del self.rows[new:]
            self.endRemoveRows()
        for i, row in enumerate(rows[:len(self.rows)]):
            if row != self.rows[i]:
                self.rows[i] = row
                self.dataChanged.emit(self.index(i), self.index(i))
        if new > old:
            self.beginInsertRows(QModelIndex(), old, new - 1)
            self.rows.extend(rows[old:])
            self.endInsertRows()

class Core(QObject):
    listsChanged = Signal()
    changed, themeChanged, resultsChanged, linesChanged, relatedChanged, eqChanged, keysChanged = (Signal() for _ in range(7))
    ticked = Signal()
    defaults = Property("QVariantMap", lambda s: PREF_DEFAULTS, constant=True)
    costs = Property("QVariantMap", lambda s: COSTS, constant=True)
    options = Property("QVariantMap", lambda s: UI_OPTIONS, constant=True)
    refreshHz = Property(int, lambda s: max(30, round((QGuiApplication.primaryScreen().refreshRate() if QGuiApplication.primaryScreen() else 60.0) or 60.0)), constant=True)
    monoFont = Property(str, lambda s: QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family() or MONO_FONT, constant=True)
    eqPresets = Property("QVariantList", lambda s: list(EQ_PRESETS), constant=True)
    cacheFolder = Property(str, lambda s: s.e.cache.folder, constant=True)
    wipe = False

    rowTouched = Signal(str)

    frame = Signal(float)
    clockChanged = Signal()
    keyUp = Signal()

    _clock_fps: int = 0

    def _get_clock(self) -> int:
        return self._clock_fps

    def _set_clock(self, fps: int):
        if fps == self._clock_fps:
            return
        self._clock_fps = fps
        if fps:
            self._elapsed.restart()
            self._clock.start(round(1000 / fps))
        else:
            self._clock.stop()
        self.clockChanged.emit()

    def _on_clock(self):
        self.frame.emit(min(self._elapsed.restart() / 1000, 0.1))

    clock = Property(int, _get_clock, _set_clock, notify=clockChanged)

    def __init__(self, e):
        super().__init__()
        swfx.register()
        self._where: dict[str, set[int]] = {}
        self._look = QQmlPropertyMap(self)
        self.e, self._st, self._results, self._related = e, {}, [], []
        self._pb = {}
        self._theme: dict[str, Any] = {}
        self._view_at, self._view = 0.0, True
        self._hue_key, self._hues, self._hue_seen = None, None, {}
        self._creator: list[dict] = []
        self._wanted = self._precached = ""
        # Typed searches get their own workers so slow artist downloads never hold them up.
        self._pool = ThreadPoolExecutor(2)
        self._search_pool = ThreadPoolExecutor(3)
        self._found: dict = {}
        self._artists: dict = {}
        self._waiting: dict = {}
        self.model = TrackModel(self)
        e.eq_changed = self._show_eq
        self.rowTouched.connect(self._touch_row)
        e.cache.on_change = self.rowTouched.emit
        self.was = DEFAULT_VOLUME
        self.restart = False
        self._eq = list(Stretch.eq)
        self._eq_labels = [fmt_freq(f) for f in eq_freqs(len(self._eq))]
        self._last_seed = None
        self._rel_cache, self._rel_pending = {}, None
        self._fft_key, self._fft_bins = None, None
        self._user32 = None
        self._win = None
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(150)
        self._search_timer.timeout.connect(self._run_search)
        self._pending_query = ""
        self.theme_key = self.query = None
        self.row_ver = None
        self._cached_count = 0
        self._levels_key, self._levels = None, []
        self._lights = None
        self._lyrics = LyricsController(
            e,
            on_change=lambda kind: self.changed.emit() if kind == "state" else self.linesChanged.emit(),
            on_refresh=self.refresh,
            on_warm=self._warm_up,
        )
        self._clock_fps, self._clock, self._elapsed = 0, QTimer(self), QElapsedTimer()
        self._clock.setTimerType(Qt.TimerType.PreciseTimer)
        self._clock.timeout.connect(self._on_clock)
        self._eq_timer = QTimer(self)
        self._eq_timer.setSingleShot(True)
        self._eq_timer.setInterval(70)
        self._eq_timer.timeout.connect(self._apply_eq_audio)
        self._slide_timer, self._save_timer, self._line_timer = QTimer(self), QTimer(self), QTimer(self)
        for timer, wait, work in ((self._slide_timer, 33, self.refresh), (self._save_timer, 500, e.save_prefs), (self._line_timer, 0, self.refresh)):
            timer.setSingleShot(True)
            timer.setInterval(wait)
            timer.timeout.connect(work)
        self.timer = QTimer(self)
        self.timer.setInterval(150)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    st = Property("QVariantMap", lambda s: s._st, notify=changed)
    pb = Property("QVariantMap", lambda s: s._pb, notify=ticked)
    tracks = Property(QObject, lambda s: s.model, constant=True)
    theme = Property(QObject, lambda s: s._look, constant=True)
    results = Property("QVariantList", lambda s: s._results, notify=resultsChanged)
    lines = Property("QVariantList", lambda s: s._lyrics.lines, notify=linesChanged)
    related = Property("QVariantList", lambda s: s._related, notify=relatedChanged)
    eq = Property("QVariantList", lambda s: s._eq, notify=eqChanged)
    eqLabels = Property("QVariantList", lambda s: s._eq_labels, notify=eqChanged)

    keymap = Property("QVariantMap", lambda s: {action: [v for name in names for v in shortcuts.variants(name)]
                                                for action, names in shortcuts.bindings().items()}, notify=keysChanged)
    keyRows = Property("QVariantList", lambda s: [{"id": action, "label": label, "keys": shortcuts.show(action)}
                                                  for action, label, _ in shortcuts.ACTIONS], notify=keysChanged)
    keyHelp = Property("QVariantList", lambda s: [[shortcuts.show(action), label] for action, label, _ in shortcuts.ACTIONS]
                       + [list(row) for row in shortcuts.FIXED], notify=keysChanged)

    @Slot(str, int, int)
    def setKey(self, action, key, modifiers):
        name = QKeySequence(key).toString() if key else ""
        shift = modifiers & Qt.KeyboardModifier.ShiftModifier.value
        # Shift is part of the name for letters and arrows, but already included in symbols.
        if shift and (len(name) > 1 or name.isalpha()):
            name = f"Shift+{name}"
        if name.removeprefix("Shift+") in shortcuts.RESERVED:
            self.e.notify(f"'{name}' is reserved")
        else:
            shortcuts.assign(action, name)
            self.keysChanged.emit()
        self.refresh()

    @Slot("QVariant")
    def restore(self, keys):
        e = self.e
        for key in keys.toVariant() if hasattr(keys, "toVariant") else keys:
            value = PREF_DEFAULTS[key]
            if key in ("precache_on", "cache_disk") or key in CACHE_OPTIONS:
                e.set_cache_option(key, value)
            elif key == "output":
                self.setOutput(value)
            else:
                e.prefs[key] = value
        e.set_volume(e.volume)
        e.pref_ver += 1
        e.save_prefs()
        self.refresh()

    @Slot(int)
    def restorePage(self, page):
        if page == 5:
            self.restoreAll()
            return
        if page == 6:
            self.resetKeys()
            return
        if 0 <= page < len(PAGES):
            self.restore(PAGES[page])
        if page == 3:
            self.setEq(EQ_PRESETS["Flat"])
            self.setSpeed(1.0)
        elif page == 4:
            self.e.set_cache_level("Data Saver")
        self.refresh()

    @Slot()
    def restoreAll(self):
        for page in range(len(PAGES)):
            self.restorePage(page)
        self.resetKeys()

    @Slot()
    def factoryReset(self):
        self.e.stop_sign_in()
        self.wipe = self.restart = True
        QGuiApplication.quit()

    @Slot()
    def resetStats(self):
        self.e.stats.reset()
        self.e.notify("Listening stats reset")
        self.refresh()

    @Slot()
    def resetKeys(self):
        shortcuts.restore()
        self.keysChanged.emit()
        self.e.notify("Default shortcuts restored")
        self.refresh()

    def art(self, title, thumb):
        if self.e.cache.has_cover_file(title, thumb):
            return QUrl.fromLocalFile(self.e.cache.cover_path(title, thumb)).toString()
        return hd_art(thumb)

    def theme_colour(self, key: str) -> str:
        return self._theme[key]

    def current_theme(self) -> dict:
        return self._theme

    def _apply_eq_audio(self):
        if self.e.state != "stopped":
            self.e.player.reload_dsp()

    def _palette(self, track, seed):
        cover = self.e.cache.covers.get(self.e.cache.cover_key(track.uid, track.thumb)) if track else None
        mode = self.e.pref("theme_mode")
        vivid = float(self.e.pref("vividness"))
        pick = str(self.e.pref("color") or "")
        key = (track.uid if track else "", len(cover or b""), seed, mode, round(vivid, 2), pick)
        if key != self._hue_key:
            if key not in self._hue_seen:
                if len(self._hue_seen) >= 256:
                    self._hue_seen.clear()
                self._hue_seen[key] = theme_palette(cover_palette(cover, seed), mode, vivid, pick)
            self._hue_key, self._hues = key, self._hue_seen[key]
        return self._hues

    def _in_view(self):
        if self._win is None or self._win.title() != APP_NAME:
            self._win = next((w for w in QGuiApplication.topLevelWindows() if w.title() == APP_NAME), None)
        window = self._win
        if os.name != "nt" or not window:
            return True
        if window.visibility() in (window.Visibility.Minimized, window.Visibility.Hidden):
            return False
        if self._user32 is None:
            u = ctypes.WinDLL("user32")
            u.WindowFromPoint.argtypes, u.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
            u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
            u.GetForegroundWindow.restype = wintypes.HWND
            self._user32 = u
        user32 = self._user32
        hwnd, rect = int(window.winId()), wintypes.RECT()
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(wintypes.HWND(user32.GetForegroundWindow()), name, 64)
        if not user32.IsIconic(hwnd) and name.value in ("XamlExplorerHostIslandWindow", "MultitaskingViewFrame", "TaskListThumbnailWnd"):
            return True
        if user32.IsIconic(hwnd) or not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return False
        wide, tall = rect.right - rect.left - 25, rect.bottom - rect.top - 25
        for col in range(5):
            for row in range(5):
                point = wintypes.POINT(rect.left + 12 + wide * col // 4, rect.top + 12 + tall * row // 4)
                top = user32.WindowFromPoint(point)
                if top and user32.GetAncestor(top, 2) == hwnd:
                    return True
        return False

    def _row(self, i, x):
        saved = self.e.cache.find(x.uid, x.video_id)
        for key in {track_hash(x.uid), saved or "", self.e.cache.cover_key(x.uid, x.thumb)} - {""}:
            self._where.setdefault(key, set()).add(i)
        return {"title": x.title, "artist": x.artist, "explicit": x.explicit or is_profane(x.title),
                "dur": fmt_time(x.duration) if x.duration else "",
                "art": self.art(x.uid, x.thumb), "cached": saved is not None}

    @Slot(str)
    def _touch_row(self, key):
        # a changed list is about to be rebuilt in full, so its old positions are not used
        if self.e.list_ver != self.row_ver:
            return
        for i in tuple(self._where.get(key, ())):
            row, old = self._row(i, self.e.playlist[i]), self.model.rows[i]
            if row != old:
                self._cached_count += row["cached"] - old["cached"]
                self.model.set_row(i, row)

    def refresh(self):
        t = self.e.current()
        self._sync_rows()
        title = t.title if t else APP_NAME
        seed, pick = self._seed(t, title)
        self._sync_theme(seed, pick)
        seen, pace = self._pace()
        live, pos, dur, pb, advancing = self._progress(t)
        self._lyrics.follow(pos, live, seen and advancing, pace, self._line_timer)
        if t and live:
            self.precache_creator(t.artist)
        self._publish(self._state(t, title, seed, live, dur, advancing, seen), pb, seen)
        if t and t.uid != self._lyrics.key:
            force = self._lyrics.force_auto
            self._lyrics.force_auto = False
            self._lyrics.load(t, force=force)

    def _sync_rows(self):
        e = self.e
        if e.list_ver != self.row_ver:
            self.row_ver = e.list_ver
            self.listsChanged.emit()
            names = Counter(x.title.lower() for x in e.playlist)
            adopts = [(x.title, x.uid, x.artist) for x in e.playlist if names[x.title.lower()] == 1]
            if adopts:
                e.io_pool.submit(lambda items: [e.cache.adopt(*item) for item in items], adopts)
            self._where = {}
            rows, old = [], self.model.rows
            for i, x in enumerate(e.playlist):
                row = self._row(i, x)
                rows.append(old[i] if i < len(old) and old[i] == row else row)
            self._cached_count = sum(r["cached"] for r in rows)
            self.model.update(rows)

    def _seed(self, t, title):
        """The colour the theme grows from, and the accent the user picked, if any."""
        e, prefs = self.e, self.e.prefs
        pick = prefs.get("color", "")
        if pick:
            seed = hex_rgba(pick)[:3]
        elif t:
            seed = e.cache.seeds.get(track_hash(t.uid))
            if seed is None:
                e.fetch_cover(t.uid, t.thumb)
                seed = self._last_seed or fallback_seed(title)
            else:
                self._last_seed = seed
            raw = e.cache.covers.get(e.cache.cover_key(t.uid, t.thumb))
            if raw:
                seed = hex_rgba(self._palette(t, seed)[0])[:3]
        else:
            seed = fallback_seed(title)
        return seed, pick

    def _sync_theme(self, seed, pick):
        e, prefs = self.e, self.e.prefs
        theme_sig = (seed, e.pref_ver)
        if theme_sig != self.theme_key:
            self.theme_key = theme_sig
            look = {k: prefs.get(k, v) for k, v in PREF_DEFAULTS.items()}
            mode = look["theme_mode"] if look["theme_mode"] in THEMES else "Dynamic"
            self._theme = build_theme(seed, look["vividness"], mode)
            if pick and mode != "Mono":
                r, g, b = seed
                self._theme.update(accent=pick, accent_hi=blend(pick, "#ffffff", 0.2), tonal=blend(self._theme["bg"], pick, 0.3),
                                   on_accent="#101010" if r * 0.3 + g * 0.6 + b * 0.1 > 120 else "#ffffff")
            self._theme.update(look, font=look["font_family"], k=dict(FONT_SCALES).get(look["font_scale"], dict(FONT_SCALES)[PREF_DEFAULTS["font_scale"]]))
            for key, value in self._theme.items():
                self._look.insert(key, value)
            self.themeChanged.emit()

    @Slot()
    def wake(self):
        """The window was just brought back, so look again now instead of at the next poll."""
        self._view_at = 0.0
        self.refresh()

    def _pace(self):
        e = self.e
        now = time.monotonic()
        if now - self._view_at >= 0.4:
            self._view_at, self._view = now, self._in_view()
        seen = self._view
        pace = 200 if seen and e.state in ("playing", "loading") else 500 if seen else 1000
        if self.timer.interval() != pace:
            self.timer.setInterval(pace)
        return seen, pace

    def _progress(self, t):
        e = self.e
        live, dec = e.state != "stopped", e.decoder
        if live:
            e.resume = 0.0
            e.ticks += 1
            if e.ticks % 33 == 0:
                e.save_prefs()
        pos = e.elapsed() if live else e.resume
        dur = e.duration or (t.duration if t else 0)
        buf = 0.0 if not (live and dec and dur) else 1.0 if dec.done else min(1.0, dec.seconds() / dur)
        advancing = live and e.state == "playing" and not e.player.paused and e.player.started and not e.player.waiting and not e.player.buffering()
        pb = {"pos": pos, "at": fmt_time(pos), "buf": buf, "left": round((1 - buf) * 100)}
        return live, pos, dur, pb, advancing

    def _state(self, t, title, seed, live, dur, advancing, seen) -> dict:
        e, prefs = self.e, self.e.prefs
        n_pl = len(e.playlist)
        next_t = e.playlist[(e.current_index + 1) % n_pl] if n_pl > 1 and e.current_index >= 0 else None
        prev_t = e.playlist[(e.current_index - 1) % n_pl] if n_pl > 1 and e.current_index >= 0 else None
        return {
            "buffering": live and (e.state == "loading" or e.player.buffering()),
            "advancing": advancing, "gen": e.player.gen,
            "index": e.current_index, "title": title,
            "artist": e.artist_text(t) if t else "",
            "explicit": bool(t and (t.explicit or is_profane(t.title))),
            "uid": t.uid if t else "",
            "fav": e.is_favourite(t),
            "art": self.art(t.uid, t.thumb) if t else "",
            "nextArt": self.art(next_t.uid, next_t.thumb) if next_t else "",
            "prevArt": self.art(prev_t.uid, prev_t.thumb) if prev_t else "",
            "playing": e.state in ("playing", "loading"),
            "live": live, "dur": dur,
            "end": fmt_time(dur),
            "line": self._lyrics.last_line,
            "palette": self._palette(t, seed),
            "needSignin": e.signin_needed, "signedIn": signed_in(), "signinBusy": e.signin_busy,
            "signinProblem": vault.problem() or ("YouTube refused this account for an age-restricted song." if e.signin_rejected else ""),
            "status": e.status, "volume": e.volume, "speedVal": e.speed,
            "speed": f"{e.speed}x", "repeat": e.repeat, "shuffled": bool(e.shuffled), "radioArtist": e.radio_artist, "radioSaved": bool(e._radio_saved),
            "next": bool(e.auto_next), "queue": bool(e.auto_queue),
            "cache": e.cache.level, "onexit": bool(e.pref("clear_on_exit")),
            "precacheOn": bool(e.pref("precache_on")), "cacheDisk": e.cache.disk, "cacheAhead": e.pref("cache_ahead"),
            "cacheRam": e.pref("cache_ram_mb"), "cacheDiskMb": e.pref("cache_disk_mb"),
            **self._lyrics.state_fields(t, prefs),
            "count": f"{len(self.model.rows)} tracks • {self._cached_count} cached",
            "seen": seen,
        }

    def _publish(self, state, pb, seen):
        fresh = state != self._st and (seen or any(state[k] != self._st.get(k) for k in ("seen", "uid", "advancing")))
        moved = fresh or (seen and pb != self._pb)
        if moved:
            self._pb = pb
        if fresh:
            self._st = state
            self.changed.emit()
        if moved:
            self.ticked.emit()
        self._lyrics.maybe_realign()

    @Slot()
    def syncLyrics(self):
        t = self.e.current()
        if not t or not self.e.pref("lyric_follow") or self._lyrics.instrumental:
            return
        cur_on = self._lyrics.ai_enabled_for(t)
        if cur_on:
            self._lyrics.ai_uid = ""
            self.e.prefs["lyric_guess"] = False
            self.e.pref_ver += 1
            self._lyrics.reset_key()
            self.e.notify("AI lyric sync turned off for this song")
        else:
            self._lyrics.ai_uid = t.uid
            self._lyrics.asr_uid = ""
            self._lyrics.asr_done_uid = ""
            if asr_align.available():
                self.e.notify("AI lyric sync started for this song")
            else:
                self.e.notify("AI timing estimate on (install faster-whisper for full sync)")
        self.refresh()

    def later(self, work, done):
        threading.Thread(target=lambda: self.e.root.after(0, done, work()), daemon=True).start()

    @staticmethod
    def _related_keys(track):
        mem_key = (track.video_id, track.title, artist_parts(track.artist))
        disk_key = f"{track.video_id}|{track.artist}|{track.title}" if track.video_id else f"{track.artist}|{track.title}"
        return mem_key, disk_key

    def _put_rel_cache(self, key, rows):
        self._rel_cache[key] = rows
        while len(self._rel_cache) > 20:
            self._rel_cache.pop(next(iter(self._rel_cache)))

    def _warm_up(self, t, source):
        """Caches lyrics and related lists for this song and the next few, before they are asked for."""
        e = self.e
        if not e.pref("precache_on") or t is not e.current():
            return
        at, songs = e.current_index, e.playlist
        ahead = min(int(e.pref("cache_ahead")), len(songs) - 1) if at >= 0 else 0
        upcoming = [songs[(at + n) % len(songs)] for n in range(1, ahead + 1)]

        def related(song):
            mem_key, disk_key = self._related_keys(song)
            rows = e.cache.get_related(disk_key, 30 * 86400)
            if not rows:
                rows = e.fetch_related(song)
                if rows:
                    e.cache.put_related(disk_key, rows)
            if rows:
                e.root.after(0, self._put_rel_cache, mem_key, rows)

        def each(job, songs):
            for song in songs:
                if self._lyrics.req != req or e.stop_event.is_set():
                    return
                try:
                    job(song)
                except Exception:
                    log.debug("precache failed", exc_info=True)

        req = self._lyrics.req
        # Warm current song's Related list + upcoming covers/lyrics/related so switching feels instant.
        if not e.stop_event.is_set():
            e.fetch_cover(t.uid, t.thumb)
            for song in upcoming:
                e.fetch_cover(song.uid, song.thumb)
            e.related_pool.submit(related, t)
            e.related_pool.submit(each, related, upcoming)
            e.lyrics_pool.submit(each, lambda song: self._lyrics.fetch_for(song, source), upcoming)

    def put(self, name, value):
        if name in ("results", "related", "creator"):
            value = [{**x, "dur": fmt_time(x["duration"]) if x.get("duration") else "",
                      "explicit": bool(x.get("explicit")) or is_profane(x["title"])} for x in value]
        setattr(self, "_" + name, value)
        getattr(self, name + "Changed").emit()

    creatorChanged = Signal()
    creator = Property("QVariantList", lambda self: self._creator, notify=creatorChanged)

    def creator_songs(self, name, done):
        key = name.strip().lower()
        if key in self._artists:
            self._artists[key] = self._artists.pop(key)
            return done(self._artists[key])
        waiting = self._waiting.setdefault(key, [])
        waiting.append(done)
        if len(waiting) > 1:
            return

        def finish(found):
            if found:
                self._artists[key] = found
                while len(self._artists) > 8:
                    del self._artists[next(iter(self._artists))]
            for callback in self._waiting.pop(key, []):
                callback(found)

        def work():
            found = []
            try:
                found = self.e.artist_tracks(name)
            finally:
                self.e.root.after(0, finish, found)

        self._pool.submit(work)

    def precache_creator(self, artists):
        name = artists.split(", ")[0]
        if name != self._precached and name not in ("", *GENERIC_ARTISTS):
            self._precached = name
            self.creator_songs(name, lambda found: None)

    def fetch(self, query, limit, done, still_wanted=lambda: True):
        key = (query.strip().lower(), limit)
        if key in self._found:
            return done(self._found[key])

        def work():
            if not still_wanted():
                return
            found = self.e.search_tracks(query, limit)
            if found:
                self._found[key] = found
                while len(self._found) > 50:
                    self._found.pop(next(iter(self._found)), None)
            self.e.root.after(0, done, found)

        self._search_pool.submit(work)

    @Slot(result="QVariantList")
    def outputs(self):
        return ["System default", *outputs()]

    @Slot(result="QVariantList")
    def fonts(self):
        installed = set(QFontDatabase.families())
        picked = [name for name in FONTS if name in installed]
        if len(picked) < 5:
            sys_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont).family()
            rest = [f for f in sorted(installed) if f not in picked and f != sys_font and not f.startswith(".")]
            picked = ([sys_font] if sys_font else []) + picked + rest[:30]
        return picked

    @Slot(str)
    def setOutput(self, name):
        name = "" if name == "System default" else name
        self.e.refresh_audio(name)
        self.setPref("output", name)

    @Slot()
    def resetAll(self):
        self.e.refresh_audio()
        self.e.repair_current()
        self._lyrics.reset_key()
        self._st, self._pb = {}, {}
        self._found.clear()
        self._artists.clear()
        self._rel_cache.clear()

    @Slot(str)
    def openCreator(self, name):
        self._wanted = name
        self.put("creator", [])

        def done(found):
            if name == self._wanted:
                self.put("creator", found)

        self.creator_songs(name, done)

    @Slot(str)
    def startArtistRadio(self, name):
        wanted = name.strip()
        if not wanted:
            return
        self.e.notify(f"Starting {wanted} radio…")
        self.creator_songs(wanted, lambda found: (self.e.start_artist_radio(wanted, found), self.refresh()))

    @Slot()
    def saveArtistRadio(self):
        self.e.save_artist_radio()
        self._lists_done()

    @Slot()
    def stopArtistRadio(self):
        self.e.stop_artist_radio()
        self.refresh()

    @Slot(str)
    def search(self, query):
        self.query = query
        if len(query) < 2 or is_link(query):
            self._search_timer.stop()
            self.put("results", [])
            return
        local = [dict(self.tracks.rows[i], at=i, q=query) for i in matches(query, self.tracks.rows)]
        if local:
            self.put("results", local)
        self._pending_query = query
        self._search_timer.start()

    def _run_search(self):
        query = self._pending_query
        if query != self.query or len(query) < 2:
            return
        local = [dict(self.tracks.rows[i], at=i, q=query) for i in matches(query, self.tracks.rows)]

        def done(found):
            if query != self.query:
                return
            seen = {(fold(row["title"]), fold(row["artist"])) for row in local}
            q = fold(query).strip()
            words = q.split()
            online = []
            for idx, item in enumerate(found):
                key = (fold(item.get("title", "")), fold(item.get("artist", "")))
                if key in seen:
                    continue
                seen.add(key)
                score = score_match(q, words, key[0], key[1])
                rank = (0, score, idx) if score is not None else (1, (), idx)
                online.append((rank, dict(item, q=query)))
            online.sort(key=lambda pair: pair[0])
            self.put("results", local + [item for _, item in online])

        self.fetch(query, 12, done, still_wanted=lambda: query == self.query)

    @Slot(str, int)
    def found(self, how, i):
        if not 0 <= i < len(self._results):
            return
        e, item = self.e, self._results[i]
        at = item.get("at", -1)
        if "at" in item and not (0 <= at < len(self.tracks.rows) and self.tracks.rows[at]["title"] == item["title"]):
            at = next((j for j, row in enumerate(self.tracks.rows) if row["title"] == item["title"]
                       and row["artist"] == item["artist"]), -1)
            if at < 0:
                return
        if at >= 0:
            if how == "play":
                e.play_song(at)
            elif how == "next":
                self.soon(at)
        elif how == "next":
            e.queue_next(item)
        else:
            e.commit_track(item, play_now=how == "play")
        if how == "play":
            self.put("results", [])
        self.refresh()

    def soon(self, i):
        e = self.e
        cur = e.current_index
        if 0 <= i < len(e.playlist) and i != cur:
            title = e.playlist[i].title
            e.move_to(i, cur + 1 if i > cur else cur)
            e.notify(f"Playing next: '{title}'")

    @Slot()
    def refetchLyrics(self):
        self._lyrics.refetch()
        self.refresh()

    @Slot()
    def pasteLyrics(self):
        t, text = self.e.current(), QGuiApplication.clipboard().text().strip()
        if not t or len(text.splitlines()) < 2 or only_links(text):
            self.e.notify("Copy the lyrics first")
        else:
            try:
                self.e.save_lyrics(t, text)
                first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")[:36]
                # pasted text is only read in Auto
                self.setPref("lyric_src", "Auto")
                self._lyrics.load(t)
                self.e.notify(f"Saved lyrics for '{t.title}': {first}...")
            except OSError:
                self.e.notify("Could not save the lyrics")
        self.refresh()

    @Slot()
    def clearPastedLyrics(self):
        t = self.e.current()
        if not t:
            return
        if self.e.delete_lyrics(t):
            self._lyrics.key = None
            self._lyrics.load(t)
            self.e.notify(f"Removed pasted lyrics for '{t.title}'")
        else:
            self.e.notify("No pasted lyrics to remove")
        self.refresh()

    @Slot(str)
    def copy(self, text):
        QGuiApplication.clipboard().setText(text)
        self.e.notify("Copied")
        self.refresh()

    @Slot(str)
    def add(self, query):
        e, self.query = self.e, None
        self.put("results", [])
        if is_link(query):
            e.import_link(normalize_link(query))
        else:
            e.add_song(query.strip())

    @Slot(str, result=int)
    @Slot(str, int, result=int)
    def act(self, what, i=0):
        e = self.e
        if what == "toggle" and e.state == "stopped" and e.resume:
            e.play_song(e.current_index, at=e.resume)
        elif handler := self.ACTIONS.get(what):
            result = handler(self, what, i)
            if result is SKIP:
                return
            if what == "longest" and result is not None:
                i = result
        if what in ("theme", "vivid", "font", "size", "onexit"):
            e.pref_ver += 1
            e.save_prefs()
        self.refresh()
        return i

    def _cycle(self, key, values, default):
        now = self.e.prefs.get(key, default)
        self.e.prefs[key] = values[(values.index(now) + 1) % len(values) if now in values else 0]

    def _longest(self, what, i):
        e = self.e
        if not e.playlist:
            return
        label = ("Longest title", "Shortest title", "Longest song", "Shortest song")[i]
        i = find_extreme(e.playlist, i)
        if i < 0:
            e.notify("Song lengths are not known yet")
            return i
        e.notify(f"{label}: '{e.playlist[i].title}'")
        return i

    def _pick_row(self, what, i):
        e = self.e
        rows = self._creator if what.startswith("creator") else self._related
        if not 0 <= i < len(rows):
            return
        if what in ("enqueue", "creatorqueue"):
            e.commit_track(rows[i])
        elif what in ("playnext", "creatornext"):
            e.queue_next(rows[i])
        else:
            e.commit_track(rows[i], play_now=True)
            if what == "queue":
                self.put("results", [])

    def _seek_line(self, what, i):
        if i < len(self._lyrics.times):
            self.e.seek_to(self._lyrics.times[i])

    @Slot(int)
    def queueRelated(self, limit=5):
        added = 0
        existing = {t.uid.lower() for t in self.e.playlist}
        for item in self._related:
            if added >= max(1, limit):
                break
            cand = self.e.track_from(item)
            if cand.uid.lower() in existing or self.e.blocked(cand):
                continue
            self.e.commit_track(item)
            existing.add(cand.uid.lower())
            added += 1
        if added:
            self.e.notify(f"Queued {added} related song{'s' if added != 1 else ''}")
        self.refresh()

    def _show_related(self, what, i):
        e = self.e
        track = e.current()
        if not track:
            return
        key, disk_key = self._related_keys(track)
        if i != 1:
            if key in self._rel_cache:
                self.put("related", self._rel_cache[key])
                return SKIP
            if key == self._rel_pending:
                return SKIP
            saved = e.cache.get_related(disk_key, 30 * 86400)
            if saved:
                self._rel_cache[key] = saved
                self.put("related", saved)
                return SKIP
        self._rel_pending = key
        self.put("related", [])

        def done(found):
            if self._rel_pending == key:
                self._rel_pending = None
            if found:
                self._put_rel_cache(key, found)
                e.cache.put_related(disk_key, found)
            if track is e.current():
                self.put("related", found)

        def work():
            try:
                def on_partial(partial):
                    if partial and track is e.current() and self._rel_pending == key:
                        e.root.after(0, lambda rows=partial: self.put("related", rows) if track is e.current() and self._rel_pending == key else None)
                return e.fetch_related(track, on_partial=on_partial)
            except Exception:  # a stuck request would block every later one
                log.warning("related failed", exc_info=True)
                return []

        self.later(work, done)

    def _next_cache_level(self, what, i):
        levels = list(CACHE_LEVELS)
        self.e.set_cache_level(levels[(levels.index(self.e.cache.level) + 1) % len(levels)])

    def _restart(self, what, i):
        self.restart = True
        QGuiApplication.quit()

    ACTIONS: ClassVar[dict] = {
        "play": lambda self, what, i: self.e.play_song(i),
        "toggle": lambda self, what, i: self.e.toggle_play(),
        "next": lambda self, what, i: self.e.play_next(),
        "prev": lambda self, what, i: self.e.play_prev(),
        "stop": lambda self, what, i: self.e.stop(),
        "shuffle": lambda self, what, i: self.e.reorder(what, i),
        "sort": lambda self, what, i: self.e.reorder(what, i),
        "repeat": lambda self, what, i: self.e.cycle_repeat(),
        "speed": lambda self, what, i: self.e.cycle_speed(),
        "autonext": lambda self, what, i: self.e.toggle_auto("auto_next"),
        "autoqueue": lambda self, what, i: self.e.toggle_auto("auto_queue"),
        "up": lambda self, what, i: self.e.move_track(i, -1),
        "down": lambda self, what, i: self.e.move_track(i, 1),
        "longest": _longest,
        "pick": lambda self, what, i: self.found("play", i),
        "soon": lambda self, what, i: self.soon(i),
        **dict.fromkeys(("queue", "enqueue", "playnext", "creator", "creatornext", "creatorqueue"), _pick_row),
        "line": _seek_line,
        "related": _show_related,
        "theme": lambda self, what, i: self.e.prefs.update(theme_mode=THEMES[i]),
        "vivid": lambda self, what, i: self._cycle("vividness", [0.25, 0.45, 0.65, 0.85, 1.0], 0.65),
        "font": lambda self, what, i: self._cycle("font_family", self.fonts() or list(FONTS), DEFAULT_FONT),
        "size": lambda self, what, i: self._cycle("font_scale", [n for n, _ in FONT_SCALES], PREF_DEFAULTS["font_scale"]),
        "cache": _next_cache_level,
        "onexit": lambda self, what, i: self.e.prefs.update(clear_on_exit=not self.e.pref("clear_on_exit")),
        "clear": lambda self, what, i: self.e.clear_cache(),
        "restart": _restart,
        "quit": lambda self, what, i: QGuiApplication.quit(),
    }

    @Slot()
    def signIn(self):
        self.e.start_sign_in()
        self.refresh()

    @Slot()
    def signOut(self):
        self.e.stop_sign_in()
        self.refresh()

    @Slot(float)
    def setSpeed(self, spd):
        self.e.set_speed(float(spd))
        self.refresh()

    @Slot(str, int)
    def remove(self, query, i):
        self.e.remove_song(query.strip(), i)
        self.refresh()

    @Slot(str, "QVariant")
    def setPref(self, key, value):
        value = value.toVariant() if hasattr(value, "toVariant") else value
        if key == "icon_path":
            value = QUrl(value).toLocalFile()
            self.e.prefs["icon"] = "Custom"
        if key == "lyric_src":
            self._lyrics.reset_key()
        elif key == "lyric_follow":
            self._lyrics.reset_key()
            if not value:
                self.e.prefs["lyric_guess"] = False
                self._lyrics.ai_uid = ""
                self._lyrics.clear_line()
        elif key == "lyric_guess":
            self._lyrics.reset_key()
            if value:
                self.e.prefs["lyric_follow"] = True
        if key == "cache_dir":
            value = QUrl(value).toLocalFile()
        self.e.prefs[key] = value
        self.e.pref_ver += 1
        if key == "vol_guard":
            self.e.set_volume(self.e.volume)
        self.e.save_prefs()
        self.refresh()

    @Slot(str, "QVariant")
    def slide(self, key, value):
        self.e.prefs[key] = value.toVariant() if hasattr(value, "toVariant") else value
        self.e.pref_ver += 1
        self._save_timer.start()
        if not self._slide_timer.isActive():
            self._slide_timer.start()

    @Slot()
    def mute(self):
        v = self.e.volume
        self.e.set_volume(0.0 if v > 0 else self.was)
        if v > 0:
            self.was = v
        self.refresh()

    @Slot(float)
    def seek(self, frac):
        e, frac = self.e, max(0.0, min(1.0, frac))
        if e.state == "stopped":
            t = e.current()
            e.set_resume(frac * (e.duration or (t.duration if t else 0)))
        else:
            e.seek_to(frac * e.duration)
        self.refresh()

    @Slot(result="QVariantList")
    def playlists(self):
        out, current = [], self.e.prefs.get("list_name")
        for name, songs in self.e.lists().items():
            if name == current:
                songs = [asdict(t) for t in self.e.playlist]
            arts = [self.art(t.uid, t.thumb) for t in clean_tracks(songs[:4])]
            out.append({"name": name, "count": len(songs), "open": name == current, "arts": [a for a in arts if a]})
        return out

    @Slot(result="QVariantMap")
    def dashboard(self):
        lists = self.e.lists()
        lists[self.e.prefs["list_name"]] = [asdict(t) for t in self.e.playlist]
        songs = {song["uid"]: song for tracks in lists.values() for song in tracks}
        start = max(self.e.current_index, 0) + 1
        cards = {card["name"]: card for card in self.playlists()}
        return {**self.e.stats.summary(), "shelf": [cards[name] for name in self.e.stats.ranked(cards, FAVOURITES)],
                "left": round(sum(t.duration for t in self.e.playlist[start:]) / 60),
                "waiting": len(self.e.playlist[start:]),
                "library": f"{len(songs)} song{'s' * (len(songs) != 1)} in {len(lists)} playlist{'s' * (len(lists) != 1)}",
                "next": [{"title": t.title, "artist": t.artist, "art": self.art(t.uid, t.thumb), "index": start + i}
                         for i, t in enumerate(self.e.playlist[start:start + 3])]}

    @Slot(str)
    def setCache(self, name):
        self.e.set_cache_level(name)
        self.refresh()

    @Slot(str, int)
    def setCacheOption(self, name, value):
        self.e.set_cache_option(name, value)
        self.refresh()

    @Slot(str, str, result="QVariantMap")
    def setCustomCacheLimit(self, name, text):
        from pulse.limits import describe_range, parse_limit
        value = parse_limit(name, text)
        if value is None:
            return {"ok": False, "error": describe_range(name)}
        self.e.set_cache_option(name, value)
        self.refresh()
        return {"ok": True, "value": value}

    @Slot(str, str)
    def playlistOp(self, op, name):
        self.e.playlist_op(op, name)
        self._lists_done()

    def _lists_done(self):
        self.refresh()
        self.listsChanged.emit()

    @Slot(str, str)
    def renameList(self, old, new):
        self.e.rename_list(old, new)
        if new in self.e.lists():
            self.e.stats.rename(old, new)
        self._lists_done()

    @Slot(str)
    def duplicateList(self, name):
        self.e.duplicate_list(name)
        self._lists_done()

    @Slot(str, QUrl)
    def exportList(self, name, url):
        self.e.export_list(name, url.toLocalFile())
        self.refresh()

    @Slot(str)
    def importLink(self, link):
        self.e.import_link(link, "")
        self.refresh()

    @Slot()
    def toggleFavourite(self):
        self.e.toggle_favourite()
        self._lists_done()

    @staticmethod
    def _paths(urls):
        urls = urls.toVariant() if hasattr(urls, "toVariant") else urls
        return [QUrl(url).toLocalFile() for url in urls]

    @Slot("QVariantList")
    def addFiles(self, urls):
        self.e.add_files(self._paths(urls))

    @Slot("QVariantList")
    def openFiles(self, urls):
        self.e.add_files(self._paths(urls), play=True)

    @Slot(QUrl)
    def importFile(self, url):
        self.e.import_file(url.toLocalFile())
        self._lists_done()

    @Slot(str, str, QUrl)
    def exportAs(self, name, kind, url):
        self.e.export_as(name, kind, url.toLocalFile())
        self.refresh()

    @Slot(str)
    def shareList(self, name):
        self.copy(self.e.share_text(name))

    def _show_eq(self):
        self._eq = list(Stretch.eq)
        self._eq_labels = [fmt_freq(f) for f in eq_freqs(len(self._eq))]
        self.eqChanged.emit()

    @Slot("QVariant")
    def setEq(self, gains):
        gains = gains.toVariant() if hasattr(gains, "toVariant") else gains
        cleaned = [round(max(-12.0, min(12.0, float(g))), 1) for g in gains]
        Stretch.set_eq(cleaned)
        self.e.prefs["eq"] = cleaned
        self._eq = list(cleaned)
        self._eq_labels = [fmt_freq(f) for f in eq_freqs(len(cleaned))]
        self.eqChanged.emit()
        self._eq_timer.start()
        self._save_timer.start()

    @Slot(int)
    def setEqBands(self, n):
        n = max(5, min(10, int(n)))
        self.setEq(resample_curve(Stretch.eq, n))

    @Slot(str)
    def applyEqPreset(self, name):
        base = EQ_PRESETS.get(name, [0, 0, 0, 0, 0])
        self.setEq(resample_curve(base, len(Stretch.eq)))

    @Slot(int, int)
    def move(self, a, b):
        self.e.move_to(a, b)
        self.refresh()

    coverReady = Signal(str)

    @Slot(str, int, int, int, bool, result=str)
    def roundedCover(self, source, width, height, radius, soft):
        return rounded_file(source, width, height, radius, soft, self.coverReady.emit)

    @Slot(str, float, str, str, result=str)
    @Slot(str, float, str, str, str, result=str)
    def backdropCover(self, source, blur, bg_hex, surface, mode="Dynamic"):
        return backdrop_file(source, blur, bg_hex, surface, self.coverReady.emit, mode=mode)

    @Slot(result="QPointF")
    def pointerPosition(self):
        return QPointF(QCursor.pos())

    def _shared_fft(self, decoder, at):
        key = (at, id(decoder))
        if key != self._fft_key:
            raw = decoder.pcm[at:at + 8192]
            if len(raw) < 8192:
                return None
            from pulse.spectrum import stereo_fft
            self._fft_key = key
            self._fft_bins = stereo_fft(raw)
        return self._fft_bins

    def close(self):
        for timer in (self.timer, self._clock, self._eq_timer, self._slide_timer, self._save_timer, self._line_timer, self._search_timer):
            timer.stop()
        for pool in (self._pool, self._search_pool):
            pool.shutdown(wait=False, cancel_futures=True)

    @Slot(result="QVariantList")
    def levels(self):
        e = self.e
        if not (e.prefs.get("viz_on") and e.decoder and e.state == "playing"):
            return [0.0] * 32
        at = max(0, int((e.elapsed() - 0.09) * RATE)) * 4
        fluid = e.prefs.get("viz_flow") == "Fluid"
        key = (at, e.volume, fluid, id(e.decoder))
        if key == self._levels_key:
            return self._levels
        bins = self._shared_fft(e.decoder, at)
        if bins is None:
            return [0.0] * 32
        self._levels_key = key
        from pulse.spectrum import spectrum_from_fft
        self._levels = spectrum_from_fft(bins, max(0.0, e.volume) ** 0.6, fluid)
        return self._levels

    @Slot(float, result="QVariantList")
    def lights(self, dt):
        e = self.e
        if not self._lights:
            from pulse.aura import Lights
            self._lights = Lights()
        bins = None
        if e.decoder and e.state == "playing" and e.volume > 0:
            at = max(0, int((e.elapsed() - 0.09) * RATE)) * 4
            bins = self._shared_fft(e.decoder, at)
        return self._lights.step(b"", dt, fft_bins=bins)

    @Slot(result="QVariantMap")
    def usage(self):
        return sysinfo.usage_snapshot(self.e)

    @Slot(float)
    def volume(self, v):
        self.e.set_volume(v)

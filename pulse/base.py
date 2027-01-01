from collections import OrderedDict
import logging
import os
import http.client
import queue
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot

from pulse.audio import Decoder, PcmFile
from pulse.cache import Cache
from pulse.clients import ClientPool
from pulse.config import PREF_DEFAULTS, DEFAULT_VOLUME, APP_UA, CACHE_DIR, CACHE_LEVELS, EXPLICIT_CACHE_PATH, PREFS_PATH
from pulse.library import Track, load_tracks, open_name, save_tracks
from pulse.media import MediaBridge
from pulse.output import Player
from pulse.theme import extract_seed_color
from pulse.util import clean_prefs, is_explicit_item, parse_duration, read_json, safe_urlopen, track_hash, write_json, hd_art
from pulse.util import ERRORS

log = logging.getLogger(__name__)

def cache_folder(prefs):
    chosen = prefs.get("cache_dir")
    if prefs.get("cache_disk", PREF_DEFAULTS["cache_disk"]) and chosen and os.path.isdir(chosen):
        # our own subfolder, because clearing the cache deletes every file in it
        return os.path.join(chosen, "PulseCache")
    return CACHE_DIR


def _new_ytmusic():
    from ytmusicapi import YTMusic
    return YTMusic()


class Root(QObject):
    call = Signal(object)

    def __init__(self):
        super().__init__()
        self.call.connect(self.run, Qt.ConnectionType.QueuedConnection)

    @Slot(object)
    def run(self, job):
        job()

    def after(self, ms, fn, *args):
        def job():
            fn(*args)
        if ms:
            QTimer.singleShot(ms, job)
        else:
            self.call.emit(job)

class EngineBase:

    def __init__(self):
        self.root = Root()
        self.prefs = clean_prefs(read_json(PREFS_PATH, {}), PREF_DEFAULTS)
        # AI sync is smart & per-song, never persisted across restarts.
        self.prefs["lyric_guess"] = False
        self.player, self.cache = Player(), Cache(cache_folder(self.prefs))
        self._prefs_saved = dict(self.prefs)
        if self.prefs.pop("player_side", "") == "Right":
            self.prefs.setdefault("panel_order", "side,list,player")
        self.dead: OrderedDict[str, float] = OrderedDict()
        saved = read_json(EXPLICIT_CACHE_PATH, {})
        self.explicit_map: dict[str, bool] = {k: True for k, v in saved.items() if v}
        self.exp_retry_after: OrderedDict[str, float] = OrderedDict()
        if self.prefs.get("cache_level") == "Off":
            self.prefs.update(cache_level="Data Saver", precache_on=False)
        if self.prefs.get("cache_level") in CACHE_LEVELS:
            self.cache.level = self.prefs["cache_level"]
        self.cache.disk = bool(self.pref("cache_disk"))
        self.cache.ram_limit = int(self.pref("cache_ram_mb")) << 20
        self.cache.disk_limit = int(self.pref("cache_disk_mb")) << 20
        PcmFile.in_ram = not self.cache.disk
        self.cache.trim_audio()
        self.prefs["list_name"] = open_name(self.prefs.get("list_name"))
        self.playlist: list[Track] = load_tracks(self.prefs["list_name"])
        for track in self.playlist:
            track.explicit = track.explicit or track_hash(track.uid) in self.explicit_map
        self.current_index = 0 if self.playlist else -1
        self.list_ver = self.pref_ver = 1
        self.net_bytes = self._net_prev = self.last_resolve_ms = self.ticks = self._play_seq = 0
        self.net_bps = self.resume = self.duration = self.offset = self._last_play_t = 0.0
        self._net_t = time.monotonic()
        self.feeds, self.links, self.media_last = {}, OrderedDict(), {}
        self.resolve_locks = {}
        self._resolve_guard = threading.Lock()
        self._seq_lock = threading.Lock()
        self.stop_event = threading.Event()
        self._prefs_stamp = None
        self._last_pos_save = 0.0
        self.kept: Decoder | None = None
        self.warming, self.art_wanted, self.retried = set(), set(), OrderedDict()
        self.art_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="art")
        self.audio_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="audio")
        self.net_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="net")
        self.search_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="search")
        self.lyrics_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="lyrics")
        self.related_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="related")
        self.probe_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="probe")
        self.io_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="io")
        self._clients, self.media_events = ClientPool(_new_ytmusic), queue.Queue()
        self.decoder: Decoder | None = None
        self.media_shown = None
        self.bridge = MediaBridge(self.media_events)
        self.picking = self.waiting_for_pick = False
        self.no_pick_for = self.pinned = self.status = ""
        self.state, self.repeat, self.speed = "stopped", "off", 1.0
        self.volume = float(self.prefs.get("volume", DEFAULT_VOLUME))
        if self.pref("vol_guard") == "On":
            self.volume = min(self.volume, 0.8)
        self.auto_next = bool(self.prefs.get("auto_next", True))
        self.auto_queue = bool(self.prefs.get("auto_queue", False))

    def pref(self, key: str):
        """The saved value of a setting, or its default."""
        return self.prefs.get(key, PREF_DEFAULTS[key])

    def notify(self, msg):
        self.status = msg

    def current(self) -> Track | None:
        return self.playlist[self.current_index] if 0 <= self.current_index < len(self.playlist) else None

    def _put_link(self, key: str, link):
        self.links[key] = (link, time.monotonic())
        self.links.move_to_end(key)
        while len(self.links) > 128:
            self.links.popitem(last=False)

    def _mark_dead(self, key: str):
        self.dead[key] = time.monotonic()
        self.dead.move_to_end(key)
        while len(self.dead) > 2048:
            self.dead.popitem(last=False)

    def _mark_retried(self, key: str):
        self.retried[key] = None
        self.retried.move_to_end(key)
        while len(self.retried) > 2048:
            self.retried.popitem(last=False)

    def _mark_exp_retry(self, key: str, when: float):
        self.exp_retry_after[key] = when
        self.exp_retry_after.move_to_end(key)
        while len(self.exp_retry_after) > 2048:
            self.exp_retry_after.popitem(last=False)

    def _spawn_net(self, fn):
        if not self.stop_event.is_set():
            try:
                self.net_pool.submit(fn)
            except RuntimeError:
                pass

    def save_prefs(self, force: bool = False):
        self.prefs.update(cache_level=self.cache.level, volume=self.volume, auto_next=self.auto_next, auto_queue=self.auto_queue)
        song = self.current()
        if song:
            self.prefs.update(last=song.uid, pos=self.elapsed() if self.state != "stopped" else self.resume)
        now, before = dict(self.prefs), self._prefs_saved
        changed = {k: v for k, v in now.items() if k not in before or before[k] != v}
        removed = [k for k in before if k not in now]
        if not changed and not removed:
            return
        if not force and not removed and set(changed) <= {"pos"}:
            t = time.monotonic()
            if t - self._last_pos_save < 30.0:
                return
            self._last_pos_save = t
        else:
            self._last_pos_save = time.monotonic()
        self._prefs_saved = now

        def write():
            try:
                info = os.stat(PREFS_PATH)
                stamp = (info.st_mtime_ns, info.st_size)
            except OSError:
                stamp = None
            if stamp is not None and stamp == self._prefs_stamp:
                data = dict(now)
            else:
                data = read_json(PREFS_PATH, {})
                data.update(changed)
                for key in removed:
                    data.pop(key, None)
            write_json(PREFS_PATH, data)
            try:
                info = os.stat(PREFS_PATH)
                self._prefs_stamp = (info.st_mtime_ns, info.st_size)
            except OSError:
                self._prefs_stamp = None

        try:
            self.io_pool.submit(write)
        except RuntimeError:
            write()

    def elapsed(self) -> float:
        if self.state == "stopped":
            return 0.0
        return self.player.position() if self.decoder else self.offset

    def save_playlist(self):
        self.list_ver += 1
        save_tracks(self.playlist, self.prefs["list_name"])

    def _yt(self):
        return self._clients

    def search_tracks(self, query: str, limit: int = 6) -> list[dict]:
        from ytmusicapi.exceptions import YTMusicError
        try:
            out = []
            for h in self._yt().search(query, filter="songs", limit=limit):
                title = str(h.get("title") or "").strip()
                if not title:
                    continue
                artists = ", ".join(a["name"] for a in (h.get("artists") or []) if isinstance(a, dict) and a.get("name"))
                thumbs = h.get("thumbnails") or []
                thumb = thumbs[-1]["url"] if thumbs else ""
                if "googleusercontent.com" in thumb and "=" in thumb:
                    thumb = thumb.split("=")[0] + "=w400-h400-l90-rj"
                exp = is_explicit_item(h) or bool(self.explicit_map.get(track_hash(Track(title, artists).uid), False))
                out.append({
                    "title": title,
                    "artist": artists or "Unknown Artist",
                    "duration": parse_duration(h.get("duration_seconds") or h.get("duration")),
                    "video_id": str(h.get("videoId") or ""),
                    "explicit": exp,
                    "thumb": thumb,
                })
            return out
        except (*ERRORS, YTMusicError):
            return []

    @staticmethod
    def track_from(item: dict) -> Track:
        return Track(
            title=item["title"],
            artist=item.get("artist") or "Unknown Artist",
            duration=float(item.get("duration") or 0.0),
            video_id=item.get("video_id") or "",
            explicit=bool(item.get("explicit", False)),
            thumb=str(item.get("thumb") or ""),
        )

    def fetch_cover(self, title: str, url: str):
        key, ck = track_hash(title), self.cache.cover_key(title, url)
        if ck in self.art_wanted:
            return
        if (ck in self.cache.covers or self.cache.has_cover_file(title, url)) and key in self.cache.seeds:
            return
        self.art_wanted.add(ck)

        def worker():
            try:
                if self.cache.has_cover_file(title, url):
                    data = self.cache.get_cover(title, url)
                    if data:
                        self.cache.seeds[key] = extract_seed_color(data, title)
                    return
                if not url:
                    return
                with safe_urlopen(hd_art(url), headers={"User-Agent": APP_UA}, timeout=8) as resp:
                    data = resp.read()
                if data:
                    self.net_bytes += len(data)
                    self.cache.put_cover(title, data, url)
                    self.list_ver += 1
            except (OSError, ValueError, RuntimeError, http.client.HTTPException):
                log.debug("ignored", exc_info=True)
            finally:
                self.art_wanted.discard(ck)

        self.art_pool.submit(worker)

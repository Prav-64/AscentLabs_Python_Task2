"""Pre-caching, upcoming-track scheduling, and cache-option controls for Streaming."""
import io
import threading
import time
from typing import TYPE_CHECKING, Any

from pulse import vault
from pulse.buffers import PcmFile
from pulse.config import AGE_ERROR, AUDIO_FORMAT, CACHE_LEVELS, COOKIES_BROWSER, YTDLP_CACHE
from pulse.library import Track
from pulse.limits import is_valid_limit
from pulse.util import YtdlpLogger, track_hash


class StreamingCacheMixin:
    if TYPE_CHECKING:
        playlist: list[Track]
        current_index: int
        state: str
        pinned: str
        cache: Any
        prefs: dict[str, Any]
        feeds: dict[str, Any]
        dead: Any
        kept: Any
        decoder: Any
        player: Any
        list_ver: int
        _last_play_t: float
        _looked: Any

        def pref(self, key: str) -> Any: ...
        def blocked(self, track: Track) -> bool: ...
        def current(self) -> Track | None: ...
        def _warm(self, track: Track) -> None: ...
        def _feed_for(self, track: Track, background: bool = False) -> Any: ...
        def _cancel_feed(self, key: str) -> None: ...
        def save_prefs(self, force: bool = False) -> None: ...
        def notify(self, msg: str) -> None: ...

    def _ydl_options(self, ext_args) -> dict:
        opts: dict[str, Any] = {
            "format": AUDIO_FORMAT,
            "js_runtimes": {"deno": {}, "node": {}, "quickjs": {}},
            "remote_components": ["ejs:github"],
            "retries": 2,
            "fragment_retries": 2,
            "socket_timeout": 12,
            "cachedir": YTDLP_CACHE,
            "quiet": True,
            "no_warnings": False,
            "noprogress": True,
            "no_color": True,
            "noplaylist": True,
            "logger": YtdlpLogger(),
            "extractor_args": {"youtube": {"skip": ["dash", "hls"]}},
        }
        if ext_args:
            merged = {"youtube": {**opts["extractor_args"]["youtube"], **ext_args.get("youtube", {})}}
            opts["extractor_args"] = {**opts["extractor_args"], **ext_args, **merged}
        return opts

    @staticmethod
    def age_help() -> str:
        if not vault.exists():
            return "is age-restricted: sign in under Settings > Account to play it"
        if not vault.load():
            return "is age-restricted and the saved sign-in can't be read: sign out, then sign in again"
        return "is age-restricted and YouTube did not accept the sign-in: sign in again with an account that can play it in your browser"

    @staticmethod
    def _sign_in_options() -> dict:
        if vault.exists() and vault.load():
            return {"cookiefile": io.StringIO(vault.load())}
        if COOKIES_BROWSER:
            return {"cookiesfrombrowser": (COOKIES_BROWSER,)}
        return {}

    def _upcoming(self) -> list[Track]:
        """Songs to pre-cache, nearest first."""
        count = len(self.playlist)
        reach = {"Data Saver": 1, "Aggressive": count, "Custom": int(self.pref("cache_ahead"))}[self.cache.level]
        if not count or not reach or not self.pref("precache_on"):
            return []
        start = 1 if self.state != "stopped" else 0
        songs = [self.playlist[(self.current_index + step) % count] for step in range(start, start + min(reach, count))]
        songs += [s for s in self.playlist if track_hash(s.uid) == self.pinned]
        current = self.current_index if start else -1
        skip = {track_hash(self.playlist[current].uid)} if current >= 0 else set()
        out = []
        for song in songs:
            key = track_hash(song.uid)
            if key not in skip and not self.blocked(song):
                skip.add(key)
                out.append(song)
        return out

    def precache_status(self) -> str:
        songs = self._upcoming()
        if not songs:
            return "Pre-caching is off."
        ready = sum(self.cache.has_audio(s.uid, s.video_id) for s in songs)
        text = f"{ready} of {len(songs)} upcoming songs ready"
        finding = ""
        for song in songs:
            feed = self.feeds.get(track_hash(song.uid))
            if feed and feed.error:
                why = self.age_help() if AGE_ERROR in feed.error else f"failed, will retry: {feed.error[:120]}"
                return f"{text}. '{song.title}' {why}"
            if feed and not feed.done:
                size = feed.size()
                if size:
                    got = f"{size / 1048576:.1f} MB" if size >= 104858 else f"{size // 1024} KB"
                    return f"{text}. Getting '{song.title}' ({got})"
                finding = finding or song.title
        return f"{text}. Finding '{finding}'" if finding else text

    def prefetch(self):
        if not self.playlist or self.state == "loading" or self.player.buffering():
            return
        if time.monotonic() - self._last_play_t < 1.8:
            return
        count = len(self.playlist)
        for step in (1, 2):
            self._warm(self.playlist[(self.current_index + step) % count])
        seen = (
            self.list_ver, self.current_index, self.state != "stopped", self.pinned, self.cache.changes,
            self.cache.level, self.cache.disk, self.cache.ram_limit, self.cache.disk_limit, len(self.feeds),
            bool(self.decoder and self.decoder.feed.done), self.pref("precache_on"),
            self.pref("cache_ahead"), self.pref("block_explicit"),
        )
        now = time.monotonic()
        last, at = getattr(self, "_looked", (None, 0.0))
        if seen == last and now - at < 2.0:
            return
        self._looked = (seen, now)
        wanted = self._upcoming()
        current = self.current()

        def saved(song):
            return self.cache.find(song.uid, song.video_id) or track_hash(song.uid)

        first = [saved(current)] if current else []
        self.cache.protect = first + [saved(s) for s in wanted]
        if self.state != "stopped" and self.decoder and not self.decoder.feed.done:
            return
        if any(f.background and not f.done and not f.error and not f.cancel.is_set() for f in list(self.feeds.values())):
            return
        limit = self.cache.budget()
        used = sum(self.cache.audio_size(key) for key in first)
        for song in wanted:
            key = track_hash(song.uid)
            if self.cache.has_audio(song.uid, song.video_id):
                used += self.cache.audio_size(saved(song))
                continue
            if limit and used + (song.duration or 240) * 20000 > limit:
                return
            feed = self.feeds.get(key)
            if feed and not feed.error:
                continue
            if time.monotonic() - self.dead.get(key, -1e9) >= 120:
                self.feeds.pop(key, None)
                self._feed_for(song, background=True)
                return

    def set_cache_level(self, level: str):
        if level not in CACHE_LEVELS:
            return
        self.cache.level = level
        self.dead.clear()
        self.save_prefs()
        self.list_ver += 1
        self.prefetch()
        self.notify(f"Caching: {level}")

    def set_cache_option(self, name: str, value: int):
        if name == "precache_on":
            self.prefs[name] = bool(value)
            if not value:
                for key, feed in list(self.feeds.items()):
                    if feed.background:
                        self._cancel_feed(key)
        elif name == "cache_disk":
            self.prefs[name] = self.cache.disk = bool(value)
            PcmFile.in_ram = not self.cache.disk
            if self.cache.disk:
                threading.Thread(target=self.cache.flush_to_disk, daemon=True).start()
        elif is_valid_limit(name, value):
            self.prefs[name] = value
            self.cache.ram_limit = int(self.pref("cache_ram_mb")) << 20
            self.cache.disk_limit = int(self.pref("cache_disk_mb")) << 20
            self.cache.trim_ram()
            self.cache.trim_audio()
        else:
            return
        self.save_prefs()
        self.list_ver += 1

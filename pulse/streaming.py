import http.client
import io
import os
import tempfile
import threading
import time
from typing import Any, cast
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from pulse.audio import Decoder, Feed, PcmFile
from pulse import vault
from pulse.config import AGE_ERROR, AUDIO_FORMAT, CACHE_LEVELS, CHUNK, CLIENTS, COOKIES_BROWSER, GENERIC_ARTISTS, YTDLP_CACHE
from pulse.limits import is_valid_limit
from pulse.library import Track
from pulse.online import Online
from pulse.util import YtdlpLogger, track_hash
from pulse.util import ERRORS

_ytdlp_cache = None


def _ytdlp():
    global _ytdlp_cache
    if _ytdlp_cache is None:
        import yt_dlp
        from yt_dlp.utils import DownloadError, YoutubeDLError
        _ytdlp_cache = (yt_dlp, DownloadError, YoutubeDLError)
    return _ytdlp_cache

class Streaming(Online):
    def _ydl_options(self, ext_args) -> dict:
        opts = {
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
            # Skip unused DASH/HLS manifest fetches for direct HTTP opus streams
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

    def _extract(self, opts: dict, target: str, download: bool = False) -> Any:
        yt_dlp, _, _ = _ytdlp()
        jar = opts.get("cookiefile")
        with yt_dlp.YoutubeDL(cast(Any, opts)) as ydl:
            info = ydl.extract_info(target, download=download)
            if jar:
                jar.seek(0)
        if jar:
            vault.refresh(jar.getvalue())
        return info

    def _ydl_fast(self):
        yt_dlp, _, _ = _ytdlp()
        local = getattr(self, "_ydl_local", None)
        if local is None:
            local = self._ydl_local = threading.local()
        ydl = getattr(local, "ydl", None)
        if ydl is None:
            ydl = yt_dlp.YoutubeDL(cast(Any, self._ydl_options(None)))
            local.ydl = ydl
        return ydl

    def _find_stream(self, target: str, ext_args, want: float = 0) -> dict:
        yt_dlp, DownloadError, _ = _ytdlp()
        t0 = time.monotonic()
        opts = self._ydl_options(ext_args)
        search = target.startswith("scsearch")
        if search:
            opts["ignoreerrors"] = True
        signed_in = False
        try:
            if not ext_args and not search:
                info: Any = self._ydl_fast().extract_info(target, download=False)
            else:
                with yt_dlp.YoutubeDL(cast(Any, opts)) as ydl:
                    info = ydl.extract_info(target, download=False)
        except DownloadError as exc:
            sign_in = self._sign_in_options()
            if AGE_ERROR not in str(exc) or not sign_in:
                raise
            opts.update(sign_in)
            opts.pop("extractor_args", None)
            try:
                info = self._extract(opts, target)
            except DownloadError as again:
                self.signin_rejected = AGE_ERROR in str(again)
                raise
            self.signin_rejected = False
            signed_in = True
        if search:
            def full(e):
                length = float(e.get("duration") or 0)
                return (e.get("url") and "preview" not in f"{e.get('format_id')} {e.get('url')}".lower()
                        and length >= max(45, want * 0.7) and (not want or length <= want * 1.35 + 15))
            hits = [e for e in (info or {}).get("entries") or [] if e and full(e)]
            if not hits:
                raise DownloadError("SoundCloud has no full-length copy")
            info = hits[0]
        self.last_resolve_ms = int((time.monotonic() - t0) * 1000)
        entry = info["entries"][0] if isinstance(info, dict) and info.get("entries") else info
        if not isinstance(entry, dict) or not entry.get("url"):
            raise DownloadError("No stream found")
        entry["pulse_signed_in"] = signed_in
        return entry

    def _link_for(self, track: Track):
        saved = self.links.get(track_hash(track.uid))
        if saved and time.monotonic() - saved[1] < 3 * 3600:
            return saved[0]
        return None

    def _primary_link(self, track: Track) -> dict:
        """Resolve a song's direct link once, even if two threads ask together."""
        key = track_hash(track.uid)
        with self.resolve_locks.setdefault(key, threading.Lock()):
            link = self._link_for(track)
            if not link:
                link = self._find_stream(f"https://www.youtube.com/watch?v={track.video_id}", None)
                self.links[key] = (link, time.monotonic())
            return link

    def _warm(self, track: Track):
        if track.path or track.url:
            return
        key = track_hash(track.uid)
        saved = self.links.get(key)
        tried = saved and time.monotonic() - saved[1] < (3 * 3600 if saved[0] else 120)
        if tried or key in self.warming or key in self.feeds or not track.video_id or self.cache.has_audio(track.uid, track.video_id):
            return
        self.warming.add(key)

        def worker():
            try:
                self._primary_link(track)
            except Exception as exc:
                if _ytdlp_cache and isinstance(exc, _ytdlp_cache[2]):
                    self.links[key] = (None, time.monotonic())
                elif isinstance(exc, ERRORS):
                    self.links[key] = (None, time.monotonic())
                else:
                    raise
            finally:
                self.warming.discard(key)

        self._spawn_net(worker)

    @staticmethod
    def _close_conn(conn_box: list):
        if conn_box[0]:
            try:
                conn_box[0].close()
            except OSError:
                pass
            conn_box[0], conn_box[1] = None, None

    def _open_keepalive(self, url: str, headers: dict, conn_box: list):
        from urllib.parse import urlsplit
        parts = urlsplit(url)
        host = parts.netloc
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        conn, cur_host = conn_box[0], conn_box[1]
        if conn is None or cur_host != (parts.scheme, host):
            self._close_conn(conn_box)
            cls = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
            conn = cls(host, timeout=12)
            conn_box[0], conn_box[1] = conn, (parts.scheme, host)
        conn.request("GET", path, headers={**headers, "Connection": "keep-alive"})
        return conn.getresponse()

    def _pull(self, link: dict, feed: Feed):
        _, DownloadError, _ = _ytdlp()
        got, total, fails = 0, 0, 0
        url = link["url"]
        base_headers = dict(link.get("http_headers") or {})
        conn_box: list[Any] = [None, None]
        # Ramp range sizes: fast 256 KB first burst for instant start, then 4 MB steady-state chunks
        range_sizes = (262144, CHUNK, CHUNK * 4)
        step = 0
        try:
            while not total or got < total:
                range_size = range_sizes[min(step, len(range_sizes) - 1)]
                headers = {**base_headers, "Range": f"bytes={got}-{got + range_size - 1}"}
                before = got
                try:
                    reply = self._open_keepalive(url, headers, conn_box)
                    if reply.status in (301, 302, 303, 307, 308):
                        reply.read()
                        location = reply.headers.get("Location")
                        if location:
                            url = location
                            continue
                    if reply.status == 206:
                        total = int(reply.headers["Content-Range"].rsplit("/", 1)[1])
                    elif reply.status == 403:
                        reply.read()
                        self._pull_whole(link, feed, got)
                        return
                    elif got:
                        reply.read()
                        self._pull_whole(link, feed, got)
                        return
                    elif reply.status == 200:
                        total = int(reply.headers.get("Content-Length") or 0)
                    else:
                        reply.read()
                        raise OSError(f"HTTP {reply.status}")
                    while True:
                        piece = reply.read1(65536)
                        if feed.cancel.is_set():
                            raise DownloadError("Cancelled")
                        if not piece:
                            break
                        feed.append(piece)
                        got += len(piece)
                        self.net_bytes += len(piece)
                    if not total:
                        return
                    step += 1
                    fails = 0 if got > before else fails + 1
                except HTTPError as exc:
                    if exc.code == 403:
                        self._pull_whole(link, feed, got)
                        return
                    fails += 1
                    time.sleep(0.15 * fails)
                except (OSError, ValueError, http.client.HTTPException):
                    self._close_conn(conn_box)
                    fails += 1
                    time.sleep(0.15 * fails)
                if fails > 3:
                    raise DownloadError("Connection lost")
        finally:
            self._close_conn(conn_box)

    def _pull_whole(self, link: dict, feed: Feed, have: int):
        _, DownloadError, _ = _ytdlp()
        headers = dict(link.get("http_headers") or {})
        with urlopen(Request(link["url"], headers=headers), timeout=12) as reply:
            length, seen = int(reply.headers.get("Content-Length") or 0), 0
            while True:
                piece = reply.read1(65536)
                if feed.cancel.is_set():
                    raise DownloadError("Cancelled")
                if not piece:
                    break
                add = piece[max(0, have - seen):]
                feed.append(add)
                self.net_bytes += len(piece)
                seen += len(piece)
        if length and seen < length:
            raise DownloadError("Connection lost")

    def _grab(self, target: str, ext_args, feed: Feed, signed_in: bool = False):
        _, DownloadError, _ = _ytdlp()
        offset = [0]

        def hook(d):
            if feed.cancel.is_set():
                raise DownloadError("Cancelled")
            path = d.get("tmpfilename") or d.get("filename")
            if d.get("status") != "downloading" or not path or not os.path.isfile(path):
                return
            size = os.path.getsize(path)
            if size < offset[0]:
                feed.restart()
                offset[0] = 0
            with open(path, "rb") as f:
                f.seek(offset[0])
                chunk = f.read()
                if chunk:
                    feed.append(chunk)
                    offset[0] += len(chunk)
                    self.net_bytes += len(chunk)

        with tempfile.TemporaryDirectory(prefix="pulse_", ignore_cleanup_errors=True) as tmp:
            opts = self._ydl_options(ext_args)
            if signed_in:
                opts.update(self._sign_in_options())
                opts.pop("extractor_args", None)
            opts.update({"outtmpl": os.path.join(tmp, "a.%(ext)s"), "progress_hooks": [hook], "http_chunk_size": CHUNK})
            self._extract(opts, target, download=True)
            files = [os.path.join(tmp, f) for f in os.listdir(tmp)]
            if not files:
                raise DownloadError("Missing audio file")
            final_path = max(files, key=os.path.getsize)
            size = os.path.getsize(final_path)
            if size < offset[0]:
                feed.restart()
                offset[0] = 0
            with open(final_path, "rb") as f:
                f.seek(offset[0])
                extra = f.read()
                if extra:
                    feed.append(extra)
                    offset[0] += len(extra)
                    self.net_bytes += len(extra)

    def _other_uploads(self, query: str, track: Track) -> list[str]:
        yt_dlp, _, YoutubeDLError = _ytdlp()
        opts = dict(self._ydl_options(None), extract_flat=True, noplaylist=False)
        try:
            with yt_dlp.YoutubeDL(cast(Any, opts)) as ydl:
                found: Any = ydl.extract_info(f"ytsearch6:{query} audio", download=False)
            out = []
            for entry in found.get("entries") or []:
                length = float(entry.get("duration") or 0)
                close = not (length and track.duration) or abs(length - track.duration) <= max(20.0, track.duration * 0.15)
                if entry.get("id") and entry["id"] != track.video_id and close:
                    out.append(entry["id"])
            return out[:2]
        except (YoutubeDLError, OSError, AttributeError, ValueError):
            return []

    def _attempts(self, track: Track, query: str):
        watch = "https://www.youtube.com/watch?v="
        if track.video_id:
            for clients in CLIENTS:
                yield watch + track.video_id, clients
        others = self._other_uploads(query, track)
        for vid in others:
            for clients in CLIENTS[:2]:
                yield watch + vid, clients
        if not others:
            yield f"ytsearch1:{query} audio", None
        yield f"scsearch5:{query}", None

    def _download(self, track: Track, feed: Feed):
        _, DownloadError, YoutubeDLError = _ytdlp()
        key = track_hash(track.uid)
        thumb = track.thumb
        before = (track.artist, thumb, track.video_id)
        if not track.video_id:
            who = "" if track.artist in GENERIC_ARTISTS else track.artist
            hits = self.search_tracks(f"{track.title} {who}".strip(), limit=1)
            if hits:
                best = hits[0]
                track.video_id = best["video_id"]
                if best["explicit"]:
                    track.explicit = True
                    self.explicit_map[key] = True
                    self.list_ver += 1
                if track.artist in GENERIC_ARTISTS:
                    track.artist = best["artist"]
                thumb = track.thumb = thumb or best["thumb"]
                self.cache._touched(key)
                self.fetch_cover(track.uid, thumb)

        q = f"{track.title} {track.artist}" if track.artist not in GENERIC_ARTISTS else track.title
        last_err = first_err = None
        for target, clients in self._attempts(track, q):
            if feed.cancel.is_set():
                raise DownloadError("Cancelled")
            ext_args = {"youtube": {"player_client": clients}} if clients else None
            try:
                if not clients and track.video_id and target.endswith("=" + track.video_id):
                    link = self._primary_link(track)
                else:
                    link = self._link_for(track) or self._find_stream(target, ext_args, track.duration)
                if "preview" in f"{link.get('format_id')} {link.get('url')}".lower():
                    raise DownloadError("Only a preview")
                artist = track.artist if track.artist not in GENERIC_ARTISTS else str(
                    link.get("artist") or link.get("uploader") or "Unknown Artist").replace(" - Topic", "")
                extractor = str(link.get("extractor_key") or "Youtube")
                from_youtube = extractor.startswith("Youtube")
                meta = {
                    "duration": float(link.get("duration") or track.duration or 180.0),
                    "artist": artist,
                    "video_id": track.video_id or (str(link.get("id") or "") if from_youtube else ""),
                    "explicit": track.explicit,
                    "ext": str(link.get("ext") or "webm"),
                    "acodec": str(link.get("acodec") or "opus"),
                    "abr": int(round(float(link.get("abr") or 128))),
                    "protocol": str(link.get("protocol") or "https"),
                    "format_id": str(link.get("format_id") or ""),
                    "extractor": extractor,
                }
                feed.meta.update(meta)
                if not thumb and link.get("thumbnail"):
                    track.thumb = str(link["thumbnail"])
                    self.cache._touched(key)
                    self.fetch_cover(track.uid, track.thumb)
                try:
                    if link.get("protocol") not in ("http", "https"):
                        raise DownloadError("Not a plain file")
                    self._pull(link, feed)
                except (YoutubeDLError, OSError, http.client.HTTPException):
                    if feed.cancel.is_set():
                        raise
                    feed.restart()
                    self._grab(link.get("webpage_url") or target if target.startswith("scsearch") else target, ext_args, feed,
                               bool(link.get("pulse_signed_in")))
                if feed.size() < 4096:
                    raise DownloadError("Incomplete stream")
                self._put_link(key, link)
                feed.done = True
                self.cache.put_audio(track.uid, feed.snapshot_bytes(), meta)
                sync = getattr(self, "sync", None)
                if sync and sync.peers and before != (track.artist, track.thumb, track.video_id):
                    self.list_ver += 1
                if feed.background and self.cache.has_audio(track.uid, track.video_id) and self.feeds.get(key) is feed:
                    self.feeds.pop(key, None)
                    feed.clear_data()
                return
            except (*ERRORS, YoutubeDLError) as exc:
                last_err = exc
                first_err = first_err or exc
                self.links.pop(key, None)
                if feed.cancel.is_set():
                    raise
                feed.restart()
        raise DownloadError(f"No full version found. First error: {first_err}. Last: {last_err}")

    def _feed_for(self, track: Track, background: bool = False) -> Feed:
        key = track_hash(track.uid)
        feed = self.feeds.get(key)
        if feed and not feed.error and not feed.cancel.is_set() and (feed.local_path or feed.size() or not feed.done):
            feed.background = feed.background and background
            return feed
        feed = self.feeds[key] = Feed()
        feed.background = background
        cached = self.cache.has_audio(track.uid, track.video_id)

        def worker():
            try:
                if track.path:
                    feed.local_path = track.path
                    feed.meta["duration"] = track.duration
                    feed.done = True
                    return
                if cached:
                    saved = self.cache.get_audio(track.uid, track.video_id)
                    if saved:
                        feed.from_cache = True
                        feed.meta.update(saved[1])
                        feed.append(saved[0])
                        feed.done = True
                        return
                if track.url:
                    self._grab(track.url, None, feed)
                    feed.meta["duration"] = track.duration
                    feed.done = True
                    return
                self._download(track, feed)
                self.dead.pop(key, None)
            except Exception as exc:
                yt_err = _ytdlp_cache[2] if _ytdlp_cache else ()
                if not isinstance(exc, (*ERRORS, yt_err) if isinstance(yt_err, type) else ERRORS):
                    raise
                with feed.lock:
                    feed.error = str(exc)
                    feed.done = True
                if not feed.cancel.is_set():
                    self._mark_dead(key)
                    print(f"[Stream Error] {track.title}: {exc}")

        if track.path:
            feed.local_path = track.path
            feed.meta["duration"] = track.duration
            feed.done = True
            return feed
        if cached:
            # Serve cached/RAM audio immediately off the network pool so background downloads never stall playback
            def load_cached():
                saved = self.cache.get_audio(track.uid, track.video_id)
                if saved:
                    feed.from_cache = True
                    feed.meta.update(saved[1])
                    feed.append(saved[0])
                    feed.done = True
                    return
                self._spawn_net(worker)
            threading.Thread(target=load_cached, daemon=True).start()
            return feed
        self._spawn_net(worker)
        return feed

    def _decoder_for(self, track: Track) -> Decoder:
        key = track_hash(track.uid)
        dec = self.kept
        if not dec or dec.key != key or dec.feed.error or dec.feed.cancel.is_set() or dec.stop.is_set():
            if dec:
                dec.close()
            dec = self.kept = Decoder(self._feed_for(track), key)
        dec.feed.background = False
        return dec

    def _discard(self, key: str):
        feed = self.feeds.pop(key, None)
        if feed:
            feed.cancel.set()
        if self.kept and self.kept.key == key:
            self.kept.close()
            self.kept = None
        self.links.pop(key, None)

    def _cancel_feed(self, key: str):
        feed = self.feeds.pop(key, None)
        if feed and not feed.done:
            feed.cancel.set()

    def _drop_unused(self, keep: str):
        held = self.kept.key if self.kept else ""
        for key, feed in list(self.feeds.items()):
            upcoming = feed.background and not feed.done and key in self.cache.protect
            if key not in (keep, self.pinned) and not upcoming and (not feed.done or key != held):
                self._cancel_feed(key)
        if self.kept and self.kept.feed.cancel.is_set():
            self.kept.close()
            self.kept = None

    def _upcoming(self) -> list[Track]:
        """Songs to pre-cache, nearest first."""
        count = len(self.playlist)
        reach = {"Data Saver": 1, "Aggressive": count,
                 "Custom": int(self.pref("cache_ahead"))}[self.cache.level]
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
        # look again only when something it depends on changes, or every two seconds for retries
        seen = (self.list_ver, self.current_index, self.state != "stopped", self.pinned, self.cache.changes,
                self.cache.level, self.cache.disk, self.cache.ram_limit, self.cache.disk_limit, len(self.feeds),
                bool(self.decoder and self.decoder.feed.done), self.pref("precache_on"),
                self.pref("cache_ahead"), self.pref("block_explicit"))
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
            # Stop when the next song would not fit, or it would be evicted and fetched again forever.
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

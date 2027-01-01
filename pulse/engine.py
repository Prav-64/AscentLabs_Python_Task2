import ctypes
import logging
import os
import socket
import subprocess
import threading
import time
from dataclasses import asdict
from urllib.parse import parse_qs, urlparse

from PySide6.QtCore import QTimer

from pulse import signin, vault
from pulse.audio import Stretch
from pulse.config import EQ_PRESETS, MEDIA_VKS, NO_ACCELERATION, OLD_NO_ACCELERATION
from pulse.devices import outputs
from pulse.library import Track, clean_tracks, find_same, free_name, find_track, shuffle_tracks, sort_tracks, save_tracks, rename_list, add_list, read_lists, put_lists, flush_lists
from pulse.library import FAVOURITES
from pulse.localfiles import AUDIO_TYPES, copy_audio, location_of, read_playlist, safe_name, track_from_file, write_m3u, write_titles
from pulse.links import SPOTIFY_HOST, is_youtube_list, normalize_link, share_url, spotify_title, tracks_from_info
from pulse.playback import Playback
from pulse.stats import Stats
from pulse.sync import Sync
from pulse.util import has_artist, resample_curve, is_explicit_item, parse_duration, track_hash, write_json
from pulse.util import ERRORS

log = logging.getLogger(__name__)

class Engine(Playback):
    eq_changed = None

    def __init__(self):
        self._favourites = None
        super().__init__()
        self.stats = Stats()
        saved = str(self.prefs.get("last", ""))
        last = next((i for i, t in enumerate(self.playlist) if t.uid == saved), find_track(self.playlist, saved))
        if last >= 0:
            self.current_index, self.resume = last, float(self.prefs.get("pos", 0))
        saved_eq = self.prefs.get("eq")
        if isinstance(saved_eq, list) and len(saved_eq) >= 3:
            Stretch.set_eq(resample_curve([float(g) for g in saved_eq], min(10, len(saved_eq))))
        old_style = self.prefs.get("viz_style", "Bars" if self.prefs.get("viz") else "Off")
        if old_style == "Aura":
            self.prefs["aura"] = True
        if "viz_on" not in self.prefs:
            self.prefs["viz_on"] = old_style not in ("Off", "Aura")
        if old_style == "Crazy Bars":
            self.prefs["viz_style"] = "Bars"
        elif old_style == "Wave":
            self.prefs["viz_style"] = "Ribbon"
        elif old_style in ("Off", "Aura"):
            self.prefs["viz_style"] = "Bars"
        if self.prefs.get("aura_mode") == "Both":
            self.prefs["aura_mode"] = "Cover"
        if "radius" in self.prefs:
            self.prefs["radius"] = max(5, min(25, float(self.prefs["radius"])))
        if self.prefs.get("surface") in ("Mica", "Acrylic"):
            self.prefs["surface"] = "Frosted"
        if self.prefs.get("fx_quality") == "Balanced":
            self.prefs["fx_quality"] = "Medium"
        self._media_prev = dict.fromkeys(MEDIA_VKS, False)
        self.key_state = ctypes.WinDLL("user32").GetAsyncKeyState if os.name == "nt" else None
        for song in self.playlist[:12]:
            self.fetch_cover(song.uid, song.thumb)
        threading.Thread(target=self._enrich_explicit_loop, daemon=True).start()
        self._queue_changed = self._closed = False
        self.shuffled = False
        self._unshuffled: list[Track] | None = None
        self.radio_artist = ""
        self._before_radio = None
        self._radio_preexisting: set[str] = set()
        self._radio_saved = False
        self.timers = []
        vault.migrate()
        if self.prefs.get("output"):
            found = outputs()
            saved = self.prefs["output"]
            if saved not in found:
                saved = self.prefs["output"] = next((n for n in found if n.startswith(saved)), saved)
            self.player.reopen(found.get(saved))
        for key in ("vol_curve", "anim_ease", "anim_overlay", "anim_pulse", "precache"):
            self.prefs.pop(key, None)
        if self.prefs.get("render") in (OLD_NO_ACCELERATION, "Software"):
            self.prefs["render"] = NO_ACCELERATION
        self.sync = Sync(self)
        jobs = [(150, self.tick), (100, self.sync.pump)]
        if self.bridge.active or self.key_state:
            jobs.append((75, self._poll_media_keys))
        for interval, job in jobs:
            timer = QTimer()
            timer.timeout.connect(job)
            timer.start(interval)
            self.timers.append(timer)

    def tick(self):
        if not self.sync.follower:
            super().tick()
            self.stats.listen(self.state == "playing", self._play_seq, self.prefs.get("list_name"),
                              self.current(), self.duration)

    def set_resume(self, sec: float):
        self.resume = sec

    def clear_cache(self):
        self.cache.clear()
        self.list_ver += 1
        self.links.clear()
        self.notify("Cleared cache")

    def save_playlist(self):
        self.list_ver += 1
        if self.radio_artist:
            return
        self._queue_changed = True
        source = self._unshuffled if self.shuffled and self._unshuffled is not None else self.playlist
        save_tracks(source, self.prefs["list_name"])

    def _saved_track_hashes(self) -> set[str]:
        hashes: set[str] = set()
        for songs in self.lists().values():
            for item in songs:
                uid = item.get("uid") or Track(item.get("title", ""), item.get("artist", "")).uid
                hashes.add(track_hash(uid))
        return hashes

    def _free_radio_cache(self) -> int:
        if not self.radio_artist or self._radio_saved or not hasattr(self, "cache"):
            return 0
        protected = self._radio_preexisting | self._saved_track_hashes()
        freed = 0
        for song in self.playlist:
            k = track_hash(song.uid)
            if k in protected:
                continue
            self.cache.forget(song.uid, song.thumb)
            freed += 1
        return freed

    def start_artist_radio(self, name: str, items: list[dict]):
        wanted = name.strip()
        strict = [self.track_from(it) for it in items if has_artist(it.get("artist", ""), wanted)]
        if not strict:
            self.notify(f"No songs found featuring {wanted}.")
            return
        if not self.radio_artist:
            self._store_list()
            self._before_radio = (self.prefs.get("list_name", "My queue"), list(self.playlist), self.current_index, self.shuffled, self._unshuffled)
            if hasattr(self, "cache"):
                with self.cache.lock:
                    self._radio_preexisting = set(self.cache.audio_keys) | set(self.cache.disk_index) | set(self.cache.ram)
        elif not self._radio_saved:
            self._free_radio_cache()
        shuffle_tracks(strict)
        self.radio_artist = wanted
        self._radio_saved = False
        self.shuffled = False
        self._unshuffled = None
        self.playlist = strict
        self.current_index = 0
        self.resume = 0.0
        self.list_ver += 1
        for song in self.playlist[:8]:
            self.fetch_cover(song.uid, song.thumb)
        self.play_song(0)
        self.notify(f"Started {wanted} radio ({len(strict)} songs)")

    def save_artist_radio(self, name: str = "") -> str:
        if not self.radio_artist:
            return ""
        wanted = name.strip() or f"{self.radio_artist} Radio"
        saved_name = add_list(wanted, [asdict(t) for t in self.playlist])
        self._radio_saved = True
        self.list_ver += 1
        self.notify(f"Saved '{saved_name}' ({len(self.playlist)} songs)")
        return saved_name

    def stop_artist_radio(self):
        if not self.radio_artist or not self._before_radio:
            return
        self.stop()
        freed = self._free_radio_cache()
        name, tracks, idx, shuffled, unshuffled = self._before_radio
        self.radio_artist = ""
        self._before_radio = None
        self._radio_preexisting = set()
        self._radio_saved = False
        self.prefs["list_name"] = name
        self.playlist = tracks
        self.current_index = max(-1, min(idx, len(tracks) - 1))
        self.shuffled = shuffled
        self._unshuffled = unshuffled
        self.resume = 0.0
        self.list_ver += 1
        note = f" · freed {freed} cached song{'s' if freed != 1 else ''}" if freed else ""
        self.notify(f"Back to '{name}'{note}")

    def _media_action(self, name: str):
        # Every window sees the media keys, so only the one playing acts on them.
        if self.sync.follower:
            return
        group = "toggle" if name in ("play", "pause", "toggle") else name
        now = time.monotonic()
        if now - self.media_last.get(group, 0.0) < 0.32:
            return
        self.media_last[group] = now
        if name == "toggle":
            self.toggle_play()
        elif name == "play":
            if self.state in ("paused", "stopped"):
                self.toggle_play()
        elif name == "pause":
            if self.state in ("playing", "loading"):
                self.toggle_play()
        else:
            {"next": self.play_next, "prev": self.play_prev, "stop": self.stop}[name]()

    def _poll_media_keys(self):
        while not self.media_events.empty():
            self._media_action(self.media_events.get())
        if self.bridge.active or not self.key_state:
            return
        for vk, name in zip(MEDIA_VKS, ("toggle", "next", "prev", "stop"), strict=True):
            down = bool(self.key_state(vk) & 0x8000)
            if down and not self._media_prev[vk]:
                self._media_action(name)
            self._media_prev[vk] = down

    def commit_track(self, item: dict, play_now: bool = False):
        track = self.track_from(item)
        if play_now and self.blocked(track):
            self.notify("Explicit songs are blocked in Settings.")
            return
        found = find_same(self.playlist, track)
        if found >= 0:
            if play_now:
                self.play_song(found)
            else:
                self.notify(f"'{track.title}' — {track.artist} is already in the playlist.")
            return
        if track.explicit:
            self.explicit_map[track_hash(track.uid)] = True
        self.playlist.append(track)
        if self._unshuffled is not None:
            self._unshuffled.append(track)
        self.current_index = max(self.current_index, 0)
        self.save_playlist()
        self.notify(f"Added '{track.title}' — {track.artist}")
        if track.thumb:
            self.fetch_cover(track.uid, track.thumb)
        if play_now:
            self.play_song(len(self.playlist) - 1)

    def queue_next(self, item: dict):
        track = self.track_from(item)
        i = find_same(self.playlist, track)
        if i < 0:
            self.commit_track(item)
            i = find_same(self.playlist, track)
        cur = self.current_index
        if i >= 0 and i != cur:
            self.move_to(i, cur + 1 if i > cur else cur)
        self.notify(f"Playing next: '{track.title}'")

    def refresh_audio(self, name=None):
        if name is not None:
            self.prefs["output"] = name
        position, active = self.elapsed(), self.state != "stopped"
        self.player.reopen(outputs().get(self.prefs.get("output", "")))
        if active:
            self.seek_to(position)
        self.list_ver += 1

    def repair_current(self):
        track = self.current()
        if not track:
            return

        def apply():
            if self.current() is not track:
                return
            position, active = self.elapsed(), self.state != "stopped"
            if active:
                self.stop()
            self._discard(track_hash(track.uid))
            self.cache.forget(track.uid, track.thumb)
            self.fetch_cover(track.uid, track.thumb)
            if active:
                self.play_song(self.current_index, at=position)
            self.list_ver += 1
            self.notify("Reloading this song...")

        def check():
            try:
                socket.create_connection(("www.youtube.com", 443), 3).close()
            except OSError:
                self.notify("Offline: kept the cached copy.")
                return
            self.root.after(0, apply)

        threading.Thread(target=check, daemon=True).start()

    def add_song(self, query: str):
        if not query:
            self.notify("Enter a song title or playlist link first.")
            return
        self.notify(f"Finding closest match for '{query}'...")

        def worker():
            best = self._pick_closest(query, self.search_tracks(query, limit=5)) or {"title": query}
            self.root.after(0, self.commit_track, best)

        threading.Thread(target=worker, daemon=True).start()

    def apply_eq_preset(self, name: str) -> str | None:
        match = next((k for k in EQ_PRESETS if k.casefold() == name.strip().casefold()), None)
        if not match:
            return None
        gains = resample_curve(EQ_PRESETS[match], max(5, min(10, len(Stretch.eq))))
        Stretch.set_eq(gains)
        self.prefs["eq"] = list(gains)
        self.prefs["eq_preset"] = match
        if self.state != "stopped":
            self.player.reload_dsp()
        self.pref_ver += 1
        self.save_prefs()
        self.notify(f"EQ preset: {match}")
        return match

    def remove_song(self, query: str, selected: int = -1) -> bool:
        index = find_track(self.playlist, query) if query else selected
        if not 0 <= index < len(self.playlist):
            self.notify(f"Song not found: '{query}'" if query else "Type or select a song to remove.")
            return False
        if index == self.current_index:
            self.stop()
            self.resume = 0.0
        elif index < self.current_index:
            self.current_index -= 1
        song = self.playlist.pop(index)
        if self._unshuffled is not None:
            self._unshuffled = [t for t in self._unshuffled if t is not song]
        self.current_index = min(self.current_index, len(self.playlist) - 1)
        self.save_playlist()
        self.notify(f"Removed '{song.title}'")
        return True

    def _reselect(self, active):
        self.current_index = next((i for i, song in enumerate(self.playlist) if song is active), 0)
        self.save_playlist()

    def reorder(self, mode: str, order: int = 0):
        if len(self.playlist) < 2:
            self.notify("Need at least 2 tracks to reorder.")
            return
        active = self.current()
        if mode == "shuffle":
            if self.shuffled and self._unshuffled is not None:
                self.playlist = list(self._unshuffled)
                self._unshuffled = None
                self.shuffled = False
                self._reselect(active)
                self.notify("Queue unshuffled — original order restored")
            else:
                self._unshuffled = list(self.playlist)
                shuffle_tracks(self.playlist)
                self.shuffled = True
                self._reselect(active)
                self.notify("Queue shuffled — saved playlist unchanged")
        else:
            self.shuffled = False
            self._unshuffled = None
            sort_tracks(self.playlist, order)
            self._reselect(active)
            self.notify("Sorted: " + ("A–Z", "Z–A", "shortest first", "longest first")[order])

    def move_track(self, i: int, delta: int):
        j = i + delta
        if 0 <= i < len(self.playlist) and 0 <= j < len(self.playlist):
            active = self.current()
            self.playlist[i], self.playlist[j] = self.playlist[j], self.playlist[i]
            self._reselect(active)

    def move_to(self, a: int, b: int):
        if a != b and 0 <= a < len(self.playlist) and 0 <= b < len(self.playlist):
            active = self.current()
            self.playlist.insert(b, self.playlist.pop(a))
            self._reselect(active)

    def import_yt(self, raw: str, name: str | None = None, play: bool = False):
        if not raw:
            self.notify("Paste a public playlist link first.")
            return
        pid = parse_qs(urlparse(raw).query or raw).get("list", [raw])[0]
        self.notify("Importing playlist...")

        def worker():
            from ytmusicapi.exceptions import YTMusicError
            try:
                parsed = []
                data = self._yt().get_playlist(pid, limit=None)
                for t in data.get("tracks", []):
                    title = str(t.get("title") or "").strip()
                    if not title:
                        continue
                    artists = ", ".join(a["name"] for a in (t.get("artists") or []) if isinstance(a, dict) and a.get("name"))
                    thumbs = t.get("thumbnails") or []
                    exp = is_explicit_item(t) or bool(self.explicit_map.get(track_hash(Track(title, artists).uid), False))
                    parsed.append(Track(
                        title=title,
                        artist=artists or "Unknown Artist",
                        duration=parse_duration(t.get("duration_seconds") or t.get("duration")),
                        video_id=str(t.get("videoId") or ""),
                        explicit=exp,
                        thumb=thumbs[-1]["url"] if isinstance(thumbs, list) and thumbs else "",
                    ))
                if name is None:
                    self.root.after(0, self._finish_import, parsed)
                else:
                    title = name or str(data.get("title") or "").strip() or "Imported playlist"
                    self.root.after(0, self._finish_named, parsed, title, play)
            except (*ERRORS, YTMusicError):
                self.root.after(0, self.notify, "Import failed. Ensure playlist is Public or Unlisted.")

        threading.Thread(target=worker, daemon=True).start()

    def _finish_import(self, tracks: list[Track]):
        seen, added = {t.uid.lower() for t in self.playlist}, 0
        for song in tracks:
            if song.uid.lower() not in seen:
                self.playlist.append(song)
                if self._unshuffled is not None:
                    self._unshuffled.append(song)
                seen.add(song.uid.lower())
                added += 1
                self.fetch_cover(song.uid, song.thumb)
        if added:
            self.current_index = max(self.current_index, 0)
        self.save_playlist()
        self.notify(f"Imported {added} new track{'s' if added != 1 else ''}")

    def _finish_named(self, tracks: list[Track], name: str, play: bool):
        if not tracks:
            self.notify("That link has no playable songs.")
            return
        if name == self.prefs.get("list_name"):
            self._finish_import(tracks)
        else:
            data = self.lists()
            songs = data.get(name, [])
            seen = {Track(s["title"], s.get("artist", "")).uid.lower() for s in songs}
            for track in tracks:
                if track.uid.lower() not in seen:
                    seen.add(track.uid.lower())
                    songs.append(asdict(track))
            data[name] = songs
            put_lists(data)
            self.list_ver += 1
            if self.state != "stopped":
                self.notify(f"Saved '{name}' ({len(songs)} songs). Open it from Playlists.")
                return
            self.playlist_op("load", name)
            self.notify(f"Imported '{name}' ({len(songs)} songs)")
        if play:
            self.play_song(max(0, self.current_index))

    def open_list(self, name: str, index: int = -1):
        if name != self.prefs.get("list_name"):
            if name not in self.lists():
                self.notify(f"No playlist called '{name}'")
                return
            self.playlist_op("load", name)
        if index >= 0:
            self.play_song(index)

    def shutdown(self):
        if self._closed:
            return
        self._closed = True
        self._play_seq += 1

        def queue():
            if self._queue_changed:
                self.save_playlist()

        def close_media():
            with self._seq_lock:
                dec, self.decoder = self.decoder, None
            if dec:
                dec.close()
            if self.kept:
                self.kept.close()
                self.kept = None

        def shutdown_pools():
            for pool in (self.net_pool, self.search_pool, self.lyrics_pool, self.related_pool, self.probe_pool,
                         self.art_pool, self.audio_pool):
                pool.shutdown(wait=False, cancel_futures=True)
            self.io_pool.shutdown(wait=True)

        def clear():
            if self.radio_artist and not self._radio_saved:
                self._free_radio_cache()
            if self.cache.disk and self.pref("clear_on_exit") and not (self.sync.follower or self.sync.peers):
                self.cache.clear(audio_only=True)

        steps = [timer.stop for timer in self.timers]
        steps += [self.stop_event.set]
        steps += [feed.cancel.set for feed in list(self.feeds.values())]
        steps += [close_media, self.player.shutdown, self.sync.close]
        steps += [lambda: self.save_prefs(force=True), self.stats.save, queue, flush_lists, self.save_explicit_map]
        steps += [shutdown_pools, signin.cancel, clear]
        for step in steps:
            try:
                step()
            except Exception:
                log.exception("shutdown step failed")

    @staticmethod
    def lists() -> dict:
        return read_lists()

    def _store_list(self):
        if self.radio_artist:
            return
        source = self._unshuffled if self.shuffled and self._unshuffled is not None else self.playlist
        save_tracks(source, self.prefs["list_name"])

    def _open_list(self, name, data):
        self.stop()
        self._free_radio_cache()
        self.radio_artist = ""
        self._before_radio = None
        self._radio_preexisting = set()
        self._radio_saved = False
        self.shuffled = False
        self._unshuffled = None
        loaded = []
        for item in data.get(name, []):
            tr = Track(**item)
            if self.explicit_map.get(track_hash(tr.uid)):
                tr.explicit = True
            loaded.append(tr)
        self.playlist = loaded
        self.current_index, self.resume = (0 if self.playlist else -1), 0.0
        self.prefs["list_name"] = name
        self.save_playlist()
        self._store_list()
        for s in self.playlist[:12]:
            self.fetch_cover(s.uid, s.thumb)

    def _lists_changed(self, message):
        self._favourites = None
        self.list_ver += 1
        self.pref_ver += 1
        self.save_prefs()
        self.notify(message)

    def rename_list(self, old, new):
        new = new.strip()
        if not new or new == old:
            return
        self._store_list()
        if not rename_list(old, new):
            self.notify("That name already exists.")
            return
        if self.prefs["list_name"] == old:
            self.prefs["list_name"] = new
        self._lists_changed(f"Renamed to '{new}'")

    def duplicate_list(self, name):
        self._store_list()
        copy = add_list(f"{name} copy", self.lists().get(name, []))
        self._lists_changed(f"Made '{copy}'")

    def export_list(self, name, path):
        self._store_list()
        try:
            write_json(path, {"name": name, "tracks": self.lists().get(name, [])})
            self.notify(f"Exported '{name}'")
        except OSError:
            self.notify("Could not export the playlist")

    def share_text(self, name):
        self._store_list()
        lines = []
        for song in self.lists().get(name, []):
            link = share_url(song) or (location_of(song) if not song.get("path") else "")
            lines.append(f"{song['title']} - {song['artist']}  {link}".rstrip())
        return "\n".join(lines)

    def import_link(self, link, name=None):
        normalized = normalize_link(link)
        if not normalized:
            self.notify("Paste a valid YouTube, Spotify, SoundCloud or audio link.")
            return
        if is_youtube_list(normalized):
            self.import_yt(normalized, name)
            return
        if SPOTIFY_HOST in normalized:
            self._add_spotify(normalized)
            return
        self.notify("Reading the link...")

        def work():
            from yt_dlp.utils import YoutubeDLError
            try:
                options = {**self._ydl_options(None), "noplaylist": False, "extract_flat": "in_playlist"}
                title, tracks = tracks_from_info(self._extract(options, normalized), normalized)
            except (*ERRORS, YoutubeDLError):
                self.root.after(0, self.notify, "That link can't be played")
                return
            if not tracks:
                self.root.after(0, self.notify, "No playable audio at that link. Live streams are not supported.")
            elif name is None:
                self.root.after(0, self._finish_import, tracks)
            else:
                self.root.after(0, self._finish_named, tracks, name or title, False)

        threading.Thread(target=work, daemon=True).start()

    def _add_spotify(self, link):
        def work():
            try:
                self.root.after(0, self.add_song, spotify_title(link))
            except ValueError as err:
                self.root.after(0, self.notify, str(err))
            except (OSError, KeyError):
                self.root.after(0, self.notify, "Could not read that Spotify link.")

        threading.Thread(target=work, daemon=True).start()

    def is_favourite(self, track):
        if self._favourites is None:
            self._favourites = {song["uid"] for song in self.lists().get(FAVOURITES, [])}
        return bool(track) and track.uid in self._favourites

    def toggle_favourite(self):
        track = self.current()
        if not track:
            return
        self._store_list()
        songs = clean_tracks(self.lists().get(FAVOURITES, []))
        kept = [song for song in songs if song.uid != track.uid]
        added = len(kept) == len(songs)
        if added:
            kept.append(track)
        if self.prefs["list_name"] == FAVOURITES and not self.radio_artist:
            if added:
                self.playlist.append(track)
                if self._unshuffled is not None:
                    self._unshuffled.append(track)
            else:
                # Filter by uid instead of list.remove(track) so reloaded copies never raise ValueError
                removed = [i for i, t in enumerate(self.playlist) if t.uid == track.uid]
                self.playlist = [t for t in self.playlist if t.uid != track.uid]
                if self._unshuffled is not None:
                    self._unshuffled = [t for t in self._unshuffled if t.uid != track.uid]
                if any(i < self.current_index for i in removed):
                    self.current_index -= sum(1 for i in removed if i < self.current_index)
                self.current_index = min(self.current_index, len(self.playlist) - 1)
        save_tracks(kept, FAVOURITES)
        self._favourites = None
        self._lists_changed("Added to Favourites" if added else "Removed from Favourites")

    def add_files(self, paths, play=False):
        paths = [path for path in paths if path.lower().endswith(AUDIO_TYPES)]
        if not paths:
            self.notify("No audio files found")
            return

        def finish(tracks):
            self._finish_import(tracks)
            if play:
                first = tracks[0].uid.lower()
                self.play_song(next(i for i, song in enumerate(self.playlist) if song.uid.lower() == first))

        def work():
            self.root.after(0, finish, [track_from_file(path) for path in paths])

        threading.Thread(target=work, daemon=True).start()

    def import_file(self, path):
        try:
            name, tracks = read_playlist(path)
        except (OSError, ValueError):
            self.notify("Could not read that file")
            return
        if not tracks:
            self.notify("No songs in that file")
            return
        self._store_list()
        self._finish_named(tracks, free_name(name, self.lists()), False)

    def export_as(self, name, kind, target):
        self._store_list()
        songs = self.lists().get(name, [])

        def work():
            try:
                if kind == "titles":
                    write_titles(songs, target)
                    message = f"Exported {len(songs)} titles"
                elif kind == "m3u":
                    write_m3u([(song, location_of(song)) for song in songs if location_of(song)], target)
                    message = f"Exported '{name}' as M3U"
                else:
                    copied = copy_audio(songs, os.path.join(target, safe_name(name)), kind == "mp3")
                    message = (f"Saved {copied} of your own files. Streamed songs are not saved." if copied
                               else "No files of yours here. Streamed songs can't be saved as audio.")
            except (OSError, subprocess.CalledProcessError):
                message = "Could not export the playlist"
            self.root.after(0, self.notify, message)

        threading.Thread(target=work, daemon=True).start()

    def playlist_op(self, op, name):
        name = name.strip()
        if not name:
            self.notify("Type a playlist name first.")
            return
        if op not in ("delete", "new", "save") and name == self.prefs.get("list_name"):
            self.notify(f"'{name}' is already open")
            return
        self._store_list()
        data = self.lists()
        if op == "delete":
            data.pop(name, None)
            put_lists(data)
            if self.prefs["list_name"] == name:
                self._open_list(next(iter(data), "My queue"), data)
        elif op == "new" and name in data:
            self.notify("That name already exists.")
            return
        elif op == "save":
            self.prefs["list_name"] = name
            self._store_list()
        else:
            self._open_list(name, data)
        self.list_ver += 1
        self.pref_ver += 1
        self.save_prefs()
        self.notify(f"{op.title()}: {name}")

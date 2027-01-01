"""Playlist, import/export, and favourites operations mixin for pulse.engine.Engine."""
import os
import subprocess
import threading
from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from pulse.library import (
    FAVOURITES, Track, add_list, clean_tracks, free_name, put_lists, read_lists, rename_list, save_tracks, shuffle_tracks,
)
from pulse.links import SPOTIFY_HOST, is_youtube_list, normalize_link, share_url, spotify_title, tracks_from_info
from pulse.localfiles import AUDIO_TYPES, copy_audio, location_of, read_playlist, safe_name, track_from_file, write_m3u, write_titles
from pulse.util import ERRORS, has_artist, track_hash, write_json


class EngineListsMixin:
    if TYPE_CHECKING:
        radio_artist: str
        _radio_saved: bool
        _before_radio: Any
        _radio_preexisting: set[str]
        shuffled: bool
        _unshuffled: list[Track] | None
        playlist: list[Track]
        current_index: int
        resume: float
        prefs: dict[str, Any]
        explicit_map: dict[str, bool]
        list_ver: int
        pref_ver: int
        _favourites: set[str] | None
        root: Any

        def stop(self) -> None: ...
        def save_playlist(self) -> None: ...
        def save_prefs(self, force: bool = False) -> None: ...
        def fetch_cover(self, uid: str, thumb: str) -> None: ...
        def notify(self, msg: str) -> None: ...
        def _ydl_options(self, ext_args: Any) -> dict: ...
        def _extract(self, opts: dict, target: str, download: bool = False) -> Any: ...
        def import_yt(self, raw: str, name: str | None = None, play: bool = False) -> None: ...
        def _finish_import(self, tracks: list[Track]) -> None: ...
        def _finish_named(self, tracks: list[Track], name: str, play: bool) -> None: ...
        def add_song(self, query: str) -> None: ...
        def current(self) -> Track | None: ...
        def play_song(self, idx: int, at: float = 0.0, paused: bool = False, step: int = 1) -> None: ...
        def track_from(self, item: dict) -> Track: ...
        cache: Any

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

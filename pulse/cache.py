import logging
import io
import json
import os
import threading
import time
import re
from collections import OrderedDict

from PIL import Image

from pulse.config import EXPLICIT_CACHE_PATH, GENERIC_ARTISTS, PREFS_PATH, YTDLP_CACHE
from pulse.theme import extract_seed_color
from pulse.util import artist_parts, number, track_hash
from pulse.util import ERRORS

log = logging.getLogger(__name__)

EXTRAS_RE = re.compile(r"\s*[\(\[][^\)\]]*\b(?:official|audio|video|lyrics?|visuali[sz]er|feat|ft)\b[^\)\]]*[\)\]]", re.IGNORECASE)


class Cache:
    MAX_COVERS_RAM = 200
    MAX_LYRICS_RAM = 200
    MAX_META_RAM = 2048

    def __init__(self, folder: str):
        self.folder = folder
        os.makedirs(folder, exist_ok=True)
        os.makedirs(YTDLP_CACHE, exist_ok=True)
        self.level = "Data Saver"
        self.disk = False
        self.ram_limit = 256 << 20
        self.disk_limit = 512 << 20
        self.protect: list[str] = []
        self.remote: set[str] | None = None
        self.ram: OrderedDict[str, tuple[bytes, dict]] = OrderedDict()
        self.ram_bytes = 0
        self.lock = threading.RLock()
        self.changes = 0
        self.on_change = None
        self.no_cover: OrderedDict[str, None] = OrderedDict()
        self.covers: OrderedDict[str, bytes] = OrderedDict()
        self.lyrics: OrderedDict[str, dict] = OrderedDict()
        self.seeds: OrderedDict[str, tuple[int, int, int]] = OrderedDict()
        self.audio_keys: set[str] = set()
        self.disk_index: OrderedDict[str, tuple[float, int]] = OrderedDict()
        self.disk_audio_bytes = 0
        self.disk_cover_bytes = 0
        self.disk_total_bytes = 0
        self.by_video: dict[str, str] = {}
        self.by_name: dict[str, dict[str, str]] = {}
        self._key_meta: dict[str, tuple[str, str, str]] = {}
        self.cover_keys: set[str] = set()
        raw_audio = []
        for entry in os.scandir(folder):
            try:
                if not entry.is_file():
                    continue
                st = entry.stat()
                self.disk_total_bytes += st.st_size
                if entry.name.endswith(".audio"):
                    key = entry.name[:-6]
                    self.audio_keys.add(key)
                    raw_audio.append((st.st_mtime, key, st.st_size))
                    self.disk_audio_bytes += st.st_size
                elif entry.name.endswith(".jpg"):
                    self.cover_keys.add(entry.name[:-4])
                    self.disk_cover_bytes += st.st_size
                elif entry.name.endswith(".part") and time.time() - st.st_mtime > 60:
                    self._remove(entry.path)
                    self.disk_total_bytes = max(0, self.disk_total_bytes - st.st_size)
            except OSError:
                log.debug("ignored", exc_info=True)
        for mtime, key, size in sorted(raw_audio):
            self.disk_index[key] = (mtime, size)
        for key in self.audio_keys:
            try:
                with open(os.path.join(folder, key + ".json"), encoding="utf-8") as f:
                    self._index(key, json.load(f))
            except (OSError, ValueError):
                log.debug("ignored", exc_info=True)

    @staticmethod
    def _name(uid: str, artist: str = "") -> tuple[str, str]:
        title, bar, named = uid.rpartition("|")
        if not bar:
            title, named = uid, ""
        artist = named or artist
        if artist in GENERIC_ARTISTS:
            artist = ""
        title = " ".join(EXTRAS_RE.sub("", title).casefold().split())
        # keep all credited artists so collabs never collide with solo/instrumental versions
        return title, ",".join(artist_parts(artist))

    def _vid_ok(self, key: str, video_id: str) -> bool:
        if not video_id:
            return True
        info = self._key_meta.get(key)
        return not (info and info[0] and info[0] != video_id)

    def _index(self, key: str, meta: dict):
        if not isinstance(meta, dict):
            return
        vid = str(meta.get("video_id") or "")
        title = artist = ""
        if vid:
            self.by_video[vid] = key
        if meta.get("uid"):
            title, artist = self._name(str(meta["uid"]), str(meta.get("artist") or ""))
            self.by_name.setdefault(title, {})[artist] = key
        if vid or title:
            self._key_meta[key] = (vid, title, artist)

    def _unindex(self, key: str):
        info = self._key_meta.pop(key, None)
        if not info:
            return
        vid, title, artist = info
        if vid and self.by_video.get(vid) == key:
            self.by_video.pop(vid, None)
        if title:
            artists = self.by_name.get(title)
            if artists and artists.get(artist) == key:
                artists.pop(artist, None)
                if not artists:
                    self.by_name.pop(title, None)

    def find(self, uid: str, video_id: str = "") -> str | None:
        own = track_hash(uid)
        title, artist = self._name(uid)
        with self.lock:
            if (own in self.ram or own in self.audio_keys) and self._vid_ok(own, video_id):
                self.by_name.setdefault(title, {}).setdefault(artist, own)
                self._key_meta.setdefault(own, ("", title, artist))
                return own
            key = self.by_video.get(video_id) if video_id else None
            if key and (key in self.ram or key in self.audio_keys):
                return key
            known = {
                a: k for a, k in self.by_name.get(title, {}).items()
                if (k in self.ram or k in self.audio_keys) and self._vid_ok(k, video_id)
            }
        if artist:
            return known.get(artist)
        matches = set(known.values())
        return matches.pop() if len(matches) == 1 else None

    def _touched(self, key: str):
        self.changes += 1
        cb = self.on_change
        if cb:
            cb(key)

    def _set_disk_entry(self, key: str, mtime: float, size: int):
        old = self.disk_index.pop(key, None)
        if old:
            self.disk_audio_bytes = max(0, self.disk_audio_bytes - old[1])
            self.disk_total_bytes = max(0, self.disk_total_bytes - old[1])
        self.disk_index[key] = (mtime, size)
        self.disk_audio_bytes += size
        self.disk_total_bytes += size
        self.audio_keys.add(key)

    def _pop_disk_entry(self, key: str):
        old = self.disk_index.pop(key, None)
        if old:
            self.disk_audio_bytes = max(0, self.disk_audio_bytes - old[1])
            self.disk_total_bytes = max(0, self.disk_total_bytes - old[1])
        self.audio_keys.discard(key)

    def usage_stats(self) -> tuple[int, int, int]:
        with self.lock:
            return self.disk_audio_bytes, self.disk_cover_bytes, self.disk_total_bytes

    @staticmethod
    def _store(path: str, data: bytes) -> bool:
        part = f"{path}.{os.getpid()}.{threading.get_ident()}.part"
        try:
            with open(part, "wb") as f:
                f.write(data)
            os.replace(part, path)
            return True
        except OSError:
            return False

    @staticmethod
    def _remove(path: str):
        try:
            os.remove(path)
        except OSError:
            log.debug("ignored", exc_info=True)

    def path(self, title: str, ext: str) -> str:
        return os.path.join(self.folder, f"{track_hash(title)}.{ext}")

    def adopt(self, title: str, uid: str, artist: str):
        old, new = track_hash(title), track_hash(uid)
        if old == new or old not in self.audio_keys or new in self.audio_keys:
            return
        try:
            with open(self.path(title, "json"), encoding="utf-8") as f:
                if str(json.load(f).get("artist", "")).casefold() != artist.casefold():
                    return
            for ext in ("json", "lyrics.json", "audio"):
                if os.path.isfile(self.path(title, ext)):
                    os.replace(self.path(title, ext), self.path(uid, ext))
            self.audio_keys.discard(old)
            self.audio_keys.add(new)
            with open(self.path(uid, "json"), encoding="utf-8") as f:
                self._index(new, json.load(f))
        except (OSError, ValueError, AttributeError):
            log.debug("ignored", exc_info=True)

    def has_audio(self, uid: str, video_id: str = "") -> bool:
        if self.remote is not None:
            return track_hash(uid) in self.remote
        return self.find(uid, video_id) is not None

    def audio_size(self, key: str) -> int:
        with self.lock:
            if key in self.ram:
                return len(self.ram[key][0])
            entry = self.disk_index.get(key)
            if entry:
                return entry[1]
        return 0

    def ram_usage(self) -> tuple[int, int]:
        with self.lock:
            return len(self.ram), self.ram_bytes

    def budget(self) -> int:
        return self.disk_limit if self.disk else self.ram_limit

    @staticmethod
    def cover_key(title: str, url: str = "") -> str:
        # "hd" leaves behind the small covers saved by earlier versions
        return track_hash(f"{title}|{url}|hd" if url else title)

    def cover_path(self, title: str, url: str = "") -> str:
        return os.path.join(self.folder, f"{self.cover_key(title, url)}.jpg")

    def has_cover_file(self, title: str, url: str = "") -> bool:
        return self.cover_key(title, url) in self.cover_keys

    def forget(self, title: str, url: str = ""):
        k, ck = track_hash(title), self.cover_key(title, url)
        self.drop_audio(title)
        with self.lock:
            for store in (self.covers, self.lyrics):
                store.pop(k, None)
                store.pop(ck, None)
            self.seeds.pop(k, None)
            self.cover_keys.discard(ck)
            self.no_cover.pop(ck, None)
        self._touched(ck)
        self._remove(self.cover_path(title, url))
        self._remove(self.path(title, "lyrics.json"))

    def get_audio(self, uid: str, video_id: str = ""):
        k = self.find(uid, video_id) or track_hash(uid)
        saved = self._read(k)
        if saved and k != track_hash(uid):
            saved[1].pop("uid", None)
            if self._name(uid)[1]:
                saved[1].pop("artist", None)
            if not self._vid_ok(k, video_id):
                saved[1].pop("video_id", None)
        return saved

    def _read(self, k: str):
        with self.lock:
            if k in self.ram:
                self.ram.move_to_end(k)
                raw, meta = self.ram[k]
                return raw, dict(meta)
        ap, mp = (os.path.join(self.folder, f"{k}.{ext}") for ext in ("audio", "json"))
        if not os.path.isfile(ap):
            self.audio_keys.discard(k)
            self._touched(k)
            return None
        try:
            with open(ap, "rb") as f:
                raw = f.read()
            meta = {}
            if os.path.isfile(mp):
                with open(mp, encoding="utf-8") as f:
                    meta = json.load(f)
            if len(raw) < 4096 or not isinstance(meta, dict):
                raise ValueError("damaged cache entry")
            if "duration" in meta:
                meta["duration"] = number(meta["duration"], 180.0, 0.1)
            os.utime(ap)
            return raw, meta
        except (OSError, ValueError):
            self._drop(k)
            return None

    def put_audio(self, title: str, raw, meta: dict):
        k = track_hash(title)
        meta = {**meta, "uid": title}
        with self.lock:
            self._index(k, meta)
        if self.disk and self._save(k, raw, meta):
            with self.lock:
                old = self.ram.pop(k, None)
                if old:
                    self.ram_bytes = max(0, self.ram_bytes - len(old[0]))
            self.trim_audio()
        else:
            data = bytes(raw)
            with self.lock:
                old = self.ram.pop(k, None)
                if old:
                    self.ram_bytes = max(0, self.ram_bytes - len(old[0]))
                self.ram[k] = (data, dict(meta))
                self.ram_bytes += len(data)
                self.ram.move_to_end(k)
            self.trim_ram()
        self._touched(k)

    def _save(self, key: str, raw, meta: dict) -> bool:
        base = os.path.join(self.folder, key)
        try:
            if os.path.getsize(base + ".audio") == len(raw):
                os.utime(base + ".audio")
                with self.lock:
                    self._set_disk_entry(key, time.time(), len(raw))
                return True
        except OSError:
            log.debug("ignored", exc_info=True)
        if self._store(base + ".json", json.dumps(meta).encode()) and self._store(base + ".audio", raw):
            with self.lock:
                self._set_disk_entry(key, time.time(), len(raw))
            return True
        return False

    def flush_to_disk(self):
        with self.lock:
            entries = list(self.ram.items())
        for key, (raw, meta) in entries:
            if not self.disk:
                return
            if self._save(key, raw, meta):
                with self.lock:
                    old = self.ram.pop(key, None)
                    if old:
                        self.ram_bytes = max(0, self.ram_bytes - len(old[0]))
        self.trim_audio()

    def _evict_order(self, keys: list[str]) -> list[str]:
        rank = {key: i for i, key in enumerate(self.protect)}
        return sorted(keys, key=lambda k: (k in rank, -rank.get(k, 0)))

    def trim_ram(self):
        touched = []
        with self.lock:
            for key in self._evict_order(list(self.ram)):
                if self.ram_bytes <= self.ram_limit:
                    break
                old = self.ram.pop(key)
                self.ram_bytes = max(0, self.ram_bytes - len(old[0]))
                touched.append(key)
        for key in touched:
            self._touched(key)

    def trim_audio(self):
        if not self.disk or not self.disk_limit:
            return
        removed = []
        with self.lock:
            if self.disk_audio_bytes <= self.disk_limit:
                return
            for key in self._evict_order(list(self.disk_index)):
                if self.disk_audio_bytes <= self.disk_limit:
                    break
                self._pop_disk_entry(key)
                self._unindex(key)
                removed.append(key)
        for key in removed:
            self._remove(os.path.join(self.folder, key + ".audio"))
            self._remove(os.path.join(self.folder, key + ".json"))
            self._touched(key)

    def drop_audio(self, uid: str, video_id: str = ""):
        self._drop(self.find(uid, video_id) or track_hash(uid))

    def _drop(self, key: str):
        with self.lock:
            old = self.ram.pop(key, None)
            if old:
                self.ram_bytes = max(0, self.ram_bytes - len(old[0]))
            self._pop_disk_entry(key)
            self._unindex(key)
        for ext in ("audio", "json"):
            self._remove(os.path.join(self.folder, f"{key}.{ext}"))
        self._touched(key)

    @staticmethod
    def _shrink_cover(data: bytes) -> bytes:
        try:
            with Image.open(io.BytesIO(data)) as im:
                if im.format == "JPEG" and max(im.size) <= 400 and len(data) <= 65536:
                    return data
                rgb = im.convert("RGB")
                if max(rgb.size) > 400:
                    rgb.thumbnail((800, 800), Image.Resampling.LANCZOS)
                out = io.BytesIO()
                rgb.save(out, format="JPEG", quality=82, optimize=True)
                return out.getvalue()
        except ERRORS:
            return data

    def _put_cover_ram(self, k: str, data: bytes):
        with self.lock:
            self.covers[k] = data
            self.covers.move_to_end(k)
            while len(self.covers) > self.MAX_COVERS_RAM:
                self.covers.popitem(last=False)

    def _put_seed(self, k: str, seed: tuple[int, int, int]):
        with self.lock:
            self.seeds[k] = seed
            self.seeds.move_to_end(k)
            while len(self.seeds) > self.MAX_META_RAM:
                self.seeds.popitem(last=False)

    def _mark_no_cover(self, k: str):
        with self.lock:
            self.no_cover[k] = None
            self.no_cover.move_to_end(k)
            while len(self.no_cover) > self.MAX_META_RAM:
                self.no_cover.popitem(last=False)

    def get_cover(self, title: str, url: str = "") -> bytes | None:
        k = self.cover_key(title, url)
        with self.lock:
            if k in self.no_cover:
                return None
            if k in self.covers:
                self.covers.move_to_end(k)
                return self.covers[k]
            on_disk = k in self.cover_keys
        if on_disk:
            try:
                with open(self.cover_path(title, url), "rb") as f:
                    data = f.read()
                self._put_cover_ram(k, data)
                return data
            except OSError:
                with self.lock:
                    self.cover_keys.discard(k)
                self._touched(k)
                return None
        self._mark_no_cover(k)
        return None

    def put_cover(self, title: str, data: bytes, url: str = ""):
        k = self.cover_key(title, url)
        compact = self._shrink_cover(data)
        self._put_cover_ram(k, compact)
        self._put_seed(track_hash(title), extract_seed_color(compact, title))
        with self.lock:
            self.no_cover.pop(k, None)
        if self.disk and self._store(self.cover_path(title, url), compact):
            with self.lock:
                self.cover_keys.add(k)
                self.disk_cover_bytes += len(compact)
                self.disk_total_bytes += len(compact)
            self._touched(k)

    def get_lyrics(self, title: str) -> dict | None:
        k = track_hash(title)
        with self.lock:
            if k in self.lyrics:
                self.lyrics.move_to_end(k)
                return self.lyrics[k]
        p = self.path(title, "lyrics.json")
        if os.path.isfile(p):
            try:
                with open(p, encoding="utf-8") as f:
                    data = json.load(f)
                lines = data.get("lines", []) if isinstance(data, dict) else None
                if isinstance(lines, list) and all(
                        isinstance(x, dict) and isinstance(x.get("t"), (int, float)) and isinstance(x.get("text"), str)
                        for x in lines) and isinstance(data.get("plain", ""), str):
                    with self.lock:
                        self.lyrics[k] = data
                        self.lyrics.move_to_end(k)
                        while len(self.lyrics) > self.MAX_LYRICS_RAM:
                            self.lyrics.popitem(last=False)
                    return data
            except (OSError, ValueError):
                return None
        return None

    def put_lyrics(self, title: str, data: dict):
        k = track_hash(title)
        with self.lock:
            self.lyrics[k] = data
            self.lyrics.move_to_end(k)
            while len(self.lyrics) > self.MAX_LYRICS_RAM:
                self.lyrics.popitem(last=False)
        self._store(self.path(title, "lyrics.json"), json.dumps(data).encode())

    def get_related(self, key: str, max_age: float = 7 * 86400) -> list:
        path = self.path(key, "related.json")
        try:
            if time.time() - os.path.getmtime(path) > max_age:
                return []
            with open(path, encoding="utf-8") as f:
                rows = json.load(f)
        except (OSError, ValueError):
            return []
        return rows if isinstance(rows, list) else []

    def put_related(self, key: str, rows: list):
        self._store(self.path(key, "related.json"), json.dumps(rows).encode())

    def clear(self, audio_only: bool = False):
        self.changes += 1
        with self.lock:
            self.no_cover.clear()
            self.audio_keys.clear()
            self.disk_index.clear()
            self.disk_audio_bytes = 0
            self.by_video.clear()
            self.by_name.clear()
            self._key_meta.clear()
            self.ram.clear()
            self.ram_bytes = 0
            if not audio_only:
                self.covers.clear()
                self.cover_keys.clear()
                self.disk_cover_bytes = 0
                self.disk_total_bytes = 0
                self.lyrics.clear()
                self.seeds.clear()
        keep = {os.path.basename(PREFS_PATH), os.path.basename(EXPLICIT_CACHE_PATH)}
        for f in os.listdir(self.folder):
            p = os.path.join(self.folder, f)
            if not os.path.isfile(p) or f in keep:
                continue
            if audio_only and (not f.endswith((".audio", ".json")) or f.endswith(".lyrics.json")):
                continue
            self._remove(p)

"""Cover artwork, lyrics, and related-track sidecar storage mixin for pulse.cache.Cache."""
import io
import json
import os
import time
from typing import TYPE_CHECKING, Any

from PIL import Image

from pulse.theme import extract_seed_color
from pulse.util import ERRORS, track_hash


class CacheMetaMixin:
    if TYPE_CHECKING:
        lock: Any
        covers: Any
        seeds: Any
        no_cover: Any
        cover_keys: set[str]
        lyrics: Any
        disk: bool
        disk_cover_bytes: int
        disk_total_bytes: int
        MAX_COVERS_RAM: int
        MAX_META_RAM: int
        MAX_LYRICS_RAM: int

        def cover_key(self, title: str, url: str = "") -> str: ...
        def cover_path(self, title: str, url: str = "") -> str: ...
        def path(self, title: str, ext: str) -> str: ...
        def _store(self, path: str, data: bytes) -> bool: ...
        def _touched(self, key: str) -> None: ...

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

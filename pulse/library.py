import os
import random
import re
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from difflib import SequenceMatcher, get_close_matches

from pulse.config import DEFAULTS, GENERIC_ARTISTS, LISTS_PATH, PLAYLIST_PATH
from pulse.util import number, parse_duration, read_json, write_json

FAVOURITES = "Favourites"
YOUTUBE_ID = r"[A-Za-z0-9_-]{11}"
LISTS_LOCK = threading.RLock()

@dataclass
class Track:
    title: str
    artist: str = "Unknown Artist"
    duration: float = 0.0
    video_id: str = ""
    explicit: bool = False
    thumb: str = ""
    uid: str = ""
    path: str = ""
    url: str = ""

    def __post_init__(self):
        self.title = str(self.title).strip()
        self.artist = str(self.artist or "Unknown Artist")
        self.duration = parse_duration(self.duration) if isinstance(self.duration, str) and ":" in self.duration else number(self.duration)
        self.video_id = str(self.video_id or "")
        self.thumb = str(self.thumb or "")
        if not self.uid:
            if self.artist in GENERIC_ARTISTS:
                self.uid = self.title
            else:
                self.uid = f"{self.title}|{self.artist}"
        self.uid = str(self.uid)
        self.explicit = self.explicit is True
        if self.video_id and not re.fullmatch(YOUTUBE_ID, self.video_id):
            self.video_id, self.duration = "", 0.0


def clean_tracks(raw):
    tracks = []
    if not isinstance(raw, list):
        return tracks
    for item in raw:
        if isinstance(item, str):
            item = {"title": item}
        if not isinstance(item, dict) or not str(item.get("title") or "").strip():
            continue
        fields = {}
        for name in Track.__dataclass_fields__:
            if name in item:
                fields[name] = item[name]
        tracks.append(Track(**fields))
    return tracks

class _Store:
    """Playlists held in memory and written to disk in the background.

    Call every method except flush with LISTS_LOCK held. The stored dict and its lists
    are replaced, never edited, so the writer can serialise them without the lock.
    """

    def __init__(self):
        self.lists, self.stamp = {}, None
        self.version = self.saved = 0
        self.writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="lists")

    @staticmethod
    def _disk_stamp():
        try:
            info = os.stat(LISTS_PATH)
        except OSError:
            return None
        return LISTS_PATH, info.st_mtime_ns, info.st_size

    def read(self) -> dict:
        if self.version == self.saved:
            stamp = self._disk_stamp()
            if stamp is None or stamp != self.stamp:
                raw = read_json(LISTS_PATH, {})
                self.lists = {name: [vars(t).copy() for t in clean_tracks(songs)] for name, songs in raw.items()}
                self.stamp = stamp
        return self.lists

    def replace(self, lists: dict):
        self.lists = lists
        self.version += 1
        try:
            self.writer.submit(self._save)
        except RuntimeError:  # the interpreter is closing
            self._save()

    def _save(self):
        with LISTS_LOCK:
            lists, version = self.lists, self.version
            if version == self.saved:
                return
        write_json(LISTS_PATH, lists)
        with LISTS_LOCK:
            self.saved, self.stamp = version, self._disk_stamp()

    def flush(self):
        self.writer.submit(self._save).result()


_store = _Store()


def read_lists() -> dict:
    with LISTS_LOCK:
        return {name: songs[:] for name, songs in _store.read().items()}


def put_lists(lists: dict):
    with LISTS_LOCK:
        _store.replace({name: songs[:] for name, songs in lists.items()})


def flush_lists():
    _store.flush()


def spare_name(taken):
    name, number_ = "My queue", 2
    while name in taken:
        name, number_ = f"My queue {number_}", number_ + 1
    return name

def adopt_queue(name):
    # older versions kept the open queue in its own file
    if not os.path.isfile(PLAYLIST_PATH):
        return name
    lists = read_json(LISTS_PATH, {})
    name = name or spare_name(lists)
    lists[name] = read_json(PLAYLIST_PATH, [])
    write_json(LISTS_PATH, lists)
    if read_json(LISTS_PATH, {}).get(name) == lists[name]:
        os.replace(PLAYLIST_PATH, PLAYLIST_PATH + ".old")
    return name

def open_name(name):
    name = adopt_queue(name)
    lists = read_lists()
    if name in lists:
        return name
    if "My queue" in lists or not lists:
        return "My queue"
    return next(iter(lists))

def load_tracks(name):
    with LISTS_LOCK:
        songs = _store.read().get(name)
    if songs is None:
        tracks = [Track(title) for title in DEFAULTS]
        save_tracks(tracks, name)
        return tracks
    return [Track(**song) for song in songs]


def save_tracks(tracks, name):
    data = [vars(track).copy() for track in tracks]
    with LISTS_LOCK:
        _store.replace({**_store.read(), name: data})


def free_name(name, taken):
    spare, number_ = name, 2
    while spare in taken:
        spare, number_ = f"{name} {number_}", number_ + 1
    return spare

def rename_list(old, new):
    with LISTS_LOCK:
        lists = _store.read()
        if old not in lists or new in lists:
            return False
        # rebuilt so the playlist keeps its place
        _store.replace({new if name == old else name: songs for name, songs in lists.items()})
    return True


def add_list(name, songs):
    with LISTS_LOCK:
        lists = _store.read()
        name = free_name(name, lists)
        _store.replace({**lists, name: [vars(track).copy() for track in clean_tracks(songs)]})
    return name


def find_track(tracks, title):
    wanted = title.strip().casefold()
    for position, track in enumerate(tracks):
        if track.title.casefold() == wanted:
            return position
    return -1

def find_same(tracks, song):
    for position, track in enumerate(tracks):
        if song.video_id and track.video_id == song.video_id:
            return position
        same_title = track.title.casefold() == song.title.casefold()
        same_artist = track.artist.casefold() == song.artist.casefold()
        if same_title and same_artist:
            return position
    return -1

def shuffle_tracks(tracks):
    random.shuffle(tracks)

def title_of(track):
    return track.title.casefold()

def duration_of(track):
    return track.duration

def sort_tracks(tracks, order=0):
    reverse = order == 1 or order == 3
    if order < 2:
        tracks.sort(key=title_of, reverse=reverse)
    else:
        tracks.sort(key=duration_of, reverse=reverse)

def find_extreme(tracks, kind=0):
    """0 longest title, 1 shortest title, 2 longest song, 3 shortest song."""
    if kind < 2:
        return longest_title(tracks, kind == 1)
    timed = [i for i, track in enumerate(tracks) if track.duration > 0]
    if not timed:
        return -1
    return (max if kind == 2 else min)(timed, key=lambda i: tracks[i].duration)

def longest_title(tracks, short=False):
    best = -1
    for position, track in enumerate(tracks):
        if best == -1:
            best = position
            continue
        length = len(track.title)
        best_length = len(tracks[best].title)
        if (short and length < best_length) or (not short and length > best_length):
            best = position
    return best


def fold(text) -> str:
    text = unicodedata.normalize("NFKD", str(text or "").casefold())
    return "".join(c for c in text if not unicodedata.combining(c))


def score_match(q: str, words: list[str], title: str, artist: str) -> tuple | None:
    text = f"{title} {artist}".strip()
    n_words = len(words)
    if not n_words or not text:
        return None
    parts = None
    exact_hits = 0
    fuzzy_hits = 0
    for w in words:
        if w in text:
            exact_hits += 1
            fuzzy_hits += 1
        elif len(w) >= 3:
            if parts is None:
                parts = text.split()
            if get_close_matches(w, parts, 1, 0.75 if len(w) == 3 else 0.68):
                fuzzy_hits += 1
    if fuzzy_hits < n_words and (n_words < 2 or fuzzy_hits / n_words < 0.6):
        return None
    ratio = SequenceMatcher(None, q, title).ratio()
    return (
        q != title,
        not title.startswith(q),
        q not in title,
        exact_hits < n_words,
        fuzzy_hits < n_words,
        -round(ratio, 3),
    )


def matches(query: str, rows: list[dict], limit: int = 6) -> list[int]:
    q = fold(query).strip()
    words = q.split()
    hits = []
    for i, row in enumerate(rows):
        score = score_match(q, words, fold(row.get("title", "")), fold(row.get("artist", "")))
        if score is not None:
            hits.append((score, i))
    return [hit[-1] for hit in sorted(hits)[:limit]]

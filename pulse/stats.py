import datetime
import os
import time

from pulse.config import DATA_DIR
from pulse.util import read_json, write_json

STATS_PATH = os.path.join(DATA_DIR, "stats.json")


def spell(seconds):
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h {minutes % 60} min"


class Stats:
    def __init__(self, path=STATS_PATH):
        self.path = path
        data = read_json(path, {})
        self.days = data.get("days", {})
        self.lists = data.get("lists", {})
        self.songs = data.get("songs", {})
        self.last = self.saved = time.monotonic()
        self.turn, self.heard, self.counted = None, 0.0, False
        self.dirty = False

    def listen(self, playing, turn, name, song, length):
        now = time.monotonic()
        step, self.last = min(2.0, now - self.last), now
        if not (playing and song):
            return
        if turn != self.turn:
            self.turn, self.heard, self.counted = turn, 0.0, False
        self.heard += step
        day = datetime.date.today().isoformat()
        self.days[day] = self.days.get(day, 0) + step
        self.lists[name] = self.lists.get(name, 0) + step
        row = self.songs.setdefault(song.uid, {"title": song.title, "artist": song.artist, "plays": 0, "secs": 0})
        row["secs"] += step
        # half the song or half a minute, so skipping through a list counts nothing
        if not self.counted and self.heard >= min(30, length / 2 if length else 30):
            row["plays"] += 1
            self.counted = True
        self.dirty = True
        if now - self.saved > 60:
            self.save()

    def rename(self, old, new):
        if old in self.lists:
            self.lists[new] = self.lists.pop(old)
            self.dirty = True

    def save(self):
        if not self.dirty:
            return
        write_json(self.path, {"days": self.days, "lists": self.lists, "songs": self.songs})
        self.saved, self.dirty = time.monotonic(), False

    def reset(self):
        self.days.clear()
        self.lists.clear()
        self.songs.clear()
        self.heard, self.counted = 0.0, False
        self.dirty = False
        self.saved = self.last = time.monotonic()
        write_json(self.path, {"days": {}, "lists": {}, "songs": {}})

    def ranked(self, names, first):
        return sorted(names, key=lambda n: (n != first, -self.lists.get(n, 0)))

    def summary(self, today=None):
        today = today or datetime.date.today()
        week = [(today - datetime.timedelta(days=i)).isoformat() for i in range(7)]
        streak, day = 0, today
        if not self.days.get(day.isoformat()):
            day -= datetime.timedelta(days=1)
        while self.days.get(day.isoformat()):
            streak += 1
            day -= datetime.timedelta(days=1)
        artists = {}
        for row in self.songs.values():
            if row["artist"] != "Unknown Artist":
                artists[row["artist"]] = artists.get(row["artist"], 0) + row["secs"]
        songs = sorted((r for r in self.songs.values() if r["plays"]), key=lambda r: (-r["plays"], -r["secs"]))
        return {
            "today": spell(self.days.get(today.isoformat(), 0)),
            "week": spell(sum(self.days.get(d, 0) for d in week)),
            "total": spell(sum(self.days.values())),
            "plays": sum(r["plays"] for r in self.songs.values()),
            "streak": streak,
            "songs": [{"name": r["title"], "note": f"{r['plays']}×"} for r in songs[:12]],
            "artists": [{"name": n, "note": spell(s)} for n, s in sorted(artists.items(), key=lambda a: -a[1])[:12]],
        }

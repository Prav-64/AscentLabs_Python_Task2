import logging
import json
import random
import time
from difflib import SequenceMatcher
from typing import TYPE_CHECKING, cast
from urllib.parse import urlencode

from pulse.base import EngineBase
from pulse.config import APP_UA, EXPLICIT_CACHE_PATH
from pulse.library import Track
from pulse.lyrics import Lyrics
from pulse.util import artist_parts, clean_title, has_artist, is_explicit_item, parse_duration, safe_urlopen, track_hash, write_json
from pulse.util import ERRORS

log = logging.getLogger(__name__)

class Online(Lyrics, EngineBase):
    if TYPE_CHECKING:
        def blocked(self, track: Track) -> bool: ...

    def save_explicit_map(self):
        self.io_pool.submit(write_json, EXPLICIT_CACHE_PATH, dict(self.explicit_map))

    def _lookup_explicit(self, track: Track) -> bool:
        if track.explicit:
            return True
        base_t = clean_title(track.title)
        primary_a = track.artist.split(",")[0].strip().lower() if track.artist not in ("", "Unknown Artist", "YouTube Music") else ""
        q = f"{base_t} {primary_a}".strip() or track.title

        from ytmusicapi.exceptions import YTMusicError
        try:
            for h in (self._yt().search(q, filter="songs", limit=8) or []):
                if not is_explicit_item(h):
                    continue
                if track.video_id and h.get("videoId") == track.video_id:
                    return True
                ht = clean_title(str(h.get("title") or ""))
                ha = " ".join(a.get("name", "").lower() for a in (h.get("artists") or []) if isinstance(a, dict))
                title_ok = ht == base_t or (base_t and (base_t in ht or ht in base_t or SequenceMatcher(None, base_t, ht).ratio() >= 0.72))
                artist_ok = (not primary_a) or (primary_a in ha) or SequenceMatcher(None, primary_a, ha).ratio() >= 0.55
                if title_ok and artist_ok:
                    return True
        except (*ERRORS, YTMusicError):
            log.debug("ignored", exc_info=True)

        try:
            url = f"https://itunes.apple.com/search?{urlencode({'term': q, 'media': 'music', 'entity': 'song', 'limit': 6})}"
            with safe_urlopen(url, headers={"User-Agent": APP_UA}, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            for r in (data.get("results") or []):
                if r.get("trackExplicitness") != "explicit":
                    continue
                rt = clean_title(str(r.get("trackName") or ""))
                ra = str(r.get("artistName") or "").lower()
                title_ok = rt == base_t or (base_t and (base_t in rt or rt in base_t or SequenceMatcher(None, base_t, rt).ratio() >= 0.72))
                artist_ok = (not primary_a) or (primary_a in ra) or SequenceMatcher(None, primary_a, ra).ratio() >= 0.55
                if title_ok and artist_ok:
                    return True
        except ERRORS:
            log.debug("ignored", exc_info=True)
        return False

    def _enrich_explicit_loop(self):
        while not hasattr(self, "sync") and self.player.alive and not self.stop_event.is_set():
            self.stop_event.wait(0.2)
        RETRY_SECS = 6 * 3600
        dirty_saves = 0
        while self.player.alive and not self.stop_event.is_set():
            if self.state == "loading" or self.player.buffering() or self.sync.follower:
                self.stop_event.wait(0.5)
                continue
            target = None
            songs = list(self.playlist)
            n = len(songs)
            if n:
                start = max(0, self.current_index)
                now = time.monotonic()
                for step in range(n):
                    song = songs[(start + step) % n]
                    k = track_hash(song.uid)
                    if not self.explicit_map.get(k) and self.exp_retry_after.get(k, 0.0) <= now:
                        target = song
                        break
            if target is None:
                if dirty_saves:
                    self.save_explicit_map()
                    self.root.after(0, self.save_playlist)
                    dirty_saves = 0
                self.stop_event.wait(2.0 if self.pref("block_explicit") else 10.0)
                continue
            k = track_hash(target.uid)
            exp = self._lookup_explicit(target)
            if exp:
                self.explicit_map[k] = True
                self.exp_retry_after.pop(k, None)
                if not target.explicit:
                    target.explicit = True
                    self.list_ver += 1
                dirty_saves += 1
            else:
                self._mark_exp_retry(k, time.monotonic() + RETRY_SECS)
            if dirty_saves >= 5:
                self.save_explicit_map()
                self.root.after(0, self.save_playlist)
                dirty_saves = 0
            self.stop_event.wait(0.35 if self.pref("block_explicit") else 1.5)

    @staticmethod
    def _pick_closest(query: str, items: list[dict]) -> dict | None:
        if not items:
            return None
        q = query.strip().lower()
        return max(items, key=lambda it: max(
            SequenceMatcher(None, q, it["title"].lower()).ratio(),
            SequenceMatcher(None, q, f"{it['title']} {it['artist']}".lower()).ratio(),
        ) + (0.25 if q in it["title"].lower() else 0.0))

    def _read_tracks(self, raw_tracks: list, seen: set) -> list[dict]:
        out = []
        for t in raw_tracks:
            title, vid = str(t.get("title") or "").strip(), str(t.get("videoId") or "")
            artists = ", ".join(a["name"] for a in (t.get("artists") or []) if isinstance(a, dict) and a.get("name"))
            name = f"{title}|{artists}".lower()
            if not title or name in seen or (vid and vid in seen):
                continue
            seen.update({name, vid} if vid else {name})
            thumbs = t.get("thumbnails") or t.get("thumbnail") or []
            thumb = thumbs[-1]["url"] if isinstance(thumbs, list) and thumbs else ""
            if "googleusercontent.com" in thumb and "=" in thumb:
                thumb = thumb.split("=")[0] + "=w400-h400-l90-rj"
            exp = is_explicit_item(t) or bool(self.explicit_map.get(track_hash(Track(title, artists).uid), False))
            out.append({
                "title": title,
                "artist": artists or "Unknown Artist",
                "duration": parse_duration(t.get("length") or t.get("duration_seconds") or t.get("duration")),
                "video_id": vid,
                "explicit": exp,
                "thumb": thumb,
            })
        return out

    def artist_tracks(self, name: str) -> list[dict]:
        from ytmusicapi.exceptions import YTMusicError
        wanted = name.strip()
        if not wanted:
            return []
        seen: set = set()
        results: list[dict] = []
        try:
            yt, low = self._yt(), wanted.casefold()
            for hit in yt.search(wanted, filter="artists", limit=4) or []:
                if str(hit.get("artist", "")).replace(" - Topic", "").strip().casefold() == low and hit.get("browseId"):
                    listing = (yt.get_artist(hit["browseId"]).get("songs") or {}).get("browseId")
                    if listing:
                        results.extend(self._read_tracks(yt.get_playlist(listing, limit=None).get("tracks") or [], seen))
                    break
        except (*ERRORS, YTMusicError):
            log.debug("ignored", exc_info=True)
        # Supplement with song search to catch collaborations/features missing from artist uploads
        for item in self.search_tracks(wanted, 60):
            key = f"{item['title']}|{item['artist']}".lower()
            vid = item.get("video_id") or ""
            if key in seen or (vid and vid in seen):
                continue
            seen.update({key, vid} if vid else {key})
            results.append(item)
        return [track for track in results if has_artist(track["artist"], wanted)]

    def raw_search(self, query: str, limit: int = 20) -> list:
        from ytmusicapi.exceptions import YTMusicError
        try:
            return list(self._yt().search(query, filter="songs", limit=limit) or [])
        except (*ERRORS, YTMusicError):
            return []

    def _video_id(self, track: Track) -> str:
        if not track.video_id:
            hits = self._yt().search(track.uid.replace("|", " "), filter="songs", limit=1)
            if hits and hits[0].get("videoId"):
                track.video_id = hits[0]["videoId"]
                if is_explicit_item(hits[0]):
                    track.explicit = True
                    self.explicit_map[track_hash(track.uid)] = True
                    self.list_ver += 1
        return track.video_id

    def _radio(self, video_id: str, query: str) -> list:
        from ytmusicapi.exceptions import YTMusicError, YTMusicServerError
        try:
            return list(self._yt().get_watch_playlist(videoId=video_id, radio=True, limit=25).get("tracks") or [])
        except YTMusicServerError:
            return self.raw_search(query)
        except (*ERRORS, YTMusicError):
            return []

    def _rank_candidates(self, buckets: list[tuple[float, list[dict]]], seed: Track | None,
                         have_vids: set[str], have_keys: set[tuple[str, tuple[str, ...]]],
                         playlist_artists: set[str], diversify: bool = True) -> list[dict]:
        """Scores and deduplicates recommendation candidates without extra network calls."""
        seed_clean = clean_title(seed.title) if seed else ""
        seed_artists = set(artist_parts(seed.artist)) if seed else set()
        seed_dur = seed.duration if seed and seed.duration >= 45 else 0.0
        scored: dict[tuple[str, tuple[str, ...]], list] = {}
        seen_vids: set[str] = set()
        for weight, items in buckets:
            for rank, item in enumerate(items):
                vid = item.get("video_id") or ""
                ct = clean_title(item.get("title", ""))
                ap = artist_parts(item.get("artist", ""))
                if not ct or (vid and vid in have_vids):
                    continue
                if seed and ct == seed_clean and (not ap or not seed_artists or set(ap) & seed_artists):
                    continue
                key = (ct, ap)
                if key in have_keys or self.blocked(self.track_from(item)):
                    continue
                dur = float(item.get("duration") or 0)
                if dur and (dur < 45 or dur > 900):
                    continue
                pts = weight + max(0.0, 20 - rank) / 25.0
                if key in scored:
                    scored[key][0] += pts * 0.65
                    scored[key][2] += 1
                    continue
                if vid and vid in seen_vids:
                    continue
                if vid:
                    seen_vids.add(vid)
                overlap_seed = bool(seed_artists and (set(ap) & seed_artists))
                if overlap_seed:
                    pts += 0.35
                elif set(ap) & playlist_artists:
                    pts += 0.45
                if seed_dur and dur:
                    ratio = abs(dur - seed_dur) / seed_dur
                    if ratio <= 0.35:
                        pts += 0.25
                scored[key] = [pts, item, 1]
        ordered = sorted(scored.values(), key=lambda entry: (entry[0] + (0.6 if entry[2] > 1 else 0.0)), reverse=True)
        if not diversify:
            return [entry[1] for entry in ordered]
        # Light diversity pass keeps one artist from flooding the top slots
        artist_counts: dict[str, int] = {}
        remaining = list(ordered)
        picked: list[dict] = []
        while remaining:
            best_i = max(
                range(min(12, len(remaining))),
                key=lambda idx: remaining[idx][0] - 0.35 * max(
                    (artist_counts.get(a, 0) for a in artist_parts(remaining[idx][1]["artist"])), default=0
                ),
            )
            item = remaining.pop(best_i)[1]
            picked.append(item)
            for a in artist_parts(item["artist"]):
                artist_counts[a] = artist_counts.get(a, 0) + 1
        return picked

    def fetch_related(self, track: Track, on_partial=None) -> list[dict]:
        from ytmusicapi.exceptions import YTMusicError, YTMusicServerError
        query = f"{track.artist} {track.title}" if track.artist != "Unknown Artist" else track.title
        have_vids = {track.video_id} if track.video_id else set()
        playlist_artists = {a for s in self.playlist for a in artist_parts(s.artist)}
        buckets: list[tuple[float, list[dict]]] = []
        try:
            vid = self._video_id(track)
            if not vid:
                return []
            have_vids.add(vid)
            yt = self._yt()
            try:
                watch = yt.get_watch_playlist(videoId=vid, limit=20)
            except YTMusicServerError:
                buckets.append((1.0, self._read_tracks(self.raw_search(query, 20), set())))
                return self._rank_candidates(buckets, track, have_vids, set(), playlist_artists)
            watch_items = self._read_tracks(list(watch.get("tracks") or []), set())
            if watch_items:
                buckets.append((1.2, watch_items))
                if on_partial:
                    # Emit fast watch-playlist results immediately before the slower get_song_related call
                    fast = self._rank_candidates(buckets, track, have_vids, set(), playlist_artists)[:25]
                    if fast:
                        on_partial(fast)
            if watch.get("related"):
                rel_raw = []
                try:
                    for sec in yt.get_song_related(str(watch["related"])) or []:
                        for c in (cast(list, sec.get("contents")) if isinstance(sec.get("contents"), list) else []):
                            if isinstance(c, dict) and c.get("videoId"):
                                rel_raw.append(c)
                except (*ERRORS, YTMusicError):
                    log.debug("ignored", exc_info=True)
                rel_items = self._read_tracks(rel_raw, set())
                if rel_items:
                    buckets.append((1.0, rel_items))
            ranked = self._rank_candidates(buckets, track, have_vids, set(), playlist_artists)
            return ranked[:25]
        except (*ERRORS, YTMusicError):
            buckets.append((1.0, self._read_tracks(self.raw_search(query, 20), set())))
            return self._rank_candidates(buckets, track, have_vids, set(), playlist_artists)[:25]

    def _pick_similar(self, songs: list[Track], current: Track | None) -> dict | None:
        from ytmusicapi.exceptions import YTMusicError
        radio_artist = getattr(self, "radio_artist", "")
        have_vids = {s.video_id for s in songs if s.video_id}
        have_keys = {(clean_title(s.title), artist_parts(s.artist)) for s in songs}
        if radio_artist:
            pool = [it for it in self.artist_tracks(radio_artist)
                    if (not it.get("video_id") or it["video_id"] not in have_vids)
                    and (clean_title(it["title"]), artist_parts(it["artist"])) not in have_keys
                    and not self.blocked(self.track_from(it))]
            return random.choice(pool[:10]) if pool else None
        others = [s for s in songs if s is not current]
        seeds = ([current] if current else []) + random.sample(others, min(3, len(others)))
        playlist_artists = {a for s in songs for a in artist_parts(s.artist)}
        buckets: list[tuple[float, list[dict]]] = []
        for idx, seed in enumerate(seeds):
            try:
                vid = self._video_id(seed)
            except (*ERRORS, YTMusicError):
                log.debug("ignored", exc_info=True)
                continue
            if not vid:
                continue
            weight = 1.4 if idx == 0 else 1.0
            items = self._read_tracks(self._radio(vid, f"{seed.artist} {seed.title}"), set())
            if items:
                buckets.append((weight, items))
        ranked = self._rank_candidates(buckets, current, have_vids, have_keys, playlist_artists, diversify=True)
        return random.choice(ranked[:5]) if ranked else None

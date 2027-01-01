import logging
import json
import os
import re
import time
from typing import TYPE_CHECKING, Any
from urllib.error import HTTPError
from urllib.parse import quote, urlencode

from pulse.config import APP_UA, LYRICS_DIR, PAREN_RE
from pulse.library import Track
from pulse.race import race
from pulse.util import artist_parts, clean_title, is_explicit_item, only_links, parse_duration, parse_lrc, safe_urlopen, track_hash
from pulse.util import ERRORS

log = logging.getLogger(__name__)

GREAT_SCORE = 108.0  # good enough to show without waiting for the other sources
GOOD_SCORE = 100.0  # good enough to skip the captions fallback
SECOND_SOURCE_WAIT = 1.5  # extra seconds for a better match once synced lyrics arrive
MAX_ALTERNATE_UPLOADS = 3

_NOISE_TAG_RE = re.compile(
    r"feat|^ft|official|audio|video|lyric|from|visualiz|hd|4k|hq|radioedit|singleversion|"
    r"albumversion|originalmix|explicit|clean|bonustrack|remaster|topic|musicvideo"
)
_EDITION_TAGS = (
    "instrumental", "hindi", "tamil", "telugu", "punjabi", "bengali", "marathi", "malayalam",
    "kannada", "spanish", "remix", "slowed", "spedup", "reverb", "lofi", "acoustic", "live",
    "cover", "karaoke", "extended", "vip", "mashup", "unplugged", "nightcore", "8d",
)
_WEB_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


_INSTRUMENTAL_TITLE_RE = re.compile(r"\b(instrumental|karaoke|type\s*beat|no\s*vocals?|off\s*vocal)\b", re.I)


def is_instrumental_text(text: str) -> bool:
    s = (text or "").strip().lower()
    return s in ("♪ instrumental track", "instrumental track", "[instrumental]", "instrumental", "(instrumental)")


def looks_instrumental_title(title: str) -> bool:
    return bool(_INSTRUMENTAL_TITLE_RE.search(title or ""))


def _is_not_found(err: BaseException) -> bool:
    return isinstance(err, HTTPError) and err.code == 404


def _decode_caption_tracks(html: str) -> list[dict]:
    marker = '"captionTracks":'
    at = html.find(marker)
    if at < 0:
        return []
    start = html.find("[", at + len(marker))
    if start < 0:
        return []
    try:
        tracks, _ = json.JSONDecoder().raw_decode(html, start)
    except ValueError:
        return []
    return [t for t in tracks if isinstance(t, dict) and t.get("kind") != "asr" and t.get("baseUrl")]


def _prefer_lang(track: Track) -> str:
    text = f"{track.title} {track.artist}"
    if "hindi" in text.lower() or any("\u0900" <= c <= "\u097f" for c in text):
        return "hi"
    return "en"


class Lyrics:
    if TYPE_CHECKING:
        explicit_map: dict[str, bool]

        def _yt(self) -> Any: ...
        def raw_search(self, query: str, limit: int = 20) -> list[dict]: ...
        def save_playlist(self) -> None: ...

    @staticmethod
    def _lyrics_path(track: Track, ext: str, old: bool = False) -> str:
        full = track.title if old else f"{track.artist} - {track.title}"
        name = re.sub(r'[<>:"/\\|?*]', "", full).strip()[:180]
        return os.path.join(LYRICS_DIR, f"{name}.{ext}")

    def save_lyrics(self, track: Track, text: str):
        os.makedirs(LYRICS_DIR, exist_ok=True)
        with open(self._lyrics_path(track, "lrc" if parse_lrc(text) else "txt"), "w", encoding="utf-8") as f:
            f.write(text)
        # an older file of the other kind would be read instead of this one
        for old, ext in ((False, "lrc"), (False, "txt"), (True, "lrc"), (True, "txt")):
            path = self._lyrics_path(track, ext, old)
            if path != self._lyrics_path(track, "lrc" if parse_lrc(text) else "txt") and os.path.exists(path):
                os.remove(path)

    def delete_lyrics(self, track: Track) -> bool:
        removed = False
        for old, ext in ((False, "lrc"), (False, "txt"), (True, "lrc"), (True, "txt")):
            if old and track.artist not in ("", "Unknown Artist", "YouTube Music"):
                continue
            path = self._lyrics_path(track, ext, old)
            if os.path.exists(path):
                try:
                    os.remove(path)
                    removed = True
                except OSError:
                    log.debug("could not remove local lyrics", exc_info=True)
        return removed

    def local_lyrics(self, track: Track) -> dict | None:
        known_artist = track.artist not in ("", "Unknown Artist", "YouTube Music")
        slots = ((False, "lrc"), (False, "txt")) if known_artist else ((False, "lrc"), (False, "txt"), (True, "lrc"), (True, "txt"))
        for old, ext in slots:
            try:
                with open(self._lyrics_path(track, ext, old), encoding="utf-8-sig") as f:
                    text = f.read().strip()
            except (OSError, UnicodeError):
                log.debug("ignored", exc_info=True)
                continue
            if text and not only_links(text):
                lines = parse_lrc(text)
                return {"lines": lines, "plain": "" if lines else text, "source": "Source: local file"}
        return None

    @staticmethod
    def _query_title(title: str) -> str:
        # Remove noise tags that break exact lookups while keeping edition tags (Hindi, Slowed, Remix, etc.)
        cleaned = re.sub(
            r"\s*[\[(][^)\]]*(?:official|audio|video|lyric|music\s+video|visualizer|visualiser|hd|4k|hq|from\s+|feat\.?|ft\.?)[^)\]]*[\])]",
            "",
            title or "",
            flags=re.I,
        )
        cleaned = re.sub(r"\s+(?:feat\.?|ft\.?)\s+.*$", "", cleaned, flags=re.I)
        return re.sub(r"\s+", " ", cleaned).strip() or (title or "").strip()

    @staticmethod
    def _same_song(track: Track, title: str, artists: str, duration: float, max_diff: float = 6.0, allow_sub_artist: bool = False) -> bool:
        def split(name):
            name = re.sub(r"\s+-\s+([^-()]+)$", r" (\1)", name)  # "Song - Hindi" is "Song (Hindi)"
            tags = {re.sub(r"\W", "", t.lower()) for t in PAREN_RE.findall(name)}
            keep = {t for t in tags if t and not _NOISE_TAG_RE.search(t)}
            return clean_title(name), keep

        t_clean, t_tags = split(track.title)
        c_clean, c_tags = split(title)
        if t_clean != c_clean or t_tags != c_tags:
            return False
        dur_diff = abs(track.duration - duration) if track.duration > 10 and duration > 10 else 0.0
        if dur_diff > max_diff:
            return False
        if track.artist not in ("", "Unknown Artist", "YouTube Music"):
            ta = set(artist_parts(track.artist))
            ca = set(artist_parts(artists))
            if ta != ca:
                lead = set(artist_parts(track.artist.split(",")[0]))
                t_ed = {k for k in _EDITION_TAGS if k in "".join(t_tags) or k in track.title.lower()}
                c_ed = {k for k in _EDITION_TAGS if k in "".join(c_tags) or k in title.lower()}
                has_feat = "feat" in track.title.lower() or "ft." in track.title.lower()
                if t_ed != c_ed or not lead or not lead.issubset(ca):
                    return False
                if not (has_feat or (allow_sub_artist and ca.issubset(ta) and dur_diff <= 4.0)):
                    return False
        return True

    def _lrclib(self, path: str, params: dict) -> Any:
        url = f"https://lrclib.net/api/{path}?{urlencode(params)}"
        with safe_urlopen(url, headers={"User-Agent": APP_UA}, timeout=5.0) as reply:
            return json.loads(reply.read().decode("utf-8"))

    @staticmethod
    def _read_lrclib(data: dict) -> dict | None:
        if data.get("instrumental"):
            return {"lines": [], "plain": "♪ Instrumental track", "source": "Source: LRCLIB"}
        lines = parse_lrc(data.get("syncedLyrics") or "")
        plain = (data.get("plainLyrics") or "").strip()
        if lines or plain:
            return {"lines": lines, "plain": plain, "source": "Source: LRCLIB"}
        return None

    def _fetch_lrclib(self, track: Track) -> tuple[dict | None, bool]:
        lead = track.artist.split(",")[0].strip() if track.artist not in ("", "Unknown Artist", "YouTube Music") else ""
        q_title = self._query_title(track.title)
        base = clean_title(q_title)
        candidates: list[dict] = []
        had_error = False

        def matching(hits, max_diff=6.0, allow_sub=False) -> list[dict]:
            found = []
            for hit in hits:
                name, artists = str(hit.get("trackName") or ""), str(hit.get("artistName") or "")
                if self._same_song(track, name, artists, hit.get("duration") or 0, max_diff, allow_sub):
                    parsed = self._read_lrclib(hit)
                    if parsed:
                        found.append(parsed)
            return found

        def closest(query: dict, limit: int = 10) -> list[dict]:
            hits = self._lrclib("search", query) or []
            return sorted(hits, key=lambda h: abs((h.get("duration") or 0) - track.duration))[:limit]

        def exact(params: dict) -> list[dict]:
            found = self._read_lrclib(self._lrclib("get", params))
            return [found] if found else []

        def run(jobs: dict):
            nonlocal had_error
            results, errors, unfinished = race(
                jobs, timeout=6.5, grace=1.0,
                good=lambda found: any(self._score_lyrics(x, track) >= GREAT_SCORE for x in found),
                usable=lambda found: any(x.get("lines") for x in found),
            )
            for found in results.values():
                candidates.extend(found)
            if any(not _is_not_found(error) for error in errors.values()):
                had_error = True
            if unfinished and not any(x.get("lines") for x in candidates):
                had_error = True

        lookups = []
        for title in dict.fromkeys((track.title, q_title)):
            params = {"track_name": title, **({"artist_name": lead} if lead else {})}
            if track.duration > 10:
                lookups.append({**params, "duration": str(round(track.duration))})
            lookups.append(params)
        searches = [
            {"q": f"{q_title} {lead}".strip()},
            {"q": f"{base} {lead}".strip()},
            {"track_name": base, "artist_name": lead} if lead else {"track_name": base},
        ]
        searches = list({tuple(sorted(query.items())): query for query in searches}.values())

        # The two likeliest requests go first, so LRCLIB is not hit harder than needed.
        run({"get": lambda: exact(lookups[0]), "search": lambda: matching(closest(searches[0]))})
        if not any(x.get("lines") for x in candidates):
            jobs = {f"get{i}": lambda p=p: exact(p) for i, p in enumerate(lookups[1:])}
            jobs.update({f"search{i}": lambda q=q: matching(closest(q)) for i, q in enumerate(searches[1:])})
            run(jobs)

        if not candidates and base:
            try:
                hits = closest({"track_name": base}, 12)
                for max_diff, allow_sub in ((6.0, False), (6.0, True), (12.0, False)):
                    candidates.extend(matching(hits, max_diff, allow_sub))
                    if candidates:
                        break
            except ERRORS as err:
                if not _is_not_found(err):
                    had_error = True
                log.debug("ignored", exc_info=True)
        worded = [x for x in candidates if x.get("plain") != "♪ Instrumental track"]
        best = max(worded or candidates, key=lambda d: self._score_lyrics(d, track), default=None)
        return best, (had_error and best is None)

    def _caption_lyrics(self, vid: str, track: Track | None = None) -> tuple[dict | None, bool]:
        """Uploader-written captions via lightweight watch-page fetch."""
        headers = {"User-Agent": _WEB_UA, "Accept-Language": "en-US,en;q=0.9"}
        try:
            with safe_urlopen(f"https://www.youtube.com/watch?v={vid}", headers=headers, timeout=5.0) as reply:
                html = reply.read().decode("utf-8", "ignore")
            tracks = _decode_caption_tracks(html)
            if not tracks:
                return None, False
            want_lang = _prefer_lang(track) if track else "en"
            tracks.sort(key=lambda t: (
                not str(t.get("languageCode") or "").startswith(want_lang),
                not str(t.get("languageCode") or "").startswith("en"),
            ))
            url = str(tracks[0]["baseUrl"])
            if "fmt=" not in url:
                url += ("&" if "?" in url else "?") + "fmt=json3"
            with safe_urlopen(url, headers={"User-Agent": APP_UA}, timeout=5.0) as reply:
                events = json.loads(reply.read()).get("events") or []
        except ValueError:
            return None, False
        except ERRORS:
            return None, True
        lines = []
        for event in events:
            text = " ".join("".join(seg.get("utf8", "") for seg in event.get("segs") or []).split())
            if text:
                lines.append({"t": round(event.get("tStartMs", 0) / 1000, 2), "text": text})
        return ({"lines": lines, "plain": "", "source": "Source: YouTube captions"} if lines else None), False

    def _fetch_ovh(self, track: Track) -> tuple[dict | None, bool]:
        """lyrics.ovh plain-text fallback across cleaned titles and credited artists."""
        artists = [a.strip() for a in track.artist.split(",") if a.strip()][:3]
        titles = list(dict.fromkeys(t for t in (track.title, self._query_title(track.title), clean_title(track.title)) if t))

        def lookup(artist: str, title: str) -> str:
            url = f"https://api.lyrics.ovh/v1/{quote(artist, safe='')}/{quote(title, safe='')}"
            with safe_urlopen(url, headers={"User-Agent": APP_UA}, timeout=4.0) as reply:
                plain = str(json.loads(reply.read().decode("utf-8")).get("lyrics") or "")
            return re.sub(r"^Paroles de la chanson.*\n", "", plain.replace("\r", "")).strip()

        def valid(text: str) -> bool:
            return bool(text) and (len(text.splitlines()) >= 3 or len(text.split()) >= 12)

        had_error = False
        deadline = time.monotonic() + 6.0
        for artist in artists:
            left = deadline - time.monotonic()
            if left <= 0:
                return None, True
            jobs = {title: lambda a=artist, t=title: lookup(a, t) for title in titles}
            results, errors, unfinished = race(jobs, timeout=left, good=valid)
            plain = next((results[title] for title in titles if valid(results.get(title, ""))), "")
            if plain:
                return {"lines": [], "plain": re.sub(r"\n{3,}", "\n\n", plain), "source": "Source: lyrics.ovh"}, False
            had_error = had_error or bool(unfinished) or any(not _is_not_found(e) for e in errors.values())
        return None, had_error

    def _lyrics_ids(self, track: Track, vid: str):
        from ytmusicapi.exceptions import YTMusicError
        seen_ids = set()

        def board(video):
            try:
                return str(self._yt().get_watch_playlist(videoId=video).get("lyrics") or "")
            except (*ERRORS, YTMusicError):
                return ""

        if vid:
            first = board(vid)
            if first:
                seen_ids.add(first)
                yield first
        lead = track.artist.split(",")[0].strip() if track.artist not in ("", "Unknown Artist", "YouTube Music") else ""
        queries = dict.fromkeys((f"{track.artist} {track.title}".strip(), f"{clean_title(track.title)} {lead}".strip()))
        alternates = 0
        for query in queries:
            for hit in self.raw_search(query, 5)[:4]:
                other = hit.get("videoId")
                artists = ", ".join(a.get("name", "") for a in (hit.get("artists") or []) if isinstance(a, dict))
                if other and other != vid and self._same_song(track, str(hit.get("title") or ""), artists, parse_duration(hit.get("duration")), max_diff=10.0):
                    if alternates >= MAX_ALTERNATE_UPLOADS:
                        return
                    alternates += 1
                    bid = board(other)
                    if bid and bid not in seen_ids:
                        seen_ids.add(bid)
                        yield bid

    def _yt_lyrics(self, bid: str) -> dict | None:
        yt = self._yt()
        try:
            data: Any = yt.get_lyrics(bid, timestamps=True)
        except TypeError:
            data = yt.get_lyrics(bid)
        if not isinstance(data, dict):
            return None
        src = str(data.get("source") or "Music Metadata Provider").strip()
        src = src if src.lower().startswith("source:") else f"Source: {src}"
        if data.get("hasTimestamps") and isinstance(data.get("lyrics"), list):
            lines = []
            for ln in data["lyrics"]:
                txt = (ln.get("text") if isinstance(ln, dict) else getattr(ln, "text", "")) or ""
                st = (ln.get("start_time") if isinstance(ln, dict) else getattr(ln, "start_time", 0)) or 0
                if txt.strip():
                    lines.append({"t": round(float(st) / 1000.0, 2), "text": txt.strip()})
            if lines:
                return {"lines": lines, "plain": "", "source": src}
        elif isinstance(data.get("lyrics"), str) and data["lyrics"].strip():
            return {"lines": [], "plain": data["lyrics"].strip(), "source": src}
        return None

    def _video_for_lyrics(self, track: Track) -> str:
        from ytmusicapi.exceptions import YTMusicError
        try:
            yt = self._yt()
            vid = track.video_id
            if not vid:
                hits = yt.search(track.uid.replace("|", " "), filter="songs", limit=3) or []
                match = next((
                    h for h in hits
                    if h.get("videoId") and self._same_song(
                        track,
                        str(h.get("title") or ""),
                        ", ".join(a.get("name", "") for a in (h.get("artists") or []) if isinstance(a, dict)),
                        parse_duration(h.get("duration")),
                        max_diff=10.0,
                    )
                ), hits[0] if hits else None)
                if match and match.get("videoId"):
                    vid = track.video_id = match["videoId"]
                    if is_explicit_item(match):
                        track.explicit = True
                        self.explicit_map[track_hash(track.uid)] = True
                    self.save_playlist()
            return vid or ""
        except (*ERRORS, YTMusicError):
            log.debug("ignored", exc_info=True)
            return ""

    def _fetch_youtube(self, track: Track, vid: str) -> tuple[dict | None, bool]:
        from ytmusicapi.exceptions import YTMusicError
        plain = None
        had_error = False
        try:
            for bid in self._lyrics_ids(track, vid):
                found = self._yt_lyrics(bid)
                if found and found["lines"]:
                    return found, False
                plain = plain or found
        except (*ERRORS, YTMusicError):
            had_error = True
            log.debug("ignored", exc_info=True)
        return plain, (had_error and plain is None)

    def lyrics_offline(self) -> bool:
        try:
            safe_urlopen("https://lrclib.net", headers={"User-Agent": APP_UA}, timeout=4).close()
            return False
        except OSError as err:
            return not hasattr(err, "code")

    @staticmethod
    def _score_lyrics(data: dict | None, track: Track) -> float:
        if not data:
            return -1.0
        lines = data.get("lines") or []
        plain = (data.get("plain") or "").strip()
        src = str(data.get("source") or "").lower()
        src_bonus = 8.0 if ("musixmatch" in src or "lyricfind" in src) else 6.0 if "lrclib" in src else 2.0 if "caption" in src else 0.0
        if not lines:
            if not plain:
                return -1.0
            if "instrumental" in plain.lower():
                return 25.0 + src_bonus
            return min(22.0, len(plain.split()) * 0.08) + src_bonus
        n = len(lines)
        ts = [float(x.get("t", 0.0)) for x in lines]
        words = sum(len(str(x.get("text", "")).split()) for x in lines)
        score = 60.0 + src_bonus
        # reward monotonic, non-collapsed timestamps
        bad_order = sum(1 for a, b in zip(ts, ts[1:]) if b < a)
        dupes = sum(1 for a, b in zip(ts, ts[1:]) if abs(b - a) < 0.05)
        zeros = sum(1 for t in ts if t <= 0.01)
        if bad_order == 0 and dupes <= max(1, n // 10):
            score += 15.0
        if n >= 6 and (zeros / n > 0.35 or dupes / n > 0.35):
            score -= 40.0
        # reward covering the song's real duration and penalize wrong-edit offsets
        dur = max(0.0, float(track.duration or 0.0))
        if dur > 20.0 and n >= 2:
            cov = (ts[-1] - ts[0]) / dur
            end_over = ts[-1] - dur
            if end_over > 5.0:
                score -= 35.0
            elif end_over > 2.0:
                score -= 15.0
            if dur > 60.0 and ts[0] > 30.0:
                score -= 25.0
            elif dur > 60.0 and ts[0] > 22.0:
                score -= 8.0
            if 0.50 <= cov <= 0.98 and end_over <= 2.5:
                score += 20.0
            elif 0.30 <= cov < 0.50:
                score += 8.0 + (cov - 0.30) * 40.0
            elif cov > 1.05:
                score -= 25.0
            elif cov < 0.30:
                score -= 10.0
        # reward healthy lyric pacing (1.0-6.8 s median line gap)
        gaps = sorted(b - a for a, b in zip(ts, ts[1:]) if b > a)
        if gaps:
            med = gaps[len(gaps) // 2]
            if 1.0 <= med <= 6.8:
                score += 15.0
            elif 0.5 <= med < 1.0 or 6.8 < med <= 11.0:
                score += 7.0
            bad_tiny = sum(1 for g in gaps if g < 0.25) / len(gaps)
            if bad_tiny > 0.20:
                score -= 18.0
        score += min(12.0, n * 0.25 + words * 0.02)
        return score

    def fetch_lyrics(self, track: Track, source: str = "Auto") -> dict | None:
        if source == "LRCLIB":
            found, failed = self._fetch_lrclib(track)
            return found if found else ({"_failed": True} if failed else None)
        if source == "OVH":
            found, failed = self._fetch_ovh(track)
            return found if found else ({"_failed": True} if failed else None)
        if source in ("YouTube", "Captions"):
            vid = self._video_for_lyrics(track)
            if source == "YouTube":
                found, failed = self._fetch_youtube(track, vid)
            else:
                found, failed = self._caption_lyrics(vid, track) if vid else (None, False)
            return found if found else ({"_failed": True} if failed else None)
        return self._fetch_auto(track)

    def _fetch_auto(self, track: Track) -> dict | None:
        """Ask the sources in parallel and return the best match as early as is safe."""
        candidates: list[dict] = []
        providers: dict[str, dict] = {}
        empty: set[str] = set()
        failed: set[str] = set()

        def score(data: dict | None) -> float:
            return self._score_lyrics(data, track)

        def synced(result) -> bool:
            data = result[0]
            return bool(data and data.get("lines"))

        def collect(results: dict, errors: dict, unfinished: set):
            for name, (data, had_error) in results.items():
                if data:
                    candidates.append(data)
                    providers[name] = data
                elif had_error:
                    failed.add(name)
                else:
                    empty.add(name)
            failed.update(errors)
            # A source we stopped waiting for only counts as failed if nothing synced arrived.
            if not any(x.get("lines") for x in candidates):
                failed.update(unfinished)

        def best() -> dict | None:
            return max(candidates, key=score, default=None)

        def tag(choice: dict | None) -> dict | None:
            if not choice:
                return {"_failed": True} if failed else None
            out = dict(choice)
            if empty:
                out["empty"] = sorted(empty)
            if failed:
                out["failed"] = sorted(failed)
            if providers:
                out["providers"] = providers
            return out

        collect(*race(
            {
                "YouTube": lambda: self._fetch_youtube(track, self._video_for_lyrics(track)),
                "LRCLIB": lambda: self._fetch_lrclib(track),
            },
            timeout=8.0, grace=SECOND_SOURCE_WAIT, usable=synced,
            good=lambda result: score(result[0]) >= GREAT_SCORE,
        ))
        choice = best()
        if choice and choice.get("lines") and score(choice) >= GOOD_SCORE:
            return tag(choice)
        # Trust an explicit LRCLIB instrumental tag over fuzzy plain-text fallbacks.
        if choice and not choice.get("lines") and is_instrumental_text(choice.get("plain", "")):
            return tag(choice)

        fallbacks = {}
        vid = track.video_id or ""
        if vid:
            fallbacks["Captions"] = lambda: self._caption_lyrics(vid, track)
        if not (choice and choice.get("lines")):
            fallbacks["OVH"] = lambda: self._fetch_ovh(track)
        collect(*race(fallbacks, timeout=10.0, grace=SECOND_SOURCE_WAIT, good=synced, usable=lambda r: bool(r[0])))
        return tag(best())

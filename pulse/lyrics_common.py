"""Shared text/title helpers and caption decoding for pulse.lyrics."""
import json
import re
from urllib.error import HTTPError

from pulse.config import PAREN_RE
from pulse.library import Track
from pulse.util import artist_parts, clean_title

GREAT_SCORE = 108.0
GOOD_SCORE = 100.0
SECOND_SOURCE_WAIT = 1.5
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


def query_title(title: str) -> str:
    cleaned = re.sub(
        r"\s*[\[(][^)\]]*(?:official|audio|video|lyric|music\s+video|visualizer|visualiser|hd|4k|hq|from\s+|feat\.?|ft\.?)[^)\]]*[\])]",
        "",
        title or "",
        flags=re.I,
    )
    cleaned = re.sub(r"\s+(?:feat\.?|ft\.?)\s+.*$", "", cleaned, flags=re.I)
    return re.sub(r"\s+", " ", cleaned).strip() or (title or "").strip()


def same_song(track: Track, title: str, artists: str, duration: float, max_diff: float = 6.0, allow_sub_artist: bool = False) -> bool:
    def split(name):
        name = re.sub(r"\s+-\s+([^-()]+)$", r" (\1)", name)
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

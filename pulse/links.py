import json
import re
import urllib.parse
import urllib.request

from pulse.config import APP_UA
from pulse.library import Track

SPOTIFY_HOST = "open.spotify.com"
KNOWN_HOSTS = ("youtube.com", "youtu.be", "music.youtube.com", SPOTIFY_HOST, "soundcloud.com", "bandcamp.com")
TRACKING_PARAMS = {"si", "pp", "feature", "ab_channel", "context", "fbclid", "igshid"}
SPOTIFY_URI_RE = re.compile(r"^spotify:(track|album|playlist):([A-Za-z0-9]+)$", re.I)
AUDIO_EXT_RE = re.compile(r"\.(mp3|m4a|aac|flac|wav|ogg|opus)(\?.*)?$", re.I)


def normalize_link(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    if m := SPOTIFY_URI_RE.match(text):
        return f"https://{SPOTIFY_HOST}/{m.group(1).lower()}/{m.group(2)}"
    if text.startswith("list="):
        return f"https://music.youtube.com/playlist?{text}"
    if text.lower().startswith("www."):
        text = "https://" + text
    elif not text.startswith(("http://", "https://")):
        low = text.lower()
        if any(low == h or low.startswith(h + "/") for h in KNOWN_HOSTS) or AUDIO_EXT_RE.search(low):
            text = "https://" + text
        else:
            return ""
    parsed = urllib.parse.urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    # Strip share/tracking query params so identical links cache and dedup reliably
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=False)
             if k.lower() not in TRACKING_PARAMS and not k.lower().startswith("utm_")]
    return urllib.parse.urlunparse(parsed._replace(query=urllib.parse.urlencode(query), fragment=""))


def is_link(raw: str) -> bool:
    return bool(normalize_link(raw))


def is_youtube_list(link: str) -> bool:
    parsed = urllib.parse.urlparse(link)
    host = parsed.netloc.lower()
    if "youtube.com" not in host and "youtu.be" not in host:
        return False
    params = urllib.parse.parse_qs(parsed.query)
    lists = params.get("list") or []
    # Mix/Radio links (RD...) fail playlist lookup; let yt-dlp handle them cleanly when paired with v=
    return bool(lists) and not (params.get("v") and lists[0].startswith("RD"))


def spotify_title(link: str) -> str:
    """Spotify audio is protected, so a track link is only used to look up its name."""
    path = urllib.parse.urlparse(link).path.lower()
    if "/playlist/" in path or "/album/" in path:
        raise ValueError("Spotify playlists and albums can't be imported — paste a song link or YouTube playlist.")
    if "/track/" not in path:
        raise ValueError("Only single Spotify track links can be added.")
    address = f"https://{SPOTIFY_HOST}/oembed?url={urllib.parse.quote(link, safe='')}"
    request = urllib.request.Request(address, headers={"User-Agent": APP_UA})
    with urllib.request.urlopen(request, timeout=10) as response:
        payload = json.load(response)
    title = str(payload.get("title") or "").strip()
    if not title:
        raise ValueError("Could not read that Spotify track.")
    return title


def share_url(song: dict) -> str:
    vid = song.get("video_id") or ""
    if vid:
        return f"https://music.youtube.com/watch?v={vid}"
    return str(song.get("url") or "")


def tracks_from_info(info, link):
    """Turns what yt-dlp knows about a link into the list's title and tracks."""
    tracks = []
    for entry in info.get("entries") or [info]:
        address = entry.get("webpage_url") or entry.get("url") or link
        if entry.get("is_live") or not address.startswith("http"):
            continue
        vid = str(entry.get("id") or "") if ("youtube.com" in address or "youtu.be" in address) else ""
        tracks.append(Track(
            title=entry.get("title") or address.rstrip("/").rsplit("/", 1)[-1],
            artist=entry.get("artist") or entry.get("uploader") or "Unknown Artist",
            duration=entry.get("duration") or 0,
            video_id=vid,
            thumb=entry.get("thumbnail") or "",
            url=address,
            uid=f"{entry.get('title')}|{entry.get('artist') or entry.get('uploader')}" if vid else address,
        ))
    return str(info.get("title") or "Imported playlist"), tracks

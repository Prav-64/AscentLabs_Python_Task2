import json
import os
import re
import shutil
import subprocess

from pulse.config import NO_WIN, ffmpeg_exe
from pulse.library import YOUTUBE_ID, Track, clean_tracks

AUDIO_TYPES = (".mp3", ".m4a", ".aac", ".flac", ".wav", ".ogg", ".opus", ".wma")


def duration_of_file(path):
    try:
        result = subprocess.run([ffmpeg_exe(), "-i", path], capture_output=True, text=True, errors="replace",
                                creationflags=NO_WIN, timeout=10)
    except subprocess.TimeoutExpired:
        return 0.0
    found = re.search(r"Duration: (\d+):(\d+):([\d.]+)", result.stderr)
    if not found:
        return 0.0
    hours, minutes, seconds = found.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def track_from_file(path):
    name = os.path.splitext(os.path.basename(path))[0]
    artist, dash, title = name.partition(" - ")
    if not dash:
        artist, title = "", name
    return Track(title, artist, duration_of_file(path), path=path, uid=path)


def track_from_line(title, artist, location="", duration=0, folder=""):
    video = re.search(rf"(?:youtu\.be/|[?&]v=)({YOUTUBE_ID})", location)
    if video:
        return Track(title, artist, duration, video_id=video[1])
    if location.startswith("http"):
        return Track(title, artist, duration, url=location, uid=location)
    path = os.path.normpath(os.path.join(folder, location)) if location else ""
    if path.lower().endswith(AUDIO_TYPES) and os.path.isfile(path):
        return Track(title, artist, duration, path=path, uid=path)
    return Track(title, artist, duration)


def read_playlist(path):
    """Reads back any of the playlist formats the app exports."""
    name, ending = os.path.splitext(os.path.basename(path))
    if ending.lower() == ".json":
        with open(path, encoding="utf-8-sig") as file:
            data = json.load(file)
        if isinstance(data, dict):
            name, data = str(data.get("name") or name), data.get("tracks")
        return name, clean_tracks(data)

    with open(path, encoding="utf-8-sig", errors="replace") as file:
        lines = [line.strip() for line in file if line.strip()]
    tracks = []
    if ending.lower() == ".txt":
        for line in lines:
            song, _, location = line.partition("  ")
            title, dash, artist = song.rpartition(" - ")
            if not dash:
                title, artist = song, ""
            tracks.append(track_from_line(title, artist, location.strip()))
    else:
        info = None
        for line in lines:
            if line.startswith("#EXTINF:"):
                seconds, _, label = line[8:].partition(",")
                artist, dash, title = label.partition(" - ")
                info = (title if dash else label, artist if dash else "", seconds)
            elif not line.startswith("#"):
                title, artist, seconds = info or (os.path.splitext(os.path.basename(line))[0], "", 0)
                tracks.append(track_from_line(title, artist, line, seconds, os.path.dirname(path)))
                info = None
    return name, [track for track in tracks if track.title]


def safe_name(text):
    return re.sub(r'[<>:"/\\|?*]', "_", text).strip(". ")[:120] or "track"


def write_titles(songs, target):
    with open(target, "w", encoding="utf-8") as file:
        file.writelines(f"{song['title']} - {song['artist']}\n" for song in songs)


def write_m3u(entries, target):
    with open(target, "w", encoding="utf-8") as file:
        file.write("#EXTM3U\n")
        for song, location in entries:
            file.write(f"#EXTINF:{round(song['duration'])},{song['artist']} - {song['title']}\n{location}\n")


def location_of(song):
    if song["path"]:
        return song["path"]
    if song["video_id"]:
        return f"https://youtu.be/{song['video_id']}"
    return song["url"]


def copy_audio(songs, folder, mp3):
    """Copies the listener's own files into a folder. Streamed songs are never saved as audio."""
    own = [song for song in songs if os.path.isfile(song["path"])]
    if own:
        os.makedirs(folder, exist_ok=True)
    for number, song in enumerate(own, 1):
        source = song["path"]
        ending = ".mp3" if mp3 else os.path.splitext(source)[1]
        target = os.path.join(folder, f"{number:03d} {safe_name(song['title'])}{ending}")
        if mp3 and not source.lower().endswith(".mp3"):
            subprocess.run([ffmpeg_exe(), "-loglevel", "error", "-y", "-i", source, "-vn", "-q:a", "2", target],
                           check=True, creationflags=NO_WIN, timeout=120)
        else:
            shutil.copyfile(source, target)
    return len(own)

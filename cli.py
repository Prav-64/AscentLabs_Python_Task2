import argparse
import json
import os
import subprocess
import sys

from pulse.cli_menu import line_menu, menu_player
from pulse.config import VERSION

SORT_MODES = {"az": 0, "za": 1, "short": 2, "long": 3}
SORT_LABELS = ("A-Z", "Z-A", "shortest first", "longest first")


def _use_color(opts) -> bool:
    return not opts.no_color and not os.environ.get("NO_COLOR") and sys.stdout.isatty()


def _paint(text: str, code: str, color: bool) -> str:
    return f"\x1b[{code}m{text}\x1b[0m" if color else text


def _emit(opts, data, render):
    if opts.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        render()


def _cmd_lists(engine, opts, color):
    lists = engine.lists()
    active = engine.prefs.get("list_name", "")
    payload = [{"name": name, "tracks": len(songs), "active": name == active} for name, songs in sorted(lists.items())]

    def render():
        print(_paint("Saved playlists", "1;35", color))
        for row in payload:
            mark = _paint("♪", "32", color) if row["active"] else " "
            print(f"  {mark} {row['name']}  ({row['tracks']} tracks)")

    _emit(opts, payload, render)
    return 0


def _cmd_show(engine, opts, color):
    tracks = [
        {
            "index": i + 1,
            "title": t.title,
            "artist": t.artist,
            "duration": t.duration,
            "explicit": bool(t.explicit),
            "favourite": engine.is_favourite(t),
        }
        for i, t in enumerate(engine.playlist)
    ]
    name = engine.prefs.get("list_name") or "My queue"

    def render():
        print(_paint(f"{name}  ·  {len(tracks)} tracks", "1;35", color))
        for row in tracks:
            fav = _paint("♥ ", "31", color) if row["favourite"] else "  "
            tag = " [E]" if row["explicit"] else ""
            from pulse.util import fmt_time
            print(f"  {fav}{row['index']:>3}. {row['title']}{tag} — {row['artist']}  ({fmt_time(row['duration'])})")

    _emit(opts, {"playlist": name, "tracks": tracks}, render)
    return 0


def _cmd_search(engine, opts, color):
    from pulse.library import matches
    from pulse.util import fmt_time, is_playlist_link

    rows = [{"title": t.title, "artist": t.artist, "duration": t.duration, "explicit": bool(t.explicit)} for t in engine.playlist]
    local = [dict(rows[i], source="queue", index=i + 1) for i in matches(opts.search, rows, limit=6)]
    online = []
    if not is_playlist_link(opts.search):
        for item in engine.search_tracks(opts.search, limit=8):
            online.append({
                "title": item.get("title", ""),
                "artist": item.get("artist", ""),
                "duration": item.get("duration", 0),
                "explicit": bool(item.get("explicit")),
                "source": "online",
            })
    combined = local + online

    def render():
        if not combined:
            print("No matches found.")
            return
        for i, item in enumerate(combined, 1):
            src = _paint("[queue]", "32", color) if item["source"] == "queue" else _paint("[web]", "36", color)
            print(f"  {i:>2}. {src} {item['title']} — {item['artist']}  ({fmt_time(item.get('duration', 0))})")

    _emit(opts, combined, render)
    return 0


def _cmd_add(engine, opts, _color):
    from urllib.parse import parse_qs, urlparse
    from pulse.library import Track
    from pulse.util import is_explicit_item, is_playlist_link, parse_duration, track_hash

    query = opts.add.strip()
    if is_playlist_link(query):
        pid = parse_qs(urlparse(query).query or query).get("list", [query])[0]
        data = engine._yt().get_playlist(pid, limit=None)
        parsed = []
        for t in data.get("tracks", []):
            title = str(t.get("title") or "").strip()
            if not title:
                continue
            artists = ", ".join(a["name"] for a in (t.get("artists") or []) if isinstance(a, dict) and a.get("name"))
            thumbs = t.get("thumbnails") or []
            parsed.append(Track(
                title=title,
                artist=artists or "Unknown Artist",
                duration=parse_duration(t.get("duration_seconds") or t.get("duration")),
                video_id=str(t.get("videoId") or ""),
                explicit=is_explicit_item(t) or bool(engine.explicit_map.get(track_hash(Track(title, artists).uid), False)),
                thumb=thumbs[-1]["url"] if isinstance(thumbs, list) and thumbs else "",
            ))
        engine._finish_import(parsed)
        print(engine.status)
        return 0

    best = engine._pick_closest(query, engine.search_tracks(query, limit=5)) or {"title": query}
    engine.commit_track(best)
    print(engine.status)
    return 0


def _cmd_remove(engine, opts, _color):
    ok = engine.remove_song(opts.remove)
    print(f"Removed: {opts.remove}" if ok else f"Song not found: {opts.remove}")
    return 0 if ok else 1


def _cmd_shuffle(engine, opts, color):
    engine.reorder("shuffle")
    rows = [{"index": i + 1, "title": t.title, "artist": t.artist} for i, t in enumerate(engine.playlist)]

    def render():
        print(_paint(f"Shuffled playback order ({len(rows)} tracks; saved playlist unchanged):", "1;35", color))
        for row in rows:
            print(f"  {row['index']:>3}. {row['title']} — {row['artist']}")

    _emit(opts, rows, render)
    return 0


def _cmd_sort(engine, opts, _color):
    order = SORT_MODES[opts.sort]
    engine.reorder("sort", order)
    print(f"Sorted {len(engine.playlist)} tracks ({SORT_LABELS[order]}).")
    return 0


def _cmd_extreme(engine, opts, _color):
    from pulse.library import find_extreme

    if not engine.playlist:
        print("Playlist is empty.")
        return 1
    kind = 1 if opts.shortest else 0
    idx = find_extreme(engine.playlist, kind)
    t = engine.playlist[idx]
    _emit(
        opts,
        {"index": idx + 1, "title": t.title, "artist": t.artist, "length": len(t.title)},
        lambda: print(f"{t.title} — {t.artist} ({len(t.title)} chars, #{idx + 1})"),
    )
    return 0


def _cmd_lyrics(engine, opts, color):
    song = engine.current()
    if not song:
        print("Playlist is empty.")
        return 1
    source = opts.lyric_source
    data = engine.local_lyrics(song) if source == "Auto" else None
    if not data:
        data = engine.fetch_lyrics(song, source)
    if not data or (not data.get("lines") and not data.get("plain")):
        print(f"No lyrics found for '{song.title}' ({source}).")
        return 1
    lines = sorted(data.get("lines") or [], key=lambda x: x["t"])
    payload = {
        "title": song.title,
        "artist": song.artist,
        "source": data.get("source") or source,
        "synced": bool(lines),
        "lines": lines,
        "plain": data.get("plain", ""),
    }

    def render():
        from pulse.util import fmt_time
        print(_paint(f"{song.title} — {song.artist}  ({payload['source']})", "1;35", color))
        if lines:
            for item in lines:
                print(f"  [{fmt_time(item['t'])}] {item['text']}")
        else:
            print(payload["plain"])

    _emit(opts, payload, render)
    return 0


def _cmd_related(engine, opts, color):
    from pulse.util import fmt_time

    song = engine.current()
    if not song:
        print("Playlist is empty.")
        return 1
    rows = engine.fetch_related(song)

    def render():
        if not rows:
            print("No related songs found.")
            return
        print(_paint(f"Related to {song.title} — {song.artist}", "1;35", color))
        for i, item in enumerate(rows, 1):
            print(f"  {i:>2}. {item['title']} — {item['artist']}  ({fmt_time(item.get('duration', 0))})")

    _emit(opts, rows, render)
    return 0


def _cmd_radio(engine, opts, color):
    from pulse.util import fmt_time, has_artist

    wanted = opts.radio.strip()
    items = [it for it in engine.artist_tracks(wanted) if has_artist(it.get("artist", ""), wanted)]

    def render():
        if not items:
            print(f"No songs found featuring {wanted}.")
            return
        print(_paint(f"{wanted} Radio  ·  {len(items)} tracks", "1;35", color))
        for i, item in enumerate(items, 1):
            print(f"  {i:>2}. {item['title']} — {item['artist']}  ({fmt_time(item.get('duration', 0))})")

    _emit(opts, items, render)
    return 0 if items else 1


def _cmd_fav(engine, _opts, _color):
    if not engine.current():
        print("Playlist is empty.")
        return 1
    engine.toggle_favourite()
    print(engine.status)
    return 0


def _cmd_eq(engine, opts, _color):
    from pulse.config import EQ_PRESETS

    if opts.eq.strip().casefold() == "list":
        _emit(opts, EQ_PRESETS, lambda: print("EQ presets: " + ", ".join(EQ_PRESETS)))
        return 0
    matched = engine.apply_eq_preset(opts.eq)
    if not matched:
        print(f"Unknown EQ preset '{opts.eq}'. Options: {', '.join(EQ_PRESETS)}")
        return 1
    print(f"EQ preset set to {matched}.")
    return 0


def _cmd_export(engine, opts, _color):
    from pulse.localfiles import location_of, write_m3u, write_titles
    from pulse.util import write_json

    name = engine.prefs.get("list_name") or "My queue"
    target = os.path.abspath(opts.export)
    songs = engine.lists().get(name, [])
    ext = os.path.splitext(target)[1].lower()
    if ext == ".m3u" or ext == ".m3u8":
        write_m3u([(s, location_of(s)) for s in songs if location_of(s)], target)
    elif ext == ".txt":
        write_titles(songs, target)
    else:
        write_json(target, {"name": name, "tracks": songs}, indent=2, ensure_ascii=False)
    print(f"Exported '{name}' ({len(songs)} tracks) to {target}")
    return 0


def _cmd_stats(engine, opts, color):
    from pulse import timing

    tm = timing.stats()
    listening = engine.stats.summary()
    payload = {
        "playlist": engine.prefs.get("list_name") or "My queue",
        "tracks": len(engine.playlist),
        "playlists": len(engine.lists()),
        "cache_level": engine.cache.level,
        "listening": listening,
        "lyric_timing_model": tm,
    }

    def render():
        print(_paint("Pulse Player stats", "1;35", color))
        print(f"  Queue:         {payload['playlist']} ({payload['tracks']} tracks across {payload['playlists']} playlists)")
        print(f"  Cache mode:    {payload['cache_level']}")
        print(f"  Listening:     today {listening['today']} · 7d {listening['week']} · total {listening['total']} · {listening['plays']} plays · {listening['streak']} day streak")
        print(f"  Timing model:  {tm['songs']} songs · MAE {tm['mae']:.3f} · intro {tm['intro']*100:.1f}% · outro {tm['outro']*100:.1f}%")
        for sc, info in tm["scripts"].items():
            print(f"    {sc:<6}       {info['songs']:>3} songs · MAE {info['mae']:.3f}")

    _emit(opts, payload, render)
    return 0


COMMAND_HANDLERS = (
    ("lists", _cmd_lists),
    ("show", _cmd_show),
    ("search", _cmd_search),
    ("add", _cmd_add),
    ("remove", _cmd_remove),
    ("shuffle", _cmd_shuffle),
    ("sort", _cmd_sort),
    ("longest", _cmd_extreme),
    ("shortest", _cmd_extreme),
    ("lyrics", _cmd_lyrics),
    ("related", _cmd_related),
    ("radio", _cmd_radio),
    ("fav", _cmd_fav),
    ("eq", _cmd_eq),
    ("export", _cmd_export),
    ("stats", _cmd_stats),
)


def run_command_mode(opts) -> int:
    """Non-interactive CLI commands for scripting and quick queue work."""
    from pulse.engine import Engine

    color = _use_color(opts)
    engine = Engine()
    engine.sync.leader = None
    try:
        if opts.list:
            engine.open_list(opts.list, -1)
        for attr, handler in COMMAND_HANDLERS:
            if getattr(opts, attr):
                return handler(engine, opts, color)
        return 0
    finally:
        engine.shutdown()


def open_in_console():
    command = [sys.executable, os.path.abspath(__file__), *sys.argv[1:]]
    print("The player is open in a new window. Close it or press q there to stop.")
    subprocess.call(command, creationflags=subprocess.CREATE_NEW_CONSOLE)


CMD_FLAGS = (
    "--lists", "--show", "--search", "--add", "--remove", "--shuffle",
    "--sort", "--longest", "--shortest", "--lyrics", "--related",
    "--radio", "--fav", "--eq", "--export", "--stats",
)


def build_parser() -> argparse.ArgumentParser:
    from pulse.config import LYRIC_SOURCE_KEYS

    parser = argparse.ArgumentParser(prog="cli.py", description="Pulse Player in the terminal")
    parser.add_argument("links", nargs="*", help="optional playlist links to import")
    parser.add_argument("--list", default="", metavar="NAME", help="open a saved playlist")
    parser.add_argument("--play", action="store_true", help="start playing straight away")
    parser.add_argument("--menu", action="store_true", help="type a number and press Enter instead of using arrow keys")
    parser.add_argument("--lists", action="store_true", help="print saved playlists and exit")
    parser.add_argument("--show", action="store_true", help="print the current queue and exit")
    parser.add_argument("--search", default="", metavar="QUERY", help="search local queue and online tracks")
    parser.add_argument("--add", default="", metavar="SONG", help="add a song or playlist link to the queue")
    parser.add_argument("--remove", default="", metavar="TITLE", help="remove a song by title")
    parser.add_argument("--shuffle", action="store_true", help="print a shuffled playback order (saved playlist unchanged)")
    parser.add_argument("--sort", nargs="?", const="az", choices=tuple(SORT_MODES), default=None, help="sort the current queue (az, za, short, long)")
    parser.add_argument("--longest", action="store_true", help="show the song with the longest title")
    parser.add_argument("--shortest", action="store_true", help="show the song with the shortest title")
    parser.add_argument("--lyrics", action="store_true", help="fetch lyrics for the current track")
    parser.add_argument("--lyric-source", choices=LYRIC_SOURCE_KEYS, default="Auto", help="lyrics source for --lyrics")
    parser.add_argument("--related", action="store_true", help="list tracks related to the current song")
    parser.add_argument("--radio", default="", metavar="ARTIST", help="preview strict artist radio tracks")
    parser.add_argument("--fav", action="store_true", help="toggle the current track in Favourites")
    parser.add_argument("--eq", default="", metavar="PRESET", help="apply an EQ preset (or 'list' to view presets)")
    parser.add_argument("--export", default="", metavar="PATH", help="export the active playlist (.json, .m3u, .txt)")
    parser.add_argument("--stats", action="store_true", help="show queue, listening, and lyric timing model stats")
    parser.add_argument("--json", action="store_true", help="format command output as JSON")
    parser.add_argument("--no-color", action="store_true", help="disable ANSI colors")
    parser.add_argument("--version", action="version", version=f"Pulse Player {VERSION}")
    return parser


def main():
    args = sys.argv[1:]
    has_cmd = any(arg.split("=", 1)[0] in (*CMD_FLAGS, "--version", "-h", "--help") for arg in args)
    if "--menu" not in args and not has_cmd and not sys.stdin.isatty() and os.name == "nt":
        open_in_console()
        return
    opts = build_parser().parse_args(args)
    if any(getattr(opts, attr) for attr, _ in COMMAND_HANDLERS):
        sys.exit(run_command_mode(opts))
    try:
        from pulse import tui
    except ImportError as exc:
        print(f"Player unavailable ({exc}). Run: pip install -r requirements.txt")
        return
    if opts.no_color or os.environ.get("NO_COLOR"):
        tui.USE_COLOR = False
    if opts.menu or not sys.stdin.isatty():
        line_menu(tui, opts)
        return
    tui.Terminal = menu_player(tui, not (opts.links or opts.list or opts.play))
    tui.run(opts.links, opts.list, opts.play)


if __name__ == "__main__":
    main()

"""Takes the README screenshots and demo GIF from the running app: python tools/capture.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(ROOT, "screenshots")
FRAMES = os.path.join(ROOT, "tools", "frames")
PLAYLIST = os.path.join(ROOT, "data", "playlists.json")
NAME = "Showcase"
SONGS = os.path.join(ROOT, "tools", "showcase.json")
CANVAS = (1040, 800)
MARGIN = 16
BACKDROP = (32, 33, 36)
BORDER = (72, 72, 78)
CORNER = 8
DELAY = 10
REVIEW = 5
STEPS = {"back": -1, "redo": 0, "next": 1}
MOTION_SECONDS = 1.6
FRAME_MS = 20  # 50 fps exact GIF centisecond ticks (zero 10 ms browser throttling)
# Only main feature stills are saved to screenshots/; every scene still feeds demo.gif and video.py.
MAIN_SCREENSHOTS = {
    "dashboard", "player", "lyrics", "lyrics-mortals", "lyrics-mortals-timed", "lyrics-intl", "search", "related",
    "playlists", "visualizer", "aura", "aura-cover", "aura-glow", "aura-ambient",
    "settings-theme", "settings-layout", "settings-visualizer", "equalizer", "settings", "settings-account",
    "compact", "mini",
}
from dataclasses import dataclass, field

@dataclass
class _CaptureCache:
    masks: dict = field(default_factory=dict)
    peaks: dict = field(default_factory=dict)


_cache = _CaptureCache()
SHOWCASE_TRACKS = (
    "Fearless", "On & On", "Light It Up", "Mortals (Hindi)",
    "Más Y Más", "Monody (Radio Edit) (feat. Laura Brehm)", "Sky High",
)
# a separate window, so it never appears in the pictures and never takes keyboard focus
BADGE = b"""
import QtQuick
import QtQuick.Window
import QtQuick.Controls.Basic
Window {
    id: badge
    property string message: "Starting capture..."
    property string command: ""
    property bool paused: false
    property bool recording: false
    title: "Capture status"
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
    width: Math.max(row.implicitWidth, label.implicitWidth) + 32; height: 84
    x: Screen.virtualX + (Screen.width - width) / 2; y: Screen.virtualY + 8
    visible: true
    color: recording ? "#c62828" : "#202124"
    MouseArea { anchors.fill: parent; onPressed: badge.startSystemMove() }
    Text { id: label; y: 10; anchors.horizontalCenter: parent.horizontalCenter; text: badge.message; color: "white"; font.pixelSize: 16; font.bold: true }
    Row {
        id: row; y: 42; spacing: 6; anchors.horizontalCenter: parent.horizontalCenter
        Button { text: "Back"; onClicked: badge.command = "back" }
        Button { text: "Redo"; onClicked: badge.command = "redo" }
        Button { text: badge.paused ? "Resume" : "Pause"; onClicked: badge.paused = !badge.paused }
        Button { text: "Capture now"; onClicked: badge.command = "now" }
        Button { text: "Next"; onClicked: badge.command = "next" }
    }
}
"""


def showcase():
    lists = {}
    if os.path.isfile(PLAYLIST):
        with open(PLAYLIST, encoding="utf-8") as source:
            lists = json.load(source)
    with open(SONGS, encoding="utf-8") as source:
        template = json.load(source)
    old = {s["title"]: s for s in lists.get(NAME, [])}
    songs = [old.get(s["title"], s) if not s.get("video_id") else s for s in template]
    lists[NAME] = songs
    missing = [song for song in lists[NAME] if not song.get("thumb") or not song.get("duration")]
    if missing:
        from ytmusicapi import YTMusic

        music = YTMusic()
        for song in missing:
            print(f"Getting the cover for {song['title']}", flush=True)
            found = music.search(f"{song['title']} {song['artist']}", filter="songs", limit=1)
            if found:
                thumb = found[0]["thumbnails"][-1]["url"].split("=")[0] + "=w400-h400-l90-rj"
                song.update(video_id=found[0]["videoId"], thumb=thumb, duration=found[0].get("duration_seconds") or 0)
    os.makedirs(os.path.dirname(PLAYLIST), exist_ok=True)
    with open(PLAYLIST, "w", encoding="utf-8") as out:
        json.dump(lists, out)
    return lists[NAME]


def seed_stats(songs):
    import datetime
    today = datetime.date.today()
    # Realistic 9-day listening history built strictly from the NCS Showcase playlist (temp copy only).
    days = {
        (today - datetime.timedelta(days=d)).isoformat(): mins * 60
        for d, mins in ((0, 42), (1, 68), (2, 51), (3, 39), (4, 84), (5, 57), (6, 46), (7, 63), (8, 35))
    }
    by_title = {s["title"]: s for s in songs}
    plays_plan = (
        ("Fearless", 18), ("On & On", 16), ("Light It Up", 14),
        ("Monody (Radio Edit) (feat. Laura Brehm)", 12), ("Más Y Más", 11),
        ("Mortals (Hindi)", 10), ("Sky High", 9), ("Fly Away (feat. Anjulie)", 8),
        ("Lost", 7), ("Xenogenesis", 6), ("Fade", 5), ("Heroes Tonight (feat. Johnning)", 4),
    )
    song_rows = {}
    total_secs = 0.0
    for title, count in plays_plan:
        song = by_title.get(title)
        if not song:
            continue
        dur = float(song.get("duration") or 210)
        secs = round(dur * count * 0.92, 1)
        total_secs += secs
        song_rows[song.get("uid") or f"{title}|{song.get('artist', '')}"] = {
            "title": song["title"], "artist": song.get("artist", "Unknown Artist"),
            "plays": count, "secs": secs,
        }
    return {"days": days, "lists": {NAME: round(total_secs, 1)}, "songs": song_rows}


def _stage_mortals_showcase(copy):
    """Put the clean Devanagari+English Mortals (Hindi) text + matching ASR cache in the temp copy only."""
    import hashlib
    src_asr = os.path.join(ROOT, ".cache", "1da92b7d6f9f0902.1eb7fc0995b8.asr.json")
    if not os.path.isfile(src_asr):
        return
    with open(src_asr, encoding="utf-8") as f:
        data = json.load(f)
    lines = data.get("lines") if isinstance(data, dict) else None
    if not lines:
        return
    plain = "\n".join(x["text"] for x in lines)
    lyrics_dir = os.path.join(copy, "data", "lyrics")
    os.makedirs(lyrics_dir, exist_ok=True)
    with open(os.path.join(lyrics_dir, "Warriyo, Zeus X Crona, Panther - Mortals (Hindi).txt"), "w", encoding="utf-8") as f:
        f.write(plain)
    cache_dir = os.path.join(copy, ".cache")
    os.makedirs(cache_dir, exist_ok=True)
    uid = "Mortals (Hindi)|Warriyo, Zeus X Crona, Panther"
    uid_h = hashlib.blake2b(uid.encode("utf-8"), digest_size=8).hexdigest()
    txt_h = hashlib.sha1(plain.encode("utf-8", errors="ignore"), usedforsecurity=False).hexdigest()[:12]
    # Also compute exact pulse.util.track_hash so the cache filename matches load_cached() identically.
    try:
        sys.path.insert(0, ROOT)
        from pulse.util import track_hash
        uid_h = track_hash(uid)
    except Exception as exc:
        print(f"[capture] using fallback hash for {uid}: {exc}")
    with open(os.path.join(cache_dir, f"{uid_h}.{txt_h}.asr.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def run_in_copy():
    for folder in (ROOT, tempfile.gettempdir()):
        free = shutil.disk_usage(folder).free / 2**30
        if free < 3:
            raise SystemExit(f"Only {free:.1f} GB free on the drive holding {folder}. Free up 3 GB and run again.")
    songs = showcase()
    # A throwaway copy starts with default settings and leaves your own playlists alone.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as copy:
        shutil.copytree(os.path.join(ROOT, "pulse"), os.path.join(copy, "pulse"))
        os.makedirs(os.path.join(copy, "data"))
        local_lyrics = os.path.join(ROOT, "data", "lyrics")
        if os.path.isdir(local_lyrics):
            shutil.copytree(local_lyrics, os.path.join(copy, "data", "lyrics"))
        _stage_mortals_showcase(copy)
        with open(os.path.join(copy, "data", "playlists.json"), "w", encoding="utf-8") as out:
            json.dump({NAME: songs}, out)
        with open(os.path.join(copy, "data", "stats.json"), "w", encoding="utf-8") as out:
            json.dump(seed_stats(songs), out)
        env = dict(os.environ, PYTHONPATH=os.pathsep.join((copy, os.path.join(ROOT, "tools"))))
        extra = ["--auto"] if DELAY == 1 and REVIEW == 0 else []
        rc = subprocess.call([sys.executable, os.path.abspath(__file__), *extra, "--child", SHOTS], env=env, cwd=copy)
    if rc == 0 and os.path.isfile(os.path.join(FRAMES, "index.json")):
        # Encode GIF and 60 fps MP4 outside the Qt event loop so the UI never freezes.
        print("[POST] building demo.gif (50 fps) & showcase video (60 fps)...", flush=True)
        rc = subprocess.call([sys.executable, os.path.join(ROOT, "tools", "make_gif.py"), FRAMES, os.path.join(SHOTS, "demo.gif")])
        if rc == 0:
            rc = subprocess.call([sys.executable, os.path.join(ROOT, "tools", "video.py")])
    return rc


def save_frames(frames):
    shutil.rmtree(FRAMES, ignore_errors=True)
    os.makedirs(FRAMES)
    index = []
    for number, (image, hold, name) in enumerate(frames):
        image.save(os.path.join(FRAMES, f"{number:04}.png"), compress_level=1)
        index.append([f"{number:04}.png", hold, name])
        if (number + 1) % 200 == 0 or number + 1 == len(frames):
            print(f"[FRAMES] saved {number + 1}/{len(frames)}", flush=True)
    with open(os.path.join(FRAMES, "index.json"), "w") as out:
        json.dump(index, out)


def rounded(image, radius):
    from PIL import Image, ImageDraw

    key = (image.size, radius)
    mask = _cache.masks.get(key)
    if mask is None:
        mask = Image.new("L", (image.width * 4, image.height * 4))
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, mask.height - 1), radius * 4, fill=255)
        mask = mask.resize(image.size, Image.LANCZOS)
        _cache.masks[key] = mask
    ImageDraw.Draw(image).rounded_rectangle((0, 0, image.width - 1, image.height - 1), radius, outline=BORDER)
    image.putalpha(mask)
    return image


def peak_start(engine, song, window_s=3.5):
    """Find the most bass-and-beat-reactive window in the middle of the song (fast 8 kHz mono scan)."""
    uid = getattr(song, "uid", "") or getattr(song, "title", "")
    if uid in _cache.peaks:
        return _cache.peaks[uid]
    dur = float(getattr(song, "duration", 0) or engine.duration or 180.0)
    fallback = round(dur * 0.35, 1)
    try:
        import numpy as np
        import imageio_ffmpeg
        saved = engine.cache.get_audio(song.uid, getattr(song, "video_id", ""))
        raw = None
        if saved and saved[0]:
            p = subprocess.run(
                [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-i", "pipe:0",
                 "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                input=bytes(saved[0]), capture_output=True, timeout=12,
            )
            raw = p.stdout
        elif engine.decoder and engine.decoder.done and len(engine.decoder.pcm) > 48000 * 4 * 20:
            pcm = np.frombuffer(engine.decoder.pcm[0:len(engine.decoder.pcm)], dtype=np.int16).reshape(-1, 2)
            mono = pcm[::6].mean(axis=1).astype(np.float32) / 32768.0
            raw = None
        else:
            return fallback
        if raw is not None:
            if len(raw) < 8000 * 2 * 10:
                return fallback
            mono = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        step = 800  # 100 ms frames at 8 kHz
        n = mono.size // step
        if n < 40:
            return fallback
        frames = mono[:n * step].reshape(n, step)
        rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12)
        # sub-200 Hz energy via simple moving-average low-pass (40-sample box = ~200 Hz cutoff)
        ker = np.ones(40, dtype=np.float32) / 40.0
        bass = np.array([float(np.sqrt(np.mean(np.convolve(f, ker, mode="valid") ** 2) + 1e-12)) for f in frames], dtype=np.float32)
        flux = np.abs(np.diff(rms, prepend=rms[0]))
        def norm(a):
            hi = float(np.percentile(a, 98)) or 1.0
            return np.clip(a / hi, 0.0, 1.5)
        energy = 0.50 * norm(bass) + 0.30 * norm(rms) + 0.20 * norm(flux)
        win = max(10, int(round(window_s * 10)))
        lo = max(0, int(n * 0.20))
        hi = max(lo + 1, int(n * 0.80) - win)
        csum = np.concatenate(([0.0], np.cumsum(energy)))
        scores = (csum[lo + win:hi + win] - csum[lo:hi]) / win
        best_i = lo + int(np.argmax(scores))
        pick = max(8.0, min(dur - 8.0, best_i * 0.1 - 0.4))
        _cache.peaks[uid] = pick
        print(f"[PEAK] {song.title} -> {int(pick // 60)}:{pick % 60:04.1f} / {int(dur // 60)}:{dur % 60:02.0f}", flush=True)
        return pick
    except Exception as exc:
        print(f"[PEAK] fallback for {song.title}: {exc}", flush=True)
        return fallback


def scenes(view, window, core, shots):
    from PIL import Image
    from PIL.ImageQt import fromqimage
    from PySide6.QtCore import QMetaObject, QObject, QPoint, QPointF, Qt, QUrl
    from PySide6.QtQml import QQmlComponent
    from PySide6.QtTest import QTest

    engine = core.e
    taken = []
    component = QQmlComponent(view)
    component.setData(BADGE, QUrl())
    badge = component.create()

    def find(name):
        return window.findChild(QObject, name)

    def say(message, recording=False):
        badge.setProperty("message", message)
        badge.setProperty("recording", recording)

    def command():
        given = badge.property("command")
        badge.setProperty("command", "")
        return given

    def wait(seconds, label):
        left = seconds * 10
        while left > 0:
            given = command()
            if given:
                return given
            paused = badge.property("paused")
            say(f"{label}  |  paused" if paused else f"{label} in {(left + 9) // 10}")
            yield 100
            if not paused:
                left -= 1
        return ""

    def grab(name="", hold=1200, raw=None):
        image = rounded(fromqimage(raw or window.grabWindow()).convert("RGB"), round(CORNER * window.devicePixelRatio()))
        if name and name in MAIN_SCREENSHOTS:
            image.save(os.path.join(shots, name + ".png"), optimize=True)
        image.thumbnail((800, 620), Image.LANCZOS)
        frame = Image.new("RGB", (800 + MARGIN * 2, 620 + MARGIN * 2), BACKDROP)
        frame.paste(image, ((frame.width - image.width) // 2, (frame.height - image.height) // 2), image)
        taken.append((frame, hold, name))

    def bring_front():
        window.raise_()
        window.requestActivate()
        core.wake()

    def record(name, save_still=""):
        from PIL import ImageChops, ImageStat
        bring_front()
        for _ in range(15):
            if float(window.property("live") or 0) >= 0.99:
                break
            yield 60
        say(f"\u25cf REC  {name}", recording=True)
        print(f"[REC] {name} ({MOTION_SECONDS:.1f}s)...", flush=True)
        yield 60
        raw = []
        started = time.perf_counter()
        while time.perf_counter() - started < MOTION_SECONDS:
            before = time.perf_counter()
            raw.append((window.grabWindow(), before))
            yield max(1, FRAME_MS - round((time.perf_counter() - before) * 1000))
            given = command()
            if given in STEPS:
                return given
        ends = [at for _, at in raw[1:]] + [time.perf_counter()]
        pick = len(raw) // 2
        motion = 0.0
        if len(raw) >= 3:
            a = fromqimage(raw[0][0]).convert("RGB")
            b = fromqimage(raw[pick][0]).convert("RGB")
            c = fromqimage(raw[-1][0]).convert("RGB")
            motion = max(
                sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / 3.0,
                sum(ImageStat.Stat(ImageChops.difference(b, c)).mean) / 3.0,
            )
        say(f"Saving {len(raw)} frames for {name}...")
        yield 20
        for idx, ((image, at), end) in enumerate(zip(raw, ends)):
            grab(name=save_still if idx == pick else "", hold=round((end - at) * 1000), raw=image)
            if idx % 20 == 0:
                yield 1
        print(f"[REC] {name}: {len(raw)} frames ({len(raw) / MOTION_SECONDS:.0f} fps, diff={motion:.2f})", flush=True)
        return ""

    def point(item, across=0.5):
        return item.mapToScene(QPointF(item.width() * across, item.height() / 2)).toPoint()

    def hover(spot):
        QTest.mouseMove(window, spot)
        yield 900

    def click(spot):
        yield from hover(spot)
        QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, spot)
        yield 1000

    def tool(name):
        names = ["shuffle", "sort", "longest", "lists", "remove"]
        if window.property("shelfLists"):
            names.remove("lists")
        return point(find("tools"), (names.index(name) + 0.5) / len(names))

    def ready():
        return engine.state == "playing" and not engine.player.buffering()

    def play(title, seek_peak=False):
        bring_front()
        index = next((i for i, song in enumerate(engine.playlist) if song.title == title), 0)
        if index != engine.current_index or not ready():
            say(f"Loading {title}...")
            core.act("play", index)
            for _ in range(60):
                yield 400
                if ready():
                    break
            yield 1400
        for _ in range(15):
            if float(window.property("live") or 0) >= 0.99:
                break
            bring_front()
            yield 80
        if seek_peak and engine.current():
            song = engine.current()
            dur = float(getattr(song, "duration", 0) or engine.duration or 180.0)
            at = peak_start(engine, song, MOTION_SECONDS + 1.5)
            core.seek(max(0.0, min(0.92, at / max(1.0, dur))))
            for _ in range(35):
                yield 100
                if engine.elapsed() >= max(0.0, at - 4.0) and not engine.player.buffering():
                    break
            yield 650
            print(f"[SEEK] {title} at={engine.elapsed():.1f}s/{dur:.0f}s live={float(window.property('live') or 0):.2f} buf={engine.player.buffering()}", flush=True)

    def type_in(text):
        find("search").setProperty("text", text)

    def look(mode="Dynamic", surface="Frosted", blur=0.85, vivid=0.72, side="Playlists", order="side,player,list"):
        core.setPref("fx_quality", "High")
        core.setPref("theme_mode", mode)
        core.setPref("surface", surface)
        core.setPref("thumb", "Show")
        core.setPref("coverbg", True)
        core.setPref("blur", blur)
        core.setPref("vividness", vivid)
        core.setPref("anim", 1.0)
        core.setPref("cover_anim", "Parallax")
        core.setPref("aura_smooth", 0.12)
        core.setPref("side_panel", side)
        core.setPref("panel_order", order)

    def warm_showcase():
        say("Pre-caching showcase tracks in RAM (Aggressive)...")
        core.setCacheOption("precache_on", 1)
        core.setCacheOption("cache_disk", 0)
        core.setCacheOption("cache_ram_mb", 512)
        core.setCache("Aggressive")
        targets = [s for s in engine.playlist if s.title in SHOWCASE_TRACKS]
        # Place showcase tracks first so Aggressive fills RAM with them before anything else.
        rest = [s for s in engine.playlist if s.title not in SHOWCASE_TRACKS]
        engine.playlist = targets + rest
        engine.list_ver += 1
        engine.prefetch()
        deadline = time.perf_counter() + 180.0
        while time.perf_counter() < deadline:
            ready_n = sum(engine.cache.has_audio(s.uid, s.video_id) for s in targets)
            say(f"RAM cache (Aggressive): {ready_n}/{len(targets)} showcase tracks ready")
            if ready_n == len(targets):
                break
            engine.prefetch()
            yield 1000
        ready_n = sum(engine.cache.has_audio(s.uid, s.video_id) for s in targets)
        print(f"Pre-cached {ready_n}/{len(targets)} showcase tracks in RAM; switching back to Data Saver", flush=True)
        core.setCache("Data Saver")
        core.refresh()
        yield 400

    def reset():
        for name in ("startBox", "prefsBox", "plBox", "keyHelp"):
            item = find(name)
            if item:
                QMetaObject.invokeMethod(item, "close")
        find("search").setProperty("focus", False)
        type_in("")
        core.search("")
        core.setPref("bg_pause", False)
        core.setPref("scroll_btns", True)
        core.setPref("lyric_follow", True)
        core.setPref("lyric_guess", False)
        core.setPref("lyric_src", "Auto")
        core.setPref("viz_on", False)
        core.setPref("aura", False)
        core.setPref("aura_mode", "Cover")
        core.setPref("viz_overlap", True)
        core.setPref("viz_area", "Full")
        core.setPref("viz_flow", "Snappy")
        core.setPref("viz_count", 32)
        core.setPref("viz_width", 0.76)
        core.setPref("viz_gain", 0.85)
        core.setPref("viz_alpha", 1.0)
        core.setPref("aura_gain", 1.0)
        core.setEqBands(5)
        core.applyEqPreset("Flat")
        look()
        current = engine.current()
        if [s.uid for s in engine.playlist] != [s.uid for s in original]:
            engine.playlist = list(original)
            engine.list_ver += 1
        engine.current_index = next((i for i, song in enumerate(engine.playlist) if current and song.uid == current.uid), 0)
        engine.auto_queue = False
        engine.status = ""
        find("tools").setProperty("order", -1)
        find("tools").setProperty("find", -1)
        window.resize(*CANVAS)
        window.setProperty("page", 1)
        bring_front()
        QTest.mouseMove(window, QPoint(8, window.height() // 2))
        core.refresh()

    def still(title="On & On", page=1, settle=1200, timing_on=False, seek_s=0, **style):
        def prepare():
            look(**style)
            core.setPref("lyric_guess", bool(timing_on))
            yield from play(title)
            if seek_s:
                dur = float(getattr(engine.current(), "duration", 0) or 180.0)
                core.seek(max(0.0, min(0.95, float(seek_s) / max(1.0, dur))))
            window.setProperty("page", page)
            yield settle
            if timing_on:
                for _ in range(100):
                    if not core._st.get("lyricSyncBusy"):
                        break
                    yield 100
                yield 300
        return prepare

    def playlists():
        look(mode="Expressive", surface="Glass", blur=0.85, vivid=0.78)
        yield from play("On & On")
        if window.property("shelfLists"):
            grab()
            QMetaObject.invokeMethod(find("plBox"), "open")
            yield 1000
        else:
            yield from hover(tool("lists"))
            grab()
            yield from click(tool("lists"))

    def search():
        look(mode="Dynamic", surface="Frosted", blur=0.8, vivid=0.72)
        yield from play("Fearless")
        find("search").forceActiveFocus()
        type_in("lost sky")
        core.search("lost sky")
        yield 3200

    def settings(page, viz=False, aura=False, eq_preset="", disk_on=False, **style):
        def prepare():
            look(**style)
            if page == 2:
                core.setPref("bg_pause", True)
            if viz:
                core.setPref("viz_on", True)
            if aura:
                core.setPref("aura", True)
            if eq_preset:
                core.setEqBands(10)
                core.applyEqPreset(eq_preset)
            if disk_on:
                core.setCacheOption("cache_disk", 1)
            yield from play("On & On")
            find("prefsBox").setProperty("cat", page)
            QMetaObject.invokeMethod(find("prefsBox"), "open")
            yield 1100
        return prepare

    def dashboard():
        look(mode="Dynamic", surface="Frosted", blur=0.88, vivid=0.72)
        yield from play("On & On")
        QMetaObject.invokeMethod(find("startBox"), "open")
        yield 1200

    def aura_scene(title, amode, viz_style="", with_viz=False, **style):
        def prepare():
            look(**style)
            core.setPref("aura_mode", amode)
            core.setPref("aura_gain", 1.35)
            core.setPref("aura_smooth", 0.08)
            if with_viz:
                core.setPref("viz_style", viz_style or "Bars")
                core.setPref("viz_count", 48)
                core.setPref("viz_width", 0.80)
                core.setPref("viz_gain", 0.95)
                core.setPref("viz_overlap", True)
                core.setPref("viz_flow", "Instant")
                core.setPref("viz_on", True)
            core.setPref("aura", True)
            yield from play(title, seek_peak=True)
            yield 700
        return prepare

    def viz_scene(title, vstyle, aura_mode="", **style):
        def prepare():
            look(**style)
            core.setPref("viz_style", vstyle)
            core.setPref("viz_count", 48 if vstyle in ("Bars", "Ribbon") else 32)
            core.setPref("viz_gain", 0.95)
            core.setPref("viz_flow", "Instant")
            core.setPref("viz_on", True)
            if aura_mode:
                core.setPref("aura_mode", aura_mode)
                core.setPref("aura_gain", 1.35)
                core.setPref("aura", True)
            yield from play(title, seek_peak=True)
            yield 700
        return prepare

    def resized(size, mode="Expressive", surface="Glass", aura_mode="Glow", viz=True):
        def prepare():
            look(mode=mode, surface=surface, blur=0.85, vivid=0.8)
            if viz:
                core.setPref("viz_style", "Bars")
                core.setPref("viz_gain", 0.95)
                core.setPref("viz_on", True)
            if aura_mode:
                core.setPref("aura_mode", aura_mode)
                core.setPref("aura_gain", 1.3)
                core.setPref("aura", True)
            yield from play("On & On", seek_peak=True)
            window.setProperty("page", 0)
            window.resize(*size)
            yield 900
        return prepare

    plan = [
        ("dashboard", dashboard, 1100, ""),
        ("player", still("Fearless", mode="Dynamic", surface="Frosted", blur=0.9, vivid=0.72), 1200, ""),
        # Visualizer styles alone (aura off)
        ("visualizer-motion", viz_scene("Fearless", "Bars", mode="Dynamic", surface="Glass", blur=0.85, vivid=0.8), 0, "visualizer"),
        ("visualizer-ribbon-motion", viz_scene("On & On", "Ribbon", mode="Expressive", surface="Glass", blur=0.8, vivid=0.82), 0, ""),
        ("visualizer-dots", viz_scene("Light It Up", "Dots", mode="AMOLED", surface="Glass", blur=0.75, vivid=0.85), 900, ""),
        ("visualizer-mirror", viz_scene("Sky High", "Mirror", mode="Expressive", surface="Frosted", blur=0.85, vivid=0.78), 900, ""),
        # All 3 Aura modes alone (visualizer off)
        ("aura-cover-motion", aura_scene("On & On", "Cover", mode="Dynamic", surface="Glass", blur=0.85, vivid=0.82), 0, "aura-cover"),
        ("aura-glow-motion", aura_scene("Fearless", "Glow", mode="Expressive", surface="Glass", blur=0.82, vivid=0.85), 0, "aura-glow"),
        ("aura-ambient-motion", aura_scene("Light It Up", "Ambient", mode="AMOLED", surface="Glass", blur=0.82, vivid=0.85), 0, "aura-ambient"),
        # Both Visualizer + Aura dialed in together
        ("hero-combined-motion", aura_scene("On & On", "Cover", viz_style="Bars", with_viz=True, mode="Dynamic", surface="Glass", blur=0.85, vivid=0.82), 0, "aura"),
        # Multilingual lyrics & discovery
        ("lyrics", still("Light It Up", 2, 2600, mode="Dynamic", surface="Glass", blur=0.85, vivid=0.75), 1200, ""),
        ("lyrics-mortals", still("Mortals (Hindi)", 2, 2600, mode="Expressive", surface="Frosted", blur=0.85, vivid=0.8), 1200, ""),
        ("lyrics-mortals-timed", still("Mortals (Hindi)", 2, 2400, timing_on=True, seek_s=34, mode="Expressive", surface="Glass", blur=0.85, vivid=0.82), 1300, ""),
        ("lyrics-intl", still("Más Y Más", 2, 3000, mode="AMOLED", surface="Glass", blur=0.8, vivid=0.82), 1200, ""),
        ("related", still("Monody (Radio Edit) (feat. Laura Brehm)", 3, 4500, mode="Dynamic", surface="Frosted", blur=0.88, vivid=0.72, side="Playlists"), 1100, ""),
        ("search", search, 1000, ""),
        ("playlists", playlists, 1000, ""),
        ("settings-theme", settings(0, mode="Expressive", surface="Glass", blur=0.85, vivid=0.8), 1000, ""),
        ("settings-layout", settings(1, mode="Dynamic", surface="Frosted", blur=0.88, vivid=0.72), 1000, ""),
        ("settings-visualizer", settings(2, viz=True, aura=True, mode="Dynamic", surface="Frosted", blur=0.88, vivid=0.72), 1000, ""),
        ("equalizer", settings(3, eq_preset="Electronic", mode="Expressive", surface="Glass", blur=0.85, vivid=0.8), 1000, ""),
        ("settings", settings(4, disk_on=True, mode="Dynamic", surface="Frosted", blur=0.88, vivid=0.72), 1000, ""),
        ("settings-account", settings(5, mode="Expressive", surface="Glass", blur=0.85, vivid=0.8), 1000, ""),
        ("compact", resized((420, 780), mode="Expressive", surface="Glass", aura_mode="Glow", viz=True), 1000, ""),
        ("mini", resized((640, 260), mode="AMOLED", surface="Glass", aura_mode="Ambient", viz=False), 1000, ""),
    ]

    window.resize(*CANVAS)
    core.volume(0.2)
    original = list(engine.playlist)
    yield from warm_showcase()
    results = [[] for _ in plan]

    def scene(number):
        name, prepare, hold, save_still = plan[number]
        label = f"{number + 1}/{len(plan)}  {name}"
        taken.clear()
        say(f"Getting {label} ready...")
        reset()
        yield 400
        command()
        yield from prepare()
        given = yield from wait(DELAY, label)
        prelude = len(taken)
        while True:
            if given in STEPS:
                return STEPS[given]
            del taken[prelude:]
            if hold:
                grab(name, hold)
            else:
                given = yield from record(name, save_still=save_still)
                if given in STEPS:
                    return STEPS[given]
            results[number] = list(taken)
            print(f"Saved {name}", flush=True)
            given = yield from wait(REVIEW, f"Saved {label}, next")
            if given != "now":
                return STEPS.get(given, 1)

    number = 0
    while number < len(plan):
        while number < len(plan):
            number = max(0, number + (yield from scene(number)))
        if (yield from wait(DELAY, "All done, building demo.gif")) == "back":
            number -= 1

    frames = [frame for result in results for frame in result]
    if not frames:
        return
    say("Saving frames (GIF & video encode after close)...")
    yield 50
    save_frames(frames)
    badge.close()
    print(f"[CAPTURE] saved {len(frames)} frames + stills to {shots}", flush=True)


def child(shots):
    from PySide6.QtCore import QTimer
    from pulse import app

    class CaptureEngine(app.QQmlApplicationEngine):
        _started = False

        def _hook(self):
            if self._started or not self.rootObjects():
                return
            self._started = True
            steps = scenes(self, self.rootObjects()[0], self.rootContext().contextProperty("core"), shots)

            def advance():
                try:
                    QTimer.singleShot(next(steps), advance)
                except StopIteration:
                    app.QGuiApplication.quit()
                except Exception:
                    sys.excepthook(*sys.exc_info())
                    app.QGuiApplication.exit(1)

            QTimer.singleShot(1000, advance)

        def load(self, url):
            super().load(url)
            self._hook()

        def loadData(self, data):
            super().loadData(data)
            self._hook()

    app.QQmlApplicationEngine = CaptureEngine
    os.makedirs(shots, exist_ok=True)
    app.run(0)


if __name__ == "__main__":
    if "--auto" in sys.argv:
        DELAY = 1
        REVIEW = 0
        sys.argv.remove("--auto")
    if "--child" in sys.argv:
        child(sys.argv[-1])
    else:
        sys.exit(run_in_copy())

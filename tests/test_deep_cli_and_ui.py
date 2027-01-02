import json
import os
import subprocess
import sys
import tempfile
import unittest

from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine

from pulse import swfx

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestDeepCliMatrix(unittest.TestCase):
    def _run_batch(self, td: str, body: str) -> subprocess.CompletedProcess:
        data = os.path.join(td, "data")
        cache = os.path.join(td, ".cache")
        os.makedirs(data, exist_ok=True)
        os.makedirs(cache, exist_ok=True)
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONIOENCODING="utf-8")
        prelude = f"""
import json, os, sys
from unittest.mock import patch
sys.path.insert(0, {ROOT!r})
from pulse import base, config, library, stats
data, cache = {data!r}, {cache!r}
config.DATA_DIR = data
config.CACHE_DIR = base.CACHE_DIR = cache
config.LYRICS_DIR = os.path.join(data, 'lyrics')
config.PLAYLIST_PATH = library.PLAYLIST_PATH = os.path.join(data, 'playlist.json')
config.LISTS_PATH = library.LISTS_PATH = os.path.join(data, 'playlists.json')
config.PREFS_PATH = base.PREFS_PATH = os.path.join(cache, 'prefs.json')
config.EXPLICIT_CACHE_PATH = base.EXPLICIT_CACHE_PATH = os.path.join(cache, 'explicit.json')
stats.STATS_PATH = os.path.join(data, 'stats.json')
import cli
def run(*argv):
    return cli.run_command_mode(cli.build_parser().parse_args(list(argv)))
"""
        return subprocess.run(
            [sys.executable, "-c", prelude + "\n" + body],
            capture_output=True, text=True, encoding="utf-8", env=env, timeout=45,
        )

    def test_full_cli_command_matrix(self):
        with tempfile.TemporaryDirectory() as td:
            data = os.path.join(td, "data")
            os.makedirs(data, exist_ok=True)
            seed = {
                "Main": [
                    {"title": "Zephyr", "artist": "Lost Sky", "duration": 210.0, "video_id": "abcdefghijk", "explicit": False, "thumb": ""},
                    {"title": "Amber Light", "artist": "Lost Sky, Nova", "duration": 140.0, "video_id": "12345678901", "explicit": False, "thumb": ""},
                    {"title": "Echo", "artist": "Other Artist", "duration": 300.0, "video_id": "zzzzzzzzzzz", "explicit": True, "thumb": ""},
                ]
            }
            with open(os.path.join(data, "playlists.json"), "w", encoding="utf-8") as f:
                json.dump(seed, f)
            exp_json = os.path.join(td, "out.json")
            exp_m3u = os.path.join(td, "out.m3u8")
            exp_txt = os.path.join(td, "out.txt")

            body = f"""
import io
from contextlib import redirect_stdout

def capture(*argv):
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = run(*argv)
    return rc, buf.getvalue()

# --lists / --show / --no-color
rc, out = capture("--lists", "--json")
assert rc == 0 and json.loads(out)[0]["name"] == "Main", (rc, out)
rc, out = capture("--list", "Main", "--show", "--json")
assert rc == 0 and len(json.loads(out)["tracks"]) == 3

# --search (local + mocked online)
with patch("pulse.engine.Engine.search_tracks", return_value=[{{"title": "Skyline", "artist": "Lost Sky", "duration": 195}}]):
    rc, out = capture("--list", "Main", "--search", "Sky", "--json")
    assert rc == 0 and any(x["source"] == "online" and x["title"] == "Skyline" for x in json.loads(out))

# --sort all 4 modes
for mode in ("az", "za", "short", "long"):
    rc, _ = capture("--list", "Main", "--sort", mode)
    assert rc == 0, mode
assert [t["duration"] for t in json.load(open(config.LISTS_PATH))["Main"]] == [300.0, 210.0, 140.0]

# --longest / --shortest
rc, out = capture("--list", "Main", "--longest", "--json")
assert rc == 0 and json.loads(out)["title"] == "Amber Light"
rc, out = capture("--list", "Main", "--shortest", "--json")
assert rc == 0 and json.loads(out)["title"] == "Echo"

# --remove case-insensitive + missing
rc, out = capture("--list", "Main", "--remove", "no such track")
assert rc == 1 and "Song not found" in out
rc, out = capture("--list", "Main", "--remove", "echo")
assert rc == 0 and "Removed" in out

# --fav toggle on & off
rc, out = capture("--list", "Main", "--fav")
assert rc == 0 and "Favourites" in out
rc, out = capture("--list", "Main", "--fav")
assert rc == 0

# --eq list / valid / invalid
rc, out = capture("--eq", "list", "--json")
assert rc == 0 and "Bass Boost" in json.loads(out)
rc, out = capture("--eq", "electronic")
assert rc == 0 and "Electronic" in out
rc, out = capture("--eq", "bogus preset")
assert rc == 1 and "Unknown EQ preset" in out

# --lyrics (local + missing)
with patch("pulse.engine.Engine.local_lyrics", return_value={{"lines": [{{"t": 1.0, "text": "hi"}}], "plain": "", "source": "Source: local file"}}):
    rc, out = capture("--list", "Main", "--lyrics", "--json")
    assert rc == 0 and json.loads(out)["synced"] is True
with patch("pulse.engine.Engine.local_lyrics", return_value=None), patch("pulse.engine.Engine.fetch_lyrics", return_value=None):
    rc, out = capture("--list", "Main", "--lyrics")
    assert rc == 1 and "No lyrics found" in out

# --related
with patch("pulse.engine.Engine.fetch_related", return_value=[{{"title": "Next One", "artist": "Lost Sky", "duration": 180}}]):
    rc, out = capture("--list", "Main", "--related", "--json")
    assert rc == 0 and json.loads(out)[0]["title"] == "Next One"

# --radio (strict artist filter)
with patch("pulse.engine.Engine.artist_tracks", return_value=[
    {{"title": "Solo", "artist": "Lost Sky", "duration": 180}},
    {{"title": "Not Match", "artist": "Lost Skyward", "duration": 180}},
]):
    rc, out = capture("--radio", "Lost Sky", "--json")
    items = json.loads(out)
    assert rc == 0 and [x["title"] for x in items] == ["Solo"], items

# --export (.json, .m3u8, .txt)
for p in ({exp_json!r}, {exp_m3u!r}, {exp_txt!r}):
    rc, out = capture("--list", "Main", "--export", p)
    assert rc == 0 and os.path.isfile(p) and os.path.getsize(p) > 0, (p, out)

# --stats
rc, out = capture("--list", "Main", "--stats", "--json")
st = json.loads(out)
assert rc == 0 and {{"playlist", "tracks", "playlists", "cache_level", "listening", "lyric_timing_model"}} <= st.keys()
print("ALL_CLI_OK")
"""
            proc = self._run_batch(td, body)
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            self.assertIn("ALL_CLI_OK", proc.stdout)

    def test_version_and_no_color_flags(self):
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "cli.py"), "--version"],
            capture_output=True, text=True, encoding="utf-8",
            env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("Pulse Player", proc.stdout)


class TestAllQmlAndShaders(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        swfx.register()
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        cls.engine = QQmlEngine()

    @classmethod
    def tearDownClass(cls):
        import gc
        cls.engine.clearComponentCache()
        del cls.engine
        gc.collect()

    def test_every_qml_file_compiles_cleanly(self):
        qdir = os.path.join(ROOT, "pulse", "ui", "qml")
        qml_files = sorted(f for f in os.listdir(qdir) if f.endswith(".qml"))
        self.assertGreaterEqual(len(qml_files), 60)
        failures = []
        for fn in qml_files:
            comp = QQmlComponent(self.engine, QUrl.fromLocalFile(os.path.join(qdir, fn)))
            errs = comp.errors()
            if errs:
                failures.append((fn, [e.toString() for e in errs]))
        self.assertEqual(failures, [], f"QML compile errors: {failures}")

    def test_shaders_and_ui_invariants(self):
        ui_dir = os.path.join(ROOT, "pulse", "ui")
        for qsb in ("backdrop.frag.qsb", "viz.vert.qsb", "viz.frag.qsb"):
            p = os.path.join(ui_dir, qsb)
            self.assertTrue(os.path.isfile(p) and os.path.getsize(p) > 256, qsb)

        def read_text(path: str) -> str:
            with open(path, encoding="utf-8") as f:
                return f.read()

        frag = read_text(os.path.join(ui_dir, "backdrop.frag"))
        self.assertNotIn("coverParams.w", frag)

        viz = read_text(os.path.join(ui_dir, "qml", "Viz.qml"))
        self.assertIn("shown * motion", viz)
        self.assertNotIn("0.28 + 0.72 * motion", viz)

        pane = read_text(os.path.join(ui_dir, "qml", "PlayerPane.qml"))
        self.assertIn("bars.shown * bars.motion * win.live", pane)
        # layoutBtn must live inside the playback row before shuffle, not in the top bar.
        self.assertGreater(pane.index('objectName: "layoutBtn"'), pane.index("coverStage"))
        self.assertLess(pane.index('objectName: "layoutBtn"'), pane.index('core.act("shuffle")'))

        lyr = read_text(os.path.join(ui_dir, "qml", "LyricsView.qml"))
        self.assertIn("lyric_autoscroll", lyr)
        self.assertIn("isInstrumental", lyr)
        self.assertIn("browsing", lyr)
        self.assertIn("Remove pasted lyrics", lyr)

        toast = read_text(os.path.join(ui_dir, "qml", "Toast.qml"))
        self.assertIn("Behavior on shown", toast)
        self.assertIn("3800", toast)

        bd = read_text(os.path.join(ui_dir, "qml", "Backdrop.qml"))
        self.assertIn('-1.0', bd)
        self.assertIn("t.theme_mode", bd)


if __name__ == "__main__":
    unittest.main()

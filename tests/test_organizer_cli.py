import colorsys
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtGui import QColor, QImage

from pulse import covers
from pulse.library import Track
from pulse.lyrics import Lyrics, is_instrumental_text, looks_instrumental_title
from pulse.lyrics_ctrl import LYRIC_MATCH, LyricsController
from pulse.theme import build_theme, hex_rgba, theme_palette


def _isolated_engine_env(td: str) -> dict:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    data = os.path.join(td, "data")
    cache = os.path.join(td, ".cache")
    os.makedirs(data, exist_ok=True)
    os.makedirs(cache, exist_ok=True)
    return {"root": root, "data": data, "cache": cache}


class TestOrganizerCliRoundtrip(unittest.TestCase):
    def _run_cli_script(self, td: str, body: str) -> subprocess.CompletedProcess:
        paths = _isolated_engine_env(td)
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONIOENCODING="utf-8")
        prelude = f"""
import json, os, sys
from unittest.mock import patch
sys.path.insert(0, {paths['root']!r})
from pulse import base, config, library, stats
data, cache = {paths['data']!r}, {paths['cache']!r}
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
            capture_output=True, text=True, encoding="utf-8", env=env, timeout=40,
        )

    def test_add_remove_shuffle_sort_longest_and_persistence(self):
        with tempfile.TemporaryDirectory() as td:
            # Seed a clean playlist so no network call is needed.
            data = os.path.join(td, "data")
            os.makedirs(data, exist_ok=True)
            seed = {
                "Demo": [
                    {"title": "Beta Song", "artist": "Artist B", "duration": 180.0, "video_id": "", "explicit": False, "thumb": ""},
                    {"title": "Alpha", "artist": "Artist A", "duration": 120.0, "video_id": "", "explicit": False, "thumb": ""},
                    {"title": "Gamma Extended Mix", "artist": "Artist C", "duration": 240.0, "video_id": "", "explicit": False, "thumb": ""},
                ]
            }
            with open(os.path.join(data, "playlists.json"), "w", encoding="utf-8") as f:
                json.dump(seed, f)

            body = """
fake_hit = [{"title": "Delta", "artist": "Artist D", "duration": 150.0, "video_id": "vid_d", "explicit": False, "thumb": ""}]
with patch("pulse.engine.Engine.search_tracks", return_value=fake_hit):
    assert run("--list", "Demo", "--add", "Delta") == 0
    # Adding same song again should not duplicate it.
    assert run("--list", "Demo", "--add", "Delta") == 0

assert run("--list", "Demo", "--remove", "Does Not Exist") == 1
assert run("--list", "Demo", "--remove", "Beta Song") == 0
assert run("--list", "Demo", "--shuffle") == 0
saved_after_shuffle = [t["title"] for t in json.load(open(config.LISTS_PATH, encoding="utf-8"))["Demo"]]
assert saved_after_shuffle == ["Alpha", "Gamma Extended Mix", "Delta"], saved_after_shuffle

assert run("--list", "Demo", "--sort", "az") == 0
saved_az = [t["title"] for t in json.load(open(config.LISTS_PATH, encoding="utf-8"))["Demo"]]
assert saved_az == ["Alpha", "Delta", "Gamma Extended Mix"], saved_az

assert run("--list", "Demo", "--sort", "za") == 0
saved_za = [t["title"] for t in json.load(open(config.LISTS_PATH, encoding="utf-8"))["Demo"]]
assert saved_za == ["Gamma Extended Mix", "Delta", "Alpha"], saved_za

assert run("--list", "Demo", "--longest", "--json") == 0
assert run("--list", "Demo", "--shortest", "--json") == 0
assert run("--list", "Demo", "--show", "--json") == 0
print("OK_ORGANIZER")
"""
            proc = self._run_cli_script(td, body)
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            self.assertIn("OK_ORGANIZER", proc.stdout)
            self.assertIn('"title": "Gamma Extended Mix"', proc.stdout)
            self.assertIn('"title": "Alpha"', proc.stdout)

    def test_empty_playlist_commands_fail_gracefully(self):
        with tempfile.TemporaryDirectory() as td:
            data = os.path.join(td, "data")
            os.makedirs(data, exist_ok=True)
            with open(os.path.join(data, "playlists.json"), "w", encoding="utf-8") as f:
                json.dump({"Empty": []}, f)
            body = """
assert run("--list", "Empty", "--remove", "Anything") == 1
assert run("--list", "Empty", "--longest") == 1
assert run("--list", "Empty", "--shortest") == 1
assert run("--list", "Empty", "--show") == 0
print("OK_EMPTY")
"""
            proc = self._run_cli_script(td, body)
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            self.assertIn("OK_EMPTY", proc.stdout)


class TestThemeLyricsAndCoversRegressions(unittest.TestCase):
    def test_theme_modes_drive_palette_and_mono_is_greyscale(self):
        raw = ["#3b82f6", "#ef4444", "#22c55e", "#f59e0b"]
        mono_pal = theme_palette(raw, "Mono", 0.9, "#ff00ff")
        for hx in mono_pal:
            r, g, b, _ = hex_rgba(hx)
            self.assertEqual((r, g), (g, b))

        dyn_t = build_theme((70, 140, 230), 0.65, "Dynamic")
        exp_t = build_theme((70, 140, 230), 0.65, "Expressive")
        amo_t = build_theme((70, 140, 230), 0.65, "AMOLED")
        mono_t = build_theme((70, 140, 230), 0.65, "Mono")

        self.assertEqual(amo_t["bg"], "#000000")
        for k in ("bg", "card", "field", "accent", "tonal"):
            r, g, b, _ = hex_rgba(mono_t[k])
            self.assertEqual((r, g), (g, b))

        def sat(hx):
            r, g, b, _ = hex_rgba(hx)
            return colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)[1]

        self.assertGreater(sat(exp_t["accent"]), sat(dyn_t["accent"]))
        self.assertGreater(sat(amo_t["accent"]), sat(dyn_t["accent"]))

    def test_local_lyrics_isolates_artists_and_deletes(self):
        with tempfile.TemporaryDirectory() as td:
            lyr = Lyrics()
            with patch("pulse.lyrics.LYRICS_DIR", td):
                song_a = Track("Same Title", "Artist One")
                song_b = Track("Same Title", "Artist Two")
                # Legacy title-only file must not bleed onto a song with a known artist.
                with open(os.path.join(td, "Same Title.txt"), "w", encoding="utf-8") as f:
                    f.write("legacy lyrics\nline two")
                self.assertIsNone(lyr.local_lyrics(song_a))

                lyr.save_lyrics(song_a, "artist one line 1\nartist one line 2")
                self.assertIsNotNone(lyr.local_lyrics(song_a))
                self.assertIsNone(lyr.local_lyrics(song_b))
                self.assertTrue(lyr.delete_lyrics(song_a))
                self.assertIsNone(lyr.local_lyrics(song_a))

    def test_instrumental_helpers_and_no_false_source_suffix(self):
        self.assertTrue(is_instrumental_text("♪ Instrumental track"))
        self.assertFalse(is_instrumental_text("We are dancing"))
        self.assertTrue(looks_instrumental_title("Song Name (Instrumental)"))
        self.assertFalse(looks_instrumental_title("Song Name"))

        lyr = Lyrics()
        track = Track("Calm Drift", "DVRST", duration=180.0)
        with patch.object(lyr, "_fetch_youtube", return_value=(None, False)), \
             patch.object(lyr, "_fetch_lrclib", return_value=({"lines": [], "plain": "♪ Instrumental track", "source": "Source: LRCLIB"}, False)), \
             patch.object(lyr, "_video_for_lyrics", return_value=""), \
             patch.object(lyr, "_fetch_ovh") as mock_ovh:
            found = lyr._fetch_auto(track)
            self.assertIsNotNone(found)
            self.assertTrue(is_instrumental_text(found["plain"]))
            mock_ovh.assert_not_called()

    def test_lyrics_ctrl_instrumental_empty_and_non_persistent_ai(self):
        track = Track("Calm Drift", "DVRST", duration=180.0)
        other = Track("Next Track", "Other", duration=180.0)
        prefs = {"lyric_src": "LRCLIB", "lyric_follow": True, "lyric_guess": False}
        store = {}
        cache = SimpleNamespace(
            get_lyrics=lambda k: store.get(k),
            put_lyrics=lambda k, v: store.__setitem__(k, v),
        )
        root = SimpleNamespace(after=lambda _ms, fn, *args: fn(*args))
        eng = SimpleNamespace(
            prefs=prefs,
            pref=lambda k: prefs[k],
            pref_ver=0,
            list_ver=0,
            cache=cache,
            root=root,
            decoder=None,
            explicit_map={},
            stop_event=SimpleNamespace(is_set=lambda: True),
            save_prefs=lambda: None,
            local_lyrics=lambda _t: None,
            fetch_lyrics=lambda _t, _s: None,
            lyrics_offline=lambda: False,
            _score_lyrics=Lyrics._score_lyrics,
        )
        ctrl = LyricsController(eng, lambda _k: None, lambda: None, lambda _t, _s: None)
        class SyncThread:
            def __init__(self, target=None, args=(), daemon=None):
                self._target, self._args = target, args
            def start(self):
                if self._target:
                    self._target(*self._args)
        with patch("pulse.lyrics_ctrl.threading.Thread", SyncThread), patch("pulse.lyrics_ctrl.asr_align.available", return_value=False):
            ctrl.load(track)
            # Missing manual source must NOT mutate the user's saved lyric_src preference.
            self.assertEqual(prefs["lyric_src"], "LRCLIB")
            self.assertNotIn("Source: LRCLIB", ctrl.lines)

            # Instrumental track hides follow/AI sync state flags.
            store[f"{track.uid}#LRCLIB"] = {"lines": [], "plain": "♪ Instrumental track", "source": "Source: LRCLIB", "match": LYRIC_MATCH, "at": time.time()}
            ctrl.load(track)
            state = ctrl.state_fields(track, prefs)
            self.assertTrue(state["isInstrumental"])
            self.assertFalse(state["hasLyrics"])

            # Switching songs clears manual AI sync state (non-persistent).
            ctrl.ai_uid = track.uid
            prefs["lyric_guess"] = True
            store[f"{other.uid}#LRCLIB"] = {"lines": [{"t": 1.0, "text": "hi"}], "plain": "", "source": "Source: LRCLIB", "match": LYRIC_MATCH, "at": time.time()}
            ctrl.load(other)
            self.assertFalse(prefs["lyric_guess"])
            self.assertEqual(ctrl.ai_uid, "")

    def test_backdrop_mono_is_greyscale(self):
        img = QImage(32, 32, QImage.Format.Format_RGB32)
        img.fill(QColor(220, 40, 40))
        out = covers._make_backdrop(img, 0.5, "#111111", "Frosted", mono=True)
        c = out.pixelColor(48, 48)
        self.assertEqual(c.red(), c.green())
        self.assertEqual(c.green(), c.blue())


if __name__ == "__main__":
    unittest.main()

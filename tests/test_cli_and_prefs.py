import os
import subprocess
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from pulse.engine import Engine
from pulse.library import Track
from pulse.lyrics import Lyrics
from pulse.lyrics_ctrl import LYRIC_MATCH, LyricsController


class TestCliAndControllers(unittest.TestCase):
    def test_lyrics_ctrl_negative_cache_and_auto_self_heal(self):
        track = Track(title="Yalla", artist="Inna", duration=171.66)
        now = time.time()
        store = {
            f"{track.uid}#LRCLIB": {
                "lines": [{"t": 36.58 + i * 3.4, "text": f"line {i}"} for i in range(43)],
                "plain": "",
                "source": "Source: LRCLIB",
                "match": LYRIC_MATCH,
                "at": now,
            },
            f"{track.uid}#YouTube": {
                "lines": [{"t": 9.9 + i * 3.4, "text": f"line {i}"} for i in range(43)],
                "plain": "",
                "source": "Source: Musixmatch",
                "match": LYRIC_MATCH,
                "at": now,
            },
            f"{track.uid}#OVH": {"lines": [], "plain": "", "source": "", "empty": True, "match": LYRIC_MATCH, "at": now},
        }
        cache = SimpleNamespace(
            get_lyrics=lambda k: store.get(k),
            put_lyrics=lambda k, v: store.__setitem__(k, v),
        )
        eng = SimpleNamespace(
            prefs={"lyric_src": "Auto", "lyric_follow": True, "lyric_guess": False},
            cache=cache,
            _score_lyrics=Lyrics._score_lyrics,
        )
        ctrl = LyricsController(eng, lambda _k: None, lambda: None, lambda _t, _s: None)
        empty = ctrl._hydrate_empty(track)
        self.assertIn("OVH", empty)
        self.assertNotIn("YouTube", empty)
        best = ctrl._best_cached_auto(track)
        self.assertEqual(best["source"], "Source: Musixmatch")

    def test_remove_song_returns_bool_and_eq_preset_applies(self):
        eng = object.__new__(Engine)
        eng.playlist = [Track("Alpha", "A"), Track("Beta", "B")]
        eng.current_index = 0
        eng.prefs = {"list_name": "Main"}
        eng.list_ver = eng.pref_ver = 0
        eng._queue_changed = False
        eng.shuffled = False
        eng._unshuffled = None
        eng.radio_artist = ""
        eng.state = "stopped"
        eng.resume = 0.0
        eng.status = ""
        eng.notify = lambda msg: setattr(eng, "status", msg)
        eng.stop = lambda: None
        eng.save_prefs = lambda: None
        with patch("pulse.engine.save_tracks"):
            self.assertFalse(eng.remove_song("Missing"))
            self.assertTrue(eng.remove_song("Alpha"))
            self.assertEqual([t.title for t in eng.playlist], ["Beta"])
        self.assertEqual(eng.apply_eq_preset("bass boost"), "Bass Boost")
        self.assertIsNone(eng.apply_eq_preset("nonexistent"))

    def test_follow_and_ai_sync_pref_coupling(self):
        from pulse.bridge import Core

        fake = MagicMock()
        fake.e.prefs = {"lyric_follow": True, "lyric_guess": True}
        fake.e.pref_ver = 0
        Core.setPref(fake, "lyric_follow", False)
        self.assertFalse(fake.e.prefs["lyric_follow"])
        self.assertFalse(fake.e.prefs["lyric_guess"])
        fake._lyrics.clear_line.assert_called_once()

        Core.setPref(fake, "lyric_guess", True)
        self.assertTrue(fake.e.prefs["lyric_guess"])
        self.assertTrue(fake.e.prefs["lyric_follow"])

    def test_cli_command_mode_smoke(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
        out_help = subprocess.run([sys.executable, os.path.join(root, "cli.py"), "--help"], capture_output=True, text=True, env=env)
        self.assertEqual(out_help.returncode, 0)
        self.assertIn("--lyrics", out_help.stdout)
        self.assertIn("--eq", out_help.stdout)
        self.assertIn("--radio", out_help.stdout)

        with tempfile.TemporaryDirectory() as td:
            # Patch imported constants too so command-mode tests stay isolated from real data/.
            script = (
                "import os, sys; sys.path.insert(0, {!r}); "
                "from pulse import base, config, library, stats; "
                "data = os.path.join({!r}, 'data'); cache = os.path.join({!r}, '.cache'); "
                "os.makedirs(data, exist_ok=True); os.makedirs(cache, exist_ok=True); "
                "config.DATA_DIR = data; config.CACHE_DIR = base.CACHE_DIR = cache; "
                "config.PLAYLIST_PATH = library.PLAYLIST_PATH = os.path.join(data, 'playlist.json'); "
                "config.LISTS_PATH = library.LISTS_PATH = os.path.join(data, 'playlists.json'); "
                "config.PREFS_PATH = base.PREFS_PATH = os.path.join(cache, 'prefs.json'); "
                "config.EXPLICIT_CACHE_PATH = base.EXPLICIT_CACHE_PATH = os.path.join(cache, 'explicit.json'); "
                "stats.STATS_PATH = os.path.join(data, 'stats.json'); "
                "import cli; "
                "rc_miss = cli.run_command_mode(cli.build_parser().parse_args(['--remove', 'No Such Song'])); "
                "rc_eq = cli.run_command_mode(cli.build_parser().parse_args(['--eq', 'list'])); "
                "rc_stats = cli.run_command_mode(cli.build_parser().parse_args(['--stats', '--json'])); "
                "print('RCS', rc_miss, rc_eq, rc_stats)"
            ).format(root, td, td)
            proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, env=env)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("RCS 1 0 0", proc.stdout)
            self.assertIn('"listening"', proc.stdout)
            self.assertIn('"lyric_timing_model"', proc.stdout)


if __name__ == "__main__":
    unittest.main()

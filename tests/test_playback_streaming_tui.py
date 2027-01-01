import io
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from pulse import tui
from pulse.library import Track
from pulse.output import Player
from pulse.streaming import Streaming


class _FakeCache:
    def __init__(self, level="Data Saver"):
        self.level = level

    def has_audio(self, _uid, _vid):
        return False


class _FakeStreamer(Streaming):
    def __init__(self):
        self.playlist = [
            Track(title="One", artist="A", video_id="vid11111111", duration=120.0),
            Track(title="Two", artist="B", video_id="vid22222222", duration=150.0),
        ]
        self.current_index = 0
        self.state = "playing"
        self.pinned = ""
        self.cache = _FakeCache("Custom")
        self.prefs = {"precache_on": True, "cache_ahead": 1}
        self.feeds = {}
        self.resolving = set()

    def pref(self, k):
        return self.prefs.get(k, False)

    def blocked(self, _track):
        return False


class _FakePlayer(Player):
    def __init__(self):
        self.volume = 1.0
        self._level = 1.0
        self._zero_buf = bytes(64)
        self._float_scratch = None
        self._int16_scratch = None
        self._ramp_scratch = None


class _FakeTuiEngine:
    def __init__(self):
        self.playlist = [Track(title="Sky", artist="DVRST", video_id="abc12345678", duration=120.0)]
        self.current_index = 0
        self.state = "stopped"
        self.resume = 0.0
        self.duration = 120.0
        self.volume = 0.7
        self.speed = 1.0
        self.repeat = "off"
        self.shuffled = False
        self.auto_next = True
        self.auto_queue = False
        self.radio_artist = ""
        self._radio_saved = False
        self.status = "Ready"
        self.list_ver = 1
        self.prefs = {"list_name": "Main", "lyric_follow": True, "lyric_src": "Auto"}
        self.cache = _FakeCache("Data Saver")
        self.player = SimpleNamespace(paused=False, started=False, waiting=False, buffering=lambda: False)
        self.stats = SimpleNamespace(summary=lambda: {"plays": 0, "seconds": 0, "streak": 0, "top_tracks": [], "top_artists": []})
        self.decoder = None

    def current(self):
        return self.playlist[self.current_index] if 0 <= self.current_index < len(self.playlist) else None

    def elapsed(self):
        return self.resume

    def pref(self, k):
        return self.prefs.get(k, False)

    def artist_text(self, t):
        return t.artist

    def is_favourite(self, _t):
        return False

    def lists(self):
        return {"Main": self.playlist}


class TestOutputStreamingTui(unittest.TestCase):
    def test_player_dsp_sig_gain_and_scaled(self):
        p = _FakePlayer()
        sig = Player._dsp_sig(1.0)
        self.assertEqual(sig[0], 1.0)
        self.assertEqual(p._gain(), 1.0)
        p.volume = 0.0
        self.assertEqual(p._gain(), 0.0)
        out = p._scaled(bytes(8), 8)
        self.assertEqual(out, bytes(8))
        p._level = 0.5
        p.volume = 1.0
        pcm = np.array([1000, -1000, 2000, -2000], dtype=np.int16).tobytes()
        scaled = np.frombuffer(p._scaled(pcm, len(pcm)), dtype=np.int16)
        self.assertEqual(len(scaled), 4)
        self.assertGreater(int(scaled[2]), 1000)

    def test_streaming_options_age_help_and_upcoming(self):
        s = _FakeStreamer()
        opts = s._ydl_options({"youtube": {"player_client": ["tv"]}})
        self.assertIn("dash", opts["extractor_args"]["youtube"]["skip"])
        self.assertEqual(opts["extractor_args"]["youtube"]["player_client"], ["tv"])

        with patch("pulse.streaming.vault.exists", return_value=False):
            self.assertIn("sign in", Streaming.age_help())
        with patch("pulse.streaming.vault.exists", return_value=True), patch("pulse.streaming.vault.load", return_value=""):
            self.assertIn("can't be read", Streaming.age_help())

        upcoming = s._upcoming()
        self.assertEqual([t.title for t in upcoming], ["Two"])
        self.assertIn("0 of 1", s.precache_status())

    def test_tui_help_and_terminal_render(self):
        lines = tui.help_lines()
        self.assertTrue(any("Play" in ln or "toggle" in ln or "Space" in ln for ln in lines))
        self.assertIsInstance(tui.key_of("toggle"), str)

        eng = _FakeTuiEngine()
        term = tui.Terminal(eng, io.StringIO())
        rendered = term.lines(80, 24)
        self.assertEqual(len(rendered), 24)
        self.assertTrue(any("Sky" in text for text, _ in rendered))


if __name__ == "__main__":
    unittest.main()

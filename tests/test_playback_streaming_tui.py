import io
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from pulse import tui
from pulse.asr_dp import _align_sequence, _build_line_times, _detect_langs, _hint_latin_lang, skeleton
from pulse.buffers import Feed, PcmFile, _RingPcm
from pulse.cache_meta import CacheMetaMixin
from pulse.cli_menu import line_menu, menu_player
from pulse.engine_lists import EngineListsMixin
from pulse.eq_fir import compile_eq_fir
from pulse.library import Track
from pulse.lyrics_common import is_instrumental_text, looks_instrumental_title, query_title, same_song
from pulse.lyrics_probe import best_cached_auto, hydrate_empty, probe_providers
from pulse.output import Player
from pulse.streaming import Streaming
from pulse.streaming_cache import StreamingCacheMixin
from pulse.tui_io import clip, help_lines, key_of, read_keys
from pulse.winmm import _MMTIME, _WAVEFORMATEX, _WAVEHDR, _bind_winmm


class _FakeCache:
    def __init__(self, level="Data Saver"):
        self.level = level
        self.store = {}

    def has_audio(self, _uid, _vid):
        return False

    def get_lyrics(self, key):
        return self.store.get(key)

    def put_lyrics(self, key, val):
        self.store[key] = val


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
        self.assertEqual(Player._dsp_sig(1.0)[0], 1.0)
        self.assertEqual(p._gain(), 1.0)
        p.volume = 0.0
        self.assertEqual(p._gain(), 0.0)
        self.assertEqual(p._scaled(bytes(8), 8), bytes(8))
        p._level = 0.5
        p.volume = 1.0
        pcm = np.array([1000, -1000, 2000, -2000], dtype=np.int16).tobytes()
        scaled = np.frombuffer(p._scaled(pcm, len(pcm)), dtype=np.int16)
        self.assertEqual(len(scaled), 4)
        self.assertGreater(int(scaled[2]), 1000)

    def test_streaming_options_age_help_and_upcoming(self):
        self.assertTrue(issubclass(Streaming, StreamingCacheMixin))
        s = _FakeStreamer()
        opts = s._ydl_options({"youtube": {"player_client": ["tv"]}})
        self.assertIn("dash", opts["extractor_args"]["youtube"]["skip"])
        with patch("pulse.streaming.vault.exists", return_value=False):
            self.assertIn("sign in", Streaming.age_help())
        with patch("pulse.streaming.vault.exists", return_value=True), patch("pulse.streaming.vault.load", return_value=""):
            self.assertIn("can't be read", Streaming.age_help())
        self.assertEqual([t.title for t in s._upcoming()], ["Two"])
        self.assertIn("0 of 1", s.precache_status())

    def test_tui_help_io_cli_menu_and_terminal_render(self):
        self.assertTrue(help_lines())
        self.assertIsInstance(key_of("toggle"), str)
        self.assertEqual(clip("abcdef", 4), "abc…")
        self.assertTrue(callable(read_keys))
        self.assertTrue(callable(line_menu))

        eng = _FakeTuiEngine()
        term = tui.Terminal(eng, io.StringIO())
        rendered = term.lines(80, 24)
        self.assertEqual(len(rendered), 24)
        self.assertTrue(any("Sky" in text for text, _ in rendered))

        menu_cls = menu_player(tui, True)
        menu = menu_cls(eng, io.StringIO())
        self.assertTrue(menu.in_menu())
        self.assertTrue(menu.items())
        self.assertTrue(menu.screen_lines())


class TestExtractedSubmodules(unittest.TestCase):
    def test_buffers_and_eq_fir_and_winmm(self):
        pcm = PcmFile()
        pcm.extend(b"abcdef")
        self.assertEqual(pcm[1:4], b"bcd")
        pcm.reset()
        self.assertEqual(len(pcm), 0)
        pcm.close()

        ring = _RingPcm(max_bytes=8)
        ring.extend(b"0123456789")
        self.assertEqual(ring[2:10], b"23456789")
        ring.close()

        feed = Feed()
        feed.append(b"xyz")
        chunk, ver, _, _ = feed.read_since(0, 0)
        self.assertEqual((chunk, ver), (b"xyz", 0))
        feed.restart()
        self.assertEqual(feed.size(), 0)

        spec, ok = compile_eq_fir((0.0, 2.0, 0.0, -1.0, 1.0), np)
        self.assertTrue(ok)
        self.assertGreater(spec.shape[0], 0)

        self.assertTrue(hasattr(_WAVEFORMATEX, "_fields_"))
        self.assertTrue(hasattr(_WAVEHDR, "_fields_"))
        self.assertTrue(hasattr(_MMTIME, "_fields_"))
        wm, k32 = _bind_winmm()
        self.assertIsNotNone(wm)
        self.assertIsNotNone(k32)

    def test_asr_dp_and_lyrics_helpers(self):
        self.assertEqual(skeleton("Kamrre"), skeleton("kamre"))
        self.assertEqual(_hint_latin_lang("dil mera tera hai nahi pyaar mein hum tum"), "hi")
        self.assertEqual(_detect_langs("hello world"), [None])
        m = _align_sequence([(0, "hello", "hl")], [(1.0, 1.5, "hello", "hello", "hl")])
        self.assertIn(0, m)
        lines, frac = _build_line_times(["hello"], [(0, "hello", "hl")], m, 10.0)
        self.assertEqual(len(lines), 1)
        self.assertGreater(frac, 0.0)

        self.assertTrue(is_instrumental_text("[Instrumental]"))
        self.assertTrue(looks_instrumental_title("Song (Karaoke)"))
        self.assertEqual(query_title("Sky (Official Audio)"), "Sky")
        t = Track(title="Sky", artist="DVRST", duration=180.0)
        self.assertTrue(same_song(t, "Sky", "DVRST", 180.0))

        ctrl = SimpleNamespace(
            e=SimpleNamespace(cache=_FakeCache(), _score_lyrics=lambda d, _t: len(d.get("lines", [])), stop_event=SimpleNamespace(is_set=lambda: True)),
            empty_sources={}, req=1, key=t.uid, on_refresh=lambda: None,
        )
        ctrl.e.cache.put_lyrics(f"{t.uid}#LRCLIB", {"lines": [{"t": 1.0, "text": "a"}], "plain": "", "match": 6, "at": 1e12})
        self.assertIsInstance(hydrate_empty(ctrl, t, 6, 3600), set)
        self.assertIsNotNone(best_cached_auto(ctrl, t, 6))
        probe_providers(ctrl, t, 1, 6, 3600)

    def test_cache_meta_and_engine_lists_present(self):
        self.assertTrue(hasattr(CacheMetaMixin, "get_cover"))
        self.assertTrue(hasattr(CacheMetaMixin, "put_lyrics"))
        self.assertTrue(hasattr(EngineListsMixin, "rename_list"))
        self.assertTrue(hasattr(EngineListsMixin, "toggle_favourite"))
        with tempfile.TemporaryDirectory() as td:
            self.assertTrue(os.path.isdir(td))


if __name__ == "__main__":
    unittest.main()

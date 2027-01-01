import os
import tempfile
import unittest
from unittest.mock import patch

from pulse import shortcuts
from pulse.engine import Engine
from pulse.library import Track
from pulse.links import is_link, is_youtube_list, normalize_link, share_url, spotify_title
from pulse.online import Online
from pulse.util import has_artist, split_artists


def _engine(tracks):
    eng = object.__new__(Engine)
    eng.playlist = list(tracks)
    eng.current_index = 0
    eng.prefs = {"list_name": "Main", "block_explicit": False}
    eng.list_ver = 0
    eng.pref_ver = 0
    eng._queue_changed = False
    eng.save_prefs = lambda: None
    eng.shuffled = False
    eng._unshuffled = None
    eng.radio_artist = ""
    eng._before_radio = None
    eng._radio_preexisting = set()
    eng._radio_saved = False
    eng._favourites = None
    eng.status = ""
    eng.resume = 0.0
    eng.notify = lambda msg: setattr(eng, "status", msg)
    eng.stop = lambda: None
    eng.play_song = lambda i, **kw: setattr(eng, "current_index", i)
    eng.fetch_cover = lambda _u, _th: None
    eng.track_from = lambda it: Track(it["title"], it.get("artist", "Unknown Artist"),
                                      duration=it.get("duration", 180), video_id=it.get("video_id", ""),
                                      explicit=it.get("explicit", False))
    eng.blocked = lambda t: bool(eng.prefs.get("block_explicit") and t.explicit)
    return eng


class TestArtistRadioAndLinks(unittest.TestCase):
    def test_strict_artist_matching(self):
        self.assertTrue(has_artist("DVRST, $atori Zoom", "DVRST"))
        self.assertTrue(has_artist("DVRST - Topic", "dvrst"))
        self.assertTrue(has_artist("Artist A feat. DVRST", "DVRST"))
        self.assertFalse(has_artist("DVRSTX", "DVRST"))
        self.assertFalse(has_artist("Mandrake", "Drake"))
        self.assertEqual(split_artists("DVRST, $atori Zoom, DVRST"), ["DVRST", "$atori Zoom"])

    def test_normalize_and_classify_links(self):
        self.assertEqual(
            normalize_link("youtu.be/4-0IMf3Dq04?si=abc123&utm_source=x"),
            "https://youtu.be/4-0IMf3Dq04",
        )
        self.assertEqual(
            normalize_link("spotify:track:4uLU6hMCjMI75M1A2tKUQC"),
            "https://open.spotify.com/track/4uLU6hMCjMI75M1A2tKUQC",
        )
        self.assertEqual(
            normalize_link("list=PL12345"),
            "https://music.youtube.com/playlist?list=PL12345",
        )
        self.assertTrue(is_link("www.youtube.com/watch?v=abc"))
        self.assertFalse(is_link("Still Breathing DVRST"))
        self.assertTrue(is_youtube_list("https://music.youtube.com/playlist?list=PL123"))
        self.assertFalse(is_youtube_list("https://www.youtube.com/watch?v=abc&list=RDabc"))
        self.assertEqual(share_url({"video_id": "abc123"}), "https://music.youtube.com/watch?v=abc123")
        with self.assertRaises(ValueError):
            spotify_title("https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M")

    def test_artist_radio_is_strict_and_non_destructive(self):
        original = [Track("Keep 1", "Other"), Track("Keep 2", "Someone")]
        eng = _engine(original)
        saved = []
        candidates = [
            {"title": "Close Eyes", "artist": "DVRST", "video_id": "1"},
            {"title": "Still Breathing", "artist": "DVRST, $atori Zoom", "video_id": "2"},
            {"title": "Fake Match", "artist": "DVRST Tribute", "video_id": "3"},
            {"title": "Unrelated", "artist": "Other Artist", "video_id": "4"},
        ]
        with patch("pulse.engine_lists.save_tracks", side_effect=lambda tr, _n: saved.append(list(tr))), patch("pulse.engine.save_tracks", side_effect=lambda tr, _n: saved.append(list(tr))):
            eng.start_artist_radio("DVRST", candidates)
            self.assertEqual(eng.radio_artist, "DVRST")
            self.assertEqual({t.title for t in eng.playlist}, {"Close Eyes", "Still Breathing"})
            self.assertEqual([t.title for t in saved[-1]], ["Keep 1", "Keep 2"])
            # Saving during radio must never overwrite user's saved playlist
            before = len(saved)
            eng.save_playlist()
            self.assertEqual(len(saved), before)
            eng.stop_artist_radio()
            self.assertEqual(eng.radio_artist, "")
            self.assertEqual([t.title for t in eng.playlist], ["Keep 1", "Keep 2"])

    def test_radio_frees_unsaved_cache_and_keeps_saved_radio(self):
        import threading
        from pulse.bridge import Core
        from pulse.util import track_hash
        original = [Track("Keep 1", "Other")]
        eng = _engine(original)
        eng.lists = lambda: {"Main": [{"title": "Keep 1", "artist": "Other", "uid": original[0].uid}]}
        forgotten = []
        eng.cache = type("C", (), {
            "lock": threading.Lock(),
            "audio_keys": {track_hash(original[0].uid)},
            "disk_index": {},
            "ram": {},
            "forget": lambda _s, uid, _th="": forgotten.append(uid),
        })()
        items = [{"title": "Close Eyes", "artist": "DVRST", "video_id": "1"}]
        with patch("pulse.engine_lists.save_tracks"), patch("pulse.engine.save_tracks"):
            eng.start_artist_radio("DVRST", items)
            eng.stop_artist_radio()
            self.assertEqual(forgotten, [Track("Close Eyes", "DVRST").uid])
            forgotten.clear()
            with patch("pulse.engine_lists.add_list", return_value="DVRST Radio"):
                eng.start_artist_radio("DVRST", items)
                saved_name = eng.save_artist_radio()
                self.assertEqual(saved_name, "DVRST Radio")
                eng.stop_artist_radio()
            self.assertEqual(forgotten, [])
        # Also verify precache and show_related share the exact same keys
        t = Track("Still Breathing", "DVRST", video_id="4-0IMf3Dq04")
        mk, dk = Core._related_keys(t)
        self.assertEqual(mk[0], "4-0IMf3Dq04")
        self.assertTrue(dk.startswith("4-0IMf3Dq04|"))

    def test_toggle_favourite_handles_reloaded_copy(self):
        t1 = Track("Song A", "Artist A")
        t2 = Track("Song A", "Artist A")  # distinct object with same uid
        eng = _engine([t1])
        eng.prefs["list_name"] = "Favourites"
        eng.lists = lambda: {"Favourites": [{"title": "Song A", "artist": "Artist A", "uid": t1.uid}]}
        eng.current = lambda: t2
        eng.save_prefs = lambda: None
        with patch("pulse.engine_lists.save_tracks"), patch("pulse.engine.save_tracks"):
            eng.toggle_favourite()
        self.assertEqual(eng.playlist, [])

    def test_related_ranking_dedup_filter_and_diversity(self):
        online = object.__new__(Online)
        online.blocked = lambda _t: False
        online.track_from = lambda it: Track(it["title"], it.get("artist", ""))
        seed = Track("Still Breathing", "DVRST", duration=190, video_id="seed")
        b1 = [
            {"title": "Still Breathing (Remix)", "artist": "DVRST", "duration": 190, "video_id": "x1"},
            {"title": "Skit", "artist": "DVRST", "duration": 12, "video_id": "x2"},
            {"title": "Alpha", "artist": "DVRST", "duration": 185, "video_id": "a1"},
            {"title": "Beta", "artist": "DVRST", "duration": 195, "video_id": "a2"},
            {"title": "Gamma", "artist": "DVRST", "duration": 180, "video_id": "a3"},
            {"title": "Delta", "artist": "Kordhell", "duration": 188, "video_id": "k1"},
        ]
        b2 = [
            {"title": "Delta", "artist": "Kordhell", "duration": 188, "video_id": "k1"},
            {"title": "Alpha", "artist": "DVRST", "duration": 185, "video_id": "a1_dup"},
        ]
        ranked = online._rank_candidates([(1.2, b1), (1.0, b2)], seed, {"seed"}, set(), {"dvrst"}, diversify=True)
        titles = [r["title"] for r in ranked]
        self.assertNotIn("Still Breathing (Remix)", titles)
        self.assertNotIn("Skit", titles)
        self.assertEqual(titles.count("Alpha"), 1)
        self.assertEqual(titles[0], "Alpha")  # consensus + seed artist
        self.assertEqual(titles[1], "Delta")  # consensus + artist diversity beats Beta/Gamma

    def test_simplified_shortcuts_are_unique_and_migrated(self):
        all_keys = [k for _a, _l, defaults in shortcuts.ACTIONS for k in defaults]
        self.assertEqual(len(all_keys), len(set(all_keys)), "Duplicate default shortcut key!")
        self.assertFalse(any("Shift+" in k for k in all_keys), "Shift combo remained in defaults!")
        self.assertFalse(any("G then" in k for k, _ in shortcuts.FIXED), "G chord remained in FIXED!")
        with tempfile.TemporaryDirectory() as td:
            old_path = os.path.join(td, "keys.json")
            with open(old_path, "w", encoding="utf-8") as fh:
                fh.write('{"toggle": [";"], "back10": ["H"]}')
            with patch.object(shortcuts, "KEYS_PATH", old_path):
                shortcuts._loaded.stamp = None
                loaded = shortcuts.bindings()
                self.assertEqual(loaded["toggle"], ["Space"])
                self.assertNotIn("back10", loaded)


if __name__ == "__main__":
    unittest.main()

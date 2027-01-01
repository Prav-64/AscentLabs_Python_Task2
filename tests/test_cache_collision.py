import tempfile
import unittest

from pulse.cache import Cache
from pulse.library import Track
from pulse.lyrics import Lyrics
from pulse.playback import Playback
from pulse.util import artist_parts


class TestCacheCollision(unittest.TestCase):
    def test_artist_parts_keeps_collabs_and_normalizes_order(self):
        self.assertEqual(artist_parts("DVRST"), ("dvrst",))
        self.assertEqual(artist_parts("DVRST, $atori Zoom"), ("$atori zoom", "dvrst"))
        self.assertEqual(artist_parts("$atori Zoom, DVRST"), ("$atori zoom", "dvrst"))
        self.assertEqual(artist_parts("DVRST feat. $atori Zoom"), ("$atori zoom", "dvrst"))
        self.assertEqual(artist_parts("DVRST - Topic"), ("dvrst",))

    def test_cache_does_not_mix_solo_and_collab_same_title(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Cache(tmp)
            solo_uid = "Still Breathing|DVRST"
            collab_uid = "Still Breathing|DVRST, $atori Zoom"
            cache.put_audio(solo_uid, b"x" * 8192, {"video_id": "g0dwpmeH0N0", "artist": "DVRST", "duration": 194.0})

            self.assertTrue(cache.has_audio(solo_uid, "g0dwpmeH0N0"))
            self.assertFalse(cache.has_audio(collab_uid, "4-0IMf3Dq04"))
            self.assertFalse(cache.has_audio(collab_uid, ""))
            self.assertIsNotNone(cache.find(collab_uid, "g0dwpmeH0N0"))
            self.assertIsNone(cache.find(solo_uid, "4-0IMf3Dq04"))

    def test_cache_matches_reordered_collab_only_without_vid_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Cache(tmp)
            cache.put_audio(
                "Still Breathing|DVRST, $atori Zoom",
                b"y" * 8192,
                {"video_id": "4-0IMf3Dq04", "artist": "DVRST, $atori Zoom", "duration": 189.0},
            )
            self.assertTrue(cache.has_audio("Still Breathing|$atori Zoom, DVRST", ""))
            self.assertTrue(cache.has_audio("Still Breathing|DVRST feat. $atori Zoom", "4-0IMf3Dq04"))
            self.assertFalse(cache.has_audio("Still Breathing|$atori Zoom, DVRST", "g0dwpmeH0N0"))
            self.assertFalse(cache.has_audio("Still Breathing|DVRST", ""))

    def test_cache_get_audio_strips_mismatched_identity_on_alias(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Cache(tmp)
            cache.put_audio(
                "Still Breathing|DVRST, $atori Zoom",
                b"z" * 8192,
                {"video_id": "4-0IMf3Dq04", "artist": "DVRST, $atori Zoom", "duration": 189.0},
            )
            saved = cache.get_audio("Still Breathing|$atori Zoom, DVRST", "")
            self.assertIsNotNone(saved)
            self.assertNotIn("uid", saved[1])
            self.assertNotIn("artist", saved[1])

    def test_lyrics_same_song_distinguishes_solo_and_collab(self):
        solo = Track(title="Still Breathing", artist="DVRST", duration=194.0)
        collab = Track(title="Still Breathing", artist="DVRST, $atori Zoom", duration=189.0)
        self.assertFalse(Lyrics._same_song(solo, "Still Breathing", "DVRST, $atori Zoom", 191.0))
        self.assertFalse(Lyrics._same_song(collab, "Still Breathing", "DVRST", 191.0))
        self.assertTrue(Lyrics._same_song(collab, "Still Breathing", "$atori Zoom, DVRST", 189.0))

    def test_playback_started_never_poisons_track_from_mismatched_cache(self):
        saved = []

        class _Feed:
            def __init__(self):
                self.from_cache = True
                self.meta = {"uid": "Still Breathing|DVRST", "video_id": "g0dwpmeH0N0", "artist": "DVRST", "duration": 194.0}

        class _Dec:
            def __init__(self):
                self.feed = _Feed()

        class _Fake(Playback):
            def __init__(self):
                self.song = Track(title="Still Breathing", artist="DVRST, $atori Zoom", duration=189.0, video_id="4-0IMf3Dq04")
                self.decoder = _Dec()
                self.state = "loading"

            def current(self):
                return self.song

            def save_playlist(self):
                saved.append(True)

        player = _Fake()
        player._started()
        self.assertEqual(player.state, "playing")
        self.assertEqual(player.song.video_id, "4-0IMf3Dq04")
        self.assertEqual(player.song.artist, "DVRST, $atori Zoom")
        self.assertEqual(player.song.duration, 189.0)
        self.assertFalse(saved)


if __name__ == "__main__":
    unittest.main()

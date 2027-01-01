import sys
import types
import unittest
from unittest.mock import patch

from pulse.engine import Engine
from pulse.library import Track


def _make_engine(tracks):
    eng = object.__new__(Engine)
    eng.playlist = list(tracks)
    eng.current_index = 1
    eng.prefs = {"list_name": "TestList"}
    eng.list_ver = 0
    eng._queue_changed = False
    eng.shuffled = False
    eng._unshuffled = None
    eng.radio_artist = ""
    eng._before_radio = None
    eng.status = ""
    eng.notify = lambda msg: setattr(eng, "status", msg)
    eng.stop = lambda: None
    eng.resume = 0.0
    eng.explicit_map = {}
    eng.blocked = lambda _t: False
    eng.track_from = lambda item: Track(item["title"], item.get("artist", "Artist"))
    eng.fetch_cover = lambda _u, _th: None
    return eng


class TestShuffleUnshuffle(unittest.TestCase):
    def test_shuffle_does_not_modify_saved_order_and_unshuffle_restores(self):
        original = [Track(f"Song {i}", f"Artist {i}") for i in range(8)]
        eng = _make_engine(original)
        active = eng.playlist[eng.current_index]
        saved_snapshots = []

        with patch("pulse.engine.save_tracks", side_effect=lambda tracks, _name: saved_snapshots.append(list(tracks))):
            eng.reorder("shuffle")
            self.assertTrue(eng.shuffled)
            self.assertIs(eng.current(), active)
            # Disk snapshot must match original unshuffled order
            self.assertEqual([t.uid for t in saved_snapshots[-1]], [t.uid for t in original])
            self.assertEqual({t.uid for t in eng.playlist}, {t.uid for t in original})

            eng.reorder("shuffle")
            self.assertFalse(eng.shuffled)
            self.assertIsNone(eng._unshuffled)
            self.assertIs(eng.current(), active)
            self.assertEqual([t.uid for t in eng.playlist], [t.uid for t in original])
            self.assertEqual([t.uid for t in saved_snapshots[-1]], [t.uid for t in original])

    def test_add_and_remove_sync_while_shuffled(self):
        original = [Track(f"Song {i}", "A") for i in range(5)]
        eng = _make_engine(original)
        removed_target = original[3]

        with patch("pulse.engine.save_tracks"):
            eng.reorder("shuffle")
            eng.commit_track({"title": "New Song", "artist": "B"})
            idx = next(i for i, t in enumerate(eng.playlist) if t is removed_target)
            eng.remove_song("", idx)

            eng.reorder("shuffle")
            self.assertFalse(eng.shuffled)
            expected_uids = [t.uid for t in original if t is not removed_target] + [Track("New Song", "B").uid]
            self.assertEqual([t.uid for t in eng.playlist], expected_uids)

    def test_sort_resets_shuffled_state(self):
        original = [Track("C", "A"), Track("A", "A"), Track("B", "A")]
        eng = _make_engine(original)
        saved_snapshots = []

        with patch("pulse.engine.save_tracks", side_effect=lambda tracks, _name: saved_snapshots.append(list(tracks))):
            eng.reorder("shuffle")
            self.assertTrue(eng.shuffled)
            eng.reorder("sort", 0)
            self.assertFalse(eng.shuffled)
            self.assertIsNone(eng._unshuffled)
            self.assertEqual([t.title for t in eng.playlist], ["A", "B", "C"])
            self.assertEqual([t.title for t in saved_snapshots[-1]], ["A", "B", "C"])


if __name__ == "__main__":
    unittest.main()

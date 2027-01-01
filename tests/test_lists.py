import json
import os
import tempfile
import unittest
from unittest.mock import patch

from pulse import library


class TestLists(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = os.path.join(self._tmp.name, "playlists.json")
        self._patch = patch.object(library, "LISTS_PATH", self.path)
        self._patch.start()
        self.addCleanup(self._patch.stop)
        library._store.lists, library._store.stamp = {}, None
        library._store.version = library._store.saved = 0

    def test_changes_are_visible_at_once_and_reach_disk(self):
        library.save_tracks([library.Track("One")], "A")
        library.add_list("B", [{"title": "Two"}])
        self.assertTrue(library.rename_list("A", "C"))
        self.assertEqual(list(library.read_lists()), ["C", "B"])
        library.flush_lists()
        with open(self.path, encoding="utf-8") as fh:
            self.assertEqual(list(json.load(fh)), ["C", "B"])

    def test_outside_edits_are_picked_up_and_reads_are_copies(self):
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump({"A": ["One"]}, fh)
        library.read_lists()["A"].clear()
        self.assertEqual([song["title"] for song in library.read_lists()["A"]], ["One"])
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump({"Other": ["Two", "Three"]}, fh)
        self.assertEqual(list(library.read_lists()), ["Other"])


if __name__ == "__main__":
    unittest.main()

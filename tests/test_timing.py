import json
import os
import tempfile
import unittest
from unittest.mock import patch

from pulse import timing
from pulse.library import matches
from pulse.util import spread_lines


class TestTiming(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = os.path.join(self._tmp.name, "timing.json")
        self._patches = [
            patch.object(timing, "MODEL_PATH", self.path),
            patch.object(timing._state, "model", None),
            patch.object(timing, "_cached_weights", {}),
        ]
        for p in self._patches:
            p.start()
            self.addCleanup(p.stop)

    def test_model_learns_that_long_lines_take_longer(self):
        before = timing.weights("latin")[1]
        for song in range(20):
            at, lines = 10.0 + song, []
            for n in range(20):
                words = 1 + n % 5
                lines.append({"t": at, "text": "la " * words})
                at += words * 1.5
            timing.learn(lines, 200)
        self.assertGreater(timing.weights("latin")[1] + timing.weights("latin")[2], before)
        out = spread_lines("la\nla la la la la\nla\nla", 120)
        self.assertGreater(out[2]["t"] - out[1]["t"], out[1]["t"] - out[0]["t"])
        info = timing.stats()
        self.assertEqual(info["songs"], 20)
        self.assertEqual(info["scripts"]["latin"]["songs"], 20)

    def test_syllable_counter_handles_english_hindi_punjabi_and_quotes(self):
        self.assertEqual(timing.syllable_count("time love alone"), 4)
        self.assertEqual(timing.syllable_count("little people"), 4)
        self.assertEqual(timing.syllable_count("I’m “alone” — yes…"), 4)
        self.assertEqual(timing.syllable_count("नमस्ते"), 3)
        self.assertEqual(timing.syllable_count("ਪੰਜਾਬ"), 3)
        self.assertEqual(timing.detect_script("नमस्ते दुनिया"), "indic")
        self.assertEqual(timing.detect_script("hello world"), "latin")
        self.assertEqual(timing.features("Wait, ohhh yeahhh (yeah)", False)[3], 1.0)
        self.assertEqual(timing.features("Wait, ohhh yeahhh (yeah)", False)[4], 2.0)
        self.assertEqual(timing.features("Wait, ohhh yeahhh (yeah)", False)[5], 1.0)

    def test_model_migrates_old_shape_and_learns_outro(self):
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump({"xx": [[1.0] * 4 for _ in range(4)], "xy": [1.0] * 4, "intro": 0.1, "songs": 5, "seen": []}, fh)
        self.assertEqual(len(timing.weights("global")), len(timing.PRIOR))
        lines = [{"t": 12.0 + i * 3.0, "text": "hello world again"} for i in range(12)]
        timing.learn(lines, 80.0)
        self.assertGreater(timing.outro(), 0.05)
        self.assertGreater(timing.intro(), 0.07)

    def test_fuzzy_search_ranks_exact_and_typo_matches(self):
        rows = [
            {"title": "Stay With Me", "artist": "Sam Smith"},
            {"title": "Stay Alone", "artist": "DVRST"},
            {"title": "Night Drive", "artist": "DVRST"},
            {"title": "Blinding Lights", "artist": "The Weeknd"},
        ]
        self.assertEqual(matches("stay alone", rows)[0], 1)
        self.assertEqual(matches("blindng lites", rows)[0], 3)


if __name__ == "__main__":
    unittest.main()

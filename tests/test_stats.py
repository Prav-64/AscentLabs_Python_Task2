import datetime
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from pulse.stats import Stats


class StatsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "stats.json")
        self.song = SimpleNamespace(uid="a", title="Fall", artist="DVRST")

    def play(self, stats, seconds, turn=1):
        with mock.patch("time.monotonic") as clock:
            stats.last = stats.saved = 0
            for tick in range(1, seconds + 1):
                clock.return_value = tick
                stats.listen(True, turn, "Mix", self.song, 150)

    def test_skips_are_not_plays(self):
        stats = Stats(self.path)
        self.play(stats, 10)
        self.assertEqual(stats.summary()["plays"], 0)

    def test_counted_once_and_kept(self):
        stats = Stats(self.path)
        self.play(stats, 100)
        stats.save()
        again = Stats(self.path).summary()
        self.assertEqual((again["plays"], again["streak"], again["today"]), (1, 1, "1 min"))

    def test_lists_rank_by_time_heard_with_favourites_first(self):
        stats = Stats(self.path)
        stats.lists = {"Chill": 5, "Mix": 20, "Gone": 500}
        self.assertEqual(stats.ranked(["Chill", "Favourites", "Mix"], "Favourites"), ["Favourites", "Mix", "Chill"])

    def test_streak_survives_until_today_is_over(self):
        stats = Stats(self.path)
        stats.days = {"2026-12-27": 5, "2026-12-28": 5}
        self.assertEqual(stats.summary(datetime.date(2026, 12, 29))["streak"], 2)


if __name__ == "__main__":
    unittest.main()

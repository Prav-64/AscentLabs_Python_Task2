import unittest

from pulse.library import Track
from pulse.lyrics import Lyrics
from pulse.util import line_at, parse_lrc


class TestLyrics(unittest.TestCase):
    def test_parse_lrc_sorts_lines_and_applies_offset(self):
        self.assertEqual(
            parse_lrc("[offset:+500]\n[00:20.00]b\n[00:10.00]a"),
            [{"t": 9.5, "text": "a"}, {"t": 19.5, "text": "b"}],
        )

    def test_line_at_handles_playback_and_seeks(self):
        times = [1.0, 2.0, 3.0]
        self.assertEqual(
            [line_at(times, at, hint) for at, hint in ((0.5, -1), (1.0, -1), (2.5, 0), (1.5, 2), (9, 0))],
            [-1, 0, 1, 0, 2],
        )
        self.assertEqual(line_at([], 5), -1)

    def test_other_versions_of_a_song_are_rejected(self):
        track = Track(title="Song", artist="Someone", duration=200)
        self.assertTrue(Lyrics._same_song(track, "Song", "Someone", 202))
        self.assertFalse(Lyrics._same_song(track, "Song", "Someone", 207))


if __name__ == "__main__":
    unittest.main()

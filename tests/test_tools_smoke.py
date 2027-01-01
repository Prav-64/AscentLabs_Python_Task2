import os
import tempfile
import unittest
from PIL import Image

import sample_run
from tools import capture, make_gif, train_timing, video


class TestScriptsAndTools(unittest.TestCase):
    def test_sample_run_steps_well_formed(self):
        self.assertTrue(sample_run.STEPS)
        for text, wait in sample_run.STEPS:
            self.assertIsInstance(text, str)
            self.assertGreaterEqual(wait, 0)

    def test_video_compose_and_font(self):
        font = video.load_font()
        self.assertIsNotNone(font)
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "in.png")
            Image.new("RGBA", (320, 180), (40, 80, 120, 255)).save(src)
            composed = video.compose(src, "Pulse Test", font)
            self.assertEqual(composed.size, video.SIZE)

    def test_make_gif_constants_and_signature(self):
        self.assertGreater(make_gif.FPS, 0)
        self.assertGreater(make_gif.WIDTH, 0)
        self.assertTrue(callable(make_gif.make_gif))

    def test_capture_and_train_timing_helpers(self):
        self.assertTrue(callable(capture.showcase))
        self.assertTrue(callable(train_timing.train_text_mlp))
        self.assertIsInstance(capture.ROOT, str)


if __name__ == "__main__":
    unittest.main()

import os
import tempfile
import unittest

import numpy as np
from PIL import Image

import sample_run
from tools.capture import ROOT, showcase
from tools.make_gif import FPS, WIDTH, make_gif
from tools.train_timing import train_text_mlp
from tools.video import SIZE, compose, load_font, load_scenes


class TestScriptsAndTools(unittest.TestCase):
    def test_sample_run_steps_well_formed(self):
        self.assertTrue(sample_run.STEPS)
        for text, wait in sample_run.STEPS:
            self.assertIsInstance(text, str)
            self.assertGreaterEqual(wait, 0)

    def test_video_compose_load_font_and_scenes(self):
        font = load_font()
        self.assertIsNotNone(font)
        self.assertIsInstance(load_scenes(), list)
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "in.png")
            Image.new("RGBA", (320, 180), (40, 80, 120, 255)).save(src)
            composed = compose(src, "Pulse Test", font)
            self.assertEqual(composed.size, SIZE)

    def test_make_gif_encodes_tiny_clip(self):
        import imageio_ffmpeg
        self.assertGreater(FPS, 0)
        self.assertGreater(WIDTH, 0)
        shots = [
            (Image.new("RGB", (64, 36), (20, 40, 80)), 60),
            (Image.new("RGB", (64, 36), (80, 40, 20)), 60),
        ]
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "tiny.gif")
            make_gif(shots, out, ffmpeg=imageio_ffmpeg.get_ffmpeg_exe(), fps=25, width=64)
            self.assertTrue(os.path.isfile(out))
            self.assertGreater(os.path.getsize(out), 0)

    def test_train_timing_trains_tiny_mlp(self):
        rng = np.random.default_rng(0)
        x = rng.normal(size=(16, 14)).astype(np.float32)
        y = np.linspace(0.5, 1.5, 16, dtype=np.float32)
        mlp = train_text_mlp(x, y, hidden=6, epochs=10)
        self.assertIn("w1", mlp)
        self.assertEqual(len(mlp["mean"]), 14)

    def test_capture_helpers(self):
        self.assertTrue(callable(showcase))
        self.assertIsInstance(ROOT, str)


if __name__ == "__main__":
    unittest.main()

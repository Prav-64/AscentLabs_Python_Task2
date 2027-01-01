import unittest

import numpy as np

from pulse.aura import Lights
from pulse.spectrum import spectrum


def tone(hz):
    wave = (np.sin(2 * np.pi * hz * np.arange(2048) / 48000) * 20000).astype(np.int16)
    return np.repeat(wave, 2).tobytes()


class TestLevels(unittest.TestCase):
    def test_silence_is_dark_and_flat(self):
        quiet = bytes(8192)
        self.assertEqual(spectrum(quiet, 1.0), [0.0] * 32)
        self.assertEqual(spectrum(quiet, 1.0, True), [0.0] * 32)
        self.assertEqual(Lights().step(quiet, 0.016), [0.0] * 5)

    def test_bass_lights_the_low_end(self):
        bars = spectrum(tone(90), 1.0)
        self.assertGreater(max(bars[:10]), max(bars[20:]))
        lights = Lights()
        for _ in range(30):
            out = lights.step(tone(90), 0.016)
        self.assertGreater(out[0], 0.3)
        self.assertGreater(0.3, out[4])
        self.assertTrue(all(0 <= value <= 1 for value in bars + out))


if __name__ == "__main__":
    unittest.main()

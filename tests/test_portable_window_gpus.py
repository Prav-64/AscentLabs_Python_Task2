import ctypes
import unittest
from types import SimpleNamespace

import numpy as np
from PySide6.QtGui import QGuiApplication

from pulse import gpus, portable, window


def _app():
    return QGuiApplication.instance() or QGuiApplication([])


class TestPortable(unittest.TestCase):
    def test_events_and_audio_output_lifecycle(self):
        out, events = portable.bind()
        self.assertEqual(events.CreateEventW(), 0)
        events.SetEvent(0)
        events.WaitForSingleObject(0, 5)
        events.CloseHandle(0)

        pcm = np.array([2000, -2000, 4000, -4000], dtype=np.int16).tobytes()
        buf = ctypes.create_string_buffer(pcm, len(pcm))
        hdr = SimpleNamespace(dwFlags=0, lpData=ctypes.addressof(buf), dwBufferLength=len(pcm))
        self.assertEqual(out.waveOutPrepareHeader(), 0)
        self.assertEqual(out.waveOutUnprepareHeader(), 0)
        self.assertEqual(out.waveOutWrite(0, SimpleNamespace(_obj=hdr), 0), 0)
        out.waveOutSetVolume(0, 0xFFFF)
        dest = bytearray(len(pcm))
        out._fill(dest, 2)
        self.assertEqual(bytes(dest), pcm)
        self.assertEqual(hdr.dwFlags & 1, 1)
        out.waveOutPause(0)
        self.assertTrue(out.paused)
        out.waveOutRestart(0)
        self.assertFalse(out.paused)
        info = SimpleNamespace(_obj=SimpleNamespace(wType=0, cb=0))
        out.waveOutGetPosition(0, info, 0)
        self.assertEqual(info._obj.cb, len(pcm))
        out.waveOutReset(0)
        self.assertEqual(out.played, 0)
        out.waveOutClose(0)


class TestWindowAndGpus(unittest.TestCase):
    def test_window_make_icon_variants(self):
        _app()
        for style in ("Note", "Disc", "Wave", "Custom"):
            icon = window.make_icon(style, "#44aa88", "")
            self.assertFalse(icon.isNull())
            self.assertTrue(len(icon.availableSizes()) >= 1)

    def test_gpus_adapters_returns_list(self):
        found = gpus.adapters()
        self.assertIsInstance(found, list)
        for item in found:
            self.assertEqual(len(item), 2)
            self.assertIsInstance(item[0], int)
            self.assertIsInstance(item[1], str)


if __name__ == "__main__":
    unittest.main()

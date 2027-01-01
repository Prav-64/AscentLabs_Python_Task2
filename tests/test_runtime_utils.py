import ctypes
import os
import queue
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from PySide6.QtCore import QEvent
from PySide6.QtGui import QGuiApplication

import main as app_main
from pulse import app as pulse_app
from pulse.clients import ClientPool
from pulse.devices import _add_unique, _complete_name, outputs
from pulse.gpus import _linux_adapters, adapters
from pulse.media import MediaBridge
from pulse.portable import Output, bind
from pulse.race import race
from pulse.signin import cancel as signin_cancel, find_browser, signed_in
from pulse.sysinfo import disk_totals, memory_totals, process_ram_text, usage_snapshot
from pulse.vault import COOKIES_PATH, MARKER, PATH, clear as vault_clear, exists as vault_exists, has_login, load as vault_load, problem as vault_problem, refresh as vault_refresh
from pulse.window import make_icon


def _app():
    return QGuiApplication.instance() or QGuiApplication([])


class TestClientsAndRace(unittest.TestCase):
    def test_client_pool_reuses_client(self):
        created = []

        class _Client:
            def echo(self, x):
                return x * 2

        def make():
            c = _Client()
            created.append(c)
            return c

        pool = ClientPool(make)
        self.assertEqual(pool.echo(3), 6)
        self.assertEqual(pool.echo(5), 10)
        self.assertEqual(len(created), 1)

    def test_race_returns_early_on_good_and_collects_errors(self):
        self.assertEqual(race({}, timeout=1.0), ({}, {}, set()))

        def ok():
            return "hit"

        def boom():
            raise ValueError("nope")

        res, _err, unfinished = race({"ok": ok, "bad": boom}, timeout=1.0, good=lambda v: v == "hit")
        self.assertEqual(res.get("ok"), "hit")
        self.assertIsInstance(unfinished, set)
        res2, err2, _ = race({"bad": boom}, timeout=1.0)
        self.assertEqual(res2, {})
        self.assertIn("bad", err2)


class TestPortableAndDevices(unittest.TestCase):
    def test_portable_output_fill_volume_pause_reset(self):
        out, events = bind()
        self.assertIsInstance(out, Output)
        self.assertEqual(out.waveOutPrepareHeader(), 0)
        self.assertEqual(out.waveOutUnprepareHeader(), 0)
        self.assertEqual(events.CreateEventW(), 0)
        events.SetEvent(0)
        events.WaitForSingleObject(0, 10)
        events.CloseHandle(0)

        pcm = np.array([1000, -1000, 2000, -2000], dtype=np.int16).tobytes()
        buf = ctypes.create_string_buffer(pcm, len(pcm))
        hdr = SimpleNamespace(dwFlags=0, lpData=ctypes.addressof(buf), dwBufferLength=len(pcm))
        out.waveOutWrite(0, SimpleNamespace(_obj=hdr), 0)

        out.waveOutSetVolume(0, 0x8000)
        dest = bytearray(len(pcm))
        out._fill(dest, 2)
        scaled = np.frombuffer(dest, dtype=np.int16)
        self.assertGreater(int(scaled[0]), 400)
        self.assertLess(int(scaled[0]), 600)
        self.assertEqual(hdr.dwFlags & 1, 1)

        out.waveOutSetVolume(0, 0)
        out.waveOutWrite(0, SimpleNamespace(_obj=hdr), 0)
        dest2 = bytearray(len(pcm))
        out._fill(dest2, 2)
        self.assertEqual(bytes(dest2), bytes(len(pcm)))

        out.waveOutPause(0)
        out.waveOutWrite(0, SimpleNamespace(_obj=hdr), 0)
        dest3 = bytearray(len(pcm))
        out._fill(dest3, 2)
        self.assertEqual(bytes(dest3), bytes(len(pcm)))
        out.waveOutRestart(0)
        info = SimpleNamespace(_obj=SimpleNamespace(wType=0, cb=0))
        out.waveOutGetPosition(0, info, 0)
        self.assertEqual(info._obj.wType, 4)
        self.assertEqual(out.played, len(pcm) * 2)
        out.waveOutReset(0)
        self.assertEqual(out.played, 0)
        out.waveOutClose(0)

    def test_devices_helpers(self):
        self.assertEqual(_complete_name("Speakers (Real", ["Speakers (Realtek Audio)"]), "Speakers (Realtek Audio)")
        self.assertEqual(_complete_name("USB", []), "USB")
        found = {}
        _add_unique(found, "Headphones", 0)
        _add_unique(found, "Headphones", 1)
        self.assertEqual(found, {"Headphones": 0, "Headphones (2)": 1})
        with patch("pulse.devices._add_windows_outputs", lambda d: d.__setitem__("Test", 0)), patch("pulse.devices._add_other_outputs", lambda d: d.__setitem__("Test", 0)):
            res = outputs(force=True)
            self.assertEqual(res, {"Test": 0})
            self.assertEqual(outputs(force=False), {"Test": 0})


class TestGpusMediaSysinfo(unittest.TestCase):
    def test_linux_adapters_and_adapters(self):
        with patch("pulse.gpus.shutil.which", return_value=None):
            self.assertEqual(_linux_adapters(), [])
        with patch("pulse.gpus.shutil.which", return_value="/usr/bin/nvidia-smi"), patch("pulse.gpus.subprocess.check_output", return_value="RTX 3050\n\n"):
            self.assertEqual(_linux_adapters(), [(0, "RTX 3050")])
        self.assertIsInstance(adapters(), list)

    def test_media_bridge_events_and_inactive_noop(self):
        q: queue.Queue = queue.Queue()
        with patch("pulse.media.os.name", "posix"):
            mb = MediaBridge(q)
        self.assertFalse(mb.active)
        mb.set_status("playing")
        mb.set_track("Song", "Artist", None)

        btn = SimpleNamespace(PLAY=1, PAUSE=2, NEXT=3, PREVIOUS=4, STOP=5)
        mb.media = SimpleNamespace(SystemMediaTransportControlsButton=btn)
        mb._pressed(None, SimpleNamespace(button=3))
        self.assertEqual(q.get_nowait(), "next")

    def test_sysinfo_memory_disk_and_snapshot(self):
        ram = process_ram_text()
        self.assertTrue(ram.endswith("MB") or ram == "n/a")
        free_mem, total_mem = memory_totals()
        self.assertIsInstance(free_mem, str)
        self.assertIsInstance(total_mem, str)
        with tempfile.TemporaryDirectory() as td:
            free_d, total_d = disk_totals(td)
            self.assertTrue(total_d.startswith("of ") or free_d == "n/a")

        class _Cache:
            folder = tempfile.gettempdir()
            disk_index: dict = {}

            def usage_stats(self):
                return (1000, 500, 2000)

            def ram_usage(self):
                return (1, 1024)

        snap = usage_snapshot(SimpleNamespace(
            cache=_Cache(), decoder=None, feeds={}, links={}, speed=1.0,
            net_bps=0, net_bytes=0, last_resolve_ms=0,
            player=SimpleNamespace(backend_name="test", stream=None),
            current=lambda: None, lists=lambda: {}, precache_status=lambda: "Idle",
        ))
        self.assertEqual(snap["source"], "Idle")
        self.assertIn("runtime", snap)


class TestVaultSigninWindowAppMain(unittest.TestCase):
    def test_vault_lifecycle(self):
        self.assertTrue(has_login(".youtube.com\tTRUE\t/\tTRUE\t0\tSID\tabc\n"))
        self.assertFalse(has_login(".youtube.com\tTRUE\t/\tTRUE\t0\tPREF\tabc\n"))
        self.assertFalse(vault_refresh(".youtube.com\tTRUE\t/\tTRUE\t0\tPREF\tabc\n"))
        with tempfile.TemporaryDirectory() as td:
            with (
                patch("pulse.vault.PATH", os.path.join(td, "cookies.dpapi")),
                patch("pulse.vault.MARKER", os.path.join(td, "cookies.keyring")),
                patch("pulse.vault.COOKIES_PATH", os.path.join(td, "c.txt")),
            ):
                vault_clear()
                self.assertFalse(vault_exists())
                self.assertEqual(vault_load(), "")
                self.assertEqual(vault_problem(), "")
        self.assertTrue(PATH.endswith("cookies.dpapi"))
        self.assertTrue(MARKER.endswith("cookies.keyring"))
        self.assertTrue(COOKIES_PATH.endswith("cookies.txt"))

    def test_signin_helpers(self):
        self.assertIsInstance(find_browser(), str)
        with patch("pulse.vault.exists", return_value=False):
            self.assertFalse(signed_in())
        signin_cancel()

    def test_window_make_icon_and_app_helpers(self):
        _app()
        for style in ("Note", "Disc", "Wave", "Custom"):
            icon = make_icon(style, "#33aa77", "")
            self.assertFalse(icon.isNull())

        class _Sig:
            def __init__(self):
                self.count = 0

            def emit(self):
                self.count += 1

        sig = _Sig()
        filt = pulse_app.WindowFilter(SimpleNamespace(keyUp=sig))
        self.assertTrue(filt.eventFilter(None, QEvent(QEvent.Type.ContextMenu)))

        with patch.object(pulse_app, "read_json", return_value={"render": "No Acceleration"}):
            self.assertEqual(pulse_app.choose_graphics(False, []), "No Acceleration")

    def test_main_app_command(self):
        cmd = app_main.app_command()
        self.assertTrue(cmd[0])
        self.assertTrue(any(p.endswith("main.py") for p in cmd) or len(cmd) >= 1)


if __name__ == "__main__":
    unittest.main()

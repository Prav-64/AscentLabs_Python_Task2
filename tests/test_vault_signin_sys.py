import os
import tempfile
import unittest
from types import SimpleNamespace

from pulse import signin, sysinfo, vault
from pulse.util import fmt_bytes


class TestVault(unittest.TestCase):
    def test_has_login_and_refresh_contract(self):
        good = "# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t0\tLOGIN_INFO\txyz\n"
        bad = "# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t0\tPREF\tabc\n"
        self.assertTrue(vault.has_login(good))
        self.assertFalse(vault.has_login(bad))
        self.assertFalse(vault.refresh(bad))

    def test_exists_load_problem_and_clear_lifecycle(self):
        orig_path, orig_marker, orig_cookies = vault.PATH, vault.MARKER, vault.COOKIES_PATH
        try:
            with tempfile.TemporaryDirectory() as td:
                vault.PATH = os.path.join(td, "cookies.dpapi")
                vault.MARKER = os.path.join(td, "cookies.keyring")
                vault.COOKIES_PATH = os.path.join(td, "cookies.txt")
                vault.clear()
                self.assertFalse(vault.exists())
                self.assertEqual(vault.load(), "")
                self.assertEqual(vault.problem(), "")
                self.assertFalse(vault.refresh("x\tSID\ty"))
                vault.clear()
        finally:
            vault.PATH, vault.MARKER, vault.COOKIES_PATH = orig_path, orig_marker, orig_cookies


class TestSignin(unittest.TestCase):
    def test_find_browser_and_cancel(self):
        found = signin.find_browser()
        self.assertIsInstance(found, str)
        self.assertIsInstance(signin.signed_in(), bool)
        signin.cancel()


class TestSysinfo(unittest.TestCase):
    def test_process_ram_memory_and_disk_totals(self):
        ram = sysinfo.process_ram_text()
        self.assertTrue(ram.endswith("MB") or ram == "n/a")
        free_m, total_m = sysinfo.memory_totals()
        self.assertIsInstance(free_m, str)
        self.assertIsInstance(total_m, str)
        with tempfile.TemporaryDirectory() as td:
            free_d, total_d = sysinfo.disk_totals(td)
            self.assertTrue(total_d.startswith("of ") or free_d == "n/a")
        self.assertEqual(fmt_bytes(1024), "1.0 KB")

    def test_usage_snapshot_shape(self):
        class _Cache:
            folder = tempfile.gettempdir()
            disk_index: dict = {}

            def usage_stats(self):
                return (1000, 500, 2000)

            def ram_usage(self):
                return (1, 1024)

        fake_e = SimpleNamespace(
            cache=_Cache(),
            decoder=None,
            feeds={},
            links={},
            speed=1.0,
            net_bps=0,
            net_bytes=0,
            last_resolve_ms=0,
            player=SimpleNamespace(backend_name="test", stream=None),
            current=lambda: None,
            lists=lambda: {},
            precache_status=lambda: "Idle",
        )
        snap = sysinfo.usage_snapshot(fake_e)
        self.assertEqual(snap["source"], "Idle")
        self.assertEqual(snap["songs"], 0)
        self.assertIn("runtime", snap)


if __name__ == "__main__":
    unittest.main()

import unittest
from unittest.mock import MagicMock

try:
    from pulse.bridge import Core
except ImportError:
    Core = None


@unittest.skipIf(Core is None, "PySide6 is required for Core action tests")
class TestActions(unittest.TestCase):
    @staticmethod
    def _core(**engine):
        fake = MagicMock(ACTIONS=Core.ACTIONS)
        prefs = {}
        fake.e.configure_mock(state="playing", prefs=prefs, pref=lambda k: prefs.get(k, False), pref_ver=0, **engine)
        return fake

    def test_transport_reaches_the_engine_and_redraws(self):
        fake = self._core()
        self.assertEqual(Core.act(fake, "next"), 0)
        fake.e.play_next.assert_called_once_with()
        fake.refresh.assert_called_once_with()

    def test_toggle_resumes_a_stopped_song(self):
        fake = self._core(resume=12.0, current_index=3)
        fake.e.state = "stopped"
        Core.act(fake, "toggle")
        fake.e.play_song.assert_called_once_with(3, at=12.0)

    def test_only_look_changes_are_saved(self):
        fake = self._core()
        Core.act(fake, "onexit")
        self.assertEqual(fake.e.prefs, {"clear_on_exit": True})
        self.assertEqual(fake.e.pref_ver, 1)
        fake.e.save_prefs.assert_called_once_with()

    def test_unknown_action_is_harmless(self):
        fake = self._core()
        Core.act(fake, "nope")
        self.assertFalse(fake.e.save_prefs.called)
        fake.refresh.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()

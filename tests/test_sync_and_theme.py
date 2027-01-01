import json
import queue
import socket
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from pulse.audio import _stop_proc
from pulse.library import Track
from pulse.sync import MAX_LINE_BYTES, Peer, Sync
from pulse.theme import blend, build_theme, extract_seed_color, fallback_seed, hex_colorref, hex_rgba, hsv_hex, theme_palette
from pulse.track_model import TrackModel
from pulse.util import track_hash
from pulse.win_view import window_in_view


def _fake_engine(playlist=None):
    cache = SimpleNamespace(changes=0, level="Data Saver", disk=False, remote=None, has_audio=lambda u, v: False, _touched=MagicMock())
    player = SimpleNamespace(paused=False, started=True, waiting=False, gen=1, buffering=lambda: False, reload_dsp=MagicMock())
    e = SimpleNamespace(
        playlist=list(playlist or []),
        current_index=0 if playlist else -1,
        state="stopped",
        duration=180.0,
        resume=12.5,
        volume=0.7,
        speed=1.0,
        repeat="off",
        auto_next=True,
        auto_queue=False,
        status="Ready",
        signin_needed=False,
        list_ver=1,
        pref_ver=1,
        prefs={"theme_mode": "Dynamic", "volume": 0.7, "last": "x"},
        cache=cache,
        player=player,
        eq_changed=None,
        elapsed=lambda: 25.0,
        pref=lambda k: e.prefs.get(k, False),
        save_prefs=MagicMock(),
        save_playlist=MagicMock(),
        save_explicit_map=MagicMock(),
        set_volume=MagicMock(),
        play_song=MagicMock(),
        toggle_play=MagicMock(),
        play_next=MagicMock(),
        play_prev=MagicMock(),
        stop=MagicMock(),
        seek_to=MagicMock(),
        set_resume=MagicMock(),
        set_speed=MagicMock(),
        cycle_repeat=MagicMock(),
        toggle_auto=MagicMock(),
        reorder=MagicMock(),
        move_track=MagicMock(),
        move_to=MagicMock(),
        remove_song=MagicMock(),
        add_song=MagicMock(),
        commit_track=MagicMock(),
        queue_next=MagicMock(),
        import_yt=MagicMock(),
        playlist_op=MagicMock(),
        open_list=MagicMock(),
        set_cache_level=MagicMock(),
        set_cache_option=MagicMock(),
        clear_cache=MagicMock(),
        refresh_audio=MagicMock(),
        repair_current=MagicMock(),
    )
    return e


def _make_sync(engine):
    with patch.object(Sync, "_connect", lambda self: None), patch("pulse.sync._token", return_value="tok123"):
        return Sync(engine)


class TestSyncProtocol(unittest.TestCase):
    def test_snapshot_apply_and_elapsed(self):
        track = Track(title="Sky", artist="DVRST", video_id="abc12345678", duration=180.0)
        leader_e = _fake_engine([track])
        leader_e.state = "playing"
        leader_e.cache.has_audio = lambda u, v: True
        leader = _make_sync(leader_e)
        snap = leader._snapshot()
        self.assertEqual(snap["cached"], [track_hash(track.uid)])
        self.assertNotIn("volume", snap["prefs"])
        self.assertNotIn("last", snap["prefs"])

        follower_e = _fake_engine()
        follower = _make_sync(follower_e)
        follower.leader = MagicMock()
        snap_with_tracks = {**snap, "tracks": [{"title": "Sky", "artist": "DVRST", "video_id": "abc12345678", "duration": 180.0}]}
        follower._apply(snap_with_tracks)

        self.assertEqual(len(follower_e.playlist), 1)
        self.assertEqual(follower_e.playlist[0].title, "Sky")
        self.assertEqual(follower_e.cache.remote, {track_hash(track.uid)})
        self.assertEqual(follower_e.state, "playing")

        elapsed = follower._elapsed()
        self.assertGreaterEqual(elapsed, 25.0)
        self.assertLessEqual(elapsed, 180.0)

        follower.last["waiting"] = True
        self.assertEqual(follower._elapsed(), 25.0)
        follower.last["state"] = "stopped"
        self.assertEqual(follower._elapsed(), 0.0)

    def test_serve_auth_and_command_allowlist(self):
        e = _fake_engine()
        s = _make_sync(e)
        bad_peer = SimpleNamespace(ready=False, close=MagicMock())
        s.peers.append(bad_peer)
        s._serve(bad_peer, {"hello": "wrong"})
        self.assertNotIn(bad_peer, s.peers)
        bad_peer.close.assert_called_once()

        good_peer = SimpleNamespace(ready=False, close=MagicMock())
        s.peers.append(good_peer)
        s._serve(good_peer, {"hello": "tok123"})
        self.assertTrue(good_peer.ready)

        s._serve(good_peer, {"cmd": "seek_to", "args": [42.0], "kwargs": {}})
        s.original["seek_to"].assert_called_once_with(42.0)

        e.bogus = MagicMock()
        s._serve(good_peer, {"cmd": "bogus", "args": [], "kwargs": {}})
        e.bogus.assert_not_called()

    def test_peer_rejects_oversized_and_non_dict(self):
        a, b = socket.socketpair()
        inbox: queue.Queue = queue.Queue()
        peer = Peer(a, inbox)
        try:
            b.sendall(b"[1, 2, 3]\n" + json.dumps({"ok": True}).encode() + b"\n")
            _, msg = inbox.get(timeout=2)
            self.assertEqual(msg, {"ok": True})
            b.sendall(b"x" * (MAX_LINE_BYTES + 16) + b"\n")
            _, sentinel = inbox.get(timeout=2)
            self.assertIsNone(sentinel)
        finally:
            peer.close()
            b.close()


class TestThemeAndHelpers(unittest.TestCase):
    def test_color_helpers_and_theme_modes(self):
        self.assertEqual(hex_rgba("#102030", 99), (16, 32, 48, 99))
        self.assertEqual(hex_colorref("#112233"), 0x332211)
        self.assertEqual(hsv_hex(0.0, 0.0, 1.0), "#ffffff")
        self.assertEqual(blend("#000000", "#ffffff", 0.5), "#7f7f7f")
        self.assertEqual(fallback_seed("same"), fallback_seed("same"))
        self.assertEqual(extract_seed_color(b"not-an-image", "k"), fallback_seed("k"))

        grey_dyn = build_theme((128, 128, 128), 0.9, "Dynamic")
        r, g, b, _ = hex_rgba(grey_dyn["accent"])
        self.assertEqual((r, g), (g, b))

        amoled = build_theme((40, 120, 220), 0.8, "AMOLED")
        self.assertEqual(amoled["bg"], "#000000")

        mono = theme_palette(["#ff2244", "#00cc88"], "Mono", 1.0, "#ff00ff")
        for hx in mono:
            r, g, b, _ = hex_rgba(hx)
            self.assertEqual((r, g), (g, b))

    def test_window_in_view_and_stop_proc(self):
        self.assertTrue(window_in_view(None))
        with patch("pulse.win_view.os.name", "posix"):
            self.assertTrue(window_in_view(SimpleNamespace()))

        _stop_proc(None)
        proc = MagicMock(spec=subprocess.Popen)
        proc.stdin = MagicMock()
        proc.stdout = MagicMock()
        proc.stdout.close.side_effect = OSError("already closed")
        proc.wait.side_effect = subprocess.TimeoutExpired("ffmpeg", 2)
        _stop_proc(proc, wait_timeout=0.01)
        proc.kill.assert_called_once()
        proc.stdin.close.assert_called_once()

    def test_track_model_crud(self):
        model = TrackModel()
        row1 = {"title": "A", "artist": "X", "dur": "1:00", "art": "", "explicit": False, "cached": False}
        row2 = {"title": "B", "artist": "Y", "dur": "2:00", "art": "", "explicit": True, "cached": True}
        model.update([row1, row2])
        self.assertEqual(model.rowCount(), 2)
        roles = {v: k for k, v in model.roleNames().items()}
        self.assertEqual(model.data(model.index(1), roles[b"title"]), "B")
        row1b = {**row1, "cached": True}
        model.update([row1b])
        self.assertEqual(model.rowCount(), 1)
        self.assertTrue(model.data(model.index(0), roles[b"cached"]))


if __name__ == "__main__":
    unittest.main()

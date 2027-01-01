import json
import queue
import socket
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from pulse.buffers import stop_proc as _stop_proc
from pulse.library import Track
from pulse.sync import MAX_LINE_BYTES, Peer, Sync
from pulse.theme import blend, build_theme, extract_seed_color, fallback_seed, hex_colorref, hex_rgba, hsv_hex, theme_palette
from pulse.track_model import TrackModel
from pulse.util import track_hash
from pulse.win_view import window_in_view


class _Spy:
    def __init__(self):
        self.calls = []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))


def _fake_engine(playlist=None):
    cache = SimpleNamespace(
        changes=0, level="Data Saver", disk=False, remote=None,
        has_audio=lambda u, v: False, _touched=_Spy(),
    )
    player = SimpleNamespace(
        paused=False, started=True, waiting=False, gen=1,
        buffering=lambda: False, reload_dsp=_Spy(),
    )
    spies = {
        "save_prefs": _Spy(), "save_playlist": _Spy(), "save_explicit_map": _Spy(),
        "set_volume": _Spy(), "play_song": _Spy(), "toggle_play": _Spy(),
        "play_next": _Spy(), "play_prev": _Spy(), "stop": _Spy(), "seek_to": _Spy(),
        "set_resume": _Spy(), "set_speed": _Spy(), "cycle_repeat": _Spy(),
        "toggle_auto": _Spy(), "reorder": _Spy(), "move_track": _Spy(),
        "move_to": _Spy(), "remove_song": _Spy(), "add_song": _Spy(),
        "commit_track": _Spy(), "queue_next": _Spy(), "import_yt": _Spy(),
        "playlist_op": _Spy(), "open_list": _Spy(), "set_cache_level": _Spy(),
        "set_cache_option": _Spy(), "clear_cache": _Spy(), "refresh_audio": _Spy(),
        "repair_current": _Spy(),
    }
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
        **spies,
    )
    e.pref = lambda k: e.prefs.get(k, False)
    return e


def _make_sync(engine):
    with patch.object(Sync, "_connect", lambda self: None), patch("pulse.sync._token", return_value="tok123"):
        return Sync(engine)


class _FakePipe:
    def __init__(self, fail=False):
        self.closed = False
        self.fail = fail

    def close(self):
        self.closed = True
        if self.fail:
            raise OSError("already closed")


class _FakeProc:
    def __init__(self):
        self.stdin = _FakePipe()
        self.stdout = _FakePipe(fail=True)
        self.killed = False

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        raise subprocess.TimeoutExpired("ffmpeg", timeout or 0)


class _FakePeer:
    def __init__(self):
        self.ready = False
        self.closed = False

    def close(self):
        self.closed = True

    def send(self, _msg):
        pass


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
        follower.leader = _FakePeer()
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
        bad_peer = _FakePeer()
        s.peers.append(bad_peer)
        s._serve(bad_peer, {"hello": "wrong"})
        self.assertNotIn(bad_peer, s.peers)
        self.assertTrue(bad_peer.closed)

        good_peer = _FakePeer()
        s.peers.append(good_peer)
        s._serve(good_peer, {"hello": "tok123"})
        self.assertTrue(good_peer.ready)

        s._serve(good_peer, {"cmd": "seek_to", "args": [42.0], "kwargs": {}})
        self.assertEqual(s.original["seek_to"].calls, [((42.0,), {})])

        e.bogus = _Spy()
        s._serve(good_peer, {"cmd": "bogus", "args": [], "kwargs": {}})
        self.assertEqual(e.bogus.calls, [])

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
        proc = _FakeProc()
        _stop_proc(proc, wait_timeout=0.01)
        self.assertTrue(proc.killed)
        self.assertTrue(proc.stdin.closed)
        self.assertTrue(proc.stdout.closed)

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

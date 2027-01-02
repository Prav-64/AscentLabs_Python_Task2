"""Keeps every open Pulse window and terminal showing and controlling the same player.

The first one opened plays the sound. The others mirror it and send their controls to it.
If it closes, one of the others carries on from the same spot.
"""
import hmac
import logging
import json
import os
import queue
import secrets
import socket
import threading
import time
import zlib
from dataclasses import asdict

from pulse.audio import Stretch
from pulse.config import APP_DIR, CACHE_DIR
from pulse.library import Track
from pulse.util import ERRORS, track_hash

log = logging.getLogger(__name__)

PORT = 49200 + zlib.crc32(os.path.abspath(APP_DIR).encode()) % 10000
TOKEN_PATH = os.path.join(CACHE_DIR, "link.key")
COMMANDS = ("play_song", "toggle_play", "play_next", "play_prev", "stop", "seek_to", "set_resume", "set_speed",
            "set_volume", "cycle_repeat", "toggle_auto", "reorder", "move_track", "move_to", "remove_song", "add_song",
            "commit_track", "queue_next", "import_yt", "playlist_op", "open_list", "set_cache_level",
            "set_cache_option", "clear_cache", "refresh_audio", "repair_current")
OWN_PREFS = ("last", "pos", "volume", "cache_level", "auto_next", "auto_queue")


def _token() -> str:
    os.makedirs(CACHE_DIR, exist_ok=True)
    try:
        fd = os.open(TOKEN_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(secrets.token_hex(16))
    except FileExistsError:
        pass
    with open(TOKEN_PATH, encoding="utf-8") as f:
        return f.read().strip()


MAX_LINE_BYTES = 16 << 20


class Peer:
    def __init__(self, sock: socket.socket, inbox: queue.Queue):
        self.sock, self.inbox = sock, inbox
        self.out: queue.Queue = queue.Queue(maxsize=200)
        self.ready = False
        self.sent_ver = None
        for job in (self._read, self._write):
            threading.Thread(target=job, daemon=True).start()

    def send(self, message: dict):
        try:
            self.out.put_nowait(json.dumps(message).encode() + b"\n")
        except queue.Full:
            self.close()

    def _read(self):
        try:
            with self.sock.makefile("rb") as lines:
                while True:
                    line = lines.readline(MAX_LINE_BYTES + 1)
                    if not line:
                        break
                    if len(line) > MAX_LINE_BYTES:
                        raise ValueError("Sync message exceeded max size")
                    payload = json.loads(line)
                    if not isinstance(payload, dict):
                        continue
                    self.inbox.put((self, payload))
        except (OSError, ValueError):
            log.debug("ignored", exc_info=True)
        self.inbox.put((self, None))

    def _write(self):
        try:
            while (data := self.out.get()) is not None:
                self.sock.sendall(data)
        except OSError:
            log.debug("ignored", exc_info=True)

    def close(self):
        try:
            self.out.put_nowait(None)
        except queue.Full:
            pass
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            log.debug("ignored", exc_info=True)
        self.sock.close()


class Sync:
    def __init__(self, engine, connect: bool = True):
        self.e = engine
        self.inbox: queue.Queue = queue.Queue()
        self.peers: list[Peer] = []
        self.server = None
        self.leader: Peer | None = None
        self.token = _token() if connect else ""
        self.closed = False
        self.last: dict = {}
        self.seen_prefs = dict(engine.prefs)
        self.original = {}
        if not connect:
            return
        for name in COMMANDS:
            self._forward(name)
        for name in ("save_prefs", "save_playlist", "save_explicit_map", "elapsed"):
            self.original[name] = getattr(engine, name)
        engine.save_prefs = self._save_prefs
        engine.save_playlist = lambda: None if self.follower else self.original["save_playlist"]()
        engine.save_explicit_map = lambda: None if self.follower else self.original["save_explicit_map"]()
        engine.elapsed = self._elapsed
        self._connect()
        # A follower needs the current state before its first command.
        deadline = time.monotonic() + 2
        while self.follower and not self.last and time.monotonic() < deadline:
            self.pump()
            time.sleep(0.02)

    @property
    def follower(self) -> bool:
        return self.leader is not None

    def _forward(self, name):
        original = self.original[name] = getattr(self.e, name)

        def run(*args, **kwargs):
            if self.follower:
                self.leader.send({"cmd": name, "args": args, "kwargs": kwargs})
            else:
                return original(*args, **kwargs)

        setattr(self.e, name, run)

    def _connect(self):
        """Become the leader if the port is free, otherwise follow whoever holds it."""
        self.leader = None
        server = socket.socket()
        try:
            if os.name != "nt":
                server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server.bind(("127.0.0.1", PORT))
            server.listen()
        except OSError:
            server.close()
            try:
                sock = socket.create_connection(("127.0.0.1", PORT), 1)
                sock.settimeout(None)
            except OSError:
                return
            self.leader = Peer(sock, self.inbox)
            self.leader.send({"hello": self.token})
            return
        self.server = server
        threading.Thread(target=self._accept, args=(server,), daemon=True).start()

    def _accept(self, server):
        while not self.closed:
            try:
                sock, _ = server.accept()
            except OSError:
                return
            self.peers.append(Peer(sock, self.inbox))

    def pump(self):
        if self.closed:
            return
        while not self.inbox.empty():
            peer, message = self.inbox.get()
            try:
                if message is None:
                    self._lost(peer)
                elif peer is self.leader:
                    self._apply(message)
                elif peer in self.peers:
                    self._serve(peer, message)
            except ERRORS as exc:
                print(f"[Sync] {exc}")
        if not self.follower and self.peers:
            self._broadcast()

    def _lost(self, peer):
        if peer in self.peers:
            self.peers.remove(peer)
            peer.close()
        elif peer is self.leader:
            peer.close()
            self._connect()
            if not self.follower:
                self._take_over()

    def _take_over(self):
        e, last = self.e, self.last
        e.cache.remote = None
        state, at = last.get("state", "stopped"), last.get("pos", 0.0)
        e.state = "stopped"
        if state == "stopped":
            e.resume = at
        else:
            e.play_song(e.current_index, at=at, paused=state == "paused")

    def _serve(self, peer, message):
        if not peer.ready:
            hello = message.get("hello")
            peer.ready = isinstance(hello, str) and bool(self.token) and hmac.compare_digest(hello, self.token)
            if not peer.ready:
                self.peers.remove(peer)
                peer.close()
        elif message.get("cmd") in COMMANDS:
            args, kwargs = message.get("args"), message.get("kwargs")
            if isinstance(args, list) and isinstance(kwargs, dict):
                getattr(self.e, message["cmd"])(*args, **kwargs)
        elif "prefs" in message:
            self._take_prefs(message["prefs"])

    def _take_prefs(self, changed: dict):
        from pulse.config import PREF_DEFAULTS
        from pulse.util import clean_prefs
        if not isinstance(changed, dict):
            return
        filtered = {k: v for k, v in changed.items() if k not in OWN_PREFS}
        cleaned = clean_prefs(filtered, PREF_DEFAULTS)
        if not cleaned:
            return
        e = self.e
        e.prefs.update(cleaned)
        if "eq" in cleaned:
            self._use_eq(cleaned["eq"])
            e.player.reload_dsp()
        if "vol_guard" in cleaned:
            e.set_volume(e.volume)
        e.pref_ver += 1
        e.save_prefs()

    def _use_eq(self, gains):
        Stretch.set_eq(gains)
        if self.e.eq_changed:
            self.e.eq_changed()

    def _snapshot(self) -> dict:
        e = self.e
        player = e.player
        cache_key = (e.list_ver, e.cache.changes)
        if getattr(self, "_cached_key", None) != cache_key:
            self._cached_key = cache_key
            self._cached_ids = [track_hash(t.uid) for t in e.playlist if e.cache.has_audio(t.uid, t.video_id)]
        return {
            "state": e.state, "index": e.current_index, "pos": e.elapsed() if e.state != "stopped" else e.resume,
            "duration": e.duration, "volume": e.volume, "speed": e.speed, "repeat": e.repeat,
            "auto_next": e.auto_next, "auto_queue": e.auto_queue, "status": e.status, "level": e.cache.level,
            "paused": player.paused, "started": player.started, "waiting": player.waiting or player.buffering(),
            "gen": player.gen, "signin_needed": e.signin_needed,
            "cached": self._cached_ids,
            "prefs": {k: v for k, v in e.prefs.items() if k not in OWN_PREFS},
        }

    def _broadcast(self):
        snapshot = self._snapshot()
        for peer in list(self.peers):
            if not peer.ready:
                continue
            message = dict(snapshot)
            if peer.sent_ver != self.e.list_ver:
                peer.sent_ver = self.e.list_ver
                message["tracks"] = [asdict(t) for t in self.e.playlist]
            peer.send(message)

    def _apply(self, data: dict):
        e, before = self.e, self.last
        if "tracks" in data:
            e.playlist = [Track(**item) for item in data["tracks"]]
            e.list_ver += 1
        e.state, e.current_index, e.duration = data["state"], data["index"], data["duration"]
        e.volume, e.speed, e.repeat = data["volume"], data["speed"], data["repeat"]
        e.auto_next, e.auto_queue = data["auto_next"], data["auto_queue"]
        e.signin_needed, e.cache.level = data["signin_needed"], data["level"]
        e.resume = data["pos"] if e.state == "stopped" else 0.0
        for name in ("paused", "started", "waiting", "gen"):
            setattr(e.player, name, data[name])
        if data["status"] != before.get("status"):
            e.status = data["status"]
        if data["cached"] != before.get("cached"):
            old, e.cache.remote = e.cache.remote, set(data["cached"])
            if old is None:
                e.list_ver += 1
            else:
                for key in old ^ e.cache.remote:
                    e.cache._touched(key)
        if data["prefs"] != before.get("prefs"):
            eq = data["prefs"].get("eq")
            if eq and eq != e.prefs.get("eq"):
                self._use_eq(eq)
            e.prefs.update(data["prefs"])
            self.seen_prefs = dict(e.prefs)
            e.cache.disk = bool(e.pref("cache_disk"))
            e.pref_ver += 1
        self.last = dict(data, at=time.monotonic())

    def _elapsed(self) -> float:
        if not self.follower or not self.last:
            return self.original["elapsed"]()
        last = self.last
        if last["state"] != "playing" or last["waiting"]:
            return last["pos"] if last["state"] != "stopped" else 0.0
        return min(last["duration"], last["pos"] + (time.monotonic() - last["at"]) * last["speed"])

    def _save_prefs(self, force: bool = False):
        if not self.follower:
            self.original["save_prefs"](force=force)
            return
        changed = {k: v for k, v in self.e.prefs.items() if k not in OWN_PREFS and self.seen_prefs.get(k) != v}
        if changed and self.leader is not None:
            self.seen_prefs.update(changed)
            self.leader.send({"prefs": changed})

    def close(self):
        self.closed = True
        deadline = time.monotonic() + 0.3
        for peer in [*self.peers, self.leader]:
            if peer:
                while not peer.out.empty() and time.monotonic() < deadline:
                    time.sleep(0.01)
                peer.close()
        if self.server:
            try:
                self.server.shutdown(socket.SHUT_RDWR)
            except OSError:
                log.debug("ignored", exc_info=True)
            self.server.close()

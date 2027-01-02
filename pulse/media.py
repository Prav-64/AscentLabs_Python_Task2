import logging
import importlib
import os
import queue
import threading
from pulse.util import ERRORS

log = logging.getLogger(__name__)

class MediaBridge:
    def __init__(self, events: queue.Queue):
        self.events = events
        self.active = False
        self.lock = threading.Lock()
        self.latest = 0
        if os.name != "nt":
            return
        for base in ("winrt", "winsdk"):
            try:
                playback = importlib.import_module(f"{base}.windows.media.playback")
                self.media = importlib.import_module(f"{base}.windows.media")
                self.streams = importlib.import_module(f"{base}.windows.storage.streams")
                self.host = playback.MediaPlayer()
                self.host.command_manager.is_enabled = False
                self.smtc = self.host.system_media_transport_controls
                for flag in ("is_enabled", "is_play_enabled", "is_pause_enabled",
                             "is_next_enabled", "is_previous_enabled", "is_stop_enabled"):
                    setattr(self.smtc, flag, True)
                self.smtc.add_button_pressed(self._pressed)
                self.active = True
                return
            except (*ERRORS, ImportError) as exc:
                log.warning("media controls %s not usable: %s", base, exc)

    def _pressed(self, _sender, args):
        button = self.media.SystemMediaTransportControlsButton
        names = {button.PLAY: "play", button.PAUSE: "pause", button.NEXT: "next",
                 button.PREVIOUS: "prev", button.STOP: "stop"}
        if args.button in names:
            self.events.put(names[args.button])

    def set_status(self, state: str):
        if not self.active:
            return
        status = self.media.MediaPlaybackStatus
        try:
            self.smtc.playback_status = {"playing": status.PLAYING, "loading": status.PLAYING,
                                         "paused": status.PAUSED}.get(state, status.STOPPED)
        except ERRORS:
            log.debug("ignored", exc_info=True)

    def set_track(self, title: str, artist: str, cover: bytes | None):
        if not self.active:
            return
        self.latest += 1
        ticket = self.latest

        def worker():
            with self.lock:
                if ticket != self.latest:
                    return
                try:
                    card = self.smtc.display_updater
                    card.clear_all()
                    card.type = self.media.MediaPlaybackType.MUSIC
                    card.music_properties.title = title
                    card.music_properties.artist = artist
                    if cover:
                        stream = self.streams.InMemoryRandomAccessStream()
                        writer = self.streams.DataWriter(stream)
                        writer.write_bytes(cover)
                        writer.store_async().get()
                        writer.detach_stream()
                        stream.seek(0)
                        card.thumbnail = self.streams.RandomAccessStreamReference.create_from_stream(stream)
                    card.update()
                except ERRORS as exc:
                    print(f"[Media Controls] {exc}")

        threading.Thread(target=worker, daemon=True).start()

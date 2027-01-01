import threading
import time

from pulse.util import is_profane
from pulse.config import AGE_ERROR, SPEEDS
from pulse.library import Track
from pulse.signin import sign_in, sign_out
from pulse.streaming import Streaming
from pulse.util import track_hash
from pulse.util import ERRORS

class Playback(Streaming):
    signin_needed = signin_busy = signin_rejected = False

    def start_sign_in(self):
        if self.signin_busy:
            self.notify("A sign-in window is already open")
            return
        self.signin_busy = True
        self.notify("Sign in in the window that opens, then close it")

        def worker():
            try:
                sign_in()
                error = ""
            except ERRORS as exc:
                error = str(exc)
            self.root.after(0, done, error)

        def done(error):
            self.signin_busy = False
            if error:
                self.notify(f"Sign-in failed: {error}")
                return
            self.signin_rejected = False
            self.dead.clear()
            self.links.clear()
            retry, self.signin_needed = self.signin_needed, False
            self.notify("Signed in")
            if retry and self.state == "stopped":
                self.play_song(self.current_index)

        threading.Thread(target=worker, daemon=True).start()

    def stop_sign_in(self):
        sign_out()
        self.signin_rejected = False
        self.links.clear()
        self.notify("Signed out")

    def _prepare_similar(self):
        if self.picking:
            return
        self.picking = True
        songs, current = list(self.playlist), self.current()

        def worker():
            try:
                item = self._pick_similar(songs, current)
            except ERRORS:
                item = None
            self.root.after(0, done, item)

        def done(item):
            self.picking = False
            wanted = self.waiting_for_pick or self.auto_queue
            if item and wanted:
                self._queue_similar(item)
                return
            if not item:
                self.no_pick_for = current.title if current else ""
                if self.waiting_for_pick:
                    self.waiting_for_pick = False
                    self.notify("Auto-Queue found nothing new (check connection)")

        threading.Thread(target=worker, daemon=True).start()

    def _queue_similar(self, item: dict):
        track = self.track_from(item)
        if any(s.uid.lower() == track.uid.lower() for s in self.playlist):
            return
        self.playlist.append(track)
        self.pinned = track_hash(track.uid)
        self.save_playlist()
        self.fetch_cover(track.uid, track.thumb)
        if not self.pref("precache_on"):
            self._warm(track)
        elif not self.cache.has_audio(track.uid, track.video_id):
            self._feed_for(track, background=True)
        self.notify(f"Auto-queued '{track.title}' — {track.artist}")
        if self.waiting_for_pick:
            self.waiting_for_pick = False
            self.play_song(len(self.playlist) - 1)

    def _wait_for_similar(self):
        self.waiting_for_pick = True
        self.no_pick_for = ""
        self.notify("Finding a similar song...")
        self._prepare_similar()

    def toggle_auto(self, name: str):
        setattr(self, name, not getattr(self, name))
        self.no_pick_for, self.waiting_for_pick = "", False
        self.save_prefs()

    def is_explicit(self, track: Track) -> bool:
        return track.explicit or is_profane(track.title)

    def blocked(self, track: Track) -> bool:
        return bool(self.pref("block_explicit")) and self.is_explicit(track)

    def at_end(self) -> bool:
        if not self.pref("block_explicit"):
            return self.current_index + 1 >= len(self.playlist)
        return all(self.blocked(t) for t in self.playlist[self.current_index + 1:])

    def play_song(self, idx: int, at: float = 0.0, paused: bool = False, step: int = 1):
        if not 0 <= idx < len(self.playlist):
            return
        if self.blocked(self.playlist[idx]):
            count = len(self.playlist)
            if step > 0 and self.auto_queue and self.repeat == "off" and all(self.blocked(t) for t in self.playlist[idx:]):
                self.stop()
                self._wait_for_similar()
                return
            for n in range(1, count):
                other = (idx + step * n) % count
                if not self.blocked(self.playlist[other]):
                    return self.play_song(other, paused=paused, step=step)
            self.stop()
            self.notify("Explicit songs are blocked in Settings.")
            return
        self.waiting_for_pick = self.signin_needed = False
        self.current_index = idx
        self._last_play_t = time.monotonic()
        with self._seq_lock:
            self._play_seq += 1
            seq = self._play_seq
            self.decoder = None
        for off in (0, 1, -1, 2):
            near = self.playlist[(idx + off) % len(self.playlist)]
            self.fetch_cover(near.uid, near.thumb)
        if len(self.playlist) > 1:
            self._warm(self.playlist[(idx + 1) % len(self.playlist)])
        track = self.playlist[idx]
        self.player.stop()
        self.duration = max(0.1, track.duration or 180.0)
        self.offset = max(0.0, min(self.duration - 0.5, at))
        self.state = "paused" if paused else "loading"
        self.pref_ver += 1

        def start_audio():
            with self._seq_lock:
                if seq != self._play_seq:
                    return
                decoder = self._decoder_for(track)
                self._drop_unused(track_hash(track.uid))
                self.duration = max(0.1, decoder.feed.meta.get("duration") or track.duration or 180.0)
                self.player.set_volume(self.volume)
                start = max(0.0, min(self.duration - 0.5, self.offset))
                self.player.play(decoder, start, self.state == "paused", self.speed)
                self.decoder = decoder

        self.audio_pool.submit(start_audio)

    def _started(self):
        song = self.current()
        self.state = "playing"
        if not (song and self.decoder):
            return
        meta = self.decoder.feed.meta
        from_cache = bool(self.decoder.feed.from_cache)
        same_uid = not meta.get("uid") or str(meta["uid"]).casefold() == song.uid.casefold()
        if from_cache and not same_uid:
            return
        updates = {}
        if meta.get("artist") and (not from_cache or song.artist in ("", "Unknown Artist", "YouTube Music")):
            updates["artist"] = meta["artist"]
        if meta.get("video_id") and (not from_cache or not song.video_id):
            updates["video_id"] = meta["video_id"]
        if meta.get("explicit"):
            updates["explicit"] = meta["explicit"]
        if not from_cache and abs(float(meta.get("duration") or song.duration) - song.duration) > 1.0:
            updates["duration"] = float(meta["duration"])
        changed = {key: value for key, value in updates.items() if getattr(song, key) != value}
        for key, value in changed.items():
            setattr(song, key, value)
        if changed:
            self.save_playlist()

    def _on_fail(self):
        song, error = self.current(), self.decoder.feed.error if self.decoder else ""
        cached = bool(self.decoder and self.decoder.feed.from_cache)
        self.stop()
        if song and cached:
            key = track_hash(song.uid)
            self.cache.drop_audio(song.uid, song.video_id)
            self._discard(key)
            self.notify("Saved copy was damaged, downloading it again")
            self.play_song(self.current_index)
            return
        if AGE_ERROR in error:
            self.signin_needed = True
            self.notify(f"'{song.title if song else ''}' {self.age_help()}")
            return
        self.notify(f"Could not play '{song.title if song else ''}' (unavailable, check connection)")

    def toggle_play(self):
        if not self.playlist:
            self.notify("Playlist is empty.")
        elif self.state == "stopped":
            self.play_song(max(0, self.current_index))
        elif self.state == "paused":
            started = self.player.started
            self.player.resume()
            self.state = "playing" if started else "loading"
        else:
            self.player.pause()
            self.state = "paused"

    def artist_text(self, track: Track) -> str:
        return "Buffering..." if self.state != "stopped" and self.player.buffering() else track.artist

    def stop(self):
        with self._seq_lock:
            self._play_seq += 1
            self.decoder = None
        self.player.stop()
        self.state = "stopped"
        self.waiting_for_pick = False
        self.offset = self.duration = 0.0

    def play_next(self):
        if not self.playlist:
            return
        if self.auto_queue and self.repeat == "off" and self.at_end():
            song = self.current()
            if song and self.blocked(song):
                self.stop()
            self._wait_for_similar()
        else:
            self.play_song((self.current_index + 1) % len(self.playlist))

    def play_prev(self):
        if not self.playlist:
            return
        if self.elapsed() > 3.0 and self.state == "playing":
            self.seek_to(0.0)
        else:
            self.play_song((self.current_index - 1) % len(self.playlist), step=-1)

    def cycle_repeat(self):
        modes = ("off", "all", "one")
        self.repeat = modes[(modes.index(self.repeat) + 1) % len(modes)]

    def cycle_speed(self):
        self.set_speed(next((s for s in SPEEDS if s > self.speed), SPEEDS[0]))

    def set_speed(self, speed: float):
        speed = round(max(SPEEDS[0], min(SPEEDS[-1], speed)), 2)
        if speed != self.speed:
            self.speed = speed
            self.player.set_speed(speed)

    def seek_to(self, sec: float):
        if self.state != "stopped" and self.duration > 0:
            self.offset = max(0.0, min(self.duration - 0.2, sec))
            self.player.seek(self.offset)

    def set_volume(self, ratio: float):
        if self.pref("vol_guard") == "On":
            ratio = min(ratio, 0.8)
        self.volume = ratio
        self.player.set_volume(ratio)

    def _retry_short_copy(self, decoder) -> bool:
        feed, song = decoder.feed, self.current()
        want = feed.meta.get("duration") or 0
        if not (song and decoder.done and feed.done and (29 <= want <= 31 or 0 < decoder.seconds() < want * 0.7)):
            return False
        key = track_hash(song.uid)
        if key in self.retried:
            return False
        self._mark_retried(key)
        self.cache.drop_audio(song.uid, song.video_id)
        song.duration = 0.0
        self._discard(key)
        self.notify("Got a short copy, fetching the full song")
        self.play_song(self.current_index)
        return True

    def _advance(self):
        last = self.at_end()
        if self.repeat == "one":
            self.play_song(self.current_index)
        elif self.auto_next and (not last or self.repeat == "all"):
            self.play_next()
        elif self.auto_next and self.auto_queue:
            self.stop()
            self._wait_for_similar()
        else:
            self.stop()
            self.notify("Finished playlist" if last else "Finished song")

    def tick(self):
        now = time.monotonic()
        delta = max(0, self.net_bytes - self._net_prev)
        self.net_bps = self.net_bps * 0.6 + delta / max(0.05, now - self._net_t) * 0.4
        self._net_prev, self._net_t = self.net_bytes, now

        song = self.current()
        if song and self.state in ("loading", "playing") and self.blocked(song):
            self.play_next()
        decoder = self.decoder
        if decoder and self.state in ("loading", "playing") and not self._retry_short_copy(decoder):
            self.duration = decoder.feed.meta.get("duration") or self.duration
            if decoder.done and (not decoder.pcm or (decoder.feed.error and self.player.waiting)):
                self._on_fail()
            elif self.state == "loading":
                if self.player.started:
                    self._started()
            elif self.player.finished:
                self._advance()
        self.prefetch()
        song = self.current()
        if song and self.state != "stopped" and self.player.buffering():
            for key, feed in list(self.feeds.items()):
                if feed.background and not feed.done:
                    self._cancel_feed(key)
        if (song and self.state == "playing" and self.auto_queue and self.repeat == "off"
                and self.at_end() and self.no_pick_for != song.title):
            self._prepare_similar()
        self._update_media_card(song)

    def _update_media_card(self, song: Track | None):
        if not self.bridge.active:
            return
        cover = self.cache.covers.get(self.cache.cover_key(song.uid, song.thumb)) if song else None
        shown = (self.state, song.title if song else "", song.artist if song else "", cover is not None)
        if shown != self.media_shown:
            if song and (not self.media_shown or shown[1:] != self.media_shown[1:]):
                self.bridge.set_track(song.title, song.artist, cover)
            self.bridge.set_status(self.state)
            self.media_shown = shown

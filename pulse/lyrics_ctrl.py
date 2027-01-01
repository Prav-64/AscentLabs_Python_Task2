import logging
import os
import threading
import time

from pulse import asr_align, timing
from pulse.config import LYRIC_SOURCE_KEYS, RATE
from pulse.lyrics import is_instrumental_text, looks_instrumental_title
from pulse.util import is_profane, line_at, spread_lines, track_hash

LYRIC_MATCH = 6
EMPTY_TTL = 2 * 3600
PLAIN_TTL = 6 * 3600

log = logging.getLogger(__name__)


class LyricsController:
    def __init__(self, engine, on_change, on_refresh, on_warm):
        self.e = engine
        self.on_change = on_change
        self.on_refresh = on_refresh
        self.on_warm = on_warm
        self.key = None
        self.req = 0
        self.lines: list[str] = []
        self.times: list[float] = []
        self.cursor = -1
        self.gen = -1
        self.last_line = -1
        self.synced = False
        self.has_lyrics = False
        self.instrumental = False
        self.plain = ""
        self.source_lines: list[dict] = []
        self.src_label = ""
        self.aligned_uid = ""
        self.ai_uid = ""
        self.asr_uid = ""
        self.asr_done_uid = ""
        self.asr_busy = False
        self.asr_req = 0
        self.empty_sources: dict[str, set[str]] = {}
        self.force_auto = False

    def ai_enabled_for(self, track) -> bool:
        return bool(
            track
            and not self.instrumental
            and self.e.pref("lyric_follow")
            and (self.ai_uid == track.uid or self.e.pref("lyric_guess"))
        )

    def reset_key(self):
        self.key = None

    def clear_line(self):
        self.last_line = -1

    def state_fields(self, track, prefs: dict) -> dict:
        ai_on = self.ai_enabled_for(track)
        return {
            "lyricsSynced": self.synced,
            "hasLyrics": self.has_lyrics,
            "isInstrumental": self.instrumental,
            "lyricSrcLabel": self.src_label,
            "lyricAiOn": ai_on,
            "lyricAiSynced": bool(track and self.asr_done_uid == track.uid and ai_on),
            "lyricSyncBusy": self.asr_busy,
            "emptySources": sorted(self.empty_sources.get(track.uid, ())) if track else [],
        }

    def follow(self, pos: float, live: bool, watching: bool, pace: int, line_timer):
        e = self.e
        if not e.pref("lyric_follow"):
            self.last_line = -1
            line_timer.stop()
            return
        times, at = self.times, pos + 0.12
        raw_line = line_at(times, at, self.cursor)
        self.cursor = raw_line
        if e.player.gen != self.gen or not live:
            self.gen = e.player.gen
            self.last_line = raw_line
        elif raw_line >= self.last_line or times[self.last_line] - at > 0.6:
            self.last_line = raw_line
        if watching and raw_line + 1 < len(times):
            wait = int((times[raw_line + 1] - at) / e.speed * 1000) + 5
            if wait < pace:
                line_timer.start(max(10, wait))

    def _sync_text(self) -> str:
        if self.plain:
            return self.plain
        return "\n".join(x["text"] for x in self.source_lines if x.get("text", "").strip() and x["text"].strip() != "♪")

    def maybe_realign(self):
        t = self.e.current()
        if not t or self.key != t.uid or self.instrumental or not self.ai_enabled_for(t):
            return
        plain = self._sync_text()
        if not plain:
            return
        dec = self.e.decoder
        if not (dec and dec.done and dec.key == track_hash(t.uid) and len(dec.pcm) > RATE * 4 * 20):
            return
        has_asr = asr_align.available()
        # Only fall back to MLP timing when faster-whisper isn't available; avoid flashing wrong sync first.
        want_np = not has_asr and not self.synced and self.aligned_uid != t.uid
        want_asr = (
            has_asr
            and self.asr_uid != t.uid
            and self.asr_done_uid != t.uid
            and not self.asr_busy
        )
        if not want_np and not want_asr:
            return
        req = self.req
        dur = self.e.duration or t.duration
        source_label = self.src_label
        uid = t.uid
        self.aligned_uid = uid
        if want_asr:
            self.asr_uid = uid
            self.asr_req = req
            self.asr_busy = True
            self.on_change("state")

        def push_lines(aligned, suffix, toast=""):
            if not aligned or req != self.req or self.key != uid:
                return
            self.times = [x["t"] for x in aligned]
            self.lines = [x["text"] for x in aligned] + ([source_label + suffix] if source_label else [])
            self.cursor = -1
            self.gen = -1
            if toast:
                self.e.notify(toast)
            self.on_change("lines")
            self.on_refresh()

        def worker():
            dispatched = False
            try:
                if want_asr:
                    cached = asr_align.load_cached(uid, plain)
                    if cached:
                        dispatched = True

                        def apply_cached():
                            if self.asr_req == req:
                                self.asr_busy = False
                            if req == self.req and self.key == uid:
                                self.asr_done_uid = uid
                                push_lines(cached, " (AI synced)")

                        self.e.root.after(0, apply_cached)
                        return

                # Copy PCM once inside the worker thread so the UI thread never stalls on 30-40 MB buffers.
                pcm = dec.pcm[0:len(dec.pcm)]
                if not pcm:
                    return

                if want_np and req == self.req and self.key == uid:
                    aligned_np = spread_lines(plain, dur, audio_pcm=pcm)
                    if aligned_np:
                        self.e.root.after(
                            0,
                            lambda a=aligned_np: None if self.asr_done_uid == uid else push_lines(a, " (timing aligned)"),
                        )

                if want_asr and req == self.req and self.key == uid:
                    aligned_asr, meta = asr_align.align_audio_to_lyrics(pcm, plain, dur, uid=uid, rate=RATE)
                    fallback = None
                    if not aligned_asr and not self.synced and req == self.req and self.key == uid:
                        fallback = spread_lines(plain, dur, audio_pcm=pcm)
                    pcm = None
                    dispatched = True

                    def apply_asr(res=aligned_asr, info=meta, fb=fallback):
                        if self.asr_req == req:
                            self.asr_busy = False
                        if req != self.req or self.key != uid:
                            self.on_refresh()
                            return
                        if res:
                            self.asr_done_uid = uid
                            push_lines(res, " (AI synced)", "" if info.get("cached") else "Lyrics synced with AI")
                        elif fb:
                            push_lines(fb, " (timing aligned)")
                        else:
                            self.on_refresh()

                    self.e.root.after(0, apply_asr)
            except Exception:
                log.warning("lyric alignment failed", exc_info=True)
            finally:
                if want_asr and not dispatched:
                    def clear_busy():
                        if self.asr_req == req:
                            self.asr_busy = False
                        self.on_refresh()

                    self.e.root.after(0, clear_busy)

        threading.Thread(target=worker, daemon=True).start()

    def _hydrate_empty(self, t):
        empty = self.empty_sources.setdefault(t.uid, set())
        now = time.time()
        for prov in LYRIC_SOURCE_KEYS[1:]:
            hit = self.e.cache.get_lyrics(f"{t.uid}#{prov}")
            if not hit or hit.get("match") != LYRIC_MATCH:
                continue
            if hit.get("empty"):
                if now - hit.get("at", 0) < EMPTY_TTL:
                    empty.add(prov)
            else:
                empty.discard(prov)
        return empty

    def _best_cached_auto(self, t):
        cands = []
        for prov in LYRIC_SOURCE_KEYS[1:]:
            hit = self.e.cache.get_lyrics(f"{t.uid}#{prov}")
            if hit and not hit.get("empty") and hit.get("match") == LYRIC_MATCH and (hit.get("lines") or hit.get("plain")):
                cands.append(hit)
        return max(cands, key=lambda d: self.e._score_lyrics(d, t), default=None)

    def _probe_providers(self, t, req):
        e = self.e
        now = time.time()
        missing = []
        for prov in LYRIC_SOURCE_KEYS[1:]:
            hit = e.cache.get_lyrics(f"{t.uid}#{prov}")
            if hit and hit.get("match") == LYRIC_MATCH:
                if not hit.get("empty") or now - hit.get("at", 0) < EMPTY_TTL:
                    continue
            missing.append(prov)
        if not missing or e.stop_event.is_set():
            return

        def run():
            for prov in missing:
                if self.req != req or e.stop_event.is_set() or self.key != t.uid:
                    return
                try:
                    found = e.fetch_lyrics(t, prov)
                except Exception:
                    log.debug("probe %s failed", prov, exc_info=True)
                    continue
                stamp = time.time()
                if found and not found.get("_failed"):
                    e.cache.put_lyrics(f"{t.uid}#{prov}", {**found, "match": LYRIC_MATCH, "at": stamp})
                elif not found:
                    e.cache.put_lyrics(
                        f"{t.uid}#{prov}",
                        {"lines": [], "plain": "", "source": "", "empty": True, "match": LYRIC_MATCH, "at": stamp},
                    )

                    def mark(p=prov):
                        if self.key == t.uid:
                            self.empty_sources.setdefault(t.uid, set()).add(p)
                            self.on_refresh()

                    e.root.after(0, mark)

        e.probe_pool.submit(run)

    def fetch_for(self, t, source: str, force: bool = False):
        data = self.e.local_lyrics(t) if source == "Auto" else None
        if data:
            return data
        key = t.uid if source == "Auto" else f"{t.uid}#{source}"
        now = time.time()
        data = None if force else self.e.cache.get_lyrics(key)
        if data and data.get("match") != LYRIC_MATCH:
            data = None
        if data and data.get("empty"):
            if now - data.get("at", 0) < EMPTY_TTL:
                return None
            data = None
        if not data or (not data.get("lines") and now - data.get("at", 0) > PLAIN_TTL):
            found = self.e.fetch_lyrics(t, source)
            if found and found.get("_failed"):
                return None
            if found:
                now = time.time()
                providers = found.pop("providers", None) or {}
                found.pop("failed", None)
                for prov, pdata in providers.items():
                    self.e.cache.put_lyrics(f"{t.uid}#{prov}", {**pdata, "match": LYRIC_MATCH, "at": now})
                for miss in found.get("empty") or ():
                    self.e.cache.put_lyrics(
                        f"{t.uid}#{miss}",
                        {"lines": [], "plain": "", "source": "", "empty": True, "match": LYRIC_MATCH, "at": now},
                    )
                data = {**found, "match": LYRIC_MATCH, "at": now}
                self.e.cache.put_lyrics(key, data)
                # Learning reads the whole song, so it must not delay showing the lyrics.
                threading.Thread(target=self._learn_timing, args=(t, data.get("lines") or []), daemon=True).start()
            elif source != "Auto":
                # Only genuine "not found" responses reach here; transient failures returned _failed above.
                self.e.cache.put_lyrics(
                    key, {"lines": [], "plain": "", "source": "", "empty": True, "match": LYRIC_MATCH, "at": now}
                )
        return data

    def _learn_timing(self, t, lines: list):
        env = None
        dec = self.e.decoder
        if lines and dec and dec.done and dec.key == track_hash(t.uid) and len(dec.pcm) > RATE * 4 * 20:
            from pulse import align
            env = align.analyze_pcm(dec.pcm[0:len(dec.pcm)], vocal_model=timing.vocal_model())
        timing.learn(lines, t.duration, audio_env=env)

    def load(self, t, force: bool = False):
        same_song = self.key == t.uid
        self.req += 1
        req = self.req
        source = self.e.pref("lyric_src")
        if not same_song:
            # AI sync is per-song and never persists across track changes.
            self.ai_uid = ""
            if self.e.prefs.get("lyric_guess"):
                self.e.prefs["lyric_guess"] = False
                self.e.pref_ver += 1
        self.key = t.uid
        self.times = []
        self.lines = ["Searching best lyrics..." if source == "Auto" else "Loading lyrics..."]
        self.synced = False
        self.has_lyrics = False
        self.instrumental = False
        self.plain = ""
        self.source_lines = []
        self.aligned_uid = ""
        self.asr_uid = ""
        self.asr_done_uid = ""
        self.asr_busy = False
        self.src_label = ""
        self.last_line = -1
        self.gen = -1
        self.on_change("lines")

        guess = bool(self.e.pref("lyric_follow") and (self.ai_uid == t.uid or self.e.pref("lyric_guess")))
        self._hydrate_empty(t)

        def work():
            try:
                data = self.fetch_for(t, source, force=force)
            except Exception:
                log.warning("lyrics failed", exc_info=True)
                data = None
            guessed_lines = None
            aligned_now = False
            asr_now = False
            if data and not data.get("empty"):
                raw_plain = (data.get("plain") or "").strip()
                raw_lines = data.get("lines") or []
                words = raw_plain or " ".join(x["text"] for x in raw_lines)
                if not t.explicit and is_profane(words):
                    t.explicit = self.e.explicit_map[track_hash(t.uid)] = True
                    self.e.list_ver += 1
                is_instr = not raw_lines and is_instrumental_text(raw_plain)
                want_ai = bool(
                    self.e.pref("lyric_follow")
                    and not is_instr
                    and (guess or (not raw_lines and raw_plain and asr_align.available()))
                )
                if want_ai:
                    sync_text = raw_plain if not raw_lines else "\n".join(
                        x["text"] for x in raw_lines if x.get("text", "").strip() and x["text"].strip() != "♪"
                    )
                    cached_asr = asr_align.load_cached(t.uid, sync_text) if sync_text else None
                    if cached_asr:
                        guessed_lines = cached_asr
                        aligned_now = asr_now = True
                    elif not raw_lines and raw_plain and not asr_align.available():
                        pcm = None
                        dec = self.e.decoder
                        if dec and dec.done and dec.key == track_hash(t.uid) and len(dec.pcm) > RATE * 4 * 20:
                            pcm = dec.pcm[0:len(dec.pcm)]
                            aligned_now = True
                        guessed_lines = spread_lines(raw_plain, t.duration, audio_pcm=pcm)
            return data, not data and self.e.lyrics_offline(), guessed_lines, aligned_now, asr_now

        def done(result):
            data, offline, guessed_lines, aligned_now, asr_now = result
            if req != self.req or self.key != t.uid:
                return
            if data and data.get("empty"):
                data = None
            has_inbuilt = bool((data or {}).get("lines"))
            plain = ((data or {}).get("plain") or "").strip() if data else ""
            if not has_inbuilt and not plain:
                data = None
            is_instr = bool(data and not has_inbuilt and is_instrumental_text(plain))
            if not data and not offline and looks_instrumental_title(t.title):
                is_instr = True
                plain = "♪ Instrumental track"
            raw_synced = sorted((data or {}).get("lines") or [], key=lambda x: x["t"]) if has_inbuilt else []
            auto_ai = bool(data and not is_instr and not has_inbuilt and self.e.pref("lyric_follow") and asr_align.available())
            if auto_ai:
                self.ai_uid = t.uid
            active_guess = bool(self.e.pref("lyric_follow") and (self.ai_uid == t.uid or self.e.pref("lyric_guess")))
            if asr_now and guessed_lines is not None:
                synced = guessed_lines
            else:
                synced = raw_synced or (guessed_lines if guessed_lines is not None else (spread_lines(plain, t.duration) if (active_guess and plain and not is_instr and not asr_align.available()) else []))
            synced = sorted(synced, key=lambda x: x["t"])
            guessed = bool(synced) and (asr_now or not has_inbuilt)
            empty = self.empty_sources.setdefault(t.uid, set())
            if not data:
                if source == "Auto":
                    if not offline:
                        best_cached = self._best_cached_auto(t)
                        if best_cached and (best_cached.get("lines") or (best_cached.get("plain") or "").strip()):
                            data = best_cached
                            has_inbuilt = bool(data.get("lines"))
                            plain = (data.get("plain") or "").strip() if data else ""
                            is_instr = not has_inbuilt and is_instrumental_text(plain)
                elif not offline:
                    # Mark this source empty for this track without overwriting the user's global preference.
                    empty.add(source)
            if data:
                empty.discard(source)
                empty.update(data.get("empty") or ())
            self.synced = has_inbuilt
            self.instrumental = is_instr
            self.has_lyrics = bool((has_inbuilt or plain) and not is_instr)
            self.plain = plain if (not has_inbuilt and not is_instr) else ""
            self.source_lines = raw_synced
            self.aligned_uid = t.uid if aligned_now else ""
            if asr_now:
                self.asr_uid = self.asr_done_uid = t.uid
            self.src_label = (data or {}).get("source", "")
            self.times = [x["t"] for x in synced]
            if is_instr:
                self.lines = ["♪ Instrumental track"]
            elif synced:
                self.lines = [x["text"] for x in synced]
            elif plain:
                self.lines = plain.splitlines()
            elif offline:
                self.lines = ["Couldn't connect. Pick a source to retry."]
            elif source != "Auto":
                self.lines = [f"No lyrics on {source}. Click the source button to switch."]
            else:
                self.lines = ["No lyrics found."]
            if data:
                suffix = (
                    " (AI synced)" if (guessed and asr_now)
                    else " (timing aligned)" if (guessed and aligned_now)
                    else " (timing estimated)" if guessed
                    else ""
                )
                self.lines.append(self.src_label + suffix)
            self.gen = -1
            self.on_change("lines")
            self.on_refresh()
            if not offline and source == "Auto":
                self._probe_providers(t, req)

        key = t.uid if source == "Auto" else f"{t.uid}#{source}"
        if not force and source == "Auto":
            local = self.e.local_lyrics(t)
            if local:
                done((local, False, None, False, False))
                self.on_warm(t, source)
                return
        cached = self.e.cache.get_lyrics(key)
        # Re-score cached Auto against per-provider entries so stale picks self-heal in 0 ms.
        if source == "Auto" and not force:
            best_prov = self._best_cached_auto(t)
            if best_prov and (not cached or self.e._score_lyrics(best_prov, t) > self.e._score_lyrics(cached, t) + 0.5):
                cached = best_prov
                self.e.cache.put_lyrics(key, best_prov)
        if not force and cached and cached.get("match") == LYRIC_MATCH:
            if cached.get("empty"):
                if time.time() - cached.get("at", 0) < EMPTY_TTL:
                    done((None, False, None, False, False))
                    self.on_warm(t, source)
                    return
            elif cached.get("lines") or time.time() - cached.get("at", 0) <= PLAIN_TTL:
                lines = cached.get("lines") or []
                dur = float(t.duration or 0.0)
                bad_legacy = bool(source == "Auto" and lines and dur > 60.0 and (lines[-1]["t"] > dur + 4.0 or lines[0]["t"] > 30.0))
                if not bad_legacy:
                    done((cached, False, None, False, False))
                    self.on_warm(t, source)
                    return
        threading.Thread(target=lambda: self.e.root.after(0, done, work()), daemon=True).start()
        self.on_warm(t, source)

    def refetch(self):
        t = self.e.current()
        if not t:
            return
        source = self.e.pref("lyric_src")
        keys = [t.uid] + [f"{t.uid}#{p}" for p in LYRIC_SOURCE_KEYS[1:]] if source == "Auto" else [f"{t.uid}#{source}"]
        for k in keys:
            self.e.cache.lyrics.pop(k, None)
            self.e.cache.lyrics.pop(track_hash(k), None)
            try:
                p = self.e.cache.path(k, "lyrics.json")
                if os.path.exists(p):
                    os.remove(p)
            except OSError:
                pass
        self.empty_sources.pop(t.uid, None)
        self.key = None
        self.load(t, force=True)
        self.e.notify("Checking for lyrics again...")

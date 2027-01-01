import json
import os
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from PySide6.QtGui import QColor, QImage

from pulse import asr_align, covers, sysinfo
from pulse.audio import PcmFile, _RingPcm, _compile_eq_fir
from pulse.cache import Cache
from pulse.config import EQ_PRESETS, PREF_DEFAULTS, RATE
from pulse.library import Track, clean_tracks, find_extreme, free_name, sort_tracks
from pulse.limits import describe_range, is_valid_limit, parse_limit
from pulse.localfiles import location_of, read_playlist, safe_name, write_m3u, write_titles
from pulse.lyrics import Lyrics, _decode_caption_tracks, _prefer_lang
from pulse.lyrics_ctrl import EMPTY_TTL, LyricsController
from pulse.theme import extract_seed_color, hex_rgba
from pulse.util import (
    eq_freqs,
    fmt_bytes,
    fmt_time,
    only_links,
    parse_duration,
    parse_lrc,
    resample_curve,
)


class TestAudioAndDsp(unittest.TestCase):
    def test_ring_pcm_wraparound_oversized_reset_and_close(self):
        ring = _RingPcm(max_bytes=16)
        ring.extend(b"0123456789")
        self.assertEqual(len(ring), 10)
        self.assertEqual(ring[0:10], b"0123456789")

        # Wrap past capacity — oldest bytes drop cleanly, virtual offsets stay exact.
        ring.extend(b"abcdefghij")
        self.assertEqual(len(ring), 20)
        self.assertEqual(ring.base, 4)
        self.assertEqual(ring[0:20], b"456789abcdefghij")
        dst = bytearray(10)
        n = ring.read_into(8, dst, 10)
        self.assertEqual(n, 10)
        self.assertEqual(bytes(dst[:n]), b"89abcdefgh")

        # Oversized single write keeps exact tail aligned with virtual offset % cap.
        ring.extend(b"ABCDEFGHIJKLMNOPQRSTUVWXYZ")
        self.assertEqual(len(ring), 46)
        self.assertEqual(ring.base, 30)
        self.assertEqual(ring[30:46], b"KLMNOPQRSTUVWXYZ")

        ring.reset()
        self.assertEqual((ring.base, ring.size), (0, 0))
        self.assertEqual(ring[0:8], b"")

        ring.close()
        ring.extend(b"1234")
        self.assertEqual(len(ring), 0)
        self.assertEqual(ring[0:4], b"")

    def test_pcm_file_extend_read_slice_reset_close(self):
        pf = PcmFile()
        try:
            pf.extend(b"hello ")
            pf.extend(b"world!")
            self.assertEqual(len(pf), 12)
            self.assertEqual(pf[0:5], b"hello")
            self.assertEqual(pf[6:20], b"world!")
            buf = bytearray(5)
            self.assertEqual(pf.read_into(6, buf, 5), 5)
            self.assertEqual(bytes(buf), b"world")
            pf.reset()
            self.assertEqual(len(pf), 0)
            self.assertEqual(pf[0:5], b"")
        finally:
            pf.close()
        pf.extend(b"ignored")
        self.assertEqual(len(pf), 0)

    def test_eq_freqs_resample_and_all_presets_compile_cleanly(self):
        for n in (5, 6, 7, 8, 9, 10):
            freqs = eq_freqs(n)
            self.assertEqual(len(freqs), n)
            self.assertEqual(freqs, sorted(set(freqs)))
            self.assertGreaterEqual(freqs[0], 30)
            self.assertLessEqual(freqs[-1], 16000)

        self.assertEqual(resample_curve([], 5), [0.0] * 5)
        self.assertEqual(len(resample_curve([4.0, 0.0, 3.0], 10)), 10)
        self.assertEqual(resample_curve([6.0, 0.0, -3.0], 5)[0], 6.0)
        self.assertEqual(resample_curve([6.0, 0.0, -3.0], 5)[-1], -3.0)

        for name, preset in EQ_PRESETS.items():
            for bands in (5, 7, 10):
                gains = tuple(resample_curve(preset, bands))
                filt, ok = _compile_eq_fir(gains)
                self.assertTrue(ok, name)
                self.assertTrue(np.all(np.isfinite(filt)), f"{name}/{bands} has non-finite taps")
                mag = np.abs(filt[:, 0])
                # Soft-cap + preamp trim should prevent clipping pile-up beyond ~+6.5 dB linear (~2.15x).
                self.assertLess(float(mag.max()), 2.35, f"{name}/{bands} peak too hot: {mag.max()}")
                if name == "Flat":
                    self.assertLess(abs(float(mag[10]) - 1.0), 0.05)


class TestLibraryAndLocalFiles(unittest.TestCase):
    def test_clean_tracks_sort_extremes_and_free_name(self):
        valid_id = "dQw4w9WgXcQ"
        # Good Vid parses string duration ("2:05" -> 125.0) cleanly.
        raw = [
            "Plain String Song",
            {"title": "   ", "artist": "Skip Me"},
            {"title": "Bad Vid", "video_id": "too_short", "duration": "3:10"},
            {"title": "Good Vid", "video_id": valid_id, "artist": "Artist", "duration": "2:05", "explicit": True},
            {"not": "a track"},
        ]
        tracks = clean_tracks(raw)
        self.assertEqual([t.title for t in tracks], ["Plain String Song", "Bad Vid", "Good Vid"])
        self.assertEqual(tracks[1].video_id, "")
        self.assertEqual(tracks[1].duration, 0.0)  # invalid video_id intentionally resets duration
        self.assertEqual(tracks[2].video_id, valid_id)
        self.assertEqual(tracks[2].duration, 125.0)
        self.assertTrue(tracks[2].explicit)

        self.assertEqual(free_name("Mix", {"Mix", "Mix 2"}), "Mix 3")

        items = [
            Track("Beta", "A", duration=200),
            Track("alpha", "B", duration=90),
            Track("Gamma Extended", "C", duration=0),
        ]
        sort_tracks(items, 0)
        self.assertEqual([t.title for t in items], ["alpha", "Beta", "Gamma Extended"])
        sort_tracks(items, 1)
        self.assertEqual([t.title for t in items], ["Gamma Extended", "Beta", "alpha"])
        sort_tracks(items, 2)
        self.assertEqual([t.duration for t in items], [0, 90, 200])
        sort_tracks(items, 3)
        self.assertEqual([t.duration for t in items], [200, 90, 0])

        self.assertEqual(items[find_extreme(items, 0)].title, "Gamma Extended")
        self.assertEqual(items[find_extreme(items, 1)].title, "Beta")
        self.assertEqual(items[find_extreme(items, 2)].duration, 200)
        self.assertEqual(items[find_extreme(items, 3)].duration, 90)
        self.assertEqual(find_extreme([Track("NoDur", duration=0)], 2), -1)

    def test_playlist_export_import_roundtrips(self):
        songs = [
            {"title": "One", "artist": "Art A", "duration": 123, "video_id": "abcdefghijk", "path": "", "url": ""},
            {"title": "Two", "artist": "Art B", "duration": 245, "video_id": "", "path": "", "url": "https://example.com/two.mp3"},
        ]
        with tempfile.TemporaryDirectory() as td:
            jpath = os.path.join(td, "list.json")
            with open(jpath, "w", encoding="utf-8") as f:
                json.dump({"name": "Saved Mix", "tracks": songs}, f)
            name, loaded = read_playlist(jpath)
            self.assertEqual(name, "Saved Mix")
            self.assertEqual([t.title for t in loaded], ["One", "Two"])

            # Bare list JSON format
            jlist = os.path.join(td, "bare.json")
            with open(jlist, "w", encoding="utf-8") as f:
                json.dump(songs, f)
            name2, loaded2 = read_playlist(jlist)
            self.assertEqual(name2, "bare")
            self.assertEqual(len(loaded2), 2)

            # M3U8 roundtrip
            mpath = os.path.join(td, "mix.m3u8")
            write_m3u([(s, location_of(s)) for s in songs], mpath)
            _, loaded_m = read_playlist(mpath)
            self.assertEqual([t.title for t in loaded_m], ["One", "Two"])
            self.assertEqual(loaded_m[0].video_id, "abcdefghijk")
            self.assertEqual(loaded_m[1].url, "https://example.com/two.mp3")

            # TXT roundtrip
            tpath = os.path.join(td, "mix.txt")
            write_titles(songs, tpath)
            _, loaded_t = read_playlist(tpath)
            self.assertEqual([(t.title, t.artist) for t in loaded_t], [("One", "Art A"), ("Two", "Art B")])

            self.assertEqual(safe_name('a<b>c:d/e\\f|g?h*i'), "a_b_c_d_e_f_g_h_i")
            self.assertEqual(safe_name("..."), "track")


class TestCacheLimitsAndSysinfo(unittest.TestCase):
    def test_limits_parser_and_validator(self):
        self.assertEqual(parse_limit("cache_ahead", "8 songs"), 8)
        self.assertIsNone(parse_limit("cache_ahead", "2.5"))
        self.assertIsNone(parse_limit("cache_ahead", "51"))
        self.assertEqual(parse_limit("cache_ram_mb", "1.5 GB"), 1536)
        self.assertEqual(parse_limit("cache_ram_mb", "1,5gb"), 1536)
        self.assertIsNone(parse_limit("cache_ram_mb", "32 mb"))
        self.assertEqual(parse_limit("cache_disk_mb", "unlimited"), 0)
        self.assertEqual(parse_limit("cache_disk_mb", "0"), 0)
        self.assertEqual(parse_limit("cache_disk_mb", "1 TB"), 1024 * 1024)
        self.assertIsNone(parse_limit("cache_disk_mb", "2 TB"))
        self.assertFalse(is_valid_limit("cache_ahead", True))
        self.assertIn("50", describe_range("cache_ahead"))

    def test_cache_ram_and_disk_lru_cover_reload_and_clear_audio_only(self):
        with tempfile.TemporaryDirectory() as td:
            c = Cache(td)
            c.disk = False
            c.ram_limit = 10000
            c.put_audio("S1|A", b"x" * 5000, {"artist": "A"})
            c.put_audio("S2|A", b"y" * 5000, {"artist": "A"})
            self.assertEqual(c.ram_usage()[0], 2)
            c.protect = [c.find("S1|A")]
            c.put_audio("S3|A", b"z" * 5000, {"artist": "A"})
            # Protected S1 stays; unprotected oldest S2 is evicted.
            self.assertTrue(c.has_audio("S1|A"))
            self.assertFalse(c.has_audio("S2|A"))
            self.assertTrue(c.has_audio("S3|A"))

            # Disk persistence & cover reload from disk after RAM clear.
            c.disk = True
            c.disk_limit = 12000
            c.protect = []
            buf = QImage(32, 32, QImage.Format.Format_RGB32)
            buf.fill(QColor(40, 180, 90))
            from PySide6.QtCore import QBuffer, QIODevice
            qb = QBuffer()
            qb.open(QIODevice.OpenModeFlag.WriteOnly)
            buf.save(qb, "JPEG")
            raw_jpg = bytes(qb.data())
            c.put_cover("S1|A", raw_jpg, "https://example.com/1.jpg")
            c.put_lyrics("S1|A", {"lines": [{"t": 1.0, "text": "hello"}], "plain": "", "source": "Source: LRCLIB"})
            c.covers.clear()
            c.no_cover.clear()
            reloaded = c.get_cover("S1|A", "https://example.com/1.jpg")
            self.assertIsNotNone(reloaded)
            self.assertGreater(len(reloaded), 50)

            # audio_only clear preserves covers & lyrics.
            c.clear(audio_only=True)
            self.assertFalse(c.has_audio("S1|A"))
            self.assertIsNotNone(c.get_cover("S1|A", "https://example.com/1.jpg"))
            self.assertIsNotNone(c.get_lyrics("S1|A"))

            # forget removes cover + lyrics too.
            c.forget("S1|A", "https://example.com/1.jpg")
            self.assertFalse(c.has_cover_file("S1|A", "https://example.com/1.jpg"))
            self.assertIsNone(c.get_lyrics("S1|A"))

            # Sysinfo helpers return readable non-empty strings cross-platform.
            self.assertNotEqual(sysinfo.process_ram_text(), "")
            free_mem, _ = sysinfo.memory_totals()
            free_disk, _ = sysinfo.disk_totals(td)
            self.assertNotEqual(free_mem, "")
            self.assertNotEqual(free_disk, "")

    def test_rounded_and_backdrop_cache_hit(self):
        with tempfile.TemporaryDirectory() as td:
            src_path = os.path.join(td, "src.png")
            img = QImage(64, 64, QImage.Format.Format_RGB32)
            img.fill(QColor(220, 60, 40))
            img.save(src_path, "PNG")
            from PySide6.QtCore import QUrl
            src_url = QUrl.fromLocalFile(src_path).toString()
            ready = []
            with patch.object(covers, "ROUNDED_DIR", os.path.join(td, "rounded")):
                url_bg = covers.backdrop_file(src_url, 0.5, "#111111", "Frosted", ready.append, mode="Mono")
                self.assertEqual(url_bg, "")
                # Wait briefly for worker thread to save rounded file.
                deadline = time.time() + 5.0
                while not ready and time.time() < deadline:
                    time.sleep(0.05)
                self.assertEqual(ready, [src_url])
                cached_bg = covers.backdrop_file(src_url, 0.5, "#111111", "Frosted", ready.append, mode="Mono")
                self.assertTrue(cached_bg.startswith("file:"))
                # Bare local path also works without crashing or silently returning empty.
                ready.clear()
                bare_url = covers.backdrop_file(src_path, 0.5, "#111111", "Frosted", ready.append, mode="Mono")
                self.assertEqual(bare_url, "")
                deadline = time.time() + 5.0
                while not ready and time.time() < deadline:
                    time.sleep(0.05)
                self.assertEqual(ready, [src_path])
                covers.waiting.clear()


class TestLyricsAsrAndUtil(unittest.TestCase):
    def test_parse_lrc_captions_lang_and_helpers(self):
        raw = "[offset:+500]\n[00:10.00][00:30.00]Chorus <00:10.50>line\n[00:05.00]Intro line\n"
        parsed = parse_lrc(raw)
        self.assertEqual([x["t"] for x in parsed], [4.5, 9.5, 29.5])
        self.assertEqual(parsed[1]["text"], "Chorus line")

        self.assertTrue(only_links("https://example.com\nhttps://youtu.be/abc"))
        self.assertFalse(only_links("Hello world\nThis is a lyric"))
        self.assertEqual(parse_duration("1:02:03"), 3723.0)
        self.assertEqual(fmt_time(3723), "62:03")
        self.assertEqual(fmt_bytes(1536), "1.5 KB")

        html = 'junk "captionTracks":[{"kind":"asr","baseUrl":"https://a"},{"languageCode":"hi","baseUrl":"https://b"}] tail'
        tracks = _decode_caption_tracks(html)
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0]["baseUrl"], "https://b")
        self.assertEqual(_prefer_lang(Track("Mortals (Hindi)", "Warriyo")), "hi")
        self.assertEqual(_prefer_lang(Track("Fearless", "Lost Sky")), "en")

    def test_fetch_ovh_rejects_short_garbage_and_auto_distinguishes_failed_vs_empty(self):
        lyr = Lyrics()
        t = Track("Night Drive", "Wilee", duration=125.0)
        with patch("pulse.util.urlopen") as mock_open:
            mock_open.return_value.__enter__.return_value.read.return_value = b'{"lyrics":"bad junk"}'
            found, failed = lyr._fetch_ovh(t)
            self.assertIsNone(found)
            self.assertFalse(failed)

        with patch("pulse.util.urlopen") as mock_open:
            good = "\n".join(f"Real lyric line number {i}" for i in range(6))
            mock_open.return_value.__enter__.return_value.read.return_value = json.dumps({"lyrics": good}).encode()
            found, failed = lyr._fetch_ovh(t)
            self.assertIsNotNone(found)
            self.assertFalse(failed)
            self.assertEqual(found["source"], "Source: lyrics.ovh")

        # Transient error (_failed) must NOT be cached as empty in LyricsController.
        store = {}
        cache = SimpleNamespace(get_lyrics=lambda k: store.get(k), put_lyrics=lambda k, v: store.__setitem__(k, v))
        eng = SimpleNamespace(
            cache=cache,
            local_lyrics=lambda _t: None,
            fetch_lyrics=lambda _t, _s: {"_failed": True},
        )
        ctrl = LyricsController(eng, lambda _k: None, lambda: None, lambda _t, _s: None)
        self.assertIsNone(ctrl.fetch_for(t, "LRCLIB"))
        self.assertNotIn(f"{t.uid}#LRCLIB", store)

        # Genuine miss IS cached as empty for EMPTY_TTL.
        eng.fetch_lyrics = lambda _t, _s: None
        self.assertIsNone(ctrl.fetch_for(t, "LRCLIB"))
        self.assertTrue(store[f"{t.uid}#LRCLIB"]["empty"])
        self.assertLess(time.time() - store[f"{t.uid}#LRCLIB"]["at"], EMPTY_TTL)

    def test_asr_align_skeleton_langs_dp_and_model_override(self):
        self.assertEqual(asr_align.skeleton("Kamrre!"), asr_align.skeleton("kamre"))
        self.assertTrue(asr_align.skeleton("हाथी"))
        self.assertTrue(asr_align.skeleton("سلام"))
        self.assertEqual(asr_align._detect_langs("Hello world this is English only"), [None])
        self.assertEqual(asr_align._detect_langs("कमरे में घुसता जैसे हाथी टेबल बैठा तो"), ["hi"])
        mixed = asr_align._detect_langs("Stranded in the open waiting for the final gates to open " * 2 + "कमरे में घुसता जैसे हाथी")
        self.assertEqual(mixed, ["en", "hi"])

        lyric_words = [(0, "hello", "hl"), (0, "world", "vrld"), (1, "goodbye", "gdby"), (1, "friend", "frnd")]
        asr_words = [
            (2.0, 2.4, "hello", "hello", "hl"),
            (2.5, 3.0, "world", "world", "vrld"),
            (5.0, 5.5, "goodbye", "goodbye", "gdby"),
            (5.6, 6.1, "friend", "friend", "frnd"),
        ]
        matches = asr_align._align_sequence(lyric_words, asr_words)
        self.assertEqual(sorted(matches.keys()), [0, 1, 2, 3])
        aligned, frac = asr_align._build_line_times(["hello world", "goodbye friend"], lyric_words, matches, 20.0)
        self.assertEqual(frac, 1.0)
        self.assertEqual(len(aligned), 2)
        self.assertLess(aligned[0]["t"], aligned[1]["t"])

        with patch.dict(os.environ, {"PULSE_ASR_MODEL": "tiny"}):
            self.assertEqual(asr_align._default_model(), "tiny")

        self.assertEqual(asr_align._hint_latin_lang("dil mera tera hai nahi pyaar mein hum tum"), "hi")
        self.assertEqual(asr_align._hint_latin_lang("não vai com você pra mais tudo"), "pt")
        self.assertNotEqual(asr_align._hint_latin_lang("si ai të dua më shumë"), "fr")

        # Seed extraction handles flat grey vs saturated colour deterministically.
        grey = QImage(36, 36, QImage.Format.Format_RGB32)
        grey.fill(QColor(128, 128, 128))
        from PySide6.QtCore import QBuffer, QIODevice
        qb = QBuffer()
        qb.open(QIODevice.OpenModeFlag.WriteOnly)
        grey.save(qb, "PNG")
        r, g, b = extract_seed_color(bytes(qb.data()), "grey-key")
        self.assertEqual((r, g), (g, b))
        self.assertEqual(hex_rgba("#112233", 128), (17, 34, 51, 128))
        self.assertIn("lyric_autoscroll", PREF_DEFAULTS)
        self.assertEqual(RATE, 48000)

    def test_security_guards_safe_urlopen_and_sync_max_line(self):
        import queue
        import socket
        from pulse.sync import MAX_LINE_BYTES, Peer
        from pulse.util import safe_urlopen

        for bad in ("file:///etc/passwd", "ftp://example.com/a", "javascript:alert(1)"):
            with self.assertRaises(ValueError):
                safe_urlopen(bad)

        # Oversized TCP line closes cleanly instead of OOMing inbox.
        a, b = socket.socketpair()
        inbox: queue.Queue = queue.Queue()
        try:
            peer = Peer(a, inbox)
            try:
                b.sendall(b"x" * (MAX_LINE_BYTES + 64) + b"\n")
            except OSError:
                pass
            got = inbox.get(timeout=5)
            self.assertEqual(got, (peer, None))
            peer.close()
        finally:
            b.close()


if __name__ == "__main__":
    unittest.main()

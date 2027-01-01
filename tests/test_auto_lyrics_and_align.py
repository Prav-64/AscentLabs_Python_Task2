import math
import time
import unittest

import numpy as np

from pulse import align, timing
from pulse.audio import _EQ_FFT, _EQ_HALF, _EQ_HOP, Stretch, _compile_eq_fir
from pulse.config import EQ_PRESETS, RATE
from pulse.library import Track
from pulse.lyrics import Lyrics


class TestAutoLyricsAndAlign(unittest.TestCase):
    def test_auto_lyrics_scorer_prefers_complete_synced_over_truncated_or_plain(self):
        track = Track(title="Song", artist="Artist", duration=180.0)
        plain = {"lines": [], "plain": "word " * 120, "source": "Source: lyrics.ovh"}
        truncated = {
            "lines": [{"t": float(i * 3), "text": f"line {i} words here"} for i in range(10)],
            "plain": "",
            "source": "Source: LRCLIB",
        }
        collapsed = {
            "lines": [{"t": 0.0, "text": f"line {i}"} for i in range(20)],
            "plain": "",
            "source": "Source: LRCLIB",
        }
        full = {
            "lines": [{"t": 10.0 + i * 3.8, "text": f"line {i} sung clearly"} for i in range(40)],
            "plain": "",
            "source": "Source: Musixmatch",
        }
        s_plain = Lyrics._score_lyrics(plain, track)
        s_trunc = Lyrics._score_lyrics(truncated, track)
        s_coll = Lyrics._score_lyrics(collapsed, track)
        s_full = Lyrics._score_lyrics(full, track)
        self.assertGreater(s_full, s_trunc)
        self.assertGreater(s_trunc, s_plain)
        self.assertGreater(s_full, s_coll)

    def test_mid_side_aligner_runs_fast_and_monotonic(self):
        dur = 32.0
        n = int(RATE * dur)
        t = np.arange(n, dtype=np.float32) / RATE
        vox = ((t > 4.0) & (t < 28.0)).astype(np.float32) * (0.5 + 0.5 * np.sin(2 * np.pi * 4.0 * t)) * np.sin(2 * np.pi * 700.0 * t) * 0.25
        side = np.sin(2 * np.pi * 440.0 * t) * 0.12
        stereo = np.stack([vox + side, vox - side], axis=1)
        raw = np.clip(stereo * 32767.0, -32768, 32767).astype(np.int16).tobytes()

        t0 = time.perf_counter()
        env = align.analyze_pcm(raw, RATE, vocal_model=timing.vocal_model())
        self.assertIsNotNone(env)
        words = [f"Sing line number {i} now" for i in range(8)]
        rel = timing.predict_weights(words, [0] * len(words), "latin")
        out = align.align_lines(words, rel, dur, env, 0.07, 0.05, timing.align_params())
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        self.assertEqual(len(out), 8)
        self.assertTrue(all(b["t"] > a["t"] for a, b in zip(out, out[1:])))
        self.assertLess(out[-1]["t"], dur)
        self.assertLess(elapsed_ms, 250.0)

    def test_bass_boost_preserves_vocal_loudness_and_boosts_bass(self):
        def run_eq(x, gains):
            kernel, use_lim = _compile_eq_fir(tuple(gains))
            lim_state = [1.0] if use_lim else None
            n_blocks = (len(x) + _EQ_HOP - 1) // _EQ_HOP
            pad = np.zeros((n_blocks * _EQ_HOP, 2), dtype=np.float32)
            pad[:len(x)] = x
            in_buf = np.zeros((_EQ_FFT, 2), dtype=np.float32)
            chunks = []
            for b in range(n_blocks):
                in_buf[:_EQ_HOP] = in_buf[_EQ_HOP:]
                in_buf[_EQ_HOP:] = pad[b * _EQ_HOP:(b + 1) * _EQ_HOP]
                spec = np.fft.rfft(in_buf, axis=0) * kernel
                out = np.fft.irfft(spec, n=_EQ_FFT, axis=0)[_EQ_HOP:].astype(np.float32)
                chunks.append(np.frombuffer(Stretch._to_int16_bytes(np, out.copy(), lim_state), dtype=np.int16).reshape(-1, 2).astype(np.float32) / 32767.0)
            return np.concatenate(chunks, axis=0)[_EQ_HALF:_EQ_HALF + len(x)]

        def band_db(y, f_target):
            spec = np.abs(np.fft.rfft(y[:, 0]))
            freqs = np.fft.rfftfreq(len(y), 1.0 / RATE)
            return 20.0 * math.log10(max(1e-9, float(np.max(spec[np.abs(freqs - f_target) <= 8.0])) * 2.0 / len(y)))

        t = np.arange(RATE, dtype=np.float32) / RATE
        mix = np.repeat((0.16 * np.sin(2 * np.pi * 60 * t) + 0.22 * np.sin(2 * np.pi * 1000 * t))[:, None], 2, axis=1)
        flat = run_eq(mix, [0, 0, 0, 0, 0])
        bass = run_eq(mix, EQ_PRESETS["Bass Boost"])
        self.assertGreaterEqual(band_db(bass, 60) - band_db(flat, 60), 3.0)
        self.assertGreaterEqual((band_db(bass, 60) - band_db(bass, 1000)) - (band_db(flat, 60) - band_db(flat, 1000)), 5.0)
        self.assertLessEqual(band_db(flat, 1000) - band_db(bass, 1000), 3.0)
        self.assertLessEqual(float(np.max(np.abs(bass))), 0.971)

        sine = np.repeat((0.89 * np.sin(2 * np.pi * 70 * t))[:, None], 2, axis=1)
        y_hot = run_eq(sine, EQ_PRESETS["Bass Boost"])[RATE // 4:]
        spec = np.abs(np.fft.rfft(y_hot[:, 0] * np.hanning(len(y_hot))))
        freqs = np.fft.rfftfreq(len(y_hot), 1.0 / RATE)
        fund = float(np.max(spec[np.abs(freqs - 70.0) <= 6.0]))
        harms = float(np.sqrt(sum(float(np.max(spec[np.abs(freqs - 70.0 * k) <= 6.0])) ** 2 for k in range(2, 6))))
        self.assertLess(harms / max(fund, 1e-9), 0.005)

    def test_query_title_and_same_song_editions(self):
        self.assertEqual(Lyrics._query_title("Mortals (Hindi) (Official Lyric Video)"), "Mortals (Hindi)")
        self.assertEqual(Lyrics._query_title('Bom Diggy (From "Sonu Ke Titu") feat. Jasmin'), "Bom Diggy")
        hindi = Track("Mortals (Hindi)", "Warriyo", duration=230)
        self.assertTrue(Lyrics._same_song(hindi, "Mortals - Hindi", "Warriyo", 229))
        self.assertFalse(Lyrics._same_song(hindi, "Mortals", "Warriyo", 230))
        feat = Track("On & On (feat. Daniel Levi)", "Cartoon, Daniel Levi", duration=208)
        self.assertTrue(Lyrics._same_song(feat, "On & On (feat. Daniel Levi)", "Cartoon", 209))

    def test_align_skips_long_instrumental_drop(self):
        fps = 20.0
        dur = 80.0
        nf = int(dur * fps)
        vocal = np.full(nf, 0.85, dtype=np.float32)
        vocal[: int(12 * fps)] = 0.05
        vocal[int(32 * fps): int(52 * fps)] = 0.04
        vocal[int(72 * fps):] = 0.05
        beat = np.full(nf, 0.4, dtype=np.float32)
        entry = np.maximum(0.0, np.diff(vocal, prepend=vocal[0]))
        env = {
            "fps": fps, "duration": dur, "vocal": vocal, "beat": beat,
            "entry": entry, "first_vocal": 12.0, "last_vocal": 72.0, "vocal_conf": 0.50,
        }
        words = [f"line {i}" for i in range(8)]
        rel = [1.0] * 8
        aligned = align.align_lines(words, rel, dur, env, intro_frac=0.07, outro_frac=0.05)
        ts = [x["t"] for x in aligned]
        self.assertTrue(9.0 <= ts[0] <= 15.0, f"first line missed intro: {ts}")
        self.assertTrue(any(b - a >= 14.0 for a, b in zip(ts, ts[1:])), f"aligner failed to skip instrumental drop: {ts}")


if __name__ == "__main__":
    unittest.main()

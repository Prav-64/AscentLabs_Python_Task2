import math

import numpy as np

from pulse.config import RATE
from pulse.spectrum import stereo_fft

SIZE = 2048
SCALE = 1.0 / (32768.0 * (SIZE / 4.0))


def span(low, high):
    return slice(round(low * SIZE / RATE), round(high * SIZE / RATE) + 1)


BASS, VOICE, BODY, AIR = span(40, 150), span(220, 3500), span(180, 5000), span(6000, 15000)
_VOICE_N = VOICE.stop - VOICE.start
_BODY_N = BODY.stop - BODY.start
ATTACK = (0.09, 0.16, 0.14, 0.14, 0.12)
RELEASE = (0.45, 0.65, 0.55, 0.55, 0.45)
_ZERO5 = [0.0, 0.0, 0.0, 0.0, 0.0]


class Lights:
    def __init__(self):
        self.peak = np.full(5, 1e-3, dtype=np.float64)
        self.rest = np.zeros(5, dtype=np.float64)
        self.glow = np.zeros(5, dtype=np.float64)
        self._now = np.zeros(5, dtype=np.float64)
        self._level = np.zeros(5, dtype=np.float64)
        self._mid = np.empty(_VOICE_N, dtype=np.float32)
        self._side = np.empty(_VOICE_N, dtype=np.float32)
        self._ba = np.empty(_BODY_N, dtype=np.float32)
        self._bb = np.empty(_BODY_N, dtype=np.float32)
        self._shared = np.empty(_BODY_N, dtype=np.float32)
        self._tmp_c = np.empty(BASS.stop - BASS.start, dtype=np.complex64)
        self._vc = np.empty(_VOICE_N, dtype=np.complex64)
        self._tmp_f = np.empty(AIR.stop - AIR.start, dtype=np.float32)
        self._tmp_g = np.empty(AIR.stop - AIR.start, dtype=np.float32)
        self._bass_f = np.empty(BASS.stop - BASS.start, dtype=np.float32)
        self.last = self.punch = 0.0
        self.hit = 1e-3

    def _energy_from_fft(self, bins):
        left, right = bins[0], bins[1]
        np.add(left[BASS], right[BASS], out=self._tmp_c)
        np.abs(self._tmp_c, out=self._bass_f)
        bass = float(np.sqrt(np.dot(self._bass_f, self._bass_f)))

        np.add(left[VOICE], right[VOICE], out=self._vc)
        np.abs(self._vc, out=self._mid)
        np.subtract(left[VOICE], right[VOICE], out=self._vc)
        np.abs(self._vc, out=self._side)
        np.multiply(self._side, 1.5, out=self._side)
        np.subtract(self._mid, self._side, out=self._mid)
        np.maximum(self._mid, 0.0, out=self._mid)
        voice = float(np.sqrt(np.dot(self._mid, self._mid))) * 0.5

        np.abs(left[BODY], out=self._ba)
        np.abs(right[BODY], out=self._bb)
        np.minimum(self._ba, self._bb, out=self._shared)
        np.multiply(self._shared, 0.6, out=self._shared)
        np.subtract(self._ba, self._shared, out=self._ba)
        np.subtract(self._bb, self._shared, out=self._bb)
        west = float(np.sqrt(np.dot(self._ba, self._ba)))
        east = float(np.sqrt(np.dot(self._bb, self._bb)))

        np.abs(left[AIR], out=self._tmp_f)
        np.abs(right[AIR], out=self._tmp_g)
        np.add(self._tmp_f, self._tmp_g, out=self._tmp_f)
        air = float(np.sqrt(np.dot(self._tmp_f, self._tmp_f)))

        factor = SCALE * 0.5
        self._now[0] = bass * factor
        self._now[1] = voice * factor
        self._now[2] = west * factor
        self._now[3] = east * factor
        self._now[4] = air * factor
        return self._now

    def energy(self, frame):
        return self._energy_from_fft(stereo_fft(frame))

    def step(self, frame, dt, fft_bins=None):
        rise_time = fall_time = 1.2
        if fft_bins is not None or len(frame) == SIZE * 4:
            now = self._energy_from_fft(fft_bins if fft_bins is not None else stereo_fft(frame))
            d_peak = math.exp(-dt / 6.0)
            d_rest = 1.0 - math.exp(-dt / 1.5)
            d_hit = math.exp(-dt / 4.0)
            pmax = 0.0
            for i in range(5):
                p = max(now[i], self.peak[i] * d_peak)
                self.peak[i] = p
                if p > pmax:
                    pmax = p
            floor = max(4e-3, pmax * 0.15)
            for i in range(5):
                p = self.peak[i]
                if p < floor:
                    p = self.peak[i] = floor
                r = self.rest[i] + (now[i] - self.rest[i]) * d_rest
                self.rest[i] = r
                val = (now[i] * 0.45 + max(0.0, now[i] - r) * 1.3) / p
                self._level[i] = 0.0 if val <= 0.0 else (1.0 if val >= 1.0 else val ** 1.3)
            rise = max(0.0, now[0] - self.last)
            self.last = now[0]
            self.hit = max(rise, self.hit * d_hit, 0.02)
            onset = rise / self.hit if rise > self.hit * 0.3 else 0.0
        else:
            for i in range(5):
                self._level[i] = 0.0
            onset = 0.0
        self.punch = max(onset, self.punch * math.exp(-dt / (0.2 * fall_time)))
        self._level[0] = self._level[0] * 0.7 + self.punch * 0.3
        out = _ZERO5.copy()
        for i in range(5):
            lv = float(self._level[i])
            g = float(self.glow[i])
            tau = (ATTACK[i] * rise_time) if lv > g else (RELEASE[i] * fall_time)
            g += (lv - g) * (1.0 - math.exp(-dt / tau))
            if g < 0.004:
                g = 0.0
            self.glow[i] = g
            out[i] = g
        return out

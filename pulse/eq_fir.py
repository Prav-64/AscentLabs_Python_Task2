"""FIR equalizer filter design helpers used by pulse.audio.Stretch."""
import math

from pulse.config import RATE
from pulse.util import eq_freqs

_EQ_FFT = 4096
_EQ_HOP = 2048
_EQ_TAPS = 2047
_EQ_HALF = _EQ_TAPS // 2


def _biquad_mag(w, kind, freq, gain_db, np, bw=1.0):
    if abs(gain_db) < 0.05:
        return np.ones_like(w)
    A = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * max(10.0, min(RATE * 0.49, float(freq))) / RATE
    cw, sw = math.cos(w0), math.sin(w0)
    if kind == "peak":
        alpha = sw * math.sinh((math.log(2.0) / 2.0) * bw * w0 / max(sw, 1e-6))
        b0, b1, b2 = 1.0 + alpha * A, -2.0 * cw, 1.0 - alpha * A
        a0, a1, a2 = 1.0 + alpha / A, -2.0 * cw, 1.0 - alpha / A
    else:
        alpha = sw * 0.7071067811865476
        sqA = 2.0 * math.sqrt(A) * alpha
        if kind == "low":
            b0 = A * ((A + 1.0) - (A - 1.0) * cw + sqA)
            b1 = 2.0 * A * ((A - 1.0) - (A + 1.0) * cw)
            b2 = A * ((A + 1.0) - (A - 1.0) * cw - sqA)
            a0 = (A + 1.0) + (A - 1.0) * cw + sqA
            a1 = -2.0 * ((A - 1.0) + (A + 1.0) * cw)
            a2 = (A + 1.0) + (A - 1.0) * cw - sqA
        else:
            b0 = A * ((A + 1.0) + (A - 1.0) * cw + sqA)
            b1 = -2.0 * A * ((A - 1.0) + (A + 1.0) * cw)
            b2 = A * ((A + 1.0) + (A - 1.0) * cw - sqA)
            a0 = (A + 1.0) - (A - 1.0) * cw + sqA
            a1 = 2.0 * ((A - 1.0) - (A + 1.0) * cw)
            a2 = (A + 1.0) - (A - 1.0) * cw - sqA
    z1 = np.exp(-1j * w)
    z2 = z1 * z1
    return np.abs((b0 + b1 * z1 + b2 * z2) / (a0 + a1 * z1 + a2 * z2))


def compile_eq_fir(eq_gains: tuple[float, ...], np):
    freqs = eq_freqs(len(eq_gains))
    octaves = round(math.log2(16000 / 32) / (len(freqs) - 1), 2)
    max_boost = max(0.0, *eq_gains)
    w = np.linspace(0.0, math.pi, _EQ_FFT // 2 + 1, dtype=np.float64)
    mag = np.ones(w.shape, dtype=np.float64)
    last = len(freqs) - 1
    for band, gain in enumerate(eq_gains):
        if abs(gain) < 0.1:
            continue
        if band == 0:
            mag *= _biquad_mag(w, "low", freqs[band] * 7 // 2, gain, np)
        elif band == last:
            mag *= _biquad_mag(w, "high", freqs[band] // 2, gain, np)
        else:
            mag *= _biquad_mag(w, "peak", freqs[band], gain, np, octaves)
    # Cap stacked adjacent band boosts so playback stays clean without clipping.
    if max_boost > 0.0:
        cap = max_boost + 1.0
        db = 20.0 * np.log10(np.maximum(mag, 1e-6))
        over = db > cap * 0.75
        if np.any(over):
            head = cap - cap * 0.75
            db[over] = cap * 0.75 + head * np.tanh((db[over] - cap * 0.75) / max(head, 1e-3))
            mag = 10.0 ** (db / 20.0)
    preamp = 10.0 ** ((-min(4.0, 0.35 * max_boost)) / 20.0)
    mag *= preamp
    impulse = np.fft.fftshift(np.fft.irfft(mag, n=_EQ_FFT))
    center = _EQ_FFT // 2
    taps = impulse[center - _EQ_HALF:center + _EQ_HALF + 1] * np.hanning(_EQ_TAPS)
    kernel = np.zeros(_EQ_FFT, dtype=np.float32)
    kernel[:_EQ_TAPS] = taps.astype(np.float32)
    return np.fft.rfft(kernel).astype(np.complex64)[:, None], True

import numpy as np

SIZE, BANDS = 2048, 32
EDGES = np.geomspace(2, 700, BANDS + 1).astype(np.intp)
STARTS, TOP = EDGES[:-1], int(EDGES[-1])
WINDOW = np.hanning(SIZE).astype(np.float32)
TILT = np.arange(BANDS, dtype=np.float32) * 0.5
INTO = np.lib.NumpyVersion(np.__version__) >= "2.0.0"

_stereo = np.empty((2, SIZE), np.float32)
_freq2 = np.empty((2, SIZE // 2 + 1), np.complex64)
_mono_freq = np.empty(TOP, np.complex64)
_mags = np.empty(TOP, np.float32)
_peaks = np.empty(BANDS, np.float32)
_pad = np.empty(BANDS + 2, np.float32)


def stereo_fft(raw: bytes):
    pcm = np.frombuffer(raw, np.int16)
    np.copyto(_stereo[0], pcm[0::2], casting="unsafe")
    np.copyto(_stereo[1], pcm[1::2], casting="unsafe")
    np.multiply(_stereo, WINDOW, out=_stereo)
    return np.fft.rfft(_stereo, axis=1, out=_freq2) if INTO else np.fft.rfft(_stereo, axis=1)


def spectrum_from_fft(bins, gain: float, fluid: bool = False) -> list:
    np.add(bins[0, :TOP], bins[1, :TOP], out=_mono_freq)
    np.abs(_mono_freq, out=_mags, casting="same_kind")
    np.maximum.reduceat(_mags, STARTS, out=_peaks)
    np.multiply(_peaks, 1 / 65536, out=_peaks)
    np.add(_peaks, 1e-6, out=_peaks)
    np.log10(_peaks, out=_peaks)
    np.multiply(_peaks, 20, out=_peaks)
    np.add(_peaks, TILT, out=_peaks)
    np.multiply(_peaks, 1 / 50, out=_peaks)
    np.clip(_peaks, 0, 1, out=_peaks)
    np.multiply(_peaks, gain, out=_peaks)
    if fluid:
        _pad[1:-1] = _peaks
        _pad[0], _pad[-1] = _peaks[0], _peaks[-1]
        np.add(_peaks, _peaks, out=_peaks)
        np.add(_peaks, _pad[:-2], out=_peaks)
        np.add(_peaks, _pad[2:], out=_peaks)
        np.multiply(_peaks, 1.08 / 4, out=_peaks)
    return _peaks.tolist()


def spectrum(raw: bytes, gain: float, fluid: bool = False) -> list:
    return spectrum_from_fft(stereo_fft(raw), gain, fluid)

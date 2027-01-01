"""Lightweight pure-NumPy mid-side vocal/beat analyzer and monotonic DP lyric aligner."""

_NFFT = 512      # ~42.7 ms window at 12 kHz
_HOP = 600       # 50 ms frame step -> 3600 frames for a 3-min song
_FPS = 12000.0 / _HOP
_NBANDS = 16
_VOCAL_LO = int(round(280.0 * _NFFT / 12000.0))
_VOCAL_HI = int(round(3600.0 * _NFFT / 12000.0))
_BASS_LO = max(1, int(round(50.0 * _NFFT / 12000.0)))
_BASS_HI = int(round(250.0 * _NFFT / 12000.0))
_BANDS_CACHE = None

DEFAULT_ALIGN = {
    "vocal_thresh": 0.40,
    "w_entry": 1.35,
    "w_beat": 0.15,
    "w_dur": 1.80,
    "w_gap": 0.35,
    "entry_offset": -0.06,
    "end_shift": 3.8,
    "search_s": 2.6,
    "bound_blend": 0.78,
}

# Fallback weights if timing_mlp.json has no trained vocal classifier yet.
# Features: [mid_vocal_norm, center_ratio, syllabic_mod, low_flatness, vocal_vs_bass, onset_norm, beat_norm]
DEFAULT_VOCAL_W = [1.2, 1.0, 0.8, 0.4, 0.5, 0.2, -0.3]
DEFAULT_VOCAL_B = -1.3


def _norm01(arr, np, lo_q=10, hi_q=95):
    if arr.size == 0:
        return arr
    lo = float(np.percentile(arr, lo_q))
    hi = float(np.percentile(arr, hi_q))
    if hi - lo < 1e-6:
        return np.zeros_like(arr, dtype=np.float32)
    return np.clip((arr - lo) / (hi - lo), 0.0, 1.0).astype(np.float32)


def _smooth(arr, k: int, np):
    if arr.size < k or k <= 1:
        return arr
    ker = np.ones(k, dtype=np.float32) / k
    return np.convolve(arr, ker, mode="same").astype(np.float32)


def _log_bands(np):
    global _BANDS_CACHE
    if _BANDS_CACHE is None:
        freqs = np.fft.rfftfreq(_NFFT, d=1.0 / 12000.0)
        edges = np.geomspace(90.0, 5800.0, _NBANDS + 1)
        masks = np.zeros((_NBANDS, freqs.size), dtype=np.float32)
        for b in range(_NBANDS):
            idx = np.where((freqs >= edges[b]) & (freqs < edges[b + 1]))[0]
            if idx.size == 0:
                idx = np.array([int(np.argmin(np.abs(freqs - 0.5 * (edges[b] + edges[b + 1]))))])
            masks[b, idx] = 1.0 / idx.size
        _BANDS_CACHE = masks
    return _BANDS_CACHE


def _norm_cols(mat, np, lo_q=10, hi_q=95):
    lo = np.percentile(mat, lo_q, axis=0, keepdims=True)
    hi = np.percentile(mat, hi_q, axis=0, keepdims=True)
    span = np.where(hi - lo < 1e-6, 1.0, hi - lo)
    return np.clip((mat - lo) / span, 0.0, 1.0).astype(np.float32)


def _score_vocals(m_mag, s_mag, feats, vocal_model: dict, np):
    if "w1" in vocal_model and "w2" in vocal_model and "w3" in vocal_model:
        bands = _log_bands(np)
        m_band = _norm_cols(np.log1p(m_mag @ bands.T * 18.0), np)
        s_band = _norm_cols(np.log1p(s_mag @ bands.T * 18.0), np)
        feats_full = np.concatenate([m_band, s_band, feats], axis=1).astype(np.float32)
        mean = np.asarray(vocal_model["mean"], dtype=np.float32)
        std = np.maximum(np.asarray(vocal_model["std"], dtype=np.float32), 1e-4)
        xn = (feats_full - mean) / std
        z1 = np.tanh(xn @ np.asarray(vocal_model["w1"], dtype=np.float32) + np.asarray(vocal_model["b1"], dtype=np.float32))
        z2 = np.tanh(z1 @ np.asarray(vocal_model["w2"], dtype=np.float32) + np.asarray(vocal_model["b2"], dtype=np.float32))
        logits = np.clip(z2 @ np.asarray(vocal_model["w3"], dtype=np.float32) + float(vocal_model["b3"]), -14.0, 14.0)
        return _smooth(1.0 / (1.0 + np.exp(-logits)), 7, np), feats_full
    vw = np.asarray(vocal_model.get("w") or DEFAULT_VOCAL_W, dtype=np.float32)
    vb = float(vocal_model.get("b", DEFAULT_VOCAL_B))
    logits = np.clip(feats @ vw + vb, -12.0, 12.0)
    return _smooth(1.0 / (1.0 + np.exp(-logits)), 7, np), feats


def _extract_features(m_mag, s_mag, np):
    m_vox = m_mag[:, _VOCAL_LO:_VOCAL_HI]
    s_vox = s_mag[:, _VOCAL_LO:_VOCAL_HI]
    m_bass = m_mag[:, _BASS_LO:_BASS_HI]

    m_vrms = np.sqrt(np.mean(m_vox * m_vox, axis=1))
    s_vrms = np.sqrt(np.mean(s_vox * s_vox, axis=1))
    m_brms = np.sqrt(np.mean(m_bass * m_bass, axis=1))
    f_mid = _norm01(np.log1p(m_vrms * 20.0), np, 10, 95)
    f_center = _norm01(m_vrms / np.maximum(m_vrms + s_vrms, 1e-5), np, 10, 95)
    f_vbass = _norm01(np.log1p(m_vrms * 20.0) - 0.6 * np.log1p(m_brms * 20.0), np, 10, 95)

    # singing syllables modulate strongly around 2-8 Hz; sustained pads stay flat
    fast = _smooth(f_mid, 3, np)
    slow = _smooth(f_mid, 17, np)
    f_mod = _norm01(np.sqrt(_smooth((fast - slow) ** 2, 11, np)), np, 10, 95)

    gmean = np.exp(np.mean(np.log(np.maximum(m_vox, 1e-6)), axis=1))
    amean = np.maximum(np.mean(m_vox, axis=1), 1e-6)
    f_harm = (1.0 - _norm01(gmean / amean, np, 5, 95)).astype(np.float32)

    diff_b = np.maximum(0.0, np.diff(m_bass, axis=0, prepend=m_bass[:1]))
    diff_v = np.maximum(0.0, np.diff(m_vox, axis=0, prepend=m_vox[:1]))
    f_beat = _norm01(diff_b.mean(axis=1), np, 25, 98)
    f_onset = _norm01(diff_v.mean(axis=1), np, 25, 98)
    feats = np.stack([f_mid, f_center, f_mod, f_harm, f_vbass, f_onset, f_beat], axis=1).astype(np.float32)
    return feats, f_beat, f_onset


def analyze_pcm(raw_int16: bytes, rate: int = 48000, vocal_model: dict | None = None) -> dict | None:
    """Extract 20 Hz mid-side vocal-presence, syllabic modulation, and beat-onset curves."""
    import numpy as np
    if not raw_int16 or len(raw_int16) < 48000 * 4 * 20:
        return None
    n_stereo = len(raw_int16) // 4
    pcm = np.frombuffer(raw_int16, dtype=np.int16, count=n_stereo * 2).reshape(n_stereo, 2)
    ds = max(1, int(round(rate / 12000.0)))
    usable = (n_stereo // ds) * ds
    st = pcm[:usable].astype(np.float32).reshape(-1, ds, 2).mean(axis=1) * (1.0 / 32768.0)
    if st.shape[0] < _NFFT * 4:
        return None
    # lead vocals are panned dead center (mid) while wide synths/reverb sit in side
    mid = (st[:, 0] + st[:, 1]) * 0.5
    side = (st[:, 0] - st[:, 1]) * 0.5
    n_frames = 1 + (mid.size - _NFFT) // _HOP
    stride = mid.strides[0]
    win = np.hanning(_NFFT).astype(np.float32)
    m_frames = np.lib.stride_tricks.as_strided(mid, shape=(n_frames, _NFFT), strides=(stride * _HOP, stride))
    s_frames = np.lib.stride_tricks.as_strided(side, shape=(n_frames, _NFFT), strides=(stride * _HOP, stride))
    m_mag = np.abs(np.fft.rfft(m_frames * win, n=_NFFT, axis=1)).astype(np.float32)
    s_mag = np.abs(np.fft.rfft(s_frames * win, n=_NFFT, axis=1)).astype(np.float32)

    feats, f_beat, f_onset = _extract_features(m_mag, s_mag, np)
    vm = vocal_model or {}
    vocal_prob, out_feats = _score_vocals(m_mag, s_mag, feats, vm, np)
    rise = _norm01(np.maximum(0.0, np.diff(vocal_prob, prepend=vocal_prob[0])), np, 30, 98)
    entry = np.clip(0.50 * rise + 0.30 * f_onset + 0.20 * f_beat, 0.0, 1.0).astype(np.float32)

    dur = mid.size / (rate / ds)
    # sustained vocal start/end using high-confidence runs (> 0.5s)
    run = _smooth((vocal_prob > float(vm.get("thresh", 0.52))).astype(np.float32), 11, np) > 0.65
    idx = np.nonzero(run)[0]
    conf = float(idx.size) / max(1.0, len(vocal_prob))
    first_v = max(0.0, min(float(idx[0] / _FPS) if idx.size else dur * 0.07, min(40.0, dur * 0.30)))
    last_v = max(first_v + 8.0, min(float(idx[-1] / _FPS) if idx.size else dur * 0.94, dur - 0.5))

    return {
        "fps": _FPS,
        "duration": float(dur),
        "feats": out_feats,
        "vocal": vocal_prob,
        "beat": f_beat,
        "entry": entry,
        "first_vocal": first_v,
        "last_vocal": last_v,
        "vocal_conf": conf,
    }


def _expected_times(rel_weights, start: float, end: float, env: dict | None, v_th: float) -> list[float]:
    total_w = max(1e-6, sum(rel_weights))
    span = end - start
    expected = [start]
    acc = start
    for w in rel_weights[:-1]:
        acc += (w / total_w) * span
        expected.append(acc)
    if env is None or not (0.12 <= env.get("vocal_conf", 0.0) <= 0.92):
        return expected
    import numpy as np
    fps = float(env["fps"])
    vocal = env["vocal"]
    nf = len(vocal)
    f0 = max(0, min(nf - 2, int(start * fps)))
    f1 = max(f0 + 2, min(nf, int(end * fps)))
    seg_v = vocal[f0:f1]
    if seg_v.size < 8:
        return expected
    # Map line weights over cumulative vocal activity so instrumental drops/solos are skipped naturally
    act = np.where(seg_v >= v_th * 0.85, np.maximum(0.35, seg_v), 0.08).astype(np.float32)
    csum_act = np.cumsum(act)
    tot_act = float(csum_act[-1])
    if tot_act <= 1.0:
        return expected
    cum_w = np.cumsum([0.0, *rel_weights[:-1]], dtype=np.float32) / total_w
    anchors = np.searchsorted(csum_act, cum_w * tot_act) + f0
    return [float(idx) / fps for idx in np.clip(anchors, f0, f1 - 1)]


def _viterbi_align(words, expected, env: dict, p: dict) -> list[dict]:
    import numpy as np
    fps = float(env["fps"])
    inv_fps = 1.0 / fps
    vocal, beat, entry = env["vocal"], env["beat"], env["entry"]
    nf = int(len(entry))
    step_f = 2  # 100 ms grid
    search_s = float(p.get("search_s", 2.6))
    w_dur, w_entry, w_beat, w_gap = float(p["w_dur"]), float(p["w_entry"]), float(p["w_beat"]), float(p["w_gap"])
    v_th, offset = float(p["vocal_thresh"]), float(p["entry_offset"])

    csum_break = np.empty(nf + 1, dtype=np.float32)
    csum_break[0] = 0.0
    np.cumsum((vocal < v_th).astype(np.float32), out=csum_break[1:])

    cands = []
    for t_exp in expected:
        lo = max(0, int((t_exp - search_s) * fps))
        hi = min(nf - 1, int((t_exp + search_s) * fps))
        cands.append(
            np.array([max(0, min(nf - 1, lo))], dtype=np.int32)
            if hi <= lo
            else np.arange(lo, hi + 1, step_f, dtype=np.int32)
        )

    c0 = cands[0]
    row0 = (w_entry * entry[c0] + w_beat * beat[c0] - 0.7 * np.abs(c0 * inv_fps - expected[0]) / max(0.5, search_s)).astype(np.float32)
    dp = [row0]
    back = [np.full(len(c0), -1, dtype=np.int32)]

    min_gap_f = max(2, int(0.40 * fps))
    for i in range(1, len(words)):
        exp_gap = max(0.5, expected[i] - expected[i - 1])
        prev_c, prev_s, cur_c = cands[i - 1], dp[i - 1], cands[i]
        df = cur_c[:, None] - prev_c[None, :]
        valid = df >= min_gap_f
        gap_s = df.astype(np.float32) * inv_fps
        break_s = (csum_break[cur_c][:, None] - csum_break[prev_c][None, :]) * inv_fps
        sung_s = np.maximum(0.35, gap_s - 0.50 * break_s)
        dur_pen = -w_dur * np.abs(np.log(sung_s / exp_gap))
        scores = prev_s[None, :] + np.where(valid, dur_pen, -1e9)
        best_j = np.argmax(scores, axis=1).astype(np.int32)
        best_val = scores[np.arange(len(cur_c)), best_j]
        no_valid = ~np.any(valid, axis=1)
        if np.any(no_valid):
            fb_j = np.argmin(np.abs(df[no_valid]), axis=1).astype(np.int32)
            best_j[no_valid] = fb_j
            best_val[no_valid] = prev_s[fb_j] - 2.0
        e_bonus = w_entry * entry[cur_c] + w_beat * beat[cur_c] - w_gap * (vocal[cur_c] < v_th * 0.7).astype(np.float32)
        dp.append((best_val + e_bonus).astype(np.float32))
        back.append(best_j)

    j = int(np.argmax(dp[-1]))
    chosen = [0] * len(words)
    for i in range(len(words) - 1, -1, -1):
        chosen[i] = int(cands[i][j])
        j = int(back[i][j])

    out, prev_t = [], -1.0
    for txt, f in zip(words, chosen):
        t = max(prev_t + 0.15, round(max(0.0, f * inv_fps + offset), 2))
        prev_t = t
        out.append({"t": t, "text": txt})
    return out


def align_lines(
    words: list[str],
    rel_weights: list[float],
    duration: float,
    env: dict | None,
    intro_frac: float = 0.07,
    outro_frac: float = 0.05,
    params: dict | None = None,
) -> list[dict]:
    """Align MLP-predicted line durations onto vocal entries and beats via bounded monotonic DP."""
    n = len(words)
    if n < 2 or duration < 15.0:
        return []
    p = {**DEFAULT_ALIGN, **(params or {})}
    prior_start = min(duration * intro_frac, 30.0)
    prior_end = duration - min(duration * outro_frac, 30.0)
    if env is not None and 0.12 <= env.get("vocal_conf", 0.0) <= 0.90:
        # Trust clear vocal start/end detection strongly so long EDM/NCS intros never land early
        blend = float(p.get("bound_blend", 0.72))
        end_v = max(env["first_vocal"] + 8.0, env["last_vocal"] - float(p.get("end_shift", 0.0)))
        start = blend * env["first_vocal"] + (1.0 - blend) * prior_start
        end = blend * end_v + (1.0 - blend) * prior_end
    else:
        start, end = prior_start, prior_end
    if end <= start + max(4.0, n * 0.35):
        start, end = duration * 0.05, duration * 0.95

    expected = _expected_times(rel_weights, start, end, env, float(p["vocal_thresh"]))
    if env is None or n < 4:
        return [{"t": round(t, 2), "text": txt} for t, txt in zip(expected, words)]
    return _viterbi_align(words, expected, env, p)

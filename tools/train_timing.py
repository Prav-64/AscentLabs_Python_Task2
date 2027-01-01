"""Offline trainer for Pulse Player's compact lyric-timing MLP + 39-band mid-side vocal MLP.

Trains:
  1. A 14->24->1 pure-NumPy MLP (Huber loss + AdamW + L2) on all cached synced
     songs in .cache/*.lyrics.json (5-fold song-level CV).
  2. A 39->32->16->1 mid-side log-frequency vocal-activity MLP (16 mid bands +
     16 side bands + 7 acoustic summary features) on audio-paired songs.
  3. Bounded monotonic DP vocal/beat alignment parameters (learned end_shift &
     entry_offset) evaluated on the paired songs.

Saves compact JSON weights (~18 KB) to pulse/timing_mlp.json (zero PyTorch/GPU runtime cost).
"""
import gc
import json
import math
import os
import subprocess
import sys
from pathlib import Path
from statistics import median

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pulse import align, timing
from pulse.config import CACHE_DIR, NO_WIN, RATE, ffmpeg_exe


def load_dataset():
    cache = Path(CACHE_DIR)
    songs = []
    for lp in sorted(cache.glob("*.lyrics.json")):
        try:
            data = json.loads(lp.read_text(encoding="utf-8", errors="ignore"))
        except (OSError, ValueError):
            continue
        lines = data.get("lines") or []
        if len(lines) < 8:
            continue
        sung = []
        for a, b in zip(lines, lines[1:]):
            if not timing.is_lyric_line(a["text"]):
                continue
            gap = float(b["t"]) - float(a["t"])
            if gap > 0.3:
                sung.append((a["text"], gap, not timing.is_lyric_line(b["text"]), float(a["t"])))
        if len(sung) < 8:
            continue
        usual = median(g for _, g, _, _ in sung)
        clean = [x for x in sung if x[1] < usual * 2.5]
        if len(clean) < 6:
            continue
        mean_gap = sum(g for _, g, _, _ in clean) / len(clean)
        mean_syll = max(1.0, float(np.mean([timing.features(t, e)[1] for t, _, e, _ in clean])))
        script = timing.detect_script(" ".join(t for t, _, _, _ in clean))
        seen = set()
        feats, prior_feats, targets = [], [], []
        for i, (txt, gap, end, _) in enumerate(clean):
            norm = " ".join(txt.casefold().split())
            feats.append(timing.mlp_features_14(txt, end, i / max(1, len(clean) - 1), norm in seen, script, mean_syll))
            prior_feats.append(timing.features(txt, end))
            targets.append(max(0.2, min(3.0, gap / mean_gap)))
            seen.add(norm)
        ap = lp.with_name(lp.name.replace(".lyrics.json", ".audio"))
        mp = lp.with_name(lp.name.replace(".lyrics.json", ".json"))
        dur = 0.0
        if mp.exists():
            try:
                dur = float(json.loads(mp.read_text(encoding="utf-8")).get("duration") or 0.0)
            except (OSError, ValueError):
                pass
        if dur <= 0.0:
            dur = float(lines[-1]["t"]) + usual * 2.0
        songs.append({
            "key": lp.name.replace(".lyrics.json", ""),
            "script": script,
            "lines": lines,
            "duration": dur,
            "audio_path": str(ap) if ap.exists() else "",
            "x": np.asarray(feats, dtype=np.float32),
            "xp": np.asarray(prior_feats, dtype=np.float32),
            "y": np.asarray(targets, dtype=np.float32),
        })
    return songs


def train_text_mlp(x_tr, y_tr, hidden=24, epochs=420, lr=0.010, wd=0.025, delta=0.42, seed=7):
    rng = np.random.default_rng(seed)
    mean = x_tr.mean(axis=0)
    std = np.maximum(x_tr.std(axis=0), 1e-4)
    xn = (x_tr - mean) / std
    n, d = xn.shape
    w1 = rng.normal(0.0, np.sqrt(1.0 / d), size=(d, hidden)).astype(np.float32)
    b1 = np.zeros(hidden, dtype=np.float32)
    w2 = rng.normal(0.0, np.sqrt(1.0 / hidden), size=(hidden,)).astype(np.float32)
    b2 = np.float32(float(y_tr.mean()))
    params = [w1, b1, w2, b2]
    m = [np.zeros_like(p) for p in params]
    v = [np.zeros_like(p) for p in params]
    for ep in range(1, epochs + 1):
        h = np.tanh(xn @ w1 + b1)
        pred = h @ w2 + b2
        err = pred - y_tr
        abs_e = np.abs(err)
        go = np.where(abs_e <= delta, err, delta * np.sign(err)) / n
        gw2 = h.T @ go + wd * w2
        gb2 = np.float32(go.sum())
        dh = (go[:, None] * w2[None, :]) * (1.0 - h * h)
        gw1 = xn.T @ dh + wd * w1
        gb1 = dh.sum(axis=0)
        grads = [gw1, gb1, gw2, gb2]
        clr = lr * 0.5 * (1.0 + math.cos(math.pi * ep / epochs))
        for k in range(4):
            m[k] = 0.9 * m[k] + 0.1 * grads[k]
            v[k] = 0.999 * v[k] + 0.001 * (grads[k] * grads[k])
            params[k] = params[k] - clr * (m[k] / (1.0 - 0.9 ** ep)) / (np.sqrt(v[k] / (1.0 - 0.999 ** ep)) + 1e-8)
        w1, b1, w2, b2 = params
    return {
        "mean": [round(float(v), 5) for v in mean],
        "std": [round(float(v), 5) for v in std],
        "w1": [[round(float(c), 5) for c in row] for row in w1],
        "b1": [round(float(v), 5) for v in b1],
        "w2": [round(float(v), 5) for v in w2],
        "b2": round(float(b2), 5),
    }


def predict_text_mlp(mlp, x):
    xn = (x - np.asarray(mlp["mean"], np.float32)) / np.maximum(np.asarray(mlp["std"], np.float32), 1e-4)
    h = np.tanh(xn @ np.asarray(mlp["w1"], np.float32) + np.asarray(mlp["b1"], np.float32))
    return np.maximum(0.2, h @ np.asarray(mlp["w2"], np.float32) + float(mlp["b2"]))


def decode_audio_pcm(audio_path: str) -> bytes:
    cmd = [ffmpeg_exe(), "-loglevel", "error", "-i", audio_path, "-f", "s16le", "-ar", str(RATE), "-ac", "2", "-"]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WIN, timeout=30)
    return proc.stdout if proc.returncode == 0 else b""


def song_vocal_labels(lines, n_frames, fps):
    sung_lines = [x for x in lines if timing.is_lyric_line(x["text"])]
    if len(sung_lines) < 4:
        return None
    ts = [float(x["t"]) for x in sung_lines]
    gaps = [b - a for a, b in zip(ts, ts[1:]) if b > a]
    usual = median(gaps) if gaps else 3.0
    y = np.full(n_frames, -1.0, dtype=np.float32)
    i_end = max(0, int((ts[0] - 0.5) * fps))
    o_start = min(n_frames, int((ts[-1] + usual * 1.1 + 0.5) * fps))
    if i_end > 4:
        y[:i_end] = 0.0
    if o_start < n_frames - 4:
        y[o_start:] = 0.0
    for a, b in zip(ts, ts[1:]):
        gap = b - a
        if gap > usual * 2.4 and gap > 6.5:
            s0 = min(n_frames, int((a + usual * 0.9) * fps))
            s1 = max(s0, int((b - 0.5) * fps))
            if s1 > s0 + 4:
                y[s0:s1] = 0.0
        else:
            s0 = max(0, int(a * fps))
            s1 = min(n_frames, int(min(b, a + usual * 1.2) * fps))
            if s1 > s0:
                y[s0:s1] = 1.0
    return y


def train_vocal_mlp(x, y, h1=32, h2=16, epochs=95, batch=8192, lr=0.015, wd=0.004, seed=7):
    rng = np.random.default_rng(seed)
    mean = x.mean(axis=0)
    std = np.maximum(x.std(axis=0), 1e-4)
    xn = (x - mean) / std
    n, d = xn.shape
    pos = max(1.0, float(y.sum()))
    neg = max(1.0, float(n - pos))
    sw = np.where(y > 0.5, 0.5 * n / pos, 0.5 * n / neg).astype(np.float32)
    w1 = rng.normal(0.0, np.sqrt(1.0 / d), (d, h1)).astype(np.float32)
    b1 = np.zeros(h1, dtype=np.float32)
    w2 = rng.normal(0.0, np.sqrt(1.0 / h1), (h1, h2)).astype(np.float32)
    b2 = np.zeros(h2, dtype=np.float32)
    w3 = rng.normal(0.0, np.sqrt(1.0 / h2), h2).astype(np.float32)
    b3 = np.float32(0.0)
    params = [w1, b1, w2, b2, w3, b3]
    ms = [np.zeros_like(p) for p in params]
    vs = [np.zeros_like(p) for p in params]
    step_i = 0
    for ep in range(1, epochs + 1):
        perm = rng.permutation(n)
        clr = lr * 0.5 * (1.0 + math.cos(math.pi * ep / epochs))
        for st in range(0, n, batch):
            idx = perm[st:st + batch]
            xb, yb, wb = xn[idx], y[idx], sw[idx]
            z1 = np.tanh(xb @ w1 + b1)
            z2 = np.tanh(z1 @ w2 + b2)
            p = 1.0 / (1.0 + np.exp(-np.clip(z2 @ w3 + b3, -14.0, 14.0)))
            go = (p - yb) * wb / len(idx)
            gw3 = z2.T @ go + wd * w3
            gb3 = np.float32(go.sum())
            dz2 = (go[:, None] * w3[None, :]) * (1.0 - z2 * z2)
            gw2 = z1.T @ dz2 + wd * w2
            gb2 = dz2.sum(axis=0)
            dz1 = (dz2 @ w2.T) * (1.0 - z1 * z1)
            gw1 = xb.T @ dz1 + wd * w1
            gb1 = dz1.sum(axis=0)
            grads = [gw1, gb1, gw2, gb2, gw3, gb3]
            step_i += 1
            bc1, bc2 = 1.0 - 0.9 ** step_i, 1.0 - 0.999 ** step_i
            for k in range(6):
                ms[k] = 0.9 * ms[k] + 0.1 * grads[k]
                vs[k] = 0.999 * vs[k] + 0.001 * (grads[k] * grads[k])
                params[k] = params[k] - clr * (ms[k] / bc1) / (np.sqrt(vs[k] / bc2) + 1e-8)
            w1, b1, w2, b2, w3, b3 = params
    z1 = np.tanh(xn @ w1 + b1)
    z2 = np.tanh(z1 @ w2 + b2)
    p = 1.0 / (1.0 + np.exp(-np.clip(z2 @ w3 + b3, -14.0, 14.0)))
    acc = float(((p >= 0.5) == (y > 0.5)).mean())
    bal = float(0.5 * (((p >= 0.5) & (y > 0.5)).sum() / pos + ((p < 0.5) & (y <= 0.5)).sum() / neg))
    return {
        "mean": [round(float(v), 4) for v in mean],
        "std": [round(float(v), 4) for v in std],
        "w1": [[round(float(c), 4) for c in row] for row in w1],
        "b1": [round(float(v), 4) for v in b1],
        "w2": [[round(float(c), 4) for c in row] for row in w2],
        "b2": [round(float(v), 4) for v in b2],
        "w3": [round(float(v), 4) for v in w3],
        "b3": round(float(b3), 4),
        "thresh": 0.45,
        "acc": round(acc, 4),
        "bal_acc": round(bal, 4),
    }


def main():
    songs = load_dataset()
    print(f"Loaded {len(songs)} synced songs ({sum(len(s['y']) for s in songs)} lines)", flush=True)
    if len(songs) < 10:
        return

    prior_w = np.asarray(timing.PRIOR, dtype=np.float32)
    prior_errs, mlp_cv_errs = [], []
    for fold in range(5):
        tr = [s for i, s in enumerate(songs) if i % 5 != fold]
        va = [s for i, s in enumerate(songs) if i % 5 == fold]
        m = train_text_mlp(np.concatenate([s["x"] for s in tr]), np.concatenate([s["y"] for s in tr]))
        for s in va:
            prior_errs.append(np.abs(np.maximum(0.2, s["xp"] @ prior_w) - s["y"]))
            mlp_cv_errs.append(np.abs(predict_text_mlp(m, s["x"]) - s["y"]))
    prior_mae = float(np.concatenate(prior_errs).mean())
    cv_mae = float(np.concatenate(mlp_cv_errs).mean())
    print(f"5-fold CV rel duration MAE (14->24->1): PRIOR={prior_mae:.4f} -> MLP={cv_mae:.4f} ({(cv_mae - prior_mae) / prior_mae * 100:+.1f}%)", flush=True)

    final_text = train_text_mlp(np.concatenate([s["x"] for s in songs]), np.concatenate([s["y"] for s in songs]))

    # Build 39-band vocal training frames in a streaming pass (low RAM: keep every 2nd labeled frame only)
    paired_all = [s for s in songs if s["audio_path"]]
    man_path = Path(CACHE_DIR) / "train_synced_manifest.json"
    man_keys = {x["key"] for x in json.loads(man_path.read_text(encoding="utf-8"))} if man_path.exists() else set()
    in_man = [s for s in paired_all if s["key"] in man_keys]
    others = [s for s in paired_all if s["key"] not in man_keys]
    picked = (in_man[:120] + others[::max(1, len(others) // 40)][:40])[:150]

    stub_vm = {
        "mean": [0.0] * 39, "std": [1.0] * 39,
        "w1": [[0.0] * 4 for _ in range(39)], "b1": [0.0] * 4,
        "w2": [[0.0] * 2 for _ in range(4)], "b2": [0.0] * 2,
        "w3": [0.0] * 2, "b3": 0.0,
    }
    xs, ys = [], []
    usable_songs = []
    for idx, song in enumerate(picked, 1):
        raw = decode_audio_pcm(song["audio_path"])
        if not raw:
            continue
        env = align.analyze_pcm(raw, vocal_model=stub_vm)
        del raw
        if env is None:
            continue
        labels = song_vocal_labels(song["lines"], env["feats"].shape[0], env["fps"])
        if labels is None:
            continue
        mask = labels >= 0.0
        if np.any(mask):
            xs.append(env["feats"][mask][::2])
            ys.append(labels[mask][::2])
            usable_songs.append(song)
        if idx % 30 == 0:
            gc.collect()
            print(f"Extracted vocal features {idx}/{len(picked)} -> {len(usable_songs)} usable", flush=True)

    x_v = np.concatenate(xs, axis=0)
    y_v = np.concatenate(ys, axis=0)
    del xs, ys
    gc.collect()
    vocal_mod = train_vocal_mlp(x_v, y_v)
    print(f"Trained 39->32->16->1 vocal MLP on {len(y_v)} subsampled frames from {len(usable_songs)} songs | train acc={vocal_mod['acc']*100:.1f}% bal={vocal_mod['bal_acc']*100:.1f}%", flush=True)
    del x_v, y_v
    gc.collect()

    # Evaluate final end-to-end alignment + learn end_shift & entry_offset on 60 evenly sampled paired songs
    eval_songs = usable_songs[::max(1, len(usable_songs) // 60)][:60]
    end_diffs, offsets, base_errs, align_errs = [], [], [], []
    envs_and_meta = []
    for song in eval_songs:
        raw = decode_audio_pcm(song["audio_path"])
        if not raw:
            continue
        env = align.analyze_pcm(raw, vocal_model=vocal_mod)
        del raw
        if env is None:
            continue
        words = [x["text"] for x in song["lines"] if timing.is_lyric_line(x["text"])]
        gold = [float(x["t"]) for x in song["lines"] if timing.is_lyric_line(x["text"])]
        if len(words) < 6:
            continue
        ms = max(1.0, float(np.mean([timing.features(w, False)[1] for w in words])))
        seen = set()
        rows = []
        for k, w in enumerate(words):
            nm = " ".join(w.casefold().split())
            rows.append(timing.mlp_features_14(w, False, k / max(1, len(words) - 1), nm in seen, song["script"], ms))
            seen.add(nm)
        mw = predict_text_mlp(final_text, np.asarray(rows, np.float32)).tolist()
        pw = [max(0.2, sum(a * b for a, b in zip(timing.PRIOR, timing.features(w, False)))) for w in words]
        naive = align.align_lines(words, pw, env["duration"], None, 0.07, 0.05)
        base_errs.extend(abs(a["t"] - g) for a, g in zip(naive, gold))
        end_diffs.append(env["last_vocal"] - gold[-1])
        fps, ent = env["fps"], env["entry"]
        for t0 in gold:
            lo = max(0, int((t0 - 0.5) * fps))
            hi = min(len(ent) - 1, int((t0 + 0.5) * fps))
            if hi > lo:
                pk = lo + int(np.argmax(ent[lo:hi + 1]))
                if float(ent[pk]) >= 0.45:
                    offsets.append(t0 - pk / fps)
        envs_and_meta.append((env, words, gold, mw))

    end_shift = round(max(0.0, min(6.0, float(median(end_diffs)))), 3) if end_diffs else 3.8
    entry_offset = round(max(-0.25, min(0.35, float(median(offsets)))), 4) if offsets else -0.06
    align_params = {
        "vocal_thresh": 0.39,
        "w_entry": 1.35,
        "w_beat": 0.15,
        "w_dur": 1.80,
        "w_gap": 0.35,
        "entry_offset": entry_offset,
        "end_shift": end_shift,
        "search_s": 2.6,
        "bound_blend": 0.78,
    }
    for env, words, gold, mw in envs_and_meta:
        al = align.align_lines(words, mw, env["duration"], env, 0.07, 0.05, align_params)
        align_errs.extend(abs(a["t"] - g) for a, g in zip(al, gold))
    arr = np.asarray(align_errs, dtype=np.float32)
    base_sec = float(np.mean(base_errs)) if base_errs else 0.0
    align_sec = float(arr.mean()) if arr.size else 0.0
    print(f"Final Timestamp Eval ({len(envs_and_meta)} paired songs): PRIOR={base_sec:.2f}s -> v2 MLP+39-band Vocal MLP+DP={align_sec:.2f}s | median={np.median(arr):.2f}s", flush=True)
    print(f"Within ±1s={100*(arr<=1).mean():.1f}%  ±2s={100*(arr<=2).mean():.1f}%  ±3s={100*(arr<=3).mean():.1f}%  ±5s={100*(arr<=5).mean():.1f}%", flush=True)
    print(f"Align params: {align_params}", flush=True)

    out = {
        **final_text,
        "train_songs": len(songs),
        "train_lines": int(sum(len(s["y"]) for s in songs)),
        "vocal_train_songs": len(usable_songs),
        "prior_cv_mae": round(prior_mae, 4),
        "cv_mae": round(cv_mae, 4),
        "align_mae_sec": round(align_sec, 3),
        "vocal": vocal_mod,
        "align": align_params,
    }
    Path(timing.MLP_PATH).write_text(json.dumps(out), encoding="utf-8")
    print(f"Saved {timing.MLP_PATH} ({os.path.getsize(timing.MLP_PATH)} bytes)", flush=True)


if __name__ == "__main__":
    main()

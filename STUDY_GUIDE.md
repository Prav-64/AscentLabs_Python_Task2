# Pulse Player — Code Guide

A plain-English map of how Pulse Player works so you can explain any part of it cleanly.

## 1. Architecture at a Glance

```
main.py (Desktop GUI)              cli.py (Terminal menu & flags)
        │                                    │
        ▼                                    ▼
  pulse/bridge.py (Core / TrackModel)   pulse/tui.py
        │                                    │
        └──────────────┬─────────────────────┘
                       ▼
                pulse/engine.py (Engine)
                  ├── pulse/playback.py  (play, seek, preload, stream handoff)
                  ├── pulse/streaming.py (yt-dlp resolve, feed buffers)
                  ├── pulse/online.py    (search, related, artist radio)
                  ├── pulse/lyrics.py    (local, YouTube, LRCLIB, Captions, OVH)
                  ├── pulse/lyrics_ctrl.py (caching, follow, smart AI sync)
                  ├── pulse/asr_align.py (optional faster-whisper DP aligner)
                  ├── pulse/timing.py    (fallback MLP + online ridge timing)
                  ├── pulse/library.py   (Track dataclass, JSON store, sort/shuffle)
                  ├── pulse/cache.py     (RAM/disk LRU for audio, covers, lyrics)
                  ├── pulse/covers.py    (cover rounding & backdrop blur cache)
                  ├── pulse/audio.py     (ffmpeg decode, EQ, pitch-safe speed)
                  ├── pulse/output.py    (sounddevice audio output)
                  └── pulse/sync.py      (live GUI <-> terminal state sync)
```

QML UI files live in `pulse/ui/qml/`:
- `Main.qml`: window layout, panel docking, global animation clock (`tick` signal).
- `PlayerPane.qml`: cover transitions, visualizer shadow, playback row (with `layoutBtn`).
- `Viz.qml` & `Aura.qml`: reactive visualizer and cover/glow/ambient aura.
- `Backdrop.qml` + `pulse/ui/backdrop.frag(.qsb)`: GPU backdrop + aura shader (`pulse/swfx.py` does the CPU fallback when `No Acceleration` is picked).
- `LyricsView.qml` & `List.qml`: lyrics list, non-fighting auto-scroll, source chip, Follow / AI sync / Live chips.
- `SettingsDialog.qml` + `*Page.qml`: search + 7 settings tabs.

## 2. How Each Core Playlist Feature Works

| Feature | Where it lives | How it works |
| --- | --- | --- |
| Add song | `Engine.commit_track` (`pulse/engine.py`) | Checks duplicates with `find_same` (matches `video_id`, else casefolded `title + artist`), appends to `self.playlist` (and `_unshuffled` if shuffled), calls `save_playlist()`, starts cover fetch. |
| Remove song | `Engine.remove_song` (`pulse/engine.py`) | Finds exact casefolded title with `find_track`. Returns `False` if missing (nothing modified). Stops playback if it was the playing track, adjusts `current_index`, pops the track, removes it from `_unshuffled` too, saves, returns `True`. |
| Shuffle / Unshuffle | `Engine.reorder("shuffle")` (`pulse/engine.py`) | Saves a copy of `self.playlist` in `self._unshuffled`, shuffles `self.playlist` in place with `random.shuffle`, keeps `save_playlist()` writing `_unshuffled` so the saved file order never changes. Clicking again restores `_unshuffled`. |
| Sort | `Engine.reorder("sort", order)` + `sort_tracks` (`pulse/library.py`) | Clears shuffle state, sorts in place by casefolded title (`az`/`za`) or duration (`short`/`long`), keeps the currently playing song selected, saves to JSON. |
| Longest / shortest title | `find_extreme` + `longest_title` (`pulse/library.py`) | Single `O(n)` scan comparing `len(track.title)` (or `track.duration > 0` for longest/shortest song). Returns `-1` when empty. |
| Save & reload | `_Store` (`pulse/library.py`) | In-memory dict serialized asynchronously on a 1-thread `ThreadPoolExecutor` via atomic temp-file replace. `flush_lists()` runs on shutdown so nothing is lost on exit. Tracks disk `mtime`/`size` to pick up outside edits. |

## 3. Tricky Parts Worth Being Ready to Explain

1. **Why cache entries never collide on same-title songs (`pulse/cache.py`):**
   Keys normalize the title (stripping noise tags like `(Official Video)`) and keep the **full sorted tuple of credited artists** plus `video_id` conflict checks. That stops a solo instrumental and a collab with the same name from sharing cached audio or lyrics.
2. **Why `TrackModel` stays fast (`pulse/bridge.py`):**
   It subclasses `QAbstractListModel` and diffs row-by-row, emitting `dataChanged` only for rows that changed instead of tearing down and rebuilding the whole QML list.
3. **Why visualizer/aura cost stays low (`pulse/ui/qml/Main.qml`, `Backdrop.qml`, `backdrop.frag`):**
   One shared clock (`tick`) drives both visuals. On pause, `Viz` decays quickly to `0` and disables its tick listener completely. Background blur is rendered at low resolution (`96x60` / `160x100`) and composited in one shader pass with dither.
4. **How lyrics auto-selection works (`pulse/lyrics.py`, `pulse/lyrics_ctrl.py`):**
   `Auto` races YouTube Music and LRCLIB first (with a short grace window after synced lyrics arrive), trusts an explicit LRCLIB instrumental flag over fuzzy plain-text fallbacks, and falls back to Captions / `lyrics.ovh` only when needed. Failed network requests return `_failed` so they aren't cached as missing, while genuine 404s are cached as empty for 2 hours. Manual source misses never overwrite your saved `lyric_src` preference.
5. **How AI lyric sync works (`pulse/asr_align.py`):**
   Optional `faster-whisper` runs in a background thread, produces word timestamps in 99 languages (using two passes on bilingual code-switched songs), maps both lyrics and transcript words onto a phonetic skeleton (`Latin`, `Indic`, `Arabic`), aligns them monotonically with Needleman-Wunsch DP, and caches the result under `.cache/*.asr.json`. It is per-song (non-persistent), auto-enables when follow is on and a track has untimed lyrics, and skips flashing MLP guesses when Whisper is available.
6. **How audio stays pitch-safe during speed changes (`pulse/audio.py`):**
   Decodes to 48 kHz stereo `int16` PCM via FFmpeg, applies EQ/limiter + Rubber Band (`librubberband` / FFmpeg `atempo` fallback) so tempo changes from `0.5x` to `2.0x` do not shift pitch.

## 4. Likely Reviewer Questions

- **Why keep `self._unshuffled` instead of writing the shuffled list?** So shuffling only affects the current playback session and doesn't permanently destroy your playlist order on disk.
- **How do you prevent race conditions when switching songs fast?** `Engine._play_seq` and `LyricsController.req` are incrementing request counters; when an older background thread finishes, it checks if its counter still matches the active one and drops stale results.
- **Why use `unittest` with temp directories?** Tests patch `DATA_DIR`/`LISTS_PATH`/`CACHE_DIR` (or `LYRICS_DIR`) into `tempfile.TemporaryDirectory()` so running `python -m unittest discover -s tests -v` never touches your real playlists or cache.
- **What would you do differently next time?** Start with a much smaller single-purpose module and write unit tests first before adding extra features like GUI shaders, streaming, or ML alignment.

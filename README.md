<div align="center">

# Pulse Player

A music player for your desktop and terminal.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Platforms](https://img.shields.io/badge/Platforms-Windows%20%7C%20Linux%20%7C%20macOS-555555)
![License](https://img.shields.io/badge/License-GPL--3.0-blue)

<img src="screenshots/demo.gif" alt="Pulse Player preview" width="640">

[Install](#install) · [Features](#features) · [Terminal](#terminal-mode) · [Shortcuts](#keyboard-shortcuts) · [Troubleshooting](#troubleshooting)

</div>

## Features

- Plays YouTube Music, SoundCloud, direct links, playlist links and local files.
- Playlists you can import and export (JSON, M3U8, TXT or audio files), favourites and artist radio.
- Search your queue and online from one box, and browse related songs.
- Synced lyrics with search inside lyrics. Paste your own, or hit Sync to line them up with the audio on CPU.
- Pitch-preserving speed from 0.5x to 2.0x, a 5 to 10 band equalizer with 8 presets, and an 80% volume cap.
- Listening stats: time, plays, streak, top songs, and top artists.
- Six theme modes (Dynamic, Expressive, AMOLED, Midnight, Soft, Mono), a visualizer, aura lighting, and a CPU-only graphics option.
- Full window, compact window and mini player.
- The desktop app and terminal player stay in sync when both are open.

## Screenshots

| Lyrics | Visualizer | Dashboard |
|:---:|:---:|:---:|
| <img src="screenshots/lyrics.png" alt="Synced lyrics" width="260"> | <img src="screenshots/visualizer.png" alt="Visualizer" width="260"> | <img src="screenshots/dashboard.png" alt="Dashboard" width="260"> |

<details>
<summary><b>More screenshots</b></summary>

<br>

**Player:**
[main window](screenshots/player.png) ·
[search](screenshots/search.png) ·
[related songs](screenshots/related.png) ·
[playlists](screenshots/playlists.png) ·
[compact](screenshots/compact.png) ·
[mini player](screenshots/mini.png)

**Aura:**
[with visualizer](screenshots/aura.png) ·
[cover](screenshots/aura-cover.png) ·
[glow](screenshots/aura-glow.png) ·
[ambient](screenshots/aura-ambient.png)

**Lyrics:**
[Spanish](screenshots/lyrics-intl.png) ·
[Hindi, untimed](screenshots/lyrics-mortals.png) ·
[Hindi, synced](screenshots/lyrics-mortals-timed.png)

**Settings:**
[appearance](screenshots/settings-theme.png) ·
[layout](screenshots/settings-layout.png) ·
[effects](screenshots/settings-visualizer.png) ·
[audio](screenshots/equalizer.png) ·
[cache](screenshots/settings.png) ·
[account](screenshots/settings-account.png)

</details>

## Install

You need Python 3.10 or newer.

1. Get the code:

   ```bash
   git clone https://github.com/Prav-64/AscentLabs_Python_Task2.git
   cd AscentLabs_Python_Task2
   ```

2. Create a virtual environment and install the packages:

   ```powershell
   # Windows (PowerShell)
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

   ```bash
   # macOS / Linux
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. Start it:

   ```bash
   python main.py          # desktop app
   python cli.py           # terminal player
   python cli.py --menu    # numbered menu
   ```

Extras:

- Linux may need PortAudio, xcb-cursor, and venv first: `sudo apt install libportaudio2 libxcb-cursor0 libpulse0 python3-venv`.
- Install [Deno](https://deno.com) or Node.js if some YouTube links fail to load.
- For exact audio-to-lyrics sync (works on CPU, no GPU needed): `pip install faster-whisper`. It picks `tiny` on lighter CPUs (4 cores or fewer) and `base` on faster ones — set `PULSE_ASR_MODEL=tiny` to force the smallest model. On NVIDIA GPUs you can optionally add `nvidia-cublas-cu12 nvidia-cudnn-cu12`.

## Tests

```bash
python -m compileall -q main.py cli.py pulse tests
python -m unittest discover -s tests -v
```

## Terminal Mode

```bash
python cli.py --lists                    # list saved playlists
python cli.py --list Showcase --show     # show songs in a playlist
python cli.py --add "Fearless Lost Sky"  # add a song or link
python cli.py --remove "Fearless"        # remove a song
python cli.py --shuffle                  # shuffle the queue
python cli.py --sort                     # sort A-Z
python cli.py --longest                  # find the longest song title
python cli.py --search "lost sky"        # search your queue and online
python cli.py --stats                    # queue stats
```

Add `--json` for machine-readable output or `--no-color` to turn off colours.

Sample run on a playlist of royalty-free tracks:

```text
$ python cli.py --list Showcase --show
Showcase  ·  5 tracks
      1. Fearless — Lost Sky  (3:15)
      2. On & On — Cartoon, Jéja, Daniel Levi  (3:28)
      3. Monody (Radio Edit) (feat. Laura Brehm) — TheFatRat  (4:13)
      4. Light It Up — Robin Hustin, Tobimorrow, Jex  (3:06)
      5. Fly Away (feat. Anjulie) — TheFatRat  (3:15)

$ python cli.py --list Showcase --longest
Monody (Radio Edit) (feat. Laura Brehm) — TheFatRat (39 chars, #3)

$ python cli.py --list Showcase --sort
Sorted 5 tracks (A-Z).

$ python cli.py --list Showcase --remove "Light It Up"
Removed: Light It Up

$ python cli.py --list Showcase --remove "Not A Real Song"
Song not found: Not A Real Song
```

## Lyrics

In **Auto** mode Pulse checks YouTube Music, LRCLIB, YouTube captions and lyrics.ovh, then picks the best match.

- **Follow** highlights and scrolls with the song. Turning it off also turns off auto-scroll and lyric sync.
- **Sync** lines untimed lyrics up with the audio directly on your CPU (runs when **Follow** is on).
- **More (⋮) > Paste lyrics** saves lyrics from your clipboard. Pasted lyrics load first from then on.

## Keyboard Shortcuts

You can change these in **Settings > Shortcuts**. They apply to the desktop app and the terminal.

| Key | Action | Key | Action |
|---|---|---|---|
| `Space` | Play / pause | `S` | Shuffle / unshuffle |
| `N` / `P` | Next / previous song | `R` | Repeat |
| `←` / `→` | Back / forward 5 s | `F` | Favourite |
| `=` / `-` | Volume up / down | `M` | Mute |
| `<` / `>` / `\` | Slower / faster / 1.0x | `/` | Search |
| `L` / `E` | Lyrics / Related | `Q` | Playlists |
| `V` | Visualizer (hold: style) | `A` | Aura (hold: mode) |
| `T` | Next theme | `H` | Dashboard |
| `O` | Settings | `W` | Mini / normal window |
| `F11` | Full screen | `?` | Shortcut help |
| `0` to `9` | Jump to 0% to 90% | `Esc` | Close popup / back |

## Troubleshooting

| Problem | What to do |
|---|---|
| Keys type into search instead of controlling playback | Press `Esc` or click outside the search box |
| High CPU/GPU use on a large screen | **Settings > Effects & Graphics > Effects quality**: pick Medium or Low |
| Missing lyrics | **More (⋮) > Re-fetch current source**, or paste your own |
| A song won't play | Run `pip install -U yt-dlp ytmusicapi` and check Deno or Node.js is installed |
| Blank or slow window | **Settings > Effects & Graphics > Graphics**: pick No acceleration (CPU) |

## Privacy and Credits

- No analytics and no account needed. Playlists, stats and pasted lyrics stay in `data/`. Settings and cached audio stay in `.cache/`.
- Built with [Qt for Python](https://doc.qt.io/qtforpython-6/), [yt-dlp](https://github.com/yt-dlp/yt-dlp), [ytmusicapi](https://github.com/sigma67/ytmusicapi), [LRCLIB](https://lrclib.net), [lyrics.ovh](https://lyrics.ovh), [Rubber Band](https://breakfastquay.com/rubberband/) (`pylibrb`), [FFmpeg](https://ffmpeg.org) (`imageio-ffmpeg`), Pillow, NumPy, sounddevice and keyring.
- Personal project, not affiliated with YouTube, Google, SoundCloud, Apple, LRCLIB or lyrics.ovh. No audio files are included — covers and lyrics belong to their owners.
- [GPL-3.0](LICENSE). Built by Prav64 because I wanted a lightweight player that does what I actually use.

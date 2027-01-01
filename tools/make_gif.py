"""Smooth 50 fps GIF encoder (GIF89a uses 10 ms units; browsers clamp 10 ms frames to 100 ms / 10 fps)."""
import json
import os
import subprocess
import sys
import tempfile
import time

from PIL import Image

FPS = 50
TICK_MS = 20
FADE_STEPS = 7
FADE_MS = TICK_MS
WIDTH = 640
STILL_MS = 200
MAX_COLORS = 192
LOW_PRIO = 0x00004000 if os.name == "nt" else 0


def make_gif(shots, path, ffmpeg="ffmpeg", fps=FPS, width=WIDTH):
    """Encode (PIL.Image, hold_ms) pairs into a crisp looping GIF with live progress logs."""
    t0 = time.perf_counter()
    out_w = min(width, shots[0][0].width)
    out_h = max(2, (out_w * shots[0][0].height // shots[0][0].width) & ~1)
    size = (out_w, out_h)
    images = [
        (img.convert("RGB").resize(size, Image.LANCZOS) if img.size != size else img.convert("RGB"),
         max(TICK_MS, round(hold / TICK_MS) * TICK_MS))
        for img, hold in shots
    ]
    with tempfile.TemporaryDirectory() as folder:
        lines = []

        def add(image, hold_ms):
            name = f"{len(lines):05}.png"
            image.save(os.path.join(folder, name), compress_level=1)
            lines.append(f"file {name}\nduration {hold_ms / 1000:.4f}\n")

        total = len(images)
        for pos, (image, hold) in enumerate(images):
            add(image, hold)
            after, next_hold = images[(pos + 1) % total]
            if hold >= STILL_MS or next_hold >= STILL_MS:
                for step in range(1, FADE_STEPS):
                    add(Image.blend(image, after, step / FADE_STEPS), FADE_MS)
            if (pos + 1) % 200 == 0 or pos + 1 == total:
                print(f"[GIF] staged {pos + 1}/{total} scenes ({len(lines)} frames)", flush=True)
        lines.append(f"file {len(lines) - 1:05}.png\n")

        listing = os.path.join(folder, "frames.txt")
        with open(listing, "w", encoding="utf-8") as out:
            out.writelines(lines)

        palette = os.path.join(folder, "palette.png")
        read = [ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", listing]
        print("[GIF] building palette...", flush=True)
        subprocess.run(
            read + ["-vf", f"fps={fps},palettegen=max_colors={MAX_COLORS}:stats_mode=diff:reserve_transparent=0", "-update", "1", "-frames:v", "1", palette],
            check=True,
            creationflags=LOW_PRIO,
        )
        print("[GIF] encoding demo.gif...", flush=True)
        subprocess.run(
            read + [
                "-i", palette,
                "-lavfi", f"fps={fps}[x];[x][1:v]paletteuse=dither=sierra2_4a:diff_mode=rectangle",
                "-loop", "0",
                path,
            ],
            check=True,
            creationflags=LOW_PRIO,
        )
    mb = os.path.getsize(path) / (1024 * 1024)
    print(f"[GIF] saved {path} ({mb:.1f} MB, {fps} fps, {time.perf_counter() - t0:.1f}s)", flush=True)


if __name__ == "__main__":
    import imageio_ffmpeg
    tools = os.path.dirname(os.path.abspath(__file__))
    frames_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(tools, "frames")
    out_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(tools), "screenshots", "demo.gif")
    with open(os.path.join(frames_dir, "index.json"), encoding="utf-8") as f:
        index = json.load(f)
    loaded = [(Image.open(os.path.join(frames_dir, name)).convert("RGB"), hold) for name, hold, _ in index]
    make_gif(loaded, out_path, imageio_ffmpeg.get_ffmpeg_exe())

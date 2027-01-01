"""Makes a crisp 1080p 60 fps showcase video from the last capture or screenshots: python tools/video.py"""
import json
import os
import subprocess

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFilter, ImageFont

TOOLS = os.path.dirname(os.path.abspath(__file__))
FRAMES = os.path.join(TOOLS, "frames")
SHOTS = os.path.join(os.path.dirname(TOOLS), "screenshots")
OUTPUT = os.path.join(TOOLS, "pulse-player-showcase.mp4")
SIZE = (1920, 1080)
FPS = 60
FADE_STEPS = 24
LOW_PRIO = 0x00004000 if os.name == "nt" else 0
CAPTIONS = {
    "dashboard": "Dashboard",
    "player": "Pulse Player — written in Python & Qt Quick",
    "lyrics": "Synced lyrics with live highlighting",
    "lyrics-hindi": "Hindi lyrics & script-aware timing",
    "lyrics-mortals": "Hindi & English lyrics — Follow on, AI sync off (Pasted)",
    "lyrics-mortals-timed": "Hindi & English lyrics — AI sync on (Pasted)",
    "lyrics-intl": "Spanish synced lyrics — Más Y Más (NCS)",
    "lyrics-punjabi": "Punjabi lyrics & script-aware timing",
    "search": "Ranked local & online search",
    "related": "Smart related tracks & Queue 5",
    "add": "Add any song or music link",
    "shuffle": "Non-destructive shuffle / unshuffle",
    "sort": "Sort A–Z or by duration",
    "longest": "Find the longest title",
    "shortest": "Find the shortest title",
    "longest-song": "Find the longest song",
    "shortest-song": "Find the shortest song",
    "remove": "Remove a song",
    "not-found": "Handles missing songs cleanly",
    "playlists": "Multiple playlists",
    "visualizer": "Visualizer: Bars + Overlap",
    "visualizer-motion": "Visualizer: Bars + Overlap",
    "visualizer-dots": "Visualizer: Dots",
    "visualizer-mirror": "Visualizer: Mirror",
    "visualizer-ribbon": "Visualizer: Ribbon",
    "visualizer-ribbon-motion": "Visualizer: Ribbon",
    "aura-cover": "Aura: Cover mode",
    "aura-cover-motion": "Aura: Cover mode",
    "aura-glow": "Aura: Glow mode",
    "aura-glow-motion": "Aura: Glow mode",
    "aura-ambient": "Aura: Ambient mode",
    "aura-ambient-motion": "Aura: Ambient mode",
    "aura": "Visualizer + Aura combined",
    "hero-combined-motion": "Visualizer + Aura combined",
    "theme-dynamic": "Dynamic theme from cover art",
    "theme-expressive": "Expressive theme",
    "theme-amoled": "AMOLED true-black theme",
    "theme-mono": "Mono greyscale theme",
    "settings-theme": "Appearance settings",
    "settings-layout": "Layout, controls & motion",
    "settings-visualizer": "Effects, quality & graphics",
    "equalizer": "10-band EQ, presets & lyrics settings",
    "settings": "Cache & toggleable stats for nerds",
    "settings-account": "Account, listening stats & reset",
    "shortcuts": "Keyboard shortcuts",
    "settings-shortcuts": "Editable shortcuts",
    "compact": "Narrow window layout",
    "mini": "Mini player",
    "mini-settings": "Mini settings page switcher",
}


def load_scenes():
    """Uses the frames from the last capture, or else the screenshots already in the project."""
    index = os.path.join(FRAMES, "index.json")
    if os.path.isfile(index):
        with open(index, encoding="utf-8") as source:
            return [(os.path.join(FRAMES, file), hold, name) for file, hold, name in json.load(source)]
    found = [(os.path.join(SHOTS, name + ".png"), 2200, name) for name in CAPTIONS]
    return [scene for scene in found if os.path.isfile(scene[0])]


def compose(path, caption, font):
    shot = Image.open(path).convert("RGBA")
    back = shot.convert("RGB").resize((192, 108), Image.BILINEAR).filter(ImageFilter.GaussianBlur(10)).resize(SIZE, Image.BILINEAR)
    back = Image.blend(back, Image.new("RGB", SIZE, (10, 10, 14)), 0.62)
    scale = min(900 / shot.height, 1620 / shot.width)
    shot = shot.resize((round(shot.width * scale), round(shot.height * scale)), Image.LANCZOS)
    back.paste(shot, ((SIZE[0] - shot.width) // 2, 46), shot)
    if caption:
        ImageDraw.Draw(back).text((SIZE[0] // 2, 1012), caption, font=font, fill="white", anchor="mm")
    return back


def load_font():
    for name in ("seguisb.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, 48)
        except OSError:
            pass
    return ImageFont.load_default(48)


def main():
    scenes = load_scenes()
    if not scenes:
        raise SystemExit("Run python tools/capture.py first.")
    command = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{SIZE[0]}x{SIZE[1]}", "-r", str(FPS), "-i", "-",
        "-c:v", "libx264", "-preset", "medium", "-crf", "17",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", OUTPUT,
    ]
    font, caption, previous, held = load_font(), "", None, 0.0
    total = len(scenes)
    with subprocess.Popen(command, stdin=subprocess.PIPE, creationflags=LOW_PRIO) as encoder:
        for idx, (path, hold, name) in enumerate(scenes, 1):
            caption = CAPTIONS.get(name, caption)
            image = compose(path, caption, font)
            if previous and name:
                for step in range(1, FADE_STEPS):
                    encoder.stdin.write(Image.blend(previous, image, step / FADE_STEPS).tobytes())
            # carry leftover fractional frame time forward so motion clips stay locked to 60 fps
            held += hold * FPS / 1000
            data = image.tobytes()
            count = int(held)
            for k in range(count):
                moving = previous and not name
                encoder.stdin.write(Image.blend(previous, image, (k + 1) / count).tobytes() if moving else data)
            held -= count
            previous = image
            if idx % 100 == 0 or idx == total or name:
                print(f"[VIDEO] {idx}/{total} {name or 'motion'}", flush=True)
    if encoder.returncode:
        raise SystemExit("FFmpeg could not write the video.")
    mb = os.path.getsize(OUTPUT) / (1024 * 1024)
    print(f"[VIDEO] saved {OUTPUT} ({mb:.1f} MB, {FPS} fps)", flush=True)


if __name__ == "__main__":
    main()

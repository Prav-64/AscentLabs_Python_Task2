import os
import re
import subprocess
import sys
from functools import lru_cache

APP_NAME = "Pulse Player"
VERSION = "1.0"
APP_UA = "PulsePlayer/1.0"
DEFAULT_FONT = "Segoe UI" if os.name == "nt" else ("Helvetica Neue" if sys.platform == "darwin" else "Sans Serif")
MONO_FONT = "Consolas" if os.name == "nt" else ("Menlo" if sys.platform == "darwin" else "Monospace")
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(APP_DIR, "data")
PLAYLIST_PATH = os.path.join(DATA_DIR, "playlist.json")
LISTS_PATH = os.path.join(DATA_DIR, "playlists.json")
LYRICS_DIR = os.path.join(DATA_DIR, "lyrics")
CACHE_DIR = os.path.join(APP_DIR, ".cache")
YTDLP_CACHE = os.path.join(CACHE_DIR, "ytdlp")
COOKIES_PATH = os.path.join(DATA_DIR, "cookies.txt")
COOKIES_BROWSER = os.environ.get("PULSE_COOKIES_BROWSER", "").strip().lower()
AGE_ERROR = "confirm your age"
PREFS_PATH = os.path.join(CACHE_DIR, "prefs.json")
EXPLICIT_CACHE_PATH = os.path.join(CACHE_DIR, "explicit.json")
@lru_cache(maxsize=1)
def ffmpeg_exe() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()
SPEEDS = tuple(round(0.5 + 0.05 * i, 2) for i in range(31))
THEMES = ("Dynamic", "Expressive", "AMOLED", "Mono")
VIZ_STYLES = ("Bars", "Dots", "Mirror", "Ribbon")
AURA_MODES = ("Cover", "Glow", "Ambient")
LYRIC_SOURCES = (
    ("Auto", "Auto", "Auto (best match)", "Auto"),
    ("YouTube", "YT", "YouTube Music", "YouTube"),
    ("LRCLIB", "LRCLIB", "LRCLIB", "LRCLIB"),
    ("Captions", "Captions", "YouTube Captions", "Captions"),
    ("OVH", "OVH", "lyrics.ovh", "lyrics.ovh"),
)
LYRIC_SOURCE_KEYS = tuple(k for k, _, _, _ in LYRIC_SOURCES)
FONTS = (
    "Segoe UI", "Segoe UI Variable Text", "SF Pro Text", "Helvetica Neue", "Avenir Next",
    "Inter", "Roboto", "Noto Sans", "Open Sans", "Source Sans 3", "Ubuntu", "Cantarell",
    "Liberation Sans", "DejaVu Sans", "Arial", "Bahnschrift", "Calibri", "Cambria", "Candara",
    "Cascadia Code", "Comic Sans MS", "Consolas", "Menlo", "Constantia", "Corbel",
    "Franklin Gothic Medium", "Gabriola", "Georgia", "Ink Free", "Lucida Sans Unicode",
    "Nirmala UI", "Palatino Linotype", "Sitka Text", "Tahoma", "Times New Roman", "Trebuchet MS", "Verdana",
)
FONT_SCALES = (("S", 0.92), ("M", 1.04), ("L", 1.15), ("XL", 1.26))
DEFAULTS = ["Canon in D", "Clair de Lune", "Gymnopedie No. 1", "Moonlight Sonata"]


def prepare_data_dir():
    # Older versions kept these beside the code, so move them across once.
    os.makedirs(DATA_DIR, exist_ok=True)
    for name in ("playlist.json", "playlists.json", "cookies.txt", "cookies.dpapi", "cookies.keyring"):
        old, new = os.path.join(APP_DIR, name), os.path.join(DATA_DIR, name)
        if os.path.isfile(old) and not os.path.exists(new):
            os.replace(old, new)


prepare_data_dir()
NO_WIN = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
GENERIC_ARTISTS = ("Unknown Artist", "YouTube Music")
PAREN_RE = re.compile(r"\s*[\(\[].*?[\)\]]")
MEDIA_VKS = (0xB3, 0xB0, 0xB1, 0xB2)
CHUNK = 1 << 20
AUDIO_FORMAT = "bestaudio[acodec=opus][protocol^=http]/bestaudio[protocol^=http]/bestaudio*/best"
CACHE_LEVELS = ("Data Saver", "Aggressive", "Custom")
CACHE_OPTIONS = {
    "cache_ahead": (1, 2, 3, 5, 10),
    "cache_ram_mb": (128, 256, 512, 1024, 2048),
    "cache_disk_mb": (512, 1024, 2048, 4096, 0),
}
CACHE_RANGES = {
    "cache_ahead": (1, 50),
    "cache_ram_mb": (64, 16384),
    "cache_disk_mb": (0, 1048576),
}
NO_ACCELERATION = "No Acceleration"
OLD_NO_ACCELERATION = "No GPU"
RATE = 48000
PCM_RATE = RATE * 4
GRACE = 0.45
CLIENTS = (None, ["tv", "android_vr", "ios"], ["mweb", "web_embedded", "android"])

EQ_PRESETS: dict[str, list[float]] = {
    "Flat": [0, 0, 0, 0, 0],
    "Bass Boost": [5.5, 3.5, 0, -0.5, 0],
    "Deep Bass": [7.0, 4.5, -0.5, -1.0, 0],
    "Warm": [3.5, 2.0, 0.5, -0.5, -1.5],
    "Vocal": [-1.5, 0.5, 4.0, 3.0, 0.5],
    "Pop": [2.0, 1.0, 0, 2.5, 3.0],
    "Electronic": [5.0, 2.5, -1.0, 2.0, 4.0],
    "Rock": [4.0, 1.5, -1.0, 2.5, 3.5],
    "Acoustic": [2.5, 1.0, 1.5, 2.0, 2.5],
    "V-Shape": [4.5, 2.0, -2.0, 2.0, 4.5],
    "Treble": [-0.5, 0, 1.0, 3.5, 5.0],
    "Late Night": [3.0, 1.5, 0, -1.5, -2.5],
}

DEFAULT_VOLUME = 0.7
# Lighter effects on machines with few cores.
DEFAULT_FX_QUALITY = "Medium" if (os.cpu_count() or 1) <= 4 else "High"

PREF_DEFAULTS = {
    "precache_on": True, "start_panel": True, "side_panel": "Playlists", "panel_order": "side,player,list", "side_share": 0.22, "player_share": 0.5,
    "cache_disk": True, "cache_ahead": 3, "cache_ram_mb": 256, "cache_disk_mb": 1024, "clear_on_exit": False,
    "theme_mode": "Dynamic", "color": "", "coverbg": True, "vividness": 0.65,
    "font_family": DEFAULT_FONT, "font_scale": "M", "surface": "Frosted", "radius": 20,
    "viz": False, "cache_dir": "", "aura_smooth": 0.06, "gpu": "", "anim": 1.0, "blur": 0.9, "icon": "Note", "icon_path": "",
    "cover_anim": "Parallax", "anim_ease": "Snappy", "anim_overlay": True, "anim_pulse": True,
    "thumb": "Show", "viz_on": False, "viz_style": "Bars", "viz_area": "Full", "viz_count": 32, "viz_flow": "Snappy", "viz_alpha": 1.0, "viz_gap": "Normal", "viz_width": 0.72, "viz_overlap": True, "live_view": False, "lyric_src": "Auto", "lyric_follow": True, "lyric_autoscroll": True, "lyric_guess": False, "tool_labels": "Auto", "scroll_btns": True, "block_explicit": False, "bg_pause": True, "vol_guard": "On", "fx_quality": DEFAULT_FX_QUALITY, "output": "", "aura": False, "viz_gain": 0.8, "aura_gain": 1.0, "aura_mode": "Cover", "rel_menu": "Gestures", "pill_open": "Hover", "render": "GPU", "btn_size": "M", "density": "Cosy", "layout_btn": "Smart",
}

PAGES = (
    ("theme_mode", "color", "vividness", "surface", "thumb", "coverbg", "blur",
     "font_family", "font_scale", "btn_size", "density", "radius", "icon", "icon_path"),
    ("panel_order", "side_panel", "side_share", "player_share", "start_panel", "layout_btn",
     "tool_labels", "scroll_btns", "rel_menu", "pill_open", "anim", "cover_anim", "live_view"),
    ("render", "gpu", "viz_on", "viz_style", "viz_overlap", "viz_flow", "viz_count", "viz_area",
     "viz_gap", "viz_width", "viz_alpha", "viz_gain", "aura", "aura_mode", "aura_smooth", "aura_gain",
     "fx_quality", "bg_pause"),
    ("block_explicit", "vol_guard", "output", "lyric_src", "lyric_follow", "lyric_autoscroll", "lyric_guess"),
    ("precache_on", "cache_disk", "cache_ahead", "cache_ram_mb", "cache_disk_mb", "clear_on_exit", "cache_dir"),
)

COSTS = {
    "coverbg": "Cost: low GPU.", "blur": "Cost: low GPU, only when the cover changes.", "surface": "Cost: Solid is lightest.",
    "live_view": "Cost: extra GPU while dragging a slider.", "bg_pause": "Cost: saves CPU and GPU when on.", "render": "Cost: No Acceleration uses more CPU.",
    "gpu": "Cost: a dedicated GPU uses more battery.",
    "cover_anim": "Cost: brief GPU use per song.", "anim": "Cost: Off is lightest.", "viz_on": "Cost: constant CPU and GPU while playing.",
    "viz_count": "Cost: more bars, more CPU.", "aura": "Cost: moderate GPU while playing.",
    "aura_smooth": "Cost: none.", "aura_gain": "Cost: wider light, slightly more GPU.",
}

UI_OPTIONS = {
    "themes": list(THEMES),
    "vizStyles": list(VIZ_STYLES),
    "auraModes": list(AURA_MODES),
    "fxQualities": ["High", "Medium", "Low", "Off"],
    "lyricKeys": list(LYRIC_SOURCE_KEYS),
    "lyricShort": [s for _, s, _, _ in LYRIC_SOURCES],
    "lyricNames": [n for _, _, n, _ in LYRIC_SOURCES],
    "lyricSettingsNames": [s for _, _, _, s in LYRIC_SOURCES],
    "cacheLevels": list(CACHE_LEVELS),
    "cacheAhead": list(CACHE_OPTIONS["cache_ahead"]),
    "cacheRam": list(CACHE_OPTIONS["cache_ram_mb"]),
    "cacheDisk": list(CACHE_OPTIONS["cache_disk_mb"]),
}

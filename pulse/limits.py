"""Parsing and validation for user-entered cache limits."""

import re

from pulse.config import CACHE_OPTIONS, CACHE_RANGES

_AMOUNT_RE = re.compile(r"\s*(\d+(?:[.,]\d+)?)\s*([a-z]*)\s*", re.IGNORECASE)
_SIZE_UNITS = {"": 1, "m": 1, "mb": 1, "g": 1024, "gb": 1024, "t": 1024**2, "tb": 1024**2}
_COUNT_UNITS = {"": 1, "song": 1, "songs": 1}
_UNLIMITED = {"0", "none", "unlimited", "off", "no limit"}


def is_valid_limit(name: str, value) -> bool:
    if name not in CACHE_RANGES or isinstance(value, bool) or not isinstance(value, int):
        return False
    if value in CACHE_OPTIONS[name]:
        return True
    low, high = CACHE_RANGES[name]
    if name == "cache_disk_mb":
        return value == 0 or 64 <= value <= high
    return low <= value <= high


def parse_limit(name: str, text: str) -> int | None:
    """Turn text such as '750', '1.5 GB' or '8 songs' into a stored value (sizes in MB)."""
    if name not in CACHE_RANGES:
        return None
    raw = (text or "").strip()
    if name == "cache_disk_mb" and raw.lower() in _UNLIMITED:
        return 0
    match = _AMOUNT_RE.fullmatch(raw)
    if not match:
        return None
    counting = name == "cache_ahead"
    factor = (_COUNT_UNITS if counting else _SIZE_UNITS).get(match.group(2).lower())
    amount = float(match.group(1).replace(",", "."))
    if factor is None or (counting and not amount.is_integer()):
        return None
    value = round(amount * factor)
    return value if is_valid_limit(name, value) else None


def describe_range(name: str) -> str:
    return {
        "cache_ahead": "Enter 1 to 50 songs.",
        "cache_ram_mb": "Enter 64 MB to 16 GB.",
        "cache_disk_mb": "Enter 64 MB to 1 TB, or 0 for no limit.",
    }.get(name, "Enter a valid number.")

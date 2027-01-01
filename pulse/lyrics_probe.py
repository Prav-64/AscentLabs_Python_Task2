"""Background provider probing and empty-source hydration for LyricsController."""
import logging
import time

from pulse.config import LYRIC_SOURCE_KEYS

log = logging.getLogger(__name__)


def hydrate_empty(ctrl, t, match_ver: int, empty_ttl: int):
    empty = ctrl.empty_sources.setdefault(t.uid, set())
    now = time.time()
    for prov in LYRIC_SOURCE_KEYS[1:]:
        hit = ctrl.e.cache.get_lyrics(f"{t.uid}#{prov}")
        if not hit or hit.get("match") != match_ver:
            continue
        if hit.get("empty"):
            if now - hit.get("at", 0) < empty_ttl:
                empty.add(prov)
        else:
            empty.discard(prov)
    return empty


def best_cached_auto(ctrl, t, match_ver: int):
    cands = []
    for prov in LYRIC_SOURCE_KEYS[1:]:
        hit = ctrl.e.cache.get_lyrics(f"{t.uid}#{prov}")
        if hit and not hit.get("empty") and hit.get("match") == match_ver and (hit.get("lines") or hit.get("plain")):
            cands.append(hit)
    return max(cands, key=lambda d: ctrl.e._score_lyrics(d, t), default=None)


def probe_providers(ctrl, t, req: int, match_ver: int, empty_ttl: int):
    e = ctrl.e
    now = time.time()
    missing = []
    for prov in LYRIC_SOURCE_KEYS[1:]:
        hit = e.cache.get_lyrics(f"{t.uid}#{prov}")
        if hit and hit.get("match") == match_ver and (not hit.get("empty") or now - hit.get("at", 0) < empty_ttl):
            continue
        missing.append(prov)
    if not missing or e.stop_event.is_set():
        return

    def run():
        for prov in missing:
            if ctrl.req != req or e.stop_event.is_set() or ctrl.key != t.uid:
                return
            try:
                found = e.fetch_lyrics(t, prov)
            except Exception:
                log.debug("probe %s failed", prov, exc_info=True)
                continue
            stamp = time.time()
            if found and not found.get("_failed"):
                e.cache.put_lyrics(f"{t.uid}#{prov}", {**found, "match": match_ver, "at": stamp})
            elif not found:
                e.cache.put_lyrics(
                    f"{t.uid}#{prov}",
                    {"lines": [], "plain": "", "source": "", "empty": True, "match": match_ver, "at": stamp},
                )

                def mark(p=prov):
                    if ctrl.key == t.uid:
                        ctrl.empty_sources.setdefault(t.uid, set()).add(p)
                        ctrl.on_refresh()

                e.root.after(0, mark)

    e.probe_pool.submit(run)

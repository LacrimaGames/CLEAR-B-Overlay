"""Where the background searches found things in a game client's memory (the tank's contents,
the bazaar's and depository's holders), kept in finds.json while that game runs.

Those searches take 20 seconds or more; the places stay the same as long as the game process
runs, so CLEAR-B starting again (an update, say) reads them from here instead of searching.
Each entry belongs to one game process: its pid and when it started (a pid can be reused by a
later process). Whatever is read from here is checked again before use, like any find.
"""
import ctypes
import ctypes.wintypes as W
import json
import logging
import os
import threading

from .storage import DATA_DIR, atomic_write

log = logging.getLogger("finds")
PATH = os.path.join(DATA_DIR, "finds.json")
KEEP = 8                        # game processes remembered at most (the newest)
_lock = threading.Lock()


def started(pid):
    """When process `pid` started (Windows' file time), or None."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = W.HANDLE
    h = k32.OpenProcess(0x1000, False, pid)            # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        times = [W.FILETIME() for _ in range(4)]
        if not k32.GetProcessTimes(h, *(ctypes.byref(t) for t in times)):
            return None
        return times[0].dwHighDateTime << 32 | times[0].dwLowDateTime
    finally:
        k32.CloseHandle(h)


def _key(pid):
    when = started(pid)
    return None if when is None else f"{pid}:{when}"


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def get(pid, what, path=PATH):
    """What was found for `what` in game process `pid`, or None."""
    key = _key(pid)
    if key is None:
        return None
    with _lock:
        return (_load(path).get(key) or {}).get(what)


def put(pid, what, value, path=PATH):
    """Keep what was found for `what` in game process `pid`."""
    key = _key(pid)
    if key is None:
        return
    with _lock:
        data = _load(path)
        entry = data.pop(key, None) or {}
        entry[what] = value
        data[key] = entry                                # (the newest last)
        for old in list(data)[:-KEEP]:
            del data[old]
        try:
            atomic_write(path, json.dumps(data, indent=1))
        except OSError as e:
            log.debug("finds.json can't be written: %s", e)

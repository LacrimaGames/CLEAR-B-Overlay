"""Tarot and soul stone names, for a piece's full name: "Dying Saint's White Shoes + 1 of
Deathstalkers" (the tarot's word first, the soul stone's after the name - or before it, for some).

An item record holds its tarot and soul stone by number (equip.py, bazaar.py); their names come
from new-moon-bazaars.link's enchant-names.json ({number: [as a tarot, as a soul stone, 1 if the
soul stone's word goes first]}, the site's own list; its owner agreed to the app using its data),
downloaded in the background once a week and kept in the app's data folder. Without it (no
connection yet), names show without them.

Their effects (effect()) come with the app: assets/megaten/enchants.json, from MegaTen Player
Tools' enchant table (BABEL, by Rubito; MIT), the game's own text (tools/update_megaten_data.py).
"""
import json
import logging
import os
import threading
import time
import urllib.request

from . import tls
from .storage import DATA_DIR, asset, atomic_write

log = logging.getLogger("enchants")
URL = "https://new-moon-bazaars.link/enchant-names.json"
PATH = os.path.join(DATA_DIR, "enchant_names.json")
REFRESH = 7 * 24 * 3600
RETRY = 3600                    # seconds after a failed download before the next try
_state = {"names": None, "loading": False, "effects": None, "failed_at": 0.0}
EFFECTS_PATH = asset(os.path.join("megaten", "enchants.json"))
NONE = (0, 32767)               # an item record's tarot / soul stone number for none


def _load():
    try:
        with open(PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _download():
    try:
        request = urllib.request.Request(URL, headers={"User-Agent": "CLEAR-B Overlay"})
        with urllib.request.urlopen(request, timeout=15, context=tls.context()) as r:
            data = json.loads(r.read().decode("utf-8"))
        if isinstance(data, dict) and data:
            atomic_write(PATH, json.dumps(data, ensure_ascii=False))
            _state["names"] = data
            log.info("tarot and soul stone names: %s", len(data))
    except Exception as e:
        log.info("tarot and soul stone names can't be downloaded: %s", e)
        _state["failed_at"] = time.time()
    finally:
        _state["loading"] = False


def names():
    """{number (str): [tarot word, soul stone word, (1: the soul stone's word first)]}."""
    if _state["names"] is None:
        _state["names"] = _load()
    try:
        old = time.time() - os.path.getmtime(PATH) > REFRESH
    except OSError:
        old = True
    if old and not _state["loading"] and time.time() - _state["failed_at"] >= RETRY:
        _state["loading"] = True
        threading.Thread(target=_download, name="enchant names", daemon=True).start()
    return _state["names"]


def effect(kind, number):
    """A tarot's (`kind` "t") or soul stone's ("s") {"w": its word, "for": the slot a soul stone
    goes on (or absent), "e": [its effects in the game's words]}, or None (none, or not known)."""
    if number in NONE or not number:
        return None
    if _state["effects"] is None:
        try:
            with open(EFFECTS_PATH, encoding="utf-8") as f:
                _state["effects"] = json.load(f)
        except (OSError, ValueError) as e:
            log.info("tarot and soul stone effects can't be read: %s", e)
            _state["effects"] = {}
    return _state["effects"].get(f"{kind}{number}")


def word(kind, number):
    """A tarot's or soul stone's word in a piece's name ("Gomory's", "of Algenib"), or ""."""
    if number in NONE or not number:
        return ""
    found = effect(kind, number)
    if found and found.get("w"):
        return found["w"]
    named = names().get(str(number))
    at = 0 if kind == "t" else 1
    return (named[at] or "").strip() if named and len(named) > at else ""


def full_name(name, tarot, soul, table=None):
    """The piece's name with its tarot's and soul stone's words, as the game shows it."""
    table = names() if table is None else table
    t = table.get(str(tarot)) if tarot else None
    s = table.get(str(soul)) if soul else None
    tarot_word = t[0] if t and len(t) > 0 else ""
    soul_word = s[1] if s and len(s) > 1 else ""
    first = bool(s[2]) if s and len(s) > 2 else False
    return " ".join(w for w in (tarot_word, soul_word if first else "", name, "" if first else soul_word) if w)

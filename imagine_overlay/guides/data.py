"""Dungeon guides: what one holds, reading pasted text into route steps and loot, and the files.

A guide is one JSON file per dungeon:

  {"version": 1, "dungeon": "Dark Babel", "level": "60+", "party": "4",
   "floors": [{"name": "Floor of Malice",
               "zones": [1060101],                      the game's zone numbers of this floor
               "route": ["Take the left door", ...],    the steps, in order
               "map": {"png": "<base64 PNG>", "w": 640, "h": 480,
                       "marks": [[x, y], ...]},         step 1, 2, ... on the map (its pixels)
               "bosses": [{"name": "...", "weak": ["Fire"], "watch": "..."}],
               "loot": ["(item)", "(item) x2"]}]}

The map is kept inside the file (a PNG, in text), so one file is the whole guide: made in the
guide maker, sent to someone, imported. Guides that come with the app are in assets/guides; your
own (made or imported) in %LOCALAPPDATA%\\CLEAR-B Overlay\\guides, and win over the app's for the
same dungeon.
"""
import json
import logging
import os
import re

from .. import zones as Z
from ..storage import DATA_DIR, asset, atomic_write

log = logging.getLogger("guides")

VERSION = 1
USER_DIR = os.path.join(DATA_DIR, "guides")
SHIPPED_DIR = asset("guides")
# What a boss can be weak to (the weakness ticks in the guide maker), in the game's order.
ELEMENTS = ("Slash", "Thrust", "Blunt", "Handgun", "Rifle", "Spread", "Fire", "Ice", "Elec", "Force",
            "Expel", "Death", "Mind", "Nerve", "Mystic", "Almighty")
MOST_FLOORS, MOST_ZONES, MOST_STEPS, MOST_BOSSES, MOST_LOOT, MOST_MARKS = 30, 20, 60, 10, 80, 60
MOST_NAME, MOST_STEP, MOST_WATCH, MOST_ITEM, MOST_SHORT = 40, 400, 600, 80, 12
MOST_MAP_TEXT = 8_000_000            # a map's PNG, as text (about 6 MB of picture)

# A step's number or bullet at the start of a line: "1.", "1)", "(1)", "1:", "1 -", "A)", "a.",
# "iv)", "#1", "Step 1:", "Step 1 -", "-", "•", "*", ... It must be followed by a space (or end
# the line): "e.g." and "1.5 seconds" aren't numbers of steps.
MARKER = re.compile(
    r"^\s*(?:"
    r"\(?\s*(?:step\s*)?#?\s*(?:\d{1,3}|[a-z]|[ivx]{1,5})\s*[.):\]]"     # 1. 1) (1) A) a. iv) Step 1:
    r"|step\s*#?\d{1,3}\s*[-:.)]?"                                        # Step 1, Step 1 -
    r"|\d{1,3}\s*[-–]"                                                    # 1 -
    r"|#\s*\d{1,3}"                                                       # #1
    r"|[-–—•*·►>]+"                                                       # bullets
    r")(?=\s|$)\s*", re.IGNORECASE)
# Steps written on one line: "1. Go left 2. Pull the lever 3) Stairs".
INLINE = re.compile(r"\s+(?=(?:\d{1,2}[.)]|[A-Z]\))\s)")


def _text(value, most):
    return " ".join(str(value).split())[:most] if isinstance(value, (str, int, float)) else ""


# ---------------------------------------------------------------- pasted text

def split_steps(text):
    """The route steps in pasted text: each line that starts with a number or a bullet (1. 1)
    A) a. Step 1: - ...) begins a step, and a line without one belongs to the step above. Text
    without any numbers: a step a line. Empty lines don't count."""
    lines = [ln.strip() for ln in str(text or "").replace("\r", "").split("\n") if ln.strip()]
    if len(lines) == 1 and len(INLINE.split(lines[0])) > 1:
        lines = [part.strip() for part in INLINE.split(lines[0]) if part.strip()]
    numbered = any(MARKER.match(ln) for ln in lines)
    steps = []
    for line in lines:
        m = MARKER.match(line) if numbered else None
        if m:
            steps.append(line[m.end():].strip())
        elif numbered and steps:
            steps[-1] = f"{steps[-1]} {line}".strip()
        else:
            steps.append(line)
    return [_text(s, MOST_STEP) for s in steps if s.strip()][:MOST_STEPS]


def join_steps(steps):
    """The steps as text to edit again: "1. ...", a line each."""
    return "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))


def split_loot(text):
    """The loot entries in text divided by ";" (a new line divides too)."""
    return [_text(part, MOST_ITEM) for part in re.split(r"[;\n]", str(text or "")) if part.strip()][:MOST_LOOT]


def join_loot(items):
    return " ; ".join(items)


# ---------------------------------------------------------------- a guide

def key(dungeon):
    """How a dungeon's guide is known (its name, any case)."""
    return " ".join(str(dungeon or "").split()).lower()


def new_floor(name=""):
    return {"name": _text(name, MOST_NAME), "zones": [], "route": [], "map": None, "bosses": [], "loot": []}


def new_guide(dungeon=""):
    return {"version": VERSION, "dungeon": _text(dungeon, MOST_NAME), "level": "", "party": "",
            "floors": [new_floor("Floor 1")]}


def _clean_map(value):
    if not isinstance(value, dict) or not isinstance(value.get("png"), str):
        return None
    png = value["png"].strip()
    w, h = value.get("w"), value.get("h")
    if not png.startswith("iVBOR") or len(png) > MOST_MAP_TEXT or type(w) is not int or type(h) is not int \
            or not (0 < w <= 10000 and 0 < h <= 10000):
        return None
    marks = [[int(x), int(y)] for x, y in (m for m in value.get("marks") or () if isinstance(m, list) and len(m) == 2)
             if type(x) is int and type(y) is int and 0 <= x < w and 0 <= y < h][:MOST_MARKS]
    return {"png": png, "w": w, "h": h, "marks": marks}


def _clean_boss(value):
    if not isinstance(value, dict):
        return None
    weak = [e for e in ELEMENTS if e in (value.get("weak") or ())]
    boss = {"name": _text(value.get("name") or "", MOST_NAME), "weak": weak,
            "watch": _text(value.get("watch") or "", MOST_WATCH)}
    return boss if boss["name"] or boss["weak"] or boss["watch"] else None


def _clean_floor(value, i):
    if not isinstance(value, dict):
        return None
    zones = list(dict.fromkeys(z for z in value.get("zones") or () if type(z) is int and 0 < z < 1_000_000_000))
    return {"name": _text(value.get("name") or "", MOST_NAME) or f"Floor {i + 1}",
            "zones": zones[:MOST_ZONES],
            "route": [_text(s, MOST_STEP) for s in value.get("route") or () if _text(s, MOST_STEP)][:MOST_STEPS],
            "map": _clean_map(value.get("map")),
            "bosses": [b for b in (_clean_boss(b) for b in value.get("bosses") or ()) if b][:MOST_BOSSES],
            "loot": [_text(s, MOST_ITEM) for s in value.get("loot") or () if _text(s, MOST_ITEM)][:MOST_LOOT]}


def clean(value):
    """A guide with anything malformed dropped, or None if it isn't one (no dungeon)."""
    if not isinstance(value, dict) or not _text(value.get("dungeon") or "", MOST_NAME):
        return None
    floors = [f for f in (_clean_floor(f, i) for i, f in enumerate(value.get("floors") or ())) if f]
    return {"version": VERSION, "dungeon": _text(value["dungeon"], MOST_NAME),
            "level": _text(value.get("level") or "", MOST_SHORT), "party": _text(value.get("party") or "", MOST_SHORT),
            "floors": floors[:MOST_FLOORS] or [new_floor("Floor 1")]}


def floor_has_content(floor):
    """Whether a floor has something of its own to show: a route, a map, a boss or loot."""
    return bool(floor and (floor.get("route") or floor.get("map") or floor.get("bosses") or floor.get("loot")))


# ---------------------------------------------------------------- the files

def file_name(dungeon):
    slug = re.sub(r"[^A-Za-z0-9]+", "_", str(dungeon)).strip("_")[:50] or "guide"
    return slug + ".json"


def read_file(path):
    """The guide in file `path` (ValueError if it isn't one)."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"Could not read {os.path.basename(path)}: {e}") from e
    guide = clean(data)
    if guide is None:
        raise ValueError(f"{os.path.basename(path)} is not a valid dungeon guide file.")
    return guide


def _load_dir(folder):
    out = {}
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return out
    for name in names:
        if not name.lower().endswith(".json"):
            continue
        try:
            guide = read_file(os.path.join(folder, name))
        except ValueError as e:
            log.warning("guide skipped: %s", e)
            continue
        out[key(guide["dungeon"])] = guide
    return out


def load_all(user_dir=None, shipped_dir=None):
    """{key: (guide, "yours" | "app")}: the app's guides, and yours over them."""
    out = {k: (g, "app") for k, g in _load_dir(shipped_dir or SHIPPED_DIR).items()}
    out.update({k: (g, "yours") for k, g in _load_dir(user_dir or USER_DIR).items()})
    return out


def text_of(guide):
    return json.dumps(clean(guide), ensure_ascii=False, indent=1)


def save(guide, user_dir=None):
    """Keep `guide` as yours (over the app's for that dungeon): its path."""
    guide = clean(guide)
    if guide is None:
        raise ValueError("a guide needs its dungeon")
    folder = user_dir or USER_DIR
    delete(guide["dungeon"], folder)            # (the same dungeon kept under another file name)
    path = os.path.join(folder, file_name(guide["dungeon"]))
    atomic_write(path, text_of(guide))
    return path


def delete(dungeon, user_dir=None):
    """Your guide for `dungeon` gone (the app's, if it has one, shows again): True if there was one."""
    folder = user_dir or USER_DIR
    gone = False
    for name in os.listdir(folder) if os.path.isdir(folder) else ():
        path = os.path.join(folder, name)
        try:
            if name.lower().endswith(".json") and key(read_file(path)["dungeon"]) == key(dungeon):
                os.remove(path)
                gone = True
        except (ValueError, OSError):
            continue
    return gone


def export(guide, path):
    atomic_write(path, text_of(guide))


# ---------------------------------------------------------------- where you are

def find(guides, zone, name):
    """(guide, floor index or None) for your character in room `zone` named `name` (None: not
    known yet), from `guides` {key: guide}, or None. A floor whose zones hold `zone` first; else
    the dungeon the room is part of (by its name), with no floor of its own (None)."""
    if type(zone) is not int:
        return None
    for guide in guides.values():
        for i, floor in enumerate(guide["floors"]):
            if zone in floor["zones"]:
                return guide, i
    if not name or (Z.area(zone) or 0) < Z.DUNGEON_FROM:
        return None
    dungeon = Z.dungeon_of(zone, name)
    if dungeon and key(dungeon) in guides:
        return guides[key(dungeon)], None
    low = key(name)
    named = [g for k, g in guides.items() if k and low.startswith(k)]     # (a dungeon not on the list)
    return (max(named, key=lambda g: len(g["dungeon"])), None) if named else None

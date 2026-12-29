"""BABEL's data: MegaTen Player Tools by Rubito (https://github.com/carlosrijo/megaten-player-tools,
MIT licence: assets/megaten/LICENSE.txt), cut down by tools/update_megaten_data.py.

  dungeons.json        each dungeon's enemies (bosses marked), their level, HP and affinities, the
                       drops and chests with their chances, item names
  dungeon-guides.json  what to do in each dungeon: step by step with the places on its maps
                       (guides/steps.py), or for some the mechanics as text (mechanics())
  guide-maps.json      those maps' walls and doors (the other floors': floor_maps())
  quest-guide.json     every quest's steps: who to talk to and where, the answers, the kill goals

Their steps and drops come from the public server's scripts (comp_hack), not NewMoon's live
server: the game may differ here and there. Read when first needed, then kept.
"""
import json
import logging
import os
import re
import threading

from . import zones as Z
from .storage import asset

log = logging.getLogger("megaten")

FOLDER = asset("megaten")
OUR_MAPS = asset(os.path.join("guides", "maps"))
# The server's element names (their data's) as the game names them.
ELEMENTS = {"Strike": "Blunt", "Long-range": "Handgun", "Pierce": "Rifle", "Electric": "Elec", "Curse": "Death",
            "Magic force": "Mystic", "Word": "Words of Power"}
# The floor at the end of a room's name ("Logic Space Floor 3", "Denshi Kairo 012F", "TMG Building (False)
# North F02"): the dungeon is named without it.
FLOOR = re.compile(r"(?:\s+(?:north|south))?\s+(?:floor \d+|b?\d+f|f\d+)$", re.I)
# Rooms whose dungeon BABEL has under another name (the same maps).
OTHER_NAMES = {"old tokyo metro - to ueno": "Old Tokyo Metro: Ueno (B)",
               "old tokyo metro - to shinagawa": "Old Tokyo Metro: Shinagawa (B)",
               "virtual beach: south country": "Virtual Beach-Southern Country"}
# The game's order (its affinity table's), and what the guide shows (not Support, Special, ...).
ORDER = ("Slash", "Thrust", "Blunt", "Handgun", "Rifle", "Spread", "Fire", "Ice", "Elec", "Almighty", "Force",
         "Expel", "Death", "Mystic", "Nerve", "Mind", "Words of Power")

_data, _lock = {}, threading.Lock()


def _load(name, folder=None):
    key = (folder or FOLDER, name)
    with _lock:
        if key not in _data:
            try:
                with open(os.path.join(key[0], name), encoding="utf-8") as f:
                    _data[key] = json.load(f)
            except (OSError, ValueError) as e:
                log.warning("%s not read: %s", name, e)
                _data[key] = {}
        return _data[key]


def dungeons(folder=None):
    return _load("dungeons.json", folder)


def guides(folder=None):
    return _load("dungeon-guides.json", folder)


def guide_maps(folder=None):
    """{map file: its outline} (guides/steps.py)."""
    return _load("guide-maps.json", folder)


def floor_maps():
    """{map file: its outline} of the dungeon floors BABEL has no map of, made from the game's own map files
    (tools/make_floor_maps.py)."""
    return _load("floor-maps.json", OUR_MAPS)


def step_guides(room, folder=None):
    """The guides with maps and steps of the dungeon named `room` (_named): two for a name two have. None for
    one that has only a text guide of its own ("Shinagawa Ice Cave (Land)" is not "Shinagawa Ice Cave")."""
    entries = guides(folder).get("guides") or ()
    found = _named(entries, room)
    return [g for g in entries if g["name"] == found["name"] and g.get("stories")] if found else []


def face_file(npc, folder=None):
    """The file of NPC `npc`'s face (npc-pictures.json, BABEL's), or None."""
    name = _load("npc-pictures.json", folder).get(str(npc)) if npc is not None else None
    if not name or "/" in name or "\\" in name:
        return None
    path = os.path.join(folder or FOLDER, "npc-pictures", name)
    return path if os.path.isfile(path) else None


def quests(folder=None):
    """{quest id: quest} from quest-guide.json."""
    key = (folder or FOLDER, "quests by id")
    with _lock:
        cached = _data.get(key)
    if cached is None:
        cached = {q["id"]: q for q in _load("quest-guide.json", folder).get("quests") or () if isinstance(q, dict)}
        with _lock:
            _data[key] = cached
    return cached


def dungeon_name(room):
    """The dungeon of the room named `room`: without the floor at its end (FLOOR), by BABEL's name for it
    where that is another one (OTHER_NAMES)."""
    name = FLOOR.sub("", " ".join(str(room or "").split()))
    return OTHER_NAMES.get(name.lower(), name)


def _match(entries, room):
    """The entry for `room` (_named), or for the dungeon it is one way into (zones.ROUTES: "Home II" for
    "Home II Ichigaya Ruins Route")."""
    found = _named(entries, room)
    way = None if found else Z.route_of(room)
    return _named(entries, way[0]) if way else found


def _named(entries, room):
    """The entry named `room` (any case) or `room` without its floor (dungeon_name), else the one `room` is
    with a tag more ("Shibuya Quartz" for "Shibuya Quartz (!)"); not one whose name is only the start of it
    ("Nakano" isn't "Nakano Underground Ruins")."""
    low = " ".join(str(room or "").split()).lower()
    if not low:
        return None
    for name in dict.fromkeys((low, dungeon_name(low).lower())):
        exact = [e for e in entries if e.get("name", "").lower() == name]
        if exact:
            return exact[0]
    starts = [e for e in entries if e.get("name") and low.startswith(e["name"].lower() + " (")]
    return max(starts, key=lambda e: len(e["name"])) if starts else None


# ---------------------------------------------------------------- dungeons

def affinities(mob):
    """{"weak": [(element, %)], "resist": [(element, %)], "null": [...], "reflect": [...], "absorb": [...]}
    of an enemy, in the game's names and order."""
    out = {"weak": [], "resist": [], "null": [], "reflect": [], "absorb": []}
    rank = {e: i for i, e in enumerate(ORDER)}
    for a in mob.get("aff") or ():
        el = ELEMENTS.get(a.get("el"), a.get("el"))
        if el not in rank:
            continue
        kind = (a.get("kind") or "").lower()
        if kind in ("null", "reflect", "absorb"):
            out[kind].append(el)
        elif isinstance(a.get("res"), (int, float)) and a["res"] < 0:
            out["weak"].append((el, int(-a["res"])))
        elif isinstance(a.get("res"), (int, float)) and a["res"] > 0:
            out["resist"].append((el, int(a["res"])))
    for k, v in out.items():
        v.sort(key=lambda x: rank[x[0] if isinstance(x, tuple) else x])
    return out


def _drops(entries, items, icons=None):
    out = []
    for x in entries or ():
        name = items.get(str(x.get("i"))) or f"Item {x.get('i')}"
        out.append({"id": x.get("i"), "name": name, "rate": x.get("rate"), "max": x.get("max"),
                    "icon": (icons or {}).get(str(x.get("i")))})
    return out


def place(room, folder=None):
    """What the database has for the dungeon room `room` is in ("Celu Tower (Bronze)"), or None:
    {"name", "levels", "areas", "bosses", "enemies", "chest", "chests", "rewards"}; each enemy
    {"name", "level", "hp", "where", "aff" (affinities()), "drops" [{"id", "name", "rate", "max",
    "icon"}], "icon"} (an icon: the name of the game's picture, "icon_D3_08_007a")."""
    data = dungeons(folder)
    found = _match([d for d in data.get("dungeons") or () if d.get("kind") != "Town"], room)
    if found is None:
        return None
    mobs, items, icons = data.get("mobs") or {}, data.get("items") or {}, data.get("itemIcons") or {}
    bosses, enemies, seen = [], [], set()
    for ref in found.get("mobs") or ():
        mob = mobs.get(ref.get("m"))
        if not mob or ref.get("own"):
            continue
        enemy = {"name": mob.get("name", "?"), "level": mob.get("level"), "hp": mob.get("hp"),
                 "where": ref.get("where"), "aff": affinities(mob), "drops": _drops(ref.get("drops"), items, icons),
                 "icon": mob.get("icon")}
        if ref.get("boss"):
            bosses.append(enemy)
        elif (enemy["name"], enemy["level"]) not in seen:
            seen.add((enemy["name"], enemy["level"]))
            enemies.append(enemy)
    return {"name": found["name"], "kind": found.get("kind", ""), "levels": found.get("levels", ""),
            "areas": found.get("areas"),
            "bosses": bosses, "enemies": enemies, "chest": _drops(found.get("bossChest"), items, icons),
            "chests": _drops(found.get("chests"), items, icons), "rewards": _drops(found.get("rewards"), items, icons)}


def mechanics(room, folder=None):
    """The mechanics guide for the dungeon room `room` is in: its outcomes [{"result", "steps"
    [{"where", "do", "needs"}], "fails"}], or None (none, or a plain "go in and kill everything")."""
    found = _match(guides(folder).get("guides") or (), room)
    return [o for o in found.get("outcomes") or () if o.get("steps")] if found else None


def rate_text(rate):
    if rate is None:
        return ""
    return f"{rate:g}%"


# ---------------------------------------------------------------- quests

def step_of(quest, phase):
    """A quest's step at the game's step number `phase` (0-based), or None."""
    return next((s for s in quest.get("steps") or () if s.get("phase") == phase), None)


def goals(step, counters):
    """[(text, have, need)] of a step's goals: kill counts with the game's counters (have None:
    nothing to count)."""
    out = []
    for i, text in enumerate(step.get("goals") or ()):
        count = (step.get("goalCount") or [])[i] if i < len(step.get("goalCount") or []) else None
        have = need = None
        if isinstance(count, list) and len(count) >= 2 and isinstance(count[0], int) and isinstance(count[1], int):
            need = count[1]
            if 0 <= count[0] < len(counters):
                have = max(0, min(int(counters[count[0]]), need))
        out.append((text, have, need))
    return out


COLLECT = re.compile(r"^(?P<verb>Collect )(?P<item>.+)$")
BRING = re.compile(r"^Have (?P<item>.+?) with you$")


def goal_item(text):
    """("Collect ", "3 × VB Training Card") of a goal to farm, or None."""
    hit = COLLECT.match(text or "")
    return (hit["verb"], hit["item"]) if hit else None


def bring_items(way):
    """The items a way needs you to have with you ("10 × Opal")."""
    return [hit["item"] for hit in (BRING.match(n or "") for n in way.get("needs") or ()) if hit]


def handed_over(way):
    """What a way takes from you ("3 × VB Training Card"); not "A demon of your choice"."""
    return [x for x in way.get("lose") or () if x and not x.lower().startswith("a demon")]


def way_text(way):
    """What to do for one way of a step: "Talk to Yagiya in Shibuya (16, 19)"."""
    who = way.get("who")
    if way.get("kind") == "npc" and who:
        verb = f"Talk to {who}"
    else:
        verb = way.get("do") or ("Walk to the spot" if way.get("kind") == "spot" else "Examine the quest object")
    where = f" in {way['where']}" if way.get("where") else ""
    grid = f" ({way['grid']})" if way.get("grid") else ""
    return verb + where + grid


def is_here(way, zone):
    return bool(zone) and way.get("zoneId") == zone


def quest_here(quest, phase, zone):
    """Whether the quest's current step has something to do in room `zone`."""
    step = step_of(quest, phase)
    return bool(step) and any(is_here(w, zone) or any(is_here(b, zone) for b in w.get("before") or ())
                              for w in step.get("ways") or ())

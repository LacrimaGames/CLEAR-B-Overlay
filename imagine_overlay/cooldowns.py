"""Skill cooldowns, as the game counts them (the rotation bar's skill row).

Every skill the client knows has a record in its skill table (switches.py finds the table). At
+0x28 of a skill's record the game keeps, as a 32-bit float on its own clock (Reads._clock_now,
seconds), the moment the skill can be used again. The game writes it when the skill is used,
with the character's cooldown reduction and intelligence already counted in, so the time left is
that moment minus the clock now: one 4-byte read per tracked skill. A skill never used since
login has 0 there (ready).

How long a skill's cooldown lasts in full isn't kept anywhere the app reads: it is learned, the
most time left ever seen for it right after a use (kept in cooldowns.json, by skill number, for
all characters), and only used to draw how much of the cooldown has passed.
"""
import json
import logging
import os
import struct
import time

from .storage import DATA_DIR, atomic_write

log = logging.getLogger("overlay")

READY_AT = 0x28            # in a skill's record: when it can be used again (float, game clock)
KIND_AT = 0x20             # ... what it is: 0x19 in its upper half for an item's skill (Muscle Drink,
ITEM_KIND = 0x19           #     Chakra Candy...); the character's own skills and commands have 0 there;
                           #     its lowest byte is 1 for a skill you use (not a passive one)
EFFECT_AT = 0x24           # in a skill's data: its effect (none for emotes: Point, Dance...)
PATH = os.path.join(DATA_DIR, "cooldowns.json")
SAVE_EVERY = 10.0          # seconds between saves of what was learned
MOST_TRACKED = 12          # skills on the rotation bar's skill row, at most


class Learned:
    """{skill number: its full cooldown in seconds}, the most time left seen after a use; and the
    tracked skills' names and icons ({skill: [name, icon]}), for the tab while offline."""

    def __init__(self, path=PATH):
        self.path, self.full, self.names, self.dirty, self.saved_at = path, {}, {}, False, 0.0
        try:
            with open(path, encoding="utf-8") as f:
                saved = json.load(f)
            self.full = {int(k): float(v) for k, v in saved.get("full", {}).items() if float(v) > 0}
            self.names = {int(k): [str(v[0]), int(v[1])] for k, v in saved.get("names", {}).items()}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError) as e:
            log.warning("cooldowns.json unreadable (%s); learning again", e)

    def observe(self, skill, left):
        if left > self.full.get(skill, 0.0) + 0.05:
            self.full[skill] = round(left, 1)
            self.dirty = True

    def save(self, force=False):
        if not self.dirty or (not force and time.monotonic() - self.saved_at < SAVE_EVERY):
            return
        try:
            atomic_write(self.path, json.dumps({"full": {str(k): v for k, v in sorted(self.full.items())},
                                                "names": {str(k): v for k, v in sorted(self.names.items())}},
                                               ensure_ascii=False))
            self.dirty, self.saved_at = False, time.monotonic()
        except OSError as e:
            log.warning("can't save cooldowns.json: %s", e)


def addresses(switches):
    """{skill number: its record's address} from a client's skill table ({} until it's found;
    asking starts the search, switches.py)."""
    switches.on()                                  # (looks for the table if it isn't known yet)
    with switches.lock:
        entries = list(switches.entries)
    cache = getattr(switches, "_cooldown_index", None)
    if cache is None or cache[0] is not entries and cache[1] != len(entries):
        cache = (entries, len(entries), {n: at for at, n in entries})
        switches._cooldown_index = cache
    return cache[2]


def left_of(client, skills):
    """{skill: seconds until it can be used again (0: ready)} for the skills in the client's table."""
    switches = getattr(client, "switches", None)
    if switches is None or not skills:
        return {}
    at = addresses(switches)
    if not at:
        return {}
    now = client.reads._clock_now()
    out = {}
    for n in skills:
        a = at.get(n)
        if a is None:
            continue
        ready = struct.unpack("<f", client.mem.read(a + READY_AT, 4))[0]
        out[n] = max(0.0, ready - now) if ready > 0 else 0.0
    return out


def used(client):
    """The skills used since the character logged in (the game has noted when they're ready)."""
    switches = getattr(client, "switches", None)
    at = addresses(switches) if switches is not None else {}
    out = []
    for n, a in at.items():
        try:
            if struct.unpack("<f", client.mem.read(a + READY_AT, 4))[0] > 0:
                out.append(n)
        except Exception:
            continue
    return out


def own(client):
    """The character's own skills and commands (its Skill / Command List): the table without the
    item skills, about 300 of its some 3,400 entries."""
    switches = getattr(client, "switches", None)
    at = addresses(switches) if switches is not None else {}
    out = []
    for n, a in at.items():
        try:
            if struct.unpack("<I", client.mem.read(a + KIND_AT, 4))[0] >> 16 != ITEM_KIND:
                out.append(n)
        except Exception:
            continue
    return out


def active(client):
    """The character's active skills: its own (not items'), used rather than passive (Gambler's
    Ruin, Desperado, Boogie-Woogie, the shots...), and not emotes."""
    from .switches import DATA
    switches = getattr(client, "switches", None)
    at = addresses(switches) if switches is not None else {}
    out = []
    for n, a in at.items():
        try:
            kind = struct.unpack("<I", client.mem.read(a + KIND_AT, 4))[0]
            if kind >> 16 == ITEM_KIND or kind & 0xFF != 1:
                continue
            data = struct.unpack("<I", client.mem.read(a + DATA, 4))[0]
            if data and struct.unpack("<I", client.mem.read(data + EFFECT_AT, 4))[0]:
                out.append(n)
        except Exception:
            continue
    return out


def name_of(app, client, skill):
    """A skill's name, as the client has it (English), else from the game's skill data."""
    switches = getattr(client, "switches", None)
    if switches is not None:
        name = switches.skill(skill)[0]
        if not name.startswith("Skill "):
            return name
    book = getattr(getattr(app, "casts", None), "book", None)
    found = book.skills.get(skill) if book is not None else None
    return found.name if found is not None and found.name else f"Skill {skill}"


def icon_of(client, skill):
    switches = getattr(client, "switches", None)
    return switches.skill(skill)[2] if switches is not None else 0


def about_of(client, skill):
    switches = getattr(client, "switches", None)
    return switches.skill(skill)[1] if switches is not None else ""

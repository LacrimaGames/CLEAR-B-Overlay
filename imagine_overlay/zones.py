"""Zone names, for the Dungeon Guide (guides/): which dungeon and floor your character is in.

The game's zone table (ZoneData) is encrypted on disk, but the client holds it decrypted in its
memory: one 1320-byte record per zone, starting with the zone's number (u32) and its name (36
bytes). Nothing static points at it, so it is found by looking through the client's memory once
for the record of the zone the character is in (its number, a name, and more records 1320 bytes
before and after it), then read whole. The names are kept in zone_names.json, so this is needed
only for a zone not seen before (or after a game update added zones). Reading only.

Each record also names the zone's map file ("MD02_002_05.qmp"), which is how the Dungeon Guide
knows which of a dungeon's maps you are on. They are kept in zone_maps.json.

(Brought back from 1.9.0's DPS meter, which is gone: only the zone names and the dungeon list.)
"""
import ctypes
import json
import logging
import os
import re
import struct
import threading
import time

from . import memscan as MS
from .memscan import PROCESS_QUERY_INFORMATION, PROCESS_VM_READ
from .storage import DATA_DIR, atomic_write

log = logging.getLogger("zones")
PATH = os.path.join(DATA_DIR, "zone_names.json")
MAPS_PATH = os.path.join(DATA_DIR, "zone_maps.json")
RECORD = 1320
NAME = 36
MOST = 5000                   # records read at most (the table has about 950)
RETRY = 60                    # seconds before a lookup that found nothing is tried again
CHUNK = 1 << 22
PRINTABLE = re.compile(rb"[ -~]+\Z")
MAP_AT = 128                  # where a record's map file should be; anywhere else in it counts too
MAP_FILE = re.compile(rb"(?<![A-Za-z0-9_])(M[A-Z]\d\d_\d{3}_\d\d)(?![0-9])")


def _name(raw):
    """The record's name, or None if these bytes aren't one."""
    text = raw[:NAME].split(b"\0", 1)[0]
    return text.decode("latin-1") if text and PRINTABLE.match(text) else None


class Table(dict):
    """The zone table's {zone: name}, with its map files: maps {zone: "MD02_002_05"}."""

    def __init__(self):
        super().__init__()
        self.maps = {}


def _map_file(raw):
    """The map file record `raw` names, or None."""
    hit = MAP_FILE.match(raw, MAP_AT) or MAP_FILE.search(raw, 4 + NAME)
    return hit[1].decode("ascii") if hit else None


def parse(data, at):
    """The Table holding a record at offset `at` of `data`, or None if `at` isn't such a record
    (no records next to it)."""
    def record(i):
        if i < 0 or i + 4 + NAME > len(data):
            return None
        zone = struct.unpack_from("<I", data, i)[0]
        name = _name(data[i + 4:i + 4 + NAME])
        return (zone, name) if name and 0 < zone < 1_000_000_000 else None

    if not (record(at) and record(at - RECORD) or record(at) and record(at + RECORD)):
        return None
    start = at
    while record(start - RECORD) and (at - start) // RECORD < MOST:
        start -= RECORD
    out, i = Table(), start
    while (rec := record(i)) and len(out) < MOST:
        out[rec[0]] = rec[1]
        if file := _map_file(data[i:i + RECORD]):
            out.maps[rec[0]] = file
        i += RECORD
    return out


def find_names(pid, zone):
    """Look through the client's memory for the zone table, by the record of `zone`; the Table,
    or None if not found."""
    k32 = MS.kernel32()
    h = k32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
    if not h:
        return None
    try:
        pat = struct.pack("<I", zone)
        for base, size in MS.regions(k32, h):
            for off in range(0, size, CHUNK):
                n = min(CHUNK + RECORD * 2, size - off)
                buf, got = ctypes.create_string_buffer(n), ctypes.c_size_t()
                if not k32.ReadProcessMemory(h, ctypes.c_void_p(base + off), buf, n, ctypes.byref(got)):
                    continue
                data = buf.raw[:got.value]
                i = data.find(pat)
                while i != -1:
                    if i % 4 == 0 and _name(data[i + 4:i + 4 + NAME]):
                        # read the whole table around it straight from the client
                        lo = max(base + off + i - RECORD * MOST, base)
                        hi = min(base + off + i + RECORD * MOST, base + size)
                        big, got2 = ctypes.create_string_buffer(hi - lo), ctypes.c_size_t()
                        if k32.ReadProcessMemory(h, ctypes.c_void_p(lo), big, hi - lo, ctypes.byref(got2)):
                            names = parse(big.raw[:got2.value], base + off + i - lo)
                            if names and names.get(zone):
                                return names
                    i = data.find(pat, i + 1)
        return None
    finally:
        k32.CloseHandle(h)


# The dungeons, by the names the game's zone table gives their rooms (a room's name starts with
# one of these: "Shibuya Quartz (!)", "Suginami Tunnels (Love)", ...). Their entrance areas and
# lobbies carry the same names but have numbers under DUNGEON_FROM, and aren't dungeons.
DUNGEONS = (
    "Suginami Tunnels", "Suginami Sewers", "Nakano Underground Ruins", "Nakano Boundless Domain",
    "Nakano Campsite", "Shibuya Quartz", "Shibuya Metro", "Shibuya Underpass", "Celu Tower",
    "Old Ichigaya Camp", "Kagurazaka Zhu Que Cavern", "Zhu Que Caverns", "Shinagawa Catacomb",
    "Shinagawa Ice Cave", "True Shinagawa Ice Cave", "Ueno Mirage", "Home III Service Entrance",
    "Old Tokyo Metro", "TMG Building", "Shinjuku Wonder Underground", "Hongo", "Distortion Floor",
    "Home II Shinagawa Waterway Route", "Home II Shibuya Underground Route",
    "Home II Ichigaya Ruins Route", "Mount Kurama", "Dark Babel", "Floor of ", "Forbidden Land",
    "Inside Abaddon", "Dark Colosseom", "Secret Room", "Masakado", "Diaspora Suginami",
    "Diaspora Shinagawa",
)
DUNGEON_FROM = 50             # zone numbers are area * 10000 + map * 100 + room
DARK_BABEL = 106              # its floors and doors (named by floor: "Floor of Malice", ...)


def area(zone):
    return zone // 10000 if isinstance(zone, int) and zone > 0 else None


def hidden_name(name):
    """Whether `name` is a room name the game hides ("???": Masakado's first rooms, Satan's room)."""
    return bool(name) and not name.strip("? ")


def is_dungeon(zone, name):
    """Whether `zone` (named `name`) is one of a dungeon's rooms, by the list above."""
    a = area(zone)
    if a is None or a < DUNGEON_FROM or not name:
        return False
    if hidden_name(name):
        return True               # a room whose name the game hides
    return a == DARK_BABEL or name.lower().startswith(tuple(d.lower() for d in DUNGEONS))


def dungeon_of(zone, name):
    """The dungeon (a DUNGEONS name, "Dark Babel" for its floors) that room `zone` named `name` is
    part of, or None: not a dungeon, or its name not known (yet)."""
    if not is_dungeon(zone, name):
        return None
    if area(zone) == DARK_BABEL or name.lower().startswith("floor of "):
        return "Dark Babel"
    low = name.lower()
    found = [d for d in DUNGEONS if low.startswith(d.lower())]
    found = max(found, key=len).strip() if found else None
    return ALIASES.get(found, found)


# Rooms named apart from their dungeon: the dungeon's name (Mound of Masakado's last room).
HIDDEN_DUNGEON = "Mound of Masakado"      # ... whose other rooms' name the game (and BABEL) gives as "???"
ALIASES = {"Masakado": HIDDEN_DUNGEON}
def _starts(name, words):
    """Whether `name` begins with `words`, as whole words, any case ("Shibuya Quartz (!)" with
    "Shibuya Quartz"; "Hongo" isn't in "Hongoku")."""
    name, words = (name or "").strip().lower(), words.strip().lower()
    return bool(words) and name.startswith(words) and not name[len(words):len(words) + 1].isalnum()


# Dungeons with several ways in: the first room is named after the way ("Home II Ichigaya Ruins
# Route"), the rooms after it, which every way shares, only after the dungeon ("Home II").
ROUTES = {"Home II": tuple(d for d in DUNGEONS if d.startswith("Home II "))}


def route_of(name):
    """(dungeon, way) for the first room of a way in ("Home II", "Home II Ichigaya Ruins Route"), or
    None for any other room."""
    return next(((dungeon, way) for dungeon, ways in ROUTES.items() for way in ways if _starts(name, way)), None)


def shared_room(name):
    """The dungeon (a ROUTES key) whose shared rooms are named `name`, or None."""
    return next((d for d in ROUTES if (name or "").strip().lower() == d.lower()), None)


def room_name(names, pid, zone):
    """Names.room, or Names.of for one that can't tell the ways apart (None without names)."""
    if names is None:
        return None
    return getattr(names, "room", names.of)(pid, zone)


def own_place(zone, name):
    """What a callout's Only in calls the place `zone` named `name`: its dungeon by its own name
    ("Inside Abaddon", which stands on Dark Babel's map, is itself), or else the zone's name."""
    if not name or hidden_name(name):
        return dungeon_of(zone, name)
    own = max((d for d in PICK if _starts(name, d)), key=len, default=None)
    if own and is_dungeon(zone, name):
        return own
    return dungeon_of(zone, name) or name


def in_place(zone, name, where):
    """Whether `zone` named `name` is in `where` (own_place's, or a zone's name typed by the player). A
    room several ways share, with the way you came not known (the app started in there): it is."""
    shared, way = shared_room(name), route_of(where)
    if shared and way and way[0] == shared and (area(zone) or 0) >= DUNGEON_FROM:
        return True
    own = own_place(zone, name)
    return bool(own) and (own.lower() == where.strip().lower() or
                          (own not in PICK or where not in PICK) and _starts(name, where))


# The dungeons to pick from in the guide maker (its "Floor of" rooms are Dark Babel's).
PICK = tuple(sorted({ALIASES.get(d.strip(), d.strip()) for d in DUNGEONS if d != "Floor of "}, key=str.lower))


class Names:
    """Zone names: from zone_names.json, and looked up in a client's memory (in the background,
    once per unknown zone and client) when a zone isn't in it."""

    def __init__(self, path=PATH, maps_path=None):
        self.path = path
        self.maps_path = maps_path or (MAPS_PATH if path == PATH else path + ".maps")
        self.names = self._load(self.path)
        self.maps = self._load(self.maps_path)     # {zone: its map file, "" for none}: file()
        self.looking = {}             # (pid, zone) -> when it was looked up (again after RETRY)
        self.ways = {}                # {pid: the way in it took last ("Home II Ichigaya Ruins Route")}: room()
        self.lock = threading.Lock()

    @staticmethod
    def _load(path):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            return {int(k): v for k, v in data.items() if isinstance(v, str)}
        except FileNotFoundError:
            return {}
        except Exception as e:
            log.warning("%s unreadable (%s); looking it up again", os.path.basename(path), e)
            return {}

    def of(self, pid, zone):
        """The zone's name, or None for now (then it is looked up in the background)."""
        if not isinstance(zone, int):
            return None
        name = self.names.get(zone)
        if name is None:
            self._start(pid, zone)
        return name

    def file(self, pid, zone):
        """The zone's map file ("MD02_002_05"), or None: none, or not known for now (then it is looked
        up in the background, once for all zones)."""
        if not isinstance(zone, int):
            return None
        file = self.maps.get(zone)
        if file is None:
            self._start(pid, zone)
        return file or None

    def _start(self, pid, zone):
        """Look the zone table up in the background, unless that was tried a moment ago."""
        with self.lock:
            tried = self.looking.get((pid, zone))
            if tried is not None and time.monotonic() - tried < RETRY:
                return
            self.looking[(pid, zone)] = time.monotonic()
        threading.Thread(target=self._look, args=(pid, zone), daemon=True, name="zone names").start()

    def room(self, pid, zone):
        """The zone's name as of() has it, but a room that several ways into a dungeon share is named
        after the way client `pid` came in ("Home II" → "Home II Ichigaya Ruins Route"), so what is
        for that way counts in all its rooms. The way is the last first room it was in."""
        name = self.of(pid, zone)
        if not name or (area(zone) or 0) < DUNGEON_FROM:
            return name                      # (its rest room, a town: the way stays known)
        way = route_of(name)
        if way:
            self.ways[pid] = way[1]
        elif shared_room(name) is None:
            self.ways.pop(pid, None)         # (another dungeon)
        else:
            return self.ways.get(pid) or name
        return name

    def others(self, zone):
        """The known names of the other rooms on `zone`'s map (zone // 100), each once."""
        if not isinstance(zone, int):
            return []
        with self.lock:
            rooms = sorted((z, n) for z, n in self.names.items() if z // 100 == zone // 100 and z != zone)
        return list(dict.fromkeys(n for _, n in rooms if n))

    def _look(self, pid, zone):
        try:
            found = find_names(pid, zone)
        except Exception as e:
            log.debug("zone name lookup failed: %s", e)
            return
        if not found:
            log.debug("zone %s: no name found", zone)
            return
        with self.lock:
            self.names.update(found)
            maps = getattr(found, "maps", {})
            self.maps.update({z: maps.get(z, "") for z in found})
            data = ((self.path, dict(self.names)), (self.maps_path, dict(self.maps)))
        for path, kept in data:
            try:
                atomic_write(path, json.dumps({str(k): v for k, v in sorted(kept.items())}, ensure_ascii=False,
                                              indent=0))
            except Exception as e:
                log.debug("%s not saved: %s", os.path.basename(path), e)
        log.info("zone table read: %d zones, %d with a map file", len(found), len(maps))


# ---------------------------------------------------------------- the dungeon you entered
#
# The room table names a dungeon's rooms without its difficulty ("Nakano Underground Ruins", not
# "... (Bronze)"); the game's chat says it, among its system messages: 'You have entered
# "Nakano Underground Ruins (Bronze)".' The chat window (GUI control 6) keeps its system lines
# in a list at +0x39C: a head {first, last} of doubly linked nodes: u32 next, u32 prev, u32
# channel, u32 a running number, then the line (NUL-terminated Shift-JIS). (Found for 1.6's DPS
# meter; checked again 2026-12-05.) What it said is kept per map (Rooms), for when the line has
# scrolled out of the chat.

CHAT_CONTROL, SYSTEM_AT = 6, 0x39C
LINE_MAX, MOST_LINES = 200, 300
ENTERED = re.compile(r'^You have entered "(?P<name>.+)"\.?\s*$')
ROOMS_PATH = os.path.join(DATA_DIR, "dungeon_rooms.json")


class Entered:
    """The place the game last said you entered, from a client's chat (reading only)."""

    def __init__(self):
        self.newest = None         # the running number of the newest line looked at
        self.name = None

    def read(self, reads, mem):
        """The newest 'You have entered' name (None: none seen). Only lines new since the last
        call are looked at."""
        try:
            head = struct.unpack("<I", mem.read(reads.control(CHAT_CONTROL) + SYSTEM_AT, 4))[0]
            first, last = struct.unpack("<II", mem.read(head, 8))
        except Exception as e:
            log.debug("no chat system lines: %s", e)
            return self.name
        node, newest = last, None
        for _ in range(MOST_LINES):
            if not node or node == head:
                break
            try:
                _, prev, _, number = struct.unpack("<IIII", mem.read(node, 16))
            except Exception:
                break
            if newest is None:
                newest = number
                if number == self.newest:
                    return self.name             # (nothing new)
            if self.newest is not None and number <= self.newest and newest >= self.newest:
                break                            # (already looked at)
            try:
                text = mem.read(node + 16, LINE_MAX).split(b"\0", 1)[0].decode("cp932", "replace")
            except Exception:
                break
            hit = ENTERED.match(text)
            if hit:
                self.name = hit["name"].strip()
                break
            if node == first:
                break
            node = prev
        if newest is not None:
            self.newest = newest
        return self.name


class Rooms:
    """What the game said each map is ({zone // 100: "Nakano Underground Ruins (Bronze)"}), kept in
    dungeon_rooms.json."""

    def __init__(self, path=ROOMS_PATH):
        self.path = path
        try:
            with open(path, encoding="utf-8") as f:
                self.names = {int(k): v for k, v in json.load(f).items() if isinstance(v, str)}
        except FileNotFoundError:
            self.names = {}
        except Exception as e:
            log.warning("dungeon_rooms.json unreadable (%s); starting again", e)
            self.names = {}

    def get(self, zone):
        return self.names.get(zone // 100) if isinstance(zone, int) else None

    def learn(self, zone, name):
        if not isinstance(zone, int) or not name or self.names.get(zone // 100) == name:
            return
        self.names[zone // 100] = name
        try:
            atomic_write(self.path, json.dumps({str(k): v for k, v in sorted(self.names.items())},
                                               ensure_ascii=False, indent=0))
        except Exception as e:
            log.debug("dungeon_rooms.json not saved: %s", e)


def full_name(zone, room, said):
    """The dungeon's full name for room `zone` named `room` (the room table's): what the game
    said you entered (`said`), when it is that room's dungeon ("Nakano Underground Ruins (Bronze)"
    for "Nakano Underground Ruins"); else `room`."""
    if not room or not said or (area(zone) or 0) < DUNGEON_FROM:
        return room
    low, low_said = room.strip().lower(), said.strip().lower()
    return said.strip() if low_said.startswith(low) and len(low_said) > len(low) else room


def place_name(app, client, zone, room):
    """full_name() for `client` in `zone`, whose room table name is `room`: from what its chat says you
    entered (Entered), else what it said there before (Rooms), when that line has scrolled away."""
    if not room or (area(zone) or 0) < DUNGEON_FROM:
        return room
    entered = client.__dict__.setdefault("_entered", Entered())
    try:
        said = entered.read(client.reads, client.mem)
    except Exception as e:
        log.debug("%s: entered line not read: %s", client.label(), e)
        said = None
    full, rooms = full_name(zone, room, said), getattr(app, "dungeon_rooms", None)
    if rooms is not None:
        if full != room:
            rooms.learn(zone, full)
        else:
            full = full_name(zone, room, rooms.get(zone))
    return full


def other_names(app, zone):
    """The names of the other rooms on `zone`'s map, with the dungeon's difficulty."""
    names, rooms = getattr(app, "zone_names", None), getattr(app, "dungeon_rooms", None)
    if (area(zone) or 0) < DUNGEON_FROM or not hasattr(names, "others"):
        return []
    said = rooms.get(zone) if rooms is not None else None
    return [full_name(zone, o, said) for o in names.others(zone)]

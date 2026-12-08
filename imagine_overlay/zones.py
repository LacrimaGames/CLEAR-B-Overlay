"""Zone names, for the Dungeon Guide (guides/): which dungeon and floor your character is in.

The game's zone table (ZoneData) is encrypted on disk, but the client holds it decrypted in its
memory: one 1320-byte record per zone, starting with the zone's number (u32) and its name (36
bytes). Nothing static points at it, so it is found by looking through the client's memory once
for the record of the zone the character is in (its number, a name, and more records 1320 bytes
before and after it), then read whole. The names are kept in zone_names.json, so this is needed
only for a zone not seen before (or after a game update added zones). Reading only.

(Brought back from 1.9.0's DPS meter, which is gone: only the zone names and the dungeon list.)
"""
import ctypes
import ctypes.wintypes as W
import json
import logging
import os
import re
import struct
import threading
import time

from .storage import DATA_DIR, atomic_write

log = logging.getLogger("zones")
PATH = os.path.join(DATA_DIR, "zone_names.json")
RECORD = 1320
NAME = 36
MOST = 5000                   # records read at most (the table has about 950)
RETRY = 60                    # seconds before a lookup that found nothing is tried again
PROCESS_VM_READ, PROCESS_QUERY_INFORMATION = 0x0010, 0x0400
MEM_COMMIT, PAGE_GUARD, PAGE_NOACCESS = 0x1000, 0x100, 0x01
READABLE = 0x02 | 0x04 | 0x20 | 0x40          # PAGE_READONLY, READWRITE, EXECUTE_READ, EXECUTE_READWRITE
CHUNK = 1 << 22
PRINTABLE = re.compile(rb"[ -~]+\Z")


class _MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p), ("AllocationProtect", W.DWORD),
                ("PartitionId", W.WORD), ("RegionSize", ctypes.c_size_t), ("State", W.DWORD),
                ("Protect", W.DWORD), ("Type", W.DWORD)]


def _api():
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
    k32.VirtualQueryEx.restype = ctypes.c_size_t
    k32.VirtualQueryEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
    k32.ReadProcessMemory.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                      ctypes.POINTER(ctypes.c_size_t)]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    return k32


def _name(raw):
    """The record's name, or None if these bytes aren't one."""
    text = raw[:NAME].split(b"\0", 1)[0]
    return text.decode("latin-1") if text and PRINTABLE.match(text) else None


def parse(data, at):
    """{zone: name} of the table holding a record at offset `at` of `data`, or None if `at`
    isn't such a record (no records next to it)."""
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
    out, i = {}, start
    while (rec := record(i)) and len(out) < MOST:
        out[rec[0]] = rec[1]
        i += RECORD
    return out


def find_names(pid, zone):
    """Look through the client's memory for the zone table, by the record of `zone`; its
    {zone: name}, or None if not found."""
    k32 = _api()
    h = k32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
    if not h:
        return None
    try:
        pat, addr, mbi = struct.pack("<I", zone), 0, _MBI()
        while addr < 0x7FFF0000 and k32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
            base, size = mbi.BaseAddress or 0, mbi.RegionSize
            if mbi.State == MEM_COMMIT and mbi.Protect & READABLE and not mbi.Protect & PAGE_GUARD:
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
            addr = base + size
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
ALIASES = {"Masakado": "Mound of Masakado"}
# The dungeons to pick from in the guide maker (its "Floor of" rooms are Dark Babel's).
PICK = tuple(sorted({ALIASES.get(d.strip(), d.strip()) for d in DUNGEONS if d != "Floor of "}, key=str.lower))


class Names:
    """Zone names: from zone_names.json, and looked up in a client's memory (in the background,
    once per unknown zone and client) when a zone isn't in it."""

    def __init__(self, path=PATH):
        self.path = path
        self.names = self._load()
        self.looking = {}             # (pid, zone) -> when it was looked up (again after RETRY)
        self.lock = threading.Lock()

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            return {int(k): v for k, v in data.items() if isinstance(v, str)}
        except FileNotFoundError:
            return {}
        except Exception as e:
            log.warning("zone_names.json unreadable (%s); looking the names up again", e)
            return {}

    def of(self, pid, zone):
        """The zone's name, or None for now (then it is looked up in the background)."""
        if not isinstance(zone, int):
            return None
        name = self.names.get(zone)
        if name is not None:
            return name
        with self.lock:
            tried = self.looking.get((pid, zone))
            if tried is not None and time.monotonic() - tried < RETRY:
                return None
            self.looking[(pid, zone)] = time.monotonic()
        threading.Thread(target=self._look, args=(pid, zone), daemon=True, name="zone names").start()
        return None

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
            data = {str(k): v for k, v in sorted(self.names.items())}
        try:
            atomic_write(self.path, json.dumps(data, ensure_ascii=False, indent=0))
        except Exception as e:
            log.debug("zone_names.json not saved: %s", e)
        log.debug("zone names read: %d", len(found))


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

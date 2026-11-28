"""Zone names, for the DPS meter's dungeon runs ("Shibuya Quartz (!)").

The game's zone table (ZoneData) is encrypted on disk, but the client holds it decrypted in its
memory: one 1320-byte record per zone, starting with the zone's number (u32) and its name (36
bytes). Nothing static points at it, so it is found by looking through the client's memory once
for the record of the zone the character is in (its number, a name, and more records 1320 bytes
before and after it), then read whole. The names are kept in zone_names.json, so this is needed
only for a zone not seen before (or after a game update added zones). Reading only.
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


def is_dungeon(zone, name):
    """Whether `zone` (named `name`) is one of a dungeon's rooms, by the list above."""
    a = area(zone)
    if a is None or a < DUNGEON_FROM or not name:
        return False
    if not name.strip("? "):
        return True               # a room whose name the game hides ("???": Masakado's first rooms)
    return a == DARK_BABEL or name.lower().startswith(tuple(d.lower() for d in DUNGEONS))


def place(zone, name):
    """The dungeon's name for the history: "Shibuya Quartz (!)", "Dark Babel (Floor of Malice)"."""
    if area(zone) == DARK_BABEL and name and not name.startswith("Dark Babel"):
        return f"Dark Babel ({name})"
    return name or ""


# A dungeon's rooms can be named apart from the dungeon (Mound of Masakado's last room is
# "Masakado"), and a run is named after a room when the game's "You have entered" message
# wasn't seen. Such a room name stands for its dungeon: built in where known, and learned
# when a run with the game's name passes the room (zone_aliases.json). A name seen in two
# dungeons ("Shibuya": Shibuya Quartz, Shibuya Metro) stands for neither (kept as null).
ALIASES_PATH = os.path.join(DATA_DIR, "zone_aliases.json")
BUILT_IN_ALIASES = {"Masakado": "Mound of Masakado"}
_aliases = None
_ambiguous = set()


def aliases():
    global _aliases
    if _aliases is None:
        _aliases = dict(BUILT_IN_ALIASES)
        _ambiguous.clear()
        try:
            with open(ALIASES_PATH, encoding="utf-8") as f:
                saved = json.load(f)
            _aliases.update({k: v for k, v in saved.items() if isinstance(k, str) and isinstance(v, str)})
            _ambiguous.update(k for k, v in saved.items() if isinstance(k, str) and v is None)
            for k in _ambiguous:
                _aliases.pop(k, None)
        except FileNotFoundError:
            pass
        except Exception as e:
            log.warning("zone_aliases.json unreadable (%s); using the built-in ones", e)
    return _aliases


def canonical(name):
    """The dungeon a run's name stands for ("Masakado" -> "Mound of Masakado")."""
    return aliases().get(name, name) if name else name


def learn_alias(room, dungeon):
    """A run the game named `dungeon` passed a room the zone table names `room`: when that room
    name is part of the dungeon's name (not a floor or boss of its own), it stands for it."""
    if not room or not dungeon or room == dungeon or not room.strip("? "):
        return False
    words = set(dungeon.lower().replace("(", " ").replace(")", " ").split())
    if not set(room.lower().replace("(", " ").replace(")", " ").split()) <= words:
        return False
    known = aliases().get(room)
    if known == dungeon or room in _ambiguous or room in BUILT_IN_ALIASES:
        return False
    if known is not None:                 # part of two dungeons' names: it stands for neither
        del _aliases[room]
        _ambiguous.add(room)
        log.info("zone name %r is part of %r and %r: not used for either", room, known, dungeon)
    else:
        _aliases[room] = dungeon
        log.info("zone name %r stands for %r", room, dungeon)
    saved = {k: v for k, v in _aliases.items() if BUILT_IN_ALIASES.get(k) != v}
    saved.update({k: None for k in _ambiguous})
    try:
        atomic_write(ALIASES_PATH, json.dumps(saved, ensure_ascii=False, indent=0))
    except Exception as e:
        log.debug("zone_aliases.json not saved: %s", e)
    return known is None


def short(name):
    """The dungeon's name for the meter: with a tag, its first word and the tag ("Shibuya (!)"
    for "Shibuya Quartz (!)"); without one, the whole name ("Mound of Masakado")."""
    if not name:
        return ""
    if name.startswith("Dark Babel ("):
        return name[len("Dark Babel ("):-1]          # its floor: "Floor of Malice"
    head, _, tag = name.partition("(")
    if not tag:
        return name.strip()
    words = head.split()
    first = words[0] if words else head.strip()
    return f"{first} ({tag}"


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

"""Gear durability: every item in the inventory that has a durability, with its current and
maximum durability and its name.

What the game keeps (reading only):

- Each item in the inventory has a record: inventory slot (u32), a u32 that is often 0 (not on every client), the slot again, the item
  number (u32), its instance number, ..., at +24 the count, at +30 the current durability in
  thousandths (u16; 21998 is 21.998, shown in game as 21), at +32 the maximum durability (u16;
  what repair kits win back). Items without durability have 0 there.
- An item's name: its number directly followed by the name, twice (two 36-byte fields), with 16 zero bytes before it,
  somewhere in the client's memory.

The bundle's inventory reader reads each item's record (from its slot number on); the tracker
lets it, and notes where: the durability is read from those records, every refresh, with no
search. Names come from IMAGINATION's item table; one it doesn't have is found by looking
through the client's memory once (in the background, paced, one client at a time) and kept in
gear_names.json.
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
from dataclasses import dataclass

from .storage import DATA_DIR, atomic_write

log = logging.getLogger("gear")
NAMES_PATH = os.path.join(DATA_DIR, "gear_names.json")
OLD_NAMES_PATH = os.path.join(DATA_DIR, "item_names.json")   # before 1.6.2: could hold a skill's name
CUR_AT, MAX_AT = 30, 32            # in an item record
EXPIRES_AT = 52                    # in an item record: when it expires (Unix time, u32; 0: never)
MOST_MAX = 200                     # a maximum durability above this isn't one
AMMO_ITEMS = range(2700, 2800)     # what goes in the Ammo slot (bullets, shells, attack books,
                                   # grimoires): not gear, its "durability" isn't one


def is_ammo(item):
    return item in AMMO_ITEMS


@dataclass
class Ammo:
    """Something for the Ammo slot that expires (a cursed bullet, say)."""
    slot: int
    item: int
    name: str
    expires: int        # Unix time

    def left_text(self, now=None):
        left = self.expires - (time.time() if now is None else now)
        if left <= 0:
            return "expired"
        days = int(left // 86400)
        if days >= 1:
            return f"{days} day{'s' if days != 1 else ''} left"
        hours = int(left // 3600)
        return f"{hours} h left" if hours >= 1 else f"{max(1, int(left // 60))} min left"
ICON_NAME = re.compile(rb"[A-Z]\d\d_\d{4}[a-z]\Z")     # the item's icon file, not its name


@dataclass
class Gear:
    slot: int
    item: int
    name: str
    cur: float          # current durability (21.998)
    most: int           # maximum durability (30)

    @property
    def shown(self):
        """The current durability as the game shows it (rounded down)."""
        return int(self.cur)

    @property
    def fraction(self):
        return self.cur / self.most if self.most else 1.0


# ------------------------------------------------------------ thresholds

# (bracket, settings key, what the number means): a gear piece warns once its durability is at
# or below its bracket's number.
BRACKETS = [
    (15, "gear_warn_small"),     # low maximum (rings, up to 15)
    (25, "gear_warn_medium"),    # medium (around 20)
    (40, "gear_warn_upper"),     # upper medium (26 to 40)
    (None, "gear_warn_high"),    # high (41 and more)
]


def warn_at(most, settings):
    """The durability at or below which a piece with maximum `most` warns."""
    for top, key in BRACKETS:
        if top is None or most <= top:
            return settings[key]
    return 0


def low(gear, settings):
    """The pieces at or below their threshold, the worst (smallest share) first."""
    out = [g for g in gear if g.cur <= warn_at(g.most, settings)]
    return sorted(out, key=lambda g: g.fraction)


def overall(gear):
    """All the gear's durability as one percentage (all current over all maximum)."""
    total = sum(g.most for g in gear)
    return round(100 * sum(g.cur for g in gear) / total) if total else None


# ------------------------------------------------------------ looking through memory

class _MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p), ("AllocationProtect", W.DWORD),
                ("PartitionId", W.WORD), ("RegionSize", ctypes.c_size_t), ("State", W.DWORD),
                ("Protect", W.DWORD), ("Type", W.DWORD)]


CHUNK = 2 ** 20              # memory is read and searched in pieces this big ...
PAUSE = 0.003                # ... with this pause after each, so the app's window stays quick
OVERLAP = 128                # pieces overlap, so nothing is missed at their seams
SCAN_LOCK = threading.Lock()   # one search at a time, however many clients


ANY_SIZE = 1 << 32             # most_size for searches that stop at what they look for: every region


def _regions(pid, most_size=256 * 2 ** 20, skipped=None):
    """(region base, region size, piece base, piece bytes) of the client's readable memory, in
    pieces of CHUNK bytes. Pauses between pieces: the search runs beside the app's window.
    Regions over `most_size` bytes are left out (their sizes go in the list `skipped`)."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
    k32.VirtualQueryEx.restype = ctypes.c_size_t
    k32.VirtualQueryEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
    k32.ReadProcessMemory.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                      ctypes.POINTER(ctypes.c_size_t)]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    h = k32.OpenProcess(0x0410, False, pid)            # QUERY_INFORMATION | VM_READ
    if not h:
        return
    try:
        addr, mbi = 0, _MBI()
        buf, got = ctypes.create_string_buffer(CHUNK + OVERLAP), ctypes.c_size_t()
        while addr < 0xFFFF0000 and k32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
            base, size = mbi.BaseAddress or 0, mbi.RegionSize
            if size == 0:
                break
            readable = mbi.State == 0x1000 and mbi.Protect & 0x66 and not mbi.Protect & 0x100
            if readable and size > most_size and skipped is not None:
                skipped.append(size)
            if readable and size <= most_size:
                for off in range(0, size, CHUNK):
                    n = min(CHUNK + OVERLAP, size - off)
                    if k32.ReadProcessMemory(h, ctypes.c_void_p(base + off), buf, n, ctypes.byref(got)):
                        yield base, size, base + off, buf.raw[:got.value]
                    time.sleep(PAUSE)
            addr = base + size
    finally:
        k32.CloseHandle(h)


NAME_FIELD = 36                    # an item entry's name field; the name is stored twice, in two of them


GENDER_MARKS = ("♂".encode("cp932"), "♀".encode("cp932"))


def _same_name(name, again):
    """Whether an entry's second name field is its name again (perhaps with a ♂ or ♀, perhaps
    after a space): an item's. A skill's second field is its description."""
    rest = again[len(name):].strip(b" ") if again.startswith(name) else None
    return rest is not None and rest in (b"",) + GENDER_MARKS


def find_names(data, items):
    """{item: name} for the wanted item numbers found in `data`. An item's entry holds its name
    twice (two fields of NAME_FIELD bytes, the second perhaps with a ♂ or ♀); a skill with the
    same number has its name and then
    its description ("Close-Range Up", "Close-Range is increased..."), so it doesn't count."""
    out = {}
    for item in items:
        pat = struct.pack("<I", item)
        i = data.find(pat)
        while i != -1:
            if i >= 16 and data[i - 16:i] == bytes(16):
                raw = data[i + 4:i + 4 + NAME_FIELD].split(b"\0", 1)[0]
                again = data[i + 4 + NAME_FIELD:i + 4 + 2 * NAME_FIELD].split(b"\0", 1)[0]
                if (len(raw) >= 2 and _same_name(raw, again) and (raw[:1].isalpha() or raw[0] >= 0x80)
                        and not ICON_NAME.match(raw)):
                    try:
                        name = raw.decode("cp932")
                    except UnicodeDecodeError:
                        name = ""
                    if len(name) >= 2 and name.isprintable():
                        out[item] = name
                        break
            i = data.find(pat, i + 4)
    return out


def parse(raw):
    """(current, maximum) durability from an item record's bytes, or None without one."""
    cur = struct.unpack_from("<H", raw, CUR_AT)[0]
    most = raw[MAX_AT]       # one byte: the next one is something else (it isn't always 0)
    if not 0 < most <= MOST_MAX or cur > most * 1000:
        return None
    return cur / 1000, most


_KNOWN = []


def _known_names():
    """IMAGINATION's item table {"item number": name} ({} without the bundle)."""
    if not _KNOWN:
        try:
            from .bundle import routines
            _KNOWN.append(routines.ITEM_NAMES)
        except Exception as e:
            log.debug("no item names from the bundle: %s", e)
            _KNOWN.append({})
    return _KNOWN[0]


class Names:
    """Item names, kept in gear_names.json."""

    def __init__(self, path=NAMES_PATH):
        self.path = path
        if path == NAMES_PATH:
            try:
                os.remove(OLD_NAMES_PATH)     # found with a looser rule: read the names again
            except OSError:
                pass
        try:
            with open(path, encoding="utf-8") as f:
                self.names = {int(k): v for k, v in json.load(f).items() if isinstance(v, str)}
        except FileNotFoundError:
            self.names = {}
        except Exception as e:
            log.warning("gear_names.json unreadable (%s); reading the names again", e)
            self.names = {}
        self.lock = threading.Lock()

    def get(self, item):
        """The name found in the client (gear_names.json), else the bundle's item table's; None
        if neither has it (then the client's memory is searched for it)."""
        return self.names.get(item) or _known_names().get(str(item))

    def add(self, found):
        if not found:
            return
        with self.lock:
            self.names.update(found)
            data = {str(k): v for k, v in sorted(self.names.items())}
        try:
            atomic_write(self.path, json.dumps(data, ensure_ascii=False, indent=0))
        except Exception as e:
            log.debug("gear_names.json not saved: %s", e)


RECORD_READ = 20             # the inventory reader reads this much of a record, from +8


def _noting(mem, records):
    """Make `mem` (the tracker's own Memory) note in `records` where item records are read."""
    plain = mem.read

    def read(address, size, *rest):
        if size == RECORD_READ:
            records.append(address - 8)
        return plain(address, size, *rest)
    mem.read = read            # on the instance: the Memory's own helpers read through it too
    return mem


class Tracker:
    """One client's gear, read each refresh straight from its inventory records."""

    def __init__(self, names):
        self.names = names
        self.scanning = False
        self.searched = False       # the names search has finished (or wasn't needed)
        self.gave_up = set()        # names a search didn't find: not looked for again
        self.lock = threading.Lock()
        self.reads = None           # the bundle's reader, on its own Memory that notes record reads
        self.ammo = []              # the Ammo slot's things in the bag that expire (Ammo)

    def _scan(self, pid, items):
        """Look through the client's memory, in one pass, for the names of `items`."""
        names = {}
        numbers = {struct.pack("<I", i): i for i in items}
        name_re = re.compile(b"\x00{16}(" + b"|".join(re.escape(p) for p in numbers) + b")")
        started = time.monotonic()
        with SCAN_LOCK:
            try:
                for region, size, base, data in _regions(pid):
                    for m in name_re.finditer(data):
                        item = numbers[m.group(1)]
                        if item not in names:
                            names.update(find_names(data[m.start():m.start() + 120], [item]))
                    if len(names) == len(numbers):
                        break                          # all there: no need to look further
            except Exception as e:
                log.debug("gear name search failed: %s", e)
        self.names.add(names)
        with self.lock:
            self.gave_up |= {i for i in items if i not in names}
            self.scanning, self.searched = False, True
        log.info("gear: %s of %s names found in %.1f s", len(names), len(items), time.monotonic() - started)

    def read(self, client):
        """The gear with a durability."""
        if self.reads is None:
            from .bundle import memory as M, reads as RD
            self.noted = []
            self.reads = RD.Reads(_noting(M.Memory(client.pid), self.noted))
        self.noted.clear()
        try:
            inventory = self.reads.inventory() or {}
        except Exception:
            return []
        gear, ammo = [], []
        for address in list(self.noted):
            try:
                raw = client.mem.read(address, MAX_AT + 4)
            except Exception:
                continue
            slot, _, again, item = struct.unpack_from("<IIII", raw)     # (the 2nd is not always 0)
            if slot != again or inventory.get(slot, (None,))[0] != item:
                continue                                  # not an item record
            if is_ammo(item):                             # no durability; listed if it expires
                try:
                    expires = struct.unpack("<I", client.mem.read(address + EXPIRES_AT, 4))[0]
                except Exception:
                    continue
                if expires:
                    ammo.append(Ammo(slot, item, self.names.get(item) or f"Item {item}", expires))
                continue
            dur = parse(raw)
            if dur is not None:
                gear.append(Gear(slot, item, self.names.get(item) or f"Item {item}", dur[0], dur[1]))
        self.ammo = sorted(ammo, key=lambda a: a.expires)
        unnamed = sorted({g.item for g in gear + ammo if self.names.get(g.item) is None and g.item not in self.gave_up})
        if not unnamed:
            self.searched = True
        elif not self.scanning:
            self.scanning = True
            log.info("gear: looking for %s item names", len(unnamed))
            threading.Thread(target=self._scan, args=(client.pid, unnamed), daemon=True, name="gear names").start()
        return gear

"""Digitalize info: with the cursor on a demon in the game's DIGITALIZE SYSTEM window, a panel
right under that window, as wide as it, shows what the game's tooltip shows (it covers it): the
demon's name, family, alignment, level and Magnetite cost; and beside that the Digitalize mode
(Artisan, or Novice for a demon that isn't Mitama-fused), your level in the family, whether you can
digitalize with it or what's missing ("Needs Raptor Lv 5 (you: 4)"), the minutes your learned
assists add, your gear's Digitalize Duration % (read from what you wear; what's typed in Settings
when it can't be), whether your Beef Bowl is on (+100%), and how long it would last. Settings, Overlays
tab: "Show Digitalize info when pointing at a demon" (for all characters, on).

Reading only, it never clicks. Where things come from:

  the demon     the window's icons follow the COMP's order: icon i (ICON_STEP pixels apart, from
                ICON_X into the window) is COMP slot i; its type, through the game's demon table
                (reads.devil_data), gives its name, base demon, family, alignment (LAW at
                ALIGN_AT or below, CHAOS at ALIGN_AT or above, else NEUTRAL) and Mitama flag;
                its level is the COMP's
  your levels   the own character's progress object, as BABEL's demon_reader.rs (MegaTen Player
                Tools, by Rubito; MIT) finds it: a character record (vtable RECORD_VTABLE, +8
                flag 0x100) whose +24 is the progress object (vtable PROGRESS_VTABLE); at +128 a
                std::map {head, size} of family -> node +12 family (u8), +16 level (s8). Level 0:
                locked. The record is looked for once (a few seconds, in the background), then kept
  the time      3 minutes with a demon that isn't Mitama-fused (Novice mode, its family's level
                stops at 5), 6 with one that is (Artisan mode); the type's fusion options say
                which (0x08: Mitama). Plus the learned assists' minutes; then the Beef Bowl's
                +100% and the gear's % are added together, of all of it (seen in game: Novice 3 +
                1 min, gear +15%, bowl on: 4 x 2.15 = 8:36, the game's own timer 8:34-8:38)
  your assists  the 256-byte mask at progress +ASSISTS_AT (BABEL): bit n = assist n learned
  your gear     the bag's records (equip.read_bag: the pieces marked worn, each one's tarot, soul
                stone, special-effect item and durability) against digi-gear.json (BABEL's gear
                database): a piece's characteristics (of its special-effect item when fused), its
                appearance bonus, the complete sets, its tarot and soul stone; a broken piece's
                own effects don't count (as on the server). Read again every GEAR_EVERY seconds,
                in the panel's own Memory (as the Gear Swapper does)
  requirements  assets/megaten/digitalize.json (BABEL's Digitalize planner data, from the
                server's tables): each family's demons and the level each needs, what unlocks a
                family, which assists add minutes, and the special demons any one of a few
                family levels lets you take
"""
import ctypes
import ctypes.wintypes as W
import json
import logging
import os
import struct
import threading
import time
import tkinter as tk

from . import equip as E, theme as T
from .storage import asset
from .winutil import client_origin_and_size, hide_overlay, overlay_shown, overlay_style, show_overlay

log = logging.getLogger("digitalize")

DATA_PATH = asset(os.path.join("megaten", "digitalize.json"))
GEAR_PATH = asset(os.path.join("megaten", "digi-gear.json"))
GEAR_EVERY = 1.0          # seconds between reads of the worn gear
NO_ENCHANT = (0, 32767)   # an item record's tarot / soul stone number for none

# The DIGITALIZE SYSTEM window and its demon icons (watched on two clients, 2026-12-05)
WINDOW_CLASS, WINDOW_SIZE = 0x1719BDC, (385, 104)
ICON_CLASS = 0x174B1C4
ICON_X, ICON_Y, ICON_STEP, ICONS = 5, 66, 36, 10     # the first icon's place in the window, the gap, how many
TIP_BG, TIP_BORDER = "#0b2219", "#7d9a88"  # the game's tooltip's look
TIP_TEXT, TIP_FAINT, BOWL_COLOR = "#e8efe8", "#93a89a", "#e8b84a"
ALIGN_AT = 5000           # a demon's alignment value: LAW at -ALIGN_AT or below, CHAOS at ALIGN_AT or above

# Your Digitalize time
NOVICE, ARTISAN = 180, 360    # base seconds: a demon not Mitama-fused (Novice mode), a Mitama-fused one (Artisan)
NOVICE_CAP = 5                # Novice mode: the family's level stops here
MITAMA = 0x08                 # a demon type's fusion options: made by Mitama fusion
BOWL_STATUS, BOWL = 600, 100  # Beef Bowl: "Increases Digitalize duration by 100%" (added to the gear's %)

# The own character's progress (BABEL's demon_reader.rs)
RECORD_VTABLE, PROGRESS_VTABLE = 0x16CB8F4, 0x16CB964
LEVELS_AT = 128
ASSISTS_AT = 0x89         # the learned assists' mask (256 bytes, unaligned)
LEVELS_EVERY = 5.0        # seconds the levels are kept before they're read again
SCAN_AGAIN = 60.0         # seconds before a failed search for the record is tried again

_data = {}


def enabled(app):
    return bool(getattr(app, "settings", {}).get("digi_info", True))


def load(path=None):
    """The requirements (digitalize.json), read once: {"families": {...}, "special": {...}}."""
    path = path or DATA_PATH
    if path not in _data:
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data.get("families"), dict) or not isinstance(data.get("special"), dict):
                raise ValueError("no families or special demons")
        except (OSError, ValueError, AttributeError) as e:
            log.warning("digitalize.json not read: %s", e)
            data = {"families": {}, "special": {}}
        _data[path] = data
    return _data[path]


def load_gear(path=None):
    """The gear that adds Digitalize Duration (digi-gear.json), read once: {"special", "appearance",
    "sets", "enchants"} (tools/update_megaten_data.py says what each holds)."""
    path = path or GEAR_PATH
    if path not in _data:
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if not all(isinstance(data.get(k), t) for k, t in (("special", dict), ("appearance", dict),
                                                                ("sets", list), ("enchants", dict))):
                raise ValueError("not the gear table")
        except (OSError, ValueError, AttributeError) as e:
            log.warning("digi-gear.json not read: %s", e)
            data = None
        _data[path] = data
    return _data[path]


def gear_percent(pieces, data):
    """(the Digitalize Duration % the worn `pieces` add, [(%, condition)] the ones with a condition
    the panel can't check, as "needs Class 9 Pursuit": told, not counted). `pieces`: equip.Piece."""
    total, maybe = 0, []
    worn = {p.item for p in pieces}
    for p in pieces:
        total += data["appearance"].get(str(p.item), 0)
        if p.broken:
            continue
        total += data["special"].get(str(p.special if p.special > 0 else p.item), 0)
        for key, number in (("t", p.tarot), ("s", p.soul)):
            value = data["enchants"].get(f"{key}{number}") if number not in NO_ENCHANT else None
            if isinstance(value, int):
                total += value
            elif isinstance(value, list) and len(value) == 2:
                maybe.append((value[0], value[1]))
    for groups, value in data["sets"]:
        if all(any(i in worn for i in group) for group in groups):
            total += value
    return total, maybe


def family_name(data, family):
    f = data["families"].get(str(family))
    return f["name"] if f and f.get("name") else f"Family {family}"


# ------------------------------------------------------------------ what the box says

def info(demon, levels, data):
    """(title, [line]) for `demon` ({"name", "family", "base"}); a line is (text, kind), or
    ([(text, kind)], None) for words in different colours. Kind "ok" (green), "missing" (orange),
    "plain" or "faint". `levels`: {family: Digitalize level}, None while unreadable."""
    family, base = demon.get("family"), str(demon.get("base"))
    name = family_name(data, family)
    title = "DIGITALIZE  ·  " + name.upper()
    fam = data["families"].get(str(family))
    need = fam["demons"].get(base) if fam else None
    options = data["special"].get(base)
    lines = []
    if need is None and not options:
        return title, [("Not in the game's Digitalize lists", "faint")]
    if levels is None:
        lines.append(("Your Digitalize levels can't be read yet", "faint"))
    have = lambda f: levels.get(int(f), 0) if levels is not None else None
    mine = have(family)
    if levels is not None and fam is not None:
        lines.append((f"{name} Lv {mine}", "plain") if mine else ([(f"{name} ", "plain"), ("locked", "missing")], None))
    can = levels is not None and (need is not None and mine >= need
                                  or any(have(f) >= lv for f, lv in options or ()))
    if can:
        lines.append(("Can digitalize", "ok"))
        return title, lines
    if levels is not None and fam is not None and not mine and fam.get("unlock"):
        lines.append(("Unlocks with:", "plain"))
        lines += [requirement(data, f, lv, have(f)) for f, lv in fam["unlock"]]
    if need is not None:
        lines.append(requirement(data, family, need, mine, "Needs "))
    if options:
        lines.append(("Or any one of:" if need is not None else "Needs any one of:", "plain"))
        lines += [requirement(data, f, lv, have(f)) for f, lv in options]
    return title, lines


def requirement(data, family, level, have, lead="  "):
    """("Needs Raptor Lv 5 (you: 4)", kind): green once reached, orange while not."""
    text = f"{lead}{family_name(data, family)} Lv {level}"
    if have is None:
        return text, "plain"
    return text + (f" (you: {have})" + ("  ✓" if have >= level else "")), ("ok" if have >= level else "missing")


# ------------------------------------------------------------------ the demon under the cursor

def _class_of(text):
    import re
    m = re.search(r"class (0x[0-9a-f]+)", str(text))
    return int(m.group(1), 16) if m else None


def slot_at(gui):
    """(COMP slot, (x, y, w, h) of the icon, (x, y, w, h) of the window), in the game window, of
    the demon icon under the cursor in the DIGITALIZE SYSTEM window, else None."""
    icon = gui.hovered()
    if not icon or _class_of(gui.describe(icon)) != ICON_CLASS:
        return None
    window = gui.window_at_cursor()
    if not window or _class_of(gui.describe(window)) != WINDOW_CLASS:
        return None
    (wx, wy, ww, wh), _ = gui.geometry(window)
    (x, y, w, h), _ = gui.geometry(icon)
    found = slot_from(x - wx, y - wy, (ww, wh), (x, y, w, h))
    return found + ((wx, wy, ww, wh),) if found else None


def slot_from(dx, dy, window_size, rect):
    """The slot of an icon `dx`, `dy` into a window of `window_size` (None if it isn't one of
    the demon icons), with the icon's `rect`."""
    if tuple(window_size) != WINDOW_SIZE or dy != ICON_Y:
        return None
    slot, off = divmod(dx - ICON_X, ICON_STEP)
    return (slot, rect) if off == 0 and 0 <= slot < ICONS else None


def alignment(value):
    """The game's word for a demon's alignment value (-10000 to 10000)."""
    return "LAW" if value <= -ALIGN_AT else "CHAOS" if value >= ALIGN_AT else "NEUTRAL"


class Demons:
    """The game's demon table by type: {"name", "base", "family", "mitama", "alignment"}, read once
    (the same in every client)."""
    by_type = None

    @classmethod
    def of(cls, reads, demon_type):
        if cls.by_type is None:
            table = {}
            for row in reads.devil_data() or ():
                try:
                    name = bytes(row[1]).decode("cp932", "replace")
                    table.setdefault(int(row[0]), {"name": name, "base": int(row[2]), "family": int(row[6]),
                                                   "mitama": bool(int(row[5]) & MITAMA),
                                                   "alignment": alignment(int(row[7]))})
                except (TypeError, ValueError, IndexError):
                    continue
            if not table:
                return None
            cls.by_type = table
            log.info("demon table read: %s types", len(table))
        return cls.by_type.get(int(demon_type))


# ------------------------------------------------------------------ your levels

class _MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p), ("AllocationProtect", W.DWORD),
                ("PartitionId", W.WORD), ("RegionSize", ctypes.c_size_t), ("State", W.DWORD),
                ("Protect", W.DWORD), ("Type", W.DWORD)]


def find_records(pid):
    """The client's character records that have a progress object (BABEL's search), read-only
    through a handle of its own."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
    k32.VirtualQueryEx.restype = ctypes.c_size_t
    k32.VirtualQueryEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
    k32.ReadProcessMemory.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                      ctypes.POINTER(ctypes.c_size_t)]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    h = k32.OpenProcess(0x0010 | 0x0400, False, pid)       # PROCESS_VM_READ | PROCESS_QUERY_INFORMATION
    if not h:
        return []

    def read(address, n):
        buf, got = ctypes.create_string_buffer(n), ctypes.c_size_t()
        if not k32.ReadProcessMemory(h, ctypes.c_void_p(address), buf, n, ctypes.byref(got)):
            return None
        return buf.raw[:got.value]

    found, needle = [], struct.pack("<I", RECORD_VTABLE)
    try:
        addr, mbi = 0x02000000, _MBI()
        while addr < 0x7FFF0000 and k32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
            base, size = mbi.BaseAddress or 0, mbi.RegionSize
            if mbi.State == 0x1000 and mbi.Protect & 0x66 and not mbi.Protect & 0x100 and size < 0x10000000:
                for off in range(0, size, 1 << 22):
                    data = read(base + off, min(1 << 22, size - off))
                    if not data:
                        continue
                    i = data.find(needle)
                    while i != -1:
                        if i % 4 == 0 and i + 28 <= len(data):
                            flags, progress = struct.unpack_from("<I", data, i + 8)[0], struct.unpack_from("<I", data, i + 24)[0]
                            if flags & 0x100 and progress > 0x10000:
                                head = read(progress, 4)
                                if head and struct.unpack("<I", head)[0] == PROGRESS_VTABLE:
                                    found.append(base + off + i)
                        i = data.find(needle, i + 1)
            addr = base + size
    finally:
        k32.CloseHandle(h)
    return found


def read_levels(read, progress):
    """{family: level} from the progress object at `progress` (`read(address, n)` -> bytes), or
    None if the map isn't whole or doesn't look like it."""
    b = read(progress + LEVELS_AT, 8)
    head, size = struct.unpack("<Ii", b)
    if head < 0x10000 or not 0 < size <= 256:
        return None
    levels, seen = {}, set()
    stack = [struct.unpack("<I", read(head + 4, 4))[0]]
    while stack:
        n = stack.pop()
        if n < 0x10000 or n == head or n in seen:
            continue
        if len(seen) > size:
            return None
        seen.add(n)
        nb = read(n, 24)
        family, level = nb[12], struct.unpack_from("<b", nb, 16)[0]
        if not 0 <= level <= 15:
            return None                       # not that map: don't guess
        if family:
            levels[family] = level
        stack += [struct.unpack_from("<I", nb, 0)[0], struct.unpack_from("<I", nb, 8)[0]]
    return levels if len(seen) == size else None


def read_assists(mask):
    """The assists learned: a 256-byte mask, bit n = assist n (BABEL's checks: ids stop at 648,
    36 families x 18, and no level has both of its two choices). None if it doesn't look right."""
    bit = lambda n: bool(mask[n // 8] & (1 << (n % 8)))
    if len(mask) < 256 or bit(0) or any(mask[82:256]) or mask[81] & 0xFE:
        return None
    for family in range(1, 37):                # a level offers assists family + 72k and family + 72k + 36
        for k in range(9):
            if bit(family + 72 * k) and bit(family + 72 * k + 36):
                return None
    return {n for n in range(1, 649) if bit(n)}


class Levels:
    """One client's Digitalize levels and learned assists: the record looked for once in the
    background, these read from it (kept LEVELS_EVERY seconds)."""

    def __init__(self, pid, mem):
        self.pid, self.mem = pid, mem
        self.record = None
        self.searching = False
        self.search_at = -SCAN_AGAIN
        self.levels, self.read_at = None, -LEVELS_EVERY
        self.assists = None       # {assist}, None while unreadable

    def _read(self, address, n):
        return bytes(self.mem.read(address, n))

    def _search(self):
        try:
            found = find_records(self.pid)
            self.record = found[0] if found else None
            log.info("pid %s: character progress %s", self.pid, "found" if found else "not found")
        except Exception as e:
            log.warning("pid %s: looking for the character progress failed: %s", self.pid, e)
        finally:
            self.searching = False

    def start(self, now=None):
        """Look for the record in the background (if not found, nor looked for lately)."""
        now = time.monotonic() if now is None else now
        if self.record is None and not self.searching and now - self.search_at >= SCAN_AGAIN:
            self.searching, self.search_at = True, now
            threading.Thread(target=self._search, name="digitalize levels", daemon=True).start()

    def get(self, now=None):
        """{family: level}, or None while not known."""
        now = time.monotonic() if now is None else now
        if now - self.read_at < LEVELS_EVERY:
            return self.levels
        self.read_at = now
        record = self.record
        if record is None:
            self.start(now)
            return None
        try:
            if struct.unpack("<I", self._read(record, 4))[0] != RECORD_VTABLE:
                raise ValueError("the record moved")
            progress = struct.unpack("<I", self._read(record + 24, 4))[0]
            if struct.unpack("<I", self._read(progress, 4))[0] != PROGRESS_VTABLE:
                raise ValueError("no progress object")
            self.levels = read_levels(self._read, progress)
            self.assists = read_assists(self._read(progress + ASSISTS_AT, 256))
        except Exception as e:
            log.info("pid %s: Digitalize levels not read (%s): looking again", self.pid, e)
            self.record, self.levels, self.assists = None, None, None
            self.search_at = -SCAN_AGAIN
            self.start(now)
        return self.levels


# ------------------------------------------------------------------ the box

def time_minutes(data, family, assists):
    """The minutes the learned assists add to a Digitalize with a demon of `family` (None when
    the assists can't be read)."""
    if assists is None:
        return None
    fam = data["families"].get(str(family)) or {}
    return sum(m for a, m in (fam.get("time") or {}).items() if int(a) in assists)


def time_text(seconds):
    m, s = divmod(int(round(seconds)), 60)
    return f"{m} min" + (f" {s} s" if s else "")


def mode(mitama):
    """The Digitalize mode with a demon: Artisan if it is Mitama-fused, else Novice."""
    return "Artisan" if mitama else f"Novice · Lv up to {NOVICE_CAP}"


def time_lines(minutes, bowl_left, mitama, now_wall=None, gear=0, typed=False, maybe=()):
    """The panel's time lines: the assists' minutes, the gear's Digitalize Duration (`gear` %:
    read from the worn gear, or `typed` in Settings; `maybe`: [(%, condition)] not counted), the Beef Bowl (on: its seconds left; None: off), and how long a Digitalize
    lasts (kind "time"): the base (ARTISAN with a Mitama-fused demon, else NOVICE) plus the
    assists, times 1 + the bowl's BOWL % + the gear's % (added, not multiplied: seen in game).
    `minutes`: None while unread."""
    lines = []
    if minutes:
        lines.append((f"Assists +{minutes} min", "plain"))
    if gear:
        lines.append((f"Gear +{gear}%" + (" (from Settings)" if typed else ""), "plain"))
    for value, condition in maybe:
        lines.append((f"Not counted: +{value}% ({condition})", "faint"))
    if bowl_left:
        ends = (time.time() if now_wall is None else now_wall) + bowl_left + 30      # (to the nearest minute)
        lines.append((f"Beef Bowl +{BOWL}% · until {time.strftime('%H:%M', time.localtime(ends))}", "bowl"))
    else:
        lines.append(("Beef Bowl: off", "faint"))
    if minutes is not None:
        base = ARTISAN if mitama else NOVICE
        lines.append(("⏱ " + time_text((base + minutes * 60) * (1 + ((BOWL if bowl_left else 0) + gear) / 100)),
                      "time"))
    return lines


def _effect(effects, sid):
    return effects.get(str(sid), effects.get(sid)) if effects else None


class DigiInfo:
    """The box, for one client's overlays (buffs/overlay.py calls tick() and hide())."""

    def __init__(self, overlay):
        self.overlay, self.app = overlay, overlay.app
        self.levels = None
        self.top = None
        self.shown = None             # what the panel shows
        self.fonts = {}
        self.gear, self.gear_at = None, 0.0   # _gear's last read (None: none, or not readable)
        self.own = None               # (Memory, Reads) for reading the bag

    def _levels(self):
        if self.levels is None:
            client = self.overlay.client
            self.levels = Levels(client.pid, client.mem)
        return self.levels

    def _effects(self):
        """({status: stacks}, {status: seconds left}, when read) of your own effects, or None."""
        return getattr(self.overlay, "effects", None)

    def tick(self):
        if not enabled(self.app):
            self.hide()
            return
        client = self.overlay.client
        gui = getattr(client, "gui", None)
        if gui is None:
            return
        levels = self._levels()
        levels.start()
        try:
            at = slot_at(gui)
            demon = entry = None
            if at is not None:
                entry = (client.reads.comp() or {}).get(at[0])
                demon = Demons.of(client.reads, entry["type"]) if entry else None
        except Exception as e:
            log.debug("%s: Digitalize window not read: %s", client.label(), e)
            demon = None
        if demon is None:
            self.hide()
            return
        data = load()
        left = [("Family", family_name(data, demon["family"])), ("Alignment", demon.get("alignment", "")),
                ("Level", str(entry.get("level", "")))]
        _, lines = info(demon, levels.get(), data)
        if lines and lines[0][0] != "Not in the game's Digitalize lists":
            fx = self._effects()
            bowl = _effect(fx[1], BOWL_STATUS) if fx and _effect(fx[0], BOWL_STATUS) is not None else None
            gear, typed, maybe = self._gear()
            lines = lines + time_lines(time_minutes(data, demon["family"], levels.assists), bowl,
                                       demon.get("mitama", True), gear=gear, typed=typed, maybe=maybe)
        wx, wy, ww, wh = at[2]
        ox, oy, _, _ = client_origin_and_size(client.hwnd)
        self.show(demon["name"], left, mode(demon.get("mitama", True)), lines, ox + wx, oy + wy + wh, ww)

    def _gear(self, now=None):
        """(the Digitalize Duration % the worn gear adds, whether it is the one typed in Settings,
        [(%, condition)] not counted). Read from the gear every GEAR_EVERY seconds; what's typed
        when it can't be (no table, the bag's records not read)."""
        now = time.monotonic() if now is None else now
        if self.gear is None or now - self.gear_at >= GEAR_EVERY:
            self.gear_at = now
            try:
                self.gear = self._read_gear()
            except Exception as e:
                log.debug("%s: worn gear not read: %s", self.overlay.client.label(), e)
                self.gear = None
        if self.gear is not None:
            return self.gear[0], False, self.gear[1]
        characters = (getattr(self.app, "settings", None) or {}).get("characters") or {}
        value = (characters.get(getattr(self.overlay.client, "name", None)) or {}).get("digi_gear", 0)
        return (value if type(value) is int and value > 0 else 0), True, []

    def _read_gear(self):
        """gear_percent of the pieces marked worn, or None if the table or the marks can't be had."""
        data = load_gear()
        bag = self._bag()
        if data is None or not bag or E.marked(bag) is None:
            return None
        return gear_percent([p for p in bag.values() if p.worn], data)

    def _bag(self):
        """The bag (equip.read_bag), in the panel's own Memory (the client's is used elsewhere)."""
        from .bundle import memory as M, reads as RD
        if self.own is None:
            mem = M.Memory(self.overlay.client.pid)
            self.own = (mem, RD.Reads(mem))
        return E.read_bag(self.own[1], self.own[0])

    def _font(self, size, bold=False):
        key = (size, bold)
        if key not in self.fonts:
            self.fonts[key] = T.Font(family="Segoe UI", size=size, weight="bold" if bold else "normal")
        return self.fonts[key]

    def show(self, name, left, mode_text, lines, x, y, width):
        """The panel at screen (x, y), `width` wide (the Digitalize window's): the demon on the
        left (its name, then [(label, value)]), the Digitalize part on the right (the mode, lines)."""
        from .overlays import floating as F
        c = F.COLORS
        if self.top is None:
            self.top = tk.Toplevel(self.app.root, bg=TIP_BORDER)
            self.top.title("CLEAR-B Overlay: Digitalize info")
            self.top.overrideredirect(True)
            self.top.attributes("-topmost", True)
            self.body = tk.Frame(self.top, bg=TIP_BG)
            self.body.pack(padx=1, pady=1, fill="both", expand=True)
            hide_overlay(self.top, "digitalize info")
            self.shown = None
        content = (name, left, mode_text, lines)
        if self.shown != content:
            self.shown = content
            for child in self.body.winfo_children():
                child.destroy()
            colors = {"ok": c["weak"], "missing": c["null"], "plain": TIP_TEXT, "faint": TIP_FAINT,
                      "bowl": BOWL_COLOR, "time": TIP_TEXT}
            label = lambda parent, text, fg, font: tk.Label(parent, text=text, bg=TIP_BG, fg=fg, font=font,
                                                            bd=0, padx=0, pady=0)
            demon = tk.Frame(self.body, bg=TIP_BG, padx=10, pady=6)
            demon.pack(side="left", fill="y")
            label(demon, name, "#ffffff", self._font(11, True)).grid(row=0, column=0, columnspan=2, sticky="w",
                                                                    pady=(0, 3))
            for row, (key, value) in enumerate(left, 1):
                label(demon, key, TIP_FAINT, self._font(10)).grid(row=row, column=0, sticky="w", padx=(0, 14))
                label(demon, value, TIP_TEXT, self._font(10)).grid(row=row, column=1, sticky="w")
            tk.Frame(self.body, bg=TIP_BORDER, width=1).pack(side="left", fill="y", pady=6)
            digi = tk.Frame(self.body, bg=TIP_BG, padx=10, pady=6)
            digi.pack(side="left", fill="both", expand=True)
            head = tk.Frame(digi, bg=TIP_BG)
            head.pack(fill="x", pady=(0, 2))
            label(head, "DIGITALIZE", TIP_FAINT, self._font(8, True)).pack(side="left")
            label(head, mode_text, TIP_FAINT, self._font(8)).pack(side="right")
            for text, kind in lines:
                row = tk.Frame(digi, bg=TIP_BG)
                row.pack(anchor="w", pady=(3, 0) if kind == "time" else 0)
                for words, how in (text if kind is None else [(text, kind)]):
                    label(row, words, colors.get(how, TIP_TEXT),
                          self._font(13, True) if how == "time" else self._font(9)).pack(side="left")
        self.top.update_idletasks()
        sw, sh = self.top.winfo_screenwidth(), self.top.winfo_screenheight()
        tw, th = max(int(width), self.top.winfo_reqwidth()), self.top.winfo_reqheight()
        self.top.geometry(f"{tw}x{th}+{int(max(0, min(x, sw - tw)))}+{int(max(0, min(y, sh - th)))}")
        if not overlay_shown(self.top):
            show_overlay(self.top, "digitalize info")
            overlay_style(self.top, click_through=True)
        self.top.lift()

    def hide(self):
        if self.top is not None and overlay_shown(self.top):
            hide_overlay(self.top, "digitalize info")

    def close(self):
        if self.top is not None:
            try:
                self.top.destroy()
            except tk.TclError:
                pass
            self.top = None

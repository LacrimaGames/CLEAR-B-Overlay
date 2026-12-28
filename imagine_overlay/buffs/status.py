"""Buffs: the game's status effect names, what each buff does, how long it lasts, and which
watched buffs are running low or missing.

Names come from the client's own status table (CStatusData), which the game decrypts into
memory at start-up: a table object at a fixed global, with its record count and records just
before it, each record 444 bytes (u32 ID, Shift-JIS name[36], description[260], u16 icon,
u16 sort number, ...). Active effects and their seconds left come from the bundle
(Game.character_effects() and Game.partner_data()).

The game sends only the time left, never a buff's full duration, so durations are learned:
when a buff appears or is refreshed while the overlay runs, its time left is its full length.
Learned durations are kept in durations.json.
"""
import json
import logging
import math
import os
import re
import struct
import time
from dataclasses import dataclass

from ..storage import DATA_DIR, atomic_write
from .presets import BUNDLES, BUNDLE_BASE, ENEMY, MERGE_BASE, MERGED, Bundle, pick

log = logging.getLogger("buffs")

# ---------------------------------------------------------------- the status table

STATUS_TABLE_GLOBAL = 0x87DF90C       # -> the table object (ImagineClient.exe's one known build)
STATUS_FORMAT = b"; MiCStatusData"    # the object's format text, at +8
RECORD_SIZE = 444
TABLE_CACHE = os.path.join(DATA_DIR, "status_table.json")


@dataclass(frozen=True)
class Status:
    id: int
    name: str
    description: str
    icon: int
    sort: int

    @property
    def group(self):
        return group_of(self)


def _text(raw):
    return raw.split(b"\0", 1)[0].decode("cp932", "replace").strip()


def read_status_table(m, where=None):
    """{status ID: Status} from a client's memory (`m`: the bundle's memory.Memory). `where`:
    (records, count) found by find_status_table(), when the usual place doesn't hold it."""
    u32 = lambda a: struct.unpack("<I", m.read(a, 4))[0]
    if where is not None:
        records, count = where
    else:
        obj = u32(STATUS_TABLE_GLOBAL)
        if m.read(obj + 8, len(STATUS_FORMAT)) != STATUS_FORMAT:
            raise RuntimeError("The client’s status table is not at the expected location")
        if u32(obj - 0x24) != RECORD_SIZE:
            raise RuntimeError("The client’s status records have an unexpected size")
        records, count = u32(obj - 0x10), u32(obj - 0x0C)
    if not 0 < count < 50_000:
        raise RuntimeError(f"The client’s status table reports {count} records")
    data = m.read(records, count * RECORD_SIZE)
    if not looks_like_records(data, 3):
        raise RuntimeError("The client’s status records are malformed")
    table = {}
    for i in range(count):
        rec = data[i * RECORD_SIZE:(i + 1) * RECORD_SIZE]
        sid = struct.unpack_from("<I", rec, 0)[0]
        icon, sort = struct.unpack_from("<HH", rec, 300)
        name = _text(rec[4:40]) or f"Status {sid}"
        table[sid] = Status(sid, name, _text(rec[40:300]), icon, sort)
    return add_bundles(table)


def looks_like_records(data, n):
    """Whether `data` starts with `n` status records: rising IDs, each with a name that ends
    inside its field."""
    last = -1
    for i in range(n):
        rec = data[i * RECORD_SIZE:(i + 1) * RECORD_SIZE]
        if len(rec) < RECORD_SIZE:
            return False
        sid = struct.unpack_from("<I", rec, 0)[0]
        name = rec[4:40]
        if sid <= last or sid > 10_000_000 or b"\0" not in name or not name.split(b"\0", 1)[0]:
            return False
        last = sid
    return True


# Where the usual place doesn't hold the table (some clients, some days): the game keeps a
# small description of each table it loaded: ..., the records, their count, four more words,
# then the record size. That is looked for once in the client's memory (in the background).
DESCRIPTION_SIZE_AT = 0x1C            # the record size, after the records pointer


def find_status_table(pid, m):
    """(records, count) of the client's status table, found by looking through its memory;
    None if not found. Slow (half a minute): run it in the background."""
    from ..gear import CHUNK, SCAN_LOCK, _regions
    size = struct.pack("<I", RECORD_SIZE)
    with SCAN_LOCK:
        for region, region_size, base, data in _regions(pid):
            i = data.find(size, DESCRIPTION_SIZE_AT)
            while i != -1 and i < CHUNK:
                if i % 4 == 0:
                    records, count = struct.unpack_from("<II", data, i - DESCRIPTION_SIZE_AT)
                    if 100 <= count < 50_000 and records % 4 == 0:
                        try:
                            if looks_like_records(m.read(records, 3 * RECORD_SIZE), 3):
                                return records, count
                        except Exception:
                            pass
                i = data.find(size, i + 4)
    return None


def merge_same_names(table):
    """Make every name the table has more than once one "any version" bundle (presets.MERGED),
    unless a bundle of presets.py already covers those statuses."""
    for bid in [bid for bid in BUNDLES if bid >= MERGE_BASE]:    # the table read before
        del BUNDLES[bid]
    MERGED.clear()
    written = [b.members for bid, b in BUNDLES.items() if bid < MERGE_BASE]
    by_name = {}
    for s in table.values():
        if s.id < BUNDLE_BASE and s.name and not s.name.startswith("Status "):
            by_name.setdefault(s.name, []).append(s)
    for name, group in by_name.items():
        ids = {s.id for s in group}
        if len(ids) < 2 or any(ids <= members for members in written):
            continue
        group.sort(key=lambda s: (s.sort, s.id))
        about = list(dict.fromkeys(s.description for s in group if s.description))
        description = about[0] if len(about) == 1 else \
            f"Tracks all {len(ids)} versions of {name} in the game." + (f" {about[0]}" if about else "")
        bid = MERGE_BASE + min(ids)
        BUNDLES[bid] = Bundle(name, (tuple(s.id for s in group),), description)
        MERGED.update({sid: bid for sid in ids})


def add_bundles(table):
    """`table` with the bundles (presets.BUNDLES, and one per name it has more than once) as
    statuses, shown with their first member's icon and grouped with it."""
    merge_same_names(table)
    for bid, bundle in BUNDLES.items():
        first = next((table[sid] for slot in bundle.slots for sid in slot if sid in table), None)
        table[bid] = Status(bid, bundle.name, bundle.description,
                            first.icon if first else 0, first.sort if first else 0)
    return table


def save_table_cache(table):
    """Keep the names for the buff picker, for when no client is open."""
    try:
        atomic_write(TABLE_CACHE, json.dumps([[s.id, s.name, s.description, s.icon, s.sort]
                                              for s in table.values() if s.id < BUNDLE_BASE],
                                             ensure_ascii=False))
    except OSError as e:
        log.warning("can't cache the status table: %s", e)


def load_table_cache():
    try:
        with open(TABLE_CACHE, encoding="utf-8") as f:
            return add_bundles({row[0]: Status(*row) for row in json.load(f) if row[0] < BUNDLE_BASE})
    except (OSError, ValueError, TypeError):
        return {}


# ---------------------------------------------------------------- groups

# Names that say clearly what a buff does win over the sort number.
KEYWORD_GROUPS = [
    ("limit break", "Limit Break"), ("lb cap", "Limit Break"),
    ("critical", "Critical"),
    ("movement speed", "Movement speed"), ("movespeed", "Movement speed"),
    ("experience", "Experience"),
    ("expertise", "Expertise"),
    ("max hp", "HP / MP"), ("max mp", "HP / MP"),
    ("digitaliz", "Digitalize"),
]

# The table's sort number keeps related effects together; these ranges are labelled by what
# the effects in them do.
SORT_GROUPS = [
    (1, 19, "Experience"), (20, 39, "Expertise"), (40, 49, "Movement speed"),
    (50, 79, "Damage dealt"), (80, 109, "Damage taken"), (120, 139, "HP / MP"),
    (140, 209, "Stats"), (210, 219, "Kaja buffs"), (220, 239, "Regeneration and skill costs"),
    (240, 269, "Special buffs"), (340, 359, "Imbuements and incense"),
    (400, 459, "Ailments and debuffs"), (500, 509, "Barriers"), (510, 649, "Resistances"),
    (700, 729, "Demon and partner"), (990, 999, "Digitalize"), (1000, 1019, "Permits and cards"),
    (1100, 1309, "Memberships and mounts"), (1400, 1439, "Food and fortune"),
    (1500, 1509, "Stealth"), (1600, 1649, "Cameos and disguises"),
    (1700, 1719, "Event chances"), (1720, 1739, "Limit Break"), (1740, 1799, "Event boosts"),
]


AILMENTS, ENEMY_ONLY = "Ailments and debuffs", "Enemy only"
# The enemy-only debuffs the presets know (bundles and their members), besides the statuses whose
# game description says "Enemy only."
ENEMY_IDS = {sid for e in ENEMY for sid in ((e, *BUNDLES[e].members) if e in BUNDLES else (e,))}


def ailments(table):
    """The status IDs of the "Ailments and debuffs" and "Enemy only" groups, in the game's own
    order (once a new character's target list; now only to take them off it again)."""
    found = [s for s in table.values() if (s.id < BUNDLE_BASE or s.id >= MERGE_BASE)
             and s.group in (AILMENTS, ENEMY_ONLY)]
    return [s.id for s in sorted(found, key=lambda s: (s.sort, s.id))]


# In a name, "down" is bad and "up" good, except for what is better lower (damage taken, costs).
BETTER_LOWER = ("taken", "cost", "cast", "cool", "delay")


def is_debuff(status):
    """Whether `status` harms who has it: an ailment, an enemy-only debuff, or a "... Down"."""
    if status is None:
        return False
    if status.group in (AILMENTS, ENEMY_ONLY):
        return True
    name = status.name.lower()
    flipped = any(word in name for word in BETTER_LOWER)
    if re.search(r"\bdown\b", name):
        return not flipped
    if re.search(r"\bup\b", name):
        return flipped
    return False


def group_of(status):
    if status.id in ENEMY_IDS or "enemy only" in status.description.lower() or \
            (status.id >= MERGE_BASE and status.id in BUNDLES and BUNDLES[status.id].members & ENEMY_IDS):
        return ENEMY_ONLY
    name = status.name.lower()
    for keyword, group in KEYWORD_GROUPS:
        if keyword in name:
            return group
    for lo, hi, group in SORT_GROUPS:
        if lo <= status.sort <= hi:
            return group
    return "Other"


# ---------------------------------------------------------------- durations

DURATIONS_PATH = os.path.join(DATA_DIR, "durations.json")
SAVE_EVERY = 5.0      # seconds between saves of newly learned durations
REFRESH_JUMP = 2.0    # time left growing by more than this means the buff was refreshed
EMPTY_READS_TO_BELIEVE = 4   # reads (2 s) before "every effect is gone" is taken as real


class Durations:
    """Full durations of buffs, in seconds, learned while playing."""

    def __init__(self):
        self.learned = {}
        try:
            with open(DURATIONS_PATH, encoding="utf-8") as f:
                saved = json.load(f)
            self.learned = {int(k): float(v) for k, v in saved.items()
                            if str(k).isdigit() and type(v) in (int, float) and 0 < v < math.inf}
        except (OSError, ValueError, AttributeError):
            pass
        self.dirty, self.saved_at = False, 0.0

    def full(self, sid):
        """The full duration of `sid`, or None if not known yet. A bundle's is its longest
        known member's."""
        known = self.learned.get(sid)
        if known or sid not in BUNDLES:
            return known
        return max((self.full(m) or 0 for m in BUNDLES[sid].members), default=0) or None

    def observe(self, sid, left, fresh):
        """Learn from a time left: a fresh or refreshed buff shows its full duration."""
        known = self.learned.get(sid)
        if fresh or (known is not None and left > known):
            value = float(math.ceil(left))
            if known is None or value > known:
                self.learned[sid] = value
                self.dirty = True
                log.info("learned: status %s lasts %ss", sid, int(value))

    def flush(self, force=False):
        if not self.dirty or (not force and time.monotonic() - self.saved_at < SAVE_EVERY):
            return
        try:
            atomic_write(DURATIONS_PATH, json.dumps({str(k): v for k, v in sorted(self.learned.items())}, indent=1))
            self.dirty, self.saved_at = False, time.monotonic()
        except OSError as e:
            log.warning("can't save durations: %s", e)


# ---------------------------------------------------------------- watched buffs

@dataclass
class Row:
    sid: int
    name: str
    left: float | None     # seconds; None for a buff without a timer, or a missing one
    full: float | None     # the full duration, if known
    state: str             # "ok", "warn", "critical", "untimed" or "missing"
    stacks: int = 1        # how many stacks the game counts (Grit...); 1 for a buff that doesn't stack

    @property
    def fraction(self):
        if self.state == "untimed":
            return 1.0
        if self.left is None or not self.full:
            return None
        return max(0.0, min(1.0, self.left / self.full))


def _count(effects, sid):
    """The stacks the game counts for status `sid` in {status ID: stacks}; at least 1."""
    n = effects.get(sid, effects.get(str(sid)))
    try:
        return max(1, int(n))
    except (TypeError, ValueError):
        return 1


def stacks_of(sid, effects):
    """The stack count shown for watched entry `sid`: its own, or for a bundle the lowest of its
    slots (each slot: the most stacks among its members that are on), as its time is the
    shortest of them. 1 when nothing stacks."""
    if sid not in BUNDLES:
        return _count(effects, sid)
    slots = [[m for m in slot if m in effects or str(m) in effects] for slot in BUNDLES[sid].slots]
    if not slots or not all(slots):
        return 1
    return min(max(_count(effects, m) for m in on) for on in slots)


class Tracker:
    """One target's (a character's, or its partner's) watched buffs, read after read."""

    def __init__(self, durations):
        self.durations = durations
        self.previous = None       # {status ID: seconds left or None} at the last read
        self.states = {}           # {status ID: last state}, for alerts on changes
        self.empty_reads = 0       # reads in a row with no effects at all, after some
        self.last = ([], [])

    def update(self, effects, effects_left, watch, table, warn_seconds, critical_seconds, short=None):
        """Rows for the watched buffs, most urgent first, and the alerts that just became due:
        [("low" | "ended", Row)]."""
        # Every effect gone at once can be a loading screen or zone change rather than all buffs
        # really ending: only believe it once it has lasted a few reads.
        if not effects and self.previous:
            self.empty_reads += 1
            if self.empty_reads < EMPTY_READS_TO_BELIEVE:
                return self.last[0], []
        else:
            self.empty_reads = 0
        current = {sid: effects_left.get(sid) for sid in effects}
        for sid, left in current.items():
            if left is None:
                continue
            if not self.previous:                # the first read, or after nothing at all (a
                fresh = False                    # login, a loading screen): maybe part way through
            else:
                before = self.previous.get(sid, "absent")
                fresh = before == "absent" or (before is not None and left > before + REFRESH_JUMP)
            self.durations.observe(sid, left, fresh)
        first_read, self.previous = self.previous is None, current
        # forget buffs no longer shown, so ticking one back on doesn't alert about the past
        self.states = {sid: state for sid, state in self.states.items() if sid in watch}

        rows, alerts = [], []
        for sid in watch:
            status = table.get(sid)
            name = status.name if status else f"Status {sid}"
            on = sid                       # the status that shows this entry's time
            if sid in BUNDLES:
                on = pick(BUNDLES[sid], current)
            if on not in current:
                row = Row(sid, name, None, self.durations.full(sid), "missing")
            elif current[on] is None:
                row = Row(sid, name, None, None, "untimed")
            else:
                left = current[on]
                full = self.durations.full(on)
                warn_at, critical_at = warn_seconds, critical_seconds
                if short is not None and full is not None and full <= short[2]:
                    warn_at, critical_at = short[0], short[1]       # (a short buff: its own levels)
                state = "critical" if left <= critical_at else "warn" if left <= warn_at else "ok"
                row = Row(sid, name, left, full, state)
            if row.state != "missing":
                row.stacks = stacks_of(sid, effects)
            before = self.states.get(sid)
            if not first_read and before != row.state:
                if row.state == "critical" and before in ("ok", "warn"):
                    alerts.append(("low", row))
                elif row.state == "missing" and before not in (None, "missing"):
                    alerts.append(("ended", row))
            self.states[sid] = row.state
            rows.append(row)
        # in the watched order (the quick settings', where it can be dragged); those that are
        # just on (no timer) last, below a line in the buff list
        place = {sid: i for i, sid in enumerate(watch)}
        rows.sort(key=lambda r: (r.state == "untimed", place.get(r.sid, len(place)), r.name))
        self.last = (rows, alerts)
        return rows, alerts


def time_text(seconds):
    """3d 4h, 11h 34m, 33:23, 0:48."""
    s = max(int(seconds), 0)
    if s >= 86400:
        return f"{s // 86400}d {s % 86400 // 3600}h"
    if s >= 3600:
        return f"{s // 3600}h {s % 3600 // 60}m"
    return f"{s // 60}:{s % 60:02d}"

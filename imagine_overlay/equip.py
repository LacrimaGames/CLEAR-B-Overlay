"""Quick equip: gear sets saved per character, put on with one click (Gear sets tab).

A set is the 15 gear slots' pieces (each piece by its own instance number, so a +3 isn't taken
for a +0). Equipping one: what's worn already is left alone; what's in the bag is double-clicked
(the game puts it on, and takes off what was in that slot); what's in a depository box (while
the depository is open) is first taken out: dragged onto the bag slot of what's worn in its gear
slot (the two swap places), or double-clicked out with nothing worn there - all of them first;
then the depository is closed (a double click while it's open only sends a piece back into its
box), the inventory opened, and they are double-clicked. What can't be had (in your bazaar, not found anywhere) is
skipped, and said. Every step waits for the game to show it done before the next. All of the
clicking goes through safety.py's EquipGame and EquipInput.

What the game keeps (reading only):

- Worn gear stays in the bag. The worn-gear list is a tree (std::map) keyed by the gear slot
  (0 to 14, GEAR_SLOTS); a node: left, parent, right, ..., the slot at +0x10, its value's type
  at +0x14 (VALUE_TYPE in most: one made later by equipping can hold another), the worn piece's
  instance number at +0x18. Nothing fixed points at it:
  it is found once per game session (find_worn_head: a paced pass through memory, in the
  background, from any value of that type holding one of the bag's pieces) and remembered while
  the game runs (finds.py).
- The bag's records: slot, a number, the slot again, the item number, the instance number,
  ..., the count (u16) at +24 (gear.py).
- A depository box's window: titled with the box's name; its 50 cells, left to right and top
  to bottom, are its slots. A box's contents are known once it was opened in this session.
"""
import logging
import struct
import threading
import time
from dataclasses import dataclass

from . import finds, pointer as P
from .gear import SCAN_LOCK, _known_names, _regions, parse as parse_durability

log = logging.getLogger("equip")

GEAR_SLOTS = ("Head", "License", "License", "Body", "Arms", "Underwear", "Feet", "COMP", "Ring",
              "Accessory", "Accessory", "Accessory", "Accessory", "Weapon", "Ammo")
VALUE_TYPE = 0x158EE68          # the worn-gear list's values' type (the game's own, fixed)
KEY_AT, TYPE_AT, INSTANCE_AT = 0x10, 0x14, 0x18
RECORD_ITEM, RECORD_INSTANCE, RECORD_COUNT = 12, 16, 24    # in a bag record
TAROT_AT, SOUL_AT = 38, 40      # in an item record: its tarot and soul stone (u16; 0: none)
# In an item record: the item whose special effects (characteristics) a piece carries, set on a
# fused piece (i32; -1: its own). BABEL's reader (client_reader.rs): the record's +48, from the item
# number on; a bag record starts 12 bytes before that.
SPECIAL_AT = 60
# In an item record: the item whose S2 (its stats) an SI'd piece carries (i32; -1: its own). Read
# from the game (seen on 7 pieces, checked on the game's enchantment page): the S3's is SPECIAL_AT.
STATS_AT = 56
# In an item record: 1 while the piece is worn (the game's E on it in the inventory), else 0 (seen
# on two characters: set on exactly the pieces of their worn-gear lists). It tells an old worn-gear
# list (left behind by re-entering the game: still readable, never updated) from the game's own.
WORN_MARK_AT = 28
MISMATCH_READS = 2              # reads in a row of a worn-gear list that disagrees with the marks: an old one
BAG_SLOTS = 50
MOST_SETS = 30
SEARCH_AGAIN = 30.0
STEP_WAIT = 4.0                 # seconds for the game to show a step done
BOX_LOAD_WAIT = 1.0             # seconds for an open box's items to show as the game's (else: as last seen)
CLOSE_WAIT = 90.0               # seconds for the user to close the item depository
# The game ignoring the double clicks that put pieces on (reported: Windows' input doesn't reach it
# as a double click on some PCs, as the teleporter's): a swap takes off what's worn in a slot, so
# nothing is taken out of a box while that's so (nothing you wear goes into a box with nothing put
# on instead).
NOT_PUT_ON = "the game did not equip it"
IGNORED_AFTER = 2               # put-ons in a row the game didn't do: its double clicks don't reach it
CLICKS_IGNORED = ("Could not remove the item: the game did not receive the double-click, so your gear was not "
                  "changed. Check the Windows double-click speed (Mouse settings) and any software that controls "
                  "the mouse (such as AnyDesk or mouse utilities), then try Equip Set again.")
STILL_IN_BAG = ("Could not equip the item because the game did not receive the double-click. The item is still "
                "in your inventory; double-click it manually.")
WORN, BAG, BOX, POSTED, MISSING = "worn", "bag", "box", "posted", "missing"
OPEN_DEPOSITORY = "Open the Item Depository"
OPEN_HOW = "Talk to the Item Depository NPC or use the Remote Item Depository skill."


@dataclass(frozen=True)
class Status:
    """How a run or the setup goes, for the gear sets bar's status strip: `kind` (RUNNING, NEEDS:
    waiting for the player, WAITING: not ready yet, DONE, FAILED), a short `title`, `detail`
    (lines apart by "\n"), step `step` of `steps` (0: none) and `count` of `total` (the progress
    bar; 0: none), `right`, a few words on the title's right, and `picture`, an asset shown at its
    left (ITEM_PICTURE: the game's ITEM button)."""
    kind: str
    title: str
    detail: str = ""
    step: int = 0
    steps: int = 0
    count: int = 0
    total: int = 0
    right: str = ""
    picture: str = ""

    def __str__(self):
        return self.title + (": " + self.detail.replace("\n", "; ") if self.detail else "")


RUNNING, NEEDS, WAITING, DONE, FAILED = "running", "needs", "waiting", "done", "failed"
# While your depository is being found in the game's memory: opening the inventory (the game's
# ITEM button) speeds it up (seen by players)
ITEM_PICTURE = "item-button.png"
ITEM_HINT = "Select ITEM in the in-game inventory to speed up the process."


# ---------------------------------------------------------------- reading

def walk_worn(mem, head):
    """{gear slot: instance} worn, from the list's head; None if it isn't (or no longer is) it."""
    root = struct.unpack("<I", mem.read(head + 4, 4))[0]
    out, keys, todo, seen = {}, set(), [root], {head}
    while todo:
        n = todo.pop()
        if n in seen or not n:
            continue
        seen.add(n)
        if len(seen) > len(GEAR_SLOTS) + 2:
            return None
        left, _, right = struct.unpack("<3I", mem.read(n, 12))
        key, _, instance = struct.unpack("<3I", mem.read(n + KEY_AT, 12))
        # (the value's type isn't the same in every entry: one made later, by equipping
        # something, can hold another; the gear slot and the tree's shape tell)
        if key >= len(GEAR_SLOTS) or key in keys:
            return None
        keys.add(key)
        if instance:                     # (0: nothing worn in that slot)
            out[key] = instance
        todo += [left, right]
    return out


def climb_to_head(mem, node):
    """From a node of the worn-gear list up to its head (the node whose parent's parent it is
    and which holds no value), or None."""
    n = node
    for _ in range(40):
        p = struct.unpack("<I", mem.read(n + 4, 4))[0]
        if not p:
            return None
        if struct.unpack("<I", mem.read(p + 4, 4))[0] == n:
            for head in (p, n):
                if struct.unpack("<I", mem.read(head + TYPE_AT, 4))[0] != VALUE_TYPE:
                    return head
            return None
        n = p
    return None


def find_worn_head(pid, mem, instances, exclude=(), marks=None):
    """Look through the client's memory for the worn-gear list, from a value of its type that
    holds one of `instances` (the bag's); its head, or None. Heads in `exclude` (lists left
    behind by re-entering the game: still there, never updated again) aren't taken, nor a list
    whose pieces aren't the ones the game marks worn (`marks`: marked())."""
    def taken(head):
        if head is None or head in exclude:
            return False
        got = walk_worn(mem, head)
        return bool(got) and agrees(got, marks)
    mark = struct.pack("<I", VALUE_TYPE)
    with SCAN_LOCK:
        for region, size, base, data in _regions(pid):
            i = data.find(mark)
            while i != -1:
                if i >= TYPE_AT and (base + i) % 4 == 0 and i + 8 <= len(data) and \
                        struct.unpack_from("<I", data, i + 4)[0] in instances:
                    try:
                        head = climb_to_head(mem, base + i - TYPE_AT)
                        if taken(head):
                            return head
                    except Exception:
                        pass
                i = data.find(mark, i + 4)
        # Not found by its values' usual type: some characters' lists hold another (every entry
        # made again by re-equipping, say). Looked for by the bag's instance numbers instead: a
        # node whose instance is one of them and whose key is a gear slot.
        numbers = [struct.pack("<I", i) for i in instances]
        for region, size, base, data in _regions(pid):
            for number in numbers:
                i = data.find(number)
                while i != -1:
                    at = i - INSTANCE_AT
                    if at >= 0 and (base + at) % 4 == 0 and \
                            struct.unpack_from("<I", data, at + KEY_AT)[0] < len(GEAR_SLOTS):
                        try:
                            head = climb_to_head(mem, base + at)
                            if taken(head):
                                return head
                        except Exception:
                            pass
                    i = data.find(number, i + 4)
    return None


@dataclass
class Piece:
    """A bag item: its bag slot, item number, instance number, count, tarot and soul stone,
    whether it is worn (the game's E on it: WORN_MARK_AT), the item whose characteristics it carries
    (-1: its own; SPECIAL_AT), whether it is broken (durability 0: it gives no bonuses) and the item
    whose stats (S2) it carries (-1: its own; STATS_AT)."""
    slot: int
    item: int
    instance: int
    count: int = 1
    tarot: int = 0
    soul: int = 0
    worn: bool = False
    special: int = -1
    broken: bool = False
    stats: int = -1


def marked(bag):
    """The instance numbers of the bag's pieces the game marks worn (its E), or None if that isn't
    known for every piece (a record not read)."""
    if any(not p.instance for p in bag.values()):
        return None
    return {p.instance for p in bag.values() if p.worn}


def agrees(worn, marks):
    """Whether a worn-gear list's pieces (`worn`: {gear slot: instance}) are the ones the game marks
    worn (`marks`: marked(); None: can't tell, taken as agreeing)."""
    return marks is None or set(worn.values()) == marks


def read_bag(reads, mem):
    """{bag slot: Piece}: the bundle's inventory reader, with its record reads noted on `mem`
    (its own Memory: the records' instance numbers aren't in what the reader returns)."""
    noted = []
    plain = mem.read

    def read(address, size, *rest):
        if size == 20:                   # (the reader reads a record from its +8: gear.py)
            noted.append(address - 8)
        return plain(address, size, *rest)
    mem.read = read
    try:
        held = reads.inventory() or {}
    finally:
        mem.read = plain
    out = {}
    for address in noted:
        raw = None
        for size in (SPECIAL_AT + 4, SOUL_AT + 2):
            try:
                raw = plain(address, size)
            except Exception:
                continue
            if raw is not None and len(raw) >= size:
                break
            raw = None
        if raw is None:
            continue
        slot, _, again, item, instance = struct.unpack_from("<5I", raw)
        if slot == again and slot in held and held[slot][0] == item:
            tarot, soul = struct.unpack_from("<2H", raw, TAROT_AT)
            special = struct.unpack_from("<i", raw, SPECIAL_AT)[0] if len(raw) >= SPECIAL_AT + 4 else -1
            stats = struct.unpack_from("<i", raw, STATS_AT)[0] if len(raw) >= STATS_AT + 4 else -1
            durability = parse_durability(raw)
            out[slot] = Piece(slot, item, instance, struct.unpack_from("<H", raw, RECORD_COUNT)[0] or 1,
                              tarot, soul, raw[WORN_MARK_AT] == 1, special,
                              durability is not None and int(durability[0]) == 0, stats)
    for slot, value in held.items():         # (a record not seen: still taken, never "free")
        if slot not in out:
            out[slot] = Piece(slot, value[0], 0, value[1] if len(value) > 1 else 1)
    return out


class Worn:
    """One client's worn gear: the list's head, found once per time in the game (remembered in
    finds.json), each read just walking it.

    Re-entering the game (the character's entity number changes; a zone change keeps it) makes
    the game a new list and leaves the old one behind: still readable, never updated again. So
    the list is looked for again then, and the old one isn't taken."""

    def __init__(self, client):
        self.client = client
        self.head = None
        self.looking = False
        self.looked_at = 0.0
        self.me = None                   # the character's entity number the list was found under
        self.stale = set()               # lists left behind by re-entering the game
        self.mismatch = 0                # reads in a row that disagreed with the game's worn marks

    def _me(self):
        try:
            return self.client.reads.me()
        except Exception:
            return None

    def _look(self, instances, me, marks=None):
        from .bundle import memory as M
        found, pid, m = None, self.client.pid, None
        stale = set(self.stale)
        try:
            m = M.Memory(pid)
            kept = finds.get(pid, "worn")
            try:
                got = walk_worn(m, kept) if isinstance(kept, int) and kept not in stale else None
                if got is not None and finds.get(pid, "worn_me") in (None, me) and agrees(got, marks):
                    found = kept             # (an empty list too: nothing worn just now)
            except Exception:
                pass
            if found is None:
                found = find_worn_head(pid, m, instances, stale, marks)
                if found is not None:
                    finds.put(pid, "worn", found)
                    finds.put(pid, "worn_me", me)
        except Exception as e:
            log.debug("%s: the worn-gear search failed: %s", self.client.label(), e)
        finally:
            if m is not None:
                try:
                    m.close()
                except Exception:
                    pass
        self.head, self.me, self.looking = found, me, False
        if found is None:
            self.looked_at = time.monotonic()
            # (the game may have made the new list where the old one was: the next look may
            # take any)
            self.stale.clear()
        log.info("%s: worn gear %s", self.client.label(), "found" if found else "not found")

    def none_found(self):
        """Whether a search ended without finding the list: nothing worn to find it by (the
        search needs a worn piece), or it isn't there."""
        return self.head is None and not self.looking and self.looked_at > 0

    def read(self, instances=(), marks=None):
        """{gear slot: instance}, or None while it isn't known (being looked for). `marks`: the
        pieces the game marks worn (marked()): a list that keeps disagreeing with them is an old
        one (re-entering the game without the entity number changing, or one kept from before the
        app started): looked for again, without it (reported: nothing shown worn, Save greyed out,
        and pieces worn taken for pieces in the bag)."""
        me = self._me()
        if self.head is not None and None not in (me, self.me) and me != self.me:
            log.info("%s: back in the game: worn gear looked for again", self.client.label())
            self.stale.add(self.head)
            self.head, self.me, self.looked_at = None, None, 0.0
        if self.head is not None and self.me is None:
            self.me = me                 # (found while the entity couldn't be read, or by a run)
        if self.head is not None:
            try:
                got = walk_worn(self.client.mem, self.head)
            except Exception:
                got = None
            if got is not None and not agrees(got, marks):
                self.mismatch = getattr(self, "mismatch", 0) + 1
                if self.mismatch < MISMATCH_READS:
                    return got               # (the game mid-change, maybe: once more first)
                log.info("%s: the worn gear read isn't what the game marks worn: looked for again",
                         self.client.label())
                self.stale.add(self.head)
                self.head, self.looked_at, got = None, 0.0, None
            if got is not None:
                self.mismatch = 0
                return got
            self.head = None
        if instances and not self.looking and time.monotonic() - self.looked_at >= SEARCH_AGAIN:
            self.looking = True
            threading.Thread(target=self._look, args=(set(instances), me, marks), daemon=True,
                             name="worn gear").start()
        return None


# ---------------------------------------------------------------- sets

# A set's icon on the gear sets bar: {key: (symbol, font, what it's called)}. Symbols from
# Windows' own fonts, drawn in the overlay's colours.
ICONS = {"sword": ("⚔", "Segoe UI Symbol", "Sword"), "demon": ("😈", "Segoe UI Emoji", "Demon"),
         "xp": ("XP", "Segoe UI", "XP"), "digitalize": ("◈", "Segoe UI Symbol", "Digitalize"),
         "shield": ("⛨", "Segoe UI Symbol", "Defense"), "luck": ("♣", "Segoe UI Symbol", "Luck"),
         "heal": ("✚", "Segoe UI Symbol", "Healing"), "star": ("★", "Segoe UI Symbol", "Star")}
DEFAULT_ICON = "sword"
MOST_ON_BAR = 8


def unique_name(name, sets, skip=None):
    """`name`, or with " (2)", " (3)"... if another set (not `skip`) has it already: a set is
    told apart by its name while it's being put on (the bar's click-again-to-cancel)."""
    taken = {s["name"] for s in sets if s is not skip}
    if name not in taken:
        return name
    n = 2
    while f"{name} ({n})" in taken:
        n += 1
    return f"{name} ({n})"


def next_set_name(sets):
    """The first "Set N" no set has: after a delete, not a name another set has already."""
    taken = {s["name"] for s in sets}
    n = len(sets) + 1
    while f"Set {n}" in taken:
        n += 1
    return f"Set {n}"


def set_from_worn(name, worn, bag, icon=DEFAULT_ICON):
    """A set of what's worn now: {"name", "icon", "pieces": [[gear slot, item, instance, tarot,
    soul stone], ...]}."""
    by_instance = {p.instance: p for p in bag.values()}
    pieces = [[slot, by_instance[i].item, i, by_instance[i].tarot, by_instance[i].soul]
              for slot, i in sorted(worn.items()) if i in by_instance]
    return {"name": name, "icon": icon if icon in ICONS else DEFAULT_ICON, "pieces": pieces}


def clean_sets(value):
    """Saved sets, checked."""
    out = []
    for s in value if isinstance(value, list) else []:
        if not isinstance(s, dict) or not isinstance(s.get("name"), str):
            continue
        pieces = [(list(p) + [0, 0])[:5] for p in s.get("pieces") or []      # (before 1.14: no tarot, soul)
                  if isinstance(p, list) and len(p) in (3, 5) and all(isinstance(x, int) for x in p)
                  and 0 <= p[0] < len(GEAR_SLOTS)]
        icon = s.get("icon") if s.get("icon") in ICONS else DEFAULT_ICON
        out.append({"name": s["name"][:40] or "Set", "icon": icon, "pieces": pieces})
    return out[:MOST_SETS]


@dataclass
class Planned:
    """One piece of a set, and where it is now."""
    gear_slot: int
    item: int
    instance: int
    status: str                 # WORN, BAG, BOX, POSTED or MISSING
    bag_slot: int = None        # BAG: where; BOX: the worn piece's bag slot it swaps with (None:
                                # nothing worn there: double-clicked out into a free slot)
    box: int = None             # BOX: the box (from 0) and slot
    box_slot: int = None
    note: str = ""
    variant: tuple = None       # BOX: the (tarot, soul stone) of the piece found there


def plan(pieces, worn, bag, boxes=None, posted=()):
    """Where each of a set's `pieces` [[gear slot, item, instance, tarot, soul stone]] is: worn,
    in the bag, in a depository box (`boxes`: [[(slot, item, count, tarot, soul)]] or None while
    not known), in your bazaar (`posted`: [(slot, item, count)]), or nowhere. The exact piece
    first; else the same item with the same tarot and soul stone; else the same item (said)."""
    by_instance = {p.instance: p for p in bag.values()}
    worn_pieces = {slot: by_instance[i] for slot, i in worn.items() if i in by_instance}
    # (the game's own E: a piece marked worn is never planned to be double-clicked: that would
    # take it off)
    marked_on = {p.instance for p in bag.values() if p.worn and p.instance}
    used_bag, used_box = set(), set()
    free = [s for s in range(BAG_SLOTS) if s not in bag]
    out = []
    for gear_slot, item, instance, *variant in pieces:
        variant = tuple(variant) or (0, 0)
        on = worn_pieces.get(gear_slot)
        if worn.get(gear_slot) == instance or (instance and instance in marked_on) or \
                (on is not None and on.item == item and (instance == 0 or (on.tarot, on.soul) == variant)):
            out.append(Planned(gear_slot, item, instance, WORN))
            continue
        other = ""
        piece = by_instance.get(instance)
        if piece is None or piece.slot in used_bag:
            spare = [p for p in bag.values() if p.item == item and p.slot not in used_bag
                     and p.instance not in worn.values() and not p.worn]
            piece = next((p for p in spare if (p.tarot, p.soul) == variant), None)
            in_box = _in_boxes(boxes, item, variant, used_box)
            if piece is None and in_box is None and spare:
                piece, other = spare[0], "a different tarot or soul stone"
        if piece is not None:
            used_bag.add(piece.slot)
            out.append(Planned(gear_slot, item, piece.instance, BAG, bag_slot=piece.slot, note=other))
            continue
        where = _in_boxes(boxes, item, variant, used_box)
        if where is None:
            where = _in_boxes(boxes, item, None, used_box)
            other = "a different tarot or soul stone" if where else ""
        if where:
            used_box.add(where)
            # dragged onto the bag slot of what's worn in its gear slot (the two swap places), or,
            # with nothing worn there, double-clicked out into a free bag slot (bag_slot None)
            current = worn.get(gear_slot)
            if current in by_instance:
                target = by_instance[current].slot
            elif free:
                free.pop(0)                       # (kept for it)
                target = None
            else:
                target = False
            if target is False:
                out.append(Planned(gear_slot, item, instance, MISSING, note="no free inventory slot"))
            else:
                found = next((tuple(v or (0, 0)) for s_, it, _, *v in boxes[where[0]] if s_ == where[1]), (0, 0))
                out.append(Planned(gear_slot, item, instance, BOX, bag_slot=target, box=where[0], box_slot=where[1],
                                   note=other, variant=found))
            continue
        if any(it == item for _, it, _ in posted):
            out.append(Planned(gear_slot, item, instance, POSTED, note="listed in your bazaar. Remove it first"))
            continue
        if not boxes or not any(boxes):
            note = ("Not found in your inventory or bazaar. If the item is in a depository box, open that box "
                    "once. If it is still missing, open the Bazaar Post as well.")
        else:
            note = "not found in your inventory, depository, or bazaar"
        out.append(Planned(gear_slot, item, instance, MISSING, note=note))
    return out


def _in_boxes(boxes, item, variant, used):
    """(box, slot) of `item` in the depository (`variant`: its (tarot, soul stone), or None for
    any), not in `used`; or None."""
    for b, box in enumerate(boxes or ()):
        for slot, it, _, *v in box:
            if it == item and (b, slot) not in used and (variant is None or tuple(v or (0, 0)) == variant):
                return b, slot
    return None


# ---------------------------------------------------------------- the run

# the Stop safety's EquipGame / EquipInput raise (one class, so run's per-piece handling catches
# theirs too; Forbidden, a refusal of something never allowed, is one of them)
from .repair.bot import Stop  # noqa: E402

READ_WAIT = 3.0                     # seconds a read of the game is tried again (mid-change)


class Cancelled(Exception):
    """The player cancelled the run (run's `stop`)."""


class PointerStuck(Stop):
    """Something keeps the pointer where it is (pointer.py): the pieces left aren't tried."""


def _forbidden(e):
    """A refusal, or the pointer held by something else (PointerHeld): no more box steps."""
    return type(e).__name__ in ("Forbidden", "PointerHeld")


def _user_moved(e):
    return type(e).__name__ == "UserMoved"


MOVED_TRIES = 3                     # a step tried again after the player moved the mouse mid-drag


def _fresh(read, seconds=READ_WAIT):
    """read(), tried again for a while if it fails: the game's memory can be met mid-change
    (no two reads agreeing), most of all while pieces are moving. Stop if it never reads."""
    end = time.monotonic() + seconds
    while True:
        try:
            return read()
        except (Stop, Cancelled):
            raise
        except Exception as e:
            if time.monotonic() > end:
                raise Stop(f"the game couldn't be read ({type(e).__name__}: {e})")
            time.sleep(0.1)


def _depository_open(inp):
    try:
        return bool(inp.depository_open())
    except Exception as e:
        log.debug("quick equip: can't tell whether the depository is open: %s", e)
        return False


def _wait(check, seconds=STEP_WAIT, every=0.05):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if check():
                return True
        except Exception:
            pass
        time.sleep(every)
    return False


SETUP_OPEN_WAIT = 4.0               # seconds for a box opened by the setup to be loaded
SETUP = "\x00depository setup"      # the Gear Swapper's running_set while the setup runs (never a set's name)


def setup(inp, loaded, progress=lambda text: None, stop=lambda: False):
    """The Gear Swapper's setup: every depository box the game hasn't loaded yet in this session
    opened once (a click on its row, then Open: EquipInput.open_box_at), so that its items are
    read and kept (depot_memory), and closed again by the list's Close (never a box window's ×);
    at the end the depository closed (Close All). `loaded()`: which boxes
    the game has now (bazaar.loaded_boxes; None: can't tell). The player opens the depository
    (asked, and waited for). Returns (how many boxes the game has now, [(box or None, why not)])."""
    if not _depository_open(inp):
        progress(Status(NEEDS, OPEN_DEPOSITORY, OPEN_HOW + (" Setup will continue automatically once the list is "
                                                            "open.")))
        _wait(lambda: stop() or _depository_open(inp), CLOSE_WAIT, 0.25)
        if stop():
            return sum(loaded() or ()), [(None, "cancelled")]
        if not _depository_open(inp):
            return sum(loaded() or ()), [(None, "the Item Depository was not opened")]
    first = loaded()
    if first is None:
        return 0, [(None, "can't tell which boxes the game has")]
    failed, halted = [], None
    todo = [i for i, has in enumerate(first) if not has]
    try:
        names = inp.list_names() if hasattr(inp, "list_names") else []
    except Exception:
        names = []
    for i in todo:
        if stop() or halted:
            failed.append((i, halted or "cancelled"))
            continue
        progress(Status(RUNNING, f"Setup · box {i + 1} of {len(first)}", count=i + 1, total=len(first),
                        right=names[i] if i < len(names) else ""))
        try:
            inp.open_box_at(i)
            if not _wait(lambda: stop() or bool((loaded() or [False] * len(first))[i]), SETUP_OPEN_WAIT) \
                    or not (loaded() or [False] * len(first))[i]:
                failed.append((i, "cancelled" if stop() else "it did not open"))
        except Stop as e:
            failed.append((i, str(e)))
            log.warning("depository setup: box %s: %s", i + 1, e)
            if _forbidden(e):
                halted = f"not opened: {e}"
        finally:
            try:
                if not inp.close_open_box():
                    log.warning("depository setup: box %s didn't close", i + 1)
            except Stop as e:
                log.warning("depository setup: a box can't be closed: %s", e)
                if _forbidden(e):
                    halted = halted or f"not opened: {e}"
    try:
        if todo and _depository_open(inp) and not inp.close_depository():
            log.warning("depository setup: the item depository didn't close")
    except Stop as e:
        log.warning("depository setup: the item depository can't be closed: %s", e)
    now = loaded() or ()
    log.info("depository setup: %d of %d boxes loaded, %d not", sum(now), len(first), len(failed))
    return sum(now), failed


def relocate(p, contents, taken):
    """The slot of piece `p` (BOX) in its box as the game has it now (`contents`: [(slot, item,
    count, tarot, soul)]): where it was planned if it is still there, else another slot with the
    same item and tarot/soul stone not in `taken` ({(box, slot)} used by this run); None if it
    isn't in that box any more (moved since the box was last seen)."""
    def fits(entry):
        s_, it, _, *v = entry
        return it == p.item and (p.box, s_) not in taken and (p.variant is None or tuple(v or (0, 0)) == p.variant)
    here = [e for e in contents if fits(e)]
    if any(e[0] == p.box_slot for e in here):
        return p.box_slot
    return here[0][0] if here else None


def run(g, inp, planned, worn_read, bag_read, box_names, progress=lambda text: None,
        open_inventory=lambda: None, stop=lambda: False, box_now=None, clicks_ok=None,
        clicks_seen=lambda ok: None):
    """Equip `planned` (plan()'s, BAG and BOX pieces) with the EquipGame `g` and EquipInput `inp`.
    `worn_read()` and `bag_read()` read the worn gear and the bag afresh; `box_names` are the
    boxes' names (for their windows); `open_inventory()` opens the inventory. In order:
    1. with pieces in boxes: the item depository open (the player opens it: asked, and waited for);
    2. each such piece's box opened (a click on its row), and 3. the piece swapped onto the bag
       slot of what's worn in its gear slot, or double-clicked out if nothing is worn there;
    4. the depository closed (its x) and 5. the conversation over, the inventory opened;
    6. every piece double-clicked on.
    `stop()` True: the player cancelled (the gear sets bar: the same set clicked again): every
    wait ends, nothing more is started (a drag under way still lets go where it's safe), and
    what wasn't done says "cancelled".
    `box_now(box)`: the box's items as the game has them now (None while it isn't loaded): once
    a box is open, each piece's slot in it is found again there (it may have been planned from
    what was last seen in the box: depot_memory), and a piece no longer in it is skipped.
    The game's double clicks: with pieces in boxes and in the bag, while the depository is still
    closed, a piece in the bag is put on first; if the game doesn't do it (`clicks_ok` False: it
    didn't the last time, on this PC), nothing is taken out of a box (CLICKS_IGNORED).
    `clicks_seen(ok)` is told what was seen (IGNORED_AFTER put-ons in a row not done: False).
    Returns [(Planned, None if done, else why not)]."""

    def wait(check, seconds=STEP_WAIT, every=0.05):
        got = _wait(lambda: stop() or check(), seconds, every)
        if stop():
            raise Cancelled()
        return got

    def step():
        if stop():
            raise Cancelled()
    items = {p.item for p in planned if p.status in (BAG, BOX)}
    g.allow_items(items)
    inp.allow_items(items)
    # (while the player uses the mouse: paused, said in the progress text; cancel still works)
    if hasattr(inp, "notify"):
        inp.notify, inp.stop = progress, stop
    if hasattr(type(g), "pause_with"):
        g.pause_with(progress, stop)
    done, ready = {}, []                  # ready: (Planned, its bag slot once taken out)
    taken = set()                         # (box, slot) taken out by this run

    def inventory_ready():
        """The conversation over and the inventory open: None, or why not."""
        if not wait(lambda: not g.in_conversation(), seconds=CLOSE_WAIT, every=0.25):
            return ("a conversation with an NPC is still open. The item is in your inventory: end the conversation, "
                    "then equip the set again")
        try:
            open_inventory()
        except Stop as e:
            return str(e)
        return None

    def put_on(p, slot, name):
        """Piece `p` in bag slot `slot` double-clicked on; Stop (NOT_PUT_ON: the game didn't)."""
        piece = _fresh(bag_read).get(slot)
        if piece is None or piece.item != p.item:
            raise Stop("it is no longer in the expected inventory slot")
        if piece.worn:
            return                   # (on already, by the game's E: a double click would take it off)

        def on():
            if worn_read().get(p.gear_slot) == piece.instance:
                return True
            return bool(piece.instance) and any(q.instance == piece.instance and q.worn
                                                for q in bag_read().values())
        try:
            g._double_click_item(slot)
        except (Stop, Cancelled):
            raise
        except Exception as e:
            if P.held(e):           # (something keeps the pointer: no point in more tries)
                log.warning("quick equip: %s: the pointer is held: %s", name, e)
                raise PointerStuck(P.held_text())
            # (a read inside the double click met the game mid-change: once more, unless
            # the first one went through after all; a second one would take it off)
            log.info("quick equip: %s: the double click failed (%s): once more", name, e)
            if not wait(on, seconds=1.0):
                try:
                    g._double_click_item(slot)       # (once more only: never again after that)
                except (Stop, Cancelled):
                    raise
                except Exception as e2:
                    log.info("quick equip: %s: the double click failed again (%s)", name, e2)
        if not wait(on):
            raise Stop(NOT_PUT_ON)
    for p in planned:
        if p.status == WORN:
            done[id(p)] = None                # (on already: nothing to do)
        elif p.status not in (BAG, BOX):
            done[id(p)] = p.note or p.status
        elif p.status == BAG:
            ready.append((p, p.bag_slot))
    try:
        in_boxes = [p for p in planned if p.status == BOX]
        steps = 3 if in_boxes else 1          # (opening the depository, taking out, putting on)
        # 0. with pieces in boxes: a piece in the bag put on first, while the depository is still
        #    closed (a double click while it's open would send it into a box), to see that the
        #    game takes the double clicks: each swap takes off what's worn in its slot
        if in_boxes and ready and not _depository_open(inp):
            p, slot = ready.pop(0)
            name = _known_names().get(str(p.item), f"item {p.item}")
            progress(Status(RUNNING, "Equipping one item first", name, 1, steps, 0, 0))
            why = inventory_ready()
            try:
                if why:
                    raise Stop(why)
                put_on(p, slot, name)
                done[id(p)], clicks_ok = None, True
                clicks_seen(True)
            except Stop as e:
                done[id(p)] = str(e)
                log.warning("quick equip: %s: %s", name, e)
                if str(e) == NOT_PUT_ON:
                    log.warning("quick equip: the game didn't take the double click: nothing taken out of a box")
                    clicks_ok = False
                    clicks_seen(False)
        if in_boxes and clicks_ok is False:
            for p in in_boxes:
                done[id(p)] = CLICKS_IGNORED
            in_boxes = []
        if in_boxes:
            # 1. the item depository open
            if not _depository_open(inp):
                progress(Status(NEEDS, OPEN_DEPOSITORY, OPEN_HOW + " Equipping will continue automatically once "
                                                                    "the list is open."))
                log.info("quick equip: waiting for the item depository to open")
                if not wait(lambda: _depository_open(inp), seconds=CLOSE_WAIT, every=0.25):
                    for p in in_boxes:
                        done[id(p)] = "the Item Depository was not opened"
                    in_boxes = []
            if in_boxes:
                try:
                    listed = inp.list_names()
                except Exception as e:
                    listed = []
                    log.debug("quick equip: the depository list can't be read: %s", e)
                if len(listed) >= len(box_names) or (listed and not box_names):
                    box_names = listed
                # (a name not known is "Box n", which no row has: each box's name from its row, as
                # far as it can be read; reported: "box Box 8 isn't in the Item Depository List")
                try:
                    rows = inp.row_names() if hasattr(inp, "row_names") else []
                except Exception as e:
                    rows = []
                    log.debug("quick equip: the depository rows can't be read: %s", e)
                box_names = list(box_names)
                for b in {p.box for p in in_boxes}:
                    if b < len(rows) and rows[b]:
                        while len(box_names) <= b:
                            box_names.append(f"Box {len(box_names) + 1}")
                        box_names[b] = rows[b]
            # 2. the boxes opened, then placed apart; one at a time if they don't all fit
            groups = list(dict.fromkeys(p.box for p in in_boxes))
            together = False
            halted = None                      # a refusal (Forbidden, PointerHeld): no more box steps
            if in_boxes:
                progress(Status(RUNNING, "Opening the depository", "Boxes: " + ", ".join(box_names[b] for b in groups),
                                1, steps, 0, len(groups)))
                # (boxes with the same name can't be told apart by their windows' titles: one at a
                # time then)
                same_names = len({box_names[b] for b in groups}) < len(groups)
                for _ in range(0 if same_names else MOVED_TRIES):
                    try:
                        together = inp.prepare([box_names[b] for b in groups], groups)
                        break
                    except Stop as e:
                        log.warning("quick equip: the boxes can't be opened together: %s", e)
                        if _forbidden(e):
                            halted = f"not taken out: {e}"
                        if not _user_moved(e):
                            break
                    step()
            # 3. each piece out of its box
            order = [p for b in groups for p in in_boxes if p.box == b]
            for k, p in enumerate(order):
                step()
                if halted:
                    done[id(p)] = halted
                    continue
                if not together and (k == 0 or order[k - 1].box != p.box):
                    try:
                        inp.focus_box(box_names[p.box], p.box)
                    except Stop as e:
                        log.warning("quick equip: box %s: %s", p.box, e)
                        if _forbidden(e):
                            halted = f"not taken out: {e}"
                            done[id(p)] = halted
                            continue
                name = _known_names().get(str(p.item), f"item {p.item}")
                progress(Status(RUNNING, f"Withdrawing items · {k + 1} of {len(order)}",
                                f"{name} from {box_names[p.box]}", 2, steps, k + 1, len(order)))
                for attempt in range(MOVED_TRIES):
                    try:
                        if box_now is not None and attempt == 0:      # where it is in the box now
                            got = []                  # (a loaded box with nothing in it is [])
                            wait(lambda: got.append(box_now(p.box)) or got[-1] is not None, BOX_LOAD_WAIT)
                            contents = got[-1] if got else None
                            if contents is not None:
                                slot_now = relocate(p, contents, taken)
                                if slot_now is None:
                                    raise Stop(f"no longer in box {box_names[p.box]}. It may have been moved since "
                                               "you last opened the box")
                                if slot_now != p.box_slot:
                                    log.info("quick equip: %s is in slot %s of box %s now (planned: %s)", name,
                                             slot_now, p.box, p.box_slot)
                                    p.box_slot = slot_now
                        taken.add((p.box, p.box_slot))
                        before = _fresh(bag_read)
                        if p.bag_slot is not None:          # swapped with what's worn in its gear slot
                            inp.swap_in(p.box, box_names[p.box], p.box_slot, p.bag_slot, p.item)
                            if not wait(lambda: (bag_read().get(p.bag_slot) or Piece(0, 0, 0)).item == p.item):
                                raise Stop("it was not moved into your inventory")
                            slot = p.bag_slot
                        else:                               # nothing worn there: double-clicked out
                            inp.take_out(p.box, box_names[p.box], p.box_slot, p.item)

                            def arrived():
                                return [s_ for s_, q in bag_read().items() if q.item == p.item and
                                        (s_ not in before or before[s_].item != p.item)]
                            new = []
                            wait(lambda: new.extend(arrived()) or new)
                            if not new:
                                raise Stop("it was not moved into your inventory")
                            slot = new[0]
                        log.info("quick equip: %s taken out of box %s into bag slot %s", name, p.box, slot)
                        ready.append((p, slot))
                    except Stop as e:
                        if _user_moved(e) and attempt + 1 < MOVED_TRIES:
                            log.info("quick equip: %s: %s: once more", name, e)
                            step()
                            continue
                        done[id(p)] = str(e)
                        log.warning("quick equip: %s: %s", name, e)
                        if _forbidden(e):
                            halted = f"not taken out: {e}"
                    except Cancelled:
                        raise
                    except Exception as e:                  # (a read that never settled, ...)
                        done[id(p)] = f"{type(e).__name__}: {e}"
                        log.warning("quick equip: %s: %s: %s", name, type(e).__name__, e)
                    break
                if not together and (k + 1 == len(order) or order[k + 1].box != p.box):
                    try:
                        inp.close_box(box_names[p.box])      # (one at a time: room for the next)
                    except Stop as e:
                        log.warning("quick equip: box %s can't be closed: %s", p.box, e)
        # 4. out of the item depository (a double click while it's open would send a piece back;
        #    also when it was open already and every piece was in the bag)
        if ready and _depository_open(inp):
            progress(Status(RUNNING, "Closing the depository", "", 2, steps, 1, 1))
            closed = False
            try:
                closed = inp.close_depository()
            except Stop as e:
                log.warning("quick equip: the item depository can't be closed: %s", e)
            if not closed:
                progress(Status(NEEDS, "Close the Item Depository", "Your gear is equipped automatically once "
                                                                    "it is closed."))
                closed = wait(lambda: not _depository_open(inp), seconds=CLOSE_WAIT, every=0.25)
            if not closed:
                for p, _ in ready:
                    done[id(p)] = ("the Item Depository is still open. The item is in your inventory: close "
                                       "the Item Depository, then equip the set again")
                ready = []
        # 5. the conversation over, the inventory open
        if ready:
            why = inventory_ready()
            if why:
                for p, _ in ready:
                    done[id(p)] = why
                ready = []
        # 6. put them on (IGNORED_AFTER in a row not done: the game doesn't take the double clicks,
        #    the rest are left in the bag)
        missed = 0
        for n, (p, slot) in enumerate(ready):
            step()
            name = _known_names().get(str(p.item), f"item {p.item}")
            if missed >= IGNORED_AFTER:
                done[id(p)] = STILL_IN_BAG
                continue
            progress(Status(RUNNING, f"Equipping · {n + 1} of {len(ready)}", name, steps, steps, n + 1,
                            len(ready)))
            try:
                try:
                    put_on(p, slot, name)
                except Stop as e:
                    if str(e) == NOT_PUT_ON:
                        missed += 1
                        if missed == IGNORED_AFTER:
                            log.warning("quick equip: %s put-ons in a row not done: the game doesn't take the "
                                        "double clicks", missed)
                            clicks_seen(False)
                    raise
                missed = 0
                clicks_seen(True)
                done[id(p)] = None
            except PointerStuck as e:   # (the rest can't be clicked either)
                for q, _ in ready:
                    if done.get(id(q), False) is False:
                        done[id(q)] = f"not equipped: {e}"
                break
            except Stop as e:
                done[id(p)] = str(e)
                log.warning("quick equip: %s: %s", name, e)
            except Cancelled:
                raise
            except Exception as e:
                done[id(p)] = f"{type(e).__name__}: {e}"
                log.warning("quick equip: %s: %s: %s", name, type(e).__name__, e)

    except Cancelled:
        log.info("quick equip: cancelled")
        for p in planned:
            if id(p) not in done:
                done[id(p)] = "cancelled"
    report = [(p, done.get(id(p))) for p in planned]
    return report

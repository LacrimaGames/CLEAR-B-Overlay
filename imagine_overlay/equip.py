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
from dataclasses import dataclass, field

from . import finds, pointer as P
from .gear import SCAN_LOCK, _known_names, _regions

log = logging.getLogger("equip")

GEAR_SLOTS = ("Head", "License", "License", "Body", "Arms", "Underwear", "Feet", "COMP", "Ring",
              "Accessory", "Accessory", "Accessory", "Accessory", "Weapon", "Ammo")
VALUE_TYPE = 0x158EE68          # the worn-gear list's values' type (the game's own, fixed)
KEY_AT, TYPE_AT, INSTANCE_AT = 0x10, 0x14, 0x18
RECORD_ITEM, RECORD_INSTANCE, RECORD_COUNT = 12, 16, 24    # in a bag record
TAROT_AT, SOUL_AT = 38, 40      # in an item record: its tarot and soul stone (u16; 0: none)
BAG_SLOTS = 50
MOST_SETS = 30
SEARCH_AGAIN = 30.0
STEP_WAIT = 4.0                 # seconds for the game to show a step done
CLOSE_WAIT = 90.0               # seconds for the user to close the item depository
WORN, BAG, BOX, POSTED, MISSING = "worn", "bag", "box", "posted", "missing"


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


def find_worn_head(pid, mem, instances):
    """Look through the client's memory for the worn-gear list, from a value of its type that
    holds one of `instances` (the bag's); its head, or None."""
    mark = struct.pack("<I", VALUE_TYPE)
    with SCAN_LOCK:
        for region, size, base, data in _regions(pid):
            i = data.find(mark)
            while i != -1:
                if i >= TYPE_AT and (base + i) % 4 == 0 and i + 8 <= len(data) and \
                        struct.unpack_from("<I", data, i + 4)[0] in instances:
                    try:
                        head = climb_to_head(mem, base + i - TYPE_AT)
                        if head is not None and walk_worn(mem, head):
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
                            if head is not None and walk_worn(mem, head):
                                return head
                        except Exception:
                            pass
                    i = data.find(number, i + 4)
    return None


@dataclass
class Piece:
    """A bag item: its bag slot, item number, instance number, count, tarot and soul stone."""
    slot: int
    item: int
    instance: int
    count: int = 1
    tarot: int = 0
    soul: int = 0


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
        try:
            raw = plain(address, SOUL_AT + 2)
        except Exception:
            continue
        slot, _, again, item, instance = struct.unpack_from("<5I", raw)
        if slot == again and slot in held and held[slot][0] == item:
            tarot, soul = struct.unpack_from("<2H", raw, TAROT_AT)
            out[slot] = Piece(slot, item, instance, struct.unpack_from("<H", raw, RECORD_COUNT)[0] or 1,
                              tarot, soul)
    for slot, value in held.items():         # (a record not seen: still taken, never "free")
        if slot not in out:
            out[slot] = Piece(slot, value[0], 0, value[1] if len(value) > 1 else 1)
    return out


class Worn:
    """One client's worn gear: the list's head, found once per game session (remembered in
    finds.json), each read just walking it."""

    def __init__(self, client):
        self.client = client
        self.head = None
        self.looking = False
        self.looked_at = 0.0

    def _look(self, instances):
        from .bundle import memory as M
        found, pid, m = None, self.client.pid, None
        try:
            m = M.Memory(pid)
            kept = finds.get(pid, "worn")
            try:
                if isinstance(kept, int) and walk_worn(m, kept) is not None:
                    found = kept             # (an empty list too: nothing worn just now)
            except Exception:
                pass
            if found is None:
                found = find_worn_head(pid, m, instances)
                if found is not None:
                    finds.put(pid, "worn", found)
        except Exception as e:
            log.debug("%s: the worn-gear search failed: %s", self.client.label(), e)
        finally:
            if m is not None:
                try:
                    m.close()
                except Exception:
                    pass
        self.head, self.looking = found, False
        if found is None:
            self.looked_at = time.monotonic()
        log.info("%s: worn gear %s", self.client.label(), "found" if found else "not found")

    def none_found(self):
        """Whether a search ended without finding the list: nothing worn to find it by (the
        search needs a worn piece), or it isn't there."""
        return self.head is None and not self.looking and self.looked_at > 0

    def read(self, instances=()):
        """{gear slot: instance}, or None while it isn't known (being looked for)."""
        if self.head is not None:
            try:
                got = walk_worn(self.client.mem, self.head)
            except Exception:
                got = None
            if got is not None:
                return got
            self.head = None
        if instances and not self.looking and time.monotonic() - self.looked_at >= SEARCH_AGAIN:
            self.looking = True
            threading.Thread(target=self._look, args=(set(instances),), daemon=True, name="worn gear").start()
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


def plan(pieces, worn, bag, boxes=None, posted=()):
    """Where each of a set's `pieces` [[gear slot, item, instance, tarot, soul stone]] is: worn,
    in the bag, in a depository box (`boxes`: [[(slot, item, count, tarot, soul)]] or None while
    not known), in your bazaar (`posted`: [(slot, item, count)]), or nowhere. The exact piece
    first; else the same item with the same tarot and soul stone; else the same item (said)."""
    by_instance = {p.instance: p for p in bag.values()}
    worn_pieces = {slot: by_instance[i] for slot, i in worn.items() if i in by_instance}
    used_bag, used_box = set(), set()
    free = [s for s in range(BAG_SLOTS) if s not in bag]
    out = []
    for gear_slot, item, instance, *variant in pieces:
        variant = tuple(variant) or (0, 0)
        on = worn_pieces.get(gear_slot)
        if worn.get(gear_slot) == instance or (on is not None and on.item == item and
                                               (instance == 0 or (on.tarot, on.soul) == variant)):
            out.append(Planned(gear_slot, item, instance, WORN))
            continue
        other = ""
        piece = by_instance.get(instance)
        if piece is None or piece.slot in used_bag:
            spare = [p for p in bag.values() if p.item == item and p.slot not in used_bag
                     and p.instance not in worn.values()]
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
                out.append(Planned(gear_slot, item, instance, MISSING, note="no free slot in your bag"))
            else:
                out.append(Planned(gear_slot, item, instance, BOX, bag_slot=target, box=where[0], box_slot=where[1],
                                   note=other))
            continue
        if any(it == item for _, it, _ in posted):
            out.append(Planned(gear_slot, item, instance, POSTED, note="in your bazaar: take it out first"))
            continue
        if not boxes or not any(boxes):
            note = "not in your bag or bazaar; if it's in a depository box, open that box once (and the "                    "Bazaar Post, if it still isn't found)"
        else:
            note = "not in your bag, depository or bazaar"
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


def summary(planned, names=None):
    """(what will be done, what can't) in words, for the tab."""
    todo = [p for p in planned if p.status in (BAG, BOX)]
    cant = [p for p in planned if p.status in (POSTED, MISSING)]
    return todo, cant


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


def run(g, inp, planned, worn_read, bag_read, box_names, progress=lambda text: None,
        open_inventory=lambda: None, stop=lambda: False):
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
    for p in planned:
        if p.status == WORN:
            done[id(p)] = None                # (on already: nothing to do)
        elif p.status not in (BAG, BOX):
            done[id(p)] = p.note or p.status
        elif p.status == BAG:
            ready.append((p, p.bag_slot))
    try:
        in_boxes = [p for p in planned if p.status == BOX]
        if in_boxes:
            # 1. the item depository open
            if not _depository_open(inp):
                progress("Open the item depository (talk to its NPC): it goes on once the list is open.")
                log.info("quick equip: waiting for the item depository to open")
                if not wait(lambda: _depository_open(inp), seconds=CLOSE_WAIT, every=0.25):
                    for p in in_boxes:
                        done[id(p)] = "the item depository wasn't opened"
                    in_boxes = []
            if in_boxes:
                try:
                    listed = inp.list_names()
                except Exception as e:
                    listed = []
                    log.debug("quick equip: the depository list can't be read: %s", e)
                if len(listed) >= len(box_names) or (listed and not box_names):
                    box_names = listed
            # 2. the boxes opened, then placed apart; one at a time if they don't all fit
            groups = list(dict.fromkeys(p.box for p in in_boxes))
            together = False
            halted = None                      # a refusal (Forbidden, PointerHeld): no more box steps
            if in_boxes:
                progress("Opening the boxes…")
                for _ in range(MOVED_TRIES):
                    try:
                        together = inp.prepare([box_names[b] for b in groups])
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
                        inp.focus_box(box_names[p.box])
                    except Stop as e:
                        log.warning("quick equip: box %s: %s", p.box, e)
                        if _forbidden(e):
                            halted = f"not taken out: {e}"
                            done[id(p)] = halted
                            continue
                name = _known_names().get(str(p.item), f"item {p.item}")
                progress(f"Taking out {name}…")
                for attempt in range(MOVED_TRIES):
                    try:
                        before = _fresh(bag_read)
                        if p.bag_slot is not None:          # swapped with what's worn in its gear slot
                            inp.swap_in(p.box, box_names[p.box], p.box_slot, p.bag_slot, p.item)
                            if not wait(lambda: (bag_read().get(p.bag_slot) or Piece(0, 0, 0)).item == p.item):
                                raise Stop("it didn't come into the bag")
                            slot = p.bag_slot
                        else:                               # nothing worn there: double-clicked out
                            inp.take_out(p.box, box_names[p.box], p.box_slot, p.item)

                            def arrived():
                                return [s_ for s_, q in bag_read().items() if q.item == p.item and
                                        (s_ not in before or before[s_].item != p.item)]
                            new = []
                            wait(lambda: new.extend(arrived()) or new)
                            if not new:
                                raise Stop("it didn't come into the bag")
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
            progress("Closing the item depository…")
            closed = False
            try:
                closed = inp.close_depository()
            except Stop as e:
                log.warning("quick equip: the item depository can't be closed: %s", e)
            if not closed:
                progress("Close the item depository: the pieces go on once it's closed.")
                closed = wait(lambda: not _depository_open(inp), seconds=CLOSE_WAIT, every=0.25)
            if not closed:
                for p, _ in ready:
                    done[id(p)] = "the item depository stayed open (it's in your bag: Equip set again once it's closed)"
                ready = []
        # 5. the conversation over, the inventory open
        if ready:
            if not wait(lambda: not g.in_conversation(), seconds=CLOSE_WAIT, every=0.25):
                for p, _ in ready:
                    done[id(p)] = "still talking to the NPC (it's in your bag: Equip set again)"
                ready = []
            else:
                try:
                    open_inventory()
                except Stop as e:
                    for p, _ in ready:
                        done[id(p)] = str(e)
                    ready = []
        # 6. put them on
        for p, slot in ready:
            step()
            name = _known_names().get(str(p.item), f"item {p.item}")
            progress(f"Equipping {name}…")
            try:
                piece = _fresh(bag_read).get(slot)
                if piece is None or piece.item != p.item:
                    raise Stop("it isn't in the bag slot it should be in")
                on = lambda: worn_read().get(p.gear_slot) == piece.instance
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
                        _fresh(lambda: g._double_click_item(slot))
                if not wait(on):
                    raise Stop("the game didn't put it on")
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

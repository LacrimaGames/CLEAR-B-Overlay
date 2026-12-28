"""Price checking beside the game's Bazaar Post (Comm, Bazaar Post: your own bazaar).

While the Bazaar Post window is open, a panel sits on its right: a search box for any item, the
items in your bazaar and those in your inventory, each with its median price (or the cheapest on
sale). Its "Check" shows the item's prices in the panel (prices.py: new-moon-bazaars.link's API,
its owner agreed): the sales figures, the cheapest on sale now, every listing and where, how old
the data is; and "Open on website" opens it on the site (?q=<name>&item=<item number>: the
site's item numbers are the game's). Only items that can be traded and sold in a bazaar are
listed. The app never clicks the Bazaar Post (nor anything in the game): it only reads.

What the game keeps (reading only):

- Each item's data (the item table: ITEM_DATA, a std::map by item number at +ITEM_MAP; a node:
  left, parent, right, item number, its record). In the record, a u16 of flags at +0x2C: bit 0
  "can be traded", bit 1 "can be sold in a bazaar" (Macca: traded, not sold; quest items and
  bound gear: neither). Found by comparing with every item ever listed on the tracker: all had
  both.
- The bazaar's items: a tree like the inventory's (a node: left, parent, right, ..., then the
  item's record at +0x10: slot (0 to 14), a number, the slot again, the item number, ..., the
  count (u16) at +24). Its holder: 15 (the slots), 0, the tree's head, the number of items, 15,
  -1.0 (a float). Nothing fixed points at it, so it is looked for once per login (find_post: a
  paced pass through the client's memory, in the background, like the gear names), from that
  shape; then each read just walks the tree.
- The depository's 10 boxes: holders like the bazaar's, BOXES_BEFORE_POST before it. The game
  only has a box's items once the player opened that box in this game session (one box at a
  time; it keeps them after the box closes). The 10 bytes LOADED_BEFORE before the first box's
  holder say which boxes it has (1) and which not yet (0): an empty box that isn't loaded looks
  the same as one that really is empty, without them.
"""
import logging
import os
import struct
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
import urllib.parse
import webbrowser

from . import finds, popups, prices as PR, theme as T
from .bundle import reads as RD
from .gear import ANY_SIZE, SCAN_LOCK, _known_names, _regions
from .storage import asset
from .tank import GamePanel, GameWindow
from .winutil import client_origin_and_size, not_closable

log = logging.getLogger("bazaar")

POST_CLASS = 0x171EEB4          # the Bazaar Post window
DEPOT_CLASS = 0x171A424         # the Item Depository window (the inventory's class too: told apart by its title)
DEPOT_TITLE = "Item Depository"
LIST_CLASS = 0x173D34C          # the Item Depository List (the boxes' names)
ROW_CLASS = 0x174F7AC           # a box's row in it (its name, above its expiry)
BOXES, BOX_SLOTS = 10, 50       # the depository's boxes, and each one's slots
BOXES_BEFORE_POST = 0x324       # the boxes' holders: this far before the bazaar's
BOX_ENTRY = 12                  # a box's holder: its tree's head, its item count, (unused)
LOADED_BEFORE = 16              # the boxes' "loaded" bytes (one per box): this far before the first box's holder
NAMES_EVERY = 2.0               # seconds between reads of the boxes' names (while the list is open)
TITLE_BAR, SMALL_BUTTON = 39, 12   # a game window's title bar's height, its small buttons' size, at 100 %
SITE = "https://new-moon-bazaars.link/"
SHOWN = 6                       # search results listed at most
FOUND = 40                      # the Buying tab's search results at most
TYPING_PAUSE_MS = 250            # the Buying tab searches once the typing pauses this long
ROW_H = 26                      # a listed item's height (its icon and padding)
TITLE_H = 20                    # a list's title's height
BAR_W = 18                      # its scrollbar's width
ICONS_AT_ONCE = 3               # icons loaded per turn of the app's loop
TABS = (("buying", "Buying"), ("listing", "Selling"))
HINT = "Enter part of an item name, then select Check to view its prices."
MOST_LISTINGS = 12              # listings shown in an item's prices (the rest: on the site)
MAP_W, MAP_H = 356, 300         # a stall's map in the panel (its width: the panel's, less its padding)
MOVED = 25                      # zone units walked before your heading on the map changes
# The game's own maps of the zones (assets/maps/<zone>.png, from screenshots of its map window):
# {zone: (x0, y0, pixels per zone unit)}, a zone point (x, y) being at (x0 + x * f, y0 - y * f).
# Measured on the map's grid: a cell is 1,624.7 zone units (Shinjuku Babel: three spots fitted
# within 4 px of the game's own marker, (0, 0) at column 20.438, row 20.460, the map window's
# pixels 290-1040 x 34-700 scaled to 356 wide; Community Area: one spot, the same cell size
# (its stalls fill its rooms), (0, 0) at column 21.016, row 22.040, pixels 300-770 x 190-640;
# Home III: one spot, (0, 0) at column 20.792, row 20.736, pixels 250-900 x 160-560).
ZONE_MAPS = {50101: (175.08, 136.92, 24.208 / 1624.7),     # Shinjuku Babel
             270101: (189.51, 218.35, 33.328 / 1624.7),   # Community Area
             20101: (158.47, 94.96, 24.098 / 1624.7)}     # Home III
READ_EVERY = 1.0                # seconds between reads of the inventory and the bazaar
FLAGS_AGAIN = 0.2               # seconds before reading again while item flags are looked up
YOURS_LOOK = 10.0               # seconds before searching again while your bazaar/depository isn't found
LOOK_MOST = 600.0               # ... the wait doubling after each such search, up to this
MEM_IMAGE = 0x1000000           # Windows' memory type of a program's own file (its data: the look-alike)
WIDTH, LIST_H = 380, 300        # the panel's width; its lists' height at most
ICON = 20
TRADE, BAZAAR = 0x1, 0x2        # an item's flags: can be traded, can be sold in a bazaar
FLAGS_AT = 0x2C                 # in an item's record
SLOTS = 15                      # a bazaar's
TAIL = struct.pack("<If", SLOTS, -1.0)      # after the bazaar's head and item count
RECORD_AT, COUNT_AT = 0x10, 24  # a bazaar node's item record; the count in it
TAROT_AT, SOUL_AT = 38, 40      # in an item record: its tarot and soul stone (u16; 0: none)
# in an item record: the items an SI'd piece's S2 and S3 come from (i32; -1: its own; equip.py)
SI_STATS_AT, SI_SPECIAL_AT = 56, 60


def beside(x0, x, w, cw, width=WIDTH):
    """The panel's left edge (screen) beside a game window at client x, `w` wide: on its left,
    since the game's item tooltips open to the right (on the right only if the left has no room
    in the game window `cw` wide)."""
    if x - width - 4 >= 0:
        return x0 + x - width - 4
    return x0 + x + w + 4


def link(item, name):
    """The item's page on the bazaar tracker."""
    return SITE + "?" + urllib.parse.urlencode({"q": name, "item": item})


def listable(flags):
    """Whether an item with these flags can be traded and sold in a bazaar (None: not known, so
    yes)."""
    return flags is None or flags & (TRADE | BAZAAR) == TRADE | BAZAAR


def search(names, text, most=SHOWN, keep=lambda item: True):
    """[(item, name)] from `names` ({item number (str): name}) with every word of `text` in the
    name (any case) and that `keep` keeps: names starting with it first, then the shortest."""
    words = text.casefold().split()
    if not words:
        return []
    first = text.casefold().strip()
    found = [(int(k), v) for k, v in names.items()
             if str(k).isdigit() and all(w in str(v).casefold() for w in words)]
    found.sort(key=lambda f: (not f[1].casefold().startswith(first), len(f[1]), f[1]))
    out = []
    for item, name in found:
        if keep(item):
            out.append((item, name))
            if len(out) >= most:
                break
    return out


def listing_rows(sections, text=""):
    """The Selling tab's rows (ItemList's) from its sections [(title, items or None, what an empty
    one says)]; with `text`, only the items with every word of it in their name, under the title
    of where they are (sections with none left out)."""
    words = text.casefold().split()
    rows = []
    for title, items, empty in sections:
        if words:
            if not items:
                continue
            items = [i for i in items if all(w in i[1].casefold() for w in words)]
            if not items:
                continue
        rows.append(("title", title))
        if items is None:
            rows.append(("note", "Searching for items… The first search may take a moment."))
        elif not items:
            rows.append(("note", empty))
        rows += [("item", item, name, count) for item, name, count in items or ()]
    if words and not rows:
        rows.append(("note", "No matching items found"))
    return rows


def carried(inventory, name_of, keep=lambda item: True):
    """[(item, name, count)] in the inventory ({slot: (item, count, ...)}), one line per item
    (stacks added up), by name; only what `keep` keeps."""
    counts = {}
    for value in inventory.values():
        item, count = value[0], value[1] if len(value) > 1 else 1
        if item and keep(item):
            counts[item] = counts.get(item, 0) + (count or 1)
    return sorted(((item, name_of(item) or f"Item {item}", n) for item, n in counts.items()),
                  key=lambda c: c[1].casefold())


MISSING = object()               # an item whose flags haven't been looked up yet


class ItemFlags:
    """Items' trade and bazaar flags, from the game's item table (kept: they never change).
    Looking one up takes a few reads; hundreds at once (a full depository) are looked up in the
    background (fetch), on a handle of their own, so the app's window never waits for them."""

    def __init__(self, mem, pid=None):
        self.mem, self.pid = mem, pid
        self.known = {}
        self.fetching = False

    def peek(self, item):
        """The item's flags if known (None: it has none), else MISSING."""
        return self.known.get(item, MISSING)

    def fetch(self, items):
        """Look these items' flags up in the background (now, without a pid to open a handle with)."""
        if self.fetching:
            return
        if self.pid is None:
            for item in items:
                self(item)
            return
        self.fetching = True
        threading.Thread(target=self._fetch, args=(list(items),), daemon=True, name="item flags").start()

    def _fetch(self, items):
        from .bundle import memory as M
        m = None
        try:
            m = M.Memory(self.pid)
            for item in items:
                if item not in self.known:
                    try:
                        self.known[item] = self._read(item, m)
                    except Exception as e:
                        log.debug("item %s: no flags: %s", item, e)
                        self.known[item] = None
        except Exception as e:
            log.debug("item flags can't be looked up: %s", e)
        finally:
            if m is not None:
                try:
                    m.close()
                except Exception:
                    pass
            self.fetching = False

    def __call__(self, item):
        if item not in self.known:
            try:
                self.known[item] = self._read(item)
            except Exception as e:
                log.debug("item %s: no flags: %s", item, e)
                return None
        return self.known[item]

    def _read(self, item, m=None):
        m = m or self.mem
        head = m.ptr(m.ptr(RD.ITEM_DATA) + RD.ITEM_MAP)
        n = m.ptr(head + 4)
        for _ in range(64):
            if not n or n == head:
                return None
            left, _, right, key, record = struct.unpack("<5I", m.read(n, 20))
            if item == key:
                return struct.unpack("<H", m.read(record + FLAGS_AT, 2))[0]
            n = left if item < key else right
        return None


def walk_post(mem, holder):
    """[(slot, item, count)] in the bazaar, by slot; None if `holder` isn't (or no longer is)
    the bazaar's."""
    head, size = struct.unpack("<2I", mem.read(holder, 8))
    # (before it: a number that isn't always 15, 31 for a bazaar not set up, then one that is
    # usually 0, but not always: neither is checked)
    if size > SLOTS or mem.read(holder + 8, 8) != TAIL:
        return None
    return walk_items(mem, head, size, SLOTS)


def walk_items(mem, head, size, slots, full=False, si=False):
    """[(slot, item, count)] in a tree of item records (the bazaar's, a depository box's: like the
    inventory's), by slot; None if it isn't one of `size` items in `slots` slots. `full`: (slot,
    item, count, tarot, soul stone) each (TAROT_AT, SOUL_AT in a record). `si`: and the items its
    S2 and S3 come from at the end of each (SI_STATS_AT, SI_SPECIAL_AT; -1: its own)."""
    if size > slots or mem.read(head + RD.ITEM_NIL, 1) != b"\x01":
        return None
    root = struct.unpack("<I", mem.read(head + 4, 4))[0]
    out, todo, seen = [], [root], {head}
    while todo:
        n = todo.pop()
        if n in seen or not n:
            continue
        seen.add(n)
        if len(seen) > slots + 1:
            return None
        raw = mem.read(n, RECORD_AT + (SI_SPECIAL_AT + 4 if si else SOUL_AT + 2))   # (one read: the node and its record)
        left, _, right = struct.unpack_from("<3I", raw)
        slot, _, again, item = struct.unpack_from("<4I", raw, RECORD_AT)
        if slot != again or slot >= slots or not item:
            return None
        count = struct.unpack_from("<H", raw, RECORD_AT + COUNT_AT)[0]
        row = (slot, item, count or 1)
        if full:
            row += struct.unpack_from("<2H", raw, RECORD_AT + TAROT_AT)
        if si:
            row += struct.unpack_from("<2i", raw, RECORD_AT + SI_STATS_AT)
        out.append(row)
        todo += [left, right]
    return sorted(out) if len(out) == size else None


def read_boxes(mem, post_holder, full=False, si=False):
    """[[(slot, item, count)] per box] in the depository, from the bazaar's holder (the boxes'
    holders are BOXES_BEFORE_POST before it); None if they aren't there."""
    at = post_holder - BOXES_BEFORE_POST
    boxes = []
    for i in range(BOXES):
        head, count = struct.unpack("<2I", mem.read(at + BOX_ENTRY * i, 8))
        if not head or head & 3:
            return None
        got = walk_items(mem, head, count, BOX_SLOTS, full, si)
        if got is None:
            return None
        boxes.append(got)
    return boxes


def loaded_boxes(mem, post_holder):
    """[bool per box]: whether the game has that box's items (the player opened it in this game
    session); None if those bytes aren't 0 or 1 (not the boxes' holder)."""
    raw = mem.read(post_holder - BOXES_BEFORE_POST - LOADED_BEFORE, BOXES)
    return [b == 1 for b in raw] if all(b in (0, 1) for b in raw) else None


def _holds(mem, holder):
    """Whether `holder` (from an earlier search) still has the bazaar's shape."""
    try:
        return walk_post(mem, holder) is not None
    except Exception:
        return False


def find_post(pid, mem):
    """Look through the client's memory for holders of the bazaar's shape (see the module's
    notes): their addresses. The game has more than the one of your bazaar (an empty one in its
    own data, say): the one with items in it is yours."""
    found = []
    with SCAN_LOCK:
        for region, size, base, data in _regions(pid, ANY_SIZE):
            i = data.find(TAIL)
            while i != -1:
                at = base + i - 8
                if i >= 16 and at % 4 == 0:
                    try:
                        if walk_post(mem, at) is not None and at not in found:
                            found.append(at)
                    except Exception:
                        pass
                i = data.find(TAIL, i + 4)
    return found


def in_program(pid, addresses):
    """Those of `addresses` in the game program's own data (Windows: memory of the program's
    file, MEM_IMAGE): the game's look-alike of the bazaar and depository is there, yours never
    (made at login). An empty set if Windows can't be asked."""
    import ctypes
    from .memscan import MBI as _MBI, kernel32
    out = set()
    if not pid or not addresses:
        return out
    k32 = kernel32()
    h = k32.OpenProcess(0x0400, False, pid)              # QUERY_INFORMATION
    if not h:
        return out
    try:
        for a in addresses:
            mbi = _MBI()
            if k32.VirtualQueryEx(h, ctypes.c_void_p(a), ctypes.byref(mbi), ctypes.sizeof(mbi)) and \
                    mbi.Type == MEM_IMAGE:
                out.add(a)
    finally:
        k32.CloseHandle(h)
    return out


def posted_items(mem, holders):
    """([(slot, item, count)] of the holder that has items ([] if none has), the holders still
    of that shape)."""
    items, still = [], []
    for holder in holders:
        try:
            got = walk_post(mem, holder)
        except Exception:
            got = None
        if got is not None:
            still.append(holder)
            if got and not items:
                items = got
    return items, still


class BazaarPost(GameWindow):
    """Your bazaar's and depository's holders in a client's memory. The game has a look-alike of
    them in the game program's own data (empty, never yours: in_program tells it apart, even when
    all of yours is empty too); yours is made at login, and anew after re-entering the game."""

    window_class = POST_CLASS

    def __init__(self, client):
        super().__init__(client)
        self.holders = []            # every holder of the bazaar's shape found (yours and the look-alike)
        self.look_alikes = set()     # those of them in the game program's own data
        self.looking = False
        self.looked_at = 0.0
        self.look_every = YOURS_LOOK
        self.fresh = False           # the next search skips finds.json
        self.me = None               # the character's entity number the holders were found under

    def _me(self):
        try:
            return self.client.reads.me()
        except Exception:
            return None

    def yours(self):
        """Your holders (not the game's look-alike): [] while they aren't found."""
        return [h for h in self.holders if h not in self.look_alikes]

    def found_yours(self):
        return bool(self.yours())

    def check_reentry(self):
        """Re-entering the game (the character's entity number changes; a zone change keeps it):
        the game frees your bazaar and depository while you're out (only the look-alike stays)
        and makes them anew, often where they were, some seconds after you're back. So they're
        looked for again then (not from finds.json), and again soon while not found."""
        me = self._me()
        if not self.holders or me is None:
            return
        if self.me is None:
            self.me = me                 # (found while the entity couldn't be read)
        elif me != self.me:
            log.info("%s: back in the game: the bazaar and the depository looked for again", self.client.label())
            self.holders, self.me, self.looked_at, self.fresh = [], None, 0.0, True
            self.look_every = YOURS_LOOK

    def _start(self):
        self.looking = True
        threading.Thread(target=self._look, args=(self._me(),), daemon=True, name="bazaar search").start()

    def _look(self, me=None):
        """In the background: the holders where an earlier search found them while this game
        runs (finds.json: CLEAR-B started again; only if yours is among them), else a search. On
        a handle of its own."""
        from .bundle import memory as M
        found, alike, pid, m = [], set(), self.client.pid, None
        try:
            m = M.Memory(pid)
            kept = [] if self.fresh else [h for h in finds.get(pid, "bazaar holders") or [] if isinstance(h, int)]
            self.fresh = False
            if kept and finds.get(pid, "bazaar me") in (None, me) and all(_holds(m, h) for h in kept):
                alike = in_program(pid, kept)
                if any(h not in alike for h in kept):
                    found = kept
                    log.info("%s: the bazaar's holders, as found before", self.client.label())
            if not found:
                found = find_post(pid, m)
                alike = in_program(pid, found)
                if any(h not in alike for h in found):
                    finds.put(pid, "bazaar holders", found)
                    finds.put(pid, "bazaar me", me)
        except Exception as e:
            log.debug("%s: the bazaar search failed: %s", self.client.label(), e)
        finally:
            if m is not None:
                try:
                    m.close()
                except Exception:
                    pass
        mine = [h for h in found if h not in alike]
        self.holders, self.look_alikes, self.looking = found, alike, False
        self.me = me if mine else None
        self.looked_at = time.monotonic()
        if mine:
            self.look_every = YOURS_LOOK
        log.info("%s: %s holders of the bazaar's shape found (%s yours)", self.client.label(), len(found),
                 len(mine))

    def items(self):
        """[(slot, item, count)] in the bazaar, or None while they aren't known (being looked for)."""
        self.check_reentry()
        if self.holders:
            items, self.holders = posted_items(self.client.mem, self.holders)
            if self.found_yours():
                return items
            # (yours gone, a re-login say, or not found yet: look again)
        self.look_again()
        return None

    def boxes(self, full=False, si=False):
        """[[(slot, item, count)] per box] in the depository, or None while they aren't known (they
        are found with the bazaar). `full`, `si`: read_boxes'."""
        return self.boxes_state(full, si)[0]

    def boxes_state(self, full=False, si=False):
        """(boxes, loaded): boxes() and, per box, whether the game has its items (loaded_boxes;
        None if unknown). (None, None) while yours aren't found: never the look-alike's."""
        self.check_reentry()
        best, best_loaded, score = None, None, None
        for holder in self.yours():
            try:
                got = read_boxes(self.client.mem, holder, full, si)
            except Exception:
                got = None
            if got is None:
                continue
            try:
                loaded = loaded_boxes(self.client.mem, holder)
            except Exception:
                loaded = None                    # (unknown: depot_memory keeps nothing then)
            mine = (sum(loaded or ()), sum(map(len, got)))
            if score is None or mine > score:
                best, best_loaded, score = got, loaded, mine
        if best is not None:
            return best, best_loaded
        self.look_again()
        return None, None

    def look_again(self):
        """Search again while yours isn't found (none yet, or gone): at once the first time, then
        after YOURS_LOOK seconds, twice as long after each try, up to LOOK_MOST (a search reads
        all of the game's memory). Nothing while yours is found."""
        if self.found_yours() or self.looking:
            return
        if not self.holders and self.looked_at == 0.0:
            self._start()                        # (the first search: from finds.json)
            return
        if time.monotonic() - self.looked_at >= self.look_every:
            self.look_every = min(self.look_every * 2, LOOK_MOST)
            self.fresh = True
            self._start()

    def searching(self):
        return self.looking


class ItemList:
    """A scrolling list of items drawn on one canvas (hundreds of rows stay quick: a row is a few
    canvas items, not widgets). Rows: ("title", text), ("note", text), ("item", item, name, count
    or None); each item row shows its price and ends with Check, which shows its prices. When
    only amounts change, only those numbers are redrawn."""

    def __init__(self, panel, parent):
        self.panel = panel
        self.frame = tk.Frame(parent, bg=T.CARD)
        self.canvas = tk.Canvas(self.frame, bg=T.CARD, highlightthickness=0, bd=0, width=WIDTH - 22, height=1)
        self.bar = ttk.Scrollbar(self.frame, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.rows = None
        self.scrolling = False           # (whether the bar is packed: kept here, Tk can't tell while hidden)
        self.counts = {}                 # row index -> its amount's canvas item
        self.links = {}                  # a Check's canvas item -> (item, name)
        self.fitted = {}                 # (name, width) -> the name, shortened to fit
        self.waiting = []                # [(canvas item, item)] whose icons are still to load
        self.loading = None              # the next batch of icons, scheduled
        self.font, self.small = tkfont.Font(font=T.FONT), tkfont.Font(font=T.FONT_SMALL)
        self.canvas.tag_bind("check", "<Button-1>", self._click)
        self.canvas.tag_bind("check", "<Enter>", lambda e: self._hover(True))
        self.canvas.tag_bind("check", "<Leave>", lambda e: self._hover(False))
        self.canvas.bind("<MouseWheel>", self._wheel)

    def pack(self, **kw):
        self.frame.pack(**kw)

    def _color(self, value):
        return popups.color(self.canvas, value)

    def _current(self):
        ids = self.canvas.find_withtag("current")
        return ids[0] if ids else None

    def _click(self, _):
        link = self.links.get(self._current())
        if link:
            self.panel._open(*link)

    def _hover(self, on):
        i = self._current()
        if i in self.links:
            self.canvas.itemconfigure(i, fill=self._color(T.TEXT if on else T.ACCENT_HI))
            self.canvas.configure(cursor="hand2" if on else "")

    def _wheel(self, e):
        if self.scrolling:
            self.canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")

    def _fit(self, name, width):
        key = (name, width)
        if key not in self.fitted:
            text = name
            if self.font.measure(text) > width:
                while text and self.font.measure(text + "…") > width:
                    text = text[:-1]
                text = text.rstrip() + "…"
            self.fitted[key] = text
        return self.fitted[key]

    def show(self, rows):
        """Show `rows` (see the class): drawn again only when they changed."""
        if rows == self.rows:
            return
        old, self.rows = self.rows, rows
        if old is not None and len(old) == len(rows) and all(
                a[:3] == b[:3] for a, b in zip(old, rows)):            # only amounts changed
            for i, (a, b) in enumerate(zip(old, rows)):
                if a != b and i in self.counts:
                    self.canvas.itemconfigure(self.counts[i], text=f"{b[3]:,}")
            return
        self._draw(rows)

    def _load_icons(self):
        """A few icons at a time (an icon's first load reads and scales its picture file: hundreds
        at once would stop the app's window for a moment), the top rows first."""
        self.loading = None
        batch, self.waiting = self.waiting[:ICONS_AT_ONCE], self.waiting[ICONS_AT_ONCE:]
        for canvas_item, item in batch:
            image = self.panel.icon(item, ICON)
            if image is not None:
                try:
                    self.canvas.itemconfigure(canvas_item, image=image)
                except tk.TclError:
                    return                       # (the list was closed)
        if self.waiting:
            self.loading = self.canvas.after(1, self._load_icons)

    def _draw(self, rows):
        c = self.canvas
        if self.loading is not None:
            c.after_cancel(self.loading)
            self.loading = None
        c.delete("all")
        self.counts, self.links, self.waiting = {}, {}, []
        height = sum(ROW_H if r[0] == "item" else TITLE_H for r in rows)
        scrolls = height > LIST_H
        width = WIDTH - 22 - (BAR_W if scrolls else 0)
        check_w = self.font.measure("Check")
        price_w = self.small.measure("from 999.9M")
        text, faint, muted, link = (self._color(v) for v in (T.TEXT, T.FAINT, T.MUTED, T.ACCENT_HI))
        market = getattr(self.panel, "market", None)
        if market is not None and not market.ready():
            link = faint                          # (no prices yet: Check greyed; the line below says why)
        y = 0
        for i, row in enumerate(rows):
            if row[0] != "item":
                c.create_text(2, y + TITLE_H / 2 + (2 if row[0] == "title" and i else 0), anchor="w",
                              text=row[1], fill=faint, font=T.FONT_SMALL if row[0] == "title" else T.FONT)
                y += TITLE_H
                continue
            _, item, name, count = row
            mid = y + ROW_H / 2
            image = self.panel.icon(item, ICON) if self.panel.icon_ready(item) else None
            picture = c.create_image(2 + ICON / 2, mid, image=image or "")
            if image is None and not self.panel.icon_ready(item):
                self.waiting.append((picture, item))
            right = width - 4
            check = c.create_text(right, mid, anchor="e", text="Check", fill=link, font=T.FONT, tags=("check",))
            self.links[check] = (item, name)
            right -= check_w + 10
            price, tone = self.panel.price_text(item)
            c.create_text(right, mid, anchor="e", text=price, fill=self._color(tone), font=T.FONT_SMALL)
            right -= price_w + 8
            if count is not None:
                self.counts[i] = c.create_text(right, mid, anchor="e", text=f"{count:,}", fill=muted, font=T.FONT)
                right -= self.font.measure(f"{count:,}") + 12
            c.create_text(ICON + 10, mid, anchor="w", text=self._fit(name, right - ICON - 10), fill=text,
                          font=T.FONT)
            y += ROW_H
        c.configure(width=width, height=min(height, LIST_H), scrollregion=(0, 0, width, height))
        if scrolls != self.scrolling:
            self.scrolling = scrolls
            if scrolls:
                self.bar.pack(side="right", fill="y")
            else:
                self.bar.pack_forget()
        if not scrolls:
            c.yview_moveto(0)
        if self.waiting:
            self.loading = c.after(1, self._load_icons)


class PostOnly:
    """In place of the price check while the Bazaar plugin is off (plugins.py): no panel, nothing
    read or fetched, only the search for your bazaar and depository (BazaarPost), which looks only
    when something asks for it: the Gear Swapper's boxes, Item Lookup's SI'd pieces."""

    def __init__(self, client):
        self.post = BazaarPost(client)

    def tick(self):
        pass

    def hide(self):
        pass

    def close(self):
        pass


class PriceCheck(GamePanel):
    """The price check panel beside a client's Bazaar Post, while it is open."""

    title = "CLEAR-B Overlay: price check"
    setting = "bazaar_price_check"
    TAG_UNDER = True                # its price tag: under the Bazaar Post's − and × (its title is long)

    def __init__(self, app, client):
        super().__init__(app, client)
        self.post = BazaarPost(client)
        self.flags = ItemFlags(client.mem, getattr(client, "pid", None))
        self.read_at = 0.0
        self.carried = None              # [(item, name, count)] in the inventory (None: not known yet)
        self.posted = None               # [(item, name, count)] in the bazaar (None: not known yet)
        self.shown = {}                  # what each list shows now (rebuilt only on a change)
        self.market = PR.shared(app)     # (one copy of the prices for every panel)
        self.prices_seen = None          # the copy of the prices the lists were drawn with
        self.detail = None               # (item, name) whose prices show, or None
        self.map_of = None               # the Listing whose stall's map shows, or None
        # Its × collapses it to a price-tag button on the window's title bar (the depository's
        # panel starts so); a click on the tag opens it again as it was (hidden, not rebuilt)
        self.opened = True
        self.anchor = self.post                 # the game window the button sits on
        self.button = PanelButton(self)
        self.spot, self.spot_for = None, None   # where the button goes, and for which window place

    def name_of(self, item):
        names = getattr(self.app, "item_names", None)
        return (names.get(item) if names is not None else None) or _known_names().get(str(item))

    def keep(self, item):
        return listable(self.flags(item))

    def _known(self, items):
        """Whether these items' flags are all known; if not, they are looked up in the background
        and the lists are read again soon after."""
        missing = [i for i in set(items) if self.flags.peek(i) is MISSING]
        if missing:
            self.flags.fetch(missing)
            self.read_at = time.monotonic() - READ_EVERY + FLAGS_AGAIN
        return not missing

    def keep_known(self, item):
        flags = self.flags.peek(item)
        return flags is not MISSING and listable(flags)

    # ------------------------------------------------------------ the button

    def wanted(self):
        return self.opened

    def toggle(self):
        self.opened = not self.opened
        self.button.draw()
        if not self.opened:
            self.hide_panel()

    def _spot(self):
        """The button's place in the game window, by the game's own small buttons at the title
        bar's right end (their size says the interface's scale): right under them (TAG_UNDER), or
        on the title bar left of them."""
        x, y, w, h = self.anchor.rect(self.win)
        if self.spot_for != (self.win, x, y, w, h):
            small = []
            for k in self.client.reads.children(self.win) or ():
                kx, ky, kw, kh = self.anchor.rect(k)
                if 0 < kw == kh < 30 and ky - y < 20 and kx - x > w / 2:
                    small.append((kx, ky, kw))
            scale = min(small)[2] / SMALL_BUTTON if small else 1.0
            size = PanelButton.SIZE + 2
            if self.TAG_UNDER and small:
                right = max(kx + kw for kx, _, kw in small)
                bottom = max(ky + kw for _, ky, kw in small)
                self.spot = (right - size, bottom + 3 * scale)
            else:
                left = min(small)[0] if small else x + w - 30 * scale
                self.spot = (left - size - 6 * scale, y + (TITLE_BAR * scale - size) / 2)
            self.spot_for = (self.win, x, y, w, h)
        return self.spot

    def decorate(self):
        x0, y0, _, _ = client_origin_and_size(self.client.hwnd)
        bx, by = self._spot()
        self.button.place(x0 + bx, y0 + by)

    def closed(self):
        self.button.hide()                   # (collapsed or not, it stays so for next time)

    def hide(self):
        super().hide()
        self.button.hide()

    def close(self):
        super().close()
        self.button.close()

    def price_text(self, item):
        """(text, colour) of an item's price in a list: its median, else the cheapest on sale."""
        if not self.market.ready():
            return ("…", T.FAINT) if not self.market.error else ("", T.FAINT)
        ip = self.market.item(item)
        if ip is None:
            return "no sales", T.FAINT
        usual, _ = ip.usual()
        if usual:
            return "≈ " + PR.macca(usual), T.MUTED
        cheapest = ip.cheapest()
        if cheapest is not None:
            return "from " + PR.macca(cheapest.each), T.MUTED
        return "few sales", T.FAINT

    # ------------------------------------------------------------ the panel

    def build(self, body):
        head = tk.Frame(body, bg=T.CARD)
        head.pack(fill="x")
        T.label(head, "Price check", font=T.FONT_HEAD).pack(side="left")
        shut = T.label(head, "×", fg=T.MUTED, font=("Segoe UI", 12), cursor="hand2")
        shut.pack(side="right", padx=(10, 0))
        shut.bind("<Button-1>", lambda e: self.toggle())          # (to the price tag on the window)
        shut.bind("<Enter>", lambda e: shut.configure(fg=T.TEXT))
        shut.bind("<Leave>", lambda e: shut.configure(fg=T.MUTED))
        T.label(head, "new-moon-bazaars.link", fg=T.FAINT, font=T.FONT_SMALL).pack(side="right")
        self.body = body
        tabs = self.tabs = tk.Frame(body, bg=T.CARD)
        tabs.pack(fill="x", pady=(6, 0))
        self.tab_labels = {}
        for key, text in reversed(TABS):        # (on the right, in their order)
            cell = tk.Frame(tabs, bg=T.CARD)
            cell.pack(side="right", padx=(14, 0))
            label = T.label(cell, text, font=T.FONT_BOLD, cursor="hand2")
            label.pack()
            line = tk.Frame(cell, bg=T.CARD, height=2)
            line.pack(fill="x", pady=(2, 0))
            for w in (cell, label):
                w.bind("<Button-1>", lambda e, k=key: self._pick_tab(k))
            self.tab_labels[key] = (label, line)
        self.rule = tk.Frame(body, bg=T.BORDER, height=1)
        self.rule.pack(fill="x")
        self.pages = {"buying": tk.Frame(body, bg=T.CARD), "listing": tk.Frame(body, bg=T.CARD)}
        # Buying: look up any item
        buying = self.pages["buying"]
        self.typing = None                      # the search waiting for a pause in the typing
        self.field = self.search_field(buying, self._typed)
        self.field.bind("<Return>", lambda e: self._open_first())
        self.hint = T.label(buying, HINT, fg=T.FAINT, font=T.FONT_SMALL, anchor="w", justify="left",
                            wraplength=WIDTH - 30)
        self.hint.pack(fill="x", pady=(6, 0))
        self.found = ItemList(self, buying)
        self.found.pack(fill="both", expand=True, pady=(4, 0))
        # Selling: what's in your bazaar and inventory, with a search box of its own
        self.filtering = None
        self.filter = self.search_field(self.pages["listing"], self._filter_typed)
        self.lists = ItemList(self, self.pages["listing"])
        self.lists.pack(fill="both", expand=True, pady=(6, 0))
        self.tab = None
        self._pick_tab(self.app.settings.get("bazaar_tab", "listing"))
        self.details = tk.Frame(body, bg=T.CARD)      # an item's prices (Check), instead of the tabs
        self.status = T.label(body, "", fg=T.FAINT, font=T.FONT_SMALL, anchor="w", justify="left",
                              wraplength=WIDTH - 30)
        self.status.pack(side="bottom", fill="x", pady=(6, 0))

    def _pick_tab(self, key):
        key = key if key in self.pages else "listing"
        if key == self.tab:
            return
        self.tab = key
        if self.app.settings.get("bazaar_tab") != key:
            self.app.settings["bazaar_tab"] = key
            save = getattr(self.app, "save_settings", None)
            if save:
                save()
        for k, (label, line) in self.tab_labels.items():
            label.configure(fg=T.TEXT if k == key else T.MUTED)
            line.configure(bg=T.ACCENT if k == key else T.CARD)
        for k, page in self.pages.items():
            if k == key:
                page.pack(fill="both", expand=True)
            else:
                page.pack_forget()
        self.geometry = None                    # (its height changes)

    def _open(self, item, name):
        """Check: the item's prices, in the panel."""
        log.info("price check: %s (%s)", name, item)
        self.detail = (item, name)
        self.tabs.pack_forget()
        self.rule.pack_forget()
        for page in self.pages.values():
            page.pack_forget()
        self.details.pack(fill="both", expand=True, pady=(6, 0))
        self._show_details()
        self.geometry = None

    def _back(self):
        self.detail = self.map_of = None
        self.details.pack_forget()
        self.tabs.pack(fill="x", pady=(6, 0), before=self.status)
        self.rule.pack(fill="x", before=self.status)
        tab, self.tab = self.tab, None
        self._pick_tab(tab)

    def _website(self, item, name):
        url = link(item, name)
        try:
            webbrowser.open(url)
        except Exception as e:
            log.warning("can't open the browser for %s: %s", url, e)

    def _show_details(self):
        """The prices of the item Check was clicked on: the sales figures, the cheapest on sale,
        every listing (cheapest per item first) and where it is."""
        for w in self.details.winfo_children():
            w.destroy()
        item, name = self.detail
        d = self.details
        head = tk.Frame(d, bg=T.CARD)
        head.pack(fill="x")
        back = T.label(head, "← Back", fg=T.ACCENT_HI, cursor="hand2")
        back.pack(side="left")
        back.bind("<Button-1>", lambda e: self._back())
        site = T.label(head, "Open on Website ↗", fg=T.ACCENT_HI, cursor="hand2")
        site.pack(side="right")
        site.bind("<Button-1>", lambda e: self._website(item, name))
        title = tk.Frame(d, bg=T.CARD)
        title.pack(fill="x", pady=(8, 4))
        image = self.icon(item, ICON)
        if image is not None:
            tk.Label(title, image=image, bg=T.CARD).pack(side="left", padx=(0, 6))
        T.label(title, name, font=T.FONT_BOLD, wraplength=WIDTH - 60, justify="left").pack(side="left")
        wishlist = getattr(getattr(self, "app", None), "wishlist", None)
        if wishlist is not None:                 # (Add to wishlist, or: on it, at most ...; wishlist.py)
            wishlist.panel_row(self, d, item, name)
        if not self.market.ready():
            T.label(d, "Loading prices…", fg=T.MUTED).pack(anchor="w")
            self.detail_key = (item, None)
            return
        ip = self.market.item(item)
        self.detail_key = (item, id(self.market.data))
        if ip is None:
            T.label(d, "No sales recorded and no current listings.", fg=T.MUTED).pack(anchor="w")
            return
        sales = ip.sales
        recent = ip.recent_median()
        if sales is None and not recent:
            T.label(d, "No sales recorded yet.", fg=T.MUTED).pack(anchor="w")
        elif sales is None or sales.median is None:
            if recent:
                T.label(d, f"7-day median {PR.macca(recent)} each", font=T.FONT_BOLD).pack(anchor="w")
                T.label(d, f"Based on {len(ip.recent)} unmodified sales over the last 7 days (not enough data for "
                           "a full median)", fg=T.MUTED, font=T.FONT_SMALL, wraplength=WIDTH - 30,
                        justify="left").pack(anchor="w")
            else:
                T.label(d, "Not enough unmodified sales to calculate a median price.", fg=T.MUTED).pack(anchor="w")
        else:
            T.label(d, f"Median {PR.macca(sales.median)} each", font=T.FONT_BOLD).pack(anchor="w")
            T.label(d, f"The middle half of sales fell between {PR.macca(sales.low)} and {PR.macca(sales.high)}",
                    fg=T.MUTED, font=T.FONT_SMALL).pack(anchor="w")
        if sales is not None:
            line = f"{sales.count:,} sold since 2026-10-11 · {sales.last7:,} in the last 7 days"
            if sales.modified:
                line += f" · {sales.modified:,} modified"
            T.label(d, line, fg=T.MUTED, font=T.FONT_SMALL).pack(anchor="w", pady=(2, 0))
        cheapest = ip.cheapest()
        if cheapest is None:
            T.label(d, "No current listings.", fg=T.MUTED).pack(anchor="w", pady=(8, 0))
            return
        T.label(d, "ON SALE NOW", fg=T.FAINT, font=T.FONT_LABEL).pack(anchor="w", pady=(10, 2))
        grid = tk.Frame(d, bg=T.CARD)
        grid.pack(fill="x")
        grid.columnconfigure(2, weight=1)
        now = time.time()
        for r, l in enumerate(ip.listings[:MOST_LISTINGS]):
            best = l is cheapest
            color = T.GREEN if best else T.TEXT
            T.label(grid, PR.macca(l.each), fg=color, font=T.FONT_BOLD if best else T.FONT).grid(
                row=r, column=0, sticky="w", pady=1)
            stack = f"×{l.quantity:,} ({PR.macca(l.cost)})" if l.quantity > 1 else ""
            T.label(grid, stack, fg=T.MUTED, font=T.FONT_SMALL).grid(row=r, column=1, sticky="w", padx=(6, 0))
            where = l.zone + (f" · stall {l.stall}" if l.stall else "")
            who = ", ".join(x for x in (l.title, f"by {l.by}" if l.by else "") if x)
            if who:
                where = who + " · " + where
            if l.modified:
                where = "modified · " + where
            if l.since:
                where += f" · {'over ' if l.at_least else ''}{PR.ago(now - l.since)}"
            T.label(grid, where, fg=T.MUTED, font=T.FONT_SMALL, anchor="w", justify="left",
                    wraplength=WIDTH - 210).grid(row=r, column=2, sticky="w", padx=(8, 0))
            if l.position is not None:
                pin = T.label(grid, "Map", fg=T.ACCENT_HI, font=T.FONT_SMALL, cursor="hand2")
                pin.grid(row=r, column=3, sticky="e", padx=(6, 0))
                pin.bind("<Button-1>", lambda e, at=l: self._show_map(at))
        if len(ip.listings) > MOST_LISTINGS:
            T.label(d, f"… and {len(ip.listings) - MOST_LISTINGS} more. Select Open on Website to see all.", fg=T.FAINT,
                    font=T.FONT_SMALL).pack(anchor="w", pady=(4, 0))

    # ------------------------------------------------------------ a stall's map

    def _show_map(self, listing):
        """Where `listing`'s stall is: every stall of its zone the prices know of (the zone's
        layout, as far as the stalls show it), that one marked, and you, live, while you're in
        that zone."""
        self.map_of = listing
        self.map_key = None                     # (a new canvas: drawn whatever the last one showed)
        self.trail = None                       # (x, y) where your heading was last taken
        self.heading = None
        for w in self.details.winfo_children():
            w.destroy()
        d = self.details
        head = tk.Frame(d, bg=T.CARD)
        head.pack(fill="x")
        back = T.label(head, "← Back", fg=T.ACCENT_HI, cursor="hand2")
        back.pack(side="left")
        back.bind("<Button-1>", lambda e: self._leave_map())
        who = ", ".join(x for x in (listing.title, f"by {listing.by}" if listing.by else "") if x)
        T.label(d, f"{listing.zone} · stall {listing.stall}", font=T.FONT_BOLD).pack(anchor="w", pady=(8, 0))
        if who:
            T.label(d, who, fg=T.MUTED, font=T.FONT_SMALL).pack(anchor="w")
        self.map_canvas = tk.Canvas(d, width=MAP_W, height=MAP_H, bg=T.BG, highlightthickness=1,
                                    highlightbackground=T.BORDER)
        self.map_canvas.pack(pady=(6, 0))
        self.map_note = T.label(d, "", fg=T.MUTED, font=T.FONT_SMALL, anchor="w", justify="left",
                                wraplength=WIDTH - 30)
        self.map_note.pack(fill="x", pady=(4, 0))
        self.geometry = None
        self._draw_map()

    def _leave_map(self):
        self.map_of = None
        self._show_details()

    def _me(self):
        """(zone, x, y) of your character, or None."""
        try:
            reads = self.client.reads
            at = reads.position(reads.me())
            return int(reads.zone()), float(at["x"]), float(at["y"])
        except Exception:
            return None

    def _zone_map(self, zone_id):
        """(Tk image, (x0, y0, pixels per zone unit)) of the game's own map of zone `zone_id`, or
        None for a zone without one."""
        if zone_id not in ZONE_MAPS:
            return None
        cache = self.__dict__.setdefault("zone_maps", {})
        if zone_id not in cache:
            try:
                cache[zone_id] = tk.PhotoImage(master=self.details, file=asset(os.path.join("maps", f"{zone_id}.png")))
            except (tk.TclError, OSError) as e:
                log.debug("no map picture for zone %s: %s", zone_id, e)
                cache[zone_id] = None
        return (cache[zone_id], ZONE_MAPS[zone_id]) if cache[zone_id] is not None else None

    def _draw_map(self):
        listing = self.map_of
        c = self.map_canvas
        me = self._me()
        # (every poll while it shows: drawn again only when you moved or the prices changed)
        key = (listing.stall, me, id(self.market.data), id(self.market.seen))
        if key == getattr(self, "map_key", None):
            return
        self.map_key = key
        c.delete("all")
        busy = dict(self.market.stalls(listing.zone_id))          # (something on sale now)
        stalls = {**self.market.known_stalls(listing.zone_id), **busy}   # and those seen before
        stalls[listing.stall] = listing.position
        here = me is not None and me[0] == listing.zone_id
        picture = self._zone_map(listing.zone_id)
        if picture is not None:
            # the game's own map of the zone (its grid measured: ZONE_MAPS), everything on it
            image, (x0, y0, per_unit) = picture
            c.configure(width=image.width(), height=image.height())
            c.create_image(0, 0, image=image, anchor="nw")

            def spot(x, y):                     # (the zone's y is upward, the picture's downward)
                return x0 + x * per_unit, y0 - y * per_unit
        else:
            points = list(stalls.values()) + ([me[1:]] if here else [])
            xs, ys = [p[0] for p in points], [p[1] for p in points]
            span_x, span_y = max(max(xs) - min(xs), 1.0), max(max(ys) - min(ys), 1.0)
            pad = 18
            scale = min((MAP_W - 2 * pad) / span_x, (MAP_H - 2 * pad) / span_y)
            left = pad + (MAP_W - 2 * pad - span_x * scale) / 2
            top = pad + (MAP_H - 2 * pad - span_y * scale) / 2
            c.configure(width=MAP_W, height=MAP_H)

            def spot(x, y):                     # (the zone's y is upward, the canvas's downward)
                return left + (x - min(xs)) * scale, top + (max(ys) - y) * scale
        faint, accent, you, empty = (popups.color(c, v) for v in (
            T.MUTED if picture else T.FAINT, T.GREEN, T.PINK, T.FAINT if picture else T.BORDER))
        for stall, (x, y) in stalls.items():
            if stall != listing.stall:
                cx, cy = spot(x, y)
                r = 3 if stall in busy else 2
                c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=faint if stall in busy else empty, outline="")
        tx, ty = spot(*listing.position)
        if here:
            mx, my = spot(me[1], me[2])
            c.create_line(mx, my, tx, ty, fill=you, dash=(3, 4))
        c.create_oval(tx - 11, ty - 11, tx + 11, ty + 11, outline=accent, width=2)
        c.create_oval(tx - 5, ty - 5, tx + 5, ty + 5, fill=accent, outline="")
        if not here:
            elsewhere = "You are not in this zone" if me is not None else "Your position could not be read"
            self.map_note.configure(text=f"{elsewhere}: stall located in {listing.zone}. Other stalls are shown "
                                         "in grey; highlighted stalls have current listings, and smaller markers "
                                         "indicate previously seen stalls.")
            return
        import math
        x, y = me[1], me[2]
        if self.trail is None or math.hypot(x - self.trail[0], y - self.trail[1]) >= MOVED:
            if self.trail is not None:
                self.heading = math.atan2(y - self.trail[1], x - self.trail[0])
            self.trail = (x, y)
        if self.heading is not None:            # an arrow the way you last walked
            a = self.heading
            tip = (mx + 13 * math.cos(a), my - 13 * math.sin(a))
            wing = [(mx + 6 * math.cos(a + w), my - 6 * math.sin(a + w)) for w in (2.5, -2.5)]
            c.create_polygon(tip[0], tip[1], wing[0][0], wing[0][1], mx, my, wing[1][0], wing[1][1],
                             fill=you, outline="")
        else:
            c.create_oval(mx - 5, my - 5, mx + 5, my + 5, fill=you, outline="")
        dx, dy = listing.position[0] - x, listing.position[1] - y
        far = math.hypot(dx, dy)
        line = "You have arrived" if far < 150 else f"Approximately {far:,.0f} away, {PR.bearing(dx, dy)} from you"
        self.map_note.configure(text=f"{line}. You are shown in pink; the arrow marks your last direction of "
                                     "travel. Other stalls are grey. Highlighted stalls have current listings, "
                                     "while smaller markers indicate previously seen stalls.")

    def _open_first(self):
        found = search(_known_names(), self.text.get(), 1, self.keep)
        if found:
            self._open(*found[0])
        return "break"

    def _typed(self):
        """A key in the search box: search once the typing pauses (not at every letter)."""
        if self.typing is not None:
            self.top.after_cancel(self.typing)
        self.typing = self.top.after(TYPING_PAUSE_MS, self._show_found)

    def _show_found(self):
        self.typing = None
        text = self.text.get()
        if self.shown.get("found") == text:
            return
        self.shown["found"] = text
        found = search(_known_names(), text, FOUND, self.keep) if text.strip() else []
        if not text.strip():
            hint = HINT
        elif not found:
            hint = "No matching item can be listed in a bazaar."
        elif len(found) >= FOUND:
            hint = f"Showing the first {FOUND} results. Enter more of the item name to narrow the search."
        else:
            hint = f"{len(found)} found"
        self.hint.configure(text=hint)
        self.found.show([("item", item, name, None) for item, name in found])

    def sections(self):
        """The Selling tab's lists: [(title, [(item, name, count)] or None while not known, what an
        empty one says)]."""
        return [("In your bazaar", self.posted, "No items listed"),
                ("In your inventory", self.carried, "No items that can be listed in a bazaar")]

    def _filter_typed(self):
        """A key in the Selling tab's search box: filter once the typing pauses."""
        if self.filtering is not None:
            self.top.after_cancel(self.filtering)
        self.filtering = self.top.after(TYPING_PAUSE_MS, self._filtered)

    def _filtered(self):
        self.filtering = None
        self.lists.canvas.yview_moveto(0)
        self._show_lists()

    def _show_lists(self):
        self.lists.show(listing_rows(self.sections(), self.filter.var.get()))

    def _place(self):
        x0, y0, cw, _ = client_origin_and_size(self.client.hwnd)
        x, y, w, h = self.post.rect(self.win)
        left = beside(x0, x, w, cw)
        self.put(WIDTH, left, y0 + y, at_least=h)

    # ------------------------------------------------------------ every poll

    def find(self):
        return self.post.window()

    def read(self):
        if time.monotonic() - self.read_at < READ_EVERY:
            return
        self.read_at = time.monotonic()
        try:
            inventory = self.client.reads.inventory() or {}
            if self._known(v[0] for v in inventory.values() if v[0]):
                self.carried = carried(inventory, self.name_of, self.keep_known)
        except Exception as e:
            log.debug("%s: the inventory can't be read: %s", self.client.label(), e)
        try:
            posted = self.post.items()
            self.posted = None if posted is None else [
                (item, self.name_of(item) or f"Item {item}", count) for _, item, count in posted]
        except Exception as e:
            log.debug("%s: the bazaar can't be read: %s", self.client.label(), e)

    def refresh(self):
        self.market.wanted()                     # (checks for new prices when they're due)
        if self.prices_seen is not self.market.data:          # new prices: draw the lists again
            self.prices_seen = self.market.data
            self.lists.rows = self.found.rows = None
            self.shown.pop("found", None)
            if self.text.get().strip():
                self._show_found()
        if self.map_of is not None:
            self._draw_map()                     # (you move: drawn again every time)
        elif self.detail is not None and getattr(self, "detail_key", None) != (
                self.detail[0], id(self.market.data) if self.market.ready() else None):
            self._show_details()
        text, old = self.market.status()
        if self.status.cget("text") != text:
            self.status.configure(text=text, fg=T.PINK if old else T.FAINT)
        self._show_lists()
        self._place()


# ---------------------------------------------------------------- the Item Depository

class DepotWindow(GameWindow):
    """A depository box's window: of the same class as the inventory's, told apart by its title,
    the box's name ("Item Depository" until renamed; the names come from the Item Depository
    List, `names`)."""

    window_class = DEPOT_CLASS

    def __init__(self, client, names=lambda: ()):
        super().__init__(client)
        self.names = names

    def is_it(self, c):
        # its title is a label of its own (asked each time: a closed window has none, and the
        # class's windows get their titles as they open)
        titles = {DEPOT_TITLE, *self.names()}
        return any(t in titles for _, t in self._texts(c, 1))


class DepotList(GameWindow):
    """The Item Depository List: the boxes' names, top to bottom (the boxes' order)."""

    window_class = LIST_CLASS

    def names(self, win):
        """One name per box row, the row's own name label (the list's other labels, an "Unused"
        one say, are no box's); [] unless all the boxes' rows show, each named."""
        rows = sorted((r for r in self.client.reads.children(win) or ()
                       if self._is(r, ROW_CLASS) and self._shown(r)), key=lambda r: self.rect(r)[1])
        names = []
        for r in rows:
            labels = [(self.rect(k)[1], t) for k, t in self._texts(r, 1) if t and not t.startswith("Expires")]
            if labels:
                names.append(min(labels)[1])           # (the name above, the expiry below it)
        return names if len(rows) == len(names) == BOXES else []


class PanelButton:
    """A small price-tag button drawn on a game window's title bar (a window of its own over the
    game): a click opens or closes its panel. Like the overlays' gears, it takes the focus while
    the cursor is on it, so the game doesn't see the click."""

    SIZE = 22

    def __init__(self, panel):
        self.panel = panel
        self.top = None
        self.visible = False
        self.hover = False
        self.geometry = None

    def _build(self):
        app = self.panel.app
        top = tk.Toplevel(app.root, bg=T.CARD)
        top.title("CLEAR-B Overlay: price check button")
        top.overrideredirect(True)
        not_closable(top)
        top.attributes("-topmost", True)
        top.withdraw()
        self.canvas = tk.Canvas(top, width=self.SIZE, height=self.SIZE, bg=T.CARD, highlightthickness=1,
                                highlightbackground=T.BORDER, cursor="hand2")
        self.canvas.pack()
        self.canvas.bind("<Button-1>", lambda e: self.panel.toggle())
        self.canvas.bind("<Enter>", lambda e: self._hover(True), add="+")
        self.canvas.bind("<Leave>", lambda e: self._hover(False), add="+")
        self.top = top
        popups.dress(top, app)
        overlay = getattr(self.panel.client, "buffs", None)
        if overlay is not None:
            overlay.extras.append(self)
            overlay.watch_focus(top)
        self.draw()

    def _hover(self, on):
        self.hover = on
        self.draw()

    def draw(self):
        if self.top is None:
            return
        c, s, on = self.canvas, self.SIZE, self.panel.opened
        col = lambda value: popups.color(c, value)
        c.delete("all")
        c.configure(bg=col(T.ACCENT if on else T.CARD_HI if self.hover else T.CARD))
        ink = col(T.TEXT)
        # a price tag, pointing left, with its hole
        c.create_polygon(4, s / 2, 9, 5, s - 4, 5, s - 4, s - 5, 9, s - 5, outline=ink, fill="", width=1.5)
        c.create_oval(8, s / 2 - 1.5, 11, s / 2 + 1.5, outline=ink)
        c.create_line(13, s / 2 - 3, s - 7, s / 2 - 3, fill=ink)
        c.create_line(13, s / 2 + 1, s - 9, s / 2 + 1, fill=ink)

    def place(self, x, y):
        if self.top is None:
            self._build()
        geometry = f"{self.SIZE + 2}x{self.SIZE + 2}+{int(x)}+{int(y)}"
        if geometry != self.geometry:
            self.geometry = geometry
            self.top.geometry(geometry)
        if not self.visible:
            self.top.deiconify()
            self.visible = True

    def hide(self):
        if self.visible and self.top is not None:
            self.top.withdraw()
            self.visible = False

    def close(self):
        overlay = getattr(self.panel.client, "buffs", None)
        if overlay is not None and self in getattr(overlay, "extras", ()):
            overlay.extras.remove(self)
        if self.top is not None:
            self.top.destroy()
            self.top = None


class DepositoryCheck(PriceCheck):
    """The price check beside a client's Item Depository: a price-tag button on the title bar of
    the Item Depository List (or of a box's window, while only that is open) opens it and closes
    it; its Selling tab lists each box (by the name it has in the list), then the inventory.
    Nothing is read until it is opened."""

    title = "CLEAR-B Overlay: depository price check"
    setting = "depository_price_check"
    TAG_UNDER = False               # its price tag: on the list's title bar, left of its buttons

    def __init__(self, app, client, post=None):
        super().__init__(app, client)
        if post is not None:
            self.post = post                    # (the bazaar's: the boxes are found with it)
        self.depot = DepotWindow(client, lambda: (self.app.char_settings(self.client.name).get("depository_boxes")
                                                   or ()) if self.client.name else ())
        self.box_list = DepotList(client)
        self.boxes = None                       # [(box name, [(item, name, count)])] (None: not known yet)
        self.raw_counts = None                  # how many items each box holds (any kind)
        self.names_at = 0.0
        self.opened = False                     # the button was clicked (until the depository closes)
        self.anchor = self.depot                # the window it is on: the list's or a box's

    # ------------------------------------------------------------ the button

    def closed(self):
        if self.opened:
            self.opened = False
            self.button.draw()
        self.button.hide()

    # ------------------------------------------------------------ the panel

    def find(self):
        """The Item Depository List if it is open (the button goes on it), else a box's window."""
        for window in (self.box_list, self.depot):
            win = window.window()
            if win:
                self.anchor = window
                return win
        return None

    def box_names(self):
        """The boxes' names: read from the Item Depository List while it is open, kept per character."""
        s = self.app.char_settings(self.client.name) if self.client.name else {}
        if time.monotonic() - self.names_at >= NAMES_EVERY:
            self.names_at = time.monotonic()
            try:
                win = self.box_list.window()
                names = self.box_list.names(win) if win else []
            except Exception as e:
                log.debug("%s: the depository list can't be read: %s", self.client.label(), e)
                names = []
            if len(names) == BOXES and s.get("depository_boxes") != names:
                s["depository_boxes"] = names
                save = getattr(self.app, "save_settings", None)
                if save:
                    save()
        kept = s.get("depository_boxes") or []
        return [kept[i] if i < len(kept) else f"Box {i + 1}" for i in range(BOXES)]

    def read(self):
        if time.monotonic() - self.read_at < READ_EVERY:
            return
        super().read()
        try:
            raw = self.post.boxes()          # (None until yours is found: it looks again itself)
            if raw is not None and self._known(item for box in raw for _, item, _ in box):
                self.raw_counts = [len(box) for box in raw]
                names = self.box_names()
                self.boxes = [(names[i], carried({slot: (item, count) for slot, item, count in box},
                                                 self.name_of, self.keep_known))
                              for i, box in enumerate(raw)]
        except Exception as e:
            log.debug("%s: the depository can't be read: %s", self.client.label(), e)

    def sections(self):
        inventory = ("In your inventory", self.carried, "No items that can be listed in a bazaar")
        if self.boxes is None:
            return [("In your depository", None, ""), inventory]
        filled = [(name, items, "") for name, items in self.boxes if items]
        if not filled and not any(self.raw_counts or ()):
            # (the game has a box's items only once that box was opened since logging in)
            return [("In your depository", [], "No items found yet. Open the relevant depository box once after "
                                               "logging in; the game exposes a box’s contents only after it has "
                                               "been opened. Still no results? Open your Bazaar Post once as "
                                               "well (the game reports depository contents together with your "
                                               "bazaar inventory), then try again.")] + [inventory]
        return (filled or [("In your depository", [], "No items that can be listed in a bazaar")]) + [inventory]

    def _place(self):
        """On the right of the Item Depository List (it has no item tooltips; a box's window, which
        has, usually sits on its left), on the left only if there's no room; beside a box's window
        alone, on its left (its tooltips open to the right)."""
        x0, y0, cw, _ = client_origin_and_size(self.client.hwnd)
        x, y, w, h = self.anchor.rect(self.win)
        if self.anchor is self.box_list:
            left = x0 + x + w + 4 if x + w + 4 + WIDTH <= cw else x0 + x - WIDTH - 4
        else:
            left = beside(x0, x, w, cw)
        self.put(WIDTH, left, y0 + y, at_least=h)

"""Price checking beside the game's Bazaar Post (Comm, Bazaar Post: your own bazaar).

While the Bazaar Post window is open, a panel sits on its right: a search box for any item, the
items in your bazaar and those in your inventory. Each one's "Check" opens it on
new-moon-bazaars.link (the players' bazaar tracker) in the browser, where its price history, the
median and the listings on sale are: ?q=<name>&item=<item number> (the site's item numbers are
the game's). Only items that can be traded and sold in a bazaar are listed.

Prices inside the app (read from the site's data) wait until its owner agrees; until then the
panel only opens the site. The app never clicks the Bazaar Post (nor anything in the game): it
only reads.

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
"""
import logging
import struct
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
import urllib.parse
import webbrowser

from . import finds, popups, theme as T
from .bundle import reads as RD
from .gear import SCAN_LOCK, _known_names, _regions
from .tank import GamePanel, GameWindow
from .winutil import client_origin_and_size

log = logging.getLogger("bazaar")

POST_CLASS = 0x171EEB4          # the Bazaar Post window
DEPOT_CLASS = 0x171A424         # the Item Depository window (the inventory's class too: told apart by its title)
DEPOT_TITLE = "Item Depository"
LIST_CLASS = 0x173D34C          # the Item Depository List (the boxes' names)
LIST_TITLE = "Item Depository List"
BOXES, BOX_SLOTS = 10, 50       # the depository's boxes, and each one's slots
BOXES_BEFORE_POST = 0x324       # the boxes' holders: this far before the bazaar's
BOX_ENTRY = 12                  # a box's holder: its tree's head, its item count, a flag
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
HINT = "Type a part of an item's name: Check opens it on the site."
READ_EVERY = 1.0                # seconds between reads of the inventory and the bazaar
FLAGS_AGAIN = 0.2               # seconds before reading again while item flags are looked up
SEARCH_AGAIN = 30.0             # seconds before a failed search for the bazaar's items is tried again
WIDTH, LIST_H = 380, 300        # the panel's width; its lists' height at most
ICON = 20
TRADE, BAZAAR = 0x1, 0x2        # an item's flags: can be traded, can be sold in a bazaar
FLAGS_AT = 0x2C                 # in an item's record
SLOTS = 15                      # a bazaar's
TAIL = struct.pack("<If", SLOTS, -1.0)      # after the bazaar's head and item count
RECORD_AT, COUNT_AT = 0x10, 24  # a bazaar node's item record; the count in it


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
            rows.append(("note", "Looking for them (the first time takes a moment)…"))
        elif not items:
            rows.append(("note", empty))
        rows += [("item", item, name, count) for item, name, count in items or ()]
    if words and not rows:
        rows.append(("note", "None of your items has that name"))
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
    # (before it: a number that isn't always 15, 31 for a bazaar not set up, then 0)
    if size > SLOTS or mem.read(holder + 8, 8) != TAIL or mem.read(holder - 4, 4) != bytes(4):
        return None
    return walk_items(mem, head, size, SLOTS)


def walk_items(mem, head, size, slots):
    """[(slot, item, count)] in a tree of item records (the bazaar's, a depository box's: like the
    inventory's), by slot; None if it isn't one of `size` items in `slots` slots."""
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
        raw = mem.read(n, RECORD_AT + COUNT_AT + 2)          # (one read: the node and its record)
        left, _, right = struct.unpack_from("<3I", raw)
        slot, _, again, item = struct.unpack_from("<4I", raw, RECORD_AT)
        if slot != again or slot >= slots or not item:
            return None
        count = struct.unpack_from("<H", raw, RECORD_AT + COUNT_AT)[0]
        out.append((slot, item, count or 1))
        todo += [left, right]
    return sorted(out) if len(out) == size else None


def read_boxes(mem, post_holder):
    """[[(slot, item, count)] per box] in the depository, from the bazaar's holder (the boxes'
    holders are BOXES_BEFORE_POST before it); None if they aren't there."""
    at = post_holder - BOXES_BEFORE_POST
    boxes = []
    for i in range(BOXES):
        head, count = struct.unpack("<2I", mem.read(at + BOX_ENTRY * i, 8))
        if not head or head & 3:
            return None
        got = walk_items(mem, head, count, BOX_SLOTS)
        if got is None:
            return None
        boxes.append(got)
    return boxes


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
        for region, size, base, data in _regions(pid):
            i = data.find(TAIL)
            while i != -1:
                at = base + i - 8
                if i >= 16 and at % 4 == 0 and data[i - 12:i - 8] == bytes(4):
                    try:
                        if walk_post(mem, at) is not None and at not in found:
                            found.append(at)
                    except Exception:
                        pass
                i = data.find(TAIL, i + 4)
    return found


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
    window_class = POST_CLASS

    def __init__(self, client):
        super().__init__(client)
        self.holders = []
        self.looking = False
        self.looked_at = 0.0

    def _look(self):
        """In the background: the holders where an earlier search found them while this game
        runs (finds.json: CLEAR-B started again), else a search. On a handle of its own."""
        from .bundle import memory as M
        found, pid, m = [], self.client.pid, None
        try:
            m = M.Memory(pid)
            kept = [h for h in finds.get(pid, "bazaar") or [] if isinstance(h, int)]
            if kept and all(_holds(m, h) for h in kept):
                found = kept
                log.info("%s: the bazaar's holders, as found before", self.client.label())
            else:
                found = find_post(pid, m)
                if found:
                    finds.put(pid, "bazaar", found)
        except Exception as e:
            log.debug("%s: the bazaar search failed: %s", self.client.label(), e)
        finally:
            if m is not None:
                try:
                    m.close()
                except Exception:
                    pass
        self.holders, self.looking = found, False
        if not found:
            self.looked_at = time.monotonic()
        log.info("%s: %s holders of the bazaar's shape found", self.client.label(), len(found))

    def items(self):
        """[(slot, item, count)] in the bazaar, or None while they aren't known (being looked for)."""
        if self.holders:
            items, self.holders = posted_items(self.client.mem, self.holders)
            if self.holders:
                return items
            # (none left, a re-login say: look again)
        if not self.looking and time.monotonic() - self.looked_at >= SEARCH_AGAIN:
            self.looking = True
            threading.Thread(target=self._look, daemon=True, name="bazaar search").start()
        return None

    def boxes(self):
        """[[(slot, item, count)] per box] in the depository, or None while they aren't known (they
        are found with the bazaar). The game's own data has an empty look-alike: the one with items
        is yours."""
        best = None
        for holder in list(self.holders):
            try:
                got = read_boxes(self.client.mem, holder)
            except Exception:
                got = None
            if got is not None and (best is None or sum(map(len, got)) > sum(map(len, best))):
                best = got
        if best is not None:
            return best
        if not self.holders:
            self.items()                        # (starts the search)
        return None


class ItemList:
    """A scrolling list of items drawn on one canvas (hundreds of rows stay quick: a row is a few
    canvas items, not widgets). Rows: ("title", text), ("note", text), ("item", item, name, count
    or None); each item row ends with Check, which opens it on the tracker. When only amounts
    change, only those numbers are redrawn."""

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
        check_w = self.font.measure("Check ↗")
        text, faint, muted, link = (self._color(v) for v in (T.TEXT, T.FAINT, T.MUTED, T.ACCENT_HI))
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
            check = c.create_text(right, mid, anchor="e", text="Check ↗", fill=link, font=T.FONT, tags=("check",))
            self.links[check] = (item, name)
            right -= check_w + 10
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


class PriceCheck(GamePanel):
    """The price check panel beside a client's Bazaar Post, while it is open."""

    title = "CLEAR-B Overlay: price check"
    setting = "bazaar_price_check"

    def __init__(self, app, client):
        super().__init__(app, client)
        self.post = BazaarPost(client)
        self.flags = ItemFlags(client.mem, getattr(client, "pid", None))
        self.read_at = 0.0
        self.carried = None              # [(item, name, count)] in the inventory (None: not known yet)
        self.posted = None               # [(item, name, count)] in the bazaar (None: not known yet)
        self.shown = {}                  # what each list shows now (rebuilt only on a change)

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

    # ------------------------------------------------------------ the panel

    def build(self, body):
        head = tk.Frame(body, bg=T.CARD)
        head.pack(fill="x")
        T.label(head, "Price check", font=T.FONT_HEAD).pack(side="left")
        T.label(head, "new-moon-bazaars.link", fg=T.FAINT, font=T.FONT_SMALL).pack(side="right")
        tabs = tk.Frame(body, bg=T.CARD)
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
        tk.Frame(body, bg=T.BORDER, height=1).pack(fill="x")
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
        url = link(item, name)
        log.info("price check: %s (%s)", name, item)
        try:
            webbrowser.open(url)
        except Exception as e:
            log.warning("can't open the browser for %s: %s", url, e)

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
            hint = "No item of that name can go in a bazaar."
        elif len(found) >= FOUND:
            hint = f"The first {FOUND}: type more of the name to narrow it."
        else:
            hint = f"{len(found)} found"
        self.hint.configure(text=hint)
        self.found.show([("item", item, name, None) for item, name in found])

    def sections(self):
        """The Selling tab's lists: [(title, [(item, name, count)] or None while not known, what an
        empty one says)]."""
        return [("In your bazaar", self.posted, "Nothing"),
                ("In your inventory", self.carried, "Nothing that can go in a bazaar")]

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
        labels = []
        for k, t in self._texts(win, 4):
            if t and t != LIST_TITLE and not t.startswith("Expires") and self._shown(k):
                labels.append((self.rect(k)[1], t))
        return [t for _, t in sorted(labels)]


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

    def __init__(self, app, client, post=None):
        super().__init__(app, client)
        if post is not None:
            self.post = post                    # (the bazaar's: the boxes are found with it)
        self.depot = DepotWindow(client, lambda: (self.app.char_settings(self.client.name).get("depository_boxes")
                                                   or ()) if self.client.name else ())
        self.box_list = DepotList(client)
        self.boxes = None                       # [(box name, [(item, name, count)])] (None: not known yet)
        self.names_at = 0.0
        self.opened = False                     # the button was clicked (until the depository closes)
        self.button = PanelButton(self)
        self.spot, self.spot_for = None, None   # where the button goes, and for which window place
        self.anchor = self.depot                # the window it is on: the list's or a box's

    # ------------------------------------------------------------ the button

    def wanted(self):
        return self.opened

    def toggle(self):
        self.opened = not self.opened
        self.button.draw()
        if not self.opened:
            self.hide_panel()

    def _spot(self):
        """The button's place in the game window: on the title bar, left of the game's own small
        buttons at its right end (their size says the interface's scale)."""
        x, y, w, h = self.anchor.rect(self.win)
        if self.spot_for != (self.win, x, y, w, h):
            small = []
            for k in self.client.reads.children(self.win) or ():
                kx, ky, kw, kh = self.anchor.rect(k)
                if 0 < kw == kh < 30 and ky - y < 20 and kx - x > w / 2:
                    small.append((kx, kw))
            scale = min(small)[1] / SMALL_BUTTON if small else 1.0
            right = min(small)[0] if small else x + w - 30 * scale
            size = PanelButton.SIZE + 2
            self.spot = (right - size - 6 * scale, y + (TITLE_BAR * scale - size) / 2)
            self.spot_for = (self.win, x, y, w, h)
        return self.spot

    def decorate(self):
        x0, y0, _, _ = client_origin_and_size(self.client.hwnd)
        bx, by = self._spot()
        self.button.place(x0 + bx, y0 + by)

    def closed(self):
        if self.opened:
            self.opened = False
            self.button.draw()
        self.button.hide()

    def hide(self):
        super().hide()
        self.button.hide()

    def close(self):
        super().close()
        self.button.close()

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
            raw = self.post.boxes()
            if raw is not None and self._known(item for box in raw for _, item, _ in box):
                names = self.box_names()
                self.boxes = [(names[i], carried({slot: (item, count) for slot, item, count in box},
                                                 self.name_of, self.keep_known))
                              for i, box in enumerate(raw)]
        except Exception as e:
            log.debug("%s: the depository can't be read: %s", self.client.label(), e)

    def sections(self):
        inventory = ("In your inventory", self.carried, "Nothing that can go in a bazaar")
        if self.boxes is None:
            return [("In your depository", None, ""), inventory]
        filled = [(name, items, "") for name, items in self.boxes if items]
        return (filled or [("In your depository", [], "Nothing that can go in a bazaar")]) + [inventory]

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

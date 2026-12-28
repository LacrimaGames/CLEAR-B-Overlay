"""The Material Tank: a search bar on it, telling on which page an item is (reading only).

The game's Material Tank window (TANK_CLASS) pages through what the tank holds, 10 entries per
page, with no way to search. While it is open, a small search box sits on its top edge: type a
part of a name, and it lists the matching entries with their page, amount and maximum. The app
never clicks the tank (nor anything in it): it only reads.

What the game keeps (reading only):

- The tank's contents are a tree (std::map) keyed by item number. Each node: left, parent, right
  (pointers), the item number, the entry's place in the game's catalog, the item number again,
  the amount held, the most it can hold. The tree's head node has the smallest node as its left,
  the root as its parent, the biggest node as its right; the root's parent is the head.
- The window lists the entries by item number, smallest first, 10 to a page: the entry ranked r
  (from 0) is on page r // 10 + 1, left to right and top to bottom.
- Nothing fixed points at the tree, so it is looked for once per login (find_head: a paced pass
  through the client's memory, in the background, like the gear names): the items in the cells
  shown (their numbers, from their names) are looked for as a node's "item, place, item", that
  node climbed up to its head, and the tree walked; then each read just walks it, and a failed
  walk looks again.
"""
import logging
import re
import struct
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import types

from . import finds, popups, safety as S, tank_store as TS, theme as T
from .gear import ANY_SIZE, SCAN_LOCK, _known_names, _regions
from .winutil import (app_in_front, client_origin_and_size, force_foreground, in_front, not_closable,
                      toplevel_hwnd, user32, wine_mode)

log = logging.getLogger("tank")

TANK_CLASS = 0x171C144          # the Material Tank window (its class serves Disassembly too)
TANK_TITLE = "Material Tank"
DISASSEMBLY_CLASS = 0x171CDAC   # the Disassembly window: it opens the tank under it; no search box then
CELL_CLASS = 0x174F7AC          # one entry's cell in it
LABEL_AT, TEXT_AT = 0x100, 0x1C  # a label's text: UTF-16 at [[label+0x100]+0x1C]+4, its length before it
PER_PAGE = 10
NODE = 32                       # left, parent, right, item, place, item, amount, most
MOST_NODES = 5000               # a walk that finds more isn't the tank
FEWEST_NODES = 1                # (a tank with a few kinds of materials is still one: a newer character's)
LIKELY_NODES = 10               # the search takes a tree this big at once; a smaller one only if it's all
                                # it finds (a small look-alike elsewhere in memory mustn't win)
MOST_ITEM = 1 << 24
LOOK_AGAIN = 3.0                # seconds between searches for the window while it isn't found
SEARCH_ALL_AGAIN = 600.0        # seconds between searches through all controls while they're closed
NOT_FOUND_AGAIN = 300.0         # ... while the game has never made the window (new ones: looked at
                                # every LOOK_AGAIN after the highest number; 2026-12-06: a search of
                                # them all every 3 s for each window never opened took a third of the
                                # app's CPU, 0.2-0.4 s per search; 2026-12-23: every 30 s, on the
                                # window's own thread, it held all overlays up for 0.3-0.9 s)
NEW_GAP = 30                    # control numbers after the highest looked at for new ones
SHARE_FOR = 1.0                 # seconds one listing of all controls serves the client's other windows too
PACE_EVERY = 10                 # the listing's thread rests a moment after this many controls (PACE
PACE = 0.001                    # seconds), so the overlays keep moving while it works
READ_EVERY = 1.0                # seconds between reads of the amounts while the window is open
SEARCH_AGAIN = 30.0             # seconds before a failed search for the tree is tried again
SHOWN = 8                       # results listed at most
PAGE_LABEL = re.compile(r"^\s*(\d+)\s*/\s*(\d+)\s*$")


class Entry:
    """One entry of the tank: item number, name, amount, most, and its page (from 1)."""

    def __init__(self, item, name, count, most, page):
        self.item, self.name, self.count, self.most, self.page = item, name, count, most, page

    def __repr__(self):
        return f"Entry({self.item}, {self.name!r}, {self.count}/{self.most}, page {self.page})"


def entry_node(words):
    """Whether a node's words (left, parent, right, item, place, item, amount, most) look like a
    tank entry's."""
    left, parent, right, item, place, again, count, most = words
    # (the amount isn't held to the most: a tank can hold more than its most, after the most
    # was lowered, say)
    return (item == again and 0 < item < MOST_ITEM and place < MOST_NODES and 0 < most <= 10 ** 7
            and count <= 10 ** 7 and all(p and not p & 3 for p in (left, parent, right)))


def pages(nodes, name_of):
    """[Entry] by page, from the tree's nodes [(item, amount, most)]."""
    out = []
    for rank, (item, count, most) in enumerate(sorted(nodes)):
        out.append(Entry(item, name_of(item) or f"Item {item}", count, most, rank // PER_PAGE + 1))
    return out


def search(entries, text):
    """The entries whose name has every word of `text` in it (any case), by page."""
    words = text.casefold().split()
    if not words:
        return []
    return [e for e in entries if all(w in e.name.casefold() for w in words)]


def walk(mem, head):
    """The tree's nodes [(item, amount, most)] from its head; None if it isn't (or no longer is)
    the tank's."""
    words = struct.unpack("<8I", mem.read(head, NODE))
    root = words[1]
    if not root or struct.unpack("<I", mem.read(root + 4, 4))[0] != head:
        return None
    out, todo, seen = [], [root], {head}
    while todo:
        n = todo.pop()
        if n in seen:
            continue
        seen.add(n)
        if len(seen) > MOST_NODES:
            return None
        w = struct.unpack("<8I", mem.read(n, NODE))
        if not entry_node(w):
            return None
        out.append((w[3], w[6], w[7]))
        todo += [w[0], w[2]]
    return out if len(out) >= FEWEST_NODES else None


def climb(mem, node):
    """From a node up to the tree's head (the node whose parent's parent it is, and which isn't
    an entry itself), or None."""
    n = node
    for _ in range(64):
        p = struct.unpack("<I", mem.read(n + 4, 4))[0]
        if not p:
            return None
        if struct.unpack("<I", mem.read(p + 4, 4))[0] == n:     # n is the root or the head
            for head in (p, n):
                if not entry_node(struct.unpack("<8I", mem.read(head, NODE))):
                    return head
            return None
        n = p
    return None


def item_numbers(names):
    """{item number} of items with these names, from IMAGINATION's item table."""
    wanted = {n.casefold() for n in names if n}
    return {int(k) for k, v in _known_names().items() if str(v).casefold() in wanted and str(k).isdigit()}


def find_head(pid, mem, items):
    """Look through the client's memory for the tank's tree, from nodes of `items` (their
    "item, place, item"); its head, or None."""
    if not items:
        return None
    tried, matches, entries, megabytes = set(), 0, 0, 0
    small = None                       # (head, entries) of the biggest tree under LIKELY_NODES seen
    nodes = re.compile(b"|".join(re.escape(struct.pack("<I", i)) + b"(?s:.{4})" + re.escape(struct.pack("<I", i))
                                 for i in sorted(items)))
    with SCAN_LOCK:
        # (every region: a client with much in memory can keep its heap in one bigger than the
        # usual search's limit)
        for region, size, base, data in _regions(pid, ANY_SIZE):
            megabytes += len(data) / 2 ** 20
            for m in nodes.finditer(data):
                matches += 1
                at = m.start() - 12
                if at < 0 or (base + at) % 4 or at + NODE > len(data) or \
                        not entry_node(struct.unpack_from("<8I", data, at)):
                    continue
                entries += 1
                try:
                    head = climb(mem, base + at)
                    if head is None or head in tried:
                        continue
                    tried.add(head)
                    nodes_found = walk(mem, head)
                    if nodes_found and len(nodes_found) >= LIKELY_NODES:
                        return head
                    if nodes_found and (small is None or len(nodes_found) > small[1]):
                        small = (head, len(nodes_found))      # (a few entries: kept, in case it's all)
                except Exception:
                    continue
    if small is not None:              # (a newer character's tank: only a few kinds of materials)
        return small[0]
    # (for a debug report: how far it got)
    log.info("tank search: %s item(s) looked for, %.0f MB read, %s match(es), %s like an entry, %s tree(s) "
             "tried, none the tank", len(items), megabytes, matches, entries, len(tried))
    return None


class Listing:
    """Every control a client has made, [(number, what it is: gui.describe)], listed in the
    background on a handle of its own (0.3-0.6 s: on the app's own thread all overlays stood still
    meanwhile). One listing serves all the client's windows: five of them (the tank, Disassembly,
    the bazaar's, the depository's two) want it at the same moment, at start and every
    SEARCH_ALL_AGAIN."""

    def __init__(self, client):
        self.client = client
        self.controls = []
        self.at = None                      # when the last finished one began (None: none yet)
        self.busy = False

    def since(self, asked):
        """The controls, listed at most SHARE_FOR before `asked` or later; None while they aren't
        there yet (the listing is started, unless one runs)."""
        if self.at is not None and self.at >= asked - SHARE_FOR:
            return self.controls
        if not self.busy:
            self.busy = True
            try:
                self._start()
            except Exception:
                self.busy = False
                raise
            if self.at is not None and self.at >= asked - SHARE_FOR:
                return self.controls        # (done at once: the tests')
        return None

    def _start(self):
        threading.Thread(target=self._run, args=(time.monotonic(),), daemon=True, name="window search").start()

    def _run(self, began):
        found, mem = [], None
        try:
            from .bundle import input_ as I, memory as M, reads as RD
            mem = M.Memory(self.client.pid)
            found = self.read(RD.Reads(mem), I.Gui(mem))
        except Exception as e:              # (the client closing, say: tried again)
            log.debug("%s: its windows can't be listed: %s", self.client.label(), e)
        finally:
            if mem is not None:
                try:
                    mem.close()
                except Exception:
                    pass
            self.controls, self.at = found, began
            self.busy = False

    @staticmethod
    def read(reads, gui):
        out = []
        for i, (n, c) in enumerate(S.controls(types.SimpleNamespace(reads=reads))):
            try:
                out.append((n, str(gui.describe(c))))
            except Exception:               # (it went away meanwhile)
                out.append((n, ""))
            if i % PACE_EVERY == 0:
                time.sleep(PACE)
        return out


def listing_of(client):
    """`client`'s Listing (made when first needed)."""
    kept = getattr(client, "_listing", None)
    if kept is None:
        kept = client._listing = Listing(client)
    return kept


class GameWindow:
    """One of a client's game windows, known by its class (its control number is kept once
    found), and the texts in it (reading only)."""

    window_class = None

    def __init__(self, client):
        self.client = client
        self.numbers = []                   # control numbers of the windows of this class
        self.highest = -1                   # the highest control number seen
        self.searched = self.peeked = 0.0
        self.asked = None                   # when a search through all controls was asked for (None: none is)

    def _describe(self, obj):
        return str(self.client.gui.describe(obj))

    @staticmethod
    def _of_class(described, cls):
        return f"class {cls:#x})" in described

    def _is(self, obj, cls):
        return self._of_class(self._describe(obj), cls)

    def _shown(self, obj):
        return bool(obj) and self.client.reads.shown(obj) is True and "(hidden)" not in self._describe(obj)

    def rect(self, obj):
        (x, y, w, h), _ = self.client.gui.geometry(obj)
        return x, y, w, h

    def window(self):
        """The window, if it is shown. The game may have several of its class (an old hidden
        one, say): the shown one counts."""
        # (Every control of the class is kept: a class may serve several windows, and which one a
        # control is shows only while it is open - a closed one has no title. is_it() is asked
        # of a shown one, every time.)
        reads = self.client.reads
        missing = False
        for n in self.numbers:
            c = reads.find_control(n)
            if not c:
                missing = True                      # (a re-login, say: search them all again)
            elif reads.shown(c) is True and self._is(c, self.window_class) and self._shown(c) and self.is_it(c):
                return c                            # (shown() first: it's cheap, describing isn't)
        now = time.monotonic()
        if missing or self.highest < 0:
            again = LOOK_AGAIN                       # (not searched yet, or a re-login)
        else:
            again = SEARCH_ALL_AGAIN if self.numbers else NOT_FOUND_AGAIN
        if self.asked is None and now - self.searched >= again:
            self.asked = now
        listed = listing_of(self.client).since(self.asked) if self.asked is not None else None
        if listed is not None:                       # (in the background: here a few looks later)
            self.asked, self.searched, self.peeked = None, now, now
            self.numbers = [n for n, what in listed if self._of_class(what, self.window_class)]
            self.highest = listed[-1][0] if listed else -1
            return next((c for c in map(reads.find_control, self.numbers) if self._shown(c) and self.is_it(c)),
                        None)
        if self.highest >= 0 and now - self.peeked >= LOOK_AGAIN:     # controls made since: after the
                                                                      # highest number
            self.peeked = now
            n, gap = self.highest + 1, 0
            while gap < NEW_GAP:
                c = reads.find_control(n)
                if not c:
                    gap += 1
                else:
                    gap, self.highest = 0, n
                    if self._is(c, self.window_class):
                        self.numbers.append(n)
                        if self._shown(c) and self.is_it(c):
                            return c
                n += 1
        return None

    def is_it(self, c):
        """Whether shown control `c` (of the window's class) is the window: some classes serve
        several."""
        return True

    def text_of(self, label):
        m = self.client.mem
        text = struct.unpack("<I", m.read(struct.unpack("<I", m.read(label + LABEL_AT, 4))[0] + TEXT_AT, 4))[0]
        size = struct.unpack("<I", m.read(text, 4))[0]
        if not 0 < size <= 64:
            return ""
        return m.read(text + 4, 2 * size).decode("utf-16-le", "replace")

    def _texts(self, obj, depth):
        out, level = [], [obj]
        for _ in range(depth):
            level = [k for o in level for k in (self.client.reads.children(o) or ())]
            for k in level:
                try:
                    out.append((k, self.text_of(k)))
                except Exception:
                    pass
        return out


class Tank(GameWindow):
    """One client's Material Tank: the window and the tree."""

    window_class = TANK_CLASS

    def is_it(self, c):
        # its class serves other windows too (Disassembly): told apart by its title
        return any(t == TANK_TITLE for _, t in self._texts(c, 1))

    def __init__(self, client, names=None):
        super().__init__(client)
        self.names = names                  # gear.Names, or None for the bundle's item table only
        self.head = None
        self.looking = False                # the search for the tree runs (in the background)
        self.looked_at = 0.0                # when a search last failed
        self.nodes = None
        self.read_at = 0.0
        self.learned = {}                   # {item: name} read off the window's cells
        self.seeds = set()                  # item numbers of cells seen: where the search starts
        self.tried_kept = False             # looked in finds.json (no cells needed for that)
        self.seen_names = set()

    # ------------------------------------------------------------ the window

    def page_shown(self, win):
        """(page, pages) the window shows, or None."""
        for _, text in self._texts(win, 3):
            m = PAGE_LABEL.match(text or "")
            if m:
                return int(m.group(1)), int(m.group(2))
        return None

    def names_shown(self, win):
        """The names in the window's cells, in the order shown (left to right, top to bottom)."""
        cells = []
        for k in self.client.reads.children(win) or ():
            if self._is(k, CELL_CLASS) and self._shown(k):
                name = next((t for _, t in self._texts(k, 1) if t), "")
                x, y, _, _ = self.rect(k)
                cells.append((y, x, name))
        return [name for _, _, name in sorted(cells)]

    # ------------------------------------------------------------ the tree

    def name_of(self, item):
        known = self.names.get(item) if self.names is not None else _known_names().get(str(item))
        return known or self.learned.get(item)

    def _look(self):
        """In the background: the tree where an earlier search found it while this game runs
        (finds.json: CLEAR-B started again), else a search from the cells seen. On a handle of
        its own."""
        from .bundle import memory as M
        found, pid, m = None, self.client.pid, None
        self.tried_kept = True
        try:
            m = M.Memory(pid)
            kept = finds.get(pid, "tank")
            try:
                if isinstance(kept, int) and walk(m, kept):
                    found = kept
            except Exception:
                pass
            if found is None and self.seeds:
                found = find_head(pid, m, set(self.seeds))
                if found is not None:
                    finds.put(pid, "tank", found)
        except Exception as e:
            log.debug("%s: the tank search failed: %s", self.client.label(), e)
        finally:
            if m is not None:
                try:
                    m.close()
                except Exception:
                    pass
        self.head, self.looking = found, False
        if found is None:
            self.looked_at = time.monotonic()
        log.info("%s: the Material Tank's contents %s", self.client.label(),
                 "found" if found else "not found")

    def entries(self):
        """[Entry] of the tank, or None while they aren't known (being looked for)."""
        if self.head is not None and time.monotonic() - self.read_at >= READ_EVERY:
            self.read_at = time.monotonic()
            try:
                self.nodes = walk(self.client.mem, self.head)
            except Exception:
                self.nodes = None
            if self.nodes is None:          # a re-login, say: look again
                self.head = None
        if self.head is None:
            self.nodes = None
            if (self.seeds or not self.tried_kept) and not self.looking and \
                    time.monotonic() - self.looked_at >= SEARCH_AGAIN:
                self.looking = True
                threading.Thread(target=self._look, daemon=True, name="tank search").start()
            return None
        return pages([(i, c, m) for i, c, m in self.nodes], self.name_of)

    def seen(self, shown):
        """The names in the cells shown: their item numbers start the search for the tree."""
        if self.head is None and not self.looking:
            fresh = {n for n in shown if n} - self.seen_names
            if fresh:
                self.seen_names |= fresh
                self.seeds |= item_numbers(fresh)
                self.looked_at = 0.0          # new cells (another page): try again now

    def learn(self, entries, page, shown):
        """Names of items the item tables don't have, from the cells shown on `page`."""
        on_page = [e for e in entries if e.page == page]
        if len(on_page) != len(shown):
            return
        for e, name in zip(on_page, shown):
            if name and e.name.startswith("Item ") and e.item not in self.learned:
                self.learned[e.item] = name
                e.name = name


# ---------------------------------------------------------------- panels on the game's windows

class GamePanel:
    """A panel on one of the game's windows while it is open (the tank search, the price check):
    in the app's theme, and taking the keyboard like the overlays' quick settings do: while the
    cursor is on it, it is the active window (the overlays stay; the game doesn't see the
    clicks), and the game gets the focus back when the cursor leaves.

    A panel says how: build(body), find() (the game's window, or None), read() and refresh()."""

    title = "CLEAR-B Overlay"
    setting = None                  # its on/off switch in the settings (on at first)

    def __init__(self, app, client):
        self.app, self.client = app, client
        self.top = None
        self.visible = False
        self.checked_at = 0.0
        self.win = None                 # the game's window, from the last check
        self.images = {}                # item -> its icon (Tk forgets an image nothing keeps)
        self.geometry = None

    def enabled(self):
        return bool(self.app.settings.get(self.setting, True))

    def _build(self):
        top = tk.Toplevel(self.app.root, bg=T.CARD, highlightthickness=1, highlightbackground=T.BORDER)
        top.title(self.title)
        top.overrideredirect(True)
        not_closable(top)
        top.attributes("-topmost", True)
        top.withdraw()
        self.top = top
        body = tk.Frame(top, bg=T.CARD, padx=10, pady=8)
        body.pack(fill="both", expand=True)
        self.build(body)
        popups.dress(top, self.app)
        overlay = getattr(self.client, "buffs", None)
        if overlay is not None:
            overlay.extras.append(self)
            overlay.watch_focus(top)

    def search_field(self, parent, on_change):
        """A search box calling `on_change` as its text changes; its text is field.var (the first
        one's is self.text too, and it is self.field)."""
        var = tk.StringVar()
        field = tk.Entry(parent, textvariable=var, bg=T.CARD_HI, fg=T.TEXT, insertbackground=T.TEXT,
                         relief="flat", font=T.FONT, highlightthickness=1, highlightbackground=T.BORDER,
                         highlightcolor=T.ACCENT)
        field.var = var
        field.pack(fill="x", pady=(6, 0), ipady=3)
        field.bind("<Button-1>", lambda e: self._take_focus(field))
        field.bind("<Escape>", lambda e: self._give_back(field))
        var.trace_add("write", lambda *_: on_change())
        if not hasattr(self, "text"):
            self.text, self.field = var, field
        return field

    def icon(self, item, size=20):
        if item not in self.images:
            image = None
            item_icon = getattr(self.app, "item_icon", None)
            if item_icon is not None:
                try:
                    image = item_icon(item, size)
                except Exception as e:
                    log.debug("no icon for item %s: %s", item, e)
            self.images[item] = image
        return self.images[item]

    def icon_ready(self, item):
        """Whether the item's icon is loaded already (or known to have none)."""
        return item in self.images

    @staticmethod
    def clear(frame):
        for w in frame.winfo_children():
            w.destroy()

    def put(self, width, x, y, at_least=0, above=False):
        """Place the panel `width` wide at screen (x, y) (`above`: its bottom there), as tall as
        its content (at least `at_least`), and moved up if it would reach past the game window's
        bottom (an item's prices or its map make the price check tall)."""
        self.top.update_idletasks()
        h = max(self.top.winfo_reqheight(), at_least)
        if above:
            y = y - h if y - h >= 0 else y + 24
        try:
            _, oy, _, ch = client_origin_and_size(self.client.hwnd)
            if y + h > oy + ch:
                y = max(oy, oy + ch - h)
        except Exception:
            pass
        geometry = f"{width}x{h}+{int(x)}+{int(y)}"
        if geometry != self.geometry:
            self.geometry = geometry
            self.top.geometry(geometry)

    def _take_focus(self, field=None):
        """Typing goes to the box: it becomes the active window (the game had the keyboard), and
        keeps the keyboard with the cursor off the panel too, until a click elsewhere (the
        overlay's outside_click) or Escape."""
        if not wine_mode():                 # (Wine mode: the click has made it active already)
            force_foreground(toplevel_hwnd(self.top))
        (field or self.field).focus_force()
        overlay = getattr(self.client, "buffs", None)
        if overlay is not None:
            overlay.typing = self.top

    def _give_back(self, field=None):
        (field or self.field).var.set("")
        self._stop_typing()
        if self.client.hwnd and not wine_mode():      # (Wine mode: a click into the game does it)
            force_foreground(self.client.hwnd)
        return "break"

    def _ours_in_front(self):
        """Whether the active window is ours: this panel, or another of the overlay's windows
        that has the focus while the cursor is on it (a panel's button, say)."""
        overlay = getattr(self.client, "buffs", None)
        if overlay is not None and getattr(overlay, "focused", None) and app_in_front():
            return True                  # (only while one of ours really is the active window)
        if wine_mode():                  # (Wine mode: a click made one of ours active, the button say)
            return app_in_front()
        return self.top is not None and user32.GetForegroundWindow() == toplevel_hwnd(self.top)

    def tick(self):
        """Every poll: show the panel on the game's window while it is open."""
        client = self.client
        if not (self.enabled() and client.hwnd and client.name) or self.app.overlays_hidden() or \
                not (in_front(client.hwnd) or self._ours_in_front()):
            self.hide()
            return
        if time.monotonic() - self.checked_at >= 0.3:
            self.checked_at = time.monotonic()
            try:
                self.win = self.find()
            except Exception as e:
                log.debug("%s: %s: the game's window can't be read: %s", client.label(), self.title, e)
                self.win = None
            if self.win and self.wanted():
                try:
                    self.read()
                except Exception as e:
                    log.debug("%s: %s: can't be read: %s", client.label(), self.title, e)
        if not self.win:
            self.hide()
            self.closed()
            return
        self.decorate()
        if not self.wanted():
            self.hide_panel()
            return
        if self.top is None:
            self._build()
        self.refresh()
        if not self.visible:
            self.top.deiconify()
            self.visible = True

    # (hooks: a panel that waits for a click, say)
    def wanted(self):
        """Whether the panel shows while its game window is open (else only decorate() runs)."""
        return True

    def decorate(self):
        """While the game window is open, every poll, whether the panel shows or not."""

    def closed(self):
        """The game window isn't open (any more)."""

    def _stop_typing(self):
        overlay = getattr(self.client, "buffs", None)
        if overlay is not None and getattr(overlay, "typing", None) is self.top:
            overlay.typing = None

    def hide_panel(self):
        if self.visible and self.top is not None:
            self._stop_typing()
            self.top.withdraw()
            self.visible = False

    def hide(self):
        self.hide_panel()

    def close(self):
        overlay = getattr(self.client, "buffs", None)
        if overlay is not None and self in getattr(overlay, "extras", ()):
            overlay.extras.remove(self)
        if self.top is not None:
            self.top.destroy()
            self.top = None


WIDTH = 360                     # the tank search at least (else as wide as the tank window, up to 520)
ICON = 20                       # the items' icons in the results


def tank_search_spot(x, y, w, width, h, cw):
    """Where the search box goes (game window pixels) for the tank at (x, y), `w` wide: above it
    if there's room in the game window, else beside it (left, or right without room there) -
    never over its rows."""
    if y - 4 - h >= 0:
        return x, y - 4 - h
    if x - width - 4 >= 0:
        return x - width - 4, y
    return min(x + w + 4, max(0, cw - width)), y


class Disassembly(GameWindow):
    window_class = DISASSEMBLY_CLASS


class TankSearch(GamePanel):
    """The search box on a client's Material Tank, while it is open."""

    title = "CLEAR-B Overlay: tank search"
    setting = "tank_search"

    def __init__(self, app, client):
        super().__init__(app, client)
        self.tank = Tank(client, getattr(app, "item_names", None))
        self.disassembly = Disassembly(client)
        self.entries = None
        self.page = None                # (page, pages) shown
        self.shown_key = None
        self.learned_from = None        # the tank list last learned from (its size)

    def build(self, body):
        row = tk.Frame(body, bg=T.CARD)
        row.pack(fill="x")
        T.label(row, "Search the Material Tank", font=T.FONT_HEAD).pack(side="left")
        self.where = T.label(row, "", fg=T.FAINT, font=T.FONT_SMALL)
        self.where.pack(side="right")
        self.field = self.search_field(body, self._show_results)
        self.results = tk.Frame(body, bg=T.CARD)

    def _show_results(self):
        if self.top is None:
            return
        key = (self.text.get(), None if self.entries is None else [(e.item, e.count, e.page) for e in self.entries],
               self.page)
        if key == self.shown_key:
            return
        self.shown_key = key
        self.clear(self.results)
        text = self.text.get()
        if not text.strip():
            self.results.pack_forget()       # (an emptied grid keeps its size: away with it)
            return
        if not self.results.winfo_ismapped():
            self.results.pack(fill="x", pady=(4, 0))
        if self.entries is None and self.tank.looked_at:      # a search found nothing yet
            lines = [("", None, "Could not read the Material Tank contents yet. Switch to another page to retry…",
                      "", False)]
        elif self.entries is None:
            lines = [("", None, "Reading Material Tank contents… The first scan may take a moment.", "", False)]
        else:
            found = search(self.entries, text)
            here = self.page[0] if self.page else None
            lines = [(f"Page {e.page}" + (" (here)" if e.page == here else ""), e.item, e.name,
                      f"{e.count:,} / {e.most:,}", e.page == here)
                     for e in found[:SHOWN]]
            if len(found) > SHOWN:
                lines.append(("", None, f"… and {len(found) - SHOWN} more. Type more of the name to narrow the "
                              "list.", "", False))
            if not found:
                lines = [("", None, "Not in the Material Tank", "", False)]
        bold, plain = tkfont.Font(font=T.FONT_BOLD), tkfont.Font(font=T.FONT)
        room = self._width() - 52 - ICON - 6 - max([bold.measure(p) for p, *_ in lines] + [0]) - \
            max([plain.measure(a) for *_, a, _ in lines] + [0])
        for i, (page, item, name, amount, here) in enumerate(lines):
            color = T.GREEN if here else T.TEXT
            T.label(self.results, page, fg=color, font=T.FONT_BOLD, anchor="w").grid(
                row=i, column=0, sticky="w", pady=(3, 0))
            image = self.icon(item, ICON) if item is not None else None
            if image is not None:
                tk.Label(self.results, image=image, bg=T.CARD).grid(row=i, column=1, padx=(6, 0), pady=(3, 0))
            T.label(self.results, name, fg=color if page else T.FAINT, anchor="w", wraplength=max(80, room),
                    justify="left").grid(row=i, column=2, sticky="w", padx=(6, 0), pady=(3, 0))
            T.label(self.results, amount, fg=T.MUTED, anchor="e").grid(
                row=i, column=3, sticky="e", padx=(6, 0), pady=(3, 0))
        self.results.columnconfigure(2, weight=1)

    def _width(self):
        """As wide as the tank window (at least WIDTH, at most 520)."""
        try:
            w = self.tank.rect(self.win)[2] if self.win else 0
        except Exception:
            w = 0
        return max(WIDTH, min(w, 520))

    def find(self):
        """The tank, unless the Disassembly window is open (it opens the tank right under it, for
        picking the materials: no search box covering them then)."""
        if self.disassembly.window():
            return None
        return self.tank.window()

    def read(self):
        self.page = self.tank.page_shown(self.win)
        shown = self.tank.names_shown(self.win)
        self.tank.seen(shown)
        entries = self.tank.entries()
        if entries is not None and self.page:
            self.tank.learn(entries, self.page[0], shown)
        if entries is not None and len(entries) != self.learned_from:
            self.learned_from = len(entries)          # (new items the tank takes: Store in Tank's list)
            try:
                TS.learn(self.app, [e.item for e in entries])
            except Exception as e:
                log.debug("can't learn the tank's items: %s", e)
        self.entries = entries

    def refresh(self):
        where = f"you're on page {self.page[0]} of {self.page[1]}" if self.page and self.text.get().strip() else ""
        if self.where.cget("text") != where:
            self.where.configure(text=where)
        self._show_results()
        x0, y0, cw, _ = client_origin_and_size(self.client.hwnd)
        x, y, w, _ = self.tank.rect(self.win)
        width = self._width()
        self.top.update_idletasks()
        h = self.top.winfo_reqheight()
        sx, sy = tank_search_spot(x, y, w, width, h, cw)
        self.put(width, x0 + sx, y0 + sy)

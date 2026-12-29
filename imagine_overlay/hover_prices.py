"""Prices on hover (reading only; the prices are Bazaar Checker's copy: prices.py).

- Another player's bazaar stall (the window with Buy, Preview, View Inventory, Details, Report
  Violation, Close): a panel on the stall's left shows the listing you hover over: what this stall
  asks (green: cheaper than the median, red: dearer), the median, the cheapest elsewhere and
  where, how many sold, and a link to it on the site. Its own price is read from
  the stall's price label; the listing's name gives the item (names known to be unique only).
- Your bag (the depository's Inventory too), an Item Depository box, the Material Tank: hovering
  over an item shows a small label beside the window's top: the item's median price (or the
  cheapest on sale), and what your whole stack is worth.

Nothing here clicks or types: where the pointer is comes from Windows (GetCursorPos), what is
under it from the game windows' cells and their places.

What the game keeps (the stall window, class STALL_CLASS, as the Taurine Drink vendor's): each
listing is a cell (STALL_CELL_CLASS, 243 x 59 at 100 %) with two labels (NAME_CLASS: the name at
its top, the kind of item under it) and its price label (PRICE_CLASS: the price as UTF-16 text,
"4,000,000", at [label + PRICE_AT]). The window's buttons (BUTTON_CLASS) have their captions at
[button + CAPTION_AT] -> +0x1C (as the inventory's).
"""
import ctypes
import ctypes.wintypes as W
import logging
import re
import struct
import time
import tkinter as tk
from tkinter import ttk
import webbrowser
from dataclasses import dataclass

from . import bazaar as BZ, popups, prices as PR, theme as T
from .gear import _known_names
from .tank import CELL_CLASS as TANK_CELL_CLASS, GamePanel, GameWindow, Tank
from .winutil import client_origin_and_size, not_closable, overlay_style

log = logging.getLogger("hover prices")

STALL_CLASS = 0x172498C          # a bazaar stall's window (an NPC's counter has this class too)
STALL_CELL_CLASS = 0x170689C     # a listing's cell
NAME_CLASS = 0x175111C          # its name and kind labels
PRICE_CLASS = 0x174DBA4         # its price label
PRICE_AT = 0x164                # -> the price as UTF-16 text
BUTTON_CLASS = 0x174C20C
CAPTION_AT = 0x110
REPORT = "Report Violation"     # only a player's stall has it
BOX_CELL_CLASS = 0x174B1C4      # a depository box's cell (its slot: a u32 at CELL_SLOT_AT)
CELL_SLOT_AT = 0x150
READ_EVERY = 2.0                # seconds between reads of a stall's listings, a window's cells
EVEN = 0.10                     # within 10 % of the median: "about the median"
TAG_COLORS = {"good": ("#1d3a28", "#7fe0a0"), "even": ("#33363f", "#b8b6ae"),
              "bad": ("#46201e", "#ff8a7e"), "none": ("#2a2c33", "#8a8880")}


def parse_price(text):
    """4000000 from "4,000,000"; None if it isn't a price."""
    digits = re.sub(r"[,\s.]", "", text or "")
    return int(digits) if digits.isdigit() else None


def unique_names(names=None):
    """{name: item number} of the item names only one item has."""
    names = _known_names() if names is None else names
    seen, out = set(), {}
    for item, name in names.items():
        if name in seen:
            out.pop(name, None)
            continue
        seen.add(name)
        out[name] = int(item)
    return out


def same_price(listing, asked):
    """Whether the site's `listing` asks `asked` (the stack's price, or each one's)."""
    return asked is not None and (abs(listing.cost - asked) < 0.5 or abs(listing.each - asked) < 0.5)


def stall_shown(shown, market):
    """(zone, stall) of the stall whose window shows the Listings `shown`: the one stall of the
    site's listings asking the same prices for the most of them (None: none, or a tie). A stall
    can list the same item more than once: its owner's name alone isn't needed to tell them."""
    votes = {}
    for l in shown:
        ip = market.item(l.item) if l.item is not None else None
        for key in {(x.zone_id, x.stall) for x in (ip.listings if ip is not None else ()) if same_price(x, l.asked)}:
            votes[key] = votes.get(key, 0) + 1
    ranked = sorted(votes.items(), key=lambda kv: -kv[1])
    if not ranked or len(ranked) > 1 and ranked[1][1] == ranked[0][1]:
        return None
    return ranked[0][0]


def others(ip, owner=None, asked=None, here=None):
    """The listings of `ip` in other stalls than the one looked at: neither its owner's nor in
    stall `here` ((zone, stall): stall_shown); with neither known, none asking `asked` (the
    stall's own price)."""
    if ip is None:
        return []
    out = list(ip.listings)
    if owner:
        owner = owner.casefold()
        out = [l for l in out if (l.by or "").casefold() != owner]
    if here:
        out = [l for l in out if (l.zone_id, l.stall) != tuple(here)]
    if not owner and not here and asked is not None:
        out = [l for l in out if not same_price(l, asked)]
    return out


cheapest_of = PR.cheapest_of


def cheaper_elsewhere(best, asked):
    """Whether the cheapest listing in another stall, `best`, asks less than this stall's `asked`
    (not known: it may)."""
    return best is not None and (asked is None or best.each < asked - 0.5)


def compare(asked, ip, owner=None, here=None):
    """(tag text, kind) for a listing asking `asked` against its ItemPrices `ip`: against the
    median, else (fewer than 5 sold) the median of its sales in the last 7 days (from 2 of them),
    else against the cheapest in another stall (not `owner`'s); kind "good", "even", "bad" or
    "none" (nothing to compare with: "no data")."""
    if asked is None or ip is None:
        return "no data", "none"
    usual, of = ip.usual()
    if usual:
        ref, of = usual, "median" if of == "median" else "7d median"
    else:
        cheapest = cheapest_of(others(ip, owner, asked, here))
        if cheapest is None or not cheapest.each:
            return "no data", "none"
        ref, of = float(cheapest.each), "cheapest"
    ratio = asked / ref
    if ratio <= 1 - EVEN:
        return f"−{round((1 - ratio) * 100)}%", "good"
    if ratio < 1 + EVEN:
        return f"≈ {of}", "even"
    if ratio >= 2:
        return f"{ratio:.0f}× {of}", "bad"
    return f"+{round((ratio - 1) * 100)}%", "bad"


def scale_of(client):
    """(ox, oy, sx, sy): the game window's inside on the screen, and its pixels per pixel of the
    game's interface (the windows' rects are in those: they differ when the interface is laid
    out at another size than the window's, 1920 x 1080 in a 1920 x 1057 window, say)."""
    ox, oy, cw, ch = client_origin_and_size(client.hwnd)
    try:
        gw, gh = client.gui.size()
    except Exception:
        gw, gh = cw, ch
    return ox, oy, (cw / gw if gw else 1.0), (ch / gh if gh else 1.0)


def on_screen(client, rect, scale=None):
    """A rect of the game's interface (x, y, w, h) in screen pixels."""
    ox, oy, sx, sy = scale or scale_of(client)
    x, y, w, h = rect
    return ox + x * sx, oy + y * sy, w * sx, h * sy


def pointer_on(client):
    """The pointer's place in the game's interface (in its pixels, as the windows' rects), or
    None off the game window."""
    try:
        point = W.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
        ox, oy, cw, ch = client_origin_and_size(client.hwnd)
        x, y = point.x - ox, point.y - oy
        if not (0 <= x < cw and 0 <= y < ch):
            return None
        _, _, sx, sy = scale_of(client)
        return x / sx, y / sy
    except Exception:
        return None


def inside(rect, point):
    x, y, w, h = rect
    return point is not None and x <= point[0] < x + w and y <= point[1] < y + h


@dataclass
class Listing:
    rect: tuple                 # its cell (x, y, w, h) on the game window's inside
    name: str
    item: int | None
    asked: int | None
    price_rect: tuple = None    # its price label's (where its tag goes: left of it)
    text_x: float = None        # where its name starts


OWNER = re.compile(r"^\s*Bazaar \((.+)\)\s*$")       # the stall's label "Bazaar (its owner)"


class StallWindow(GameWindow):
    """Another player's bazaar stall (an NPC's stall, of the same class, has no Report Violation)."""

    window_class = STALL_CLASS

    def caption(self, control):
        m = self.client.mem
        try:
            text = struct.unpack("<I", m.read(struct.unpack("<I", m.read(control + CAPTION_AT, 4))[0] + 0x1C, 4))[0]
            size = struct.unpack("<I", m.read(text, 4))[0]
            return m.read(text + 4, 2 * size).decode("utf-16-le", "replace") if 0 < size <= 64 else ""
        except Exception:
            return ""

    def _all(self, root, depth):
        out, level = [], [root]
        for _ in range(depth):
            level = [k for o in level for k in (self.client.reads.children(o) or ())]
            out += level
        return out

    def is_it(self, c):
        """Whether the shown window `c` is a player's stall: its button row (two levels down) has
        Report Violation. Known for READ_EVERY seconds (the window is checked every few polls)."""
        kept = self.__dict__.setdefault("_kept", {})
        now = time.monotonic()
        if c in kept and now - kept[c][0] < READ_EVERY:
            return kept[c][1]
        found = any(self._is(k, BUTTON_CLASS) and self.caption(k) == REPORT for k in self._all(c, 2))
        kept[c] = (now, found)
        return found

    def price_of(self, label):
        try:
            m = self.client.mem
            raw = m.read(struct.unpack("<I", m.read(label + PRICE_AT, 4))[0], 48)
            return parse_price(raw.decode("utf-16-le", "replace").split("\0")[0])
        except Exception:
            return None

    def listings(self, win, names):
        """[Listing] shown in the stall window `win`, top to bottom, left to right."""
        out = []
        for cell in self._all(win, 3):
            if not self._is(cell, STALL_CELL_CLASS) or not self._shown(cell):
                continue
            rect = self.rect(cell)
            if rect[2] < 100 or rect[3] < 30:
                continue
            labels, asked, price_rect = [], None, None
            for k in self._all(cell, 3):
                if self._is(k, NAME_CLASS):
                    try:
                        text = self.text_of(k)
                    except Exception:
                        text = ""
                    if text:
                        kx, ky, _, _ = self.rect(k)
                        labels.append((ky, text, kx))
                elif asked is None and self._is(k, PRICE_CLASS):
                    asked = self.price_of(k)
                    price_rect = self.rect(k)
            if not labels:
                continue
            _, name, text_x = min(labels)            # (the name on top, the kind of item under it)
            out.append(Listing(rect, name, names.get(name), asked, price_rect, text_x))
        return sorted(out, key=lambda l: (l.rect[1], l.rect[0]))

    def owner(self, win):
        """Whose stall it is, from its label "Bazaar (name)", or None."""
        for _, text in self._texts(win, 5):
            found = OWNER.match(text or "")
            if found:
                return found.group(1).strip()
        return None


market_of = PR.shared


# ---------------------------------------------------------------- another player's stall

class StallPrices(GamePanel):
    """Beside another player's bazaar stall (on its left): the listing hovered over.
    "Find stall with best price" shows the item's prices and the map of the cheapest other stall
    in the panel (Bazaar Checker's own: bazaar.PriceCheck's details and map)."""

    title = "CLEAR-B Overlay: stall prices"
    setting = "stall_prices"

    # (borrowed: the price check's item details and stall map, drawn into self.details)
    _show_details = BZ.PriceCheck._show_details
    _show_map = BZ.PriceCheck._show_map
    _leave_map = BZ.PriceCheck._leave_map
    _me = BZ.PriceCheck._me
    _zone_map = BZ.PriceCheck._zone_map
    _draw_map = BZ.PriceCheck._draw_map

    def __init__(self, app, client):
        super().__init__(app, client)
        self.stall = StallWindow(client)
        self.market = market_of(app)
        self.names = None
        self.listings = []
        self.owner = None               # whose stall it is ("Bazaar (name)"), None: not read
        self.here = None                # (zone, stall) on the site of the stall looked at (stall_shown)
        self.read_at = 0.0
        self.read_win = None
        self.pointed = None             # the Listing shown in the panel
        self.best = None                # the cheapest listing of it in another stall, or None
        self.detail = None              # (item, name) whose prices show instead (best price), or None
        self.map_of = None              # the Listing whose stall's map shows, or None
        self.shown_once = False         # the panel was filled for this stall

    def find(self):
        return self.stall.window()

    def read(self):
        now = time.monotonic()
        if self.win == self.read_win and now - self.read_at < READ_EVERY:
            return
        if self.win != self.read_win:
            self.owner = self.here = None
        self.read_at, self.read_win = now, self.win
        if self.names is None:
            self.names = unique_names()
        self.listings = self.stall.listings(self.win, self.names)
        if self.owner is None:
            self.owner = self.stall.owner(self.win)
        self.here = stall_shown(self.listings, self.market)
        self.market.wanted()

    def build(self, body):
        self.body = body
        self.summary = tk.Frame(body, bg=T.CARD)        # the listing hovered over
        self.summary.pack(fill="x")
        self.head = T.label(self.summary, "Stall prices", font=T.FONT_HEAD, wraplength=230, justify="left")
        self.head.pack(anchor="w")
        self.rows = tk.Frame(self.summary, bg=T.CARD)
        self.rows.pack(fill="x", pady=(4, 0))
        self.note = T.label(self.summary, "", fg=T.MUTED, font=T.FONT_SMALL, wraplength=230, justify="left")
        self.note.pack(anchor="w", pady=(4, 0))
        self.find_best = ttk.Button(self.summary, text="Find Cheapest Stall", style="Accent.TButton",
                                    command=self._open_best)
        self.link = T.label(self.summary, "Open on new-moon-bazaars.link", fg=T.ACCENT_HI, font=T.FONT_SMALL,
                            cursor="hand2")
        self.link.bind("<Button-1>", lambda e: self._site())
        self.details = tk.Frame(body, bg=T.CARD)        # Find stall with best price: the item's prices

    def _site(self):
        p = self.pointed
        if p is None or p.item is None:
            return
        self._website(p.item, p.name)

    def _website(self, item, name):
        url = BZ.link(item, name)
        try:
            webbrowser.open(url)
        except Exception as e:
            log.warning("can't open the browser for %s: %s", url, e)

    def _row(self, row, label, value, color=T.TEXT):
        T.label(self.rows, label, fg=T.MUTED).grid(row=row, column=0, sticky="w")
        T.label(self.rows, value, fg=color, font=T.FONT_BOLD).grid(row=row, column=1, sticky="e", padx=(12, 0))

    def _fill(self):
        self.clear(self.rows)
        p = self.pointed
        self.rows.columnconfigure(1, weight=1)
        self.best = None
        self.find_best.pack_forget()
        self.link.pack_forget()
        if p is None:
            self.head.configure(text="Stall prices")
            self.note.configure(text="Hover over an item in this stall to see its prices.")
            return
        self.head.configure(text=p.name)
        ip = self.market.item(p.item) if p.item is not None else None
        tag, kind = compare(p.asked, ip, self.owner, self.here)
        self._row(0, "Price in this stall", f"{p.asked:,}" if p.asked else "?",
                  TAG_COLORS["bad"][1] if kind == "bad" else TAG_COLORS["good"][1] if kind == "good" else T.TEXT)
        lines = []
        if ip is not None:
            median = ip.sales.median if ip.sales is not None else None
            recent = None if median else ip.recent_median()
            if median or not recent:
                self._row(1, "Bazaar median", f"{median:,.0f}" if median else "no data")
            else:
                self._row(1, f"7-day median ({len(ip.recent)} sold)", f"{recent:,.0f}")
            elsewhere = others(ip, self.owner, p.asked, self.here)
            self.best = cheapest_of(elsewhere)
            cheaper = cheaper_elsewhere(self.best, p.asked)
            if self.best is not None:
                self._row(2, "Cheapest elsewhere", f"{self.best.each:,.0f}", "#5fd08a" if cheaper else T.TEXT)
                more = f"  ·  {len(elsewhere)} on sale elsewhere" if len(elsewhere) > 1 else ""
                lines.append(f"{self.best.zone}, stall {self.best.stall}{more}")
                if not cheaper:
                    lines.append("No other stall has a lower price.")
            else:
                self._row(2, "Elsewhere", "no listings", T.MUTED)
            if ip.sales is not None:
                sold = f"{ip.sales.count} sold  ·  {ip.sales.last7} in the last 7 days"
                lines.append(sold if median or recent else sold + " (too few for a median)")
        elif p.item is None:
            lines.append("Several items share this name, so its prices cannot be shown.")
        else:
            lines.append("No data for this item." if self.market.ready() else self.market.status()[0])
        old = self.market.oldest()
        if old is not None:
            lines.append(f"prices updated {PR.ago(old)} ago")
        self.note.configure(text="\n".join(lines))
        if cheaper_elsewhere(self.best, p.asked):         # (else this stall's is the best price)
            self.find_best.pack(anchor="w", fill="x", pady=(8, 0))
        if p.item is not None:
            self.link.pack(anchor="w", pady=(4, 0))

    # ------------------------------------------------------------ Find stall with best price

    def _open_best(self):
        """The item's prices in the panel (every listing, each with its map), the cheapest other
        stall's map open on it if its place is known."""
        p, best = self.pointed, self.best
        if p is None or p.item is None:
            return
        log.info("stall prices: best price of %s (%s)", p.name, p.item)
        self.detail = (p.item, p.name)
        self.summary.pack_forget()
        self.details.pack(fill="both", expand=True)
        if best is not None and best.position is not None:
            self._show_map(best)
        else:
            self._show_details()
        self.geometry = None

    def _back(self):
        """From the item's prices back to the stall's."""
        self.detail = self.map_of = None
        self.details.pack_forget()
        self.clear(self.details)
        self.summary.pack(fill="x")
        self.geometry = None
        self._fill()

    def refresh(self):
        try:
            x, y, w, h = on_screen(self.client, self.stall.rect(self.win))
            ox, _, cw, _ = client_origin_and_size(self.client.hwnd)
        except Exception:
            return
        if self.detail is not None:            # (the item's prices: they stay till Back)
            if self.map_of is not None:
                self._draw_map()
            elif getattr(self, "detail_key", None) != (
                    self.detail[0], id(self.market.data) if self.market.ready() else None):
                self._show_details()
            width = BZ.WIDTH
        else:
            at = pointer_on(self.client)
            pointed = next((l for l in self.listings if inside(l.rect, at)), None)
            data = id(self.market.data) if self.market.ready() else None
            if pointed is not None and pointed != self.pointed or not self.shown_once or \
                    data != getattr(self, "filled_with", None):     # (new prices came: shown at once)
                self.pointed = pointed or self.pointed
                self.shown_once = True
                self.filled_with = data
                self._fill()
            width = 260
        px = x - width - 6                           # (on the stall's left, as its map; its own item
        if px < ox:                                  # tooltips open to its right)
            px = x + w + 6                           # (no room on the left: on the right)
        self.put(width, px, y)

    def closed(self):
        if self.detail is not None and self.top is not None:
            self._back()
        self.pointed, self.best, self.listings, self.read_win, self.shown_once = None, None, [], None, False
        self.owner = self.here = None


# ---------------------------------------------------------------- your bag, boxes and tank

@dataclass
class Spot:
    rect: tuple                 # the cell hovered over (x, y, w, h) in the game's interface
    item: int
    count: int | None
    window: tuple = None        # the window it is in (the label goes beside its top)
    si: tuple = None            # (the items its S2 and S3 come from (-1: its own), its tarot, its soul
                                # stone) in your bag, boxes and the Analyze window
    source: str = None          # where it is: None (your bag, a box, the Tank), "stall", "analyze" (the
                                # Analyze window), or analyze.SEARCHING / UNSURE there (item -1: not known)
    slot: int = None            # the Analyze window: the gear slot it is in (analyze.SLOT_NAMES)


INVENTORY_TITLE = "Inventory"   # the depository's own inventory window (the usual one hides meanwhile)


class DepotWindows(BZ.DepotWindow):
    """The depository's windows of the inventory's class: its boxes' (titled with their names) and
    its own Inventory, shown instead of the usual one while the depository is open."""

    def is_it(self, c):
        return super().is_it(c) or any(t == INVENTORY_TITLE for _, t in self._texts(c, 1))


class Pointed:
    """What the pointer is on in a client's bag, the depository (its boxes and its Inventory) or
    the Material Tank (reading only): the cells and what they hold, read every READ_EVERY seconds
    while a window is open."""

    def __init__(self, client, box_names):
        self.client = client
        self.depot = DepotWindows(client, box_names)
        self.box_list = BZ.DepotList(client)
        self.tank = Tank(client)
        self.box_names = box_names
        self.cells = []                 # [(rect, item, count, window rect, (S2 from, S3 from) or None)]
        self.read_at = 0.0
        self.names = None
        self.own = None                 # (Memory, Reads) of its own, for the bag's records

    def bag(self):
        """{bag slot: equip.Piece} (with what an SI'd piece's S2 and S3 come from), read in a Memory
        of its own (equip.read_bag notes the records the reader reads); None if it can't be."""
        pid = getattr(self.client, "pid", None)
        if pid is None:
            return None
        from . import equip as E
        try:
            if getattr(self, "own", None) is None:
                from . import addresses as ADDR
                from .bundle import memory as M, reads as RD
                mem = M.Memory(pid)
                self.own = (mem, ADDR.keep(RD.Reads(mem), mem))      # (only to show it)
            return E.read_bag(self.own[1], self.own[0])
        except Exception as e:
            log.debug("%s: the bag's records can't be read: %s", self.client.label(), e)
            return None

    def _held(self):
        """({slot: (item, count)}, {slot: (S2 from, S3 from, tarot, soul stone)}) of the bag: from its
        records (bag()), else the bundle's reader (no SIs then)."""
        bag = self.bag()
        if bag:
            return ({s: (p.item, p.count) for s, p in bag.items()},
                    {s: (p.stats, p.special, p.tarot, p.soul, p.worn) for s, p in bag.items() if p.instance})
        return self.client.reads.inventory() or {}, {}

    def _rect(self, cell):
        (x, y, w, h), _ = self.client.gui.geometry(cell)
        return x, y, w, h

    def _bag(self, out):
        reads = self.client.reads
        control = reads.inventory_control()
        if not (control and reads.shown(control) is True):
            return
        window = self._rect(control)
        held, si = self._held()
        for slot, cell in (reads.inventory_cells() or {}).items():
            if slot in held:
                item, count = held[slot][:2]
                out.append((self._rect(cell), item, count, window, si.get(slot)))

    def _slotted(self, win):
        """[(slot, cell)] of a depository window's cells, each by the slot it says it shows."""
        reads, m = self.client.reads, self.client.mem
        out = []
        for k in reads.children(win) or ():
            for cell in reads.children(k) or ():
                if self.depot._is(cell, BOX_CELL_CLASS):
                    try:
                        out.append((m.u32(cell + CELL_SLOT_AT), cell))
                    except Exception:
                        continue
        return out

    def _names(self):
        """The boxes' names, top to bottom: the Item Depository List's while it is open (a
        character whose list wasn't seen yet has none kept), else those kept."""
        try:
            win = self.box_list.window()
            names = self.box_list.names(win) if win else []
        except Exception:
            names = []
        return names or list(self.box_names() or ())

    def _depository(self, out):
        if not self.depot.window():              # (none open; it keeps the class's windows known)
            return
        reads = self.client.reads
        usual = reads.inventory_control()
        names, contents, held, si = None, None, None, {}
        for n in self.depot.numbers:
            win = reads.find_control(n)
            if not win or win == usual or not self.depot._shown(win):
                continue
            titles = [t for _, t in self.depot._texts(win, 1) if t]
            window = self._rect(win)
            if INVENTORY_TITLE in titles:            # your bag, as the depository shows it
                if held is None:
                    held, si = self._held()
                for slot, cell in self._slotted(win):
                    if slot in held:
                        item, count = held[slot][:2]
                        out.append((self._rect(cell), item, count, window, si.get(slot)))
                continue
            if names is None:
                names = self._names()
            # (a box is told by its name: only a name no other box has)
            box = next((names.index(t) for t in titles if names.count(t) == 1), None)
            if box is None:
                continue
            if contents is None:                     # (the boxes' contents: found with the bazaar's)
                post = getattr(getattr(self.client, "prices", None), "post", None)
                contents = (post.boxes(full=True, si=True) if post is not None else None) or []
            if box >= len(contents):
                continue
            in_box = {row[0]: row[1:] for row in contents[box]}
            for slot, cell in self._slotted(win):
                if slot in in_box:
                    item, count, *more = in_box[slot]          # (tarot, soul stone, S2 from, S3 from)
                    si = (more[2], more[3], more[0], more[1]) if len(more) >= 4 else None
                    out.append((self._rect(cell), item, count, window, si))

    def _tank(self, out):
        win = self.tank.window()
        if not win:
            return
        if self.names is None:
            self.names = unique_names()
        window = self._rect(win)
        for k in self.client.reads.children(win) or ():
            if self.tank._is(k, TANK_CELL_CLASS) and self.tank._shown(k):
                name = next((t for _, t in self.tank._texts(k, 1) if t), "")
                item = self.names.get(name)
                if item is not None:
                    out.append((self._rect(k), item, None, window))

    def read(self, force=False):
        now = time.monotonic()
        if not force and now - self.read_at < READ_EVERY:
            return
        self.read_at = now
        out = []
        for part in (self._bag, self._depository, self._tank):
            try:
                part(out)
            except Exception as e:
                log.debug("%s: %s can't be read: %s", self.client.label(), part.__name__, e)
        self.cells = out

    def at(self, point):
        """The Spot under `point`, or None."""
        found = next((cell for cell in self.cells if inside(cell[0], point)), None)
        return Spot(*found) if found else None


def pointed_for(app, client):
    """A client's one Pointed, shared by the price label and the Item Lookup's slots label (one
    read of the bag, the boxes and the tank every READ_EVERY seconds for both)."""
    pointed = getattr(client, "shared_pointed", None)
    if pointed is None:
        pointed = Pointed(client, lambda: (app.char_settings(client.name).get("depository_boxes") or ())
                          if client.name else ())
        client.shared_pointed = pointed
    return pointed


class HoverPrice(GamePanel):
    """A small label by the item hovered over in your bag, a box or the Material Tank."""

    title = "CLEAR-B Overlay: item price"
    setting = "hover_prices"

    def __init__(self, app, client):
        super().__init__(app, client)
        self.market = market_of(app)
        self.pointed = pointed_for(app, client)
        self.spot = None
        self.names = {}

    def _build(self):
        """Like a panel's, but only a label: the mouse goes through it, and it never takes the
        keyboard (nothing in it to click)."""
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
        # (click-through makes it a layered window: Windows draws one only once its see-through
        # is set, so it gets an alpha first; without it, it stayed invisible)
        top.attributes("-alpha", 0.97)
        top.update_idletasks()
        overlay_style(top, click_through=True)

    def find(self):
        self.pointed.read()
        return bool(self.pointed.cells) or None

    def read(self):
        self.market.wanted()

    def build(self, body):
        body.configure(padx=8, pady=5)
        self.head = T.label(body, "", font=T.FONT_BOLD)
        self.head.pack(anchor="w")
        self.line = T.label(body, "", fg=T.MUTED, font=T.FONT_SMALL, justify="left")
        self.line.pack(anchor="w")

    def text_for(self, spot):
        """(name, the price lines) of a Spot, or None when nothing is known of its price."""
        ip = self.market.item(spot.item)
        if ip is None:
            return None
        name = self.names.get(spot.item) or _known_names().get(str(spot.item)) or f"Item {spot.item}"
        usual, of = ip.usual()
        cheapest = ip.cheapest()
        each = usual or (cheapest.each if cheapest is not None else None)
        if each is None:
            return None
        if of == "median":
            lines = [f"Bazaar median {each:,.0f}"]
        elif usual:
            lines = [f"7-day median {each:,.0f} ({len(ip.recent)} sold)"]
        else:
            lines = [f"On sale from {each:,.0f}"]
        if spot.count and spot.count > 1:
            lines.append(f"Your {spot.count}: ≈ {each * spot.count:,.0f}")
        if usual and cheapest is not None:
            lines.append(f"On sale from {cheapest.each:,.0f}")
        return name, "\n".join(lines)

    def wanted(self):
        at = pointer_on(self.client)
        spot = self.pointed.at(at)
        self.spot = spot if spot is not None and self.text_for(spot) is not None else None
        return self.spot is not None

    def refresh(self):
        name, lines = self.text_for(self.spot)
        if self.head.cget("text") != name or self.line.cget("text") != lines:
            self.head.configure(text=name)
            self.line.configure(text=lines)
        try:
            x, y, w, h = on_screen(self.client, self.spot.window or self.spot.rect)
            ox, _, cw, _ = client_origin_and_size(self.client.hwnd)
        except Exception:
            return
        self.top.update_idletasks()
        width = max(150, self.top.winfo_reqwidth())
        px = x + w + 4                               # (beside the window's top, clear of the game's
        if px + width > ox + cw:                     # own tooltip by the item)
            px = x - width - 4                       # (no room on the right: on the left)
        self.put(width, px, y)

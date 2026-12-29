"""Run value / loot log (Tools, Run Log): what a dungeon run or a farming session brings in.

A run starts when your character enters a dungeon (or with Start run / the run hotkey, for
farming outside them) and ends once it has been out of the dungeons for RUN_GAP seconds (a death
or a short trip out is still the same run), when it enters another dungeon, or with Stop run.
Going in again meanwhile is another entry of the same run (a boss fought over and over): with more
than one, the run says how many there were and how long one took on average.
While it runs, a small overlay shows the time, the Macca, what dropped (each at its usual bazaar
price, from the Bazaar Checker's copy of the prices: no extra downloads), the XP and the total
per hour; when it ends, a summary lists every drop, and the run goes into the log (runs.json,
the last KEEP runs).

Read every READ_EVERY seconds: the bag (Reads.inventory: what came in is counted, what went out
isn't: a potion used doesn't lower the loot; nothing that came in while the depository, the
Material Tank, a vendor, a stall, a trade or an NPC talk was open), the Macca in it (Macca, and Macca Notes at their
worth), your level and XP (world.xp). Magnetite isn't counted, nor is a Presser the game makes of what
you had. It only reads.
"""
import json
import logging
import os
import time
import tkinter as tk
from tkinter import ttk

from . import prices as PR, theme as T, world, zones as Z
from .overlays.floating import COLORS, HEAD_H, Floating
from .storage import DATA_DIR, atomic_write
from .supplies import counts
from .winutil import at_game_top, stay_on_top

log = logging.getLogger("runs")

PATH = os.path.join(DATA_DIR, "runs.json")
KEEP = 200                   # runs kept in the log
READ_EVERY = 2.0             # seconds between reads during a run
RUN_GAP = 120.0              # seconds out of the dungeons before a run ends
SHORTEST = 60.0              # a run shorter than this with nothing gained isn't kept
MACCA, MACCA_NOTE, NOTE_WORTH = 799, 699, 50_000
MAGNETITE = 800              # not loot: it comes and goes with your demons
NOT_LOOT = (MACCA, MACCA_NOTE, MAGNETITE)
NOT_LOOT_KEYS = {str(i) for i in NOT_LOOT}
LEVEL_IN_MAX = 100 * 3600    # "level in ~..." isn't shown when it's further away than this
FINISH_H = 26                # the overlay's Finish run now button's row
LAST_DROPS = 3               # drops the overlay lists
ENTRIES_H = 18               # ... its line with the entries
FARMING = "Farming"
# windows items come into the bag through that aren't drops: the Item Depository List (open with
# the depository, by its NPC or remotely), the Material Tank, a vendor's or a player's stall
TRANSFER_WINDOWS = (0x173D34C, 0x171C144, 0x172498C)


PRESSER = "Presser"          # the game packs 50,000 Magnetite into a MAG Presser by itself, and apples into theirs
PRESSED = 100                # ... so many of another item gone in the same moment for each: made of what you had
PRESSED_MAG = 30_000         # (Magnetite: far more than a round of skills uses in the two seconds between reads)


def pressed(gained, name, before, have):
    """Whether `gained` more of the item called `name` were made from what the bag held already: a
    Presser, with so much of another item gone from it at the same time."""
    if not name or PRESSER.lower() not in name.lower():
        return False
    return any(n - have.get(item, 0) >= (PRESSED_MAG if item == MAGNETITE else PRESSED) * gained
               for item, n in before.items() if item not in (MACCA, MACCA_NOTE))


def gap_of(s):
    """Seconds out of the dungeons before a run ends (Run Log, the run overlay's ⚙)."""
    try:
        return max(10, int(s.get("run_gap", RUN_GAP)))
    except (TypeError, ValueError):
        return RUN_GAP


def macca_of(have):
    return have.get(MACCA, 0) + have.get(MACCA_NOTE, 0) * NOTE_WORTH


def levels(xp):
    """Your level as a number with its fraction (97.087 at 8.7 % into 97), or None."""
    if not xp:
        return None
    level, have, need = xp
    return level + have / need if need > 0 else None


def value_of(market, item):
    """An item's usual price (the median, else the 7-day median), or None."""
    if market is None or not market.ready():
        return None
    ip = market.item(item)
    usual = ip.usual() if ip is not None else None
    return usual[0] if usual and usual[0] else None


def total_value(market, items):
    return sum((value_of(market, int(i)) or 0) * n for i, n in items.items())


def money(v):
    return PR.macca(v) if v else "—"


def clock(seconds):
    seconds = max(0, int(seconds))
    h, rest = divmod(seconds, 3600)
    return f"{h}:{rest // 60:02d}:{rest % 60:02d}" if h else f"{rest // 60}:{rest % 60:02d}"


class Run:
    """One run of one character: what it gained since it began."""

    def __init__(self, who, where, have, xp, now=None, manual=False):
        self.who, self.where, self.manual = who, where, manual
        self.started = time.time() if now is None else now
        self.last = dict(have)
        self.macca0 = macca_of(have)
        self.macca = 0
        self.items = {}             # {item: count gained}
        self.drops = []             # [(item, count)], the newest last
        self.xp0 = levels(xp)
        self.xp = 0.0               # levels gained (0.148: 14.8 % of a level)
        self.out_since = None       # when it left the dungeons (the run ends RUN_GAP later)
        self.entries = 1            # how often you went into the dungeon
        self.inside = 0.0           # seconds spent in it, without the entry that is still going on
        self.entered = self.started # when that one began (None: you are out)
        self.me = None              # your character's entity number when last read (a new one: re-entered)

    def feed(self, have, xp, loot=True, name_of=lambda item: None):
        """A new count of the bag and the XP. Not `loot`: what came in isn't counted (taken from
        the depository or the Material Tank, bought, traded). Nor is a Presser made from what you
        had (pressed; `name_of(item)`: the item's name)."""
        for item, n in have.items():
            gained = n - self.last.get(item, 0)
            if loot and gained > 0 and item not in NOT_LOOT and not pressed(gained, name_of(item), self.last, have):
                self.items[item] = self.items.get(item, 0) + gained
                self.drops.append((item, gained))
                self.drops = self.drops[-20:]
        self.last = dict(have)
        self.macca = macca_of(have) - self.macca0
        now_levels = levels(xp)
        if now_levels is not None and self.xp0 is not None:
            self.xp = max(0.0, now_levels - self.xp0)

    def seconds(self, now=None):
        return (time.time() if now is None else now) - self.started

    def went_out(self, now):
        self.out_since = now
        if self.entered is not None:
            self.inside, self.entered = self.inside + now - self.entered, None

    def went_in(self, now):
        self.out_since = None
        if self.entered is None:
            self.entries, self.entered = self.entries + 1, now

    def each(self):
        """How many seconds an entry took on average, or None before one is over (the one that is still
        going on doesn't count: it would make the average too short)."""
        over = self.entries - (self.entered is not None)
        return self.inside / over if over else None

    def record(self, market, now=None):
        """The run as the log keeps it."""
        now = time.time() if now is None else now
        loot = total_value(market, self.items)
        out = {"who": self.who, "where": self.where, "started": self.started, "seconds": round(self.seconds(now)),
               "macca": self.macca, "loot": round(loot), "xp": round(self.xp, 6),
               "items": {str(i): n for i, n in self.items.items()}}
        if self.entries > 1:
            out["entries"], out["each"] = self.entries, round(self.each())
        return out

    def worth_keeping(self, now=None):
        return self.seconds(now) >= SHORTEST or self.items or self.macca


def per_hour(amount, seconds):
    return amount * 3600 / seconds if seconds >= 60 else None


class Log:
    """The runs kept (runs.json), the newest first."""

    def __init__(self, path=PATH):
        self.path = path
        try:
            with open(path, encoding="utf-8") as f:
                runs = json.load(f)
            self.runs = [r for r in runs if isinstance(r, dict)] if isinstance(runs, list) else []
        except (OSError, ValueError):
            self.runs = []
        for r in self.runs:             # (runs logged before Magnetite was left out: without it)
            if isinstance(r.get("items"), dict):
                r["items"] = {i: n for i, n in r["items"].items() if str(i) not in NOT_LOOT_KEYS}

    def add(self, run):
        self.runs = ([run] + self.runs)[:KEEP]
        try:
            atomic_write(self.path, json.dumps(self.runs, ensure_ascii=False))
        except Exception as e:
            log.warning("runs not saved: %s", e)

    def of(self, who):
        return [r for r in self.runs if r.get("who") == who]


class RunOverlay(Floating):
    """The run over the game while it runs (and its tracking: a run is tracked with or without the
    overlay showing)."""

    title = "CLEAR-B Overlay: run"
    position_key = "run_position"
    anchor = (1.0, 0.0)          # top right
    default = (-20, 120)
    kind = "run"
    header = True

    def __init__(self, overlay):
        super().__init__(overlay)
        self.run = None
        self.read_at = -1e9
        self.where = None           # (area, name) of the dungeon you're in, or None

    def head_name(self):
        return "RUN · " + (self.run.where.upper() if self.run else "")

    def enabled(self):
        return bool(self.settings().get("run_overlay", True))

    def has_content(self):
        return self.run is not None

    def market(self):
        return getattr(self.app, "market", None)

    # ------------------------------------------------------------ tracking

    def tick(self):
        """Every READ_EVERY seconds (with the overlays shown or not): where you are, and, during a
        run or in a dungeon, the bag and the XP; a run begins, goes on or ends."""
        now = time.monotonic()
        if now - self.read_at < READ_EVERY:
            return
        self.read_at = now
        s = self.settings()
        if not s.get("run_log", True):
            if self.run is not None:
                self.finish()
            return
        client = self.overlay.client
        try:
            zone = int(client.reads.zone())
        except Exception:
            return                              # (a loading screen: next time)
        area = Z.area(zone) or 0
        inside = area >= Z.DUNGEON_FROM
        if self.run is None and not inside:
            return                              # (no run, outside the dungeons: only the zone is read)
        try:
            held = world.bag(client)
        except Exception:
            return
        if not held:
            return
        have = counts(held)
        xp = world.xp(client)
        name = self._dungeon_name(zone) if inside else None
        run = self.run
        if run is not None and client.name and run.who != client.name:
            log.info("%s: another character on this client: the run of %s ends", client.label(), run.who)
            self.finish()                       # (its bag isn't this run's loot)
            run = None
        me = getattr(self.overlay, "me", None)
        if run is not None and me is not None and run.me is not None and me != run.me:
            run.last = dict(have)               # (re-entered the game: the bag taken as it is now, nothing counted)
        elif run is not None:
            run.feed(have, xp, loot=not self._moving_items(client), name_of=lambda item: item_name(self.app, item))
        if run is not None:
            run.me = me
            if run.manual:
                return
            if inside and name and run.where != name and area != getattr(run, "area", area):
                self.finish()                   # (straight into another dungeon: a new run)
                run = None
            elif inside:
                run.went_in(time.time())
            elif run.out_since is None:
                run.went_out(time.time())
            elif time.time() - run.out_since >= gap_of(s):
                self.finish()
                return
        if run is None and inside:
            self.run = Run(client.name, name or "Dungeon", have, xp)
            self.run.area = area
            self.run.me = getattr(self.overlay, "me", None)
            log.info("%s: run started in %s", client.label(), self.run.where)

    def _moving_items(self, client):
        """Whether items may be coming into the bag from somewhere other than a drop: talking to
        an NPC or trading (the buffs overlay's look), or the Item Depository List, the Material
        Tank or a vendor's or stall's window shown. Reading only."""
        if getattr(self.overlay, "talking", False):
            return True
        windows = self.__dict__.get("transfer_windows")
        if windows is None:
            from .tank import GameWindow
            windows = self.transfer_windows = [type("Transfer", (GameWindow,), {"window_class": c})(client)
                                               for c in TRANSFER_WINDOWS]
        for w in windows:
            try:
                if w.window():
                    return True
            except Exception:
                pass
        return False

    def _dungeon_name(self, zone):
        names = getattr(self.app, "zone_names", None)
        try:
            room = Z.room_name(names, self.overlay.client.pid, zone)
        except Exception:
            room = None
        guide = getattr(self.overlay, "dungeon_guide", None)
        if guide is not None and getattr(guide, "what", None) and guide.what.get("room"):
            return guide.what["room"]
        return room or "Dungeon"

    def start(self, manual=True):
        """Start run (the Run Log page, the hotkey): a farming run, outside the dungeons too."""
        client = self.overlay.client
        try:
            have = counts(client.reads.inventory())
        except Exception:
            return False
        if self.run is not None:
            self.finish()
        self.run = Run(client.name, FARMING, have, world.xp(client), manual=manual)
        self.run.me = getattr(self.overlay, "me", None)
        try:
            area = Z.area(int(client.reads.zone())) or 0
            if area >= Z.DUNGEON_FROM:
                self.run.where = self._dungeon_name(int(client.reads.zone()))
        except Exception:
            pass
        log.info("%s: run started by hand (%s)", client.label(), self.run.where)
        return True

    def finish(self):
        """End the run: into the log, and its summary (if it's worth one)."""
        run, self.run = self.run, None
        if run is None:
            return None
        if not run.worth_keeping():
            log.info("%s: run in %s too short to keep", self.overlay.client.label(), run.where)
            return None
        record = run.record(self.market())
        runs = getattr(self.app, "runs", None)
        if runs is not None:
            runs.add(record)
        log.info("%s: run in %s ended: %s (%d entries), Macca %+d, loot ~%s, XP +%.2f %%", self.overlay.client.label(),
                 run.where, clock(record["seconds"]), run.entries, record["macca"], record["loot"], record["xp"] * 100)
        page = getattr(self.app, "runs_page", None)
        if page is not None:
            page.refresh()
        if self.settings().get("run_summary", True):
            try:
                Summary(self.app, record, self.overlay.client)
            except Exception:
                log.exception("the run summary failed")
        return record

    # ------------------------------------------------------------ drawing

    def _fonts(self):
        size = self.settings().get("run_text", 9)
        return self.font(size + 5, True), self.font(size), self.font(size, True), self.font(max(7, size - 1))

    def size(self):
        run = self.run
        return (self.settings().get("run_width", 270),
                120 + (ENTRIES_H if run and entries_text(run.entries, run.each()) else 0) +
                20 * min(LAST_DROPS, len(run.drops) if run else 0) + FINISH_H)

    def paint_buttons(self, c, w):
        """The ⚙, and Finish run now along the bottom."""
        Floating.paint_buttons(self, c, w)
        if self.run is None:
            return
        h = self.size()[1] + (HEAD_H if self.header else 0)
        x0, y0, x1, y1 = 8, h - FINISH_H + 2, w - 8, h - 6
        self.zones["finish"] = (x0, y0, x1, y1)
        lit = getattr(self, "hover", None) == "finish"
        c.create_rectangle(x0, y0, x1 - 1, y1 - 1, fill=COLORS["border"] if lit else COLORS["bg"],
                           outline=COLORS["glow"] if lit else COLORS["border"])
        c.create_text((x0 + x1) // 2, (y0 + y1) // 2, text="■  Finish Run Now", font=self.font(9, True),
                      fill=COLORS["glow"] if lit else COLORS["head"])

    def pressed(self, name):
        if name == "finish":
            self.finish()
            self.hide()
            return
        super().pressed(name)

    def paint(self, c, w, h):
        run = self.run
        if run is None:
            return
        big, f, b, small = self._fonts()
        c.create_rectangle(0, 0, w - 1, h - 1, fill=COLORS["bg"], outline=COLORS["border"])
        seconds = run.seconds()
        market = self.market()
        loot = total_value(market, run.items)
        hourly = per_hour(loot + run.macca, seconds)
        self.text(c, 8, 16, clock(seconds), COLORS["text"], big, anchor="w")
        if hourly:
            self.text(c, w - 8, 16, f"≈ {money(hourly)} / hour", COLORS["ready"], b, anchor="e")
        n = sum(run.items.values())
        rows = [("Macca", f"{run.macca:+,}", COLORS["text"]),
                ("Loot", (f"≈ {loot:,.0f}  ·  {n} items" if n != 1 else
                          f"≈ {loot:,.0f}  ·  {n} item") if loot else
                 (f"{n} items" if n != 1 else
                  f"{n} item"), COLORS["ready"] if loot else COLORS["text"]),
                ("XP", self._xp_line(run, seconds), COLORS["text"])]
        y = 40
        entries = entries_text(run.entries, run.each())
        if entries:
            self.text(c, 8, y - 2, self.fit(entries, f, w - 16), COLORS["head"], f, anchor="w")
            y += ENTRIES_H
        for k, v, col in rows:
            self.text(c, 8, y, k, COLORS["head"], f, anchor="w")
            self.text(c, 62, y, self.fit(v, b, w - 70), col, b, anchor="w")
            y += 18
        drops = run.drops[-LAST_DROPS:][::-1]
        if drops:
            c.create_line(8, y - 4, w - 8, y - 4, fill=COLORS["border"])
            self.text(c, 8, y + 6, "LAST DROPS", COLORS["faint"], small, anchor="w")
            y += 22
            names = getattr(self.app, "item_names", None)
            for item, count in drops:
                image = None
                try:
                    image = self.app.item_icon(item, 16)
                except Exception:
                    pass
                if image is not None:
                    c.create_image(8, y, image=image, anchor="w")
                name = item_name(self.app, item) + (f" ×{count}" if count > 1 else "")
                self.text(c, 30, y, self.fit(name, f, w - 110), COLORS["text"], f, anchor="w")
                v = (value_of(market, item) or 0) * count
                self.text(c, w - 8, y, f"≈ {money(v)}" if v else "", COLORS["ready"] if v >= 500_000 else
                          COLORS["head"], f, anchor="e")
                y += 20

    @staticmethod
    def _xp_line(run, seconds):
        if run.xp0 is None:
            return "—"
        line = xp_text(run.xp)
        rate = run.xp / seconds if seconds >= 120 and run.xp > 0 else None
        if rate:
            left = (1 - (run.xp0 + run.xp) % 1) / rate
            if left <= LEVEL_IN_MAX:
                line += f"  ·  level in ~{clock_words(left)}"
        return line


def xp_text(levels_gained):
    """"+3.2 %" of a level; under 1 %, two decimals ("+0.04 %"); none gained: "—"."""
    pct = levels_gained * 100
    if pct <= 0:
        return "—"
    return f"+{pct:.1f} %" if pct >= 1 else f"+{max(pct, 0.01):.2f} %"


def clock_words(seconds):
    m = int(seconds // 60)
    return f"{m // 60} h {m % 60} min" if m >= 60 else f"{max(1, m)} min"


def entries_text(entries, each):
    """"20 entries, 38 s each": how often you went into the dungeon in a run and how long that took on
    average; "" for a run with one entry (or an older one, which doesn't say)."""
    if not entries or entries < 2 or each is None:
        return ""
    m, s = divmod(round(each), 60)
    took = clock_words(each) if m >= 60 else " ".join(([f"{m} min"] if m else []) + ([f"{s} s"] if s or not m else []))
    return f"{entries} entries, {took} each"


def item_name(app, item):
    from .gear import _known_names
    names = getattr(app, "item_names", None)
    try:
        name = names.get(item) if names is not None else None
    except Exception:
        name = None
    return name or _known_names().get(str(item)) or f"Item {item}"


# ---------------------------------------------------------------- the summary

def fill_summary(app, inner, record):
    """A run's summary into frame `inner` (the summary window, the Run Log page's preview): its
    numbers and every drop, best first. The icons it shows (keep them)."""
    market = getattr(app, "market", None)
    head = tk.Frame(inner, bg=T.CARD)
    head.pack(fill="x")
    T.label(head, f"Run finished: {record.get('where')}", fg=T.ACCENT_HI, font=T.FONT_TITLE).pack(side="left")
    T.label(head, record.get("who") or "", fg=T.MUTED).pack(side="right", padx=(16, 0))
    entries = entries_text(record.get("entries"), record.get("each"))
    if entries:
        T.label(inner, entries, fg=T.MUTED).pack(anchor="w", pady=(2, 0))
    seconds = record.get("seconds") or 0
    loot = record.get("loot") or 0
    hourly = per_hour(loot + (record.get("macca") or 0), seconds)
    stats = tk.Frame(inner, bg=T.CARD)
    stats.pack(fill="x", pady=(10, 0))
    cells = [("TIME", clock(seconds), T.TEXT), ("MACCA", f"{record.get('macca', 0):+,}", T.TEXT),
             ("LOOT", f"≈ {loot:,.0f}" if loot else "—", T.GREEN if loot else T.MUTED),
             ("PER HOUR", f"≈ {money(hourly)}" if hourly else "—", T.GREEN if hourly else T.MUTED),
             ("XP", xp_text(record.get("xp") or 0), T.TEXT)]
    for i, (k, v, col) in enumerate(cells):
        cell = tk.Frame(stats, bg=T.CARD)
        cell.grid(row=0, column=i, sticky="w", padx=(0, 18))
        T.label(cell, k, fg=T.FAINT, font=T.FONT_LABEL).pack(anchor="w")
        T.label(cell, v, fg=col, font=T.FONT_HEAD).pack(anchor="w")
    items = sorted(((int(i), n, (value_of(market, int(i)) or 0) * n) for i, n in (record.get("items") or {}).items()),
                   key=lambda r: (-r[2], -r[1]))
    T.label(inner, "DROPS" if items else "No drops.", fg=T.FAINT, font=T.FONT_LABEL).pack(
        anchor="w", pady=(14, 2))
    grid = tk.Frame(inner, bg=T.CARD)
    grid.pack(fill="x")
    grid.columnconfigure(1, weight=1)
    images = []
    for r, (item, n, worth) in enumerate(items[:14]):
        image = None
        try:
            image = app.item_icon(item, 20)
        except Exception:
            pass
        if image is not None:
            images.append(image)
            tk.Label(grid, image=image, bg=T.CARD).grid(row=r, column=0, sticky="w", pady=2)
        T.label(grid, item_name(app, item) + (f"  ×{n}" if n > 1 else ""),
                font=T.FONT_BOLD if r == 0 and worth else T.FONT).grid(row=r, column=1, sticky="w", padx=(6, 0))
        each = value_of(market, item)
        T.label(grid, f"{money(each)} each" if each else "no price", fg=T.MUTED, font=T.FONT_SMALL).grid(
            row=r, column=2, sticky="e", padx=(12, 0))
        T.label(grid, f"≈ {worth:,.0f}" if worth else "—", fg=T.GREEN if r == 0 and worth else T.TEXT).grid(
            row=r, column=3, sticky="e", padx=(12, 0))
    if len(items) > 14:
        T.label(inner, f"… and {len(items) - 14} more", fg=T.MUTED, font=T.FONT_SMALL).pack(anchor="w")
    T.label(inner, "Values use each item’s median price on new-moon-bazaars.link.", fg=T.FAINT,
            font=T.FONT_SMALL).pack(anchor="w", pady=(10, 0))
    return images


class Summary:
    """When a run ends (or a run clicked in the log): its numbers and every drop, best first."""

    def __init__(self, app, record, client=None):
        self.app = app
        win = self.win = tk.Toplevel(app.root)
        win.title("CLEAR-B Overlay: run")
        win.configure(bg=T.CARD)
        win.resizable(False, False)
        win.attributes("-topmost", True)
        T.dark_title_bar(win)
        tk.Frame(win, bg=T.ACCENT, height=4).pack(fill="x")
        inner = tk.Frame(win, bg=T.CARD, padx=16, pady=12)
        inner.pack(fill="both")
        self.images = fill_summary(app, inner, record)
        foot = tk.Frame(inner, bg=T.CARD)
        foot.pack(fill="x", pady=(12, 0))
        ttk.Button(foot, text="Open Run Log", style="Small.TButton", command=self._open_log).pack(side="left")
        ttk.Button(foot, text="OK", style="Accent.TButton", command=self.close).pack(side="right")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda e: self.close())
        at_game_top(win, client)
        from . import popups
        popups.dress(win, app)
        stay_on_top(win, focus=False)    # (the game keeps the keyboard: mid-fight)

    def _open_log(self):
        self.close()
        try:
            self.app.show_window()
            self.app._show_tab("runs")
        except Exception:
            log.debug("the run log can't be opened", exc_info=True)

    def close(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass


# ---------------------------------------------------------------- the app's page

class RunsPage:
    """Tools, Run Log: the switches, this week, the last runs (a click: what dropped)."""

    def __init__(self, app, parent):
        self.app = app
        self.frame, f = T.scrolled(parent)
        f.columnconfigure(0, weight=1, uniform="c")
        f.columnconfigure(1, weight=1, uniform="c")
        left, right = tk.Frame(f, bg=T.BG), tk.Frame(f, bg=T.BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        body = app._section(left, "Run Log", "Track Macca, item drops (valued at their usual bazaar prices), and "
                                             "XP from dungeon runs and farming sessions. A run starts when you "
                                             "enter a dungeon and ends after you have been outside all dungeons "
                                             "for the configured duration, or as soon as you enter another "
                                             "dungeon. This feature only reads game data.")
        body.columnconfigure(0, weight=1)
        self.card = body.master                  # (the "This is new:" tour frames it)
        self.vars = {}
        for row, (key, text) in enumerate((("run_log", "Track runs"),
                                           ("run_overlay", "Show the Run Log overlay while a run is active"),
                                           ("run_summary", "Show a summary when a run ends")), start=2):
            var = tk.BooleanVar(value=True)
            ttk.Checkbutton(body, text=text, style="Card.TCheckbutton", variable=var,
                            command=lambda k=key, v=var: self._toggle(k, v)).grid(row=row, column=0, sticky="w",
                                                                                  pady=(2, 0))
            self.vars[key] = var
        gap = self.gap_row = tk.Frame(body, bg=T.CARD)
        gap.grid(row=5, column=0, sticky="w", pady=(8, 0))
        T.label(gap, "End the run").pack(side="left")
        self.v_gap = tk.StringVar(value=str(RUN_GAP))
        self.gap_box = ttk.Spinbox(gap, from_=10, to=900, increment=10, width=5, textvariable=self.v_gap,
                                   command=self._gap)
        self.gap_box.pack(side="left", padx=6)
        self.gap_box.bind("<FocusOut>", lambda e: self._gap())
        self.gap_box.bind("<Return>", lambda e: self._gap())
        T.label(gap, "seconds after leaving the dungeon").pack(side="left")
        T.paragraph(body, "After leaving a dungeon, the run ends and its summary appears once you have stayed "
                          "outside for this long. Entering another dungeon ends the run immediately.", fg=T.FAINT,
                    font=T.FONT_SMALL).grid(row=6, column=0, sticky="ew", pady=(2, 0))
        farm = tk.Frame(body, bg=T.CARD)
        farm.grid(row=7, column=0, sticky="w", pady=(10, 0))
        self.start_button = ttk.Button(farm, text="Start Farming Run", style="Small.TButton", command=self._start)
        self.start_button.pack(side="left")
        self.farm_note = T.label(farm, "", fg=T.MUTED, font=T.FONT_SMALL)
        self.farm_note.pack(side="left", padx=(10, 0))
        T.paragraph(body, "For farming outside dungeons, start a run here or with the assigned hotkey (Hotkeys "
                          "tab). Use the same control to stop it.").grid(row=8, column=0, sticky="ew", pady=(6, 0))
        self.week = app._section(left, "Last 7 days", None)
        self.last = app._section(left, "Recent runs", None)
        from . import tool_previews as TP        # (here: it imports the overlays, which import this)
        self.preview = TP.RunPreview(app, right)
        self.refresh()

    def _settings(self):
        return self.app.char_settings(self.app.current) if self.app.current else None

    def _toggle(self, key, var):
        s = self._settings()
        if s is not None:
            s[key] = bool(var.get())
            self.app.save_settings()

    def _gap(self):
        """The Wait ... seconds box: kept between 10 and 900 (anything else: back to what it was)."""
        s = self._settings()
        if s is None:
            return
        try:
            value = min(900, max(10, int(float(self.v_gap.get()))))
        except ValueError:
            value = gap_of(s)
        s["run_gap"] = value
        self.v_gap.set(str(value))
        self.app.save_settings()

    def _overlay(self):
        client = self.app._client_of(self.app.current) if self.app.current else None
        overlay = getattr(client, "buffs", None)
        return getattr(overlay, "run", None)

    def _start(self):
        run = self._overlay()
        if run is None:
            self.farm_note.configure(text="Log in with this character first.")
            return
        if run.run is not None:
            run.finish()
        else:
            run.start()
        self.refresh()

    def refresh(self):
        s = self._settings() or {}
        for key, var in self.vars.items():
            var.set(bool(s.get(key, True)))
        try:
            typing = self.app.root.focus_get() is self.gap_box
        except (KeyError, tk.TclError):
            typing = False
        if not typing:
            self.v_gap.set(str(gap_of(s)))
        run = self._overlay()
        going = run is not None and run.run is not None
        self.start_button.configure(text="Stop Run" if going else "Start Farming Run")
        self.farm_note.configure(text=f"Running: {run.run.where}, {clock(run.run.seconds())}" if going else "")
        runs = self.app.runs.of(self.app.current) if getattr(self.app, "runs", None) and self.app.current else []
        week = [r for r in runs if time.time() - (r.get("started") or 0) < 7 * 86400]
        # (the tables are built again only when a run changed: not every second, which flickered
        # and could swallow a click on a row)
        drawn = (self.app.current, len(runs), len(week),
                 tuple((r.get("started"), r.get("seconds"), r.get("macca"), r.get("loot")) for r in runs[:15]))
        if drawn == self.__dict__.get("drawn"):
            return
        self.drawn = drawn
        for w in self.week.winfo_children()[1:]:
            w.destroy()
        if not week:
            T.label(self.week, "No runs in the last 7 days.", fg=T.MUTED).grid(row=1, column=0, sticky="w")
        else:
            secs = sum(r.get("seconds") or 0 for r in week)
            best = max(week, key=lambda r: per_hour((r.get("loot") or 0) + (r.get("macca") or 0),
                                                     r.get("seconds") or 0) or 0)
            best_hour = per_hour((best.get("loot") or 0) + (best.get("macca") or 0), best.get("seconds") or 0)
            lines = [("Runs", f"{len(week)}"), ("Time", clock_words(secs)),
                     ("Macca", f"{sum(r.get('macca') or 0 for r in week):+,}"),
                     ("Loot", f"≈ {sum(r.get('loot') or 0 for r in week):,.0f}"),
                     ("Best hour", f"≈ {money(best_hour)} ({best.get('where')})" if best_hour else "—")]
            for i, (k, v) in enumerate(lines, start=1):
                T.label(self.week, k, fg=T.MUTED).grid(row=i, column=0, sticky="w", pady=1)
                T.label(self.week, v, font=T.FONT_BOLD, fg=T.GREEN if k in ("Loot", "Best hour") else T.TEXT).grid(
                    row=i, column=1, sticky="w", padx=(16, 0))
        for w in self.last.winfo_children()[1:]:
            w.destroy()
        if not runs:
            T.label(self.last, "No runs yet. Enter a dungeon to start one.", fg=T.MUTED).grid(row=1, column=0,
                                                                                              sticky="w")
            return
        for c, t in enumerate(("WHEN", "WHERE", "TIME", "MACCA", "LOOT", "PER HOUR")):
            T.label(self.last, t, fg=T.FAINT, font=T.FONT_LABEL).grid(row=1, column=c, sticky="w", padx=(0, 10))
        for r, run in zip(range(2, 32, 2), runs):         # (two rows each: the second for its entries)
            hourly = per_hour((run.get("loot") or 0) + (run.get("macca") or 0), run.get("seconds") or 0)
            when = time.strftime("%a %H:%M", time.localtime(run.get("started") or 0))
            cells = (when, run.get("where") or "", clock(run.get("seconds") or 0), money(run.get("macca")),
                     money(run.get("loot")), f"≈ {money(hourly)}" if hourly else "—")
            for c, v in enumerate(cells):
                label = T.label(self.last, v, fg=T.TEXT if c in (1, 4, 5) else T.MUTED,
                                font=T.FONT_BOLD if c == 1 else T.FONT, cursor="hand2")
                label.grid(row=r, column=c, sticky="w", padx=(0, 10), pady=2)
                label.bind("<Button-1>", lambda e, rec=run: Summary(self.app, rec))
            entries = entries_text(run.get("entries"), run.get("each"))
            if entries:
                label = T.label(self.last, entries, fg=T.MUTED, font=T.FONT_SMALL, cursor="hand2")
                label.grid(row=r + 1, column=1, columnspan=5, sticky="w", pady=(0, 2))
                label.bind("<Button-1>", lambda e, rec=run: Summary(self.app, rec))
        T.paragraph(self.last, "Select a run to view its drops.").grid(row=40, column=0, columnspan=6, sticky="ew",
                                                                    pady=(8, 0))

"""Auto mixing (no window): repeat one Item Mix recipe until the ingredients run out.

A mix is done ~0.3 s after clicking Mix, but its animation blocks the next one for ~2.5 s. So each
mix goes: Mix -> as soon as the result arrives, close the window -> the inventory's Item Mix (or
PC -> Item Mix) -> click each ingredient stack twice in the mix window's inventory -> Mix again
(about a second per mix).

Every action goes through safety.py: the Game is a MixGame (reading, and the one talk that opens
the Taurine Drink vendor's Buy list), the mouse a MixInput (single left clicks inside the mix
window, its inventory, the PC menu, the Split window and the vendor's windows; the amount window
only while it shows Taurine Drink; in the inventory window only its Item Mix, Split and Close
buttons and the stack to split). Nothing is ever dragged.
"""
import json
import logging
import time

from .. import safety as S
from ..bundle import game as G, input_ as I, routines

log = logging.getLogger("mixer")

Stop = S.Stop


class Stopped(str):
    """run()'s "why it stopped" when a Stop ended it (not the normal end: an ingredient ran out,
    the mixes done, stopped by you): the page shows what went wrong and how to fix it."""


class RanOut(Stop):
    """An ingredient ran out: the normal end of a run."""


class StopAsked(Stop):
    """Stop (or Escape) pressed while it bought Taurine Drinks or split a stack: those can take a
    while, so they stop at their next wait (a mix itself still finishes first)."""


def item_name(item):
    return routines.ITEM_NAMES.get(str(item), f"item {item}")


# ------------------------------------------------------------------ items and recipes

RAPIDITY, SWIFTNESS, TAURINE, HUSTLE = 152, 389, S.TAURINE, 74
PRECIOUS_EGG, HYPER_GEMSTONE = 16, 123479
MACCA = 799
# The item table has three "Precious Egg" entries: any of them counts.
SAME_AS = {PRECIOUS_EGG: {16, 5742, 5743}}


def same(it, item):
    return it == item or it in SAME_AS.get(item, ())


# name -> (((item, per mix), (item, per mix)) for the two mix slots, result item)
BUILT_IN = {
    "Orb of Swiftness": (((RAPIDITY, 4), (RAPIDITY, 4)), SWIFTNESS),
    "Hustle Drink": (((SWIFTNESS, 7), (TAURINE, 20)), HUSTLE),
    # Precious Eggs cost MF: never bought, the player buys them.
    "Hyper Gemstone": (((SWIFTNESS, 7), (PRECIOUS_EGG, 3)), HYPER_GEMSTONE),
}
RECIPES = dict(BUILT_IN)


def load_recipes(path):
    """Add the recipes saved in `path` (JSON list of {name, a, na, b, nb, result}) to RECIPES.
    Returns their names."""
    try:
        with open(path, encoding="utf-8") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        return []
    names = []
    for r in saved if isinstance(saved, list) else ():
        try:
            recipe = (((int(r["a"]), int(r["na"])), (int(r["b"]), int(r["nb"]))), int(r["result"]))
            name = str(r["name"])
        except (KeyError, TypeError, ValueError):
            continue
        if name in BUILT_IN or min(recipe[0][0][1], recipe[0][1][1]) < 1:
            continue
        RECIPES[name] = recipe
        names.append(name)
    return names


def save_recipe(path, name, a, na, b, nb, result, write):
    """Save a learned recipe in `path` (replacing one with the same name) and add it to RECIPES.
    write(path, text) writes the file (storage.atomic_write)."""
    try:
        with open(path, encoding="utf-8") as f:
            saved = json.load(f)
        if not isinstance(saved, list):
            saved = []
    except (OSError, ValueError):
        saved = []
    saved = [r for r in saved if not (isinstance(r, dict) and r.get("name") == name)]
    saved.append(dict(name=name, a=a, na=na, b=b, nb=nb, result=result))
    write(path, json.dumps(saved, indent=2))
    RECIPES[name] = (((a, na), (b, nb)), result)


def forget_recipe(path, name, write):
    """Remove a learned recipe (never a built-in one) from `path` and RECIPES."""
    if name in BUILT_IN:
        return
    try:
        with open(path, encoding="utf-8") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        saved = None
    if isinstance(saved, list):
        write(path, json.dumps([r for r in saved if not (isinstance(r, dict) and r.get("name") == name)], indent=2))
    RECIPES.pop(name, None)


def missing(slots, recipe, mixes=0):
    """{item: how many more are needed} for `mixes` mixes (0: as many as the first ingredient
    allows), from Game.inventory_slots() {slot: (item, count)}."""
    (ia, na), (ib, nb) = RECIPES[recipe][0]
    have = lambda item: sum(n for it, n in slots.values() if same(it, item))
    if ia == ib:
        return {}
    n = mixes or have(ia) // na
    return {item: n * per - have(item) for item, per in ((ia, na), (ib, nb)) if n * per - have(item) > 0}


def possible(slots, recipe):
    """How many mixes the inventory allows."""
    (ia, na), (ib, nb) = RECIPES[recipe][0]
    have = lambda item: sum(n for it, n in slots.values() if same(it, item))
    if ia == ib:
        return have(ia) // (na + nb)
    return min(have(ia) // na, have(ib) // nb)


# ------------------------------------------------------------------ GUI controls in the client

MIX_WINDOW, MIX_INVENTORY = S.MIX_WINDOW, S.MIX_INVENTORY
MENU_BAR, PC_MENU = S.MENU_BAR, S.PC_MENU
BUTTON_CLASS = 0x174C20C               # text buttons
MENU_ITEM_CLASS = 0x174F7AC            # PC button, menu rows, keypad keys
CELL_CLASS = 0x174B1C4                 # inventory cells
LABEL_CLASS = 0x174DBA4
CELL = 37                              # inventory cell pitch (10 per row)
CELLS_TOP = 86                         # first inventory row below the mix inventory's top
TIMEOUT = 5.0
TALK_TIMEOUT = 30.0
POLL = 0.02

# The Taurine Drink vendor: stand next to him (nothing walks there)
VENDOR_TAB = (127, 7)                  # his item list's second tab, on its tab strip
TAURINE_MAX_PRICE = 100                # macca each; anything dearer (or not macca) isn't bought
VENDOR_CLASS, AMOUNT_CLASS, TAB_STRIP_CLASS = S.VENDOR_CLASS, S.AMOUNT_CLASS, 0x170B04C
SPLIT_CLASS = S.SPLIT_CLASS
# The Split window's labels, by their distance from its top: the stack's count, the amount typed,
# and the range it takes ("0-1000").
SPLIT_COUNT_AT, SPLIT_AMOUNT_AT, SPLIT_RANGE_AT = 49, 107, 130
INVENTORY_SLOTS = 50
ENTRY_CLASS, ENTRY_SIZE, ENTRY_SHOWN = 0x174FB54, (243, 153), 59
MAX_PER_BUY = 4000                     # the amount window takes 1-4000


class Mixer:
    """Reads and clicks the game client's GUI, through safety.py's MixGame and MixInput."""

    def __init__(self, game, notify=None):
        self.g = game
        self.gui = I.Gui(game.m)
        self.notify = notify
        self.inp = None
        self.recipe = BUILT_IN["Orb of Swiftness"]
        self._numbers = {}           # auto mixing's windows: {class: control number}
        self._shown_numbers = {}     # the vendor's and the Split window: {class: number}
        self.stop = None             # the run's Stop (threading.Event); honoured while `stoppable`
        self.stoppable = False       # buying or splitting: a Stop ends it at its next wait

    # -------------------------------------------------------------- reading the GUI
    def describe(self, obj):
        return str(self.gui.describe(obj))

    def rect(self, obj):
        (x, y, w, h), _ = self.gui.geometry(obj)
        return x, y, w, h

    def pos(self, obj):
        return self.rect(obj)[:2]

    def visible(self, obj):
        return bool(obj) and self.g.reads.shown(obj) is True and "(hidden)" not in self.describe(obj)

    def shown(self, kind):
        """One of auto mixing's windows (safety.MIX_WINDOWS), if it is on screen."""
        c = S.mix_control(self.g, self.gui, kind, self._numbers)
        return c if self.visible(c) else None

    def descendants(self, obj, depth=3):
        out = []
        if not obj:
            return out

        def walk(o, d):
            for k in self.g.reads.children(o) or ():
                if self.visible(k):
                    out.append(k)
                    if d > 1:
                        walk(k, d - 1)

        walk(obj, depth)
        return out

    def kids(self, win, cls):
        return [o for o in self.descendants(win, 5) if f"class {cls:#x}" in self.describe(o)]

    def enabled(self, obj):
        return "(greyed out)" not in self.describe(obj)

    def window(self, cls):
        """A shown window of this class (control numbers differ between clients)."""
        n = self._shown_numbers.get(cls)
        if n is not None:
            c = self.g.reads.find_control(n)
            if c and f"class {cls:#x}" in self.describe(c) and self.visible(c):
                return c
        for n, c in S.controls(self.g):
            if f"class {cls:#x}" in self.describe(c) and self.visible(c):
                self._shown_numbers[cls] = n
                return c
        return None

    def label(self, obj):
        """A label's text: a std::wstring at +0x164 (inline up to 7 chars, else behind a pointer)."""
        m = self.g.m
        try:
            size, cap = m.u32(obj + 0x174), m.u32(obj + 0x178)
            if size <= cap <= 0x10000 and cap > 7:
                t = m.read(m.u32(obj + 0x164), size * 2).decode("utf-16-le", "replace")
            elif size <= 7:
                t = m.read(obj + 0x164, size * 2).decode("utf-16-le", "replace")
            else:
                return ""
        except Exception:
            return ""
        return t if t.isprintable() else ""

    def label_at(self, win, dy):
        y0 = self.pos(win)[1]
        for o in self.kids(win, LABEL_CLASS):
            if self.pos(o)[1] - y0 == dy:
                return self.label(o)
        return ""

    def count(self, item):
        return sum(n for it, n in self.g.inventory_slots().values() if same(it, item))

    def stacks(self, item=None):
        """The inventory slots holding `item` (default: the recipe's first), with their counts."""
        item = item or self.recipe[0][0][0]
        return sorted((s, n) for s, (it, n) in self.g.inventory_slots().items() if same(it, item))

    # -------------------------------------------------------------- acting
    def until(self, cond, what, timeout=TIMEOUT):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            stop = self.__dict__.get("stop")
            if self.__dict__.get("stoppable") and stop is not None and stop.is_set():
                raise StopAsked("stopped by you")
            r = cond()
            if r:
                return r
            time.sleep(POLL)
        raise Stop(f"the game did not respond in time (waiting for {what})")

    def input(self):
        if self.inp is None:
            self.inp = S.mix_input(self.g, self.notify)
        return self.inp

    # -------------------------------------------------------------- the mix window
    # The game can re-create a window, move it while it opens, or close a menu a moment after
    # another window closes: every step looks its window up again each time it checks.
    def mix_buttons(self, win=None):
        """(Mix, Close): the bottom row's left and right buttons. Right after opening or a mix
        the window can briefly list none: wait for both."""
        def both():
            w = self.shown(MIX_WINDOW)
            b = sorted(self.kids(w, BUTTON_CLASS), key=lambda o: self.pos(o)[0]) if w else []
            return (b[0], b[-1]) if len(b) >= 2 else None
        return self.until(both, "the mix window's buttons")

    def ready(self, win=None):
        return self.enabled(self.mix_buttons()[0])

    def place(self, slot):
        """Double-click inventory slot `slot` in the mix window's inventory: it goes into a mix slot."""
        def cell():
            inv = self.shown(MIX_INVENTORY)
            if not inv:
                return None
            x0, y0 = self.pos(inv)
            want = (x0 + CELL * (slot % 10), y0 + CELLS_TOP + CELL * (slot // 10))
            found = next((o for o in self.kids(inv, CELL_CLASS) if self.pos(o) == want), None)
            return (found, want) if found else None

        for _ in range(2):
            found, (x, y) = self.until(cell, f"inventory cell {slot + 1} in the mix window")
            self.input().click_point(x + 16, y + 16, found, what=f"slot {slot + 1}", inside=MIX_INVENTORY)

    def open_mix(self):
        """The mix window, opened with the inventory's Item Mix button if it isn't open; if that
        can't be used, with PC -> Item Mix."""
        if self.shown(MIX_WINDOW):
            return self.shown(MIX_WINDOW)
        try:
            if not self.visible(self.g.reads.inventory_control()):
                self.g.open_inventory()
                self.until(lambda: self.visible(self.g.reads.inventory_control()), "the inventory to open")
            log.debug("clicking the inventory's Item Mix")
            self.input().press_item_mix()
            return self.until(lambda: self.shown(MIX_WINDOW), "the mix window")
        except Stop as e:                     # Forbidden too: refused before anything was clicked
            log.info("the inventory's Item Mix didn't open the mix window (%s): trying PC -> Item Mix", e)
        return self.open_mix_from_pc()

    def open_mix_from_pc(self):
        """The mix window, opened with PC -> Item Mix. A PC menu that closes by itself meanwhile
        is opened again (a few times)."""
        for attempt in range(3):
            if self.shown(MIX_WINDOW):
                return self.shown(MIX_WINDOW)
            bar = self.until(lambda: self.shown(MENU_BAR), "the menu bar with PC")
            if not self.shown(PC_MENU):
                pc = self.until(lambda: min(self.kids(self.shown(MENU_BAR) or bar, MENU_ITEM_CLASS),
                                            key=lambda o: self.pos(o)[0], default=None), "the PC button")
                log.debug("clicking PC at %s on the menu bar (%s)", self.rect(pc), self._numbers)
                self.input().click_control(pc, what="PC", inside=MENU_BAR)
                self.until(lambda: self.shown(PC_MENU), "the PC menu")
            time.sleep(0.15)                     # it may still close by itself (another window closing)

            def bottom_row():                    # Item Mix is the menu's bottom row
                menu = self.shown(PC_MENU)
                return menu and max(self.kids(menu, MENU_ITEM_CLASS), key=lambda o: self.pos(o)[1], default=None)

            try:
                row = self.until(bottom_row, "the PC menu rows", 2.0)
            except Stop:
                continue
            if not self.shown(PC_MENU):
                log.info("the PC menu closed by itself: opening it again")
                continue
            log.debug("clicking Item Mix at %s, the PC menu's bottom row of %d", self.rect(row),
                      len(self.kids(self.shown(PC_MENU), MENU_ITEM_CLASS)))
            self.input().click_control(row, what="Item Mix", inside=PC_MENU)
            try:
                return self.until(lambda: self.shown(MIX_WINDOW), "the mix window")
            except Stop:
                if attempt == 2:
                    raise
        raise Stop("the PC menu closed repeatedly, so Item Mix could not be opened")

    def close_mix(self, win=None):
        self.input().click_control(self.mix_buttons()[1], what="close the mix window", inside=MIX_WINDOW)
        self.until(lambda: not self.shown(MIX_WINDOW), "the mix window to close")

    def ingredient_slots(self):
        """The two inventory slots to put in the mix window, or Stop if there aren't enough.
        A recipe taking the same item twice needs two stacks: with one big enough, it's split
        evenly (split_evenly)."""
        (ia, na), (ib, nb) = self.recipe[0]
        if ia == ib:
            st = sorted(self.stacks(ia), key=lambda s: (-s[1], s[0]))
            if len(st) < 2 or st[1][1] < max(na, nb):
                if not st or st[0][1] < na + nb:
                    raise RanOut(f"not enough {item_name(ia)} left (it takes {na} + {nb})")
                self.split_evenly(st[0][0], na, nb)
                st = sorted(self.stacks(ia), key=lambda s: (-s[1], s[0]))
            return st[0][0], st[1][0]
        a = [s for s, n in self.stacks(ia) if n >= na]
        b = [s for s, n in self.stacks(ib) if n >= nb]
        if not a or not b:
            raise RanOut(f"not enough ingredients left: {self.count(ia)} {item_name(ia)}, {self.count(ib)} {item_name(ib)}")
        return a[0], b[0]

    def recover(self):
        """After a mixing step timed out: whether that mix can be tried again. Only while no
        Split, vendor or amount window is open; an open mix window is closed first (what was put
        in goes back to the inventory)."""
        if any(self.window(cls) for cls in (SPLIT_CLASS, VENDOR_CLASS, AMOUNT_CLASS)):
            return False
        try:
            if self.shown(MIX_WINDOW):
                self.close_mix(self.shown(MIX_WINDOW))
        except Stop:
            return False
        time.sleep(0.5)
        return True

    def mix_once(self, slots=None):
        a, b = slots or self.ingredient_slots()
        win = self.open_mix()
        if not self.ready(win):
            self.place(a)
            time.sleep(0.1)
            self.place(b)
            self.until(lambda: self.ready(win), "Mix to enable")
        before = self.g.inventory_slots().get(a)
        self.input().click_control(self.mix_buttons(win)[0], what="Mix", inside=MIX_WINDOW)
        self.until(lambda: self.g.inventory_slots().get(a) != before, "the mix result")
        self.close_mix(win)

    # -------------------------------------------------------------- splitting a stack
    def split_evenly(self, slot, na, nb):
        """Split the stack in `slot` in two that last the same number of mixes (na and nb a mix):
        with 4 + 4, 1001 Orbs of Rapidity become 501 and 500 (125 mixes each)."""
        have = self.g.inventory_slots()[slot][1]
        self.split(slot, (have // (na + nb)) * nb)

    def split(self, slot, amount):
        """Split `amount` off the stack in `slot` with the inventory's Split: the new stack goes to
        the first free slot. Checks the Split window shows that stack and the amount before
        confirming, and the inventory after it. A Stop ends it at its next wait (stoppable)."""
        self.stoppable = True
        try:
            return self._split(slot, amount)
        finally:
            self.stoppable = False

    def _split(self, slot, amount):
        before = dict(self.g.inventory_slots())
        item, have = before[slot]
        if not 0 < amount < have:
            raise Stop(f"cannot split {amount} from a stack of {have}")
        if len(before) >= INVENTORY_SLOTS:
            raise Stop("your inventory is full, so the stack could not be split")
        if self.shown(MIX_WINDOW):
            self.close_mix(self.shown(MIX_WINDOW))
        log.info("splitting %d %s into two stacks", have, item_name(item))
        if not self.visible(self.g.reads.inventory_control()):
            self.g.open_inventory()
            self.until(lambda: self.visible(self.g.reads.inventory_control()), "the inventory to open")
        # Clicking the selected item again uses it: so if something is selected (Split can be
        # used), Split first; only if that shows another stack, select this one.
        win = None
        if self.input().split_ready():
            win = self._open_split()
            if not self._split_shows(win, have):
                log.info("another stack was selected: selecting slot %d", slot + 1)
                self._cancel_split(win)
                self.until(lambda: not self.window(SPLIT_CLASS), "the Split window to close", 3.0)
                time.sleep(0.2)
                self.input().select_stack(slot, item, other_selected=True)
                win = None
        else:
            self.input().select_stack(slot, item)
        if win is None:
            self.until(lambda: self.input().split_ready(), "Split to enable")
            time.sleep(0.2)
            win = self._open_split()
        if not self._split_shows(win, have):
            shown = self.label_at(win, SPLIT_COUNT_AT)
            self._cancel_split(win)
            raise Stop(f"the Split window shows a stack of {shown or '?'}, not the one of {have}: not splitting")
        pad = self.keypad(win)
        self.input().click_control(pad["clear"], what="Clear", inside=("split", win))
        time.sleep(0.15)
        for ch in str(amount):
            self.input().click_control(pad[int(ch)], what=ch, inside=("split", win))
            time.sleep(0.15)
        try:
            self.until(lambda: self.label_at(win, SPLIT_AMOUNT_AT).replace(",", "") == str(amount),
                       f"the amount to show {amount}", 2.0)
        except Stop:
            self._cancel_split(win)
            raise
        ok = min(self.kids(win, BUTTON_CLASS), key=lambda o: self.pos(o)[0])
        self.input().click_control(ok, what="split it", inside=("split", win))

        def split_done():
            now = self.g.inventory_slots()
            new = [s for s, (it, n) in now.items() if s not in before and it == item and n == amount]
            return bool(new) and now.get(slot) == (item, have - amount)

        self.until(split_done, "the split stack")
        self.until(lambda: not self.window(SPLIT_CLASS), "the Split window to close", 3.0)
        # The inventory stays open: its Item Mix button opens the mix window next.

    def _open_split(self):
        self.input().press_split()
        win = self.until(lambda: self.window(SPLIT_CLASS), "the Split window")
        time.sleep(0.3)
        return win

    def _split_shows(self, win, have):
        """Whether the Split window is for a stack of `have` (its count, and the range it takes)."""
        return (self.label_at(win, SPLIT_COUNT_AT).replace(",", "") == str(have)
                and self.label_at(win, SPLIT_RANGE_AT).replace(",", "") == f"0-{have - 1}")

    def _cancel_split(self, win):
        """The Split window's rightmost button (Cancel)."""
        try:
            self.input().click_control(max(self.kids(win, BUTTON_CLASS), key=lambda o: self.pos(o)[0]),
                                       what="Cancel", inside=("split", win))
        except Exception as e:
            log.warning("left the Split window open: %s", e)

    # -------------------------------------------------------------- buying Taurine Drinks
    def wallet(self):
        """The macca held: loose macca and macca notes (as Repair All counts it)."""
        return routines.macca_held(self.g.items())

    def taurine_needed(self):
        return max(0, (self.count(SWIFTNESS) // 7) * 20 - self.count(TAURINE))

    def refill_taurine(self, mixes_left=0):
        """Buy the next round of Taurine Drinks (at most MAX_PER_BUY, as one Buy takes): what the
        Orbs of Swiftness (and `mixes_left`, if not 0) still need. Returns how many it bought."""
        need = self.taurine_needed()
        if mixes_left:
            need = min(need, max(0, mixes_left * 20 - self.count(TAURINE)))
        part = min(need, MAX_PER_BUY)
        if part <= 0:
            return 0
        log.info("%d Orbs of Swiftness, %d Taurine Drinks: buying %d", self.count(SWIFTNESS),
                 self.count(TAURINE), part)
        self.buy_taurine(part)
        return part

    def entries(self, win):
        found = [o for o in self.kids(win, ENTRY_CLASS) if self.rect(o)[2:] == ENTRY_SIZE]
        return sorted(found, key=lambda o: (self.pos(o)[1], self.pos(o)[0]))

    def open_vendor(self):
        win = self.window(VENDOR_CLASS)
        if win:
            return win
        if self.shown(MIX_WINDOW):
            self.close_mix(self.shown(MIX_WINDOW))
        log.info("talking to the Taurine Drink vendor")
        self.input()
        talk = []

        import threading

        def converse():
            try:
                self.g.talk_to_taurine_vendor()
            except Stop as e:
                talk.append(e)
            except Exception as e:
                log.debug("the talk ended with %s: %s", type(e).__name__, e)
            talk.append(True)

        threading.Thread(target=converse, name="vendor talk", daemon=True).start()
        start = time.monotonic()
        while not self.window(VENDOR_CLASS):
            if talk and isinstance(talk[0], Stop):
                raise talk[0]
            if time.monotonic() - start > TALK_TIMEOUT or (talk and time.monotonic() - start > 4):
                raise Stop("the game did not respond in time (waiting for the vendor's window)")
            time.sleep(POLL)
        win = self.window(VENDOR_CLASS)
        self.until(lambda: len(self.entries(win)) > 0, "the vendor's items")
        time.sleep(0.4)
        strip = self.until(lambda: next(iter(self.kids(win, TAB_STRIP_CLASS)), None), "the vendor's tabs")
        x, y = self.pos(strip)
        self.input().click_point(x + VENDOR_TAB[0], y + VENDOR_TAB[1], strip, what="the second tab",
                                 inside=("vendor", win))
        time.sleep(0.6)
        return win

    def close_vendor(self):
        win = self.window(VENDOR_CLASS)
        if not win:
            return
        self.input().click_control(max(self.kids(win, BUTTON_CLASS), key=lambda o: self.pos(o)[0]), what="Close",
                                   inside=("vendor", win))
        self.until(lambda: not self.window(VENDOR_CLASS), "the vendor's window to close")
        try:
            self.until(lambda: not self.g.in_conversation(), "the conversation to end", 3.0)
        except Stop:
            pass

    def keypad(self, win):
        """{digit: button, 'clear': button} of an amount window
        (rows: 7 8 9 Max / 4 5 6 Back / 1 2 3 Clear / 0 00)."""
        keys = sorted(self.kids(win, MENU_ITEM_CLASS), key=lambda o: (self.pos(o)[1], self.pos(o)[0]))
        if len(keys) != 14:
            raise Stop(f"the amount window has {len(keys)} keys, expected 14")
        r = [keys[0:4], keys[4:8], keys[8:12], keys[12:14]]
        pad = {7: r[0][0], 8: r[0][1], 9: r[0][2], 4: r[1][0], 5: r[1][1], 6: r[1][2],
               1: r[2][0], 2: r[2][1], 3: r[2][2], 0: r[3][0]}
        pad["clear"] = r[2][3]
        return pad

    def cancel(self, win):
        """The amount window's Cancel (its rightmost button). Shows something other than Taurine
        Drink: the mouse may not click in it, so it's left open (Escape closes it)."""
        try:
            self.input().click_control(max(self.kids(win, BUTTON_CLASS), key=lambda o: self.pos(o)[0]),
                                       what="Cancel", inside=("amount", win))
        except S.Forbidden:
            log.warning("left the amount window open: it doesn't show Taurine Drink")

    def buy_taurine(self, n):
        """Buy n Taurine Drinks (in parts of up to 4000), checking the item, unit price, amount and
        total before every Buy, and the inventory and wallet after it. A Stop ends it at its next
        wait (stoppable: before a Buy is confirmed, nothing is bought)."""
        self.stoppable = True
        try:
            return self._buy_taurine(n)
        finally:
            self.stoppable = False

    def _buy_taurine(self, n):
        while n > 0:
            part = min(n, MAX_PER_BUY)
            win = self.open_vendor()
            entries = self.entries(win)
            if not entries:
                raise Stop("the vendor shows no items")
            entry = entries[0]
            x, y, w, _ = self.rect(entry)
            for _ in range(2):
                self.input().click_point(x + w // 2, y + ENTRY_SHOWN // 2, entry, what="Taurine Drink",
                                         inside=("vendor", win))
            amount = self.until(lambda: self.window(AMOUNT_CLASS), "the amount window")
            try:
                self.until(lambda: self.g.m.u32(amount + S.AMOUNT_ITEM_AT) == TAURINE,
                           "the window to show Taurine Drink", 2.0)
            except Stop:
                shown = item_name(self.g.m.u32(amount + S.AMOUNT_ITEM_AT))
                self.cancel(amount)
                raise Stop(f"the first item on the second tab is {shown}, not Taurine Drink")
            time.sleep(0.3)
            unit = self.label_at(amount, 129).replace(",", "")
            if not unit.isdigit() or not 0 < int(unit) <= TAURINE_MAX_PRICE:
                self.cancel(amount)
                raise Stop(f"Taurine Drink costs {unit!r}: not buying (over {TAURINE_MAX_PRICE} macca, or not macca)")
            unit = int(unit)
            pad = self.keypad(amount)
            self.input().click_control(pad["clear"], what="Clear", inside=("amount", amount))
            time.sleep(0.15)
            for ch in str(part):
                self.input().click_control(pad[int(ch)], what=ch, inside=("amount", amount))
                time.sleep(0.15)
            try:
                self.until(lambda: self.label_at(amount, 150) == str(part), f"the amount to show {part}", 2.0)
            except Stop:
                self.cancel(amount)
                raise
            total = self.label_at(amount, 169).replace(",", "")
            if total != str(part * unit):
                self.cancel(amount)
                raise Stop(f"the total was {total} instead of {part * unit}. Purchase cancelled")
            have, wallet = self.count(TAURINE), self.wallet()
            if wallet < part * unit:
                self.cancel(amount)
                raise Stop(f"not enough macca for {part} Taurine Drinks")
            self.input().press_confirm(amount, what=f"Buy {part} Taurine Drinks")
            self.until(lambda: self.count(TAURINE) >= have + part, f"{part} Taurine Drinks to arrive")
            spent = wallet - self.wallet()
            log.info("bought %d Taurine Drinks", part)
            if spent > part * unit:
                raise Stop(f"that cost more than the {part * unit} macca expected: stopping")
            n -= part
        self.close_vendor()


# ------------------------------------------------------------------ entry points

def attach(pid):
    """Auto mixing's Game for the client with this pid (attached; close it with .__exit__)."""
    g = S.MixGame(G.Game(pid))
    g.__enter__()
    return g


def run(g, recipe, mixes=0, stop=None, progress=None, buy=False, notify=None):
    """Mix `recipe` on the MixGame `g` until `mixes` are done (0 = until an ingredient runs
    out) or `stop` (a threading.Event) is set; it's checked between mixes. buy=True with Hustle
    Drink buys the Taurine Drinks it needs in rounds: up to 4000 (one Buy), mixes until they run
    out, and buys the next round, standing next to the vendor. progress(done,
    first_ingredient_left, result_count) is called after every mix. Returns (mixes done, why it
    stopped)."""
    m = Mixer(g, notify)
    m.stop = stop
    m.recipe = RECIPES[recipe]
    result = m.recipe[1]
    done, t0 = 0, time.monotonic()
    refill = buy and m.recipe == BUILT_IN["Hustle Drink"]
    made = lambda: m.count(result)
    why = "done"
    retried = False                     # a mix that timed out is tried once more
    if progress:                        # the bar shows "mix 0 of N" right away
        progress(0, sum(n for _, n in m.stacks()), made())
    try:
        while not mixes or done < mixes:
            if stop is not None and stop.is_set():
                why = "stopped by you"
                break
            if refill and m.count(TAURINE) < 20 and m.count(SWIFTNESS) >= 7:
                if not m.refill_taurine(mixes - done if mixes else 0):
                    break
            try:
                m.mix_once()
            except RanOut:
                raise
            except Stop as e:
                if retried or not str(e).startswith("the game did not respond in time") or not m.recover():
                    raise
                log.info("%s: trying that mix again", e)
                retried = True
                continue
            retried = False
            done += 1
            left = sum(n for _, n in m.stacks())
            if done % 10 == 0 or done == mixes:
                log.info("mix %d (%.2f s each), %d %s left", done, (time.monotonic() - t0) / done, left,
                         item_name(m.recipe[0][0][0]))
            if progress:
                progress(done, left, made())
    except RanOut as e:                 # the normal end
        why = str(e)
    except StopAsked:
        why = "stopped by you"
    except Stop as e:
        why = Stopped(str(e))
        log.warning("stopped: %s", why)
    log.info("%d mixes; %s", done, why)
    return done, why


def learn(g, na, nb, notify=None, same=False, stop=None):
    """Mix the items in inventory slots 1 and 2 ONCE, to find out what they make.

    na, nb: how many of slot 1's and slot 2's item one mix takes (as the player says). same=True:
    both are slot 1's item; without a second stack of it, nb are split off slot 1 first. Returns
    dict(name, a, na, b, nb, result, made) with what the mix really used and made; raises Stop if
    the slots are empty, hold too few, or the mix gives nothing new."""
    m = Mixer(g, notify)
    m.stop = stop                       # (a split before the test mix: Escape ends it)
    slots = g.inventory_slots()
    second = 1
    if same:
        if 0 not in slots:
            raise Stop("place the item in the first inventory slot (top-left)")
        item = slots[0][0]
        others = sorted(s for s, (it, n) in slots.items() if s != 0 and it == item and n >= nb)
        if others:
            second = others[0]
        else:
            if slots[0][1] < na + nb:
                raise Stop(f"slot 1 has {slots[0][1]} {item_name(item)}: it needs {na} + {nb}")
            m.split(0, nb)
            slots = g.inventory_slots()
            second = next(s for s, (it, n) in sorted(slots.items()) if s != 0 and it == item and n == nb)
    if 0 not in slots or second not in slots:
        raise Stop("place the two items in the first two inventory slots (top-left)")
    (a, ha), (b, hb) = slots[0], slots[second]
    if ha < na or hb < nb:
        raise Stop(f"slot 1 has {ha} {item_name(a)} (needs {na}), slot {second + 1} has {hb} {item_name(b)} "
                   f"(needs {nb})")
    total = lambda inv, item: sum(n for it, n in inv.values() if it == item)
    before = dict(g.inventory_slots())
    log.info("test mix: %s (slot 1) + %s (slot 2)", item_name(a), item_name(b))
    m.recipe = (((a, na), (b, nb)), None)
    if m.shown(MIX_WINDOW):                 # it may hold other items: start from an empty window
        m.close_mix(m.shown(MIX_WINDOW))
    try:
        m.mix_once(slots=(0, second))
    except Stop:
        if m.shown(MIX_WINDOW):
            m.close_mix(m.shown(MIX_WINDOW))
        raise
    deadline = time.monotonic() + 3.0
    while True:
        after = dict(g.inventory_slots())
        got = {it for it, _ in after.values() if it not in (a, b) and total(after, it) > total(before, it)}
        if got or time.monotonic() > deadline:
            break
        time.sleep(0.05)
    if not got:
        raise Stop("no new item was made. Check the quantities and that these items can be mixed")
    if len(got) > 1:
        raise Stop(f"the test mix seems to have made several things: {[item_name(i) for i in got]}")
    result = got.pop()
    if a == b:
        ua = ub = (total(before, a) - total(after, a)) // 2
    else:
        ua, ub = total(before, a) - total(after, a), total(before, b) - total(after, b)
    made = total(after, result) - total(before, result)
    name = item_name(result)
    log.info("the test mix used %d %s + %d %s and made %d %s", ua, item_name(a), ub, item_name(b), made, name)
    return dict(name=name, a=a, na=ua or na, b=b, nb=ub or nb, result=result, made=made)

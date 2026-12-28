"""Restock: buy one item from a vendor's Buy list, round after round, until the bag is full but
for the free slots you keep.

You open the Buy list yourself (talk to the vendor, pick Buy) and click the item: its amount
window opens. Restock watches that, reading only (watch_pick): which item, its price, and which
entry of the list you clicked. Then, on Start (run), each round:

  1. the amount window: the one you opened, else the Buy list's Buy button (the item stays
     selected; if it isn't, the item clicked once first);
  2. the item and its price checked (unchanged), Max pressed (or, should Max ask for more than surely
     fits or your Macca pays for, that many typed), the amount and the total it shows checked
     (total = amount x price), and your Macca;
  3. Confirm; then exactly that many must arrive in the bag, and exactly the total leave your Macca.

How many fit: the game's stack size can't be read, so it is learnt. A round buys only what fits
even if a stack held no more than the biggest stack of the item seen so far (and tops up stacks
already there only once a round has shown that the game adds to them), so it never buys more than
the bag takes. Each round shows bigger stacks, so the next buys more; it ends when no slot is left
but those you keep.

Every click goes through safety.py's RestockInput (single left clicks on that one entry, and on the
amount window's keys and Confirm | Close only while it shows your item, over a vendor's Buy list).
It never talks
to anyone, never picks a menu choice, never touches the inventory window.
"""
import logging
import time
from dataclasses import dataclass

from .. import safety as S
from ..bundle import routines
from ..mixer.core import LABEL_CLASS, MENU_ITEM_CLASS, Mixer

log = logging.getLogger("restock")

Stop = S.Stop
BAG_SLOTS = S.BAG_SLOTS                 # the bag's slots at most (the inventory's other tabs: never)
UNIT_AT, AMOUNT_AT, TOTAL_AT, RANGE_AT = 129, 150, 169, 198   # the amount window's labels, by distance from its top
PICK_WAIT = 2.0                         # seconds: the entry under the pointer that long before the amount window
TIMEOUT = 5.0                           # seconds the game gets for each step
POLL = 0.05
KEY_GAP = 0.05                          # seconds between keypad presses
MACCA_WAIT = 1.5                        # seconds for the Macca to go down after the items came
RESCAN_EVERY = 1.0                      # seconds between looks through all windows for a new amount window
ROUND_GAP = 0.15                        # seconds after a purchase before Buy (the game ignores a click sooner)
SELECT_WAIT = 1.0                       # seconds for Buy to light up after the item is clicked
BUY_TRIES = 4                           # presses of Buy, should the amount window not open
BUY_WAIT = 0.8                          # seconds the amount window gets to open after Buy


def item_name(item):
    return routines.ITEM_NAMES.get(str(item), f"item {item}")


# ------------------------------------------------------------------ how many fit

def bag_of(held, size):
    """{slot: (item, count)} of the bag's first `size` slots (Reads.inventory's)."""
    return {s: v for s, v in (held or {}).items() if isinstance(s, int) and 0 <= s < size}


def count_of(bag, item):
    return sum(n for it, n in bag.values() if it == item)


def largest(bag, item, known=1):
    """The biggest stack of `item` seen: a stack surely holds that many (at least `known`)."""
    return max([known] + [n for it, n in bag.values() if it == item])


def room(bag, item, size, keep, stack, tops_up):
    """How many of `item` surely fit: `stack` in each free slot but the `keep` kept free, and, once
    the game was seen adding to stacks already there (tops_up), what those stacks lack of `stack`."""
    free = size - len(bag)
    n = max(0, free - keep) * stack
    if tops_up:
        n += sum(max(0, stack - c) for it, c in bag.values() if it == item)
    return n


def topped_up(before, after, item):
    """Whether a stack of `item` that was in the bag grew (the game adds to stacks there)."""
    return any(before[s][0] == item and after.get(s, (None, 0))[0] == item and after[s][1] > before[s][1]
               for s in before)


def most_of(text):
    """The most the amount window takes, from its range ("1～10000"), or None."""
    t = str(text).replace(",", "").replace(" ", "")
    for sep in ("～", "~", "-", "〜"):
        if sep in t:
            hi = t.split(sep)[-1]
            return int(hi) if hi.isdigit() and int(hi) > 0 else None
    return None


def money(text):
    """A number the game shows ("1,500") as an int, or None."""
    t = str(text).replace(",", "").replace(" ", "")
    return int(t) if t.isdigit() else None


@dataclass
class Picked:
    """What you clicked in the Buy list: the item, its price, the list and the entry."""
    item: int
    unit: int
    vendor: int
    entry: int | None
    most: int | None = None            # the most the amount window takes ("1～10000"), if read

    @property
    def name(self):
        return item_name(self.item)


class Restocker:
    amount_seen_at, scanned = None, -1e9

    def __init__(self, g, bag_size, notify=None):
        self.g = g                       # a safety.RestockGame
        self.ui = Mixer(g)               # (its reading only: the GUI's windows, labels, keypad)
        self.size = bag_size
        self.notify = notify
        self.hovered = None              # (when, entry, list) last under the pointer
        self.amount_seen = None          # the amount window last told about (watch_pick)
        self.parts = {}                  # the amount window's labels and keys, found once: {"window": ...}
        self.amount_seen_at = None       # the amount window found before (the game shows the same one again)
        self.scanned = -1e9

    # -------------------------------------------------------------- reading
    def bag(self):
        return bag_of(self.g.reads.inventory(), self.size)

    def wallet(self):
        return routines.macca_held(self.g.items())

    def amount_window(self):
        """The amount window, if it is shown. The one found before is looked at first (the game
        shows the same window again: a look takes well under a millisecond); all windows are looked
        through (about 0.3 s) only without one, or at most once a second while it is closed."""
        c = self.amount_seen_at
        if c is not None:
            try:
                if f"class {S.AMOUNT_CLASS:#x}" in self.ui.describe(c):
                    if self.ui.visible(c):
                        return c
                    if time.monotonic() - self.scanned < RESCAN_EVERY:
                        return None
                else:
                    self.amount_seen_at = None
            except Exception:
                self.amount_seen_at = None
        self.scanned = time.monotonic()
        c = self.ui.window(S.AMOUNT_CLASS)
        if c:
            self.amount_seen_at = c
        return c

    def _parts(self, amount):
        """The amount window's labels {distance from its top: label} and keypad, looked up once per
        window (its parts stay while it does)."""
        if self.parts.get("window") != amount:
            y0 = self.ui.pos(amount)[1]
            labels = {self.ui.pos(o)[1] - y0: o for o in self.ui.kids(amount, LABEL_CLASS)}
            self.parts = {"window": amount, "labels": labels, "pad": None}
        return self.parts

    def _label(self, amount, dy):
        """The text of the amount window's label `dy` below its top ("" if there's none)."""
        label = self._parts(amount)["labels"].get(dy)
        return self.ui.label(label) if label else ""

    def _keypad(self, amount):
        """{digit: key, "clear": key, "max": key} (rows: 7 8 9 Max / 4 5 6 Back / 1 2 3 Clear / 0 00)."""
        parts = self._parts(amount)
        if parts["pad"] is None:
            keys = sorted(self.ui.kids(amount, MENU_ITEM_CLASS), key=lambda o: (self.ui.pos(o)[1], self.ui.pos(o)[0]))
            if len(keys) != 14:
                raise Stop(f"the amount window has {len(keys)} keys, expected 14")
            r = [keys[0:4], keys[4:8], keys[8:12], keys[12:14]]
            parts["pad"] = {7: r[0][0], 8: r[0][1], 9: r[0][2], 4: r[1][0], 5: r[1][1], 6: r[1][2],
                            1: r[2][0], 2: r[2][1], 3: r[2][2], 0: r[3][0], "max": r[0][3], "clear": r[2][3]}
        return parts["pad"]

    def captions(self, amount):
        return S.captions_in(self.g, self.ui.gui, amount)

    def watch_pick(self, now=None):
        """Called often while you pick (reading only). A Picked once an amount window opens over a
        Buy list, saying Buy, for an item (the entry under the pointer just before it opened: the
        one clicked); a str when it opened but can't be used (why); None meanwhile."""
        now = time.monotonic() if now is None else now
        vendor = self.ui.window(S.VENDOR_CLASS)
        amount = self.amount_window()
        h = self.ui.gui.hovered()
        entry = self._entry_under(vendor, h) if vendor and h else None
        if entry:
            self.hovered = (now, entry, vendor)
        elif h and S._is(self.ui.gui, h, S.RESTOCK_BUTTON_CLASS) and not (amount and S._within(self.g, amount, h)):
            self.hovered = None          # (on a button since, e.g. Send Present: not an entry clicked)
        # (anything else under the pointer leaves it: the game dims the list under a layer of its
        # own the moment the amount window opens, and the pointer crosses the list's gaps)
        if not amount:
            self.amount_seen = None
            return None
        if amount == self.amount_seen:
            return None
        self.amount_seen = amount
        if not vendor or not S.is_buy_list(self.g, self.ui.gui, vendor):
            return "The quantity window is not associated with a vendor Buy list."
        if self.captions(amount) != S.RESTOCK_BUTTONS:
            return "This is not a purchase quantity window (the buttons are not Confirm and Close)."
        item = self.g.m.u32(amount + S.AMOUNT_ITEM_AT)
        time.sleep(0.3)                  # (its labels fill in a moment after it opens)
        unit = money(self._label(amount, UNIT_AT))
        if not item or not unit:
            return "Could not read the item or price in the quantity window."
        if not (self.hovered and now - self.hovered[0] <= PICK_WAIT and self.hovered[2] == vendor):
            return ("Restock did not detect an item selection in the Buy list. Close the quantity window, then "
                    "select the item again.")
        return Picked(item, unit, vendor, self.hovered[1], most_of(self._label(amount, RANGE_AT)))

    def _entry_under(self, vendor, h):
        """The Buy list's entry the control `h` (what the game says is under the pointer: often the
        item's name or picture inside the entry) belongs to, or None."""
        if not S._within(self.g, vendor, h):
            return None
        if S._is(self.ui.gui, h, S.RESTOCK_ENTRY_CLASS):
            return h
        return next((e for e in self.ui.kids(vendor, S.RESTOCK_ENTRY_CLASS) if S._within(self.g, e, h)), None)

    def plan(self, picked, keep):
        """(how many fit now, how many the Macca pays for) at the start, as Restock sees it."""
        bag = self.bag()
        fit = room(bag, picked.item, self.size, keep, largest(bag, picked.item), False)
        return fit, self.wallet() // picked.unit

    # -------------------------------------------------------------- acting
    def until(self, cond, what, timeout=TIMEOUT):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            r = cond()
            if r:
                return r
            time.sleep(POLL)
        raise Stop(f"the game did not respond in time (waiting for {what})")

    def _open_amount(self, inp, picked):
        """The amount window for `picked`: open already, else the Buy list's Buy button pressed. A
        purchase unselects the item (Buy greys out with the items' arrival): then the item is clicked
        first, and Buy pressed as soon as it lights up. Never while Buy is lit: clicking the item
        while it is selected unselects it."""
        for attempt in range(BUY_TRIES):
            amount = self.amount_window()
            if amount:
                return amount
            if not self._buy_ready(inp):
                if picked.entry is None:
                    raise Stop("The item is not selected in the Buy list. Select it, then start Restock again.")
                x, y, w, h = self.ui.rect(picked.entry)
                inp.click_entry(x + w // 2, y + min(h, 59) // 2)
                if not self._wait_buy(inp, SELECT_WAIT):
                    raise Stop("The item was not selected in the Buy list. Select it, then start Restock again.")
            try:
                if not inp.press_list_buy():
                    continue                   # (greyed out again just now)
            except Exception as e:
                if type(e).__name__ != "NotClickable":
                    raise
                log.info("Buy was greyed out the moment it was pressed: again")
                continue
            try:
                return self.until(self.amount_window, "the amount window", BUY_WAIT)
            except Stop:
                log.info("Buy didn't open the amount window (press %d of %d)", attempt + 1, BUY_TRIES)
        raise Stop(f"The quantity window did not open after {BUY_TRIES} attempts to select Buy.")

    def _wait_buy(self, inp, seconds):
        """Whether Buy can be pressed within `seconds` (or the amount window opened meanwhile)."""
        try:
            return bool(self.until(lambda: self._buy_ready(inp) or self.amount_window(), "Buy", seconds))
        except Stop:
            return False

    def _buy_ready(self, inp):
        """Whether the Buy list's Buy button can be pressed (something is selected)."""
        b = sorted(S.buttons_in(self.g, self.ui.gui, inp._vendor), key=lambda o: self.ui.pos(o)[0])
        return bool(b) and self.ui.enabled(b[0])

    def _type(self, inp, amount, n):
        pad = self._keypad(amount)
        inp.tap_key(pad["clear"], amount, "Clear")
        time.sleep(KEY_GAP)
        for ch in str(n):
            inp.tap_key(pad[int(ch)], amount, ch)
            time.sleep(KEY_GAP)
        self.until(lambda: money(self._label(amount, AMOUNT_AT)) == n, f"the amount to show {n}", 2.0)

    def _amount(self, inp, amount, n):
        """The amount set in the window: Max, as a player would. Should Max ask for more than `n`
        (what surely fits in the bag and the Macca pays for), `n` is typed instead. How many."""
        inp.tap_key(self._keypad(amount)["max"], amount, "Max")
        seen = []

        def settled():                       # (the same, not 0, two looks in a row)
            seen.append(money(self._label(amount, AMOUNT_AT)))
            return seen[-1] if len(seen) > 1 and seen[-1] and seen[-1] == seen[-2] else None
        try:
            shown = self.until(settled, "the amount to show after Max", 1.0)
        except Stop:
            shown = None
        if not shown or shown > n:
            self._type(inp, amount, n)
            shown = n
        return shown

    def buy_once(self, inp, picked, n):
        """Buy up to `n` of the item in one go (Max, or `n` if Max asks for more), everything checked
        before and after. (bag before, bag after, how many bought)."""
        t0 = time.monotonic()
        amount = self._open_amount(inp, picked)
        t_open = time.monotonic()
        inp.amount_buttons(amount)            # (it shows the item, over the Buy list: else Forbidden)
        self.until(lambda: money(self._label(amount, UNIT_AT)), "the price to show", 2.0)
        unit = money(self._label(amount, UNIT_AT))
        if unit != picked.unit:
            inp.press_close(amount)
            raise Stop(f"The price is now {unit:,}, not {picked.unit:,}. Purchase cancelled.")
        try:
            n = self._amount(inp, amount, n)
        except Stop:
            n = 0
        if not n or money(self._label(amount, AMOUNT_AT)) != n:
            inp.press_close(amount)
            raise Stop("The quantity window did not accept the requested amount. Purchase cancelled.")
        total = money(self._label(amount, TOTAL_AT))
        if total != n * unit:
            inp.press_close(amount)
            raise Stop(f"the total shows {total}, expected {n * unit:,}: not buying")
        before, wallet = self.bag(), self.wallet()
        if wallet < total:
            inp.press_close(amount)
            raise Stop(f"not enough Macca for {n:,} ({total:,})")
        had = count_of(before, picked.item)
        t_set = time.monotonic()
        inp.press_confirm(amount, f"Confirm purchase: {n} × {picked.name}")
        t_confirm = time.monotonic()
        try:
            self.until(lambda: count_of(self.bag(), picked.item) >= had + n, f"{n:,} {picked.name} to arrive")
        except Stop:
            got = count_of(self.bag(), picked.item) - had
            raise Stop(f"only {got:,} of {n:,} arrived: stopping") from None
        after = self.bag()
        t_came = time.monotonic()
        if count_of(after, picked.item) != had + n:
            raise Stop(f"{count_of(after, picked.item) - had:,} arrived instead of {n:,}")
        try:                                  # (the Macca a moment after the items)
            self.until(lambda: self.wallet() != wallet, "the Macca to go down", MACCA_WAIT)
        except Stop:
            pass
        spent = wallet - self.wallet()
        if spent != total:
            raise Stop(f"that took {spent:,} Macca, not the {total:,} expected: stopping")
        log.info("bought %d %s for %d Macca (%.2f s: window %.2f, amount %.2f, confirm %.2f, items %.2f, macca %.2f)",
                 n, picked.name, total, time.monotonic() - t0, t_open - t0, t_set - t_open, t_confirm - t_set,
                 t_came - t_confirm, time.monotonic() - t_came)
        return before, after, n

    def run(self, picked, keep, stop=lambda: False, progress=lambda bought, text: None):
        """Buy until the bag is full but for `keep` slots (or the Macca runs short, or stop()).
        Returns (how many bought, why it ended)."""
        inp = S.restock_input(self.g, picked.item, self.notify)
        if picked.entry is not None:
            inp.remember(picked.vendor, picked.entry)
        bag = self.bag()
        stack, tops_up, bought = largest(bag, picked.item), False, 0
        why = "done"
        try:
            while True:
                if stop():
                    why = "stopped by you"
                    break
                fit = room(bag, picked.item, self.size, keep, stack, tops_up)
                if fit <= 0:
                    why = (f"your inventory is full ({keep} slots kept free)" if keep != 1 else
                           f"your inventory is full ({keep} slot kept free)")
                    break
                n = min(fit, S.RESTOCK_MOST, picked.most or S.RESTOCK_MOST, self.wallet() // picked.unit)
                if n <= 0:
                    why = "not enough Macca for another one"
                    break
                progress(bought, f"Buying {n:,} {picked.name}…")
                before, bag, n = self.buy_once(inp, picked, n)
                bought += n
                time.sleep(ROUND_GAP)          # (the game takes the next Buy only a moment later)
                tops_up = tops_up or topped_up(before, bag, picked.item)
                stack = largest(bag, picked.item, stack)
                progress(bought, f"Bought {bought:,} {picked.name}")
        except Stop as e:
            why = str(e)
            log.warning("restock stopped: %s", why)
        except Exception as e:           # (the game moving what was read under it, the game closing)
            why = f"the game couldn't be read ({type(e).__name__}: {e})"
            log.exception("restock stopped")
        try:
            amount = self.amount_window()
            if amount:
                inp.press_close(amount)       # (left open: closed, if it is still ours)
        except Exception:
            pass
        log.info("restock: %d %s bought; %s", bought, picked.name, why)
        return bought, why

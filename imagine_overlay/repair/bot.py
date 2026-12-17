"""Repair All: repair every item the open repair window offers.

Works with any repair NPC: the repair window is the same GUI window whichever NPC opens it.
For each item the window doesn't grey out, it selects the item, presses Repair, confirms the
popup, and checks that macca went down. Every step waits for a change it can read in game
memory, not for a fixed time:

  click item   -> the Repair button turns on (or the confirm popup opens at once)
  click Repair -> the confirm popup opens (its buttons appear a moment later)
  confirm      -> the server takes the macca, and the popup closes

The server's answer to each confirmed repair is most of the time an item takes (about 0.3 s
of 0.45 s); the clicks themselves take about 0.1 s.
"""
import logging
import re
import time
from decimal import Decimal, ROUND_HALF_UP

from .. import pointer as P
from ..bundle import routines, input_ as I

REPAIR_WINDOW = 56            # GUI control of the repair window (item grid + Repair/Close)
CONFIRM_POPUP = 257           # GUI control of the confirm popup
POPUP_BUTTON_CLASS = 0x174FB54
TEXT_BUTTON_CLASS = 0x174C20C
ROWS_CLASS = 0x174E804
ICON_CLASS = 0x174B1C4
# Drawn over a cell the window won't repair, and also over the selected cell.
GREYED_OVERLAY_CLASS = 0x174E3E4
GRID_COLUMNS, CELL = 10, 37

GUI_TIMEOUT = 5.0     # a window opening or closing
REACT_TIMEOUT = 2.0   # the client reacting to a click on an item
PAID_TIMEOUT = 5.0    # the server answering a confirmed repair
POLL = 0.005          # how often a wait re-reads the game, as the bundle's own waits do

log = logging.getLogger("repair")


class Stop(Exception):
    """The run can't go on; the message says why."""


# The bundle's mouse moves the pointer onto a button and only presses once the game itself
# reports that button under the pointer, so a pointer moved away (by the player) is never a
# click somewhere else: after a few corrections the click gives up with one of these.
def why_stopped(error):
    """(short, full) plain reason for a click the bundle gave up on, or None if `error` isn't
    one. The short one fits under the Repair All button."""
    if isinstance(error, I.ClientGone):
        return "Stopped: game closed", "the game closed"
    if isinstance(error, I.Loading):
        return "Stopped: loading screen", "the game was loading"
    if isinstance(error, I.Gone):
        return "Stopped: window closed", "the window it was clicking in closed"
    if isinstance(error, I.NotHovered):          # InFront too
        return ("Stopped: the mouse moved", "The mouse moved or another window covered the button during the "
                                            "operation. No unintended click was made. Keep the mouse still and "
                                            "start the operation again.")
    if isinstance(error, I.CantClick) and P.held(error):
        return "Stopped: the pointer is held", P.held_text()
    if isinstance(error, (I.CantClick, I.NotClickable)):
        return ("Stopped: click not taken", "The game did not register a click. No unintended click was made; "
                                            "start the operation again.")
    return None


# ---------------------------------------------------------------- reading the GUI

def describe(gui, obj):
    return str(gui.describe(obj))


def class_of(text):
    m = re.search(r"class (0x[0-9a-f]+)", text)
    return int(m.group(1), 16) if m else None


def rect_of(gui, obj):
    (x, y, w, h), _ = gui.geometry(obj)
    return x, y, w, h


def shown(g, number):
    """The control `number` if it is on screen, else None."""
    c = g.reads.control(number)
    if c and g.reads.shown(c) is True and "(hidden)" not in describe(I.Gui(g.m), c):
        return c
    return None


def descendants(g, gui, obj, depth=3):
    out = []
    def walk(o, d):
        for k in g.reads.children(o) or ():
            out.append((k, describe(gui, k)))
            if d > 1:
                walk(k, d - 1)
    walk(obj, depth)
    return out


def repair_window_parts(g, gui, window):
    """Cells by inventory slot, and the Repair and Close buttons, of the open repair window."""
    parts = descendants(g, gui, window)
    grid = next((o for o, d in parts if class_of(d) == ROWS_CLASS), None)
    if grid is None:
        raise Stop("the repair window has no item grid where expected")
    gx, gy, _, _ = rect_of(gui, grid)
    cells = {}
    for o, d in descendants(g, gui, grid, depth=1):
        if class_of(d) == ICON_CLASS:
            x, y, _, _ = rect_of(gui, o)
            cells[((y - gy) // CELL) * GRID_COLUMNS + (x - gx) // CELL] = o
    buttons = sorted(((o, d) for o, d in parts if class_of(d) == TEXT_BUTTON_CLASS),
                     key=lambda od: rect_of(gui, od[0])[0])
    if len(buttons) != 2:
        raise Stop(f"expected 2 buttons on the repair window, found {len(buttons)}")
    return cells, buttons[0][0], buttons[1][0]   # cells, Repair (left), Close (right)


def popup_confirm_button(g, gui, popup):
    # Just after the popup shows, its buttons may not be built yet: wait for them.
    def find():
        found = sorted((o for o, d in descendants(g, gui, popup) if class_of(d) == POPUP_BUTTON_CLASS),
                       key=lambda o: rect_of(gui, o)[0])
        return found if len(found) == 2 else None
    buttons = wait_for("the popup's buttons", find, GUI_TIMEOUT)
    if not buttons:
        raise Stop("the confirm popup has no Confirm and Cancel buttons where expected")
    return buttons[0]   # left = confirm (the right one cancels)


def enabled(gui, obj):
    return "(greyed out)" not in describe(gui, obj)


def repairable(g, gui, cell):
    """Whether the repair window offers this item: it greys out the rest with an overlay."""
    return not any(class_of(d) == GREYED_OVERLAY_CLASS and "(hidden)" not in d
                   for _, d in descendants(g, gui, cell, depth=1))


def repairable_slots(g, gui, window):
    """Slots holding an item that the window doesn't grey out (empty cells have no overlay either)."""
    cells, _, _ = repair_window_parts(g, gui, window)
    held = g.reads.inventory()
    return [s for s in sorted(cells) if s in held and repairable(g, gui, cells[s])]


def macca(g):
    return routines.macca_held(g.items())


def short_macca(n):
    """10,400 -> 10.4k, 100,000 -> 100k, 1,000,000 -> 1m, 1,250,000 -> 1.3m, 800 -> 800."""
    units = (("m", 1_000_000), ("k", 1_000))
    for i, (unit, size) in enumerate(units):
        if n >= size * 0.99995:
            v = Decimal(n) / size
            v = v.quantize(Decimal("1") if v >= 100 else Decimal("0.1"), ROUND_HALF_UP)
            if v >= 1000 and i > 0:              # 999,960 rounds to 1000k: say 1m
                return short_macca(units[i - 1][1])
            return f"{v:f}".removesuffix(".0") + unit
    return str(n)


def wait_for(what, read, timeout):
    """Poll `read` until it returns something truthy; return it, or None on timeout."""
    deadline = time.monotonic() + timeout
    while True:
        value = read()
        if value:
            return value
        if time.monotonic() > deadline:
            log.debug("timed out after %.1fs waiting for %s", timeout, what)
            return None
        time.sleep(POLL)


# ---------------------------------------------------------------- acting

def make_input(g, notify):
    """The bundle's checked mouse/keyboard for this client, with the game brought to the front
    (its clicks pause, "Paused: focus to resume", while the game is not the foreground window).
    `notify(text)` gets the messages it would print. It comes wrapped in safety.SafeInput:
    clicks on the repair and kit windows only, never a drag."""
    from ..safety import SafeInput
    inp = SafeInput(g, g._input or I.Input(g.m, notify=notify))
    inp.bring_to_front()
    return inp


def repair_all_open(g, inp, gui, cap, progress=None, only=None):
    """Repair every item the open repair window offers; return (macca spent, items repaired).
    With `only` (inventory slots), just those: the pieces at or below their warning.

    No new repair starts once `cap` macca are spent. An item's cost is only known once the
    server takes it, so the last one can take the total past `cap`.
    `progress(done, total)` is called before each item."""
    window = shown(g, REPAIR_WINDOW)
    if not window:
        raise Stop("the repair window is not open")
    spent = repaired = 0
    # A selected item is drawn with the same overlay as a greyed-out one, so it would look
    # unrepairable. Repair is only enabled for a repairable selection: repair that one first.
    _, repair_button, _ = repair_window_parts(g, gui, window)
    if only is None and enabled(gui, repair_button):        # (with `only`, its slot isn't known)
        spent = confirm_repair(g, inp, gui, repair_button, "the selected item")
        repaired = 1
    window = shown(g, REPAIR_WINDOW)
    if not window:
        raise Stop("the repair window closed during the run")
    slots = repairable_slots(g, gui, window)
    if only is not None:
        slots = [s for s in slots if s in only]
    for i, s in enumerate(slots):
        if spent >= cap:
            raise Stop((f"Reached the Macca spending limit of {cap:,} after repairing {repaired} items ({spent:,} "
                        "spent)."))
        if progress:
            progress(i, len(slots))
        window = shown(g, REPAIR_WINDOW)
        if not window:
            raise Stop("the repair window closed during the run")
        cost = repair_slot(g, inp, gui, window, s)
        spent += cost
        repaired += bool(cost)
    return spent, repaired


def repair_slot(g, inp, gui, window, slot):
    """Repair the item in inventory slot `slot`; return the macca it cost (0 if skipped)."""
    cells, repair_button, _ = repair_window_parts(g, gui, window)
    cell = cells.get(slot)
    if cell is None:
        raise Stop(f"inventory slot {slot} has no cell in the repair window")
    if not repairable(g, gui, cell):
        log.info("slot %s: greyed out (can't be repaired), skipped", slot)
        return 0
    inp.click_control(cell, what=f"inventory slot {slot}", inside=REPAIR_WINDOW)
    reacted = wait_for(f"a reaction to slot {slot}",
                       lambda: shown(g, CONFIRM_POPUP) or (enabled(gui, repair_button) and "button"),
                       REACT_TIMEOUT)
    if not reacted:
        log.info("slot %s: no repair offered, skipped", slot)
        return 0
    return confirm_repair(g, inp, gui, repair_button, f"slot {slot}")


def confirm_repair(g, inp, gui, repair_button, what):
    """With an item selected: press Repair, confirm the popup, and check that macca dropped."""
    before = macca(g)
    popup = shown(g, CONFIRM_POPUP)
    if not popup:
        inp.click_control(repair_button, what="the Repair button", inside=REPAIR_WINDOW)
        popup = wait_for("the confirm popup", lambda: shown(g, CONFIRM_POPUP), GUI_TIMEOUT)
        if not popup:
            raise Stop(f"{what}: Repair opened no confirm popup")
    inp.click_control(popup_confirm_button(g, gui, popup), what="the confirm button", inside=CONFIRM_POPUP)
    paid = wait_for("macca to drop", lambda: macca(g) < before, PAID_TIMEOUT)
    closed = wait_for("the popup to close", lambda: not shown(g, CONFIRM_POPUP), GUI_TIMEOUT)
    if not paid:
        raise Stop(f"{what}: confirmed, but macca did not change; the repair may have been refused")
    if not closed:
        raise Stop(f"{what}: paid, but the confirm popup stayed open")
    cost = before - macca(g)
    log.info("%s: repaired for %s macca", what, f"{cost:,}")
    return cost


def close_repair_window(g, inp, gui):
    window = shown(g, REPAIR_WINDOW)
    if not window:
        return
    _, _, close_button = repair_window_parts(g, gui, window)
    inp.click_control(close_button, what="the Close button", inside=REPAIR_WINDOW)
    if not wait_for("the repair window to close", lambda: not shown(g, REPAIR_WINDOW), GUI_TIMEOUT):
        raise Stop("Close did not close the repair window")

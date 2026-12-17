"""Repair kits: win back maximum durability that NPC repairs lost.

An NPC repair restores each durability point with a chance (98%, say); a point that fails
lowers the item's MAXIMUM durability. Repair Kits and Repair Tools restore maximum durability,
never past the item's original maximum. Using one (from the inventory) opens a window that lists
only the items that can still be restored, so that list is all there is to check: empty means
nothing was lost.

Kits can only be used from an open inventory, so it is opened first. Then one kit, step by
step, each step waiting for something it can read in game memory:

  use the kit in the inventory  -> the kit window opens (GUI control 322)
  no item listed                -> Cancel, done: nothing to restore
  double-click the first item   -> a confirm popup opens (GUI control 453)
  confirm                       -> the kit count drops, and the windows close
"""
import logging
import struct

from .bot import GUI_TIMEOUT, REACT_TIMEOUT, Stop, describe, descendants, rect_of, shown, wait_for

KIT_WINDOW = 322
KIT_CONFIRM = 453
INVENTORY_WINDOW = 50      # the inventory's GUI control (the bundle's window number for it is 71)
REPAIR_KIT = 339                       # restores a random amount
REPAIR_TOOLS = (5592, 337)             # Repair Tool (Non-Trade) and Repair Tool
HYPER_KITS = (338, 5595)               # Repair Tool (Hyper) and (Hyper, Non-Trade): always 5
USED_TIMEOUT = 5.0                     # the server taking the kit
LABEL_AT = 0x164                       # a label's text: a UTF-16 std::wstring in the control
YES = ("yes", "ok", "confirm", "use", "restore")
NO = ("no", "cancel", "close")

log = logging.getLogger("repair.kits")


def kit_order(use_hyper):
    """The kits to use, first choice first: Repair Kits, Repair Tools (the Non-Trade ones
    first), then the Hyper tools if allowed."""
    return (REPAIR_KIT,) + REPAIR_TOOLS + (HYPER_KITS if use_hyper else ())


def kit_counts(g):
    counts = {}
    for item, n in g.reads.inventory().values():
        counts[item] = counts.get(item, 0) + n
    return counts


def kits_held(g, use_hyper):
    """How many usable kits the character holds."""
    counts = kit_counts(g)
    return sum(counts.get(item, 0) for item in kit_order(use_hyper))


def open_inventory(g):
    """Open the inventory if it isn't open (kits can't be used otherwise)."""
    if shown(g, INVENTORY_WINDOW):
        return
    g.open_inventory()
    if not wait_for("the inventory", lambda: shown(g, INVENTORY_WINDOW), GUI_TIMEOUT):
        raise Stop("the inventory did not open")


def next_kit(g, order):
    """(inventory slot, item) of the first kit in `order` that is held, or None."""
    held = g.reads.inventory()
    for item in order:
        for slot, (it, n) in sorted(held.items()):
            if it == item and n > 0:
                return slot, item
    return None


def label(g, control, depth=3):
    """The first label text in `control` or below it ("" if none)."""
    def text(c):
        try:
            size, cap = struct.unpack("<II", g.m.read(c + LABEL_AT + 16, 8))
            if not 0 < size < 64:
                return ""
            src = c + LABEL_AT if cap < 8 else struct.unpack("<I", g.m.read(c + LABEL_AT, 4))[0]
            return g.m.read(src, size * 2).decode("utf-16-le", "replace").strip()
        except Exception:
            return ""
    found = text(control)
    if found or depth == 0:
        return found
    for k in g.reads.children(control) or ():
        found = label(g, k, depth - 1)
        if found:
            return found
    return ""


def pick(g, buttons, words, fallback, gui=None):
    """The button whose label is one of `words`; else buttons[fallback] (labels unreadable).
    With `gui`, greyed-out buttons don't count: the only one left is the one to press."""
    if gui is not None:
        live = [b for b in buttons if "(greyed out)" not in describe(gui, b)]
        if len(live) == 1:
            return live[0]
        buttons = live or buttons
    for b in buttons:
        if label(g, b).lower() in words:
            return b
    return buttons[fallback]


def kit_window_parts(g, gui, window):
    """The listed item cells, left to right, and the window's buttons, left to right."""
    kids = list(g.reads.children(window) or ())
    cells = []
    for k in kids:
        x, y, w, h = rect_of(gui, k)
        if w == h == 37:                                   # an item slot
            # Every slot has its 32 px icon, empty or not; a slot holding an item has something
            # drawn on the icon too (its grade letter).
            icons = [o for o, _ in descendants(g, gui, k, depth=1)
                     if g.reads.shown(o) and rect_of(gui, o)[2] == 32]
            if any(g.reads.shown(o) for i in icons for o in g.reads.children(i) or ()):
                cells.append((x, k))
    bar = next((k for k in kids if rect_of(gui, k)[3] == 19), None)
    buttons = []
    if bar is not None:
        buttons = sorted((o for o in g.reads.children(bar) or () if rect_of(gui, o)[2] > 20),
                         key=lambda o: rect_of(gui, o)[0])
    return [k for _, k in sorted(cells)], buttons


def confirm_buttons(g, gui, popup):
    """The confirm popup's two buttons, left to right."""
    def find():
        bar = next((k for k in g.reads.children(popup) or () if rect_of(gui, k)[3] == 19), None)
        if bar is None:
            return None
        found = sorted(g.reads.children(bar) or (), key=lambda o: rect_of(gui, o)[0])
        return found if len(found) == 2 else None
    found = wait_for("the confirm popup's buttons", find, GUI_TIMEOUT)
    if not found:
        raise Stop("the confirm popup has no buttons where expected")
    return found


def cancel(g, inp, gui, buttons, used):
    """Close the kit window with its Cancel button (with nothing listed, OK is greyed out and
    Cancel is the one button left); say why the run ends."""
    if buttons and shown(g, KIT_WINDOW):
        inp.click_control(pick(g, buttons, NO, -1, gui), what="Cancel", inside=KIT_WINDOW)
        if not wait_for("the kit window to close", lambda: not shown(g, KIT_WINDOW), GUI_TIMEOUT):
            raise Stop("Cancel did not close the kit window")
    return "nothing left to restore" if used else "nothing to restore"


def use_kits(g, inp, gui, most, use_hyper, progress=None):
    """Use kits until nothing is listed, the kits run out, or `most` were used; return
    (kits used, why it stopped). `progress(used)` is called before each kit."""
    order = kit_order(use_hyper)
    used = 0
    if next_kit(g, order) is None:
        return used, "no repair kits to use"
    open_inventory(g)
    while True:
        if used >= most:
            return used, f"used the most kits a run may ({most})"
        kit = next_kit(g, order)
        if kit is None:
            return used, "no repair kits left" if used else "no repair kits to use"
        slot, item = kit
        if progress:
            progress(used)
        before = kit_counts(g).get(item, 0)
        g._double_click_item(slot)
        window = wait_for("the kit window", lambda: shown(g, KIT_WINDOW), GUI_TIMEOUT)
        if not window:
            raise Stop("using the repair kit opened no window")
        cells, buttons = kit_window_parts(g, gui, window)
        if not cells:
            return used, cancel(g, inp, gui, buttons, used)
        inp.click_burst(cells[0], 2, what="the first listed item", inside=KIT_WINDOW)
        popup = wait_for("the confirm popup", lambda: shown(g, KIT_CONFIRM), REACT_TIMEOUT)
        if not popup:
            # The item can't take more (the list can still show it once it is fully restored):
            # nothing left to restore. No kit was spent.
            log.info("no confirm popup for the listed item (%s): taken as nothing left to restore",
                     "; ".join(d for _, d in descendants(g, gui, cells[0], depth=1)))
            if kit_counts(g).get(item, 0) < before:
                raise Stop("a kit was used up, but no confirm popup showed")
            return used, cancel(g, inp, gui, kit_window_parts(g, gui, window)[1], used)
        inp.click_control(pick(g, confirm_buttons(g, gui, popup), YES, 0), what="the confirm button",
                          inside=KIT_CONFIRM)
        if not wait_for("the kit to be used", lambda: kit_counts(g).get(item, 0) < before, USED_TIMEOUT):
            raise Stop(("The confirmation was accepted, but no Repair Kit was consumed. The server may have "
                        "rejected the request."))
        if not wait_for("the windows to close",
                        lambda: not shown(g, KIT_CONFIRM) and not shown(g, KIT_WINDOW), GUI_TIMEOUT):
            raise Stop("a kit was used, but its windows stayed open")
        used += 1
        log.info("used kit %s on the first listed item (%s used)", item, used)

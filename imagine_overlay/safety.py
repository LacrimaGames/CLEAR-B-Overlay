"""What this program may do in the game, and the two things it must never do.

NEVER, under any circumstance:
  1. drag an item out of the inventory (the game's way to drop/discard an item), and
  2. sell an item to an NPC.
Some items are highly valuable. Neither is a feature, and neither may ever become one.

So the bundle's Game and Input are never used directly. They are handed out only wrapped:

  ReadOnlyGame  the overlays' Game: reading methods only, nothing that acts.
  SafeGame      Repair All's Game: reading, plus exactly two actions: open the inventory, and
                double-click (use) an inventory slot, and only a slot that holds a repair kit.
  SafeInput     Repair All's mouse: single clicks and double clicks on one control, and only on
                a control inside the repair window, the kit window or their confirm popups.
                No drags, no held buttons, no keys, no clicks at a point, on the ground or on
                the inventory window.
  MixGame       Auto mixing's Game: reading, plus two actions: open the inventory, and the fixed
                talk with the Taurine Drink vendor that picks Buy (never any other choice of his).
  MixInput      Auto mixing's mouse: single left clicks on a control inside the mix window, the
                mix window's inventory, the PC menu, the Split window, or the Taurine Drink
                vendor's windows, and on that vendor's amount window only while it shows Taurine
                Drink. No drags, no held buttons, no keys. In the inventory window only three
                clicks: select a stack of the recipe's item, its Split button, its Close button,
                and only while its buttons are exactly Use | Collate | Split | Drop | Details |
                Close (Drop is right next to Split: never clicked), and its Item Mix button,
                only while the row above is exactly Material Tank | Valuables | Maps | Status |
                Item Mix. A stack is never clicked
                while Split can be used (something is selected): clicking the selected item
                again uses it.

Anything else raises Forbidden before it reaches the game. tests/test_overlay.py checks these
wrappers, and that no code in the package names the bundle's drop or discard actions.
"""
import re

from .bundle import routines, input_ as I
from .repair.bot import Stop, describe, shown

# GUI windows (control numbers) clicks may land in.
REPAIR_WINDOW, REPAIR_CONFIRM = 56, 257
KIT_WINDOW, KIT_CONFIRM = 322, 453
CLICKABLE_WINDOWS = {REPAIR_WINDOW, REPAIR_CONFIRM, KIT_WINDOW, KIT_CONFIRM}
INVENTORY_WINDOW = 50              # the inventory's GUI control
# The only items that may ever be double-clicked (used): Repair Kit, Repair Tool (Hyper),
# Repair Tool (Hyper, Non-Trade).
USABLE_ITEMS = {339, 338, 5595}
MOST_CLICKS = 2                     # a double click, at most
SEARCH_DEPTH = 6                    # how deep a control may sit inside its window
# Words no allowed action's name may contain, whatever a whitelist says.
NEVER = re.compile(r"drop|discard|sell|shop|trade|drag|throw|trash|give|bazaar|auction", re.I)

GAME_READS = {"reads", "m", "items", "character_effects", "partner", "partner_data", "demons",
              "in_conversation"}
GAME_ACTIONS = {"begin_command", "open_inventory", "_input"}
INPUT_ALLOWED = {"bring_to_front", "in_front"}


class Forbidden(Stop):
    """An action this program must never take."""


def _check_name(name, allowed, what):
    if name not in allowed or NEVER.search(name):
        raise Forbidden(f"{what}.{name} is not allowed")


class ReadOnlyGame:
    """The bundle's Game, for reading only."""

    def __init__(self, game):
        object.__setattr__(self, "_game", game)

    def __getattr__(self, name):
        _check_name(name, GAME_READS, "Game (read-only)")
        return getattr(self._game, name)

    def __setattr__(self, name, value):
        raise Forbidden("a read-only Game can't be changed")

    def __enter__(self):
        self._game.__enter__()
        return self

    def __exit__(self, *exc):
        return self._game.__exit__(*exc)


class SafeGame(ReadOnlyGame):
    """Repair All's Game: reading, opening the inventory, and using a repair kit."""

    def __getattr__(self, name):
        _check_name(name, GAME_READS | GAME_ACTIONS, "Game")
        return getattr(self._game, name)

    def _double_click_item(self, slot):
        """Use the item in `slot`, which must hold a repair kit right now."""
        held = self._game.reads.inventory().get(slot)
        if not held or held[0] not in USABLE_ITEMS or held[1] <= 0:
            raise Forbidden(f"inventory slot {slot} holds {held}, not a repair kit; not using it")
        return self._game._double_click_item(slot)


def _inside(g, control, window):
    """Whether `control` is the shown GUI window `window` or sits inside it."""
    return _within(g, shown(g, window), control)


def _within(g, root, control):
    """Whether `control` is `root` or sits inside it."""
    if not root:
        return False
    if control == root:
        return True
    level = [root]
    for _ in range(SEARCH_DEPTH):
        level = [k for o in level for k in (g.reads.children(o) or ())]
        if control in level:
            return True
        if not level:
            break
    return False


class SafeInput:
    """The bundle's Input, for clicks on the repair and kit windows only."""

    def __init__(self, g, inp):
        self._g, self._inp = g, inp

    def __getattr__(self, name):
        _check_name(name, INPUT_ALLOWED, "Input")
        return getattr(self._inp, name)

    def _check(self, control, inside):
        if inside not in CLICKABLE_WINDOWS:
            raise Forbidden(f"clicks into GUI window {inside} are not allowed")
        if shown(self._g, INVENTORY_WINDOW) and _inside(self._g, control, INVENTORY_WINDOW):
            raise Forbidden("clicks on the inventory window are not allowed")
        if not _inside(self._g, control, inside):
            raise Forbidden(f"the control to click is not inside GUI window {inside}")

    def click_control(self, control, what, inside):
        self._check(control, inside)
        return self._inp.click_control(control, what=what)

    def click_burst(self, control, times, what, inside):
        if not 1 <= times <= MOST_CLICKS:
            raise Forbidden(f"{times} clicks in a burst are not allowed")
        self._check(control, inside)
        return self._inp.click_burst(control, times, what=what)



# ---------------------------------------------------------------- Auto mixing

# The windows auto mixing clicks in. Their find_control numbers differ between clients (one
# client's menu bar is 34, another's 35; the mix window only gets one once it was opened), so
# they are known by their class. The PC menu shares its class with the menu bar's other menus:
# it is the one right after the menu bar.
MIX_WINDOW, MIX_INVENTORY, MENU_BAR, PC_MENU = "mix window", "mix inventory", "menu bar", "PC menu"
MIX_CLASSES = {MIX_WINDOW: 0x1734294, MIX_INVENTORY: 0x17346B4, MENU_BAR: 0x170E5A4}
PC_MENU_CLASS = 0x170E9C4
MIX_WINDOWS = {MIX_WINDOW, MIX_INVENTORY, MENU_BAR, PC_MENU}
# How far to look: a client with many windows numbers them past 2000 (one client's mix window is
# 399, another's 1253); the numbers end where a long run of them is empty.
CONTROL_NUMBERS, EMPTY_RUN = 10000, 1000


def controls(g):
    """(number, control) of every control the client has made, in number order."""
    empty = 0
    for n in range(CONTROL_NUMBERS):
        try:
            c = g.reads.find_control(n)
        except Exception:
            c = None
        if not c:
            empty += 1
            if empty >= EMPTY_RUN:
                return
            continue
        empty = 0
        yield n, c
# The Taurine Drink vendor's windows have no fixed number: known by their class.
VENDOR_CLASS, AMOUNT_CLASS = 0x172498C, 0x17230CC
SPLIT_CLASS = 0x173298C                # the Split window (the inventory's Split button opens it)
MIX_WINDOW_CLASSES = {"vendor": VENDOR_CLASS, "amount": AMOUNT_CLASS, "split": SPLIT_CLASS}
# The inventory window's bottom row: Use | Collate | Split | Drop | Details | Close. The first
# one's text (so its width) depends on what's selected; Split, Drop, Details, Close by width.
INVENTORY_ROW_CLASS, INVENTORY_BUTTON_CLASS = 0x174D64C, 0x174C20C
INVENTORY_BUTTONS = 6
INVENTORY_BUTTON_WIDTHS = {2: 49, 3: 42, 4: 63, 5: 49}
SPLIT_AT, DROP_AT, CLOSE_AT = 2, 3, 5
# The row above it, by width: Material Tank | Valuables | Maps | Status | Item Mix.
INVENTORY_TOP_WIDTHS = (105, 77, 42, 56, 70)
ITEM_MIX_AT = 4
TAURINE = 63                           # Taurine Drink: the only item auto mixing ever buys
AMOUNT_ITEM_AT = 0x340                 # the amount window's item ID
TAURINE_VENDOR_NPC = 8
# His greeting, then his menu: Buy (40001). Nothing else may ever be picked.
TAURINE_TALK = ((41015, 0), (42015, 40001))
MIX_GAME_READS = GAME_READS | {"inventory_slots", "find_npc", "open_inventory"}


def _is(gui, obj, cls):
    return bool(obj) and f"class {cls:#x})" in describe(gui, obj)


def _numbered(g, gui, cls, numbers):
    """(number, control) of the control of class `cls`, shown or not (numbers: a cache)."""
    n = numbers.get(cls)
    if n is not None:
        c = g.reads.find_control(n)
        if _is(gui, c, cls):
            return n, c
    for n, c in controls(g):
        if _is(gui, c, cls):
            numbers[cls] = n
            return n, c
    return None, None


def mix_control(g, gui, kind, numbers):
    """The control of one of MIX_WINDOWS, shown or not, or None (not made by the client yet)."""
    if kind == PC_MENU:
        n, bar = _numbered(g, gui, MIX_CLASSES[MENU_BAR], numbers)
        if bar is None:
            return None
        c = g.reads.find_control(n + 1)
        return c if _is(gui, c, PC_MENU_CLASS) else None
    if kind not in MIX_CLASSES:
        raise Forbidden(f"{kind!r} is not one of auto mixing's windows")
    return _numbered(g, gui, MIX_CLASSES[kind], numbers)[1]


class MixGame(ReadOnlyGame):
    """Auto mixing's Game: reading, and the one talk that opens the Taurine Drink vendor's Buy list."""

    def __getattr__(self, name):
        _check_name(name, MIX_GAME_READS, "Game (mixing)")
        return getattr(self._game, name)

    def talk_to_taurine_vendor(self):
        """Talk to the Taurine Drink vendor standing nearby and pick Buy. Returns when the talk
        ends (its window stays open)."""
        npc = self._game.find_npc(TAURINE_VENDOR_NPC)
        if not npc:
            raise Stop("the Taurine Drink vendor isn't here: stand next to him")
        entity = npc["entityID"] if isinstance(npc, dict) else npc
        talk = routines.Talk(who="Taurine Drink vendor", steps=TAURINE_TALK, end="end")
        routines.converse(self._game, entity, talk, again="run it again")


def mix_input(g, notify=None):
    """Auto mixing's mouse for the MixGame `g`, with the game brought to the front."""
    if not isinstance(g, MixGame):
        raise Forbidden("auto mixing's mouse needs auto mixing's Game")
    game = object.__getattribute__(g, "_game")
    inp = MixInput(g, game._input or I.Input(game.m, notify=notify))
    inp.bring_to_front()
    return inp


class MixInput:
    """The bundle's Input, for auto mixing: single left clicks on the mix and vendor windows only.

    inside: one of MIX_WINDOWS, or ("vendor" | "amount" | "split", the window)."""

    def __init__(self, g, inp, gui=None):
        self._g, self._inp, self._gui = g, inp, gui or I.Gui(g.m)
        self._numbers = {}

    def __getattr__(self, name):
        _check_name(name, INPUT_ALLOWED, "Input")
        return getattr(self._inp, name)

    def _shown(self, obj):
        return bool(obj) and self._g.reads.shown(obj) is True and "(hidden)" not in describe(self._gui, obj)

    def _root(self, inside):
        if not isinstance(inside, tuple):
            if inside not in MIX_WINDOWS:
                raise Forbidden(f"clicks into GUI window {inside} are not allowed")
            root = mix_control(self._g, self._gui, inside, self._numbers)
        else:
            kind, root = inside
            cls = MIX_WINDOW_CLASSES.get(kind)
            if cls is None or f"class {cls:#x}" not in describe(self._gui, root):
                raise Forbidden(f"clicks into {kind!r} windows are not allowed")
            if kind == "amount" and self._g.m.u32(root + AMOUNT_ITEM_AT) != TAURINE:
                raise Forbidden("the amount window doesn't show Taurine Drink: not clicking in it")
        if not self._shown(root):
            raise Forbidden(f"GUI window {inside} is not shown")
        return root

    def _check(self, control, inside):
        root = self._root(inside)
        if shown(self._g, INVENTORY_WINDOW) and _inside(self._g, control, INVENTORY_WINDOW):
            raise Forbidden("clicks on the inventory window are not allowed")
        if not _within(self._g, root, control):
            raise Forbidden(f"the control to click is not inside GUI window {inside}")

    def _over(self, control):
        h = self._gui.hovered()
        return bool(h) and (h == control or _within(self._g, control, h))

    def click_control(self, control, what, inside):
        self._check(control, inside)
        return self._inp.click_control(control, what=what)

    # ------------------------------------------------------------ the inventory: splitting a stack
    def _inventory(self):
        inv = self._g.reads.inventory_control()
        if not self._shown(inv):
            raise Forbidden("the inventory window is not open")
        return inv

    def _inventory_buttons(self, inv):
        """The bottom row's six buttons, or Forbidden if the row isn't exactly as expected."""
        rows = [k for k in self._g.reads.children(inv) or ()
                if f"class {INVENTORY_ROW_CLASS:#x}" in describe(self._gui, k)]
        for row in rows:
            buttons = sorted((b for b in self._g.reads.children(row) or ()
                              if f"class {INVENTORY_BUTTON_CLASS:#x}" in describe(self._gui, b)),
                             key=lambda b: self._gui.geometry(b)[0][0])
            widths = [self._gui.geometry(b)[0][2] for b in buttons]
            if len(buttons) == INVENTORY_BUTTONS and all(widths[i] == w for i, w in INVENTORY_BUTTON_WIDTHS.items()):
                if buttons[CLOSE_AT] != self._g.reads.inventory_close_button():
                    break
                return buttons
        raise Forbidden("the inventory's buttons aren't Use, Collate, Split, Drop, Details, Close as "
                        "expected: not clicking any of them")

    def press_item_mix(self):
        """The inventory's Item Mix button (it opens the mix window)."""
        inv = self._inventory()
        for row in self._g.reads.children(inv) or ():
            if f"class {INVENTORY_ROW_CLASS:#x}" not in describe(self._gui, row):
                continue
            buttons = sorted((b for b in self._g.reads.children(row) or ()
                              if f"class {INVENTORY_BUTTON_CLASS:#x}" in describe(self._gui, b)),
                             key=lambda b: self._gui.geometry(b)[0][0])
            if tuple(self._gui.geometry(b)[0][2] for b in buttons) == INVENTORY_TOP_WIDTHS:
                return self._inp.click_control(buttons[ITEM_MIX_AT], what="Item Mix")
        raise Forbidden("the inventory's buttons aren't Material Tank, Valuables, Maps, Status, Item Mix as "
                        "expected: not clicking any of them")

    def split_ready(self):
        """Whether the inventory's Split button can be used: something is selected."""
        split = self._inventory_buttons(self._inventory())[SPLIT_AT]
        return "(greyed out)" not in describe(self._gui, split)

    def select_stack(self, slot, item, other_selected=False):
        """One click on inventory slot `slot`, which must hold a stack of `item` (2 or more).
        Never while something is selected (Split can be used): that may be this very stack, and
        clicking the selected item uses it. Only once the Split window showed that the selected
        one is another stack (other_selected) may it be clicked then."""
        inv = self._inventory()
        if self.split_ready() and not other_selected:
            raise Forbidden("an item is selected already (clicking it again would use it): press Split first")
        held = self._g.reads.inventory().get(slot)
        if not held or held[0] != item or held[1] < 2:
            raise Forbidden(f"inventory slot {slot} holds {held}, not a stack of item {item}: not selecting it")
        cell = (self._g.reads.inventory_cells() or {}).get(slot)
        if not cell or not _within(self._g, inv, cell):
            raise Forbidden(f"inventory slot {slot} isn't shown in the inventory window")
        return self._inp.click_control(cell, what=f"slot {slot + 1}")

    def press_split(self):
        """The inventory's Split button (never its neighbour Drop)."""
        buttons = self._inventory_buttons(self._inventory())
        split = buttons[SPLIT_AT]
        if split == buttons[DROP_AT] or "(greyed out)" in describe(self._gui, split):
            raise Stop("the inventory's Split button is greyed out")
        return self._inp.click_control(split, what="Split")

    def close_inventory(self):
        """The inventory's Close button."""
        buttons = self._inventory_buttons(self._inventory())
        return self._inp.click_control(buttons[CLOSE_AT], what="close the inventory")

    def click_point(self, x, y, control, what, inside):
        """One left click at (x, y), on `control`: only once the game reports it under the pointer."""
        self._check(control, inside)
        (cx, cy, w, h), _ = self._gui.geometry(control)
        if not (cx <= x < cx + w and cy <= y < cy + h):
            raise Forbidden(f"({x}, {y}) is not on the control to click")
        return self._inp.click_at(x, y, lambda *_: self._over(control), what=what)

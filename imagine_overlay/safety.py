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
  TeleportGame  the teleport hotbar's Game: reading, plus two actions: open the inventory, and
                double-click (use) an inventory slot, and only a slot that holds an Ariadne's
                Thread (THREAD_ITEMS).
  TeleportInput the teleport hotbar's mouse and keyboard: single left clicks on a control inside
                the shown Choose Destination window (a row, its scroll bar, its Cancel | Warp
                buttons; a double click on a row), Yes in the warp question that follows, only when it names the place
                picked, a click at a point only on that window's scroll bar, and one key: the
                key (a digit, a letter or F1-F12) the player set for the Ariadne skill. No drags, no
                held buttons, nothing in the inventory window.

Anything else raises Forbidden before it reaches the game. tests/test_overlay.py checks these
wrappers, and that no code in the package names the bundle's drop or discard actions.
"""
import ctypes
import ctypes.wintypes as W
import logging
import re
import time

from .bundle import routines, input_ as I
from .repair.bot import Stop, describe, shown

# GUI windows (control numbers) clicks may land in.
REPAIR_WINDOW, REPAIR_CONFIRM = 56, 257
KIT_WINDOW, KIT_CONFIRM = 322, 453
CLICKABLE_WINDOWS = {REPAIR_WINDOW, REPAIR_CONFIRM, KIT_WINDOW, KIT_CONFIRM}
INVENTORY_WINDOW = 50              # the inventory's GUI control
# The only items that may ever be double-clicked (used): Repair Kit, Repair Tool, Repair Tool
# (Non-Trade), Repair Tool (Hyper), Repair Tool (Hyper, Non-Trade).
USABLE_ITEMS = {339, 337, 5592, 338, 5595}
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


# ------------------------------------------------------------------ teleporting (Ariadne's Thread)

WARP_CLASS = 0x170EDE4                 # the Thread's "Choose Destination" window
WARP_ROW_CLASS = 0x174FB54             # its rows
WARP_SCROLL_CLASS = 0x17098A4          # its scroll bar
WARP_BUTTON_CLASS = 0x174C20C          # its two buttons, Cancel | Warp
WARP_BUTTON_WIDTHS = (42, 28)
# After Warp, the game asks: "You are warping to [Shinjuku Babel] South-Side Terminal, using a(n)
# Ariadne's Thread. Is this okay?" with Yes | No. The window's kind is the game's generic
# question: its Yes is only ever pressed when the question names the place picked.
WARP_CONFIRM_CLASS = 0x174AD1C
CONFIRM_BUTTON_CLASS, CONFIRM_BUTTON_SIZE = 0x174FF9C, (124, 17)
CONFIRM_TEXT = re.compile(r"You are warping to \[([^\]]+)\] ([^,\x00]+?), using")


def _plain(text):
    """A name with the game's wide spaces as plain ones, and runs of spaces as one."""
    return " ".join(str(text).replace("\u3000", " ").split())


# Ariadne's Thread in every version that opens the destination list: the only items teleporting
# may ever use (not its voucher, 27758, nor the Demon Dungeon one, 43005).
THREAD_ITEMS = frozenset({263, 5555, 5588, 5716, 5717, 12047, 12768, 12769, 12793, 12972, 38101, 38105})
# The keys the Ariadne skill may sit on (the game lets players remap every key): a digit, a letter
# or F1-F12 by name (the bundle presses those), or any other key by its Windows key code, "vk:187"
# (pressed here, by its scan code) - but never Enter (it could answer a question window), Escape,
# Tab, or Shift, Ctrl, Alt and the Windows keys on their own. Only the one the player set is ever
# pressed.
SKILL_KEYS = tuple("1234567890") + tuple("abcdefghijklmnopqrstuvwxyz") + tuple(f"f{i}" for i in range(1, 13))
NEVER_VK = frozenset({0x08, 0x09, 0x0D, 0x10, 0x11, 0x12, 0x14, 0x1B, 0x5B, 0x5C, 0x5D,
                      0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5})   # backspace, tab, enter, modifiers, escape...


def skill_key_ok(key):
    """Whether `key` may be the Ariadne skill's key: a named one (SKILL_KEYS) or "vk:N" for a key
    that isn't one of the NEVER_VK."""
    if key in SKILL_KEYS:
        return True
    if isinstance(key, str) and key.startswith("vk:") and key[3:].isdigit():
        vk = int(key[3:])
        return 0 < vk < 0xFF and vk not in NEVER_VK and not 0x01 <= vk <= 0x06      # (mouse buttons)
    return False


class _KeyInput(ctypes.Structure):
    _fields_ = [("wVk", W.WORD), ("wScan", W.WORD), ("dwFlags", W.DWORD), ("time", W.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class _KeyEvent(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", _KeyInput), ("pad", ctypes.c_byte * 32)]
    _anonymous_ = ("u",)
    _fields_ = [("type", W.DWORD), ("u", _U)]


EXTENDED_VK = frozenset({0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x6F, 0x90})


def _press_vk(vk):
    """One press of the key with Windows key code `vk`, by its scan code (as the game reads keys)."""
    scan = ctypes.windll.user32.MapVirtualKeyW(vk, 0)        # MAPVK_VK_TO_VSC
    flags = 0x0008 | (0x0001 if vk in EXTENDED_VK else 0)   # KEYEVENTF_SCANCODE (| EXTENDEDKEY)
    for up in (0, 0x0002):                                  # down, then KEYEVENTF_KEYUP
        event = _KeyEvent(type=1)                           # INPUT_KEYBOARD
        event.ki = _KeyInput(0, scan, flags | up, 0, 0)
        ctypes.windll.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(_KeyEvent))
        time.sleep(0.05)
TELEPORT_GAME_READS = GAME_READS | {"inventory_slots", "open_inventory"}
MOST_NOTCHES = 40                      # wheel turns in one go (3 rows each in the game)
WHEEL_GAP = 0.03                       # seconds between turns (12 ms lost some)


class _MouseInput(ctypes.Structure):
    _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("mouseData", W.DWORD), ("dwFlags", W.DWORD),
                ("time", W.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _Input(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("mi", _MouseInput), ("pad", ctypes.c_byte * 32)]
    _anonymous_ = ("u",)
    _fields_ = [("type", W.DWORD), ("u", _U)]


def _wheel_turn(down):
    """One notch of the mouse wheel, where the pointer is (Windows' SendInput)."""
    event = _Input(type=0)                                       # INPUT_MOUSE
    event.mi = _MouseInput(0, 0, (-120 if down else 120) & 0xFFFFFFFF, 0x0800, 0, 0)   # MOUSEEVENTF_WHEEL
    ctypes.windll.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(_Input))


class TeleportGame(ReadOnlyGame):
    """The teleport hotbar's Game: reading, opening the inventory, and using an Ariadne's Thread."""

    def __getattr__(self, name):
        _check_name(name, TELEPORT_GAME_READS, "Game (teleporting)")
        return getattr(self._game, name)

    def _double_click_item(self, slot):
        """Use the item in `slot`, which must hold an Ariadne's Thread right now."""
        held = self._game.reads.inventory().get(slot)
        if not held or held[0] not in THREAD_ITEMS or held[1] <= 0:
            raise Forbidden(f"inventory slot {slot} holds {held}, not an Ariadne's Thread; not using it")
        return self._game._double_click_item(slot)


def teleport_input(g, notify=None):
    """The teleport hotbar's mouse and keyboard for the TeleportGame `g`, the game in front."""
    if not isinstance(g, TeleportGame):
        raise Forbidden("teleporting's input needs teleporting's Game")
    game = object.__getattribute__(g, "_game")
    # The bundle reports a click it can't make (the pointer never got onto the control) here.
    notify = notify or (lambda *a, **k: logging.getLogger("teleport").info(" ".join(map(str, a))))
    inp = TeleportInput(g, game._input or I.Input(game.m, notify=notify))
    inp.bring_to_front()
    return inp


class TeleportInput:
    """The bundle's Input, for the teleport hotbar: single left clicks inside the shown Choose
    Destination window (a row, its scroll bar, its Warp button), Yes in the warp question when it
    names the place picked, and pressing the one skill-bar
    key the player said the Ariadne skill is on. No drags, no held buttons, nothing in the
    inventory window."""

    def __init__(self, g, inp, gui=None):
        self._g, self._inp, self._gui = g, inp, gui or I.Gui(g.m)
        self._question_at = None          # (popup, part, offset) its text was last found through

    def __getattr__(self, name):
        _check_name(name, INPUT_ALLOWED, "Input")
        return getattr(self._inp, name)

    def _check(self, control, window):
        if not _is(self._gui, window, WARP_CLASS):
            raise Forbidden("clicks outside the Choose Destination window are not allowed")
        if self._g.reads.shown(window) is not True or "(hidden)" in describe(self._gui, window):
            raise Forbidden("the Choose Destination window is not shown")
        if shown(self._g, INVENTORY_WINDOW) and _inside(self._g, control, INVENTORY_WINDOW):
            raise Forbidden("clicks on the inventory window are not allowed")
        if not _within(self._g, window, control):
            raise Forbidden("the control to click is not inside the Choose Destination window")

    def click_control(self, control, what, window):
        self._check(control, window)
        return self._inp.click_control(control, what=what)

    def click_place(self, row, what, window):
        """One click on a row of the shown Choose Destination window: picks the place."""
        self._check(row, window)
        if not _is(self._gui, row, WARP_ROW_CLASS):
            raise Forbidden("clicks on a place are only allowed on a row of the destination list")
        return self._inp.click_control(row, what=what)

    def double_click_place(self, row, what, window):
        """A double click on a row of the shown Choose Destination window (the game's way to pick
        a place and press Warp in one; it still asks before warping)."""
        self._check(row, window)
        if not _is(self._gui, row, WARP_ROW_CLASS):
            raise Forbidden("double clicks are only allowed on a row of the destination list")
        return self._inp.click_burst(row, 2, what=what)

    def click_point(self, x, y, control, what, window):
        """One left click at (x, y) on the window's scroll bar (to page it)."""
        self._check(control, window)
        if not _is(self._gui, control, WARP_SCROLL_CLASS):
            raise Forbidden("clicks at a point are only allowed on the scroll bar")
        (cx, cy, w, h), _ = self._gui.geometry(control)
        if not (cx <= x < cx + w and cy <= y < cy + h):
            raise Forbidden(f"({x}, {y}) is not on the scroll bar")
        over = lambda *_: bool(self._gui.hovered()) and _within(self._g, control, self._gui.hovered())
        return self._inp.click_at(x, y, over, what=what)

    def warp_question(self, popup):
        """(group, place) the warp question in `popup` names, or None if it isn't one shown."""
        if not _is(self._gui, popup, WARP_CONFIRM_CLASS) or self._g.reads.shown(popup) is not True:
            return None
        m = self._g.m

        def text_at(part, at):
            try:
                p = int.from_bytes(m.read(part + at, 4), "little")
                if not 0x10000 < p < 0x7FFF0000:
                    return None
                return CONFIRM_TEXT.search(m.read(p, 0x300).decode("utf-16-le", "replace"))
            except Exception:
                return None

        if self._question_at and self._question_at[0] == popup:      # where it was last time
            found = text_at(*self._question_at[1:])
            if found:
                return found.group(1), found.group(2)
        for part in [popup] + list(self._g.reads.children(popup) or ()):
            try:
                data = m.read(part, 0x800)
            except Exception:
                continue
            for at in range(0, 0x800, 4):
                p = int.from_bytes(data[at:at + 4], "little")
                if not 0x10000 < p < 0x7FFF0000:
                    continue
                found = text_at(part, at)
                if found:
                    self._question_at = (popup, part, at)
                    return found.group(1), found.group(2)
        return None

    def confirm_warp(self, popup, place):
        """Press Yes in the warp question `popup`, and only if it names `place` (group, name)."""
        named = self.warp_question(popup)
        if named is None:
            raise Forbidden("that isn't the warp question: not answering it")
        if (_plain(named[0]), _plain(named[1])) != (_plain(place[0]), _plain(place[1])):
            raise Forbidden(f"the warp question names [{named[0]}] {named[1]}, not [{place[0]}] {place[1]}: "
                            "not pressing Yes")
        buttons, level = [], [popup]
        for _ in range(SEARCH_DEPTH):
            level = [k for o in level for k in (self._g.reads.children(o) or ())]
            buttons += [k for k in level if _is(self._gui, k, CONFIRM_BUTTON_CLASS)
                        and tuple(self._gui.geometry(k)[0][2:]) == CONFIRM_BUTTON_SIZE]
        buttons = sorted(set(buttons), key=lambda b: self._gui.geometry(b)[0][0])
        if len(buttons) != 2:
            raise Forbidden("the warp question's buttons aren't Yes | No as expected: not pressing either")
        return self._inp.click_control(buttons[0], what="Yes")

    def wheel(self, row, notches, window):
        """Turn the mouse wheel `notches` times (down if positive) over `row`, a row of the shown
        Choose Destination window: the pointer is put on the row first (unless the game already
        reports it over the list), and every turn waits for the game to report it there still,
        so a moved mouse stops the turns. Turns come WHEEL_GAP apart: faster, the game drops some."""
        self._check(row, window)
        if not _is(self._gui, row, WARP_ROW_CLASS):
            raise Forbidden("the wheel only turns over a row of the destination list")
        if not 0 < abs(notches) <= MOST_NOTCHES:
            raise Forbidden(f"{notches} wheel turns at once are not allowed")

        def over_list():
            # The pointer's spot must be on the list, and no other window on top of it there.
            # (Right after the pointer moves, some clients report nothing under it, or a
            # screen-wide layer, for a moment: that isn't another window.)
            (wx, wy, ww, wh), _ = self._gui.geometry(window)
            x, y = self._gui.cursor()
            if not (wx <= x < wx + ww and wy <= y < wy + wh):
                return False
            at = self._gui.window_at_cursor()
            return not at or at == window

        def where():
            """What the game says is at the pointer (for the log, when it isn't the list)."""
            try:
                at, hovered = self._gui.window_at_cursor(), self._gui.hovered()
                return (f"pointer at {self._gui.cursor()}, window there {describe(self._gui, at) if at else None}, "
                        f"hovered {describe(self._gui, hovered) if hovered else None}, "
                        f"list {describe(self._gui, window)}")
            except Exception as e:
                return f"can't tell: {e}"

        for attempt in range(2):                 # put the pointer there, once more if needed
            if over_list():
                break
            logging.getLogger("teleport").info("wheel: placing the pointer (%s)", where())
            self._inp.hover_control(row, what="the destination list")
            end = time.monotonic() + 0.6
            while not over_list() and time.monotonic() < end:
                time.sleep(0.02)
        for _ in range(abs(notches)):
            if not over_list():
                logging.getLogger("teleport").warning("wheel: not over the list: %s", where())
                raise Stop("the pointer isn't over the destination list: not scrolling")
            _wheel_turn(notches > 0)
            time.sleep(WHEEL_GAP)

    def press_skill(self, key):
        """Press `key` once: the skill-bar key the player put the Ariadne skill on."""
        if not skill_key_ok(key):
            raise Forbidden(f"{key!r} is not a skill-bar key; not pressing it")
        done = self._inp.press_key(key) if key in SKILL_KEYS else _press_vk(int(key[3:]))
        if key == "f10":                 # Windows' menu key: it leaves the game in menu mode, which
            from .winutil import leave_menu_mode       # would swallow the next click
            for _ in range(10):
                time.sleep(0.03)
                if leave_menu_mode():
                    logging.getLogger("teleport").info("F10 put the game in Windows' menu mode: ended it")
                    break
        return done

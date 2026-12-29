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
                Drink. No drags, no held buttons, no keys. In the inventory window only these
                clicks: select a stack of the recipe's item and its Split button, only while
                its buttons are exactly Use | Collate | Split | Drop | Details | Close (Drop is
                right next to Split: never clicked), and its Item Mix button,
                only while the row above is exactly Material Tank | Valuables | Maps | Status |
                Item Mix. A stack is never clicked
                while Split can be used (something is selected): clicking the selected item
                again uses it.
  TeleportGame  the teleporter's Game: reading, plus two actions: open the inventory, and
                double-click (use) an inventory slot, and only a slot that holds an Ariadne's
                Thread (THREAD_ITEMS).
  TeleportInput the teleporter's mouse and keyboard: single left clicks on a control inside
                the shown Choose Destination window (a row, its scroll bar, its Cancel | Warp
                buttons; a double click on a row), Yes in the warp question that follows, only when it names the place
                picked, a click at a point only on that window's scroll bar, and one key: the
                key (a digit, a letter or F1-F12) the player set for the Ariadne skill. No drags, no
                held buttons, nothing in the inventory window.
  EquipGame     quick equip's Game: reading, opening the inventory, and double-clicking (equipping)
                a bag slot, only one that holds an item of the set being equipped.
  EquipInput    quick equip's mouse: one click on a box's row in the Item Depository List, and
                swap_in: pressed on a depository box's cell and let go on a bag cell (the box's
                piece into the bag, the bag's into the box). The press is never inside the
                inventory window (the game must say the pointer is over the box's cell, and not
                over the inventory, before it), and the button is let go over the bag cell, or
                back over the box cell. No clicks in the inventory window, no keys.
  FixerGame     the UI Fixer's Game: reading, and getting ready for input (begin_command).
  FixerInput    the UI Fixer's mouse and keys: a box opened and closed as quick equip does, its
                window's Settings button, and in the Settings window its name box, its three
                color sliders (a click on each), Save and Close (never Reset, never Take Out).
                Keys only while the game says the name box has the text cursor: Ctrl+A,
                the name's letters, Shift, End, Backspace. No item is ever touched.
  TankGame      Store in tank's Game: reading, opening the inventory, and double-clicking (storing)
                a bag slot, only one that holds an item the Material Tank takes (tank_items.py),
                never a repair kit or an Ariadne's Thread. No Input: no other click, drag or key.

Anything else raises Forbidden before it reaches the game. tests/test_overlay.py checks these
wrappers, and that no code in the package names the bundle's drop or discard actions.

On top of that, for every tool (tests/test_safety_gaps.py):
  - No bag item is double-clicked while a vendor's or a bazaar stall's window, the Bazaar Post or
    the trade window is open (handover_window), nor, except Repair All's kits, while the
    character talks to an NPC. Auto Mixing clicks only in a vendor's Buy list (its buttons
    exactly Buy | Preview | Send Present | View Inventory | Details | Close) and in an amount
    window opened from it with exactly Confirm | Close, pressing Confirm by its caption.
  - After waiting for the player's mouse (hands_off): a cancel stops (no click), the pointer is
    put back onto the control and checked there right before the click, and after three waits
    in a row nothing is clicked.
  - A drag lets go only over the box's window or the inventory, whichever is still shown
    (moved back onto the box cell if it's over neither); at the app's exit a drag still held
    lets go where it pressed (let_go_at_exit).
  - Keys and this module's own clicks and presses only while the game's window is in front.

The item-loss guard (LossWatch, trip): should the game ever ask whether to discard an item, on
any client, everything above stops at once and stays stopped until the question is gone and the
player has pressed OK. Every action passes it: the Games' actions, every click and key of the
bundle's Input (_Gated), and the keys, wheel turns and button presses sent here. Letting go of a
button or a key is never stopped (nothing may stay held).
"""
import atexit
import ctypes
import ctypes.wintypes as W
import logging
import re
import threading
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


# ---------------------------------------------------------------- The item-loss guard
# The game asks before it throws an item away (the inventory's Drop, or an item let go outside a
# window): its question popup, saying the item "has been selected for disposal. Are you sure you
# want to discard this?", with Yes | No. This program never causes one (it never presses Drop and
# never lets go of an item outside a window), but should one ever be open, on any client,
# everything it does in the games stops at once (trip): no click, key press or wheel turn of its
# own reaches a game until the question is gone and the player has pressed OK (release). It never
# answers the question itself.
#
# Every action passes the guard: each of the bundle's Input's (_Gated: a look for the question
# first, well under a millisecond from the question popups found before), the Games' actions
# (ReadOnlyGame._pass), and the keys, wheel turns and button presses sent from here (_guard).
# Letting go of a mouse button or a key is never stopped: nothing may stay held. The app also
# looks about four times a second on every client (item_guard.py), in a thread of its own - but
# only while one of its runs is going or within LOSS_AFTER seconds of its last action: a question
# the player brings up by hand, with the app idle, is the player's own (acted_lately).
QUESTION_CLASS = 0x174AD1C             # the game's question popup (the warp question's too)
QUESTION_PART_CLASS = 0x174FF9C        # its text, and its Yes | No: each a text box
QUESTION_TEXT_AT = 0x138               # a text box's text (-> +0x1C: u32 length, then UTF-16)
LOSS_TEXT = re.compile(r"for disposal|discard", re.I)
LOSS_TITLE = "Discard confirmation window detected"
LOSS_MESSAGE = f"{LOSS_TITLE}. To protect your items, every function has been stopped."
# its switch on the Settings tab (item_guard.py; only this module may name the question)
GUARD_WHEN = "When the game displays an item-discard prompt while a CLEAR-B automation is running."
GUARD_TICK = "Discard Guard: warning window and alarm"
GUARD_TOUR_TITLE = "Discard Guard: warning window and alarm"
GUARD_TOUR = ("You can disable the warning window and alarm shown when the game asks to discard an item during a "
              "CLEAR-B automation. Automations will still stop either way. This safeguard helps prevent "
              "accidental item loss; disable it only if you understand the risk.")
LOSS_STOPPED = ("All automations have stopped because an item-discard prompt is open in the game. Resolve the "
                "prompt first, then select OK.")
LOSS_STILL_OPEN = "The item-discard prompt is still open in the game. Resolve it there, then select OK."
# (the Settings tab's note under the switch, item_guard's red window, and problems.py's line)
GUARD_OFF_NOTE = ("Off: no red warning window or alarm. Automations still stop immediately, and the mouse pointer "
                  "still moves away from the discard prompt. The relevant feature explains why it stopped.")
LOSS_SEEN = ("The game displayed an item-discard confirmation. To protect your items, CLEAR-B stopped all "
             "automations and did not respond to the prompt.")
LOSS_STOPPED_SHORT = "All automations have stopped because the game displayed an item-discard prompt."
QUESTION_RESCAN = 5.0                  # seconds between looks through all controls for new popups
QUESTION_SPARE = 32                    # control numbers looked at past the client's count of them
LOSS_AFTER = 5.0                       # seconds after the app's last action a question counts as its doing
_LOSS = {"tripped": threading.Event(), "where": None, "text": None, "listeners": [], "acted": None}
_LOSS_LOCK = threading.Lock()


class ItemsAtRisk(Forbidden):
    """A discard question is (or was) open in a game: nothing is done until the player says OK."""

    def __init__(self, message=LOSS_MESSAGE):
        super().__init__(message)


def items_at_risk():
    """Whether the guard has stopped everything (until release)."""
    return _LOSS["tripped"].is_set()


def loss_seen():
    """(where, text) of the discard question that stopped everything, or None."""
    return (_LOSS["where"], _LOSS["text"]) if items_at_risk() else None


def on_trip(listener):
    """listener(pid, where, text) is called (in the thread that saw the question) when it trips."""
    _LOSS["listeners"].append(listener)


def trip(text, where="", pid=None):
    """A discard question is open (`where`: which character's game): everything stops."""
    with _LOSS_LOCK:
        if _LOSS["tripped"].is_set():
            return
        _LOSS.update(where=where, text=text)
        _LOSS["tripped"].set()
    log = logging.getLogger("safety")
    log.critical("%s (%s: %r)", LOSS_MESSAGE, where or "a game", text)
    for listener in list(_LOSS["listeners"]):
        try:
            listener(pid, where, text)
        except Exception:
            log.exception("the item-loss guard's listener failed")


def name_trip(where):
    """Which character's game the question that stopped everything is in (a run's own look
    knows only its process: the app names it)."""
    with _LOSS_LOCK:
        if _LOSS["tripped"].is_set() and not _LOSS["where"]:
            _LOSS["where"] = where


def release():
    """No discard question is open any more (the app checks first): the player pressed OK in the
    red window, or, with that window turned off, the question went."""
    with _LOSS_LOCK:
        was = _LOSS["tripped"].is_set()
        _LOSS["tripped"].clear()
        _LOSS.update(where=None, text=None)
    if was:
        logging.getLogger("safety").warning("the item-loss guard was released: actions are allowed again")


def _guard():
    """Before anything this program does in a game: ItemsAtRisk while the guard is tripped (else
    the time is noted: acted_lately)."""
    if _LOSS["tripped"].is_set():
        raise ItemsAtRisk()
    _LOSS["acted"] = time.monotonic()


def acted_lately(within=LOSS_AFTER):
    """Whether this program acted in a game (a click, key press, wheel turn...) in the last
    `within` seconds."""
    at = _LOSS["acted"]
    return at is not None and time.monotonic() - at < within


class LossWatch:
    """Looks for an open discard question in one client, reading only. question() is quick: it
    looks only at the question popups found before; it looks through all of the client's
    controls again (about 20 ms) every QUESTION_RESCAN seconds, and at once when their count
    changes (a new popup)."""

    def __init__(self, m, reads, gui=None, pid=None, where=""):
        self.m, self.reads, self.gui = m, reads, gui
        self.pid, self.where = pid, where
        self.popups, self.count, self.at = [], None, 0.0

    def _look_all(self):
        count = int(self.reads.control_count())
        found = []
        for n in range(count + QUESTION_SPARE):
            c = self.reads.find_control(n)
            if c and self.m.u32(c) == QUESTION_CLASS:
                found.append(c)
        self.popups, self.count, self.at = found, count, time.monotonic()

    def _open(self, popup):
        if self.m.u32(popup) != QUESTION_CLASS or self.reads.shown(popup) is not True:
            return False
        try:
            if self.gui is None:
                self.gui = I.Gui(self.m)
            return "(hidden)" not in str(describe(self.gui, popup))
        except Exception:
            return True                        # (can't tell: open, to be safe)

    def _texts(self, popup):
        out, level = [], [popup]
        for _ in range(3):
            level = [k for o in level for k in (self.reads.children(o) or ())]
            for k in level:
                if self.m.u32(k) != QUESTION_PART_CLASS:
                    continue
                try:
                    text = self.m.ptr(self.m.ptr(k + QUESTION_TEXT_AT) + 0x1C)
                    size = self.m.u32(text)
                    if 0 < size <= 512:
                        out.append(self.m.read(text + 4, 2 * size).decode("utf-16-le", "replace"))
                except Exception:
                    continue
        return out

    def question(self):
        """The text of the discard question open in this client, or None."""
        try:
            if self.count is None or time.monotonic() - self.at >= QUESTION_RESCAN \
                    or int(self.reads.control_count()) != self.count:
                self._look_all()
            for popup in self.popups:
                if self._open(popup):
                    text = " ".join(self._texts(popup))
                    if LOSS_TEXT.search(text):
                        return text
        except Exception as e:
            logging.getLogger("safety").debug("the item-loss guard couldn't look: %s", e)
        return None

    def check(self):
        """Before an action: ItemsAtRisk if the guard is tripped, or trips it (and raises) if the
        discard question is open in this client now."""
        _guard()
        text = self.question()
        if text:
            trip(text, self.where, self.pid)
            raise ItemsAtRisk()


# Windows in which a double-click on a bag item could hand it over (sell it, trade it, list it): a
# vendor's window (an NPC's counter and a player's bazaar stall share its class), the Bazaar Post,
# and the trade window. No bag item is ever double-clicked while one of them is shown.
TRADE_WINDOW = 283                     # the player trade window's control
BAZAAR_POST_CLASS = 0x171EEB4          # the Bazaar Post window (bazaar.POST_CLASS)
HANDOVER_CLASSES = {0x172498C: "A vendor's or a bazaar stall's window",   # (VENDOR_CLASS)
                    BAZAAR_POST_CLASS: "The Bazaar Post"}
HANDOVER_TEXT = "is open in the game: close it first. No item was double-clicked."


def handover_window(game, skip_window=None):
    """What open game window could take a double-clicked bag item (HANDOVER_CLASSES, the trade
    window), as a few words, or None. Reading only; `skip_window`: a window number that doesn't
    count (the repair NPC's window, for Repair All's kits)."""
    reads, m = game.reads, game.m
    skipped = reads.control(skip_window) if skip_window is not None else None
    skip = {skipped} if skipped else set()
    gui = None

    def really_shown(c):
        nonlocal gui
        if reads.shown(c) is not True:
            return False
        try:
            gui = gui or I.Gui(m)
            return "(hidden)" not in str(describe(gui, c))
        except Exception:
            return True                    # (can't tell: shown, to be safe)

    trade = reads.control(TRADE_WINDOW)
    if trade and trade not in skip and really_shown(trade):
        return "The trade window"
    for n in range(int(reads.control_count()) + QUESTION_SPARE):
        c = reads.find_control(n)
        if not c or c in skip:
            continue
        what = HANDOVER_CLASSES.get(m.u32(c))
        if what and really_shown(c):
            return what
    return None


def _no_handover(game, talking_too=True, skip_window=None):
    """Forbidden while a window that could take a bag item is open (handover_window), and, with
    `talking_too`, while the character talks to an NPC (its menus may lead to a sale)."""
    what = handover_window(game, skip_window)
    if what:
        raise Forbidden(f"{what} {HANDOVER_TEXT}")
    if talking_too and game.in_conversation():
        raise Forbidden(f"A conversation with an NPC {HANDOVER_TEXT}")


def _watch_for(game, gui=None):
    """A LossWatch on `game`'s client (one that looks at nothing if it can't be read)."""
    try:
        m, reads = game.m, game.reads
    except Exception:
        m = reads = None
    # (its client's process: the app tells from it which character it was, and moves the pointer
    # off that game window)
    return LossWatch(m, reads, gui, pid=getattr(m, "pid", None))


class _Gated:
    """The bundle's Input behind the item-loss guard: each of its actions looks for the discard
    question first (LossWatch.check). Only in_front, a read, goes straight through."""

    READS = frozenset({"in_front"})

    def __init__(self, inp, watch):
        object.__setattr__(self, "_inp", inp)
        object.__setattr__(self, "_watch", watch)

    def __getattr__(self, name):
        attr = getattr(self._inp, name)
        if name in self.READS or not callable(attr):
            return attr
        watch = self._watch

        def gated(*a, **k):
            watch.check()
            return attr(*a, **k)
        return gated

    def __setattr__(self, name, value):
        setattr(self._inp, name, value)


def _gate(g, inp, gui=None):
    """The bundle's Input `inp` for Game `g`'s client, behind the item-loss guard."""
    if isinstance(inp, _Gated):
        return inp
    return _Gated(inp, _watch_for(g, gui))


class ReadOnlyGame:
    """The bundle's Game, for reading only."""

    def __init__(self, game):
        object.__setattr__(self, "_game", game)

    def __getattr__(self, name):
        _check_name(name, GAME_READS, "Game (read-only)")
        return self._pass(name)

    def __setattr__(self, name, value):
        raise Forbidden("Read-only game data cannot be modified")

    def _pass(self, name):
        """The Game's `name` (already allowed): a read as it is; an action behind the item-loss
        guard (refused while it is tripped, and a look for the discard question before each)."""
        attr = getattr(self._game, name)
        if name in GAME_READS:
            return attr
        _guard()
        if not callable(attr):
            return attr

        def act(*a, **k):
            self._watch().check()
            return attr(*a, **k)
        return act

    def _watch(self):
        """This Game's LossWatch (made when first needed)."""
        watch = self.__dict__.get("_loss_watch")
        if watch is None:
            watch = _watch_for(self._game)
            object.__setattr__(self, "_loss_watch", watch)
        return watch

    def __enter__(self):
        self._game.__enter__()
        return self

    def __exit__(self, *exc):
        return self._game.__exit__(*exc)


class SafeGame(ReadOnlyGame):
    """Repair All's Game: reading, opening the inventory, and using a repair kit."""

    def __getattr__(self, name):
        _check_name(name, GAME_READS | GAME_ACTIONS, "Game")
        return self._pass(name)

    def _double_click_item(self, slot):
        """Use the item in `slot`, which must hold a repair kit right now."""
        self._watch().check()            # (the item-loss guard)
        held = self._game.reads.inventory().get(slot)
        if not held or held[0] not in USABLE_ITEMS or held[1] <= 0:
            raise Forbidden(f"inventory slot {slot} holds {held}, not a repair kit; not using it")
        _no_handover(self._game, talking_too=False, skip_window=REPAIR_WINDOW)   # (the repair NPC's own)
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
        self._g, self._inp = g, _gate(g, inp)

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
        return self._pass(name)

    def talk_to_taurine_vendor(self):
        """Talk to the Taurine Drink vendor standing nearby and pick Buy. Returns when the talk
        ends (its window stays open)."""
        self._watch().check()            # (the item-loss guard)
        npc = self._game.find_npc(TAURINE_VENDOR_NPC)
        if not npc:
            raise Stop("The Taurine Drink vendor is out of range. Stand next to the vendor.")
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
        self._inp = _gate(g, inp, self._gui)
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
            # (as Restock's: only a vendor's Buy list, and an amount window opened from one that
            # is still open, with exactly Confirm | Close: the game uses that window elsewhere too)
            if kind == "vendor":
                if not is_buy_list(self._g, self._gui, root):
                    raise Forbidden("that vendor window isn't a Buy list (its buttons aren't Buy, Preview, Send "
                                    "Present, View Inventory, Details, Close): not clicking in it")
                self._buy_list = root
            elif kind == "amount":
                if captions_in(self._g, self._gui, root) != RESTOCK_BUTTONS:
                    raise Forbidden("the amount window's buttons aren't exactly Confirm and Close: not clicking in it")
                if not is_buy_list(self._g, self._gui, self.__dict__.get("_buy_list")):
                    raise Forbidden("the amount window wasn't opened from a vendor's Buy list that is still open: "
                                    "not clicking in it")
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

    def press_confirm(self, amount, what):
        """The amount window's Confirm: the button captioned exactly that, its leftmost (_root has
        checked the window: Taurine Drink, Confirm | Close, from a Buy list still open)."""
        self._root(("amount", amount))
        found = sorted(buttons_in(self._g, self._gui, amount), key=lambda b: self._gui.geometry(b)[0][0])
        if not found or button_caption(self._g, found[0]) != RESTOCK_BUTTONS[0]:
            raise Forbidden("the amount window has no Confirm button on its left: not clicking")
        return self.click_control(found[0], what=what, inside=("amount", amount))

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
        raise Forbidden("The inventory buttons do not match the expected Use, Collate, Split, Drop, Details, and "
                        "Close controls. No buttons were clicked.")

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
        raise Forbidden("The inventory buttons do not match the expected Material Tank, Valuables, Maps, Status, "
                        "and Item Mix controls. No buttons were clicked.")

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
            raise Forbidden("An item is already selected. Clicking it again would use it; select Split first.")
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
# The skill hotbar (two rows of 12 slots) has 10 pages, turned with its ▲ and ▼ (19x19, at its
# right). The page shown is the number widget between them: "01".."10", UTF-16 at +0x164, its
# length at +0x174. Teleporting may turn the page to the one the Ariadne skill is on, with only
# those two buttons.
HOTBAR_CLASS = 0x1712EC4
HOTBAR_NUMBER_CLASS = 0x174DBA4
HOTBAR_ARROW_CLASS, HOTBAR_ARROW_SIZE = 0x174F7AC, (19, 19)
HOTBAR_TEXT_AT, HOTBAR_LENGTH_AT = 0x164, 0x174
HOTBAR_PAGES = 10


def _on_screen(g, gui, obj):
    return bool(obj) and g.reads.shown(obj) is True and "(hidden)" not in describe(gui, obj)


def hotbar_page(g, number):
    """The page (1-10) the hotbar's number widget `number` shows, or None if it can't be read."""
    try:
        length = g.m.u32(number + HOTBAR_LENGTH_AT)
        if not 0 < length <= 2:
            return None
        text = g.m.read(number + HOTBAR_TEXT_AT, 2 * length).decode("utf-16-le")
    except Exception:
        return None
    return int(text) if text.isdigit() and 1 <= int(text) <= HOTBAR_PAGES else None


def hotbar_parts(g, gui, bar):
    """(page, ▲, ▼) of `bar` when it is the shown skill hotbar, with one readable page number and
    its two arrows; else None."""
    if not _is(gui, bar, HOTBAR_CLASS) or not _on_screen(g, gui, bar):
        return None
    kids = [k for k in g.reads.children(bar) or () if _on_screen(g, gui, k)]
    numbers = [k for k in kids if _is(gui, k, HOTBAR_NUMBER_CLASS)]
    arrows = [k for k in kids if _is(gui, k, HOTBAR_ARROW_CLASS)
              and tuple(gui.geometry(k)[0][2:]) == HOTBAR_ARROW_SIZE]
    if len(numbers) != 1 or len(arrows) != 2:
        return None
    page = hotbar_page(g, numbers[0])
    if page is None:
        return None
    up, down = sorted(arrows, key=lambda a: gui.geometry(a)[0][1])
    return page, up, down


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


NOT_IN_FRONT = "The game window isn't in front (or is minimized), so nothing was clicked or typed."


def game_in_front(g):
    """Whether Game `g`'s window is the one in front (keys and the app's own clicks go there only)."""
    from .winutil import game_window, in_front
    pid = getattr(getattr(g, "m", None), "pid", None)
    return pid is not None and in_front(game_window(pid))


def _press_vk(vk):
    """One press of the key with Windows key code `vk`, by its scan code (as the game reads keys)."""
    _guard()
    scan = ctypes.windll.user32.MapVirtualKeyW(vk, 0)        # MAPVK_VK_TO_VSC
    flags = 0x0008 | (0x0001 if vk in EXTENDED_VK else 0)   # KEYEVENTF_SCANCODE (| EXTENDEDKEY)
    for up in (0, 0x0002):                                  # down, then KEYEVENTF_KEYUP
        event = _KeyEvent(type=1)                           # INPUT_KEYBOARD
        event.ki = _KeyInput(0, scan, flags | up, 0, 0)
        ctypes.windll.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(_KeyEvent))
        time.sleep(0.05)
TELEPORT_GAME_READS = GAME_READS | {"inventory_slots", "open_inventory"}
MOST_NOTCHES = 40                      # wheel turns in one go (3 rows each in the game)
MOST_ARROW_CLICKS = 8                  # quick clicks in one go on an arrow of the list's scroll bar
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
    _guard()
    event = _Input(type=0)                                       # INPUT_MOUSE
    event.mi = _MouseInput(0, 0, (-120 if down else 120) & 0xFFFFFFFF, 0x0800, 0, 0)   # MOUSEEVENTF_WHEEL
    ctypes.windll.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(_Input))


class TeleportGame(ReadOnlyGame):
    """The Teleporter's Game: reading, opening the inventory, and using an Ariadne's Thread."""

    def __getattr__(self, name):
        _check_name(name, TELEPORT_GAME_READS, "Game (teleporting)")
        return self._pass(name)

    def _double_click_item(self, slot):
        """Use the item in `slot`, which must hold an Ariadne's Thread right now."""
        self._watch().check()            # (the item-loss guard)
        held = self._game.reads.inventory().get(slot)
        if not held or held[0] not in THREAD_ITEMS or held[1] <= 0:
            raise Forbidden(f"inventory slot {slot} holds {held}, not an Ariadne's Thread; not using it")
        _no_handover(self._game)
        return self._game._double_click_item(slot)


def teleport_input(g, notify=None):
    """The Teleporter's mouse and keyboard for the TeleportGame `g`, the game in front."""
    if not isinstance(g, TeleportGame):
        raise Forbidden("teleporting's input needs teleporting's Game")
    game = object.__getattribute__(g, "_game")
    # The bundle reports a click it can't make (the pointer never got onto the control) here.
    notify = notify or (lambda *a, **k: logging.getLogger("teleport").info(" ".join(map(str, a))))
    inp = TeleportInput(g, game._input or I.Input(game.m, notify=notify))
    inp.bring_to_front()
    return inp


class TeleportInput:
    """The bundle's Input, for the Teleporter: single left clicks inside the shown Choose
    Destination window (a row, its scroll bar, its Warp button; a double click on a row, a few
    quick ones on its scroll bar's two arrows), Yes in the warp question when it
    names the place picked, the skill hotbar's ▲ and ▼ (to its Ariadne page), and pressing the
    one skill-bar key the player said the Ariadne skill is on. No drags, no held buttons, nothing
    in the inventory window."""

    def __init__(self, g, inp, gui=None):
        self._g, self._inp, self._gui = g, inp, gui or I.Gui(g.m)
        self._inp = _gate(g, inp, self._gui)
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

    def click_scroll_arrow(self, arrow, times, what, window):
        """A few quick clicks on the ▲ or ▼ of the shown Choose Destination window's scroll bar (a
        row each)."""
        self._check(arrow, window)
        level, bars = [window], []
        for _ in range(2):
            level = [k for o in level for k in (self._g.reads.children(o) or ())]
            bars += [k for k in level if _is(self._gui, k, WARP_SCROLL_CLASS)]
        if len(bars) != 1:
            raise Forbidden("the destination list's scroll bar was not found: not clicking")
        at = lambda o: self._gui.geometry(o)[0]
        parts = sorted(self._g.reads.children(bars[0]) or (), key=lambda o: at(o)[1])
        if len(parts) != 3 or arrow not in (parts[0], parts[-1]) or at(arrow)[3] >= at(parts[1])[3]:
            raise Forbidden("quick clicks are only allowed on the two arrows of the list's scroll bar")
        if not 0 < times <= MOST_ARROW_CLICKS:
            raise Forbidden(f"{times} quick clicks at once are not allowed")
        return self._inp.click_burst(arrow, times, what=what)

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
            raise Forbidden("This is not the expected warp confirmation. The prompt was not answered.")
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
            raise Forbidden(("The warp confirmation buttons do not match the expected Yes and No controls. No "
                             "button was pressed."))
        return self._inp.click_control(buttons[0], what="Yes")

    def wheel(self, row, notches, window):
        """Turn the mouse wheel `notches` times (down if positive) over `row`, a row of the shown
        Choose Destination window: the pointer is put on the row first, and every turn waits for the
        game to report it there still, so a moved mouse stops the turns. (Put there even when it is over
        the list already: a click in our teleport window, which lay over the list, leaves it there without
        the game having seen it come, and the game then ignores the wheel; 2026-12-28.) Turns come
        WHEEL_GAP apart: faster, the game drops some."""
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

        def noticed():
            """Whether the game says the pointer is on something in the list."""
            hovered = self._gui.hovered()
            return bool(hovered) and _within(self._g, window, hovered)

        for attempt in range(2):                 # put the pointer there, once more if needed
            logging.getLogger("teleport").info("wheel: placing the pointer (%s)", where())
            self._inp.hover_control(row, what="the destination list")
            end = time.monotonic() + 0.6
            while not over_list() and time.monotonic() < end:
                time.sleep(0.02)
            if over_list():
                break
        end = time.monotonic() + 0.3             # (some clients never say so: turned all the same)
        while not noticed() and time.monotonic() < end:
            time.sleep(0.02)
        for _ in range(abs(notches)):
            if not over_list():
                logging.getLogger("teleport").warning("wheel: not over the list: %s", where())
                raise Stop("the pointer isn't over the destination list: not scrolling")
            _wheel_turn(notches > 0)
            time.sleep(WHEEL_GAP)

    def click_hotbar_arrow(self, arrow, bar, what):
        """One click on the skill hotbar's ▲ or ▼ (`bar` the shown hotbar): turns its page."""
        parts = hotbar_parts(self._g, self._gui, bar)
        if parts is None:
            raise Forbidden("that isn't the skill hotbar with its page number and two arrows: not clicking")
        if arrow not in parts[1:]:
            raise Forbidden("clicks on the skill hotbar are only allowed on its ▲ and ▼")
        inventory = shown(self._g, INVENTORY_WINDOW)
        if inventory and _overlap(self._gui.geometry(inventory)[0], self._gui.geometry(arrow)[0]):
            raise Forbidden("the inventory window is over the hotbar's arrows: not clicking")
        return self._inp.click_control(arrow, what=what)

    def press_skill(self, key):
        """Press `key` once: the skill-bar key the player put the Ariadne skill on."""
        if not skill_key_ok(key):
            raise Forbidden(f"{key!r} is not a skill-bar key; not pressing it")
        if not game_in_front(self.__dict__.get("_g")):
            raise Stop(NOT_IN_FRONT)
        done = self._inp.press_key(key) if key in SKILL_KEYS else _press_vk(int(key[3:]))
        if key == "f10":                 # Windows' menu key: it leaves the game in menu mode, which
            from .winutil import leave_menu_mode       # would swallow the next click
            for _ in range(10):
                time.sleep(0.03)
                if leave_menu_mode():
                    logging.getLogger("teleport").info(("F10 opened the game’s Windows menu mode. The automation "
                                                        "was stopped."))
                    break
        return done


# ---------------------------------------------------------------- quick equip

# The depository's windows, by class (their control numbers differ between clients). A box's
# window is of the inventory window's class, titled with the box's name; its 50 cells, left to
# right and top to bottom, are its slots.
BOX_WINDOW_CLASS, BOX_LIST_CLASS, BOX_CELL_CLASS = 0x171A424, 0x173D34C, 0x174B1C4
BOX_ROW_CLASS = 0x174F7AC           # a box's row in the Item Depository List
DEPOSITORY_BOXES = 10               # its rows: the depository's boxes
BOX_BUTTON_CLASS = 0x174C20C        # its buttons along the bottom: Open (Close while the picked
                                    # row's box is open), Rent (Extend: both cost), Search, Close All
LIST_BUTTONS = ("Open", "Close", "Close All")   # the only ones ever clicked (by their exact caption)
OPEN_WAIT = 1.0                     # seconds for the list's left button to say Open (not greyed out)
LIST_BUTTON_WAIT = 1.5              # seconds for the list's Close button to show (2026-12-06: not there yet
                                    # right after the list and its boxes were placed)
BOX_OPEN_WAIT = 5.0                 # seconds for a box's window to open after Open (the game lagging)
BOX_CELLS, CELL_SIZE_AT_100 = 50, 37
CELL_SLOT_AT = 0x150                 # a box cell's own slot number (u32)
# A depository window's title bar (a box's, the list's: 39 high at 100 %, its icon on the left, a
# control of the cells' class, the small buttons on the right): taken by its middle, where the
# game reports the title's own parts under the pointer.
TITLE_BAR_AT_100, TITLE_CLEAR_LEFT, SMALL_BUTTON_AT_100 = 39, 50, 12
TITLE_PARTS = (0x1705014, 0x16EC0E0)     # its label, and the bar's own pieces
SPOT_STEP = 12                           # pixels between the places looked at for a moved window
TITLE_TRIES = 6                          # places on a title bar the pointer goes to before giving up


class NoRoom(Stop):
    """The depository's windows can't all be placed side by side in the game window."""


def _inside_rect(rect, px, py):
    x, y, w, h = rect
    return x <= px < x + w and y <= py < y + h


def _overlap(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _free_spot(rect, blocks, cw, ch):
    """The (x, y) nearest `rect`'s own where a window its size, inside the game's `cw` x `ch`, overlaps
    none of `blocks` (rects); None if there's none."""
    x0, y0, w, h = rect
    best = None
    for x in range(0, max(1, cw - w + 1), SPOT_STEP):
        for y in range(0, max(1, ch - h + 1), SPOT_STEP):
            if not any(_overlap((x, y, w, h), b) for b in blocks):
                d = (x - x0) ** 2 + (y - y0) ** 2
                if best is None or d < best[0]:
                    best = (d, x, y)
    return (best[1], best[2]) if best else None


SCAN_FOR = 5.0                      # seconds the depository windows' look-through is kept
PACE = {"factor": 0.35}             # quick equip's fixed pauses scaled by this (lower: faster).
                                    # tools/gear_swap_test.py threshold (2026-12-02): clean down to
                                    # 0.25, stumbling from 0.18, failing at 0.135; 0.35 leaves room


def _pause(seconds):
    time.sleep(seconds * PACE["factor"])


HOVER_WAIT = 1.0                    # seconds for the game to show the pointer over a control
BUTTON_GAP = 0.15                   # between pressing and moving, and moving and letting go


def let_go_at_exit():
    """At the app's exit: a drag of this program's still held (its run cut off) lets go where it
    pressed (its box cell), and the pointer is free again. Nothing when no button is held."""
    try:
        if _PUT.get("held"):
            home = _PUT.get("home")
            _unpin()
            if home is not None:
                _back_to(home)
            _left_button(False)
            logging.getLogger("equip").warning("quick equip: the app closed mid-drag: let go where it pressed")
        _unpin()
    except Exception:
        pass


atexit.register(let_go_at_exit)


def _left_button(down):
    """The left mouse button, pressed or let go, where the pointer is (Windows' SendInput). A
    press is refused while the item-loss guard is tripped; a let-go never is."""
    if down:
        _guard()
    _PUT["held"] = bool(down)
    event = _Input(type=0)                                               # INPUT_MOUSE
    event.mi = _MouseInput(0, 0, 0, 0x0002 if down else 0x0004, 0, 0)     # LEFTDOWN / LEFTUP
    ctypes.windll.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(_Input))


# ---- the player's own mouse: quick equip pauses while it is in use
# The pointer is always where quick equip last put it, unless the player moved it; a button held
# that quick equip didn't press is the player's too. Then: wait until the mouse has been still
# (no button held) for USER_STILL seconds, and go on from where the pointer is.
USER_STILL = 1.0
USER_WAIT_MOST = 300.0
USER_SLACK = 2                        # pixels the pointer may be off from where it was put
_PUT = {"at": None, "held": False}    # where quick equip last put the pointer; its button held
_VK_BUTTONS = (0x01, 0x02, 0x04, 0x05, 0x06)


class UserMoved(Stop):
    """The player moved the mouse (during a drag: the piece went back to its box)."""


class PointerHeld(Stop):
    """Something on the PC keeps setting the pointer (pointer.py): nothing can be clicked, so
    the whole run stops (not just the piece)."""


FOLLOW_SLACK = 8                      # game pixels the game's pointer may be off from where it was put


def _cursor():
    point = W.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def _set_cursor(x, y):
    ctypes.windll.user32.SetCursorPos(int(x), int(y))
    _PUT["at"] = _cursor()               # (where it really went: the screen's edge, a clip)


def _resync():
    """After a move quick equip didn't make itself (the game input's own): it is where it is."""
    _PUT["at"] = _cursor()


def _buttons_down():
    keys = ctypes.windll.user32.GetAsyncKeyState
    return [vk for vk in _VK_BUTTONS if keys(vk) & 0x8000]


def user_active():
    """Whether the player is using the mouse: the pointer isn't where quick equip put it, or a
    button is held that quick equip didn't press."""
    at = _PUT["at"]
    if at is not None:
        x, y = _cursor()
        if abs(x - at[0]) > USER_SLACK or abs(y - at[1]) > USER_SLACK:
            return True
    down = _buttons_down()
    if _PUT["held"]:
        down = [vk for vk in down if vk != 0x01]
    return bool(down)


class Cancelled(Stop):
    """The player stopped the run while it waited for the mouse (hands_off): not a failure."""


STOPPED_TEXT = "Stopped while the mouse was in use. Nothing more was clicked."
KEPT_MOVING = "The mouse kept being used, so the app did not click. Nothing was clicked."


def hands_off(notify=None, stop=lambda: False, still=USER_STILL, most=USER_WAIT_MOST):
    """Before a move or click: if the player is using the mouse (user_active), wait until it has
    been still, with no button held, for `still` seconds; then go on from where it is. True if it
    waited. Stop after `most` seconds, and at once if `stop()` (cancelled: nothing more is done)."""
    if not user_active():
        return False
    logging.getLogger("equip").info("quick equip: the player is using the mouse: paused")
    if notify:
        notify("Paused because the mouse is in use. The operation will resume when the mouse is idle.")
    last, since, end = _cursor(), time.monotonic(), time.monotonic() + most
    while not stop():
        time.sleep(0.05)
        now, at = time.monotonic(), _cursor()
        if at != last or _buttons_down():
            last, since = at, now
        elif now - since >= still:
            break
        if now > end:
            raise Stop("the mouse was in use for too long: start it again")
    if stop():
        raise Cancelled(STOPPED_TEXT)    # (cancelled while waiting: nothing more is clicked)
    _PUT["at"] = _cursor()
    logging.getLogger("equip").info("Quick Equip: mouse is idle again. Resuming.")
    if notify:
        notify("Going on…")
    return True


CORNER = 4                            # pixels in from the game window's top-left corner (pointer_away)


def pointer_away(hwnd, wait=3.0):
    """For the item-loss guard: the pointer off the discard question, to the top-left corner of
    the game window `hwnd` (its picture: nothing is clicked). Never while a mouse button is held:
    a drag of this program's lets go first (back where it pressed), and a button the player
    holds is waited for; after `wait` seconds of that, the pointer stays where it is. Whether it
    moved."""
    user32 = ctypes.windll.user32
    end = time.monotonic() + wait
    while (_PUT["held"] or _buttons_down()) and time.monotonic() < end:
        time.sleep(0.02)
    if _PUT["held"] or _buttons_down() or not hwnd or user32.IsIconic(hwnd):
        return False
    origin = W.POINT(0, 0)
    if not user32.ClientToScreen(hwnd, ctypes.byref(origin)):
        return False
    user32.SetCursorPos(origin.x + CORNER, origin.y + CORNER)
    return True


def _pin(x, y):
    """Hold the pointer on screen point (x, y) (Windows' ClipCursor to that one pixel): for a
    press or a let-go, so the player's own moving can't shift it meanwhile. _unpin after."""
    ctypes.windll.user32.SetCursorPos(int(x), int(y))
    rect = W.RECT(int(x), int(y), int(x) + 1, int(y) + 1)
    ctypes.windll.user32.ClipCursor(ctypes.byref(rect))
    _PUT["at"] = (int(x), int(y))


def _unpin():
    ctypes.windll.user32.ClipCursor(None)


def _back_to(home, steps=8):
    """Move the pointer back to screen point `home` (where a drag's press was: its box cell) in
    small steps, reading nothing from the game (for when a read failed or the player moved the
    mouse during the drag), and pin it there (_pin) for the let-go: unpinned after it."""
    x0, y0 = _cursor()
    for i in range(1, steps + 1):
        _set_cursor(x0 + (home.x - x0) * i / steps, y0 + (home.y - y0) * i / steps)
        time.sleep(0.015)
    _pin(home.x, home.y)
    time.sleep(0.1)                                  # (the game sees it there before the let-go)


class EquipGame(ReadOnlyGame):
    """Quick equip's Game: reading, opening the inventory, and double-clicking (equipping) a bag
    slot, only one that holds an item of the set being equipped (allow_items)."""

    def __getattr__(self, name):
        _check_name(name, GAME_READS | GAME_ACTIONS, "Game")
        return self._pass(name)

    def allow_items(self, items):
        object.__setattr__(self, "_allowed", frozenset(items))

    def pause_with(self, notify, stop):
        """The pause while the player uses the mouse (hands_off): its progress text, and the run's
        cancel."""
        object.__setattr__(self, "notify", notify)
        object.__setattr__(self, "stop", stop)

    def _double_click_item(self, slot):
        self._watch().check()            # (the item-loss guard)
        held = self._game.reads.inventory().get(slot)
        allowed = getattr(self, "_allowed", frozenset())
        if not held or held[0] not in allowed:
            raise Forbidden(f"bag slot {slot} holds {held}, not a piece of the set; not equipping it")
        hands_off(self.__dict__.get("notify"), self.__dict__.get("stop") or (lambda: False))
        _no_handover(self._game)         # (after the wait: what's open then counts)
        try:
            return self._game._double_click_item(slot)
        finally:
            _resync()                    # (the game input moved it: where it is is quick equip's)


# ---------------------------------------------------------------- Store in tank

BAG_SLOTS = 50                         # the bag's slots (the inventory's other tabs are never used)


class TankGame(ReadOnlyGame):
    """Store in tank's Game: reading, opening the inventory, and double-clicking (storing) a bag
    slot, only one that holds an item the Material Tank takes (allow_items: tank_items.storable),
    and never a repair kit or an Ariadne's Thread, whatever that list says."""

    def __getattr__(self, name):
        _check_name(name, GAME_READS | GAME_ACTIONS, "Game (storing)")
        return self._pass(name)

    def allow_items(self, items):
        object.__setattr__(self, "_allowed", frozenset(items) - USABLE_ITEMS - THREAD_ITEMS)

    def pause_with(self, notify, stop):
        """The pause while the player uses the mouse (hands_off): its progress text, and the run's
        cancel."""
        object.__setattr__(self, "notify", notify)
        object.__setattr__(self, "stop", stop)

    def _double_click_item(self, slot):
        """Store the stack in bag slot `slot`, which must hold an item the tank takes right now. How
        long each part took is left in `took` {part: seconds} (tank_store logs it)."""
        at, took = [time.monotonic()], {}
        object.__setattr__(self, "took", took)

        def done(part):
            now = time.monotonic()
            took[part], at[0] = now - at[0], now

        self._watch().check()            # (the item-loss guard)
        done("guard")
        if not isinstance(slot, int) or not 0 <= slot < BAG_SLOTS:
            raise Forbidden(f"slot {slot} isn't a bag slot; not storing it")
        held = _read_settled(self._game.reads.inventory).get(slot)
        allowed = getattr(self, "_allowed", frozenset())
        if not held or held[0] not in allowed or held[1] <= 0:
            raise Forbidden(f"bag slot {slot} holds {held}, not an item the Material Tank takes; not using it")
        done("slot check")
        hands_off(self.__dict__.get("notify"), self.__dict__.get("stop") or (lambda: False))
        done("mouse in use")
        _no_handover(self._game)         # (after the wait: what's open then counts)
        done("open windows")
        try:
            return self._game._double_click_item(slot)
        finally:
            _resync()                    # (the game input moved it: the player's moves are told apart)
            done("double click")


def _read_settled(read, seconds=2.0):
    """`read()` made now; one that fails (the game changed what it reads mid-read: no two reads
    agreed) is made again, for up to `seconds`, then Stop. Never an older read: the check before
    an action always looks at the game as it is."""
    end = time.monotonic() + seconds
    while True:
        try:
            return read() or {}
        except Stop:
            raise
        except Exception as e:
            if time.monotonic() >= end:
                raise Stop(f"your bag can't be read ({e}): not storing") from e
            time.sleep(0.02)


def equip_input(g, box_item, notify=None):
    """Quick equip's mouse for the EquipGame `g`, the game in front. `box_item(box, slot)` reads
    what a depository box's slot holds now (its item number, or None)."""
    if not isinstance(g, EquipGame):
        raise Forbidden("quick equip's input needs quick equip's Game")
    game = object.__getattribute__(g, "_game")
    notify = notify or (lambda *a, **k: logging.getLogger("equip").info(" ".join(map(str, a))))
    inp = EquipInput(g, game._input or I.Input(game.m, notify=notify), box_item)
    inp.bring_to_front()
    return inp


class EquipInput:
    """Quick equip's mouse: one click on a box's row in the Item Depository List (to open the
    box); take_out: a double click on a box's cell holding a piece of the set (the game moves it
    into the bag); swap_in: pressed on a box's cell and let go on a bag cell, which brings the
    box's piece into the bag (and what was on that bag slot into the box); one click on a box
    window's × or the Item Depository List's ×; and for the setup (open_box_at), a box's row and
    the list's Open button. Nothing else: no clicks in the inventory window, no keys, and never
    a press inside the inventory window - a drag out of the inventory is the game's drop."""

    def __init__(self, g, inp, box_item, gui=None):
        self._g, self._inp, self._box_item = g, inp, box_item
        self._gui = gui or I.Gui(g.m)
        self._inp = _gate(g, inp, self._gui)
        self._allowed = frozenset()
        self._hwnd = None                # the game's window (_glide), found when first needed
        self.list_needed = True          # the Item Depository List kept clear too (arrange)
        _PUT.update(at=None, held=False)  # (where the pointer was put: not known before this run's first move)
        self.notify = None               # progress text (the pause while the player uses the mouse)
        self.stop = lambda: False        # the run cancelled
        self._scan = (0.0, {})           # (when, {class: [controls]}): the depository's windows (_scan_windows)

    def __getattr__(self, name):
        _check_name(name, INPUT_ALLOWED, "Input")
        return getattr(self._inp, name)

    def allow_items(self, items):
        self._allowed = frozenset(items)

    def _titles(self, window):
        out = []
        for k in self._g.reads.children(window) or ():
            try:
                label = self._g.m.ptr(k + 0x100)
                text = self._g.m.ptr(label + 0x1C)
                size = self._g.m.u32(text)
                if 0 < size <= 64:
                    out.append(self._g.m.read(text + 4, 2 * size).decode("utf-16-le", "replace"))
            except Exception:
                continue
        return out

    def _scan_windows(self):
        """{class: [controls]} of the depository's window classes, from one look through every
        control the client has (half a second): kept for SCAN_FOR seconds (the windows stay the
        same controls when they close and open again; whether one is shown is read each time)."""
        when, found = self._scan
        if time.monotonic() - when < SCAN_FOR:
            return found
        import types
        wanted = {f"class {cls:#x})": cls for cls in (BOX_WINDOW_CLASS, BOX_LIST_CLASS)}
        found = {cls: [] for cls in wanted.values()}
        for n, c in controls(types.SimpleNamespace(reads=self._g.reads)):
            text = str(describe(self._gui, c))
            for mark, cls in wanted.items():
                if mark in text:
                    found[cls].append(c)
        self._scan = (time.monotonic(), found)
        return found

    def _shown_windows(self, cls, fresh=False):
        if fresh:
            self._scan = (0.0, {})
        reads = self._g.reads
        if cls not in (BOX_WINDOW_CLASS, BOX_LIST_CLASS):
            import types
            return [c for n, c in controls(types.SimpleNamespace(reads=reads))
                    if _is(self._gui, c, cls) and reads.shown(c) is True and "(hidden)" not in str(describe(self._gui, c))]
        return [c for c in self._scan_windows().get(cls, ())
                if reads.shown(c) is True and "(hidden)" not in str(describe(self._gui, c))]

    def list_names(self):
        """The boxes' names in the shown Item Depository List, top to bottom (the boxes' order),
        or [] without it. One name per box row, the row's own name label: the list's other labels
        (an "Unused" one, say) are no box's. [] unless all the boxes' rows show, each named."""
        names = self.row_names()
        return names if all(names) else []

    def row_names(self):
        """Each box row's name, top to bottom ("" for a row whose name can't be read); [] unless
        the list shows with all the boxes' rows."""
        lists = self._shown_windows(BOX_LIST_CLASS)
        if not lists:
            return []
        rows = self._box_rows(lists[0])
        return [self._row_name(r) for r in rows] if len(rows) == DEPOSITORY_BOXES else []

    def _box_rows(self, window):
        """The list's shown box rows, top to bottom (the boxes' order)."""
        return sorted((r for r in self._g.reads.children(window) or ()
                       if _is(self._gui, r, BOX_ROW_CLASS) and self._g.reads.shown(r) is True),
                      key=lambda r: self._gui.geometry(r)[0][1])

    def _row_name(self, row):
        """A box row's name (its topmost label: the expiry is below it), or ""."""
        labels = [(self._gui.geometry(k)[0][1], text) for k in self._g.reads.children(row) or ()
                  for text in self._titles_of(k)
                  if text and not text.startswith("Expires")]
        return min(labels)[1] if labels else ""

    def _inventories(self):
        """Every inventory window there is: the usual one (the game's own reader), and the one the
        depository shows instead while it is open (of the same class, titled "Inventory")."""
        out = []
        usual = self._g.reads.inventory_control()
        if usual:
            out.append(usual)
        out += [w for w in self._shown_windows(BOX_WINDOW_CLASS)
                if w not in out and "Inventory" in self._titles(w)]
        return out

    def _bag(self):
        """(the shown inventory window, {bag slot: its cell}), or (None, {})."""
        usual = self._g.reads.inventory_control()
        if usual and self._g.reads.shown(usual) is True:
            cells = self._g.reads.inventory_cells() or {}
            if cells:
                return usual, cells
        for w in self._inventories():
            if w != usual and self._g.reads.shown(w) is True:
                cells = self._slotted(w)
                if cells:
                    return w, cells
        return None, {}

    def _in_any_inventory(self, control):
        return any(_within(self._g, inv, control) for inv in self._inventories())

    def depository_open(self):
        """Whether the Item Depository List or a box's window shows (read only)."""
        if self._shown_windows(BOX_LIST_CLASS):
            return True
        # (a box's window is of the inventory window's class: an inventory window isn't one)
        inventories = self._inventories()
        return any(w not in inventories for w in self._shown_windows(BOX_WINDOW_CLASS))

    def box_window(self, name):
        """The shown window of the box named `name`, or None."""
        if name in ("", "Inventory"):
            raise Forbidden(f"{name!r} is not a depository box's name")
        for fresh in (False, True):          # (a window not seen in the last look: look again)
            w = next((w for w in self._shown_windows(BOX_WINDOW_CLASS, fresh) if name in self._titles(w)), None)
            if w is not None:
                return w
        return None

    def open_box(self, name, index=None):
        """One click on the box's row in the Item Depository List, and wait for its window. With
        the box's number (`index`, from the top): its row by position, as the setup does
        (open_box_at; boxes not renamed share a name, and a name not known is "Box n")."""
        lists = self._shown_windows(BOX_LIST_CLASS)
        if not lists:
            raise Stop(f"open the Item Depository List (box {name} isn't open)")
        rows = self._box_rows(lists[0])
        if index is not None and len(rows) == DEPOSITORY_BOXES and 0 <= index < len(rows):
            name = self._row_name(rows[index]) or name
            self.open_box_at(index)
            end = time.monotonic() + BOX_OPEN_WAIT
            while time.monotonic() < end:
                w = self.box_window(name)
                if w:
                    return w
                time.sleep(0.1)
            raise Stop(f"box {name} didn't open: open it yourself, then start it again")
        # the row (its whole 312x36 strip) that holds the box's name: the name's label alone
        # isn't what the game reports the pointer over
        rows = [r for r in self._g.reads.children(lists[0]) or ()
                if _is(self._gui, r, BOX_ROW_CLASS) and self._g.reads.shown(r) is True
                and any(name in self._titles_of(k) for k in self._g.reads.children(r) or ())]
        if not rows:
            raise Stop(f"box {name} isn't in the Item Depository List")
        try:
            self.arrange(lists[0])               # (nothing over its rows and its Open button)
        except NoRoom:
            pass                                 # (its rows' own checks say if one is covered)
        # one click picks the row; then the list's Open button (never another of its buttons:
        # Extend costs)
        self._click(rows[0])
        _pause(0.2)
        button = self._open_button(lists[0])
        if button is None:
            raise Stop("the Item Depository List's Open button isn't there: open the box yourself, then start it again")
        self._click(button)
        end = time.monotonic() + BOX_OPEN_WAIT
        while time.monotonic() < end:
            w = self.box_window(name)
            if w:
                return w
            time.sleep(0.1)
        raise Stop(f"box {name} didn't open: open it yourself, then start it again")

    def open_box_at(self, index):
        """The Gear Swapper's setup: one click on the `index`-th box's row (from the top) in the
        Item Depository List, then on its Open button, as open_box (never another of its buttons:
        Extend costs). By position: boxes not renamed all have the same name."""
        lists = self._shown_windows(BOX_LIST_CLASS)
        if not lists:
            raise Stop("open the Item Depository List first")
        rows = sorted((r for r in self._g.reads.children(lists[0]) or ()
                       if _is(self._gui, r, BOX_ROW_CLASS) and self._g.reads.shown(r) is True),
                      key=lambda r: self._gui.geometry(r)[0][1])
        if len(rows) != DEPOSITORY_BOXES:
            raise Stop(f"the Item Depository List shows {len(rows)} boxes, not {DEPOSITORY_BOXES}: not opening any")
        if not 0 <= index < len(rows):
            raise Forbidden(f"there is no box {index + 1}")
        self._clear_list(lists[0])
        for again in (False, True):
            self._click(rows[index])
            caption, button = self._left_button(lists[0])
            if caption == "Open":
                self._click(button)
                return
            if again:
                break
            # "Close": another box's row is still picked (its box open, and the click on this row
            # didn't take): that box closed by it; still greyed out: the click didn't take either.
            # This row clicked once more.
            if caption == "Close" and not self.close_open_box():
                break
        raise Stop("the Item Depository List's Open button isn't there")

    def _left_button(self, window, seconds=OPEN_WAIT):
        """(caption, button) of the list's left button once it says Open (not greyed out: a row
        is picked) or Close (the picked row's box is open), waiting up to `seconds`; (None, None)."""
        end = time.monotonic() + seconds
        while True:
            for caption in ("Open", "Close"):
                button = self._list_button(window, caption)
                if button is not None and "(greyed out)" not in self._gui.describe(button):
                    return caption, button
            if time.monotonic() >= end:
                return None, None
            time.sleep(0.05)

    def _open_boxes(self):
        inventories = self._inventories()
        return [w for w in self._shown_windows(BOX_WINDOW_CLASS, fresh=True) if w not in inventories]

    def _clear_list(self, lst):
        """Nothing over the Item Depository List's rows and buttons (a box's window can open over
        them): the list placed clear of the inventory, then every open box's window moved off the
        list by its title bar, as for a swap (arrange). Where there's no room, the clicks' own
        checks say if what they click is covered."""
        self.list_needed = True
        for window in [lst] + self._open_boxes():
            try:
                self.arrange(window)
            except NoRoom:
                pass

    def close_open_box(self):
        """The open box (its row picked in the list) closed by the list's own Close button, not its
        window's ×; True once no box window shows (also when none did)."""
        if not self._open_boxes():
            return True
        lists = self._shown_windows(BOX_LIST_CLASS)
        if not lists:
            raise Stop("the Item Depository List isn't open: a box can't be closed from it")
        self._clear_list(lists[0])
        end = time.monotonic() + LIST_BUTTON_WAIT
        button = self._list_button(lists[0], "Close")
        while button is None and time.monotonic() < end:
            time.sleep(0.05)
            button = self._list_button(lists[0], "Close")
        if button is None:
            raise Stop("the Item Depository List's Close button isn't there")
        self._click(button)
        end = time.monotonic() + 3
        while time.monotonic() < end:
            if not self._open_boxes():
                return True
            time.sleep(0.1)
        return False

    def close_all(self):
        """One click on the Item Depository List's Close All; True once no box window shows."""
        lists = self._shown_windows(BOX_LIST_CLASS)
        if not lists:
            return not self.depository_open()
        self._clear_list(lists[0])
        button = self._list_button(lists[0], "Close All")
        if button is None:
            return False
        self._click(button)
        end = time.monotonic() + 3
        while time.monotonic() < end:
            if not self._open_boxes():
                return True
            time.sleep(0.1)
        return False

    def _caption(self, button):
        """A depository list button's caption ("Open", "Extend", ...), or ""."""
        try:
            text = self._g.m.ptr(self._g.m.ptr(button + 0x110) + 0x1C)
            size = self._g.m.u32(text)
            if 0 < size <= 32:
                return self._g.m.read(text + 4, 2 * size).decode("utf-16-le", "replace")
        except Exception:
            pass
        return ""

    def _open_button(self, window):
        """The Item Depository List's shown button captioned exactly "Open", or None."""
        return self._list_button(window, "Open")

    def _list_button(self, window, caption):
        """The Item Depository List's shown button captioned exactly `caption` (one of LIST_BUTTONS:
        never Rent, Extend or Search), or None."""
        if caption not in LIST_BUTTONS:
            raise Forbidden(f"the depository's {caption!r} button is never clicked")
        level = [window]
        for _ in range(2):
            level = [k for o in level for k in (self._g.reads.children(o) or ())]
            for k in level:
                if _is(self._gui, k, BOX_BUTTON_CLASS) and self._g.reads.shown(k) is True and \
                        self._caption(k) == caption:
                    return k
        return None

    def _titles_of(self, control):
        try:
            label = self._g.m.ptr(control + 0x100)
            text = self._g.m.ptr(label + 0x1C)
            size = self._g.m.u32(text)
            if 0 < size <= 64:
                return [self._g.m.read(text + 4, 2 * size).decode("utf-16-le", "replace")]
        except Exception:
            pass
        return []

    def _slot_of(self, cell):
        """The slot a box (or depository inventory) cell shows, by its own account (+0x150)."""
        try:
            return self._g.m.u32(cell + CELL_SLOT_AT)
        except Exception:
            return None

    def _slotted(self, window):
        """{slot: cell} of a box's (or the depository inventory's) window, each cell by the slot it
        says it shows, which must also be its place in the grid (row by row): {} if any cell
        disagrees, or the slots aren't 0..49 once each. Never a cell picked by place alone: a wrong
        one would take out (or swap onto) another item."""
        cells = self._cells(window)
        if len(cells) != BOX_CELLS:
            return {}
        slots = [self._slot_of(c) for c in cells]
        if slots != list(range(BOX_CELLS)):
            logging.getLogger("equip").warning(
                "quick equip: a window's cells don't say the slots their places do: %s", slots)
            return {}
        return dict(enumerate(cells))

    def _box_cell(self, window, name, box_slot):
        cells = self._slotted(window)
        if not cells:
            raise Stop(f"box {name}'s window doesn't show its {BOX_CELLS} slots in order: nothing taken out")
        cell = cells[box_slot]
        if self._slot_of(cell) != box_slot:
            raise Stop(f"box {name}'s cell doesn't show slot {box_slot}: nothing taken out")
        return cell

    def _cells(self, window):
        cells = []
        for k in self._g.reads.children(window) or ():
            for k2 in self._g.reads.children(k) or ():
                if _is(self._gui, k2, BOX_CELL_CLASS):
                    (x, y, w, h), _ = self._gui.geometry(k2)
                    if w == h and w >= CELL_SIZE_AT_100 // 2:
                        cells.append((y, x, k2))
        return [k for _, _, k in sorted(cells)]

    def _hovering(self, control):
        hovered = self._gui.hovered()
        return bool(hovered) and (hovered == control or _within(self._g, control, hovered))

    def _onto(self, control):
        """Move the pointer onto `control` (quickly, _glide) and wait until the game reports it
        there both ways: `control` under the pointer, and its pointer position inside it (after a
        move the position can lag behind what's under the pointer, and the inventory check reads
        the position)."""
        self._glide(control)
        end = time.monotonic() + HOVER_WAIT
        while time.monotonic() < end:
            if self._hovering(control) and self._pointer_on(control, margin=0):
                return True
            time.sleep(0.02)
        return False

    def _click(self, control):
        """One left click on `control` (a row, a button) of a depository window: only with the
        pointer on it by the game's own account (_onto), and never in an inventory window."""
        if self._in_any_inventory(control):
            raise Forbidden("that control is in an inventory window: not clicking it")
        for _ in range(3):
            if not self._onto(control):
                raise Stop("The pointer could not reach the depository button. No click was sent.")
            if not self.hands_off():             # (moved meanwhile: onto it again)
                break
        else:
            raise Stop(KEPT_MOVING)
        if self._in_inventory():
            raise Forbidden("the pointer is over an inventory window: not clicking")
        if not self._still_on(control):
            raise Stop("The pointer left the depository button. No click was sent.")
        self._pinned_click(1)

    def _still_on(self, control):
        """Right before a click or a press: the pointer still on `control` by the game's own account
        (both ways, as _onto), and the player's hand off the mouse."""
        return self._hovering(control) and self._pointer_on(control, margin=0) and not user_active()

    def _in_inventory(self):
        """Whether the pointer is inside an inventory window (by the game's own account, or by
        where the window is): the usual one, or the depository's own."""
        at = self._gui.window_at_cursor()
        cx, cy = self._gui.cursor()
        for inventory in self._inventories():
            if at and (at == inventory or _within(self._g, inventory, at)):
                return True
            if self._g.reads.shown(inventory) is True:
                (x, y, w, h), _ = self._gui.geometry(inventory)
                if x <= cx < x + w and y <= cy < y + h:
                    return True
        return False

    def _pointer_on(self, control, margin=4):
        """Whether the game's own pointer position is inside `control` (`margin` pixels clear of its
        edges). While a button is held (a drag), the game keeps reporting the control the press
        began on as the one under the pointer, so its position is what tells where it is."""
        (x, y, w, h), _ = self._gui.geometry(control)
        cx, cy = self._gui.cursor()
        return x + margin <= cx < x + w - margin and y + margin <= cy < y + h - margin

    def hands_off(self):
        """Wait while the player uses the mouse (hands_off); True if it waited."""
        return hands_off(self.notify, self.stop)

    def _move_to(self, tx, ty, steps=12):
        """The pointer to screen point (tx, ty) in small steps. Without quick equip's button held:
        first a wait while the player uses the mouse, and again (from where it is then) if the
        player moves it on the way. With it held (a drag): UserMoved if the player moves it."""
        for _ in range(5):
            if not _PUT["held"]:
                self.hands_off()
            elif user_active():
                raise UserMoved("The mouse moved during the drag. The item was returned to its depository box.")
            sx, sy = _cursor()
            for i in range(1, steps + 1):
                if user_active():
                    break
                _set_cursor(sx + (tx - sx) * i / steps, sy + (ty - sy) * i / steps)
                _pause(0.015)
            else:
                return
            if _PUT["held"]:
                raise UserMoved("The mouse moved during the drag. The item was returned to its depository box.")
        raise Stop("the mouse kept being moved: start it again")

    def _in_front(self):
        """Whether the game's window is the one in front (the app's own clicks and keys: only then)."""
        from .winutil import in_front
        self._client()                           # (finds the window once)
        return in_front(self._hwnd)

    def _pinned_click(self, times):
        """`times` left clicks where the pointer is, pinned there (_pin) so the player's moving
        can't shift them."""
        if not self._in_front():
            raise Stop(NOT_IN_FRONT)
        x, y = _cursor()
        _pin(x, y)
        try:
            for _ in range(times):
                _left_button(True)
                _pause(0.03 if times > 1 else 0.04)
                _left_button(False)
                _pause(0.05)
        finally:
            _unpin()

    def _glide(self, control, steps=12):
        """Move the pointer onto `control`'s middle in small steps (the button stays as it is);
        True once the game's own pointer position is inside it (_pointer_on)."""
        (x, y, w, h), _ = self._gui.geometry(control)
        # (from the game's places, scaled to the screen (_to_screen); not from the game's pointer
        # position, which can lag behind after a move)
        target = self._to_screen(x + w / 2, y + h / 2)
        if target is None:
            return False
        self._move_to(*target, steps)
        end = time.monotonic() + HOVER_WAIT
        while time.monotonic() < end:
            if self._pointer_on(control):
                return True
            time.sleep(0.02)
        self._check_pointer(target, (x + w / 2, y + h / 2))
        return False

    def _check_pointer(self, target, game_point):
        """The game didn't see the pointer arrive at screen point `target` (game point
        `game_point`): PointerHeld if something keeps moving it back (it doesn't stay there when
        put there again) or the game's own pointer doesn't follow it; else nothing (a slow game,
        the player's hand: the step fails as usual)."""
        if _PUT["held"]:
            return                               # (mid-drag: no extra moves; the drag goes back as before)
        if not self._in_front():                 # (minimized, or another window in front: not a held pointer)
            raise Stop(NOT_IN_FRONT)
        from . import pointer as P
        self.hands_off()                         # (the player's own moving isn't that)
        tx, ty = target
        if not P.stays(tx, ty):
            log = logging.getLogger("equip")
            log.warning("quick equip: the pointer put at %s went back to %s", (int(tx), int(ty)), _cursor())
            raise PointerHeld(P.held_text())
        _resync()
        end = time.monotonic() + HOVER_WAIT
        while time.monotonic() < end:
            cx, cy = self._gui.cursor()
            if abs(cx - game_point[0]) <= FOLLOW_SLACK and abs(cy - game_point[1]) <= FOLLOW_SLACK:
                return
            time.sleep(0.05)
        logging.getLogger("equip").warning(
            "quick equip: the pointer is at %s, but the game's pointer stays at %s (game point %s wanted)",
            _cursor(), self._gui.cursor(), tuple(int(v) for v in game_point))
        raise PointerHeld(P.held_text())

    # ------------------------------------------------------------ windows that cover each other

    def _client(self):
        """(screen x, screen y, width, height) of the game window's client area, or None."""
        from .winutil import client_origin_and_size, game_window
        pid = getattr(self._g.m, "pid", None)
        if pid is None:
            return None
        if self._hwnd is None:
            self._hwnd = game_window(pid)
        if not self._hwnd:
            return None
        return client_origin_and_size(self._hwnd)

    def _game_size(self):
        """The size the game draws at (its own pixels, which every place it reports is in). Not
        always the window's: a window sized otherwise shows the game stretched to fit."""
        try:
            gw, gh = self._gui.size()
            if gw > 0 and gh > 0:
                return gw, gh
        except Exception:
            pass
        return None

    def _client_size(self):
        """(screen x, screen y, width, height): the client area's place on the screen, and the
        game's own size (for placing windows), or None."""
        client = self._client()
        if client is None:
            return None
        ox, oy, cw, ch = client
        gw, gh = self._game_size() or (cw, ch)
        return ox, oy, gw, gh

    def _to_screen(self, px, py):
        """Game point (px, py) as a screen point: the game is drawn stretched over the client
        area when the window isn't the game's own size (a 1280x960 game in a 1270x883 window:
        game y = window y x 1.087)."""
        client = self._client()
        if client is None:
            return None
        ox, oy, cw, ch = client
        gw, gh = self._game_size() or (cw, ch)
        return ox + px * cw / gw, oy + py * ch / gh

    def _glide_point(self, px, py, steps=12):
        """Move the pointer to game point (px, py) in small steps (the button stays as it is);
        True once the game's own pointer position is there (within 2 pixels)."""
        target = self._to_screen(px, py)
        if target is None:
            return False
        self._move_to(*target, steps)
        end = time.monotonic() + HOVER_WAIT
        while time.monotonic() < end:
            cx, cy = self._gui.cursor()
            if abs(cx - px) <= 2 and abs(cy - py) <= 2:
                return True
            time.sleep(0.02)
        self._check_pointer(target, (px, py))
        return False

    def _title_spots(self, window):
        """Points on `window`'s title bar to take it by, clear of the icon on its left (a control
        of the item cells' class) and the small buttons on its right: along its whole length, every
        SPOT_STEP pixels, the middle first (a bar partly under another window: its free part)."""
        (x, y, w, h), _ = self._gui.geometry(window)
        small = [self._gui.geometry(k)[0] for k in self._g.reads.children(window) or ()]
        small = [g for g in small if 0 < g[2] == g[3] < 30 and g[1] - y < 10 and g[0] - x > w / 2]
        scale = min(g[2] for g in small) / SMALL_BUTTON_AT_100 if small else 1.0
        left, right = x + TITLE_CLEAR_LEFT * scale, (min(g[0] for g in small) if small else x + w - 40 * scale) - 6
        py = y + TITLE_BAR_AT_100 * scale / 2
        middle = (left + right) / 2
        count = max(1, int(-(-(right - left) // SPOT_STEP)) + 1)     # (none more than SPOT_STEP apart)
        xs = [left + i * (right - left) / max(1, count - 1) for i in range(count)] if count > 1 else [middle]
        return [(px, py) for px in sorted(xs, key=lambda px: abs(px - middle))]

    def _on_title(self, window):
        """Whether the game reports the pointer on `window`'s title bar: the window under it is
        `window`, what's under it is the window or a part of its title (never a cell or button),
        and it is in no inventory window."""
        if self._in_inventory():
            return False
        if self._gui.window_at_cursor() != window:
            return False
        hovered = self._gui.hovered()
        if not hovered or not (hovered == window or _within(self._g, window, hovered)):
            return False
        text = str(describe(self._gui, hovered))
        return hovered == window or any(f"class {cls:#x})" in text for cls in TITLE_PARTS)

    def _drag_window(self, window, dx, dy):
        """Move `window` (a depository window: never an inventory) by (dx, dy): pressed on its
        title bar, by the game's own account (_on_title), moved, let go."""
        if window in self._inventories():
            raise Forbidden("that is an inventory window: not taking it by its title bar")
        (x0, y0, _, _), _ = self._gui.geometry(window)
        tries = 0
        for px, py in self._title_spots(window):
            if any(self._g.reads.shown(inv) is True and _inside_rect(self._gui.geometry(inv)[0], px, py)
                   for inv in self._inventories()):
                continue                       # (never a press over an inventory window)
            if tries >= TITLE_TRIES:
                raise Stop(("A depository window’s title bar is obscured. Move the depository windows apart, then "
                            "try again."))
            tries += 1
            if self._glide_point(px, py) and self._on_title(window):
                break
        else:
            raise Stop(("A depository window’s title bar is obscured. Move the depository windows apart, then try "
                        "again."))
        if user_active():
            raise UserMoved("The mouse moved, so the window was not repositioned.")
        _pin(*_cursor())                         # (the press where it was checked)
        try:
            _left_button(True)
            _pause(BUTTON_GAP)
        finally:
            _unpin()
        moved = False
        try:
            self._glide_point(px + dx, py + dy)
            end = time.monotonic() + HOVER_WAIT
            while time.monotonic() < end and not moved:
                (x, y, _, _), _ = self._gui.geometry(window)
                moved = abs(x - (x0 + dx)) <= 4 and abs(y - (y0 + dy)) <= 4
                time.sleep(0.02)
        finally:
            _left_button(False)
        if not moved:
            raise Stop(("A window could not be moved. Separate the depository windows, then try equipping the set "
                        "again."))

    def arrange(self, window, also=()):
        """Make sure nothing covers `window` (a box's window, or the Item Depository List) nor the
        windows the swap needs (the inventory; the list, unless list_needed is off; `also`, other
        boxes): if it overlaps one, it is moved, by its title bar, to the nearest place clear of
        them (clear of the other boxes too, if there's room). The inventory is never moved.
        NoRoom if there's no such place."""
        size = self._client_size()
        if size is None:
            return
        _, _, cw, ch = size
        geometry = lambda w: self._gui.geometry(w)[0]
        needed = [w for w in self._inventories() if self._g.reads.shown(w) is True]
        if self.list_needed:
            needed += [w for w in self._shown_windows(BOX_LIST_CLASS) if w != window]
        needed += [w for w in also if w != window]
        others = [w for w in self._shown_windows(BOX_WINDOW_CLASS) if w != window and w not in needed]
        x, y, w, h = geometry(window)
        blocks = [geometry(n) for n in needed]
        if not any(_overlap((x, y, w, h), b) for b in blocks):
            return
        spot = _free_spot((x, y, w, h), blocks + [geometry(o) for o in others], cw, ch) or \
            _free_spot((x, y, w, h), blocks, cw, ch)
        if spot is None:
            raise NoRoom("The depository windows cannot all fit side by side within the game window.")
        logging.getLogger("equip").info("quick equip: a window moved %s, %s so nothing covers it",
                                        spot[0] - x, spot[1] - y)
        self._drag_window(window, spot[0] - x, spot[1] - y)

    def prepare(self, names, indices=None):
        """Before any swap: every box in `names` (numbered `indices`, from the top, if known)
        opened (a click on its row, then Open), then the list and the boxes placed so that none
        covers the inventory, the list or another of them. True if they all fit; False if they
        don't (then: one box at a time, focus_box)."""
        windows = []
        for k, name in enumerate(names):
            windows.append(self.box_window(name) or self.open_box(name, indices[k] if indices else None))
        self.list_needed = True
        try:
            for lst in self._shown_windows(BOX_LIST_CLASS)[:1]:
                self.arrange(lst)
            for i, window in enumerate(windows):
                self.arrange(window, also=windows[:i])
            return True
        except NoRoom:
            logging.getLogger("equip").info("quick equip: the boxes don't all fit: one at a time")
            return False

    def focus_box(self, name, index=None):
        """One box at a time (the windows don't all fit): the other boxes' windows closed (by their
        own ×), this one opened, and placed clear of the inventory (the list isn't needed meanwhile)."""
        self.list_needed = False
        for w in self._shown_windows(BOX_WINDOW_CLASS):
            if w not in self._inventories() and name not in self._titles(w):
                self._close_window(w)
        window = self.box_window(name) or self.open_box(name, index)
        self.arrange(window)
        return window

    def close_box(self, name):
        window = self.box_window(name)
        if window is not None:
            self._close_window(window)

    def _close_window(self, window):
        """One click on a box window's × (its title bar's rightmost small button): never an
        inventory's."""
        if window in self._inventories() or "Inventory" in self._titles(window):
            raise Forbidden("that is an inventory window: not closing it")
        (x, y, w, h), _ = self._gui.geometry(window)
        small = [(self._gui.geometry(k)[0][0], k) for k in self._g.reads.children(window) or ()
                 if self._gui.geometry(k)[0][2] == self._gui.geometry(k)[0][3] < 30
                 and self._gui.geometry(k)[0][1] - y < 10 and self._gui.geometry(k)[0][0] - x > w / 2]
        if not small:
            raise Stop("a box's window has no × to close it with")
        self._click(max(small)[1])
        end = time.monotonic() + HOVER_WAIT
        while time.monotonic() < end and self._g.reads.shown(window) is True:
            time.sleep(0.05)

    def swap_in(self, box, name, box_slot, bag_slot, item):
        """Bring box `box` (named `name`)'s piece in `box_slot` (which must hold `item`, a piece of
        the set) onto bag slot `bag_slot`: pressed on its box cell, let go on the bag cell."""
        if item not in self._allowed:
            raise Forbidden(f"item {item} is not a piece of the set; not taking it out")
        if self._box_item(box, box_slot) != item:
            raise Stop(f"box {name}'s slot {box_slot} doesn't hold that piece (any more)")
        window = self.box_window(name) or self.open_box(name, box)
        self.arrange(window)
        source = self._box_cell(window, name, box_slot)
        inventory, targets = self._bag()
        target = targets.get(bag_slot)
        if not (target and inventory):
            raise Stop("open the inventory: the piece goes onto one of its slots")
        if not _within(self._g, inventory, target) or self._in_any_inventory(source):
            raise Forbidden("the box cell is inside an inventory window: not pressing there")
        # the press: only over that box cell, by the game's own account, and outside the inventory
        for _ in range(3):
            if not self._onto(source):
                raise Stop("The pointer could not reach the box slot. No item was withdrawn.")
            if not self.hands_off():             # (moved meanwhile: onto it again)
                break
        else:
            raise Stop(KEPT_MOVING)
        if self._in_inventory() or not _within(self._g, window, self._gui.window_at_cursor() or window):
            raise Forbidden("the pointer is over the inventory window, not the box: not pressing")
        if not self._still_on(source):
            raise Stop("The pointer left the box slot. No item was withdrawn.")
        # where the box cell is on the screen, known before the press: if anything goes wrong
        # during the drag (a read of the game failing, the player moving the mouse), the pointer
        # goes straight back there, without reading the game, and lets go on the box, pinned
        # there, never somewhere on the way
        home = W.POINT(*_cursor())
        if not self._in_front():
            raise Stop(NOT_IN_FRONT)
        _PUT["home"] = home                      # (should the app close mid-drag: let_go_at_exit)
        _pin(home.x, home.y)                     # (the press itself where it was checked)
        try:
            _left_button(True)
            _pause(BUTTON_GAP)
        finally:
            _unpin()
        landed = False
        try:
            try:
                # (moved here, not with the game input's own hover: that one waits while a button
                # is held, as for a player's own drag)
                landed = self._glide(target)
                if landed:
                    # the let-go: pinned on the bag cell, and checked there once more
                    _pin(*_cursor())
                    _pause(BUTTON_GAP)
                    landed = self._pointer_on(target) and not user_active()
                    if not landed:
                        _unpin()
            except BaseException:
                landed = False
                _unpin()
                _back_to(home)
                raise
            if not landed:
                try:
                    if not self._glide(source):        # let go where it was
                        _back_to(home)
                    else:
                        _pin(*_cursor())
                except BaseException:
                    _unpin()
                    _back_to(home)
                    raise
            _pause(BUTTON_GAP)
        finally:
            # never let go over the game world (that is how the game's discard prompt comes up):
            # only over the box's window or the inventory, whichever is still shown
            over = self._let_go_spot(window, inventory, source, target)
            if over != "inventory":
                landed = False
            _left_button(False)
            _pause(0.05)
            _unpin()
        if over is None:
            raise Stop("The inventory and the box closed during the drag. Check the game for a prompt; the "
                       "app's Discard Guard stops everything if one asks to discard the item.")
        if not landed:
            raise Stop("The pointer could not reach the inventory slot. The item remains in the box.")

    def _over_window(self, window):
        """Whether the game's own pointer position is inside `window`, which is shown."""
        try:
            if not window or self._g.reads.shown(window) is not True:
                return False
            (x, y, w, h), _ = self._gui.geometry(window)
            cx, cy = self._gui.cursor()
            return x <= cx < x + w and y <= cy < y + h
        except Exception:
            return False

    def _let_go_spot(self, window, inventory, source, target):
        """Right before a drag's let-go: "inventory" or "box" (the window the pointer is over then),
        after moving it back onto the box cell (or else onto the bag cell) if it is over neither;
        None if neither window is shown any more (it lets go where it is: logged)."""
        try:
            if self._over_window(inventory) and self._pointer_on(target, margin=0):
                return "inventory"
            if self._over_window(window):
                return "box"
            for shown_window, cell, where in ((window, source, "box"), (inventory, target, "inventory")):
                if self._g.reads.shown(shown_window) is True:
                    (x, y, w, h), _ = self._gui.geometry(cell)
                    spot = self._to_screen(x + w / 2, y + h / 2)
                    if spot is not None:
                        _unpin()
                        _back_to(W.POINT(int(spot[0]), int(spot[1])))
                        logging.getLogger("equip").warning("quick equip: the drag was moved back onto the %s "
                                                           "before letting go", where)
                        return where
        except Exception:
            logging.getLogger("equip").exception("quick equip: the drag's let-go couldn't be checked")
        logging.getLogger("equip").error("quick equip: neither the box nor the inventory is shown at the let-go")
        return None

    def take_out(self, box, name, box_slot, item):
        """Double-click box `box` (named `name`)'s piece in `box_slot` (which must hold `item`, a
        piece of the set): the game moves it into a free bag slot. Only on that box cell, by the
        game's own account, and never with the pointer inside the inventory window."""
        if item not in self._allowed:
            raise Forbidden(f"item {item} is not a piece of the set; not taking it out")
        if self._box_item(box, box_slot) != item:
            raise Stop(f"box {name}'s slot {box_slot} doesn't hold that piece (any more)")
        window = self.box_window(name) or self.open_box(name, box)
        self.arrange(window)
        source = self._box_cell(window, name, box_slot)
        if self._in_any_inventory(source):
            raise Forbidden("the box cell is inside an inventory window: not clicking there")
        for _ in range(3):
            if not self._onto(source):
                raise Stop("The pointer could not reach the box slot. No item was withdrawn.")
            if not self.hands_off():             # (moved meanwhile: onto it again)
                break
        else:
            raise Stop(KEPT_MOVING)
        if self._in_inventory() or not _within(self._g, window, self._gui.window_at_cursor() or window):
            raise Forbidden("the pointer is over the inventory window, not the box: not clicking")
        if not self._still_on(source):
            raise Stop("The pointer left the box slot. No item was withdrawn.")
        self._pinned_click(2)              # a double click, where the pointer is (the box cell)

    def _close_button(self):
        """The Item Depository List's close button (its title bar's rightmost small button)."""
        lists = self._shown_windows(BOX_LIST_CLASS)
        if not lists:
            return None
        window = lists[0]
        (x, y, w, h), _ = self._gui.geometry(window)
        small = []
        for k in self._g.reads.children(window) or ():
            (kx, ky, kw, kh), _ = self._gui.geometry(k)
            if kw == kh and 8 <= kw <= 20 and ky - y <= 8 and x + w - (kx + kw) <= 8 and \
                    self._g.reads.shown(k) is True:
                small.append((kx, k))
        return max(small)[1] if small else None

    def close_depository(self):
        """The Item Depository closed: its list's Close All first, then (if the list still shows)
        one click on the list's ×; True once it (and the boxes) are gone."""
        try:
            if self.close_all() and not self.depository_open():
                return True
        except Stop as e:
            logging.getLogger("equip").warning("the item depository's Close All: %s", e)
        lists = self._shown_windows(BOX_LIST_CLASS)
        if lists:
            try:
                self.arrange(lists[0])           # (nothing over its ×)
            except NoRoom:
                pass
        button = self._close_button()
        if button is None:
            return False
        if self._in_any_inventory(button):
            raise Forbidden("that button is in an inventory window: not clicking it")
        self._click(button)
        end = time.monotonic() + 3
        while time.monotonic() < end:
            if not self.depository_open():
                return True
            time.sleep(0.1)
        return False


# ---------------------------------------------------------------- UI Fixer: the boxes' names and colors

# A box window's bottom row: Take Out | Settings | Close (BOX_BUTTON_CLASS). Settings opens the
# box's Depository Window Settings: its Depository Name box, the Window Color's R, G and B sliders
# (top to bottom), and Save | Reset | Close. (Read 2026-12-07.)
SETTINGS_WINDOW_CLASS = 0x173DB8C
SETTINGS_TITLE = "Depository Window Settings"
NAME_BOX_CLASS = 0x174FF9C
NAME_TEXT_AT = 0x138                    # the name box's text (as a label's: +0x1C, u32 length, UTF-16)
NAME_FOCUSED_AT = 0x2C8                 # 1 while the name box has the text cursor (2026-12-07: 0, 1 after
                                        # a click in it, 0 again after a click on the window's title)
SLIDER_CLASS, SLIDER_KNOB_CLASS = 0x175199C, 0x1709CFC
SLIDER_AT = 0x148                       # a slider's value, 0.0 to 1.0 (float)
BOX_SETTINGS_BUTTON = "Settings"        # the only box window button ever clicked (never Take Out)
SETTINGS_BUTTONS = ("Save", "Close")    # the only Settings window buttons ever clicked (never Reset)
NAME_MOST = 32                          # letters a name may have
SETTINGS_WAIT = 3.0                     # seconds for the Settings window to open or close
TYPE_GAP = 0.025                        # seconds between keys
SAVE_CLOSES = 0.4                       # seconds a Save may take to close the Settings window by itself
SCAN_GAP = 0.6                          # seconds between full looks for a Settings window not seen yet
SLIDER_TRIES = 4                        # clicks on one slider to land on its value
COLOR_SLACK = 1                         # a slider this close is on its value (180 pixels for 256 values)
# The keys typing may press, and only while the name box has the text cursor: Ctrl+A to pick the
# old name (typing replaces it), the letters of the name, Shift for capitals, End and Backspace to
# clear it where Ctrl+A didn't. Never Enter, Escape or any other.
VK_SHIFT, VK_END, VK_BACK, VK_CONTROL, VK_A = 0x10, 0x23, 0x08, 0x11, 0x41
TYPING_VK = frozenset({VK_END, VK_BACK, 0x20, *range(0x30, 0x3A), *range(0x41, 0x5B), *range(0xBA, 0xC1),
                       *range(0xDB, 0xE0), 0xE2})     # (space, digits, letters, the punctuation keys)


class FixerGame(ReadOnlyGame):
    """The UI Fixer's Game: reading, and getting ready for input (its clicks and keys are
    FixerInput's): never the inventory, never an item."""

    def __getattr__(self, name):
        _check_name(name, GAME_READS | {"begin_command", "_input"}, "Game (UI Fixer)")
        return self._pass(name)


def fixer_input(g, notify=None):
    """The UI Fixer's mouse and keys for the FixerGame `g`, the game in front."""
    if type(g) is not FixerGame:
        raise Forbidden("UI Fixer input must use the UI Fixer game instance")
    game = object.__getattribute__(g, "_game")
    notify = notify or (lambda *a, **k: logging.getLogger("ui fixer").info(" ".join(map(str, a))))
    inp = FixerInput(g, game._input or I.Input(game.m, notify=notify), lambda box, slot: None)
    inp.bring_to_front()
    return inp


def _key(vk, up):
    if not up:
        _guard()                         # (a key's let-go is never refused: nothing stays held)
    scan = ctypes.windll.user32.MapVirtualKeyW(vk, 0)
    flags = 0x0008 | (0x0001 if vk in EXTENDED_VK else 0) | (0x0002 if up else 0)
    event = _KeyEvent(type=1)
    event.ki = _KeyInput(0, scan, flags, 0, 0)
    ctypes.windll.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(_KeyEvent))


def _unicode_key(ch):
    """A letter no key makes on this keyboard layout (★, say): typed as itself (KEYEVENTF_UNICODE)."""
    _guard()
    for up in (0, 0x0002):
        event = _KeyEvent(type=1)
        event.ki = _KeyInput(0, ord(ch), 0x0004 | up, 0, 0)
        ctypes.windll.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(_KeyEvent))
        time.sleep(0.02)


class FixerInput(EquipInput):
    """The UI Fixer's mouse and keys: the Gear Swapper's way to open a box (its row in the Item
    Depository List, then Open) and close it (the list's Close); then in the box's window only its
    Settings button; in the Settings window only its name box, its three color sliders, and Save
    and Close. Keys only into the name box, only while the game says it has the text cursor:
    Ctrl+A, the name's letters, Shift, End, Backspace. Never an item: no box cell, nothing in an inventory
    window, no drag of anything but a depository window's title bar (moved clear, as for a swap)."""

    def allow_items(self, items):
        raise Forbidden("UI Fixer does not move items")

    def swap_in(self, *a, **k):
        raise Forbidden("UI Fixer does not move items")

    def take_out(self, *a, **k):
        raise Forbidden("UI Fixer does not move items")

    def close_all(self):
        raise Forbidden("UI Fixer never selects Close All because that would also close the Item Depository List.")

    def close_depository(self):
        raise Forbidden("UI Fixer keeps the Item Depository List open.")

    def close_boxes(self):
        """Every open box's window closed by its own × (the Item Depository List stays open);
        True once none shows. (One full look through the game's windows, for boxes opened before.)"""
        for window in self._open_boxes(fresh=True):
            self._close_window(window)
        return not self._open_boxes(fresh=True)

    def _open_boxes(self, fresh=False):
        """The open boxes' windows, from the last look through the game's windows (SCAN_FOR): the
        UI Fixer opens one box at a time and closes it itself, so no fresh look each time (half a
        second each)."""
        inventories = self._inventories()
        return [w for w in self._shown_windows(BOX_WINDOW_CLASS, fresh=fresh) if w not in inventories]

    def box_window(self, name):
        """The shown window of the box named `name`, or None: from the last look through the
        game's windows, and a fresh look at most every SCAN_GAP seconds (not each check)."""
        if name in ("", "Inventory"):
            raise Forbidden(f"{name!r} is not a depository box's name")
        w = next((w for w in self._shown_windows(BOX_WINDOW_CLASS) if name in self._titles(w)), None)
        if w is not None or time.monotonic() - self.__dict__.get("_fresh_at", 0.0) < SCAN_GAP:
            return w
        self.__dict__["_fresh_at"] = time.monotonic()
        return next((w for w in self._shown_windows(BOX_WINDOW_CLASS, fresh=True) if name in self._titles(w)), None)

    def close_box_window(self, window):
        """The box's window closed by its own × (the list stays open, as it is); True once it's gone."""
        self._close_window(window)
        return self._g.reads.shown(window) is not True

    # ------------------------------------------------------------ the windows

    def _text(self, control, at):
        try:
            text = self._g.m.ptr(self._g.m.ptr(control + at) + 0x1C)
            size = self._g.m.u32(text)
            if 0 <= size <= 64:
                return self._g.m.read(text + 4, 2 * size).decode("utf-16-le", "replace") if size else ""
        except Exception:
            pass
        return None

    def _parts(self, window, cls, depth=3):
        """`window`'s shown controls of class `cls`, `depth` levels down at most, top to bottom."""
        found, level = [], [window]
        for _ in range(depth):
            level = [k for o in level for k in (self._g.reads.children(o) or ())]
            found += [k for k in level if _is(self._gui, k, cls) and self._g.reads.shown(k) is True]
        return sorted(found, key=lambda k: self._gui.geometry(k)[0][1])

    def _button(self, window, caption, allowed):
        if caption not in allowed:
            raise Forbidden(f"the {caption!r} button is never clicked")
        return next((b for b in self._parts(window, BOX_BUTTON_CLASS) if self._caption(b) == caption), None)

    def _is_settings(self, w):
        return bool(w) and self._g.reads.shown(w) is True and _is(self._gui, w, SETTINGS_WINDOW_CLASS) and \
            any(self._titles_of(k) == [SETTINGS_TITLE] for k in self._g.reads.children(w) or ())

    def settings_window(self, look=True):
        """The shown Depository Window Settings, or None. The game keeps the same window for every
        box: the one seen before is checked first; all the game's windows are looked through
        (half a second) only if it isn't shown, and with `look` off not at all."""
        known = self.__dict__.get("_settings_seen")
        if self._is_settings(known):
            return known
        if not look:
            return None
        for w in self._shown_windows(SETTINGS_WINDOW_CLASS):
            if self._is_settings(w):
                self.__dict__["_settings_seen"] = w
                return w
        return None

    def _name_box(self, window):
        boxes = self._parts(window, NAME_BOX_CLASS)
        if len(boxes) != 1:
            raise Stop("the Settings window's name box isn't there")
        return boxes[0]

    def _sliders(self, window):
        sliders = self._parts(window, SLIDER_CLASS, depth=1)
        if len(sliders) != 3:
            raise Stop(f"the Settings window shows {len(sliders)} color sliders, not 3")
        return sliders

    def read_settings(self, window):
        """(name, [r, g, b]) the Settings window `window` shows now (each 0 to 255)."""
        import struct
        name = self._text(self._name_box(window), NAME_TEXT_AT)
        if name is None:
            raise Stop("the Settings window's name can't be read")
        rgb = [round(255 * min(1.0, max(0.0, struct.unpack("<f", self._g.m.read(s + SLIDER_AT, 4))[0])))
               for s in self._sliders(window)]
        return name, rgb

    def open_settings(self, box_window):
        """One click on the box window's Settings button; the Settings window, once it shows."""
        if box_window in self._inventories() or "Inventory" in self._titles(box_window):
            raise Forbidden("that is an inventory window: not clicking in it")
        button = self._button(box_window, BOX_SETTINGS_BUTTON, (BOX_SETTINGS_BUTTON,))
        if button is None:
            raise Stop("the box's window has no Settings button")
        self.arrange(box_window)
        self._click(button)
        end = time.monotonic() + SETTINGS_WAIT
        looked = time.monotonic()
        while time.monotonic() < end:
            full = time.monotonic() - looked >= SCAN_GAP
            w = self.settings_window(look=full)
            if full:
                looked = time.monotonic()
            if w is not None:
                return w
            time.sleep(0.05)
        raise Stop("the box's Settings window didn't open")

    def press_settings_button(self, window, caption):
        """One click on the Settings window's Save or Close (never Reset)."""
        button = self._button(window, caption, SETTINGS_BUTTONS)
        if button is None:
            raise Stop(f"the Settings window's {caption} button isn't there")
        self._click(button)

    def close_settings(self, window):
        """The Settings window closed: by itself (a Save with a new name closes it, 2026-12-07:
        its buttons go first), else by its Close button. True once it's gone."""
        start = time.monotonic()
        pressed = False
        while time.monotonic() - start < SETTINGS_WAIT:
            if self._g.reads.shown(window) is not True:
                return True
            if not pressed and time.monotonic() - start >= SAVE_CLOSES:
                button = self._button(window, "Close", SETTINGS_BUTTONS)
                if button is not None:
                    self._click(button)
                    pressed = True
            time.sleep(0.05)
        return False

    # ------------------------------------------------------------ the name

    def _focused(self, box):
        try:
            return self._g.m.u32(box + NAME_FOCUSED_AT) == 1 and self._g.reads.shown(box) is True
        except Exception:
            return False

    def _ready_to_type(self, box):
        if not self._in_front():
            raise Stop("the game window isn't in front any more: the name wasn't changed")
        if user_active():
            raise Stop("you moved the mouse while it typed: the name wasn't changed")
        if not self._focused(box):
            raise Stop("the name box lost the text cursor: the name wasn't changed")

    def _press(self, box, vk, shift=False):
        """One key, only while the name box has the text cursor and the player isn't using the
        mouse; Stop otherwise (no key goes to the game)."""
        if vk not in TYPING_VK:
            raise Forbidden(f"key {vk:#x} is never pressed")
        self._ready_to_type(box)
        if shift:
            _key(VK_SHIFT, False)
        try:
            _key(vk, False)
            time.sleep(0.02)
            _key(vk, True)
        finally:
            if shift:
                _key(VK_SHIFT, True)
        time.sleep(TYPE_GAP)

    def _type_letter(self, box, ch):
        if not ch.isprintable() or ch in "\r\n\t":
            raise Forbidden(f"{ch!r} is never typed")
        code = ctypes.windll.user32.VkKeyScanW(ord(ch))
        if code == -1 or code & 0xFF00 & ~0x0100:        # (no key, or one needing Ctrl or Alt)
            self._ready_to_type(box)
            _unicode_key(ch)
            time.sleep(TYPE_GAP)
        else:
            self._press(box, code & 0xFF, shift=bool(code & 0x0100))

    def set_name(self, window, name):
        """The Settings window's name box cleared and `name` typed into it (not saved yet); Stop if
        the box then doesn't say exactly `name`."""
        if not name or len(name) > NAME_MOST or not name.isprintable():
            raise Forbidden(f"{name!r} isn't a name to type")
        box = self._name_box(window)
        self._click(box)
        end = time.monotonic() + HOVER_WAIT
        while not self._focused(box):
            if time.monotonic() > end:
                raise Stop("the name box didn't take the text cursor: the name wasn't changed")
            time.sleep(0.05)
        self._select_all(box)                    # (the old name picked: typing replaces it)
        for ch in name:
            self._type_letter(box, ch)
        if self._typed(box, name):
            return
        # Ctrl+A didn't pick it all: cleared letter by letter, and typed again
        self._press(box, VK_END)
        for _ in range(len(self._text(box, NAME_TEXT_AT) or "") + 2):
            self._press(box, VK_BACK)
        if self._text(box, NAME_TEXT_AT):
            raise Stop("the name box didn't clear: the name wasn't changed")
        for ch in name:
            self._type_letter(box, ch)
        if not self._typed(box, name):
            got = self._text(box, NAME_TEXT_AT)
            raise Stop(f"the game took {got!r}, not {name!r} (too long for it?): not saved")

    def _typed(self, box, name, seconds=0.5):
        end = time.monotonic() + seconds
        while self._text(box, NAME_TEXT_AT) != name:
            if time.monotonic() > end:
                return False
            time.sleep(0.03)
        return True

    def _select_all(self, box):
        """Ctrl+A in the name box (only while it has the text cursor): its whole name picked."""
        self.hands_off()                         # (the player's hand off the mouse first)
        self._ready_to_type(box)
        _key(VK_CONTROL, False)
        try:
            _key(VK_A, False)
            time.sleep(0.02)
            _key(VK_A, True)
        finally:
            _key(VK_CONTROL, True)
        time.sleep(TYPE_GAP)

    # ------------------------------------------------------------ the colors

    def set_color(self, window, rgb):
        """The Settings window's R, G and B sliders each clicked where its value is (not saved
        yet; each within COLOR_SLACK); the [r, g, b] they then show."""
        import struct
        sliders = self._sliders(window)
        for slider, value in zip(sliders, rgb):
            value = max(0, min(255, int(value)))
            (x, y, w, h), _ = self._gui.geometry(slider)
            knobs = self._parts(slider, SLIDER_KNOB_CLASS, depth=1)
            knob = self._gui.geometry(knobs[0])[0][2] if knobs else 11
            span = max(1, w - knob)
            nudge = 0
            for _ in range(SLIDER_TRIES):
                now = round(255 * struct.unpack("<f", self._g.m.read(slider + SLIDER_AT, 4))[0])
                if abs(now - value) <= COLOR_SLACK:
                    break
                px = x + knob / 2 + span * value / 255 + nudge
                px = max(x + 1, min(x + w - 2, px))
                py = y + h / 2
                if not _inside_rect((x, y, w, h), px, py):
                    raise Forbidden("that point isn't on the slider: not clicking")
                if not self._glide_point(px, py):
                    raise Stop("the pointer didn't get onto the color slider")
                if self._in_inventory() or self._gui.window_at_cursor() != window:
                    raise Forbidden("the pointer isn't on the Settings window: not clicking")
                self._pinned_click(1)
                time.sleep(0.15)
                after = round(255 * struct.unpack("<f", self._g.m.read(slider + SLIDER_AT, 4))[0])
                nudge += (value - after) * span / 255 if after != value else 0
        return self.read_settings(window)[1]


class FixerReader(FixerInput):
    """The UI Fixer's reading only (Read from the game): the list's names, the Settings window
    and what it shows. No pointer move, no click, no key."""

    def __init__(self, g):
        if type(g) is not FixerGame:
            raise Forbidden("UI Fixer read access must use the UI Fixer game instance")
        self._g, self._inp, self._box_item = g, None, (lambda box, slot: None)
        self._gui = I.Gui(g.m)
        self._allowed, self._hwnd, self.list_needed = frozenset(), None, False
        self.notify, self.stop, self._scan = None, (lambda: False), (0.0, {})

    def __getattr__(self, name):
        raise Forbidden(f"the UI Fixer's reading can't {name}")

    def _no(self, *a, **k):
        raise Forbidden("UI Fixer read access does not move the pointer, click, or send key presses.")

    _click = _pinned_click = _move_to = _glide = _glide_point = _drag_window = _press = _type_letter = _no
    _select_all = _no
    open_settings = set_name = set_color = press_settings_button = close_settings = _no
    open_box = open_box_at = close_open_box = close_all = close_depository = close_boxes = arrange = _no
    close_box_window = _no


# ---------------------------------------------------------------- Restock (a separate program)
# CLEAR-B Restock buys one item, round after round, from a vendor's Buy list that the player
# opened (talked to the vendor, picked Buy, clicked the item). It never talks to anyone and never
# picks a menu choice, so no other choice of a vendor's can ever be reached. Its clicks, all
# single left clicks:
#   - on the Buy list's own Buy button (captioned exactly "Buy", the leftmost of its row), in the
#     very Buy list the player picked the item in: it opens the amount window for the next round;
#   - on an entry of that Buy list, the very one the player clicked (only to select it again,
#     should the Buy button be greyed out);
#   - on the amount window's keys (its keypad) and its Confirm and Close buttons (AMOUNT_CLASS),
#     and only while that window shows the item picked, its two buttons are captioned exactly
#     "Confirm" | "Close", AND the Buy list it was opened from is still open with its own row of
#     buttons exactly Buy | Preview | Send Present | View Inventory | Details | Close (a vendor's
#     Buy list, nothing else: the game uses the amount window elsewhere too).
# No keys, no drags, no held buttons, nothing in the inventory window.

RESTOCK_GAME_READS = GAME_READS | {"inventory_slots"}
RESTOCK_ENTRY_CLASS = 0x174FB54        # an entry of the Buy list
RESTOCK_KEY_CLASS = 0x174F7AC          # the amount window's keys (7 8 9 Max / 4 5 6 Back / 1 2 3 Clear / 0 00)
RESTOCK_BUTTON_CLASS = 0x174C20C       # its two text buttons
RESTOCK_BUTTONS = ("Confirm", "Close")                  # their exact captions, left to right
RESTOCK_LIST_BUTTONS = ("Buy", "Preview", "Send Present", "View Inventory", "Details", "Close")   # the Buy list's
BUTTON_CAPTION_AT = 0x110              # a text button's caption (-> +0x1C: u32 length, then UTF-16)
RESTOCK_MOST = 4000                    # the most one Buy takes (the amount window's limit)


def button_caption(g, button):
    """A text button's caption ("Confirm", "Close", ...: the spaces around it left out), or ""."""
    try:
        text = g.m.ptr(g.m.ptr(button + BUTTON_CAPTION_AT) + 0x1C)
        size = g.m.u32(text)
        if 0 < size <= 32:
            return g.m.read(text + 4, 2 * size).decode("utf-16-le", "replace").strip()
    except Exception:
        pass
    return ""


def buttons_in(g, gui, window, depth=3):
    """The shown text buttons in `window` (to `depth` levels in)."""
    found, level = [], [window]
    for _ in range(depth):
        level = [k for o in level for k in (g.reads.children(o) or ())]
        found += [k for k in level if _is(gui, k, RESTOCK_BUTTON_CLASS) and g.reads.shown(k) is True
                  and "(hidden)" not in describe(gui, k)]
    return found


def captions_in(g, gui, window, depth=3):
    """The captions of the shown text buttons in `window` (to `depth` levels in), left to right."""
    found = sorted(buttons_in(g, gui, window, depth), key=lambda b: gui.geometry(b)[0][0])
    return tuple(button_caption(g, b) for b in found)


def is_buy_list(g, gui, window):
    """Whether `window` is a shown vendor's Buy list (its class, and its own row of buttons)."""
    return (bool(window) and _is(gui, window, VENDOR_CLASS) and g.reads.shown(window) is True
            and captions_in(g, gui, window) == RESTOCK_LIST_BUTTONS)


class RestockGame(ReadOnlyGame):
    """Restock's Game: reading only (its clicks are RestockInput's)."""

    def __getattr__(self, name):
        _check_name(name, RESTOCK_GAME_READS, "Game (restock)")
        return self._pass(name)


def restock_input(g, item, notify=None):
    """Restock's mouse for the RestockGame `g`, for buying `item` only, with the game in front."""
    if type(g) is not RestockGame:
        raise Forbidden("Restock's mouse needs Restock's Game")
    game = object.__getattribute__(g, "_game")
    inp = RestockInput(g, game._input or I.Input(game.m, notify=notify), item)
    if notify is not None:
        inp._inp.notify = notify               # (what it says while it waits, e.g. for the game in front)
    inp.bring_to_front()
    return inp


class RestockInput:
    """The bundle's Input, for Restock: single left clicks on one Buy list entry, and on the
    amount window's keys and its Confirm and Close buttons while it shows the item picked (and
    the Buy list is open)."""

    def __init__(self, g, inp, item, gui=None):
        if type(item) is not int or item <= 0:
            raise Forbidden(f"{item!r} isn't an item to buy")
        self._g, self._item = g, item
        self._gui = gui or I.Gui(g.m)
        self._inp = _gate(g, inp, self._gui)
        self._vendor = self._entry = None       # the Buy list and the entry the player clicked

    def __getattr__(self, name):
        _check_name(name, INPUT_ALLOWED, "Input")
        return getattr(self._inp, name)

    def _shown(self, obj):
        return bool(obj) and self._g.reads.shown(obj) is True and "(hidden)" not in describe(self._gui, obj)

    def _not_on_inventory(self, control):
        if shown(self._g, INVENTORY_WINDOW) and _inside(self._g, control, INVENTORY_WINDOW):
            raise Forbidden("clicks on the inventory window are not allowed")

    def remember(self, vendor, entry):
        """The Buy list `vendor` and its entry `entry` the player clicked to open the amount window
        (the only entry ever clicked)."""
        if not self._shown(vendor) or not is_buy_list(self._g, self._gui, vendor):
            raise Forbidden("that isn't a shown Buy list")
        if not _is(self._gui, entry, RESTOCK_ENTRY_CLASS) or not _within(self._g, vendor, entry):
            raise Forbidden("that isn't an entry of the Buy list")
        self._vendor, self._entry = vendor, entry

    def amount_buttons(self, amount):
        """(Confirm, Close) of the amount window `amount`, or Forbidden unless it is shown, shows
        the item picked, its buttons are captioned exactly Confirm | Close, and the Buy list the
        item was picked in is still open (remember)."""
        vendor = self._vendor
        if vendor is None or not self._shown(vendor) or not is_buy_list(self._g, self._gui, vendor):
            raise Forbidden("the Buy list the item was picked in isn't open: not clicking in the amount window")
        if not _is(self._gui, amount, AMOUNT_CLASS) or not self._shown(amount):
            raise Forbidden("that isn't a shown amount window")
        if self._g.m.u32(amount + AMOUNT_ITEM_AT) != self._item:
            raise Forbidden("the amount window doesn't show the item picked: not clicking in it")
        buttons = sorted(buttons_in(self._g, self._gui, amount), key=lambda b: self._gui.geometry(b)[0][0])
        if tuple(button_caption(self._g, b) for b in buttons) != RESTOCK_BUTTONS:
            raise Forbidden("the amount window's buttons aren't exactly Confirm | Close: not clicking in it")
        return buttons[0], buttons[1]

    def click_entry(self, x, y):
        """One left click at (x, y) on the entry the player clicked (remember), in its Buy list."""
        vendor, entry = self._vendor, self._entry
        if vendor is None or not self._shown(vendor) or not is_buy_list(self._g, self._gui, vendor):
            raise Forbidden("the Buy list the item was picked in isn't open")
        if not _is(self._gui, entry, RESTOCK_ENTRY_CLASS) or not _within(self._g, vendor, entry):
            raise Forbidden("the entry picked isn't in the Buy list any more")
        self._not_on_inventory(entry)
        (cx, cy, w, h), _ = self._gui.geometry(entry)
        if not (cx <= x < cx + w and cy <= y < cy + h):
            raise Forbidden(f"({x}, {y}) is not on the entry picked")
        over = lambda *_: bool(self._gui.hovered()) and _within(self._g, entry, self._gui.hovered())
        return self._inp.click_at(x, y, over, what="the item in the Buy list")

    def press_list_buy(self):
        """The Buy list's own Buy button (it opens the amount window for the item selected). False
        if it is greyed out (nothing selected)."""
        vendor = self._vendor
        if vendor is None or not self._shown(vendor) or not is_buy_list(self._g, self._gui, vendor):
            raise Forbidden("the Buy list the item was picked in isn't open")
        buttons = sorted(buttons_in(self._g, self._gui, vendor), key=lambda b: self._gui.geometry(b)[0][0])
        buy = buttons[0]
        if button_caption(self._g, buy) != RESTOCK_LIST_BUTTONS[0]:
            raise Forbidden("the Buy list's first button isn't Buy: not clicking it")
        if "(greyed out)" in describe(self._gui, buy):
            return False
        self._not_on_inventory(buy)
        self._inp.click_control(buy, what="Buy")
        return True

    def tap_key(self, key, amount, what):
        """One of the amount window's keys."""
        self.amount_buttons(amount)
        if not _is(self._gui, key, RESTOCK_KEY_CLASS) or not _within(self._g, amount, key):
            raise Forbidden("that isn't a key of the amount window")
        self._not_on_inventory(key)
        return self._inp.click_control(key, what=what)

    def press_confirm(self, amount, what):
        confirm, _ = self.amount_buttons(amount)
        self._not_on_inventory(confirm)
        return self._inp.click_control(confirm, what=what)

    def press_close(self, amount):
        _, close = self.amount_buttons(amount)
        self._not_on_inventory(close)
        return self._inp.click_control(close, what="Close")

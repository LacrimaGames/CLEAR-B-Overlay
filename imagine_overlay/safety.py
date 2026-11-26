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

Anything else raises Forbidden before it reaches the game. tests/test_overlay.py checks these
wrappers, and that no code in the package names the bundle's drop or discard actions.
"""
import re

from .repair.bot import Stop, shown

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
    root = shown(g, window)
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


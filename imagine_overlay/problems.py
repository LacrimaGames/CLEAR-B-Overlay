"""When a feature stops: what went wrong and how to fix it.

Every feature still says it in its own place (under its button, its page's status line, the gear
sets bar's strip); this adds a popup over the game with the same, in plain words, and one thing
to do about it (Problems.show). The texts come from the feature's own stop (its message: what the
code found) through a catalogue per feature (RULES); what it doesn't name falls into a kind
(KINDS: the mouse moved, the game was slow, a safety check refused, the game was loading) with
that kind's fix. One popup per run, however many pieces failed for the same reason; it stays
above the game until OK. None when you stopped it yourself, or when a run ended as it should.
The popup (card) says what came of it in a headline ("Farm set: 3 of 4 pieces on"), each item that
failed by name with one plain sentence, and a "What to do" box; the code's own words stay in the
log. Every error window of the app uses the same card (error(), the item-loss guard's).
Some reasons come with a button that does the fix (ACTIONS: the Gear Swapper's piece moved to
another box: Scan depository), when the feature offers it (show's `actions`).
"""
import logging
import re
import tkinter as tk
from dataclasses import dataclass
from tkinter import ttk

from . import popups, safety as S, theme as T
from .winutil import at_game_top, stay_on_top

log = logging.getLogger("problems")

FEATURES = {"gear": "Gear Swapper", "setup": "Depository Setup", "repair": "Repair All", "kits": "Repair Kits",
            "mixing": "Auto Mixing", "recipe": "Add a recipe", "teleport": "Teleporter", "store": "Store in Tank",
            "fixer": "UI Fixer"}
AGAIN = {"gear": "select the set again", "setup": "select Setup again", "repair": "select Repair All again",
         "kits": "use the kits again", "mixing": "select Start again", "recipe": "test it again",
         "teleport": "select the destination again", "store": "select Store again", "fixer": "select Fix Names and "
                                                                                     "Colours again"}
# the headline when the feature doesn't say what came of it
HEADLINES = {"gear": "The gear set could not be equipped", "setup": "The depository scan was interrupted",
             "repair": "Repair All stopped", "kits": "The Repair Kits could not be used", "mixing": "Auto Mixing stopped",
             "recipe": "The recipe could not be added", "teleport": "The warp failed",
             "store": "Storing in the Material Tank stopped", "fixer": "The UI Fixer stopped"}
MOST_SHOWN = 3                  # reasons in one popup (a run's others: in the feature's own place)
SETTING = "problem_popups"      # the app setting that turns the popups off (on at first)
SETTING_SECTION = "When a feature stops"
SETTING_TEXT = "Show an in-game warning when an automation fails, explaining the cause and how to resolve it."
DONT_SHOW = "Don’t show these warnings"
TURNED_OFF = f"Warnings are turned off. You can turn them back on under Settings → {SETTING_SECTION}."
TODO = "What to do"
ORANGE = "#f0a54a"
WIDTH = 420                     # the card's text width


@dataclass(frozen=True)
class Explained:
    what: str                   # what went wrong, in plain words
    fix: str                    # the one thing to do about it
    kind: str = "game"          # game (yours to fix there), mouse, slow, safety, loading, other
    action: str = ""            # a button that does the fix (ACTIONS), if the feature offers it
    no_action: str = ""         # the fix when it doesn't (the button can't help now)


# a fix the popup can do with a button: {action: the button's text}
SCAN = "scan"
ACTIONS = {SCAN: "Scan Depository"}
SCAN_FIX = ("Select Scan Depository to open each box once and refresh item locations. The app will then equip "
            "the selected set.")

# (feature, or None for any; the stop's message, searched; what; fix[; action, fix without it]) -
# "{again}" is the feature's own "start it again" (AGAIN), "{box}" etc. the pattern's named parts
RULES = [
    # a vendor's, a stall's, the Bazaar Post's or the trade window open (safety.HANDOVER_TEXT)
    (None, (r"(?P<what>A conversation with an NPC|A vendor's or a bazaar stall's window|The Bazaar Post|"
            r"The trade window) is open in the game: close it first"),
     "{what} was open in the game. The app never double-clicks an item while one is open, so nothing was "
     "clicked.",
     "Close that window in the game (or end the conversation), then {again}."),
    # keys and clicks only with the game in front (safety.NOT_IN_FRONT)
    (None, r"game window isn't in front",
     "The game window was not in front (another window was selected, or the game was minimized), so the app "
     "stopped before clicking or typing.",
     "Keep the game in front until the operation finishes, then {again}."),
    # a drag's let-go with neither window left to let go over
    (None, r"inventory and the box closed during the drag",
     "The inventory and the depository box were both closed while an item was being moved.",
     "Check the game: if it asks whether to throw the item away, select No. Then open the Item Depository and "
     "{again}."),
    (None, r"pointer left the (?P<thing>depository button|box slot)",
     "The pointer moved off the {thing} just before the click, so the app did not click.",
     "Do not move the mouse until the operation finishes, then {again}."),
    # the depository's windows (Gear Swapper, Depository Setup)
    (("gear", "setup", "fixer"), r"title bar is (covered|obscured)",
     "Another window (usually your inventory) is covering the depository window’s title bar, so the app cannot "
     "move it.",
     "Move the box or your inventory slightly so the box’s title bar is visible, then {again}."),
    (("gear", "setup", "fixer"), r"can't all fit side by side|cannot all fit side by side",
     ("Your inventory, the Item Depository List, and the depository boxes cannot all fit side by side in the game "
      "window."),
     "Enlarge the game window or close any boxes you do not need, then {again}."),
    (("gear", "setup", "fixer"), r"a window didn't move|window could not be moved",
     "The app tried to move a depository box window, but the window did not move.",
     "Move the box manually so it no longer overlaps your inventory, then {again}."),
    (None, r"Item Depository List (isn't open|first|closed)|open the Item Depository List",
     "The Item Depository List is not open.",
     "Talk to the Item Depository NPC or use Remote Item Depository to open the list, then {again}."),
    (None, r"Open button isn't there|Close button isn't there",
     "A button on the Item Depository List is not visible. Another window may be covering it.",
     "Make sure the entire Item Depository List is visible, then {again}."),
    (None, r"box (?P<box>.+?) didn't open",
     "Box {box} did not open.",
     "Open box {box} manually from the Item Depository List, then {again}."),
    (None, r"box (?P<box>.+?) isn't in the Item Depository List",
     "The Item Depository List does not contain a box named “{box}.” Was it renamed?",
     "Open the Item Depository List once so the app can read the box names, then {again}."),
    (None, r"Item Depository List shows \d+ boxes",
     "The Item Depository List is not showing all 10 boxes.",
     "Move the list fully inside the game window, then {again}."),
    (None, r"doesn't show its \d+ slots|cell doesn't show slot",
     "A depository box window does not match the expected layout. Part of it may be hidden.",
     "Move the box fully inside the game window, then {again}."),
    (None, r"no longer in box (?P<box>.+?)\. It may",
     "The item is no longer in box {box}. It may have been moved to another box since the last scan.",
     SCAN_FIX, SCAN,
     "Open the box that now contains the item from the Item Depository List, then {again}."),
    # (a piece of the set found nowhere: the gear swap's own "not found")
    (("gear",), r"not found in your inventory, depository, or bazaar",
     "Item not found in your inventory, depository, or bazaar. It may have been moved to another box since the "
     "last scan.",
     SCAN_FIX, SCAN,
     "All depository boxes have been scanned during this session, but the item was not found. Check whether "
     "another character has it."),
    (("gear",), r"listed in your bazaar\. Remove it",
     "This item is listed in your bazaar and cannot be equipped.",
     "Remove the item from your Bazaar Post, then {again}."),
    (("gear",), r"no free inventory slot",
     "Your inventory has no free slot, so the item could not be withdrawn from the depository.",
     "Free up one inventory slot, then {again}."),
    (("gear",), r"not in your bag or bazaar|Not found in your inventory or bazaar",
     "Item not found. The app has not scanned your depository boxes yet.",
     SCAN_FIX, SCAN,
     "Open the box it's in once (in the Item Depository List), then {again}."),
    (None, r"was not moved into your inventory",
     "The item was not moved into your inventory.",
     "Make sure your inventory has a free slot, then {again}."),
    (None, r"open the inventory: the piece",
     "Your inventory is not open.",
     "Open your inventory, then {again}."),
    (None, r"bag can't be read|inventory could not be read|game couldn't be read|can't read your gear",
     "The app could not read your inventory or equipped gear.",
     "Wait a few seconds after changing zones or logging in, then {again}."),
    (None, r"double click isn't reaching the game|game did not receive the double-click",
     "The game did not receive the double-click, so the items were not equipped.",
     ("Check the Windows double-click speed (Mouse settings) and any software that controls the mouse, then "
      "{again}.")),
    (None, r"the game did not equip it",
     "The game did not equip the item.",
     ("Check that you meet the item’s level and class requirements, or double-click it in your inventory to equip "
      "it manually.")),
    (None, r"Item Depository is still open",
     ("The Item Depository is still open, so the gear could not be equipped. The items have been moved to your "
      "inventory."),
     "Close the Item Depository, then {again}."),
    (None, r"conversation with an NPC is still open",
     "A conversation with an NPC (such as the Item Depository) was still open, so the gear could not be put on.",
     "End the conversation, then {again}."),
    (None, r"Item Depository was not opened",
     "The Item Depository was not opened in time, so the items in its boxes could not be taken out.",
     "Talk to the Item Depository NPC (or use Remote Item Depository) when the app asks, then {again}."),
    (None, r"can't tell which boxes the game has",
     "The app could not tell which depository boxes the game has loaded.",
     "Open the Item Depository List once, close it, then {again}."),
    # Repair All and the kits
    (None, r"repair window is not open",
     "The repair window is not open.",
     "Talk to the Repair NPC to open the repair window, then {again}."),
    (None, r"repair window closed during the run",
     "The repair window closed while the operation was running. Any completed repairs have been kept.",
     "Open the repair window again, then {again}."),
    (None, r"(?:reached the cap of|Macca spending limit of) (?P<cap>\S+)",
     "Repair All reached your spending limit of {cap} Macca.",
     "Increase the spending limit under Tools → Repair, or repair the remaining items manually."),
    (None, r"macca did not change|repair may have been refused",
     "The game rejected the repair. You may not have enough Macca.",
     "Check your Macca balance, then {again}."),
    (None, r"no item grid where expected|expected 2 buttons on the repair window|no Confirm and Cancel",
     "The repair window does not match the expected layout.",
     "Move the repair window fully into view, then {again}."),
    (None, r"inventory did not open|inventory window is not open",
     "Your inventory did not open.",
     "Open your inventory, then {again}."),
    (None, r"no kit was used up|server may have refused|no Repair Kit was consumed",
     "The game did not consume the Repair Kit.",
     "Check that the item has lost durability, then {again}."),
    # Auto Mixing and Taurine Drinks
    (None, r"vendor isn't here|vendor is out of range",
     "You are not close enough to the Taurine Drink vendor.",
     "Move closer to the vendor, then {again}."),
    (None, r"not enough macca for",
     "You do not have enough Macca to buy the required Taurine Drinks.",
     "Get more Macca or disable “Buy Taurine Drinks,” then {again}."),
    (None, r"Taurine Drink costs",
     "The Taurine Drink price does not match the expected value. No drinks were purchased.",
     "Check the vendor’s price manually."),
    (None, r"inventory is full",
     "Your inventory is full.",
     "Free up one inventory slot, then {again}."),
    (None, r"Split window shows a stack of",
     "The Split window opened for a different stack than the one the app selected, so it cancelled the split.",
     "Select an empty inventory slot to clear the selection, then {again}."),
    (None, r"the total was .* instead of .*Purchase cancelled",
     "The total price in the amount window was not what the app expected, so nothing was bought.",
     "Check the vendor's price yourself, then {again}."),
    (None, r"vendor window isn't a Buy list|wasn't opened from a vendor's Buy list|aren't exactly Confirm and Close",
     ("The vendor's window did not look like the Taurine Drink vendor's Buy list, so the app clicked nothing "
      "in it."),
     "Close the vendor's window, talk to the Taurine Drink vendor and pick Buy yourself once, then {again}."),
    (None, r"Split button is greyed out|an item is selected already|item is already selected",
     "An item is currently selected in your inventory.",
     "Select an empty inventory slot to clear the current selection, then {again}."),
    (None, r"Item Mix could not be opened",
     "The Item Mix window could not be opened.",
     "Open Item Mix manually from your inventory, close it, then {again}."),
    (None, r"place the (two )?items? in the first (two )?inventory slot",
     "The ingredients are not in the first inventory slots.",
     "Place the two ingredients in the first two inventory slots (top-left), then {again}."),
    (None, r"slot 1 has .*needs",
     "The first inventory slots do not contain enough ingredients for one mix.",
     "Place enough of both ingredients in the first two inventory slots, then {again}."),
    (None, r"no new item was made|test mix seems to have made several",
     "The test mix did not produce exactly one item.",
     "Check the ingredient quantities and make sure these items can be mixed together."),
    # the Teleporter
    (None, r"is not in this character’s destination list",
     "This character has not unlocked that destination.",
     "Unlock the destination in-game first, or select a different one."),
    (None, r"warp confirmation is open",
     "A warp confirmation is already open in the game.",
     "Answer the prompt in-game (Yes or No), then {again}."),
    (None, r"skill hotbar's page|skill hotbar page|switch the skill hotbar|hotbar's (▲|▼|arrows)",
     "The skill bar did not switch to the page containing the Ariadne skill.",
     "Switch the skill bar to that page manually, or check the Ariadne key in Teleporter settings, then {again}."),
    (None, r"inventory window is over the hotbar",
     "Your inventory is covering the skill bar arrows.",
     "Move your inventory so the skill bar arrows are visible, then {again}."),
    (None, r"could not scroll to the destination|list moved after picking",
     "Could not scroll the destination list to the selected location.",
     "{again_cap}. If the issue persists, scroll the list manually once."),
    (None, r"no Ariadne's Thread in the inventory",
     "There is no Ariadne's Thread in your inventory, and no key is set for the Ariadne skill.",
     "Put an Ariadne's Thread in your inventory, or set your Ariadne skill's key under Tools → Teleporter, "
     "then {again}."),
    (None, r"Ariadne’s Thread did not open the destination list",
     "The Ariadne's Thread was used, but the destination list did not open. The Thread may have expired.",
     "Check the Thread in your inventory (use a new one if it has expired), then {again}."),
    (None, r"pressing (?P<key>\S+) did not open the destination list",
     "Pressing {key} did not open the destination list.",
     "Check that the Ariadne skill is on the {key} key of your skill bar (Tools → Teleporter), then {again}."),
    (None, r"pointer isn't over the destination list",
     "The pointer was not over the destination list, so the app did not scroll it.",
     "Do not move the mouse until the warp starts, then {again}."),
    (None, r"buttons were not Cancel and Warp",
     "The Choose Destination window's buttons do not match the expected layout, so the app did not warp.",
     "Close the window, then {again}."),
    (None, r"Windows didn't take the double click|Windows did not register the double-click",
     ("Windows did not register the double-click on this PC. The app will select the destination and press Warp "
      "instead."),
     "{again_cap}."),
    # the UI Fixer
    (None, r"moved the mouse while it typed|lost the text cursor",
     "The mouse moved or the name field lost focus while the text was being entered.",
     "Do not use the mouse or keyboard until the operation finishes, then {again}."),
    (None, r"the game took .* not .*too long",
     "The game truncated the box name.",
     "Enter a shorter name."),
    (None, r"Settings window didn't open|has no Settings button",
     "Could not open the box’s Settings window.",
     "Open that box’s Settings window once manually, close it, then {again}."),
    (None, r"color sliders stopped at",
     "Could not apply the box colour.",
     "{again_cap}."),
]

# the rest of the features' own stops
RULES += [
    (None, r"no longer in the expected inventory slot",
     "The item moved to a different inventory slot while the operation was running.",
     "Do not move items in your inventory while a gear swap is running, then {again}."),
    (None, r"doesn't hold that piece",
     "The item is no longer in the expected slot in the depository box.",
     "Open the box once to refresh its contents, then {again}."),
    (None, r"has no × to close it",
     "The × button of a box window is not visible.",
     "Close the box manually, then {again}."),
    (None, r"cannot split .* from a stack",
     "The stack does not contain enough items for one mix.",
     "Add more of that ingredient to your inventory, then {again}."),
    (None, r"amount window has .* keys|vendor shows no items|first item on the second tab",
     "The Taurine Drink vendor window does not match the expected layout.",
     "Close the vendor window, speak to the vendor manually once, then {again}."),
    (None, r"cost more than the .* macca expected",
     "The drinks cost more than expected. Purchasing has been stopped.",
     "Check your Macca balance and the vendor’s price."),
    (None, r"has no cell in the repair window",
     "Part of the repair window’s item grid is obscured.",
     "Move the repair window fully into view, then {again}."),
    (None, r"confirm popup has no buttons",
     "The Repair Kit confirmation dialog does not match the expected layout.",
     "Close it, then {again}."),
    (None, r"Settings window's name box|Settings window shows .* color sliders|Settings window's name can't|"
           r"Settings window's .* button isn't there",
     "The box Settings window does not match the expected layout.",
     "Close the Settings window, then {again}."),
    (None, r"destination list|the scroll bar was not recognised",
     "The Choose Destination window does not match the expected layout.",
     "Close it, then {again}."),
]

# refused before it started (ready.py's reasons, a greyed-out button's)
RULES += [
    (None, r"Log in with this character first",
     "This character is not logged in.",
     "Log in with this character, then {again}."),
    (None, r"Wait for (?P<other>.+?) (to finish|under way)",
     "Another operation is already running ({other}).",
     "Wait for the current operation to finish, then {again}."),
    (None, re.escape(S.LOSS_STOPPED.split(".")[0]),
     S.LOSS_STOPPED_SHORT,
     "Resolve the prompt in-game, then select OK in the red warning window."),
    (None, r"Configure the hotkey for your Ariadne skill|Set the key your Ariadne skill is on",
     "The Ariadne skill hotkey has not been configured.",
     "Configure it under Tools → Teleporter, then {again}."),
    (None, r"Nothing has lost durability",
     "Nothing has lost durability.",
     "No action is needed."),
]

# what the catalogue doesn't name: by kind (the first that fits)
KINDS = [
    ("mouse", r"moved the mouse|mouse moved|mouse kept|mouse was in use|pointer is held|button stayed held",
     "The mouse moved or another window obscured the control being clicked.",
     "Do not move the mouse until the operation finishes, then {again}."),
    ("loading", r"loading screen|was loading|game closed|client has exited",
     "The game was still loading or had closed.",
     "Wait until the game has finished loading, then {again}."),
    ("slow", r"timed out|did not respond in time|didn't open|did not open|didn't close|did not close|opened no|no confirm popup|"
             r"didn't (move|turn|come|get onto|take|clear)|stayed open|click not taken|didn't take a click|"
             r"could not reach|could not be moved|did not register a click|did not accept",
     "The game did not respond in time. This may be caused by lag.",
     "{again_cap}. If the issue persists, perform this step manually once."),
]
SAFETY = ("The app blocked a click because the target did not pass its safety checks. Nothing was clicked.",
          ("{again_cap}. If the issue persists, send a Debug Report from Settings → Debug Report so it can be "
           "investigated."))
OTHER = ("An unexpected error occurred.",
         ("{again_cap}. If the issue persists, send a Debug Report from Settings → Debug Report so it can be "
          "investigated."))
SAFETY_TEXT = re.compile(r"not allowed|is never (clicked|pressed|typed)|[:;] not (clicking|pressing|using|taking|"
                         r"selecting|equipping|storing|answering|warping|buying|splitting|scrolling|closing)|"
                         r"(is not|isn't) shown|is not inside|not on the (control|scroll bar|entry)|"
                         r"are only allowed on|is not (a|one of)|isn't (a|an) |there is no box|never selects|"
                         r"keeps the Item Depository List open|read access does not|reading can't|"
                         r"isn't (open|in the Buy list)|not a piece of the set|"
                         r"needs .*'s Game|moves no items|isn't a name to type|can't be changed|"
                         # (the same, as the texts say it since 1.22.0)
                         r"Purchase cancelled|must use the .* game instance|does not move items|cannot be modified|"
                         r"No buttons? (were|was) (clicked|pressed)|prompt was not answered", re.I)


def _fill(text, feature, groups):
    again = AGAIN.get(feature, "start it again")
    return text.format(again=again, again_cap=again[:1].upper() + again[1:], **groups)


def explain(feature, message, error=None):
    """Explained (what went wrong, how to fix it) of a feature's stop `message` (its exception
    `error`, if known: a refused click says so by its type)."""
    text = str(message or "")
    for features, pattern, what, fix, *action in RULES:
        if features is not None and feature not in features:
            continue
        found = re.search(pattern, text, re.I)
        if found:
            groups = {k: v.strip() for k, v in found.groupdict().items() if v}
            action, no_action = (action + ["", ""])[:2]
            return Explained(_fill(what, feature, groups), _fill(fix, feature, groups), action=action,
                             no_action=_fill(no_action, feature, groups) if no_action else "")
    for kind, pattern, what, fix in KINDS:
        if re.search(pattern, text, re.I):
            return Explained(what, _fill(fix, feature, {}), kind)
    if isinstance(error, S.Forbidden) and not isinstance(error, S.ItemsAtRisk) or SAFETY_TEXT.search(text):
        return Explained(SAFETY[0], _fill(SAFETY[1], feature, {}), "safety")
    return Explained(OTHER[0], _fill(OTHER[1], feature, {}), "other")


def _sentence(text):
    text = str(text or "").strip()
    return text[:1].upper() + text[1:] if text else ""


def card(app, headline, sub="", items=(), todo=(), color=ORANGE, buttons=(("OK", None, True),), check=None,
         client=None, more=0, title="CLEAR-B Overlay", on_close=None):
    """An error window in the app's look: a coloured bar, a ⚠ with the `headline` (what came of
    it) and `sub` (the feature, the character), `items` [(name or "", a plain sentence)] (the
    name in bold above it), a "What to do" box with the `todo` lines, `check` (its text, and what
    ticking it does: on -> a note to show, or None), `buttons` [(text, what it does (None:
    close), the main one)] left to right. Over the top of `client`'s game window (else the
    screen's), above the game until closed. `on_close`: what the × and Escape do (else close).
    Returns the window; its `note` is a label under the box for a later line."""
    win = tk.Toplevel(app.root)
    win.title(title)
    win.configure(bg=T.CARD)
    win.resizable(False, False)
    win.attributes("-topmost", True)
    T.dark_title_bar(win)
    close = on_close or (lambda: _destroy(win))
    tk.Frame(win, bg=color, height=4).pack(fill="x")
    head = tk.Frame(win, bg=T.CARD)
    head.pack(fill="x", padx=18, pady=(14, 0))
    T.label(head, "⚠", fg=color, font=(T.FONT_TITLE[0], 20)).pack(side="left", anchor="n", padx=(0, 10))
    titles = tk.Frame(head, bg=T.CARD)
    titles.pack(side="left", fill="x", expand=True)
    T.label(titles, headline, fg=color, font=T.FONT_TITLE, wraplength=WIDTH - 40, justify="left").pack(anchor="w")
    if sub:
        T.label(titles, sub, fg=T.MUTED, font=T.FONT_SMALL).pack(anchor="w")
    if items:
        body = tk.Frame(win, bg=T.CARD)
        body.pack(fill="x", padx=18, pady=(12, 0))
        for name, text in items:
            if name:
                T.label(body, name, font=T.FONT_BOLD, wraplength=WIDTH, justify="left").pack(anchor="w")
            T.label(body, text, wraplength=WIDTH, justify="left").pack(anchor="w", pady=(0, 6))
    if more > 0:
        T.label(win, f"… and {more} more. Open the app to see all.", fg=T.MUTED, font=T.FONT_SMALL).pack(anchor="w",
                                                                                                         padx=18)
    if todo:
        box = tk.Frame(win, bg=T.CARD_HI)
        box.pack(fill="x", padx=18, pady=(8, 0))
        T.label(box, TODO, fg=color, bg=T.CARD_HI, font=T.FONT_BOLD).pack(anchor="w", padx=10, pady=(8, 0))
        for i, line in enumerate(todo):
            T.label(box, ("• " if len(todo) > 1 else "") + line, bg=T.CARD_HI, wraplength=WIDTH - 10,
                    justify="left").pack(anchor="w", padx=10, pady=(0, 8 if i == len(todo) - 1 else 2))
    win.note = T.label(win, "", fg=T.RED, wraplength=WIDTH, justify="left")
    win.note.pack(anchor="w", padx=18)
    foot = tk.Frame(win, bg=T.CARD)
    foot.pack(fill="x", padx=18, pady=(10, 14))
    if check is not None:
        text, ticked = check
        win.check = var = tk.BooleanVar(master=win, value=False)

        def toggled():
            said = ticked(var.get())
            win.note.configure(text=said or "", fg=T.MUTED)
        ttk.Checkbutton(foot, text=text, style="Card.TCheckbutton", variable=var, command=toggled).pack(side="left")
    def press(do):
        close()
        if do is not None:
            try:
                do()
            except Exception:
                log.exception("the window's button failed")
    win.buttons = {}
    for text, do, main in reversed(list(buttons)):
        b = ttk.Button(foot, text=text, style="Accent.TButton" if main else "TButton",
                       command=lambda d=do: press(d))
        b.pack(side="right", padx=(8, 0))
        win.buttons[text] = b
    win.protocol("WM_DELETE_WINDOW", close)
    win.bind("<Escape>", lambda e: close())
    main = next((d for _, d, m in buttons if m), None)
    win.bind("<Return>", lambda e: press(main))
    at_game_top(win, client)
    popups.dress(win, app)
    stay_on_top(win)
    return win


def _destroy(win):
    try:
        win.destroy()
    except tk.TclError:
        pass


def error(app, headline, what="", todo=(), parent=None):
    """One of the app's own errors (a file that can't be used, a report not saved, ...) in the
    same card, over the app's window. `todo`: a line or lines."""
    log.info("error shown: %s: %s", headline, what)
    try:
        return card(app, headline, items=[("", what)] if what else (),
                    todo=[todo] if isinstance(todo, str) else list(todo))
    except tk.TclError:
        log.debug("the error window couldn't be shown", exc_info=True)


def bad_sound(app, problem):
    """A sound file buffs/sounds.check refused (its reason)."""
    what = ". ".join(_sentence(part) for part in str(problem).split(";"))
    error(app, "This sound cannot be used", what + ".", "Select a different sound: a short .wav file on this PC.")


class Problems:
    """The popup: one at a time (a newer one takes its place), above the game until OK."""

    def __init__(self, app):
        self.app = app
        self.window = None

    def show(self, feature, client, messages, headline="", actions=None):
        """A popup for a stop of `feature` on `client` (None: no game in particular): each
        message (a run's stops; the same reason once, its items' names together) explained. A
        message is the stop's text (or exception), or (the item's name, it). `headline`: what came
        of it ("Farm set: 3 of 4 pieces on"; else HEADLINES'). `actions`: {action: what it does
        (no arguments)} the feature offers now: a reason with one of them gets its button
        (ACTIONS); one it doesn't offer says its other fix."""
        actions = actions or {}
        named = []
        for m in messages:
            name, m = m if isinstance(m, tuple) else ("", m)
            # (the item-loss guard's stop has its own red window)
            if m and S.LOSS_TITLE not in str(m):
                named.append((name or "", m))
        if not named:
            return
        settings = getattr(self.app, "settings", None) or {}
        order, names = [], {}
        for name, m in named:
            error = m if isinstance(m, BaseException) else None
            e = explain(feature, m, error)
            if e.action and e.action not in actions and e.no_action:
                e = Explained(e.what, e.no_action, e.kind)
            key = (e.what, e.fix)
            if key not in names:
                order.append((e, str(m)))
                names[key] = []
            if name and name not in names[key]:
                names[key].append(name)
        items = [(e, ", ".join(names[(e.what, e.fix)]), raw) for e, raw in order]
        who = client.label() if client is not None and hasattr(client, "label") else ""
        for e, name, raw in items:
            log.warning("%s stopped%s: %s%s (fix: %s) [%s]", FEATURES.get(feature, feature),
                        f" on {who}" if who else "", f"{name}: " if name else "", e.what, e.fix, raw)
        if not settings.get(SETTING, True):           # (off: the feature's own place says it)
            return
        shown = items[:MOST_SHOWN]
        doing = next((e.action for e, _, _ in shown if e.action in actions), None)
        try:
            self._draw(feature, client, who, shown, len(items) - MOST_SHOWN, headline or HEADLINES.get(feature, ""),
                       **({"action": (ACTIONS[doing], actions[doing])} if doing else {}))
        except tk.TclError:
            log.debug("the problem popup couldn't be shown", exc_info=True)

    def dont_show(self, on):
        """The popup's "Don't show these" (un)ticked: the setting, as under Settings."""
        settings = getattr(self.app, "settings", None)
        if not isinstance(settings, dict):
            return None
        settings[SETTING] = not on
        var = getattr(self.app, "v_problem_popups", None)
        if var is not None:
            var.set(not on)
        save = getattr(self.app, "save_settings", None)
        if save:
            save()
        return TURNED_OFF if on else ""

    def _draw(self, feature, client, who, items, more, headline, action=None):
        self.close()
        sub = " · ".join(x for x in (FEATURES.get(feature, feature), who) if x)
        todo = list(dict.fromkeys(e.fix for e, _, _ in items))
        if action is not None:
            text, do = action
            buttons = [("Not Now", None, False), (text, do, True)]
        else:
            buttons = [("OK", None, True)]
        self.window = card(self.app, headline or f"{FEATURES.get(feature, feature)} stopped", sub,
                           [(name, e.what) for e, name, _ in items], todo, buttons=buttons,
                           check=(DONT_SHOW, self.dont_show), client=client, more=more, on_close=self.close)

    def close(self):
        win, self.window = self.window, None
        if win is not None:
            _destroy(win)

"""When a feature stops: what went wrong and how to fix it.

Every feature still says it in its own place (under its button, its page's status line, the gear
sets bar's strip); this adds a popup over the game with the same, in plain words, and one thing
to do about it (Problems.show). The texts come from the feature's own stop (its message: what the
code found) through a catalogue per feature (RULES); what it doesn't name falls into a kind
(KINDS: the mouse moved, the game was slow, a safety check refused, the game was loading) with
that kind's fix. One popup per run, however many pieces failed for the same reason; it stays
above the game until OK. None when you stopped it yourself, or when a run ended as it should.
"""
import logging
import re
import tkinter as tk
from dataclasses import dataclass
from tkinter import ttk

from . import popups, safety as S, theme as T
from .winutil import stay_on_top

log = logging.getLogger("problems")

FEATURES = {"gear": "Gear Swapper", "setup": "Depository Setup", "repair": "Repair All", "kits": "Repair kits",
            "mixing": "Auto Mixing", "recipe": "Add a recipe", "teleport": "Teleporter", "store": "Store in Tank",
            "fixer": "UI Fixer"}
AGAIN = {"gear": "click the set again", "setup": "click Setup again", "repair": "press Repair All again",
         "kits": "use the kits again", "mixing": "press Start again", "recipe": "test it again",
         "teleport": "click the place again", "store": "press Store again", "fixer": "press Fix again"}
MOST_SHOWN = 3                  # reasons in one popup (a run's others: in the feature's own place)
SETTING = "problem_popups"      # the app setting that turns the popups off (on at first)
SETTING_SECTION = "When a feature stops"
SETTING_TEXT = "Show a warning over the game: why a function failed, and how to fix it"
TOLD = "problem_popups_told"    # the note on where to turn them off: "Don't show again" ticked
TOLD_TEXT = (f"You can turn these messages off under Settings, {SETTING_SECTION}, if you prefer to check "
             "the app for the reason it stopped.")
ORANGE = "#f0a54a"


@dataclass(frozen=True)
class Explained:
    what: str                   # what went wrong, in plain words
    fix: str                    # the one thing to do about it
    kind: str = "game"          # game (yours to fix there), mouse, slow, safety, loading, other


# (feature, or None for any; the stop's message, searched; what; fix) - "{again}" is the
# feature's own "start it again" (AGAIN), "{box}" etc. the pattern's named parts
RULES = [
    # the depository's windows (Gear Swapper, Depository Setup)
    (("gear", "setup"), r"title bar is covered",
     "A depository window's title bar is under another window (your inventory), so the app can't move it "
     "out of the way.",
     "Drag that box (or your inventory) a little so the box's title bar is free, then {again}."),
    (("gear", "setup"), r"can't all fit side by side",
     "Your inventory, the Item Depository List and the boxes don't fit next to each other in the game window.",
     "Make the game window bigger, or close the boxes you don't need, then {again}."),
    (("gear", "setup"), r"a window didn't move",
     "The app tried to move a box's window out of the way, but it didn't move.",
     "Move that box yourself so it doesn't overlap your inventory, then {again}."),
    (None, r"Item Depository List (isn't open|first|closed)|open the Item Depository List",
     "The Item Depository List isn't open.",
     "Talk to the depository NPC (or use Remote Item Depository) so the list shows, then {again}."),
    (None, r"Open button isn't there|Close button isn't there",
     "A button of the Item Depository List isn't showing (another window may cover it).",
     "Make sure the whole Item Depository List is visible, then {again}."),
    (None, r"box (?P<box>.+?) didn't open",
     "Box {box} didn't open.",
     "Open box {box} yourself in the Item Depository List, then {again}."),
    (None, r"box (?P<box>.+?) isn't in the Item Depository List",
     "No box is called \"{box}\" in the Item Depository List (renamed since?).",
     "Open the Item Depository List once so the app learns the boxes' names, then {again}."),
    (None, r"Item Depository List shows \d+ boxes",
     "The Item Depository List doesn't show all 10 boxes.",
     "Move the list so it is completely inside the game window, then {again}."),
    (None, r"doesn't show its \d+ slots|cell doesn't show slot",
     "A box's window looks different than expected (part of it is hidden).",
     "Move the box so it is completely inside the game window, then {again}."),
    (None, r"not in box (?P<box>.+?) any more",
     "A piece isn't in box {box} any more.",
     "Open box {box} once so the app sees where the piece is now, then {again}."),
    (None, r"didn't come into the bag",
     "A piece didn't land in your bag.",
     "Make sure your bag has a free slot, then {again}."),
    (None, r"open the inventory: the piece",
     "Your inventory isn't open.",
     "Open your inventory, then {again}."),
    (None, r"bag can't be read|game couldn't be read|can't read your gear",
     "The app couldn't read your bag or gear just then.",
     "Wait a few seconds (after a zone change or a login), then {again}."),
    (None, r"double click isn't reaching the game",
     "Windows' double click isn't reaching the game, so the pieces weren't put on.",
     "Check Windows' double-click speed (Mouse settings) and programs that change the mouse, then {again}."),
    (None, r"the game didn't put it on",
     "The game didn't put a piece on.",
     "Check you meet the piece's level and class, or double-click it in your bag yourself."),
    (None, r"item depository stayed open|still talking to the NPC",
     "The Item Depository stayed open, so the pieces couldn't be put on (they're in your bag).",
     "Close the Item Depository, then {again}."),
    # Repair All and the kits
    (None, r"repair window is not open",
     "The repair window isn't open.",
     "Talk to the repair NPC so the repair window shows, then {again}."),
    (None, r"repair window closed during the run",
     "The repair window closed while it worked (what was repaired stays repaired).",
     "Open the repair window again, then {again}."),
    (None, r"reached the cap of (?P<cap>\S+) macca",
     "It stopped at your limit of {cap} macca.",
     "Raise \"Most macca to spend\" in the Repair settings, or repair the rest by hand."),
    (None, r"macca did not change|repair may have been refused",
     "The game refused a repair (not enough macca?).",
     "Check your macca, then {again}."),
    (None, r"no item grid where expected|expected 2 buttons on the repair window|no Confirm and Cancel",
     "The repair window looks different than expected.",
     "Move the repair window so it is completely visible, then {again}."),
    (None, r"inventory did not open|inventory window is not open",
     "Your inventory didn't open.",
     "Open your inventory, then {again}."),
    (None, r"no kit was used up|server may have refused",
     "The game didn't use the repair kit.",
     "Check the item still has durability to restore, then {again}."),
    # Auto Mixing and Taurine Drinks
    (None, r"vendor isn't here",
     "You're not next to the Taurine Drink vendor.",
     "Walk up to the vendor, then {again}."),
    (None, r"not enough macca for",
     "You don't have enough macca for the Taurine Drinks.",
     "Get more macca, or untick \"Buy Taurine Drinks\", then {again}."),
    (None, r"Taurine Drink costs",
     "The Taurine Drink's price isn't what it should be, so nothing was bought.",
     "Check the vendor's price yourself."),
    (None, r"inventory is full",
     "Your inventory is full.",
     "Free one inventory slot, then {again}."),
    (None, r"Split button is greyed out|an item is selected already",
     "An item is selected in your inventory.",
     "Click an empty inventory slot so nothing is selected, then {again}."),
    (None, r"couldn't open Item Mix",
     "The Item Mix window didn't open.",
     "Open Item Mix once yourself (inventory, Item Mix), close it, then {again}."),
    (None, r"put the (two )?items? in inventory slot",
     "The items aren't in the first inventory slots.",
     "Put the two items in the first two inventory slots (top left), then {again}."),
    (None, r"slot 1 has .*needs",
     "There aren't enough of the items in the first slots for one mix.",
     "Put enough of both items in the first two inventory slots, then {again}."),
    (None, r"test mix made nothing new|test mix seems to have made several",
     "The test mix didn't make one new item.",
     "Check the amounts, and that these two items really mix."),
    # the Teleporter
    (None, r"isn't in this character's destination list",
     "This character hasn't unlocked that place.",
     "Unlock it in the game first, or pick another place."),
    (None, r"warp question is open",
     "A warp question is already open in the game.",
     "Answer it in the game (Yes or No), then {again}."),
    (None, r"skill hotbar's page|turn the skill hotbar|hotbar's (▲|▼|arrows)",
     "The skill bar didn't turn to the Ariadne skill's page.",
     "Turn your skill bar to that page yourself, or check the Ariadne key in the Teleporter settings, then "
     "{again}."),
    (None, r"inventory window is over the hotbar",
     "Your inventory covers the skill bar's arrows.",
     "Move your inventory away from the skill bar, then {again}."),
    (None, r"couldn't scroll to the place|list moved after picking",
     "The destination list didn't scroll to the place.",
     "{again_cap}; if it happens again, scroll the list yourself once."),
    (None, r"Windows didn't take the double click",
     "Windows didn't take the double click on this PC; from now on the app picks the place and presses Warp.",
     "{again_cap}."),
    # the UI Fixer
    (None, r"moved the mouse while it typed|lost the text cursor",
     "The mouse moved (or the name box lost the text cursor) while it typed a name.",
     "Keep your hands off the mouse and keyboard until it's done, then {again}."),
    (None, r"the game took .* not .*too long",
     "The game cut a box's name short.",
     "Use a shorter name."),
    (None, r"Settings window didn't open|has no Settings button",
     "A box's Settings window didn't open.",
     "Open that box's Settings yourself once, close it, then {again}."),
    (None, r"color sliders stopped at",
     "A box's colour didn't set.",
     "{again_cap}."),
]

# the rest of the features' own stops
RULES += [
    (None, r"isn't in the bag slot it should be in",
     "A piece moved in your bag while it worked.",
     "Don't move items in your bag during a swap, then {again}."),
    (None, r"doesn't hold that piece",
     "A piece isn't where the app expected it in the box any more.",
     "Open that box once so the app sees where the piece is now, then {again}."),
    (None, r"has no × to close it",
     "A box's window has no × showing.",
     "Close the box yourself, then {again}."),
    (None, r"can't split .* off a stack",
     "A stack is smaller than one mix needs.",
     "Put more of that ingredient in your bag, then {again}."),
    (None, r"amount window has .* keys|vendor shows no items|first item on the second tab",
     "The Taurine Drink vendor's window looks different than expected.",
     "Close the vendor's window, talk to the vendor once yourself, then {again}."),
    (None, r"cost more than the .* macca expected",
     "The drinks cost more than expected, so it stopped buying.",
     "Check your macca and the vendor's price."),
    (None, r"has no cell in the repair window",
     "Part of the repair window's item grid is hidden.",
     "Move the repair window so it is completely visible, then {again}."),
    (None, r"confirm popup has no buttons",
     "The repair kit's confirm popup looks different than expected.",
     "Close it, then {again}."),
    (None, r"Settings window's name box|Settings window shows .* color sliders|Settings window's name can't|"
           r"Settings window's .* button isn't there",
     "A box's Settings window looks different than expected.",
     "Close the Settings window, then {again}."),
    (None, r"destination list|scroll bar isn't as expected|can't find the destination list's scroll bar",
     "The Choose Destination window looks different than expected.",
     "Close it, then {again}."),
]

# refused before it started (ready.py's reasons, a greyed-out button's)
RULES += [
    (None, r"Log in with this character first",
     "This character isn't logged in.",
     "Log in with it, then {again}."),
    (None, r"Wait for (?P<other>.+?) (to finish|under way)",
     "Something else is running ({other}).",
     "Wait for it to finish, then {again}."),
    (None, re.escape(S.LOSS_STOPPED.split(".")[0]),
     "Everything is stopped: the game asked to throw an item away.",
     "Answer the question in the game, then press OK in the red window."),
    (None, r"Set the key your Ariadne skill is on",
     "The key your Ariadne skill is on isn't set.",
     "Set it in Tools, Teleporter, then {again}."),
    (None, r"Nothing has lost durability",
     "Nothing has lost durability.",
     "Nothing to do."),
]

# what the catalogue doesn't name: by kind (the first that fits)
KINDS = [
    ("mouse", r"moved the mouse|mouse moved|mouse kept|mouse was in use|pointer is held|button stayed held",
     "The mouse moved, or another window covered what it was clicking.",
     "Keep your hands off the mouse until it says it's done, then {again}."),
    ("loading", r"loading screen|was loading|game closed|client has exited",
     "The game was loading, or closed.",
     "Wait until the game has loaded, then {again}."),
    ("slow", r"timed out|didn't open|did not open|didn't close|did not close|opened no|no confirm popup|"
             r"didn't (move|turn|come|get onto|take|clear)|stayed open|click not taken|didn't take a click",
     "The game didn't react in time (lag?).",
     "{again_cap}; if it keeps happening, do this step by hand once."),
]
SAFETY = ("The app refused a click that wasn't safe, so nothing was clicked.",
          "{again_cap}; if it happens again, send a Debug report (Settings, Debug report).")
OTHER = ("Something unexpected happened.",
         "{again_cap}; if it happens again, send a Debug report (Settings, Debug report).")
SAFETY_TEXT = re.compile(r"not allowed|is never (clicked|pressed|typed)|: not (clicking|pressing|using|taking|"
                         r"selecting|equipping|storing|answering|warping|buying|splitting|scrolling)|"
                         r"needs .*'s Game|moves no items|isn't a name to type|can't be changed", re.I)


def _fill(text, feature, groups):
    again = AGAIN.get(feature, "start it again")
    return text.format(again=again, again_cap=again[:1].upper() + again[1:], **groups)


def explain(feature, message, error=None):
    """Explained (what went wrong, how to fix it) of a feature's stop `message` (its exception
    `error`, if known: a refused click says so by its type)."""
    text = str(message or "")
    for features, pattern, what, fix in RULES:
        if features is not None and feature not in features:
            continue
        found = re.search(pattern, text, re.I)
        if found:
            groups = {k: v.strip() for k, v in found.groupdict().items() if v}
            return Explained(_fill(what, feature, groups), _fill(fix, feature, groups))
    for kind, pattern, what, fix in KINDS:
        if re.search(pattern, text, re.I):
            return Explained(what, _fill(fix, feature, {}), kind)
    if isinstance(error, S.Forbidden) and not isinstance(error, S.ItemsAtRisk) or SAFETY_TEXT.search(text):
        return Explained(SAFETY[0], _fill(SAFETY[1], feature, {}), "safety")
    return Explained(OTHER[0], _fill(OTHER[1], feature, {}), "other")


class Problems:
    """The popup: one at a time (a newer one takes its place), above the game until OK."""

    def __init__(self, app):
        self.app = app
        self.window = None
        self.shown = None               # (feature, the reasons) it shows

    def show(self, feature, client, messages, detail=""):
        """A popup for a stop of `feature` on `client` (None: no game in particular): each
        message (a run's stops; the same reason once) explained. `detail`: a line about the run
        (\"3 of 5 pieces not put on\")."""
        # (the item-loss guard's stop has its own red window)
        messages = [m for m in messages if m and S.LOSS_TITLE not in str(m)]
        if not messages:
            return
        settings = getattr(self.app, "settings", None) or {}
        seen, items = set(), []
        for m in messages:
            error = m if isinstance(m, BaseException) else None
            e = explain(feature, m, error)
            if (e.what, e.fix) not in seen:
                seen.add((e.what, e.fix))
                items.append((e, str(m)))
        who = client.label() if client is not None and hasattr(client, "label") else ""
        for e, raw in items:
            log.warning("%s stopped%s: %s (fix: %s) [%s]", FEATURES.get(feature, feature),
                        f" on {who}" if who else "", e.what, e.fix, raw)
        if not settings.get(SETTING, True):           # (off: the feature's own place says it)
            return
        tell = not settings.get(TOLD, False)           # (where to turn them off: till "Don't show again")
        try:
            self._draw(feature, client, who, items[:MOST_SHOWN], len(items) - MOST_SHOWN, detail, tell)
        except tk.TclError:
            log.debug("the problem popup couldn't be shown", exc_info=True)

    def dont_tell_again(self, on):
        """The note's "Don't show again" (un)ticked: kept in the app's settings."""
        settings = getattr(self.app, "settings", None)
        if not isinstance(settings, dict):
            return
        settings[TOLD] = bool(on)
        save = getattr(self.app, "save_settings", None)
        if save:
            save()

    def _draw(self, feature, client, who, items, more, detail, tell=False):
        self.close()
        app = self.app
        win = self.window = tk.Toplevel(app.root)
        win.title(f"CLEAR-B Overlay: {FEATURES.get(feature, feature)} stopped")
        win.configure(bg=T.CARD)
        win.resizable(False, False)
        win.attributes("-topmost", True)
        T.dark_title_bar(win)
        tk.Frame(win, bg=ORANGE, height=4).pack(fill="x")
        head = tk.Frame(win, bg=T.CARD)
        head.pack(fill="x", padx=16, pady=(12, 2))
        T.label(head, f"{FEATURES.get(feature, feature)} stopped", fg=ORANGE, font=T.FONT_TITLE).pack(side="left")
        if who:
            T.label(head, who, fg=T.MUTED).pack(side="right", padx=(16, 0))
        if detail:
            T.label(win, detail, fg=T.MUTED, wraplength=440, justify="left").pack(anchor="w", padx=16)
        for e, raw in items:
            T.label(win, "WHAT WENT WRONG", fg=T.FAINT, font=T.FONT_LABEL).pack(anchor="w", padx=16, pady=(10, 0))
            T.label(win, e.what, wraplength=440, justify="left").pack(anchor="w", padx=16)
            T.label(win, "HOW TO FIX IT", fg=T.FAINT, font=T.FONT_LABEL).pack(anchor="w", padx=16, pady=(6, 0))
            T.label(win, e.fix, font=T.FONT_BOLD, wraplength=440, justify="left").pack(anchor="w", padx=16)
            if raw and raw != e.what:
                T.label(win, raw, fg=T.FAINT, font=T.FONT_SMALL, wraplength=440, justify="left").pack(
                    anchor="w", padx=16, pady=(2, 0))
        if more > 0:
            T.label(win, f"... and {more} more reason{'s' if more != 1 else ''}: see the app.", fg=T.MUTED,
                    font=T.FONT_SMALL).pack(anchor="w", padx=16, pady=(6, 0))
        if tell:
            T.label(win, TOLD_TEXT, fg=T.MUTED, font=T.FONT_SMALL, wraplength=440, justify="left").pack(
                anchor="w", padx=16, pady=(12, 0))
        foot = tk.Frame(win, bg=T.CARD)
        foot.pack(fill="x", padx=16, pady=(12, 14))
        if tell:
            win.dont_tell = var = tk.BooleanVar(master=win, value=False)
            ttk.Checkbutton(foot, text="Don't show again", style="Card.TCheckbutton", variable=var,
                            command=lambda: self.dont_tell_again(var.get())).pack(side="left")
        ttk.Button(foot, text="OK", style="Accent.TButton", command=self.close).pack(side="right")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Return>", lambda e: self.close())
        win.bind("<Escape>", lambda e: self.close())
        win.update_idletasks()
        x, y = win.winfo_screenwidth() // 2, 80
        try:
            import ctypes
            import ctypes.wintypes
            rect = ctypes.wintypes.RECT()
            hwnd = getattr(client, "hwnd", None)
            if hwnd and ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                x, y = (rect.left + rect.right) // 2, rect.top + 60      # (the top of that game)
        except Exception:
            pass
        win.geometry(f"+{x - win.winfo_reqwidth() // 2}+{max(0, y)}")
        popups.dress(win, app)
        stay_on_top(win)

    def close(self):
        win, self.window = self.window, None
        if win is not None:
            try:
                win.destroy()
            except tk.TclError:
                pass

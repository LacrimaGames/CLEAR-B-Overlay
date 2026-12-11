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
from .winutil import stay_on_top

log = logging.getLogger("problems")

FEATURES = {"gear": "Gear Swapper", "setup": "Depository Setup", "repair": "Repair All", "kits": "Repair kits",
            "mixing": "Auto Mixing", "recipe": "Add a recipe", "teleport": "Teleporter", "store": "Store in Tank",
            "fixer": "UI Fixer"}
AGAIN = {"gear": "click the set again", "setup": "click Setup again", "repair": "press Repair All again",
         "kits": "use the kits again", "mixing": "press Start again", "recipe": "test it again",
         "teleport": "click the place again", "store": "press Store again", "fixer": "press Fix again"}
# the headline when the feature doesn't say what came of it
HEADLINES = {"gear": "The set wasn't put on", "setup": "The depository scan stopped",
             "repair": "Repair All stopped", "kits": "The repair kits weren't used", "mixing": "Auto Mixing stopped",
             "recipe": "The recipe wasn't added", "teleport": "The warp didn't happen",
             "store": "Storing in the Material Tank stopped", "fixer": "The UI Fixer stopped"}
MOST_SHOWN = 3                  # reasons in one popup (a run's others: in the feature's own place)
SETTING = "problem_popups"      # the app setting that turns the popups off (on at first)
SETTING_SECTION = "When a feature stops"
SETTING_TEXT = "Show a warning over the game: why a function failed, and how to fix it"
DONT_SHOW = "Don't show these"
TURNED_OFF = f"Turned off. Turn them back on under Settings, {SETTING_SECTION}."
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
ACTIONS = {SCAN: "Scan depository"}
SCAN_FIX = ("Press Scan depository: it opens each box once so the app sees where everything is now, "
            "then puts the set on.")

# (feature, or None for any; the stop's message, searched; what; fix[; action, fix without it]) -
# "{again}" is the feature's own "start it again" (AGAIN), "{box}" etc. the pattern's named parts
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
     "It isn't in box {box} any more: it was moved to another box since the app last looked.",
     SCAN_FIX, SCAN,
     "Open the box it's in now once (in the Item Depository List), then {again}."),
    # (a piece of the set found nowhere: the gear swap's own "not found")
    (("gear",), r"not in your bag, depository or bazaar",
     "Not found in your bag, your depository or your bazaar. It was probably moved to another box since "
     "the app last looked in it.",
     SCAN_FIX, SCAN,
     "Every box has been looked in this session and it isn't in any of them: check whether another "
     "character has it."),
    (("gear",), r"in your bazaar: take it out",
     "It's posted in your bazaar, so it can't be put on.",
     "Take it out of your bazaar (Bazaar Post), then {again}."),
    (("gear",), r"no free slot in your bag",
     "Your bag had no free slot to take it out of the depository.",
     "Free one slot in your bag, then {again}."),
    (("gear",), r"not in your bag or bazaar",
     "Not found: the app hasn't seen your depository's boxes yet.",
     SCAN_FIX, SCAN,
     "Open the box it's in once (in the Item Depository List), then {again}."),
    (None, r"didn't come into the bag",
     "It didn't land in your bag.",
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
     "The game didn't put it on.",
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
     "It moved in your bag while the app worked.",
     "Don't move items in your bag during a swap, then {again}."),
    (None, r"doesn't hold that piece",
     "It isn't where the app expected it in the box any more.",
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
SAFETY = ("The app held back a click that didn't look safe, so nothing was clicked.",
          "{again_cap}. If it keeps happening, send a Debug report (Settings, Debug report) so it can be fixed.")
OTHER = ("Something went wrong that the app didn't expect.",
         "{again_cap}. If it keeps happening, send a Debug report (Settings, Debug report) so it can be fixed.")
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
        T.label(win, f"... and {more} more: see the app.", fg=T.MUTED, font=T.FONT_SMALL).pack(anchor="w", padx=18)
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
    error(app, "This sound can't be used", what + ".", "Pick another sound: a short .wav file on this PC.")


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
            buttons = [("Not now", None, False), (text, do, True)]
        else:
            buttons = [("OK", None, True)]
        self.window = card(self.app, headline or f"{FEATURES.get(feature, feature)} stopped", sub,
                           [(name, e.what) for e, name, _ in items], todo, buttons=buttons,
                           check=(DONT_SHOW, self.dont_show), client=client, more=more, on_close=self.close)

    def act(self, do):
        """A reason's button pressed: the popup closes, then the feature does the fix."""
        self.close()
        try:
            do()
        except Exception:
            log.exception("the popup's button failed")

    def close(self):
        win, self.window = self.window, None
        if win is not None:
            _destroy(win)

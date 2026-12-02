"""Character slots: up to four registered characters, two of them active.

Only two characters may be logged in at the same time on the servers. CLEAR-B Overlay keeps up
to MOST (four) characters, and the player picks which two are active (settings'
"active_characters"): only those get overlays and the other features; the others are locked (no
features, their settings can't be changed) until made active in place of one of the two. A new
character is registered while there's room, and is active if one of the two is free. A fifth
that logs in gets no overlays and no features: a window says why, and offers to free a place by
deleting one of the four (the new one is then registered in its place) or to leave it out.

Settings from before this rule start with the two played last active (last_seen, set while an
active character is logged in); settings with more than four characters get the same window
at start, until four are left. A third game client running brings a warning about the rule.
"""
import logging
import time
import tkinter as tk
from tkinter import ttk

from . import popups, theme as T
from .winutil import bring_to_front

log = logging.getLogger("overlay")

SLOTS = 2              # active characters at most
MOST = 4               # registered characters at most
SEEN_EVERY = 60        # seconds: how often a logged-in character's last_seen is written
RULE = ("Only two characters may be logged in at the same time. Having three clients or characters open "
        "at once is against the community guidelines and may lead to bans.")
THIRD_CLIENT = ("Three game clients are open. Only two characters may be logged in at the same time: "
                "having three clients or characters open at once is against the community guidelines and "
                "may lead to bans. CLEAR-B Overlay works with two of your characters at a time.")


def in_slots(characters, live=()):
    """The registered characters that have a slot: the SLOTS played last. Among those never seen
    (settings from before slots), the ones logged in now come first."""
    order = sorted(characters, key=lambda n: (-int(characters[n].get("last_seen") or 0), n not in live,
                                              n.lower()))
    return set(order[:SLOTS])


def active_of(characters, active, live=()):
    """The active characters: `active` (the settings' list), those still registered; without a
    list (None: settings from before), the SLOTS played last."""
    if active is None:
        return in_slots(characters, live)
    return {n for n in active if n in characters}


def allowed(characters, name, live=(), active=None):
    """Whether character `name` may have overlays and the other features: it is one of the
    active ones, or is new and both a place and an active slot are free (it is registered, and
    active, the first time its settings are asked for)."""
    if not name:
        return False
    have = active_of(characters, active, live)
    if name in characters:
        return name in have
    return len(characters) < MOST and len(have) < SLOTS


def make_active(active, name, instead=None):
    """`active` (the settings' list) with `name` in it: in place of `instead` if both slots are
    taken (then `instead` is needed). The list is changed in place; True if it changed."""
    if name in active:
        return False
    if len(active) >= SLOTS:
        if instead not in active:
            raise ValueError("both active slots are taken: say which character to lock")
        active.remove(instead)
    active.append(name)
    return True


def lock(active, name):
    """`name` off the active list (changed in place); True if it was on it."""
    if name in active:
        active.remove(name)
        return True
    return False


def seen(settings, now=None):
    """Note that a character with a slot is logged in. True if its settings changed (to save)."""
    now = int(time.time() if now is None else now)
    if now - int(settings.get("last_seen") or 0) < SEEN_EVERY:
        return False
    settings["last_seen"] = now
    return True


def _ago(stamp):
    if not stamp:
        return "not seen lately"
    days = (time.time() - stamp) / 86400
    if days < 1:
        return "played today"
    return f"played {int(days)} day{'s' if int(days) != 1 else ''} ago"


class SlotsWindow:
    """Lists the registered characters with a Delete button each. With `newcomer`: a character
    that logged in while all MOST places are taken; deleting one registers it. Without: more
    characters are registered than MOST (settings from before); it closes once MOST are left."""

    def __init__(self, app, newcomer=None):
        self.app, self.newcomer = app, newcomer
        top = self.top = tk.Toplevel(app.root)
        top.title("Character slots")
        top.configure(bg=T.BG)
        top.resizable(False, False)
        body = tk.Frame(top, bg=T.BG, padx=20, pady=16)
        body.pack(fill="both", expand=True)
        title = f"{newcomer} can't be registered" if newcomer else "Too many characters registered"
        T.label(body, title, bg=T.BG, font=T.FONT_HEAD).pack(anchor="w")
        T.label(body, RULE, bg=T.BG, fg=T.RED, wraplength=470, justify="left").pack(anchor="w", pady=(8, 0))
        self.text = T.label(body, "", bg=T.BG, fg=T.MUTED, wraplength=470, justify="left")
        self.text.pack(anchor="w", pady=(8, 10))
        self.rows = tk.Frame(body, bg=T.BG)
        self.rows.pack(fill="x")
        buttons = tk.Frame(body, bg=T.BG)
        buttons.pack(fill="x", pady=(14, 0))
        later = f"Don't register {newcomer}" if newcomer else "Later"
        ttk.Button(buttons, text=later, style="Ghost.TButton", command=self.close).pack(side="right")
        self.fill()
        top.protocol("WM_DELETE_WINDOW", self.close)
        top.bind("<Escape>", lambda e: self.close())
        top.update_idletasks()
        x = top.winfo_screenwidth() // 2 - top.winfo_reqwidth() // 2
        y = top.winfo_screenheight() // 2 - top.winfo_reqheight() // 2
        top.geometry(f"+{x}+{y}")
        popups.dress(top, app)
        bring_to_front(top)

    def fill(self):
        app = self.app
        characters = app.settings["characters"]
        live = {c.name for c in app.clients.values() if c.name}
        have = active_of(characters, app.settings.get("active_characters"), live)
        if self.newcomer:
            self.text.configure(text=(
                f"CLEAR-B Overlay keeps {MOST} characters, {SLOTS} of them active, and all {MOST} places are "
                f"taken. To register {self.newcomer}, delete one of the characters below: {self.newcomer} "
                f"gets its place. Or don't register {self.newcomer}: it gets no overlays and no other "
                f"features."))
        else:
            self.text.configure(text=(
                f"CLEAR-B Overlay keeps {MOST} characters, and {len(characters)} are registered. Delete "
                f"characters until {MOST} are left. Only the {SLOTS} active ones ({', '.join(sorted(have))}) "
                f"have overlays and the other features; the others are locked."))
        for w in self.rows.winfo_children():
            w.destroy()
        order = sorted(characters, key=lambda n: (n not in have, -int(characters[n].get("last_seen") or 0),
                                                  n.lower()))
        for name in order:
            row = tk.Frame(self.rows, bg=T.CARD, padx=10, pady=6)
            row.pack(fill="x", pady=2)
            T.label(row, name, font=T.FONT_BOLD, width=18, anchor="w").pack(side="left")
            state = ("in game" if name in live else _ago(characters[name].get("last_seen"))) + \
                ("" if name in have else "  ·  locked")
            T.label(row, state, fg=T.MUTED, font=T.FONT_SMALL).pack(side="left")
            if name in live:
                T.label(row, "log out first to delete", fg=T.FAINT, font=T.FONT_SMALL).pack(side="right")
            else:
                ttk.Button(row, text="Delete", style="Small.TButton",
                           command=lambda n=name: self.delete(n)).pack(side="right")

    def delete(self, name):
        if not self.app._delete_character(name, parent=self.top):
            return
        characters = self.app.settings["characters"]
        if self.newcomer and len(characters) < MOST:
            self.app.char_settings(self.newcomer)          # registered: it takes the free slot
            log.info("a new character took the freed slot")
            return self.close(done=True)
        if not self.newcomer and len(characters) <= MOST:
            return self.close(done=True)
        self.fill()

    def close(self, done=False):
        if self.app.slots_window is self:
            self.app.slots_window = None
        try:
            self.top.destroy()
        except tk.TclError:
            pass
        self.app._refresh_view()
        self.app._layout()

"""Two character slots.

Only two characters may be logged in at the same time on the servers, so CLEAR-B Overlay
registers two characters and no more. A third one that logs in gets no overlays and no other
features: a window says why, and offers to free a slot by deleting one of the two (the new one
is then registered in its place) or to leave the new one unregistered.

Settings from before this rule can hold more characters. Until they are deleted down to two,
only the two played last have a slot (last_seen, set while a character with a slot is logged
in); the others are locked. A window at start lists them, with a Delete button each.
"""
import logging
import time
import tkinter as tk
from tkinter import ttk

from . import popups, theme as T
from .winutil import bring_to_front

log = logging.getLogger("overlay")

SLOTS = 2
SEEN_EVERY = 60        # seconds: how often a logged-in character's last_seen is written
RULE = ("Only two characters may be logged in at the same time. Having three clients or characters open "
        "at once is against the community guidelines and may lead to bans.")


def in_slots(characters, live=()):
    """The registered characters that have a slot: the SLOTS played last. Among those never seen
    (settings from before slots), the ones logged in now come first."""
    order = sorted(characters, key=lambda n: (-int(characters[n].get("last_seen") or 0), n not in live,
                                              n.lower()))
    return set(order[:SLOTS])


def allowed(characters, name, live=()):
    """Whether character `name` may have overlays and the other features: it has a slot, or is
    new and a slot is free (it is registered the first time its settings are asked for)."""
    if not name:
        return False
    if name in characters:
        return name in in_slots(characters, live)
    return len(characters) < SLOTS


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
    that logged in while both slots are taken; deleting one registers it. Without: more
    characters are registered than there are slots (settings from before); it closes once two
    are left."""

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
        have = in_slots(characters, live)
        if self.newcomer:
            self.text.configure(text=(
                f"CLEAR-B Overlay has {SLOTS} character slots, and both are taken. To use the overlays and "
                f"the other features with {self.newcomer}, delete one of the characters below: "
                f"{self.newcomer} gets its slot. Or don't register {self.newcomer}: it gets no overlays "
                f"and no other features."))
        else:
            self.text.configure(text=(
                f"CLEAR-B Overlay has {SLOTS} character slots, and {len(characters)} characters are "
                f"registered. Delete characters until {SLOTS} are left. Until then only the {SLOTS} you "
                f"played last ({', '.join(sorted(have))}) have overlays and the other features; the "
                f"others are locked."))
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
        if self.newcomer and len(characters) < SLOTS:
            self.app.char_settings(self.newcomer)          # registered: it takes the free slot
            log.info("a new character took the freed slot")
            return self.close(done=True)
        if not self.newcomer and len(characters) <= SLOTS:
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

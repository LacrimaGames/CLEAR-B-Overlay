"""This is new: after an update, a short tour of what changed, in the app itself.

The first time the app starts after an update, a card says "This is new:" and goes through each new
setting, hotkey or tool: it opens the tab it's on, scrolls to it, and pulses a glowing frame around
it. Next goes to the next one; Skip stops (it shows again at the next start); "Don't show this again
for this update's changes" stops it for good. Going through to the end counts as seen too. New
installs don't get it (everything is new to them). Settings, Show what's new plays it again.

Every update with new settings, hotkeys or functions adds its steps to STEPS: (version, where,
spots, title, text). `where` opens the place ([top or tool tab, Overlays tab's own tab]); `spots`
are names in SPOTS, each giving the widget(s) to frame (their outline together).

Only the app's window is touched: nothing here reads or does anything in the game.
"""
import logging
import math
import tkinter as tk
from tkinter import ttk

from . import __version__, theme as T

log = logging.getLogger("whats new")

SEEN = "whats_new_seen"          # the app's setting: the newest version whose tour was seen
PULSE_MS = 50                    # the frame's pulse redraws this often
PULSE_EVERY = 1.2                # seconds a pulse takes
EDGE = 3                         # the frame's thickness
CARD_W = 330

STEPS = [
    ("1.21.0", ("prices",), ("wishlist",), "Wishlist",
     "Items you're looking for, each with the most you'd pay. When one goes on sale at that price or "
     "less, a popup over the game says where, with the stall on the map. Add items here, or with Add to "
     "wishlist on any item's prices."),
    ("1.21.0", ("prices",), ("point_prices",), "Prices where you point",
     "In another player's stall: the listing you point at against the rest of the bazaar (the median, the "
     "cheapest elsewhere, and Find stall with best price). In your bag, the depository or the Material "
     "Tank: the price of the item you point at and what your stack is worth."),
    ("1.21.0", ("runs",), ("run_log",), "Run Log",
     "What a dungeon run or a farming session brings in: the Macca, every drop at its usual bazaar price, "
     "the XP and the total per hour. A small overlay shows it while it runs (with Finish run now), a "
     "summary when it ends, and your runs and this week's totals stay here."),
    ("1.21.0", ("runs",), ("run_gap",), "When a run ends",
     "How long you can be out of the dungeon before the run ends and its summary shows (2 minutes at first). "
     "It's also in the run overlay's ⚙."),
    ("1.21.0", ("fusion",), ("fusion",), "Fusion Helper",
     "Search a demon for every pair that fuses into it: green when both demons are in your COMP, amber "
     "when one is. Or What can I fuse? with your COMP's demons. Over the game too, with Ctrl+J."),
    ("1.21.0", ("hotkeys",), ("new_hotkeys",), "Two new hotkeys",
     "Ctrl+R starts or ends a farming run (Run Log); Ctrl+J opens the Fusion Helper over the game."),
    ("1.21.0", ("overlays", "general"), ("recap",), "Death recap",
     "When you die, what hit you in your last 15 seconds: who and which skill, the damage and your HP "
     "after each hit, heals in green, and how far you were from what killed you."),
    ("1.21.0", ("overlays", "general"), ("bag",), "Bag space",
     "A small badge with how full your bag is: orange with a chime at 5 free slots or fewer, red and "
     "blinking when it's full."),
    ("1.21.0", ("overlays", "general"), ("supplies",), "Supplies",
     "Items you never want to run out of, and how many to carry. A badge over the game lists what's "
     "short, a chime plays when one gets low, and entering a dungeon with too few shows a banner."),
    ("1.21.0", ("overlays", "party"), ("party_down",), "When a party member dies",
     "Their party frame pulses red with DOWN until they're revived, a banner says who, and a ping plays "
     "once per death. For healers and supports."),
    ("1.21.0", ("overlays", "target"), ("target_distance",), "Distance to your target",
     "↔ 38 by its HP percent: green within the range you set under it, red past it. The focus target "
     "shows it too."),
    ("1.21.0", ("quests",), ("quest_tab",), "Quest Tracker has its own tab",
     "Its switch and your hidden quests moved here from the Dungeon Guide's page."),
    ("1.21.0", ("gear",), ("previews",), "Every tool shows itself at work",
     "Each tool's page has a preview on its right now, like the overlays': the tool doing its job, with "
     "made-up items."),
    ("1.21.0", ("settings",), ("problem_popups",), "When a feature stops",
     "When the Gear Swapper, Repair All, Auto Mixing, a warp, Store in Tank or the UI Fixer stops, a popup "
     "over the game says what went wrong in plain words and what to do about it. Untick this to turn "
     "them off."),
]


# {spot name: app -> the widget, or a list of widgets, to frame}
SPOTS = {
    "wishlist": lambda app: app.wishlist_card.body.master,
    "run_log": lambda app: app.runs_page.card,
    "run_gap": lambda app: app.runs_page.gap_row,
    "fusion": lambda app: app.fusion_page.card,
    "new_hotkeys": lambda app: [app.hotkey_labels[a] for a in ("run", "fusion") if a in app.hotkey_labels],
    "supplies": lambda app: app.supplies_card.body.master,
    "party_down": lambda app: [app.ov_ticks[k] for k in ("down_pulse", "down_banner", "down_sound", "down_demons",
                                                          "down_dungeon_only") if k in app.ov_ticks],
    "quest_tab": lambda app: app.tool_buttons["quests"],
    "previews": lambda app: app.gear.preview.card,
    "point_prices": lambda app: [app.price_ticks[k] for k in ("stall_prices", "hover_prices") if k in app.price_ticks],
    "recap": lambda app: app.ov_ticks["recap_enabled"],
    "bag": lambda app: [app.ov_ticks[k] for k in ("bag_enabled", "bag_sound") if k in app.ov_ticks],
    "target_distance": lambda app: app.ov_ticks["target_distance"],
    "problem_popups": lambda app: app.problem_tick,
}


def version_key(v):
    out = []
    for part in str(v or "").split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        out.append(int(digits) if digits else 0)
    return tuple(out)


def pending(seen, steps=STEPS):
    """The steps of the versions newer than `seen` (all of them when nothing was seen)."""
    return [s for s in steps if version_key(s[0]) > version_key(seen)]


def latest(steps=STEPS):
    """The newest version with steps (or the app's own, if newer)."""
    newest = max((s[0] for s in steps), key=version_key, default=__version__)
    return max(newest, __version__, key=version_key)


def newest_steps(steps=STEPS):
    """The newest version's steps (Show what's new)."""
    newest = max((s[0] for s in steps), key=version_key, default=None)
    return [s for s in steps if s[0] == newest]


def mix(a, b, p):
    """Colour `a` to `b` by `p` (0 to 1)."""
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * p):02x}" for x, y in zip(ca, cb))


class Tour:
    """The tour of `steps` over the app's window. `remember`: finishing it (or the checkbox) keeps
    that it was seen."""

    def __init__(self, app, steps, remember=True):
        self.app, self.steps, self.remember = app, list(steps), remember
        self.i = -1
        self.target = None              # the widgets framed now
        self.pulse_job = None
        self.phase = 0.0
        root = app.root
        self.edges = [tk.Frame(root, bg=T.ACCENT_HI, highlightthickness=0, bd=0) for _ in range(4)]
        card = self.card = tk.Toplevel(root, bg=T.CARD, highlightthickness=1, highlightbackground=T.ACCENT)
        card.withdraw()
        card.overrideredirect(True)
        card.transient(root)
        tk.Frame(card, bg=T.ACCENT, height=3).pack(fill="x")
        body = tk.Frame(card, bg=T.CARD, padx=14, pady=10)
        body.pack(fill="both")
        top = tk.Frame(body, bg=T.CARD)
        top.pack(fill="x")
        T.label(top, "THIS IS NEW:", fg=T.ACCENT_HI, font=T.FONT_LABEL).pack(side="left")
        self.count = T.label(top, "", fg=T.FAINT, font=T.FONT_SMALL)
        self.count.pack(side="right")
        self.title = T.label(body, "", font=T.FONT_HEAD, anchor="w", justify="left", wraplength=CARD_W - 30)
        self.title.pack(fill="x", pady=(4, 2))
        self.text = T.label(body, "", fg=T.MUTED, anchor="w", justify="left", wraplength=CARD_W - 30)
        self.text.pack(fill="x")
        self.v_done = tk.BooleanVar(value=False)
        if remember:
            ttk.Checkbutton(body, text="Don't show this again for this update's changes", style="Card.TCheckbutton",
                            variable=self.v_done).pack(anchor="w", pady=(10, 0))
        buttons = tk.Frame(body, bg=T.CARD)
        buttons.pack(fill="x", pady=(10, 0))
        self.next_button = ttk.Button(buttons, text="Next", style="Accent.TButton", command=self.next)
        self.next_button.pack(side="right")
        ttk.Button(buttons, text="Skip", style="Ghost.TButton", command=self.skip).pack(side="right", padx=(0, 6))
        card.bind("<Escape>", lambda e: self.skip())
        card.bind("<Return>", lambda e: self.next())
        log.info("what's new: %d steps", len(self.steps))
        self.next()

    # ------------------------------------------------------------ the steps

    def next(self):
        self.i += 1
        while self.i < len(self.steps):
            if self._show(self.steps[self.i]):
                return
            self.i += 1                             # (its place isn't there: on to the next one)
        self.end(seen=True)

    def skip(self):
        self.end(seen=bool(self.v_done.get()))

    def end(self, seen):
        if self.pulse_job is not None:
            self.app.root.after_cancel(self.pulse_job)
            self.pulse_job = None
        for e in self.edges:
            e.destroy()
        try:
            self.card.destroy()
        except tk.TclError:
            pass
        if self.remember and seen:
            self.app.settings[SEEN] = max([s[0] for s in self.steps] + [__version__], key=version_key)
            self.app.save_settings()
        log.info("what's new: %s", "seen" if seen else "skipped (shows again next time)")
        if getattr(self.app, "tour", None) is self:
            self.app.tour = None

    def _show(self, step):
        """Open step `step`'s place and frame it; False if it can't be found."""
        _, where, spots, title, text = step
        app = self.app
        try:
            app._show_tab(where[0])
            if len(where) > 1:
                app._show_overlay_tab(where[1])
            app.root.update_idletasks()
            widgets = []
            for name in spots:
                found = SPOTS[name](app)
                widgets += found if isinstance(found, list) else [found]
            widgets = [w for w in widgets if w is not None and w.winfo_exists()]
        except Exception:
            log.debug("what's new: %s can't be shown", title, exc_info=True)
            return False
        if not widgets:
            return False
        self.target = widgets
        scroll_to(widgets[0])
        app.root.update_idletasks()
        self.title.configure(text=title)
        self.text.configure(text=text)
        self.count.configure(text=f"{self.i + 1} of {len(self.steps)}")
        self.next_button.configure(text="Done" if self.i == len(self.steps) - 1 else "Next")
        self.phase = 0.0
        self._place_card()
        if self.pulse_job is None:
            self._pulse()
        return True

    # ------------------------------------------------------------ the frame and the card

    def rect(self):
        """The framed widgets' outline (x0, y0, x1, y1) in the app's window."""
        root = self.app.root
        rx, ry = root.winfo_rootx(), root.winfo_rooty()
        boxes = [(w.winfo_rootx() - rx, w.winfo_rooty() - ry, w.winfo_rootx() - rx + w.winfo_width(),
                  w.winfo_rooty() - ry + w.winfo_height()) for w in self.target if w.winfo_ismapped()]
        if not boxes:
            return None
        return (min(b[0] for b in boxes) - 4, min(b[1] for b in boxes) - 4,
                max(b[2] for b in boxes) + 4, max(b[3] for b in boxes) + 4)

    def _pulse(self):
        self.pulse_job = None
        try:
            if not self.card.winfo_exists():
                return
            r = self.rect()
        except tk.TclError:
            return
        if r is None:
            for e in self.edges:
                e.place_forget()
        else:
            x0, y0, x1, y1 = r
            p = (1 - math.cos(2 * math.pi * self.phase / PULSE_EVERY)) / 2
            color = mix(T.ACCENT, "#ffffff", 0.15 + 0.6 * p)
            width = EDGE + round(2 * p)
            for e, (x, y, w, h) in zip(self.edges, ((x0, y0, x1 - x0, width), (x0, y1 - width, x1 - x0, width),
                                                    (x0, y0, width, y1 - y0), (x1 - width, y0, width, y1 - y0))):
                e.configure(bg=color)
                e.place(x=x, y=y, width=max(1, w), height=max(1, h))
                e.lift()
        self.phase += PULSE_MS / 1000
        if self.app.root.state() in ("withdrawn", "iconic"):
            self.end(seen=False)                     # (the window went to the tray: next time)
            return
        self.pulse_job = self.app.root.after(PULSE_MS, self._pulse)

    def _place_card(self):
        """The card beside the framed widgets: on their right if there's room in the window, else
        on their left, else under them."""
        root, card = self.app.root, self.card
        card.update_idletasks()
        cw, ch = max(CARD_W, card.winfo_reqwidth()), card.winfo_reqheight()
        r = self.rect() or (0, 0, 0, 0)
        rx, ry, rw, rh = root.winfo_rootx(), root.winfo_rooty(), root.winfo_width(), root.winfo_height()
        x0, y0, x1, y1 = r
        if x1 + 12 + cw <= rw:
            x, y = x1 + 12, y0
        elif x0 - 12 - cw >= 0:
            x, y = x0 - 12 - cw, y0
        else:
            x, y = max(0, min(x0, rw - cw)), y1 + 12
        y = max(0, min(y, rh - ch - 8))
        card.geometry(f"{cw}x{ch}+{rx + x}+{ry + y}")
        card.deiconify()
        card.lift()
        card.focus_set()


def scroll_to(widget):
    """Scroll the page `widget` is on (theme.scrolled) so that it shows, near the top."""
    w = widget
    while w is not None and not isinstance(w, tk.Toplevel) and w.master is not None:
        if isinstance(w.master, tk.Canvas) and w.winfo_class() == "Frame":
            canvas, inner = w.master, w
            total = max(1, inner.winfo_reqheight())
            y = widget.winfo_rooty() - inner.winfo_rooty()
            if total > canvas.winfo_height():
                canvas.yview_moveto(max(0.0, (y - 20) / total))
            return
        w = w.master


def start(app, steps=None, remember=True):
    """The tour of `steps` (the ones not seen yet), unless one is on already or there's nothing."""
    if getattr(app, "tour", None) is not None:
        return None
    steps = pending(app.settings.get(SEEN)) if steps is None else steps
    if not steps:
        return None
    app.tour = Tour(app, steps, remember)
    return app.tour

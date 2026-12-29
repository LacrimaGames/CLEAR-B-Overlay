"""This is new: after an update, a short tour of what changed, in the app itself.

The first time the app starts after an update, a card says "This is new:" and goes through each new
setting, hotkey or tool: it opens the tab it's on, scrolls to it, and pulses a glowing frame around
it. Next goes to the next one; Skip stops (it shows again at the next start); "Don't show this again
for this update's changes" stops it for good. Going through to the end counts as seen too. New
installs don't get it (everything is new to them). Settings, Show what's new plays it again.

Every update with new settings, hotkeys or functions adds its steps to STEPS: (version, where,
spots, title, text). `where` opens the place ([top or tool tab, Overlays tab's own tab]); `spots`
are names in SPOTS, each giving the widget(s) to frame (their outline together).

A test build can play the newest version's tour once more, even where an earlier test build marked it as
seen: tools/build_exe.py puts AGAIN_FILE in it (CLEARB_TOUR). A release never has it.

Only the app's window is touched: nothing here reads or does anything in the game.
"""
import logging
import math
import sys
import tkinter as tk
from tkinter import ttk

from . import __version__, plugins as PG, safety as S, theme as T
from .storage import asset

log = logging.getLogger("whats new")

SEEN = "whats_new_seen"          # the app's setting: the newest version whose tour was seen
AGAIN = "whats_new_again"        # ... and the test build whose tour was seen (again())
AGAIN_FILE = "show-whats-new.txt"
PULSE_MS = 50                    # the frame's pulse redraws this often
PULSE_EVERY = 1.2                # seconds a pulse takes
EDGE = 3                         # the frame's thickness
CARD_W = 330

STEPS = [
    ("1.21.0", ("prices",), ("wishlist",), "Wishlist",
     "Add items to your Wishlist and set the maximum price you are willing to pay. When an item is listed at or "
     "below that price, an in-game notification shows the stall location on the map. Add items here or select "
     "Add to Wishlist from an item’s price panel."),
    ("1.21.0", ("prices",), ("point_prices",), "Prices on hover",
     "In another player’s stall, compare the selected listing with the bazaar median and the cheapest listing "
     "elsewhere, or find the stall with the best price. In your inventory, depository, or Material Tank, view an "
     "item’s price and the total value of your stack."),
    ("1.21.0", ("runs",), ("run_log",), "Run Log",
     "Track Macca, every item drop at its usual bazaar price, XP, and per-hour earnings from dungeon runs and "
     "farming sessions. A compact overlay displays live totals, with a Finish Run Now option. Each run gets a "
     "summary, and your run history and weekly totals are saved here."),
    ("1.21.0", ("runs",), ("run_gap",), "When a run ends",
     "Set how long you must remain outside a dungeon before the run ends and its summary appears (2 minutes by "
     "default). This setting is also available under ⚙ in the Run overlay."),
    ("1.21.0", ("fusion",), ("fusion",), "Fusion Helper",
     "Search for a demon to see every fusion pair that creates it. Green means both demons are in your COMP; "
     "amber means one is. You can also select What Can I Fuse? to use the demons in your COMP. Press Ctrl+J to "
     "open the Fusion Helper in-game."),
    ("1.21.0", ("hotkeys",), ("new_hotkeys",), "Two new hotkeys",
     "Press Ctrl+R to start or stop a farming run (Run Log), or Ctrl+J to open the Fusion Helper in-game."),
    ("1.21.0", ("overlays", "recap"), ("recap",), "Death Recap",
     "After you die, review the damage you took during the previous 5 seconds: attacker and skill, damage "
     "dealt, your HP after each hit, healing (in green), and your distance from the killing enemy."),
    ("1.21.0", ("overlays", "bag"), ("bag",), "Bag Space",
     "Displays a badge showing your remaining inventory slots. It turns orange and plays a chime at 5 free slots "
     "or fewer, then flashes red when your inventory is full."),
    ("1.21.0", ("overlays", "bag"), ("supplies",), "Supplies",
     "Track essential supplies and set a minimum quantity for each. An in-game badge lists items below their "
     "target quantity, a chime plays when supplies run low, and a warning appears if you enter a dungeon without "
     "enough."),
    ("1.21.0", ("overlays", "party"), ("party_down",), "When a party member dies",
     "A downed party member’s frame flashes red and displays DOWN until they are revived. An in-game banner "
     "identifies the member, and an alert sound plays once per death. Designed for healers and support players. "
     "This requires the Party Overlay."),
    ("1.21.0", ("overlays", "target"), ("target_distance",), "Distance to your target",
     "Displays the target’s distance and HP percentage. Distance is green within the configured range and red "
     "when beyond it. The Focus Target frame also shows this information."),
    ("1.21.0", ("quests",), ("quest_tab",), "The Quest Tracker has its own tab",
     "The Quest Tracker toggle and your hidden quests have moved here from the Dungeon Guide page."),
    ("1.21.0", ("gear",), ("previews",), "Every tool has a preview",
     "Each tool now has a live-style preview on the right side of its page, similar to the overlay previews. "
     "Examples use sample items and data."),
    ("1.21.0", ("settings",), ("problem_popups",), "When a feature stops",
     "When Gear Swapper, Repair All, Auto Mixing, a warp, Store in Tank, or UI Fixer stops unexpectedly, an "
     "in-game notification explains what happened and how to resolve it. Clear this option to disable these "
     "notifications."),
    ("1.22.0", ("lookup",), ("lookup",), "Item Lookup",
     "Browse items obtained from tickets and vouchers, as well as gear dropped in dungeons. Each item includes "
     "three slots: S1 (set and set bonus), S2 (stats), and S3 (effects), plus its drop location. Search by name, "
     "ID, stat line, or location across one or all slots, and filter by equipment type (Ring, Top, Weapon, "
     "etc.). Select an item to see which tickets contain it."),
    ("1.22.0", ("lookup",), ("lookup_game",), "Item Lookup in-game",
     "Press Ctrl+I to open Item Lookup in-game. Use ⚙ to configure its width, text size, and result count. "
     "Hover over an item in your inventory, a depository box, the Material Tank, or a bazaar stall to view its "
     "slots. Hover over a ticket to see its contents and set bonus; select its button or press Ctrl+O to open "
     "the ticket here and view every included item and its stats."),
    ("1.22.0", ("lookup",), ("lookup_si",), "Your gear",
     "Show My Current Gear lists every equipped item, the source item for each slot (SI’d items are highlighted "
     "in purple), and each item’s tarot and soul stone. Press Ctrl+O while hovering over an SI’d item to list "
     "all SI’d items in your inventory and in depository boxes opened during this session."),
    ("1.22.0", ("lookup",), ("lookup_game",), "Another player's gear",
     "Hover over an item in the game’s Analyze window (Analyze → Human → Equipment) to see its slots and the "
     "source of its S2 and S3 stats. Select the label button or press Ctrl+O to list all gear worn by that "
     "player here. Item labels for your own inventory, depository boxes, and Material Tank are turned off by "
     "default. Select Also show item details in your inventory, boxes, and Material Tank to show them."),
    ("1.22.0", ("lookup",), ("lookup_saved",), "Saved gear sets and tarots",
     "Save your own or other people's gear sets by analyzing them: use Save As in the game’s Analyze window. "
     "Select a saved set here and choose Load "
     "Saved Gear Set to view it. Each item includes its tarot and soul stone effects, both here and in the "
     "in-game tooltip."),
    ("1.22.0", ("settings",), ("item_guard",), S.GUARD_TOUR_TITLE, S.GUARD_TOUR),
    ("1.22.0", ("plugins",), ("plugins",), "Plugins",
     "Enable only the plugins you use. Disabled plugins have no tab, do not read game data, and do not register "
     "hotkeys; their settings are preserved for when you enable them again. The app restarts after you confirm "
     "your selection. A short guide appears for each plugin you enable."),
    ("1.22.0", ("settings",), ("language",), "Language",
     "Choose the language of the app’s windows and overlays: English, Español or Português. The app "
     "restarts in the new language. Game names stay as the game shows them, and any text not translated yet "
     "stays in English."),
    ("1.23.0", ("callouts",), ("callout_place",), "Callouts for one location",
     "Limit a callout to one dungeon or zone with Only in, or choose Anywhere. Select Where I Am Now to fill "
     "in your current location. The built-in callouts now play only in Inside Abaddon, so a regular Baphomet "
     "elsewhere no longer triggers one."),
    ("1.23.0", ("overlays", "clock"), ("clock",), "Game Clock",
     "The game’s compass now shows the in-game time, the moon phase, and the server time (GMT+9). Choose one "
     "of three styles here: in the title bar, a strip with the next Full Moon, or a card with the time until "
     "the next Full Moon and New Moon."),
    ("1.23.0", ("overlays", "marker"), ("marker",), "Target Marker",
     "Your target is now marked in-game, so you can see it in a crowd or behind damage numbers. When it is out "
     "of view, an arrow at the edge of the game window points to it. Choose a style, a colour, and a size "
     "here. With Skill Range or Skill Colours, skills can also appear under your target."),
    ("1.23.0", ("overlays", "skill_range"), ("skill_range",), "Skill Range",
     "Skills that cannot reach your target now have a dark red cover that shows how much closer you need to "
     "be. It works on the game’s skill bar and on the Rotation Bar, also while you run. Your demon’s skills "
     "are measured from your demon. Turn each part on or off here."),
    ("1.23.0", ("overlays", "skill_colours"), ("skill_colours",), "Skill Colours",
     "Your skills now show how your target reacts to them: green for weak, yellow for resist, blue for null or "
     "absorb, and red for reflect. Skills without a colour do normal damage. Choose a style and your own "
     "colours here."),
    ("1.23.0", ("overlays", "enemies"), ("enemies",), "Enemy Tracker",
     "You can now see how many enemies are left in your dungeon room, which wave it is, and what opens the "
     "door, even if the game does not show them on low graphics settings. The Room Map shows where they are, "
     "and an arrow points to the nearest one when it is out of view. Turn each part on or off here."),
    ("1.23.0", ("guides",), ("guide_preview",), "Dungeon Guide with maps",
     "The Dungeon Guide now shows a map of the floor with your position and the enemies that are still alive. "
     "In 85 dungeons, a list of steps follows you automatically. Select a step to see its locations on the "
     "map."),
    ("1.23.0", ("guides",), ("guide_opens",), "How the guide opens",
     "By default, only the header opens when you enter a dungeon. Select the four arrows for the large guide, "
     "the small screen for the small guide, or – for the header only. Here you can choose how the guide opens."),
    ("1.23.0", ("overlays", "bag"), ("bag_tab",), "Bag and Supplies",
     "Bag Space and Supplies now have their own tab with a preview and a text size setting. They are also a "
     "separate plugin that you can turn on or off under Plugins."),
    ("1.23.0", ("overlays", "recap"), ("recap_tab",), "Death Recap",
     "The Death Recap now has its own tab with a preview and settings for its width and text size. It is also "
     "a separate plugin that you can turn on or off under Plugins."),
    ("1.23.0", ("teleport",), ("teleport_window",), "Teleport Window",
     "Your Ariadne’s Thread or Ariadne skill now opens one large window with every destination. Select a "
     "destination to warp there. This window replaces the small teleport bar and its groups. The destinations "
     "you had there are now your favourites (★). Choose one of three styles here. The preview shows your own "
     "destinations."),
    ("1.23.0", ("runs",), ("run_log",), "Entries in the Run Log",
     "If you enter a dungeon several times during one run, the Run Log now shows how many times you entered "
     "and how long each entry took on average. You can see this on the overlay, in the summary, and under "
     "Recent runs."),
]


def _preview(app, key):
    """The whole card of Overlays tab `key`'s preview (its picture stands in a scene of it)."""
    return app.preview_canvases[key].master.master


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
    "guide_preview": lambda app: app.guides_page.preview.card,
    "guide_opens": lambda app: app.guides_page.opens_line,
    "bag_tab": lambda app: [app.ov_ticks["bag_enabled"].master, _preview(app, "bag")],
    "recap_tab": lambda app: [app.ov_ticks["recap_enabled"].master, _preview(app, "recap")],
    "target_distance": lambda app: app.ov_ticks["target_distance"],
    "problem_popups": lambda app: app.problem_tick,
    "item_guard": lambda app: app.guard_tick,
    "lookup": lambda app: app.lookup_page.card,
    "lookup_game": lambda app: [t for t, _ in app.lookup_page.ticks.values()],
    "lookup_si": lambda app: app.lookup_page.si_button,
    "lookup_saved": lambda app: app.lookup_page.saved_box,
    "language": lambda app: app.language_box.master,
    "callout_place": lambda app: app.callouts_page.place_row,
    "clock": lambda app: [app.ov_ticks["clock_enabled"].master, _preview(app, "clock")],
    "enemies": lambda app: [app.ov_ticks["enemies_left_enabled"].master, _preview(app, "enemies")],
    "marker": lambda app: [app.ov_ticks["marker_enabled"].master, _preview(app, "marker")],
    "skill_range": lambda app: [app.ov_ticks["range_hotbar"].master, _preview(app, "skill_range")],
    "skill_colours": lambda app: [app.ov_ticks["colours_hotbar"].master, _preview(app, "skill_colours")],
    "teleport_window": lambda app: app.teleports.window_card,
    "plugins": lambda app: app.tab_buttons["plugins"],
}
# spots that are only there while their plugin is on: skipped when it is off
SPOT_PLUGIN = {"party_down": "combat", "target_distance": "combat"}


def may_show(app, step):
    """Whether `step`'s place and every part it frames belong to plugins that are on."""
    _, where, spots, _, _ = step
    return PG.place_on(app, where) and all(PG.on(app, SPOT_PLUGIN[n]) for n in spots if n in SPOT_PLUGIN)


def version_key(v):
    out = []
    for part in str(v or "").split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        out.append(int(digits) if digits else 0)
    return tuple(out)


def pending(seen, steps=STEPS):
    """The steps of the versions newer than `seen` (all of them when nothing was seen)."""
    return [s for s in steps if version_key(s[0]) > version_key(seen)]


def again():
    """The name of a test build that plays the newest tour once more, or "": any other."""
    try:
        with open(asset(AGAIN_FILE), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def due(settings, steps=STEPS):
    """The steps to show at a start: the versions' not seen yet, or in such a test build the newest's."""
    left = pending(settings.get(SEEN), steps)
    build = "" if left else again()
    return left or (newest_steps(steps) if build and settings.get(AGAIN) != build else [])


def latest(steps=STEPS):
    """The newest version with steps (or the app's own, if newer)."""
    newest = max((s[0] for s in steps), key=version_key, default=__version__)
    return max(newest, __version__, key=version_key)


def newest_steps(steps=STEPS):
    """The newest version's steps (Show what's new)."""
    newest = max((s[0] for s in steps), key=version_key, default=None)
    return [s for s in steps if s[0] == newest]


class Tour:
    """The tour of `steps` over the app's window. `remember`: finishing it (or the checkbox) keeps
    that it was seen."""

    def __init__(self, app, steps, remember=True):
        self.over = False                           # (ended: no step could be shown, say)
        # (the steps of plugins that are off left out first: "3 of 5" counts what is shown)
        self.app, self.steps, self.remember = app, [s for s in steps if may_show(app, s)], remember
        self.i = -1
        body = self._build_card("THIS IS NEW:")
        self.v_done = tk.BooleanVar(value=False)
        if remember:
            ttk.Checkbutton(body, text="Don't show this again for this update's changes", style="Card.TCheckbutton",
                            variable=self.v_done).pack(anchor="w", pady=(10, 0))
        buttons = tk.Frame(body, bg=T.CARD)
        buttons.pack(fill="x", pady=(10, 0))
        self.next_button = ttk.Button(buttons, text="Next", style="Accent.TButton", command=self.next)
        self.next_button.pack(side="right")
        ttk.Button(buttons, text="Skip", style="Ghost.TButton", command=self.skip).pack(side="right", padx=(0, 6))
        self.card.bind("<Escape>", lambda e: self.skip())
        self.card.bind("<Return>", lambda e: self.next())
        log.info("what's new: %d steps", len(self.steps))
        self.next()

    def _build_card(self, head):
        """The card (hidden until a step shows) and the frame's four edges: the heading `head`,
        the step count, the title and the text; the body, for what each tour adds below."""
        self.target = None              # the widgets framed now
        self.pulse_job = None
        self.phase = 0.0
        root = self.app.root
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
        self.head = T.label(top, head, fg=T.ACCENT_HI, font=T.FONT_LABEL)
        self.head.pack(side="left")
        self.count = T.label(top, "", fg=T.FAINT, font=T.FONT_SMALL)
        self.count.pack(side="right")
        self.title = T.label(body, "", font=T.FONT_HEAD, anchor="w", justify="left", wraplength=CARD_W - 30)
        self.title.pack(fill="x", pady=(4, 2))
        self.text = T.label(body, "", fg=T.MUTED, anchor="w", justify="left", wraplength=CARD_W - 30)
        self.text.pack(fill="x")
        return body

    def _open_place(self, where, spots, find, title):
        """Open a step's tab (and Overlays tab) and scroll to its widgets (find(spot name): a
        widget or a list); they become the framed ones. False if none can be found."""
        app = self.app
        try:
            app._show_tab(where[0])
            if len(where) > 1:
                app._show_overlay_tab(where[1])
            app.root.update_idletasks()
            widgets = []
            for name in spots:
                found = find(name)
                widgets += found if isinstance(found, list) else [found]
            widgets = [w for w in widgets if w is not None and w.winfo_exists()]
        except Exception:
            log.debug("tour: %s can't be shown", title, exc_info=True)
            return False
        if not widgets:
            return False
        self.target = widgets
        scroll_to(widgets[0])
        app.root.update_idletasks()
        return True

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
        self.over = True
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
            build = again()
            if build:
                self.app.settings[AGAIN] = build
            self.app.save_settings()
        log.info("what's new: %s", "seen" if seen else "skipped (shows again next time)")
        if getattr(self.app, "tour", None) is self:
            self.app.tour = None

    def _show(self, step):
        """Open step `step`'s place and frame it; False if it can't be found."""
        _, where, spots, title, text = step
        app = self.app
        if not may_show(app, step):
            return False                            # (its plugin is off: plugins.py)
        if not self._open_place(where, spots, lambda name: SPOTS[name](app), title):
            return False
        self.title.configure(text=title)
        self.text.configure(text=text)
        self.count.configure(text=f"step {self.i + 1} of {len(self.steps)}")      # (as the plugin guides')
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
            color = T.mix(T.ACCENT, "#ffffff", 0.15 + 0.6 * p)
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
        keep_above(card, root)
        card.lift()
        card.focus_set()


def keep_above(card, root):
    """Make Windows keep `card` above the app's window (as its owned window), so that the app's
    window, brought back to the front, doesn't cover it; it doesn't rise above the game. (Tk's
    transient doesn't do this for a window without a title bar.)"""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        user32 = ctypes.windll.user32
        user32.GetAncestor.restype = ctypes.c_void_p
        user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
        own = user32.GetAncestor(card.winfo_id(), 2)            # GA_ROOT: the window itself
        owner = user32.GetAncestor(root.winfo_id(), 2)
        if own and owner:
            user32.SetWindowLongPtrW(own, -8, owner)            # GWLP_HWNDPARENT: its owner
    except Exception:
        log.debug("the card can't be kept above the window", exc_info=True)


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
    steps = due(app.settings) if steps is None else steps
    if not steps:
        return None
    tour = Tour(app, steps, remember)
    app.tour = None if tour.over else tour          # (none of its steps could be shown: it's over)
    return app.tour

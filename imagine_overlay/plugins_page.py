"""The Plugins tab, the window that asks once which plugins to use, and the plugins' guides
(plugins.py says what a plugin is and what turning one off does).

The tab: a card per plugin (what it does, what it adds, On or Off, Turn on / Turn off). Changes
wait in a bar at the bottom until Apply now, which restarts the app (App.apply_plugins).

The first start after the update (or of a new install), before the app's window is built: every
plugin with a tick; a returning player's are ticked by what they use (plugins.used), a new player's
are a few to start with. Nothing is deleted whatever is unticked.

The guide (PluginTour): like the "This is new:" tour (whatsnew.Tour: the same card and pulsing
frame), a plugin at a time, each step opening its tab; Skip <plugin> goes on to the next plugin,
Skip all ends it. Only the app's window is touched: nothing here reads or does anything in the game.
"""
import logging
import tkinter as tk
from tkinter import ttk

from . import i18n as L, plugins as PG, theme as T, whatsnew as WN
from .winutil import work_area

log = logging.getLogger("plugins")

CARD_TEXT_W = 290        # a card's text wraps at this width
COLUMNS = 3


class PluginsPage:
    """The Plugins tab."""

    def __init__(self, app, parent):
        self.app = app
        self.frame = tk.Frame(parent, bg=T.BG)
        self.now = set(PG.turned_on(app.settings))       # (as the app runs now)
        self.wanted = set(self.now)                      # (after Apply)
        self.cards = {}
        self.wrapped = []                    # the cards' texts, wrapped to a column's width

        self.bar = tk.Frame(self.frame, bg=T.ACCENT_SOFT, highlightthickness=1, highlightbackground=T.ACCENT)
        inner = tk.Frame(self.bar, bg=T.ACCENT_SOFT, padx=14, pady=9)
        inner.pack(fill="x")
        self.bar_text = T.label(inner, "", bg=T.ACCENT_SOFT, font=T.FONT_BOLD, wraplength=520, justify="left")
        self.bar_text.pack(side="left")
        self.apply_button = ttk.Button(inner, text="Apply Now", style="Accent.TButton", command=self.apply)
        self.apply_button.pack(side="right")
        ttk.Button(inner, text="Undo All", style="Ghost.TButton", command=self.undo_all).pack(side="right", padx=(0, 8))

        outer, content = T.scrolled(self.frame)
        outer.pack(fill="both", expand=True)
        head = T.card(content, fill="x", pady=(0, 10))
        body = tk.Frame(head, bg=T.CARD, padx=16, pady=12)
        body.pack(fill="x")
        T.label(body, "Plugins", font=T.FONT_HEAD).pack(anchor="w")
        T.paragraph(body, "Turn on the features you use. A disabled plugin has no tab, reads nothing from the "
                          "game, and uses no hotkeys. Its settings and saved data are kept for when you turn "
                          "it on again. Select Apply Now to confirm your selection. The app will then restart.").pack(fill="x", pady=(2, 0))
        core = tk.Frame(body, bg=T.CARD)
        core.pack(fill="x", pady=(8, 0))
        T.label(core, "Always on:", fg=T.FAINT, font=T.FONT_SMALL).pack(side="left")
        T.label(core, PG.CORE, fg=T.MUTED, font=T.FONT_SMALL).pack(side="left", padx=(6, 0))

        grid = tk.Frame(content, bg=T.BG)
        grid.pack(fill="both", expand=True)
        # The cards' text wraps at a column's width, worked out from the grid's own width (its
        # window's): not from each card's, which its text's width changes in turn (two widths taking
        # turns for ever, the window frozen).
        grid.bind("<Configure>", lambda e: self._wrap(e.width))
        for col in range(COLUMNS):
            grid.columnconfigure(col, weight=1, uniform="p")
        for i, p in enumerate(PG.PLUGINS):
            card = self._card(grid, p)
            card.grid(row=i // COLUMNS, column=i % COLUMNS, sticky="nsew", pady=(0, 10),
                      padx=(0 if i % COLUMNS == 0 else 5, 0 if i % COLUMNS == COLUMNS - 1 else 5))
        self.status = T.label(content, "", bg=T.BG, fg=T.RED, wraplength=700, justify="left")
        self.status.pack(anchor="w")
        for key in self.cards:
            self._draw(key)
        self._draw_bar()

    def _card(self, parent, p):
        c = tk.Frame(parent, bg=T.CARD, highlightthickness=1, highlightbackground=T.BORDER)
        body = tk.Frame(c, bg=T.CARD, padx=14, pady=11)
        body.pack(fill="both", expand=True)
        top = tk.Frame(body, bg=T.CARD)
        top.pack(fill="x")
        name = T.label(top, p.name, font=T.FONT_HEAD)
        pill = T.pill(top, "")
        pill.pack(side="right")
        name.pack(side="left")                     # (last: a long name wraps, the pill stays whole)
        what = T.label(body, p.what, fg=T.MUTED, wraplength=CARD_TEXT_W, justify="left")
        what.pack(anchor="w", pady=(6, 0))
        self.wrapped.append(what)
        for i, text in enumerate(PG.adds_lines(p)):
            line = T.label(body, text, fg=T.FAINT, font=T.FONT_SMALL, wraplength=CARD_TEXT_W, justify="left")
            line.pack(anchor="w", pady=(4 if i == 0 else 0, 0))
            self.wrapped.append(line)
        tk.Frame(body, bg=T.CARD, height=8).pack(fill="x")
        foot = tk.Frame(body, bg=T.CARD)
        foot.pack(fill="x", side="bottom")
        button = ttk.Button(foot, text="", command=lambda k=p.key: self.toggle(k))
        button.pack(side="left")
        guide = T.label(foot, "Show Guide", fg=T.ACCENT_HI, font=T.FONT_SMALL, cursor="hand2")
        guide.bind("<Button-1>", lambda e, k=p.key: self.app._plugin_guides([k], remember=False))
        self.cards[p.key] = {"frame": c, "pill": pill, "button": button, "guide": guide}
        return c

    def _wrap(self, grid_width):
        # a column: the grid less the gaps between cards (10), less a card's border and padding
        width = max(120, (grid_width - 10 * (COLUMNS - 1)) // COLUMNS - 2 - 28 - 12)
        for label in self.wrapped:
            if int(label.cget("wraplength")) != width:
                label.configure(wraplength=width)

    def _draw(self, key):
        w = self.cards[key]
        now, wanted = key in self.now, key in self.wanted
        if now != wanted:
            text, color = ("On after Apply" if wanted else "Off after Apply"), T.ACCENT_HI
            w["button"].configure(text="Undo", style="Small.TButton")
            w["frame"].configure(highlightbackground=T.ACCENT)
        else:
            text, color = ("On", T.GREEN) if now else ("Off", T.FAINT)
            w["button"].configure(text="Turn Off" if now else "Turn On",
                                  style="Small.TButton" if now else "Accent.TButton")
            w["frame"].configure(highlightbackground=T.BORDER)
        w["pill"].configure(text=text, fg=color, highlightbackground=color)
        if now and wanted and key in PG.GUIDES:
            w["guide"].pack(side="right")
        else:
            w["guide"].pack_forget()

    def changes(self):
        """[(name, "on" | "off")] waiting for Apply, in the plugins' order."""
        return [(p.name, "on" if p.key in self.wanted else "off") for p in PG.PLUGINS
                if (p.key in self.wanted) != (p.key in self.now)]

    def _draw_bar(self):
        changes = self.changes()
        if not changes:
            self.bar.pack_forget()
            return
        n = len(changes)
        # (each piece translated on its own: put together, no translation would match the whole)
        self.bar_text.configure(text=L.tr(f"{n} pending changes: " if n > 1 else f"{n} pending change: ")
                                + ", ".join(f"{L.tr(name)} {L.tr(state)}" for name, state in changes)
                                + L.tr(".  The app will restart once the selection has been confirmed."))
        if not self.bar.winfo_ismapped():
            self.bar.pack(side="bottom", fill="x", pady=(10, 0))

    def toggle(self, key):
        self.wanted ^= {key}
        self.status.configure(text="")
        self._draw(key)
        self._draw_bar()

    def undo_all(self):
        self.wanted = set(self.now)
        self.status.configure(text="")
        for key in self.cards:
            self._draw(key)
        self._draw_bar()

    def apply(self):
        if not self.changes():
            return
        why = self.app.apply_plugins([k for k in PG.KEYS if k in self.wanted])
        if why:
            self.status.configure(text=why)


class FirstStart:
    """Asked once, before the app's window is built: which plugins to use. wait() gives
    ([keys ticked], [keys the player is known to use: their guides aren't shown])."""

    WIDTH = 580
    TITLE_BAR = 40           # what Windows adds around it: the title bar and the borders
    ROWS_LEAST = 120         # the plugins' list is never lower than this

    def __init__(self, app, returning):
        self.app, self.returning = app, returning
        self.rows = PG.first_choice(app.settings, returning)
        self.known = [p.key for p, ticked, _ in self.rows if returning and ticked]
        self.result = None
        root = app.root
        root.withdraw()
        win = self.win = tk.Toplevel(root)
        win.title("CLEAR-B Overlay: plugins")
        win.configure(bg=T.CARD)
        win.resizable(False, False)
        T.dark_title_bar(win)
        tk.Frame(win, bg=T.ACCENT, height=4).pack(fill="x")
        head = tk.Frame(win, bg=T.CARD)
        head.pack(fill="x", padx=20, pady=(16, 0))
        T.label(head, "◆", fg=T.ACCENT_HI, font=(T.FONT_TITLE[0], 20)).pack(side="left", anchor="n", padx=(0, 10))
        titles = tk.Frame(head, bg=T.CARD)
        titles.pack(side="left", fill="x", expand=True)
        T.label(titles, "Choose your plugins", font=T.FONT_TITLE).pack(anchor="w")
        T.label(titles,
                "This window is shown once after this update" if returning else "This window is shown once, at the "
                                                                          "first start",
                fg=T.MUTED, font=T.FONT_SMALL).pack(anchor="w")
        text = ("CLEAR-B now loads only the plugins you select, reducing its resource usage. Your currently used "
                "plugins are already selected. Your settings, buffs, rotations, demon pictures, and saved sets "
                "are preserved regardless of what you choose here." if returning else
                "CLEAR-B loads only the plugins you select to keep resource usage low. Select the features you "
                "want to use; a short guide for each enabled plugin appears when the app opens.")
        about = T.label(win, text, fg=T.MUTED, wraplength=self.WIDTH - 40, justify="left")
        about.pack(anchor="w", padx=20, pady=(12, 8))
        T.label(win, ("You can change this selection at any time on the Plugins tab. A short guide appears when "
                      "you enable a plugin."),
                fg=T.FAINT, font=T.FONT_SMALL, wraplength=self.WIDTH - 40, justify="left").pack(
            anchor="w", padx=20, pady=(12, 0))
        foot = tk.Frame(win, bg=T.CARD)
        foot.pack(fill="x", padx=20, pady=(12, 16))
        ttk.Button(foot, text="Start with Selected Plugins", style="Accent.TButton",
                   command=self.chosen).pack(side="right")
        ttk.Button(foot, text="Keep Everything On" if returning else "Turn Everything On", style="TButton",
                   command=self.everything).pack(side="right", padx=(0, 8))
        # The plugins, between them: as tall as the screen has room for beside the rest, and scrolling
        # when that's too little (a small laptop's), so the buttons are always on the screen.
        win.update_idletasks()
        left, top, across, down = work_area(win)
        room = down - self.TITLE_BAR - win.winfo_reqheight()
        self.list, rows = T.scrolled(win, bg=T.CARD, max_height=max(self.ROWS_LEAST, room))
        self.list.pack(fill="x", padx=20, after=about)
        foot.lift()                                          # (Tab: the plugins first, then the buttons)
        tk.Frame(rows, bg=T.CARD, width=self.WIDTH - 40, height=1).pack()      # (as wide as the text above)
        self.vars = {}
        for p, ticked, why in self.rows:
            r = tk.Frame(rows, bg=T.CARD)
            r.pack(fill="x", pady=(4, 0))
            var = self.vars[p.key] = tk.BooleanVar(master=win, value=ticked)
            ttk.Checkbutton(r, text=p.name, style="Card.TCheckbutton", variable=var).pack(side="left")
            T.label(r, why, fg=T.GREEN if ticked and returning else T.FAINT, font=T.FONT_SMALL).pack(side="right")
            if not returning:
                T.label(rows, p.what, fg=T.FAINT, font=T.FONT_SMALL, wraplength=self.WIDTH - 70,
                        justify="left").pack(anchor="w", padx=(24, 0))
        win.protocol("WM_DELETE_WINDOW", self.chosen)        # (closed: the ticks as they are)
        win.bind("<Return>", lambda e: self.chosen())
        win.update_idletasks()
        self.list.fit()
        win.update_idletasks()
        w, h = max(self.WIDTH, win.winfo_reqwidth()), win.winfo_reqheight()
        x = left + (across - w) // 2
        y = top + max(0, (down - self.TITLE_BAR - h) // 3)
        win.geometry(f"{w}x{h}+{x}+{y}")
        win.lift()
        win.focus_force()

    def chosen(self):
        self.result = [k for k in PG.KEYS if self.vars[k].get()]
        self.win.destroy()

    def everything(self):
        self.result = list(PG.KEYS)
        self.win.destroy()

    def wait(self):
        self.win.wait_window()
        self.app.root.deiconify()
        keys = self.result if self.result is not None else [p.key for p, ticked, _ in self.rows if ticked]
        log.info("plugins chosen at the first start (%s player)", "returning" if self.returning else "new")
        return keys, self.known


class PluginTour(WN.Tour):
    """The guides of `keys`, one plugin after the other, over the app's window. `remember`: those
    passed or skipped aren't due any more (plugins.guide_done)."""

    def __init__(self, app, keys, remember=True):
        self.over = False
        self.app, self.remember = app, remember
        self.keys = [k for k in keys if k in PG.GUIDES]
        # (a step whose place belongs to a plugin that's off: left out first, so the counts are right)
        self.steps = [(k,) + tuple(step) for k in self.keys for step in PG.GUIDES[k] if PG.place_on(app, step[0])]
        self.done = set()
        self.i = -1
        body = self._build_card("")
        self.queue = tk.Frame(body, bg=T.CARD_HI)
        self.queue_at = T.label(self.queue, "", bg=T.CARD_HI, font=T.FONT_BOLD)
        self.queue_at.pack(anchor="w", padx=8, pady=(6, 0))
        self.queue_next = T.label(self.queue, "", bg=T.CARD_HI, fg=T.MUTED, font=T.FONT_SMALL,
                                  wraplength=WN.CARD_W - 50, justify="left")
        self.queue_next.pack(anchor="w", padx=8, pady=(0, 6))
        self.buttons = tk.Frame(body, bg=T.CARD)
        self.buttons.pack(fill="x", pady=(10, 0))
        self.next_button = ttk.Button(self.buttons, text="Next", style="Accent.TButton", command=self.next)
        self.next_button.pack(side="right")
        self.skip_one = ttk.Button(self.buttons, text="Skip", style="Ghost.TButton", command=self.skip_plugin)
        self.skip_one.pack(side="right", padx=(0, 6))
        self.skip_every = ttk.Button(self.buttons, text="Skip All", style="Ghost.TButton", command=self.skip)
        if len(self.keys) > 1:
            self.skip_every.pack(side="left")
        self.card.bind("<Escape>", lambda e: self.skip())
        self.card.bind("<Return>", lambda e: self.next())
        log.info("plugin guides: %s", ", ".join(self.keys))
        self.next()

    # ------------------------------------------------------------ the steps

    def _own(self, key):
        return [j for j, s in enumerate(self.steps) if s[0] == key]

    def _passed(self):
        """The plugins whose steps are all behind: their guides are done."""
        passed = [k for k in self.keys if k not in self.done and all(j < self.i for j in self._own(k))]
        self._mark(passed)

    def _mark(self, keys):
        keys = [k for k in keys if k not in self.done]
        if not keys:
            return
        self.done.update(keys)
        if self.remember:
            PG.guide_done(self.app.settings, keys)
            self.app.save_settings()

    def next(self):
        self.i += 1
        while self.i < len(self.steps):
            self._passed()
            if self._show(self.steps[self.i]):
                return
            self.i += 1                     # (its place isn't there: on to the next one)
        self._passed()
        self.end(seen=True)

    def skip_plugin(self):
        """Skip <plugin>: on to the next plugin's guide."""
        if 0 <= self.i < len(self.steps):
            self.i = self._own(self.steps[self.i][0])[-1]
        self.next()

    def skip(self):
        """Skip all (and Escape): none of them shows again by itself (Show its guide on the tab does)."""
        self._mark(self.keys)
        self.end(seen=True)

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
        log.info("plugin guides: %s", "done" if seen else "stopped (the rest shows next time)")
        if getattr(self.app, "tour", None) is self:
            self.app.tour = None

    def _show(self, step):
        key, where, spots, title, text = step
        app = self.app
        if not PG.place_on(app, where) or not self._open_place(where, spots, lambda name: PG.spot(app, name), title):
            return False
        plugin = PG.BY_KEY[key]
        own = self._own(key)
        self.head.configure(text=L.tr("GETTING STARTED: ") + L.tr(plugin.name).upper())
        self.count.configure(text=f"step {own.index(self.i) + 1} of {len(own)}" if len(own) > 1 else "")
        self.title.configure(text=title)
        self.text.configure(text=text)
        if len(self.keys) > 1:
            at = self.keys.index(key)
            later = [(f"{PG.BY_KEY[k].name} ({len(self._own(k))} steps)" if len(self._own(k)) > 1 else
                      f"{PG.BY_KEY[k].name} ({len(self._own(k))} step)")
                     for k in self.keys[at + 1:]]
            self.queue_at.configure(text=f"Plugin {at + 1} of {len(self.keys)}")
            self.queue_next.configure(text=(L.tr("Then: ") + " · ".join(L.tr(t) for t in later)) if later
                                      else "The last one")
            if not self.queue.winfo_ismapped():
                self.queue.pack(fill="x", pady=(10, 0), before=self.buttons)
            self.skip_one.configure(text=f"Skip {plugin.name}")
        else:
            self.skip_one.configure(text="Skip")
        self.next_button.configure(text="Done" if self.i == len(self.steps) - 1 else "Next")
        self.phase = 0.0
        self._place_card()
        if self.pulse_job is None:
            self._pulse()
        return True

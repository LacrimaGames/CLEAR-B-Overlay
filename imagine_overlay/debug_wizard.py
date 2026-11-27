"""The "Create debug log" window: makes a debug zip in three steps, without settings to remember.

1. Pick the character the problem is about, and start: detailed logging goes on.
2. Make the problem happen in the game, then come back and click "Done logging": it goes off.
3. Describe the problem in a few words and save: the zip (debug.py) lands on the Desktop, with
   the description in it, to send to Lacrima on Discord.

Closing the window at any point turns detailed logging off again. Nothing is sent anywhere.
"""
import logging
import os
import time
import tkinter as tk
from tkinter import messagebox, ttk

from . import debug
from . import theme as T

log = logging.getLogger("debug")
DISCORD = ".lacrima"
MOST_MINUTES = 30          # logging stops by itself after this long (left running, e.g. away)


class DebugWizard:
    def __init__(self, app):
        self.app = app
        self.character = None
        self.started = None
        self.path = None
        self.top = tk.Toplevel(app.root, bg=T.BG)
        self.top.title("Create debug log")
        self.top.geometry("560x430")
        self.top.minsize(480, 380)
        self.top.protocol("WM_DELETE_WINDOW", self.close)
        T.dark_title_bar(self.top)
        self.body = tk.Frame(self.top, bg=T.BG, padx=18, pady=14)
        self.body.pack(fill="both", expand=True)
        self.step_choose()
        self.top.lift()
        self.top.focus_force()

    def _clear(self, title, step):
        for w in self.body.winfo_children():
            w.destroy()
        T.label(self.body, f"Step {step} of 3", bg=T.BG, fg=T.FAINT, font=T.FONT_LABEL).pack(anchor="w")
        T.label(self.body, title, bg=T.BG, font=T.FONT_TITLE).pack(anchor="w", pady=(2, 8))

    def _text(self, text, **kw):
        T.paragraph(self.body, text, bg=T.BG, **kw).pack(fill="x", pady=(0, 8))

    def _buttons(self):
        row = tk.Frame(self.body, bg=T.BG)
        row.pack(side="bottom", fill="x", pady=(10, 0))
        return row

    # ------------------------------------------------------------ 1: which character

    def step_choose(self):
        self._clear("Which character has the problem?", 1)
        self._text("A debug log records in detail what the app sees and does while you make the problem "
                   "happen. Pick the character it happens on, then start logging.")
        names, live = self.app._names()
        self.choice = tk.StringVar(value=self.app.current if self.app.current in names else (names[0] if names else ""))
        box = ttk.Combobox(self.body, textvariable=self.choice, state="readonly", width=30,
                           values=[f"{n}" + ("" if n in live else "  (not in game)") for n in names])
        box.pack(anchor="w", pady=(0, 8))
        box.bind("<<ComboboxSelected>>", lambda e: self.choice.set(self.choice.get().replace("  (not in game)", "")))
        if not live:
            self._text("No character is in game right now. Log in first, so the log can show what the app "
                       "sees there.", fg=T.FAINT, font=T.FONT_SMALL)
        row = self._buttons()
        ttk.Button(row, text="Start logging", style="Accent.TButton", command=self.start).pack(side="right")
        ttk.Button(row, text="Cancel", style="Ghost.TButton", command=self.close).pack(side="right", padx=8)

    def start(self):
        name = self.choice.get().replace("  (not in game)", "").strip()
        if not name:
            messagebox.showinfo("Create debug log", "Pick a character first.", parent=self.top)
            return
        self.character = name
        self.started = time.monotonic()
        self.app.debug_logging(True, about=name)
        log.info("=== debug log started: the problem is on %s ===", name)
        self.step_logging()

    # ------------------------------------------------------------ 2: make it happen

    def step_logging(self):
        self._clear("Logging is on", 2)
        self._text(f"Now go to the game and make the problem happen on {self.character}, the way it "
                   "usually does: open the window, use the skill, fight the enemy, whatever it takes. "
                   "Every step is being recorded.")
        self._text("Then come back to this window and click Done logging. You can leave this window open "
                   "behind the game.")
        self.clock = T.label(self.body, "", bg=T.BG, fg=T.GREEN, font=T.FONT_BOLD)
        self.clock.pack(anchor="w", pady=(4, 0))
        self._tick()
        row = self._buttons()
        ttk.Button(row, text="Done logging", style="Accent.TButton", command=self.done).pack(side="right")
        ttk.Button(row, text="Cancel", style="Ghost.TButton", command=self.close).pack(side="right", padx=8)

    def _tick(self):
        if self.started is None or not self.clock.winfo_exists():
            return
        secs = int(time.monotonic() - self.started)
        if secs >= MOST_MINUTES * 60:
            log.info("=== debug log stopped by itself after %s minutes ===", MOST_MINUTES)
            self.done(auto=True)
            return
        self.clock.configure(text=f"●  Recording for {secs // 60}:{secs % 60:02d}  "
                                  f"(stops by itself after {MOST_MINUTES} minutes)")
        self.top.after(1000, self._tick)

    def done(self, auto=False):
        if not auto:
            log.info("=== debug log done: %s ===", self.character)
        self.app.debug_logging(False)
        self.started = None
        self.step_describe(auto)

    # ------------------------------------------------------------ 3: describe and save

    def step_describe(self, auto=False):
        self._clear("What went wrong?", 3)
        if auto:
            self._text(f"Logging stopped by itself after {MOST_MINUTES} minutes. What it recorded until "
                       "then is kept.", fg=T.FAINT)
        self._text("Logging is off again. Describe the problem in a few words: what you did, what you "
                   "expected, and what happened instead.")
        row = self._buttons()
        ttk.Button(row, text="Save debug log", style="Accent.TButton", command=self.save).pack(side="right")
        ttk.Button(row, text="Cancel", style="Ghost.TButton", command=self.close).pack(side="right", padx=8)
        self.description = tk.Text(self.body, height=7, wrap="word", bg=T.CARD_HI, fg=T.TEXT,
                                   insertbackground=T.TEXT, relief="flat", font=T.FONT, padx=8, pady=6)
        self.description.pack(fill="both", expand=True)
        self.description.focus_set()

    def save(self):
        text = self.description.get("1.0", "end").strip()
        if not text:
            messagebox.showinfo("Create debug log", "Write a few words about the problem first.", parent=self.top)
            return
        try:
            self.path = debug.save_report(self.app, description=text, character=self.character)
        except Exception as e:
            log.exception("debug log failed")
            messagebox.showerror("Create debug log", f"Couldn't save the debug log: {e}", parent=self.top)
            return
        self.step_saved()

    def step_saved(self):
        for w in self.body.winfo_children():
            w.destroy()
        T.label(self.body, "Saved", bg=T.BG, font=T.FONT_TITLE).pack(anchor="w", pady=(2, 8))
        self._text(f"The debug log is on your Desktop:\n{os.path.basename(self.path)}")
        self._text(f"Send that zip to Lacrima on Discord (username {DISCORD}), as a file in a direct "
                   "message. It holds your description, the logs, your settings and what the app saw "
                   "in the game; your character names are in it, your Windows user name is not.")
        row = self._buttons()
        ttk.Button(row, text="Close", style="Accent.TButton", command=self.close).pack(side="right")
        ttk.Button(row, text="Show the file", style="Ghost.TButton",
                   command=lambda: debug.show_in_folder(self.path)).pack(side="right", padx=8)

    # ------------------------------------------------------------

    def close(self):
        if self.started is not None:          # closed while logging: it goes off
            log.info("=== debug log cancelled ===")
            self.app.debug_logging(False)
            self.started = None
        self.top.destroy()
        self.app.debug_window = None

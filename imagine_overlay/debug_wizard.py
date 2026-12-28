"""The "Create debug report" window (Settings tab): makes a debug zip in three steps, without settings to remember.

1. Pick the character the problem is about, and start: detailed logging goes on.
2. Make the problem happen in the game, then come back and click "Done logging": it goes off.
3. Describe the problem in a few words and save: the zip (debug.py, anonymized) lands on the
   Desktop, with the description in it, to send to Lacrima on Discord, or to attach to a GitHub
   issue the window opens with the description filled in (the user submits it).

Closing the window at any point turns detailed logging off again. Nothing is sent by the app.
"""
import logging
import os
import time
import tkinter as tk
from tkinter import messagebox, ttk

from . import debug
from . import popups, problems, theme as T

log = logging.getLogger("debug")
DISCORD = ".lacrima"
MOST_MINUTES = 30          # logging stops by itself after this long (left running, e.g. away)


class DebugWizard:
    def __init__(self, app):
        self.app = app
        self.character = None
        self.started = None
        self.path = None
        self.about = None             # the character's alias and the description, as in the zip
        self.top = tk.Toplevel(app.root, bg=T.BG)
        self.top.title("Debug Log")
        self.top.geometry("580x500")
        self.top.minsize(500, 440)
        self.top.protocol("WM_DELETE_WINDOW", self.close)
        T.dark_title_bar(self.top)
        self.body = tk.Frame(self.top, bg=T.BG, padx=18, pady=14)
        self.body.pack(fill="both", expand=True)
        self.step_choose()
        popups.dress(self.top, app)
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
        self._text("A debug log records what the app sees and does while you reproduce the issue. Select the "
                   "affected character, then start recording.")
        names, live = self.app._names()
        self.choice = tk.StringVar(value=self.app.current if self.app.current in names else (names[0] if names else ""))
        box = ttk.Combobox(self.body, textvariable=self.choice, state="readonly", width=30,
                           values=[f"{n}" + ("" if n in live else "  (not in game)") for n in names])
        box.pack(anchor="w", pady=(0, 8))
        box.bind("<<ComboboxSelected>>", lambda e: self.choice.set(self.choice.get().replace("  (not in game)", "")))
        if not live:
            self._text("No character is currently logged in. Log in first so the debug log can capture the app’s "
                       "in-game state.", fg=T.FAINT, font=T.FONT_SMALL)
        row = self._buttons()
        ttk.Button(row, text="Start Logging", style="Accent.TButton", command=self.start).pack(side="right")
        ttk.Button(row, text="Cancel", style="Ghost.TButton", command=self.close).pack(side="right", padx=8)

    def start(self):
        name = self.choice.get().replace("  (not in game)", "").strip()
        if not name:
            messagebox.showinfo("Debug Log", "Select a character first.", parent=self.top)
            return
        self.character = name
        self.started = time.monotonic()
        self.app.debug_logging(True, about=name)
        log.info("=== debug log started: the problem is on %s ===", name)
        self.step_logging()

    # ------------------------------------------------------------ 2: make it happen

    def step_logging(self):
        self._clear("Logging is on", 2)
        self._text(f"Switch to the game and reproduce the issue with {self.character} as you normally would. For "
                   "example, open the relevant window, use the skill, or fight the enemy. All steps are being "
                   "recorded.")
        self._text("Return to this window and select Done Logging. You can leave it open in the background while "
                   "using the game.")
        self.clock = T.label(self.body, "", bg=T.BG, fg=T.GREEN, font=T.FONT_BOLD)
        self.clock.pack(anchor="w", pady=(4, 0))
        self._tick()
        row = self._buttons()
        ttk.Button(row, text="Done Logging", style="Accent.TButton", command=self.done).pack(side="right")
        ttk.Button(row, text="Cancel", style="Ghost.TButton", command=self.close).pack(side="right", padx=8)

    def _tick(self):
        if self.started is None or not self.clock.winfo_exists():
            return
        secs = int(time.monotonic() - self.started)
        if secs >= MOST_MINUTES * 60:
            log.info("=== debug log stopped by itself after %s minutes ===", MOST_MINUTES)
            self.done(auto=True)
            return
        self.clock.configure(text=f"●  Recording: {secs // 60}:{secs % 60:02d}  "
                                  f"(stops automatically after {MOST_MINUTES} minutes)")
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
            self._text(f"Recording stopped automatically after {MOST_MINUTES} minutes. The captured log has been "
                       "saved.", fg=T.FAINT)
        self._text("Recording has stopped. Briefly describe the issue: what you did, what you expected to "
                   "happen, and what happened instead.")
        row = self._buttons()
        ttk.Button(row, text="Save Debug Log", style="Accent.TButton", command=self.save).pack(side="right")
        ttk.Button(row, text="Cancel", style="Ghost.TButton", command=self.close).pack(side="right", padx=8)
        self.description = tk.Text(self.body, height=7, wrap="word", bg=T.CARD_HI, fg=T.TEXT,
                                   insertbackground=T.TEXT, relief="flat", font=T.FONT, padx=8, pady=6)
        self.description.pack(fill="both", expand=True)
        self.description.focus_set()

    def save(self):
        text = self.description.get("1.0", "end").strip()
        if not text:
            messagebox.showinfo("Debug Log", "Enter a brief description of the issue first.", parent=self.top)
            return
        try:
            self.path, self.about = debug.make_report(self.app, description=text, character=self.character)
        except debug.NameLeft as e:
            log.error("debug log not saved: %s", e)
            problems.error(self.app, "The debug log could not be saved", "A character name could not be anonymized. "
                                                                   "Debug logs must not contain character names.",
                           f"Please report this to Lacrima on Discord (username: {DISCORD}).")
            return
        except Exception:
            log.exception("debug log failed")
            problems.error(self.app, "The debug log could not be saved", "An error occurred while the file was being "
                                                                   "written.",
                           f"Try again. If the problem persists, contact Lacrima on Discord (username: {DISCORD}).")
            return
        self.step_saved()

    def step_saved(self):
        for w in self.body.winfo_children():
            w.destroy()
        T.label(self.body, "Saved", bg=T.BG, font=T.FONT_TITLE).pack(anchor="w", pady=(2, 8))
        self._text(f"The debug log was saved to your Desktop:\n{os.path.basename(self.path)}")
        self._text("The report contains your description, logs, settings, and the game data observed by the app. "
                   "Names are anonymized (Character 1, Character 2, Party Member 1, and so on). Entity IDs, "
                   "Macca amounts, and your Windows username are removed.", fg=T.FAINT, font=T.FONT_SMALL)
        self._text("You can send the report in either of these ways:")
        self._text("•  GitHub issue (requires a GitHub account): opens a new issue with your description "
                   "pre-filled. Attach the ZIP file, review the report, and submit it. GitHub issues are "
                   f"public.\n•  Discord DM: send the ZIP file directly to Lacrima on Discord (username: {DISCORD}"
                   ").")
        row = self._buttons()
        ttk.Button(row, text="Close", style="Ghost.TButton", command=self.close).pack(side="right")
        ttk.Button(row, text="Show in Folder", style="Ghost.TButton",
                   command=lambda: debug.show_in_folder(self.path)).pack(side="right", padx=8)
        ttk.Button(row, text="Report on GitHub", style="Accent.TButton", command=self.report).pack(side="left")

    def report(self):
        """The new issue page in the browser, and the zip shown in its folder to drag in."""
        debug.show_in_folder(self.path)
        debug.open_issue(self.about or {}, self.path)

    # ------------------------------------------------------------

    def close(self):
        if self.started is not None:          # closed while logging: it goes off
            log.info("=== debug log cancelled ===")
            self.app.debug_logging(False)
            self.started = None
        self.top.destroy()
        self.app.debug_window = None

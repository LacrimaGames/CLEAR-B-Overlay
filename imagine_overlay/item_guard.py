"""The item-loss guard in the app (safety.py has the guard itself).

Should the game ask whether to throw an item away (its question, safety.LOSS_TEXT) while the
app is doing something, on any client, everything the app does in the games stops at once:
every running feature (repair, Auto Mixing, a warp, a gear swap, Store in Tank, the UI Fixer)
and every new one, until the question is gone and the player has pressed OK. A question the
player brings up by hand while the app is idle is the player's own: nothing happens.

- A thread of its own looks for the question on every client about four times a second, reading
  only (safety.LossWatch: a fraction of a millisecond per look), while one of the app's runs is
  going or within safety.LOSS_AFTER seconds of its last action (else it doesn't look at all).
  Every action of the app looks too, right before it reaches the game (safety.py), so a run
  stops at its very next click, and none starts while the question is open.
- When it trips: the pointer goes off the question, to the top-left corner of the game window
  that was in front (only once no mouse button is held: a drag lets go first), an alarm plays
  (even while the app is muted), and a red window says what happened. Its OK only works once the
  question is gone from the game (answered there by the player: the app never answers it).
- The overlays that only read the game (buffs, target frame, guides...) go on as before.
"""
import ctypes
import ctypes.wintypes
import logging
import threading
import time
import tkinter as tk
from tkinter import ttk

from . import popups, ready, safety as S, theme as T
from .bundle import input_ as I, memory as M, reads as RD
from .buffs import sounds
from .winutil import stay_on_top

log = logging.getLogger("item guard")

LOOK_EVERY = 0.25            # seconds between looks on every client
TITLE = "Your items are protected"


class ItemGuard:
    def __init__(self, app):
        self.app = app
        self.watches = {}            # pid -> (Memory, LossWatch): the thread's own handles
        self.window = None           # the red window while it shows
        self.note = None             # its line that says why OK didn't close it
        self.stopped = False         # the runs were told to stop (for this trip)
        S.on_trip(self._tripped)

    # ------------------------------------------------------------ the look

    def start(self):
        threading.Thread(target=self._loop, daemon=True, name="item-loss guard").start()

    def _loop(self):
        while not self.app.closing:
            try:
                self.look()
            except Exception:
                log.exception("the item-loss guard's look failed")
            time.sleep(LOOK_EVERY)
        for m, _ in self.watches.values():
            try:
                m.close()
            except Exception:
                pass

    def _watch(self, client):
        held = self.watches.get(client.pid)
        if held is None:
            m = M.Memory(client.pid)
            held = self.watches[client.pid] = (m, S.LossWatch(m, RD.Reads(m), I.Gui(m), pid=client.pid))
        held[1].where = client.label()
        return held[1]

    def acting(self):
        """Whether the app is doing something in the games: one of its runs is going, or it
        acted in the last safety.LOSS_AFTER seconds (its last click may bring the question up)."""
        if S.acted_lately():
            return True
        try:
            return ready.busy(self.app) is not None
        except Exception:
            return True

    def look(self):
        """One look on every client (the thread's): trips the guard if the item-loss question is
        open while the app is doing something (acting)."""
        if S.items_at_risk() or not self.acting():
            return
        clients = dict(self.app.clients)
        for pid in [p for p in self.watches if p not in clients]:       # (closed clients)
            m, _ = self.watches.pop(pid)
            try:
                m.close()
            except Exception:
                pass
        for client in clients.values():
            if S.items_at_risk():
                return
            try:
                watch = self._watch(client)
            except Exception as e:
                log.debug("can't watch %s yet: %s", client.label(), e)
                continue
            text = watch.question()
            if text:
                S.trip(text, watch.where, client.pid)

    def question_open(self):
        """Where the item-loss question is open now (a character's name), or None."""
        for client in list(self.app.clients.values()):
            try:
                if self._watch(client).question():
                    return client.label()
            except Exception:
                continue
        return None

    # ------------------------------------------------------------ when it trips

    def _tripped(self, pid, where, text):
        """(any thread: the guard's, or a run's) The pointer away, in a thread of its own: a run's
        drag lets go (in the run's thread) before it moves. Off the game window the question is
        in (known from its process; the window in front may be one of the app's, the gear sets
        bar clicked say), else off the game window in front."""
        clients = list(self.app.clients.values())
        client = next((c for c in clients if pid is not None and getattr(c, "pid", None) == pid), None)
        if client is not None and not where:
            try:
                S.name_trip(client.label())
            except Exception:
                pass
        hwnd = getattr(client, "hwnd", None)
        if not hwnd:
            front = ctypes.windll.user32.GetForegroundWindow()
            hwnd = front if front and front in {getattr(c, "hwnd", None) for c in clients} else None
        if hwnd:
            threading.Thread(target=self._pointer_away, args=(hwnd,), daemon=True,
                             name="item-loss guard: pointer").start()

    @staticmethod
    def _pointer_away(hwnd):
        try:
            if S.pointer_away(hwnd):
                log.warning("item-loss guard: the pointer was moved off the game's question")
            else:
                log.warning("item-loss guard: a mouse button stayed held: the pointer wasn't moved")
        except Exception:
            log.exception("item-loss guard: the pointer couldn't be moved")

    def tick(self):
        """(the app's loop) Once it has tripped: every run told to stop, the alarm, the window."""
        if not S.items_at_risk():
            self.stopped = False
            return
        if not self.stopped:
            self.stopped = True
            self._stop_runs()
            sounds.play("alarm", even_muted=True)
        if self.window is None:
            self._show()

    def _stop_runs(self):
        """Each running feature's own Stop (its next click would be refused anyway)."""
        app = self.app
        for part in (getattr(app, "gear", None), getattr(app, "mixer", None), getattr(app, "ui_fixer", None),
                     getattr(app, "teleports", None)):
            for name in ("stopping", "stop"):
                event = getattr(part, name, None)
                if isinstance(event, threading.Event):
                    event.set()
        store = getattr(app, "storing", None)
        button = getattr(store, "store", None)
        if button is not None and hasattr(button, "cancel"):
            try:
                button.cancel()
            except Exception:
                log.debug("Store in Tank's cancel failed", exc_info=True)

    def _show(self):
        app = self.app
        seen = S.loss_seen() or (None, None)
        win = self.window = tk.Toplevel(app.root)
        win.title(TITLE)
        win.configure(bg=T.CARD)
        win.resizable(False, False)
        win.attributes("-topmost", True)
        T.dark_title_bar(win)
        tk.Frame(win, bg=T.RED, height=4).pack(fill="x")
        T.label(win, S.LOSS_TITLE, fg=T.RED, font=T.FONT_TITLE).pack(
            anchor="w", padx=16, pady=(12, 4))
        T.label(win, S.LOSS_MESSAGE, wraplength=420, justify="left").pack(anchor="w", padx=16)
        if seen[0]:
            T.label(win, f"Seen on {seen[0]}.", fg=T.MUTED, wraplength=420, justify="left").pack(
                anchor="w", padx=16, pady=(6, 0))
        T.label(win, "The app didn't answer it. Answer it yourself in the game (No keeps the item), "
                     "then press OK to use the app's features again.", fg=T.MUTED, wraplength=420,
                justify="left").pack(anchor="w", padx=16, pady=(6, 0))
        self.note = T.label(win, "", fg=T.RED, wraplength=420, justify="left")
        self.note.pack(anchor="w", padx=16, pady=(6, 0))
        buttons = tk.Frame(win, bg=T.CARD)
        buttons.pack(fill="x", padx=16, pady=(10, 14))
        ttk.Button(buttons, text="OK", style="Accent.TButton", command=self.ok).pack(side="right")
        win.protocol("WM_DELETE_WINDOW", self.ok)
        win.bind("<Return>", lambda e: self.ok())
        win.update_idletasks()
        x, y = win.winfo_screenwidth() // 2, 80
        rect = ctypes.wintypes.RECT()
        client = next((c for c in list(app.clients.values()) if c.label() == seen[0]), None)
        if client is not None and client.hwnd and ctypes.windll.user32.GetWindowRect(client.hwnd, ctypes.byref(rect)):
            x, y = (rect.left + rect.right) // 2, rect.top + 60     # (top of the game: not over its question)
        win.geometry(f"+{x - win.winfo_reqwidth() // 2}+{max(0, y)}")
        popups.dress(win, app)
        stay_on_top(win)                          # (over the game: answering its question there doesn't hide it)

    def ok(self):
        """OK: the features work again, once no game asks to throw an item away any more."""
        where = self.question_open()
        if where:
            if self.note is not None:
                self.note.configure(text=f"{S.LOSS_STILL_OPEN} ({where})")
            sounds.play("failed")
            return
        S.release()
        win, self.window, self.note = self.window, None, None
        if win is not None:
            try:
                win.destroy()
            except tk.TclError:
                pass

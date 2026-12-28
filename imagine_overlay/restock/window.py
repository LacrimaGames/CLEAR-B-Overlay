"""CLEAR-B Restock's window: pick the character, how many bag slots to keep free, then pick the item
in the game (talk to a vendor, Buy, click the item) and press Start."""
import json
import logging
import logging.handlers
import os
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk

from . import APP_NAME
from . import core as R
from .. import safety as S, theme as T
from ..bundle import game as G, memory as M, reads as RD
from ..winutil import game_window

log = logging.getLogger("restock")

DATA_DIR = os.path.join(os.environ["LOCALAPPDATA"], APP_NAME)
SETTINGS = os.path.join(DATA_DIR, "settings.json")
LOG = os.path.join(DATA_DIR, "restock.log")
WATCH_EVERY = 0.1                 # seconds between looks while you pick the item (reading only)
GUARD_EVERY = 0.25                # seconds between the item-loss guard's looks during a run
STEPS = ("1. In the game, talk to a vendor and select Buy.\n2. Select the item you want. Its amount window "
         "opens.\n3. Check what Restock will buy, then select Start.")


def load_settings():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            s = json.load(f)
        return s if isinstance(s, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(s):
    from ..storage import atomic_write
    try:
        atomic_write(SETTINGS, json.dumps(s, ensure_ascii=False, indent=1))
    except Exception as e:
        log.warning("settings not saved: %s", e)


class RestockWindow:
    def __init__(self, root):
        self.root = root
        self.settings = load_settings()
        self.q = queue.Queue()
        self.games = {}                  # pid -> RestockGame
        self.names = {}                  # label shown -> pid
        self.picked = None               # the core.Picked shown
        self.running = None              # (stop Event) while a run goes
        self.closing = False
        self.lock = threading.Lock()     # one reader of the games at a time (the watch, Refresh)
        self.plan = None                 # (fit, pays) of the item picked, as last worked out
        self.replan = False
        S.on_trip(self._tripped)
        root.title(APP_NAME)
        root.configure(bg=T.BG)
        root.resizable(False, False)
        T.setup(root)
        T.dark_title_bar(root)
        self._build()
        self.refresh_clients()
        threading.Thread(target=self._watch, daemon=True, name="restock watch").start()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(100, self._drain)

    # ------------------------------------------------------------ the window
    def _build(self):
        card = tk.Frame(self.root, bg=T.CARD, padx=18, pady=16)
        card.pack(fill="both", expand=True, padx=12, pady=12)
        T.label(card, APP_NAME, fg=T.ACCENT_HI, font=T.FONT_TITLE).pack(anchor="w")
        T.label(card, ("Automatically buys one selected item from a vendor’s Buy list until your inventory is "
                       "full or your purchase limit is reached."), fg=T.MUTED).pack(anchor="w")

        row = tk.Frame(card, bg=T.CARD)
        row.pack(fill="x", pady=(14, 0))
        T.label(row, "Character", fg=T.FAINT, font=T.FONT_LABEL).pack(side="left")
        self.v_client = tk.StringVar()
        self.clients = ttk.Combobox(row, textvariable=self.v_client, state="readonly", width=24)
        self.clients.pack(side="left", padx=(10, 6))
        self.clients.bind("<<ComboboxSelected>>", lambda e: self._chosen())
        ttk.Button(row, text="Refresh", style="Small.TButton", command=self.refresh_clients).pack(side="left")

        row = tk.Frame(card, bg=T.CARD)
        row.pack(fill="x", pady=(10, 0))
        T.label(row, "Keep", fg=T.TEXT).pack(side="left")
        self.v_keep = tk.StringVar(value=str(self.settings.get("keep", 1)))
        ttk.Spinbox(row, from_=0, to=49, width=4, textvariable=self.v_keep, command=self._keep_changed).pack(
            side="left", padx=6)
        self.v_keep.trace_add("write", lambda *_: self._keep_changed())
        T.label(row, "inventory slots free", fg=T.TEXT).pack(side="left")
        self.bag_line = T.label(card, "", fg=T.MUTED, font=T.FONT_SMALL)
        self.bag_line.pack(anchor="w", pady=(4, 0))

        T.label(card, "HOW IT WORKS", fg=T.FAINT, font=T.FONT_LABEL).pack(anchor="w", pady=(14, 0))
        T.label(card, STEPS, fg=T.TEXT, justify="left").pack(anchor="w")

        box = tk.Frame(card, bg=T.CARD_HI, padx=12, pady=10)
        box.pack(fill="x", pady=(14, 0))
        self.item_line = T.label(box, "Waiting for you to select an item in the vendor Buy list…", bg=T.CARD_HI,
                                 font=T.FONT_HEAD, wraplength=380, justify="left")
        self.item_line.pack(anchor="w")
        self.plan_line = T.label(box, "", bg=T.CARD_HI, fg=T.MUTED, wraplength=380, justify="left")
        self.plan_line.pack(anchor="w", pady=(4, 0))

        foot = tk.Frame(card, bg=T.CARD)
        foot.pack(fill="x", pady=(14, 0))
        self.start = ttk.Button(foot, text="Start", style="Accent.TButton", command=self.start_run)
        self.start.pack(side="left")
        self.start.state(["disabled"])
        self.stop = ttk.Button(foot, text="Stop", style="Ghost.TButton", command=self.stop_run)
        self.stop.pack(side="left", padx=(8, 0))
        self.stop.state(["disabled"])
        self.status = T.label(card, "", fg=T.MUTED, wraplength=400, justify="left")
        self.status.pack(anchor="w", pady=(10, 0))
        self.guard_line = T.label(card, "", fg=T.RED, font=T.FONT_BOLD, wraplength=400, justify="left")
        self.guard_line.pack(anchor="w")
        T.label(card, "Restock does not initiate conversations, select menu options, or interact with your "
                      "inventory. It only selects the item you clicked, enters a quantity in its dialog, and "
                      "confirms the purchase.",
                fg=T.FAINT, font=T.FONT_SMALL, wraplength=400, justify="left").pack(anchor="w", pady=(12, 0))

    # ------------------------------------------------------------ the clients
    def refresh_clients(self):
        with self.lock:
            self._refresh_clients()

    def _refresh_clients(self):
        names = {}
        for pid in sorted(M.client_pids()):
            try:
                g = self.games.get(pid)
                if g is None:
                    g = S.RestockGame(G.Game(pid))
                    g.__enter__()
                    self.games[pid] = g
                name = g.reads.character_name() or f"not logged in (pid {pid})"
            except Exception as e:
                log.debug("client %s: %s", pid, e)
                continue
            names[f"{name}"] = pid
        self.names = names
        self.clients["values"] = list(names)
        if self.v_client.get() not in names:
            self.v_client.set(next(iter(names), ""))
            if not names:
                self.status.config(text="No game client detected. Start the game, log in, then select Refresh.")
        self._chosen()

    def client(self):
        pid = self.names.get(self.v_client.get())
        return pid, self.games.get(pid)

    def _chosen(self):
        self.picked, self.plan = None, None
        self.q.put(("chosen", None))

    def bag_size(self):
        name = self.v_client.get()
        return (self.settings.get("bag_sizes") or {}).get(name)

    def keep(self):
        try:
            return max(0, min(49, int(self.v_keep.get())))
        except ValueError:
            return 1

    def _keep_changed(self):
        self.settings["keep"] = self.keep()
        save_settings(self.settings)
        self.replan = True

    # ------------------------------------------------------------ watching you pick (reading only)
    def _watch(self):
        restocker, pid_was, plan_at = None, None, 0.0
        while not self.closing:
            time.sleep(WATCH_EVERY)
            if self.running is not None:
                continue
            pid, g = self.client()
            if g is None:
                continue
            try:
                with self.lock:
                    self._look_at_bag(g)
                    if pid != pid_was or restocker is None:
                        restocker, pid_was = R.Restocker(g, self.bag_size() or R.BAG_SLOTS), pid
                    restocker.size = self.bag_size() or R.BAG_SLOTS
                    found = restocker.watch_pick()
                    picked = found if found is not None else self.picked
                    plan = None
                    if isinstance(picked, R.Picked) and (found is not None or self.replan or
                                                         time.monotonic() - plan_at >= 1.0):
                        self.replan, plan_at = False, time.monotonic()
                        plan = restocker.plan(picked, self.keep()) if self.bag_size() else None
                if found is not None:
                    self.q.put(("picked", (pid, found, plan)))
                elif plan is not None:
                    self.q.put(("plan", (pid, plan)))
            except Exception as e:
                log.debug("watch: %s", e)

    def _look_at_bag(self, g):
        """The bag's real size, while the inventory window shows its cells."""
        control = g.reads.inventory_control()
        if control and g.reads.shown(control) is True:
            cells = g.reads.inventory_cells() or {}
            name = self.v_client.get()
            if len(cells) >= 10 and (self.settings.get("bag_sizes") or {}).get(name) != len(cells):
                self.settings.setdefault("bag_sizes", {})[name] = len(cells)
                save_settings(self.settings)
                self.q.put(("bag", None))

    # ------------------------------------------------------------ the plan shown
    def _show_plan(self):
        size = self.bag_size()
        self.bag_line.config(text=f"Inventory: {size} slots" if size else
                             "Open your inventory in-game once so Restock can detect its capacity.",
                             fg=T.MUTED if size else T.PINK)
        p = self.picked
        if p is None or isinstance(p, str):
            self.item_line.config(text=p or "Waiting for you to select an item in the vendor Buy list…")
            self.plan_line.config(text="")
            self.start.state(["disabled"])
            return
        pid, g = self.client()
        self.item_line.config(text=f"{p.name}  ·  {p.unit:,} Macca each")
        if not size or g is None:
            self.plan_line.config(text="")
            self.start.state(["disabled"])
            return
        if self.plan is None:
            self.plan_line.config(text="Reading your inventory…")
            self.start.state(["disabled"])
            return
        fit, pays = self.plan
        note = "" if p.entry is not None else ("\nThe app did not see which item you selected. It can only buy "
                                               "while this amount window stays open.")
        if fit <= 0:
            text = "Your inventory is full, except for the slots reserved by your settings."
        else:
            text = (f"Can fit at least {fit:,} now; this may increase as Restock learns the stack size. Your "
                    f"current Macca covers {pays:,}.")
        self.plan_line.config(text=text + note)
        self.start.state(["!disabled"] if fit > 0 and pays > 0 and self.running is None else ["disabled"])

    # ------------------------------------------------------------ running
    def start_run(self):
        pid, g = self.client()
        p, size = self.picked, self.bag_size()
        if self.running is not None or g is None or not isinstance(p, R.Picked) or not size:
            return
        if S.items_at_risk():
            self.status.config(text=S.LOSS_STOPPED)
            return
        stop = self.running = threading.Event()
        self.start.state(["disabled"])
        self.stop.state(["!disabled"])
        keep = self.keep()
        self.status.config(text="Buying… Do not move the mouse.", fg=T.TEXT)
        log.info("%s: restock %s, keeping %d free, bag %d", self.v_client.get(), p.name, keep, size)

        def guard():
            own = M.Memory(pid)                  # (its own handle: the run reads beside it)
            try:
                watch = S.LossWatch(own, RD.Reads(own), pid=pid, where=self.v_client.get())
                while not stop.is_set():
                    try:
                        watch.check()
                    except S.ItemsAtRisk:
                        stop.set()
                        return
                    time.sleep(GUARD_EVERY)
            finally:
                try:
                    own.close()
                except Exception:
                    pass

        def work():
            try:
                r = R.Restocker(g, size, notify=lambda text: self.q.put(("progress", text)))
                bought, why = r.run(p, keep, stop.is_set, lambda n, text: self.q.put(("progress", text)))
            except Exception as e:
                log.exception("restock failed")
                bought, why = 0, f"it failed: {e}"
            self.q.put(("done", (bought, why, p)))

        threading.Thread(target=guard, daemon=True, name="restock guard").start()
        threading.Thread(target=work, daemon=True, name="restock").start()

    def stop_run(self):
        if self.running is not None:
            self.running.set()
            self.status.config(text="Stopping after this step…")

    def _tripped(self, pid, where, text):
        """The item-loss guard tripped (safety.py): everything stops."""
        if self.running is not None:
            self.running.set()
        hwnd = game_window(pid) if pid else None
        try:
            S.pointer_away(hwnd)
        except Exception:
            pass
        self.q.put(("guard", where))

    # ------------------------------------------------------------ the queue (the Tk thread)
    def _drain(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "picked":
                    pid, found, plan = data
                    if pid == self.client()[0] and self.running is None:
                        self.picked, self.plan = found, plan
                        self._show_plan()
                elif kind == "plan":
                    pid, plan = data
                    if pid == self.client()[0] and plan != self.plan:
                        self.plan = plan
                        self._show_plan()
                elif kind in ("chosen", "bag"):
                    self._show_plan()
                elif kind == "progress":
                    self.status.config(text=data, fg=T.TEXT)
                elif kind == "done":
                    bought, why, p = data
                    self.running = None
                    self.picked, self.plan = None, None
                    self.stop.state(["disabled"])
                    ok = why.startswith(("your inventory is full", "stopped by you", "not enough Macca"))
                    self.status.config(text=f"Purchased {bought:,} {p.name}. Stopped: {why}.",
                                       fg=T.GREEN if ok else T.PINK)
                    self._show_plan()
                elif kind == "guard":
                    self.guard_line.config(text=f"{S.LOSS_MESSAGE} Resolve the prompt in-game; Restock will never "
                                                "answer it. Then start Restock again.")
        except queue.Empty:
            pass
        if not self.closing:
            self.root.after(100, self._drain)

    def close(self):
        self.closing = True
        if self.running is not None:
            self.running.set()
        for g in self.games.values():
            try:
                g.__exit__(None, None, None)
            except Exception:
                pass
        self.root.destroy()


def setup_logging():
    os.makedirs(DATA_DIR, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(LOG, maxBytes=1_000_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.INFO)


def main():
    setup_logging()
    root = tk.Tk()
    RestockWindow(root)
    root.mainloop()
    return 0

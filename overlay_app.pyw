#! python3.14
r"""IMAGINE Overlay: overlays for every open IMAGINE client.

  Buffs       the buffs you choose, with their time left as a draining bar, warnings when
              one runs low, and "missing" when one isn't active (buff_overlay.py)
  Repair All  a button in the repair window that repairs every item (repair_button.py)

Start it with the shortcut make_shortcut.py creates (or: py -3.14 overlay_app.pyw). A small
window lists the open clients and holds the settings; closing that window quits the program.
Settings, learned buff durations and the log are kept in %LOCALAPPDATA%\IMAGINE Overlay.

The overlays are not part of the game: they are small always-on-top windows of this program,
placed over the game by reading game memory, and they never take keyboard focus from it.
Nothing in the game is changed.
"""
import copy
import ctypes
import json
import logging
import logging.handlers
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def _fatal(text):
    """pythonw has no console: say it in a message box."""
    ctypes.windll.user32.MessageBoxW(None, text, "IMAGINE Overlay", 0x10)
    sys.exit(1)


try:
    from imagine_api import APP_NAME, DATA_DIR, game as G, memory as M, reads as RD, input_ as I
    import buffs as B
    import repair as RB
    from buff_overlay import BuffOverlay
    from buff_picker import BuffPicker
    from repair_button import RepairButton
    from winutil import game_window
except Exception as e:      # no bundle, wrong Python, a checksum mismatch, ...
    _fatal(f"IMAGINE Overlay can't start:\n\n{e}")

SETTINGS_PATH = os.path.join(DATA_DIR, "settings.json")
LOG_PATH = os.path.join(DATA_DIR, "overlay.log")
DEFAULTS = {
    "max_macca": 500_000, "close_after": False, "verbose_log": False,
    "buffs_you": True, "buffs_partner": True, "buff_sound": True,
    "buff_warn_minutes": 5, "buff_critical_seconds": 60,
    "buff_watch_you": [], "buff_watch_partner": [],
    "buff_durations": {},      # {"status ID": seconds}: full durations set by hand
    "buff_positions": {},      # {"character": [x, y]}: where the buff overlay sits
}

POLL_MS = 100            # how often the overlays follow the game
SCAN_MS = 2000           # how often new or closed clients are noticed
log = logging.getLogger("overlay.app")


# ---------------------------------------------------------------- settings

def _clean(key, value):
    """`value` for `key` with anything malformed dropped."""
    if key.startswith("buff_watch_"):
        return list(dict.fromkeys(v for v in value if type(v) is int and v > 0))
    if key == "buff_durations":
        return {str(k): round(v) for k, v in value.items()
                if str(k).isdigit() and type(v) in (int, float) and v > 0}
    if key == "buff_positions":
        return {str(k): [int(v[0]), int(v[1])] for k, v in value.items()
                if isinstance(v, list) and len(v) == 2 and all(type(n) is int for n in v)}
    return value


def load_settings():
    """Settings from settings.json; a missing, unreadable or wrong-typed value is the default."""
    settings = copy.deepcopy(DEFAULTS)
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            saved = json.load(f)
    except FileNotFoundError:
        return settings
    except (OSError, ValueError) as e:
        log.warning("settings.json unreadable (%s); using defaults", e)
        return settings
    if not isinstance(saved, dict):
        return settings
    for key, default in DEFAULTS.items():
        value = saved.get(key, default)
        if type(value) is type(default) and (type(value) is not int or value > 0):
            settings[key] = _clean(key, value)
        else:
            log.warning("settings.json: ignoring %s = %r", key, value)
    return settings


def setup_logging(verbose):
    os.makedirs(DATA_DIR, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(LOG_PATH, maxBytes=2_000_000, backupCount=2,
                                                   encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.DEBUG)
    apply_verbose(verbose)


def apply_verbose(verbose):
    for name in ("game", "game.stream", "input", "memory", "reads", "routines"):
        logging.getLogger(name).setLevel(logging.DEBUG if verbose else logging.INFO)


# ---------------------------------------------------------------- one client

class Client:
    """One open IMAGINE client, and its overlays."""

    def __init__(self, app, pid):
        self.app, self.pid = app, pid
        self.mem = M.Memory(pid)              # read-only
        self.reads = RD.Reads(self.mem)
        self.gui = I.Gui(self.mem)
        self.game = G.Game(pid)               # used here for reading only
        self.game.__enter__()
        self.hwnd = game_window(pid)
        self.name = None
        self._table = None
        self.repair = RepairButton(app, self)
        self.buffs = BuffOverlay(app, self)
        self.refresh()

    def label(self):
        return self.name or f"pid {self.pid}"

    def refresh(self):
        """Its window and character, which can change (a re-login, a recreated window)."""
        if not self.hwnd or not ctypes.windll.user32.IsWindow(self.hwnd):
            self.hwnd = game_window(self.pid)
        try:
            self.name = self.reads.character_name()   # None until a character is logged in
        except Exception:
            pass

    def status_table(self):
        if self._table is None:
            self._table = B.read_status_table(self.mem)
            self.app.remember_table(self._table)
        return self._table

    def alive(self):
        try:
            return self.mem.alive()
        except Exception:
            return False

    def close(self):
        self.repair.close()
        self.buffs.close()
        for close in (lambda: self.game.__exit__(None, None, None), self.mem.close):
            try:
                close()
            except Exception:
                pass


# ---------------------------------------------------------------- the app

class App:
    def __init__(self):
        setup_logging(False)                     # first, so settings warnings are logged
        self.settings = load_settings()
        apply_verbose(self.settings["verbose_log"])
        I.dpi_aware()   # screen pixels, the same as the game's client coordinates
        self.durations = B.Durations()
        self.table = B.load_table_cache()       # for the buff picker before a client is read
        self.clients = {}            # pid -> Client
        self.busy = None             # the Client whose Repair All is running
        self.events = queue.Queue()  # from the repair thread
        self.buffs_unlocked = False

        self.root = tk.Tk()
        self.root.title(APP_NAME)
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self._build_window()

    # ------------------------------------------------------------ the window

    def _build_window(self):
        pad = dict(padx=8, pady=3)
        frame = ttk.Frame(self.root, padding=8)
        frame.grid(sticky="nsew")
        ttk.Label(frame, text="Clients", font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w", **pad)
        self.tree = ttk.Treeview(frame, columns=("state", "last"), height=3, selectmode="none")
        self.tree.heading("#0", text="Character")
        self.tree.heading("state", text="Repair window")
        self.tree.heading("last", text="Last Repair All")
        self.tree.column("#0", width=120)
        self.tree.column("state", width=130)
        self.tree.column("last", width=150)
        self.tree.grid(row=1, column=0, sticky="ew", **pad)

        tabs = ttk.Notebook(frame)
        tabs.grid(row=2, column=0, sticky="ew", **pad)
        tabs.add(self._buffs_tab(tabs), text="Buffs")
        tabs.add(self._repair_tab(tabs), text="Repair")
        tabs.add(self._general_tab(tabs), text="General")
        ttk.Label(frame, text=f"Closing this window quits {APP_NAME}.", foreground="#666").grid(
            row=3, column=0, sticky="w", **pad)

    def _buffs_tab(self, parent):
        s, pad = self.settings, dict(padx=8, pady=3)
        tab = ttk.Frame(parent, padding=6)
        self.v_you = tk.BooleanVar(value=s["buffs_you"])
        self.v_partner = tk.BooleanVar(value=s["buffs_partner"])
        ttk.Checkbutton(tab, text="Show my buffs", variable=self.v_you, command=self._save_form).grid(
            row=0, column=0, sticky="w", **pad)
        ttk.Checkbutton(tab, text="Show my partner's buffs", variable=self.v_partner,
                        command=self._save_form).grid(row=0, column=1, columnspan=2, sticky="w", **pad)
        self.watch_label = ttk.Label(tab)
        self.watch_label.grid(row=1, column=0, columnspan=2, sticky="w", **pad)
        ttk.Button(tab, text="Choose buffs...", command=lambda: BuffPicker(self)).grid(
            row=1, column=2, sticky="e", **pad)
        ttk.Label(tab, text="Turn orange with less than (minutes)").grid(row=2, column=0, columnspan=2, sticky="w", **pad)
        self.v_warn = tk.StringVar(value=str(s["buff_warn_minutes"]))
        self.v_critical = tk.StringVar(value=str(s["buff_critical_seconds"]))
        for row, var in ((2, self.v_warn), (3, self.v_critical)):
            entry = ttk.Entry(tab, textvariable=var, width=6, justify="right")
            entry.grid(row=row, column=2, sticky="e", **pad)
            entry.bind("<FocusOut>", lambda e: self._save_form())
            entry.bind("<Return>", lambda e: self._save_form())
        ttk.Label(tab, text="Turn red and blink with less than (seconds)").grid(row=3, column=0, columnspan=2, sticky="w", **pad)
        self.v_sound = tk.BooleanVar(value=s["buff_sound"])
        ttk.Checkbutton(tab, text="Play a sound when a watched buff runs low or ends", variable=self.v_sound,
                        command=self._save_form).grid(row=4, column=0, columnspan=3, sticky="w", **pad)
        self.v_unlocked = tk.BooleanVar(value=False)
        ttk.Checkbutton(tab, text="Unlock the buff overlay to drag it (in the game window)",
                        variable=self.v_unlocked, command=self._toggle_unlock).grid(
            row=5, column=0, columnspan=3, sticky="w", **pad)
        self._update_watch_label()
        return tab

    def _repair_tab(self, parent):
        pad = dict(padx=8, pady=3)
        tab = ttk.Frame(parent, padding=6)
        ttk.Label(tab, text="Stop a Repair All once it has spent").grid(row=0, column=0, sticky="w", **pad)
        self.v_max = tk.StringVar(value=f"{self.settings['max_macca']:,}")
        entry = ttk.Entry(tab, textvariable=self.v_max, width=14, justify="right")
        entry.grid(row=0, column=1, sticky="e", **pad)
        entry.bind("<FocusOut>", lambda e: self._save_form())
        entry.bind("<Return>", lambda e: self._save_form())
        self.v_close = tk.BooleanVar(value=self.settings["close_after"])
        ttk.Checkbutton(tab, text="Close the repair window after Repair All", variable=self.v_close,
                        command=self._save_form).grid(row=1, column=0, columnspan=2, sticky="w", **pad)
        return tab

    def _general_tab(self, parent):
        pad = dict(padx=8, pady=3)
        tab = ttk.Frame(parent, padding=6)
        self.v_verbose = tk.BooleanVar(value=self.settings["verbose_log"])
        ttk.Checkbutton(tab, text="Detailed log", variable=self.v_verbose, command=self._save_form).grid(
            row=0, column=0, sticky="w", **pad)
        ttk.Label(tab, text=f"Settings and log: {DATA_DIR}", foreground="#666").grid(row=1, column=0, sticky="w", **pad)
        return tab

    def _update_watch_label(self):
        s = self.settings
        self.watch_label.configure(text=f"Watching {len(s['buff_watch_you'])} buffs for you, "
                                        f"{len(s['buff_watch_partner'])} for your partner")

    @staticmethod
    def _number(text, current, scale=True):
        text = text.replace(",", "").replace("'", "").replace(" ", "").lower()
        try:
            mult = 1_000_000 if scale and text.endswith("m") else 1_000 if scale and text.endswith("k") else 1
            value = int(float(text.rstrip("mk") if scale else text) * mult)
            return value if value > 0 else current
        except ValueError:
            return current

    def _save_form(self):
        s = self.settings
        s["max_macca"] = self._number(self.v_max.get(), s["max_macca"])
        self.v_max.set(f"{s['max_macca']:,}")
        s["buff_warn_minutes"] = self._number(self.v_warn.get(), s["buff_warn_minutes"], scale=False)
        s["buff_critical_seconds"] = self._number(self.v_critical.get(), s["buff_critical_seconds"], scale=False)
        self.v_warn.set(str(s["buff_warn_minutes"]))
        self.v_critical.set(str(s["buff_critical_seconds"]))
        s["close_after"] = bool(self.v_close.get())
        s["verbose_log"] = bool(self.v_verbose.get())
        s["buffs_you"], s["buffs_partner"] = bool(self.v_you.get()), bool(self.v_partner.get())
        s["buff_sound"] = bool(self.v_sound.get())
        apply_verbose(s["verbose_log"])
        self.save_settings()

    def _toggle_unlock(self):
        self.buffs_unlocked = bool(self.v_unlocked.get())

    def save_settings(self):
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
                json.dump(self.settings, f, indent=2)
        except OSError as e:
            log.error("can't save settings: %s", e)
        self._update_watch_label()

    # ------------------------------------------------------------ status names

    def remember_table(self, table):
        if len(table) != len(self.table) or table.keys() != self.table.keys():
            B.save_table_cache(table)
        self.table = table

    def status_table(self):
        for client in self.clients.values():
            try:
                return client.status_table()
            except Exception as e:
                log.debug("%s: can't read the status table: %s", client.label(), e)
        return self.table

    def active_effects(self):
        """Status IDs active on any open client's character or partner."""
        active = set()
        for client in self.clients.values():
            try:
                active |= set(client.game.character_effects().get("effects", {}))
                if client.game.partner:
                    active |= set(client.game.partner_data().get("effects", {}))
            except Exception:
                pass
        return active

    # ------------------------------------------------------------ clients

    def scan(self):
        """Notice clients that opened or closed."""
        try:
            pids = set(M.client_pids())
        except Exception as e:
            log.debug("client scan failed: %s", e)
            pids = set(self.clients)
        for pid in pids - set(self.clients):
            try:
                self.clients[pid] = Client(self, pid)
                log.info("watching client pid %s", pid)
            except Exception as e:      # e.g. a client still starting up
                log.debug("can't attach to pid %s yet: %s", pid, e)
        for pid in list(self.clients):
            client = self.clients[pid]
            alive = pid in pids and client.alive()
            if alive and self.busy is not client:
                client.refresh()
            if not alive and self.busy is not client:   # a running repair ends with an error
                client.close()
                del self.clients[pid]
                log.info("client pid %s closed", pid)
        self.root.after(SCAN_MS, self.scan)

    def poll(self):
        while not self.events.empty():
            self.handle(*self.events.get())
        for client in list(self.clients.values()):
            client.repair.follow()
            client.buffs.tick()
        self._show_clients()
        self.root.after(POLL_MS, self.poll)

    def _show_clients(self):
        shown = set(self.tree.get_children())
        for pid, client in self.clients.items():
            iid = str(pid)
            values = (client.repair.state, client.repair.last_result)
            if iid in shown:
                self.tree.item(iid, text=client.label(), values=values)
                shown.discard(iid)
            else:
                self.tree.insert("", "end", iid=iid, text=client.label(), values=values)
        for iid in shown:
            self.tree.delete(iid)

    # ------------------------------------------------------------ Repair All

    def start_repair(self, client):
        if self.busy is not None:
            client.repair.say(f"Busy: repairing on {self.busy.label()}", result=True)
            return
        self.busy = client
        client.repair.say("Repairing...")
        for c in self.clients.values():
            c.repair.draw()
        settings = dict(self.settings)
        threading.Thread(target=self.work, args=(client, settings), daemon=True).start()

    def work(self, client, settings):
        """Runs in its own thread, with its own Game, so the overlays' reads stay independent."""
        send = lambda *event: self.events.put((client, *event))
        try:
            with G.Game(client.pid) as g:
                g.begin_command()
                gui = I.Gui(g.m)
                inp = RB.make_input(g, notify=lambda text: send("say", text))
                spent, repaired = RB.repair_all_open(
                    g, inp, gui, settings["max_macca"],
                    progress=lambda done, total: send("say", f"Repairing {done + 1}/{total}..."))
                if settings["close_after"]:
                    RB.close_repair_window(g, inp, gui)
            send("done", spent, repaired)
        except RB.Stop as e:
            log.error("%s: Repair All stopped: %s", client.label(), e)
            send("fail", str(e))
        except Exception as e:
            log.exception("%s: Repair All crashed", client.label())
            send("fail", f"{type(e).__name__}: {e}")

    def handle(self, client, kind, *data):
        if kind == "say":
            client.repair.say(data[0])
            return
        self.busy = None
        if kind == "done":
            spent, repaired = data
            client.repair.say(f"Repaired for {RB.short_macca(spent)}" if repaired else "Nothing to repair",
                              result=True)
            log.info("%s: Repair All: %s items for %s macca", client.label(), repaired, spent)
        else:
            client.repair.say("Stopped, see overlay.log", result=True)
        for c in self.clients.values():
            c.repair.draw()

    # ------------------------------------------------------------ run / quit

    def run(self):
        self.scan()
        self.root.after(POLL_MS, self.poll)
        self.root.mainloop()

    def quit(self):
        if self.busy is not None and not messagebox.askyesno(
                APP_NAME, f"A Repair All is running on {self.busy.label()}. Quit anyway?\n\n"
                          "It stops at once, maybe with a popup left open in the game."):
            return
        for client in list(self.clients.values()):
            client.close()
        self.durations.flush(force=True)
        self.root.destroy()


def main():
    try:
        App().run()
    except Exception as e:
        log.exception("crashed")
        _fatal(f"IMAGINE Overlay stopped:\n\n{type(e).__name__}: {e}\n\nSee {LOG_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

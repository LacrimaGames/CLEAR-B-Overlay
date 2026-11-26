#! python3.14
r"""IMAGINE Overlay: a "Repair All" button in every open IMAGINE client's repair window.

Start it with the shortcut make_shortcut.py creates (or: py -3.14 repair_app.pyw). A small
window lists the open clients and holds the settings; closing that window quits the program.
Settings and the log are kept in %LOCALAPPDATA%\IMAGINE Overlay.

For every client, whenever its repair window is open (with any repair NPC) and its game window
is the one in front, a "Repair All" button appears next to the window's Repair button.
Clicking it repairs every item the window offers, one by one, with checked clicks: select the
item, press Repair, confirm, and see the macca go down. Greyed-out items are skipped. The
result shows next to the button, like "Repaired for 99.1k".

Only one Repair All runs at a time, whichever client it is for: the bot uses the real mouse,
and there is only one. Leave the mouse alone until the button turns back from grey.

The button is not part of the game: it is a small always-on-top window of this program,
placed over the game by reading where the repair window is from game memory, and it never
takes keyboard focus from the game. Nothing in the game is changed.
"""
import ctypes
import ctypes.wintypes as W
import json
import logging
import logging.handlers
import os
import queue
import sys
import threading
import time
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
    import repair as RB
except Exception as e:      # no bundle, wrong Python, a checksum mismatch, ...
    _fatal(f"IMAGINE Overlay can't start:\n\n{e}")

SETTINGS_PATH = os.path.join(DATA_DIR, "settings.json")
LOG_PATH = os.path.join(DATA_DIR, "overlay.log")
DEFAULTS = {"max_macca": 500_000, "close_after": False, "verbose_log": False}

POLL_MS = 100            # how often the buttons follow their repair windows
SCAN_MS = 2000           # how often new or closed clients are noticed
RESULT_SECONDS = 8
GAP = 3                  # GUI pixels between Repair and Repair All, as between the game's buttons
LABEL = "Repair All"
STATUS_W = 150
# The game's text buttons, sampled from a screenshot of Close and the greyed-out Repair: a
# vertical gradient inside, grey 1-pixel edges left and right only, and MS Gothic 12 px text
# drawn at a 7-pixel advance, 8 pixels in from the left edge. Width is 8 + 7 per character + 6.
FONT = ("MS Gothic", -12)
ADVANCE, TEXT_LEFT = 7, 8
BUTTON_W = TEXT_LEFT + ADVANCE * len(LABEL) + 6
FILL_TOP, FILL_BOTTOM = (0x2F, 0x33, 0x36), (0x02, 0x03, 0x04)
EDGE_TOP, EDGE_BOTTOM = (0x91, 0x91, 0x91), (0x41, 0x41, 0x41)
TEXT, TEXT_HOVER = "#d8fbfb", "#ffffff"
GREYED_FILL, GREYED_EDGE, GREYED_TEXT = "#1b1b1b", "#4a4a4a", "#8d8d8d"
STATUS_BG, STATUS_TEXT = "#01121c", "#c8d8e0"

user32 = ctypes.windll.user32
GWL_EXSTYLE = -20
WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x8, 0x80, 0x08000000
log = logging.getLogger("repair.app")


# ---------------------------------------------------------------- settings

def load_settings():
    """Settings from settings.json; a missing, unreadable or wrong-typed value is the default."""
    settings = dict(DEFAULTS)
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
            settings[key] = value
        else:
            log.warning("settings.json: ignoring %s = %r", key, value)
    return settings


def save_settings(settings):
    with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2)


def setup_logging(verbose):
    os.makedirs(DATA_DIR, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(LOG_PATH,
                                                   maxBytes=2_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.DEBUG)
    apply_verbose(verbose)


def apply_verbose(verbose):
    for name in ("game", "game.stream", "input", "memory", "reads", "routines"):
        logging.getLogger(name).setLevel(logging.DEBUG if verbose else logging.INFO)


# ---------------------------------------------------------------- the game's windows

def game_window(pid):
    """The visible IMAGINE window of process `pid`, or None."""
    found = []
    @ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def visit(hwnd, _):
        owner = W.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            title = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, title, n + 1)
            if title.value.startswith("IMAGINE"):
                found.append(hwnd)
        return True
    user32.EnumWindows(visit, 0)
    return found[0] if found else None


def client_origin_and_size(hwnd):
    rect = W.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    origin = W.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(origin))
    return origin.x, origin.y, rect.right, rect.bottom


class _ReadsAsGame:
    """repair.descendants() wants something with .reads; the button has no Game."""
    def __init__(self, reads):
        self.reads = reads


# ---------------------------------------------------------------- one client's button

class ClientButton:
    """The Repair All button over one client's repair window."""

    def __init__(self, app, pid):
        self.app, self.pid = app, pid
        self.mem = M.Memory(pid)               # read-only, for placing the button
        self.reads = RD.Reads(self.mem)
        self.gui = I.Gui(self.mem)
        self.hwnd = game_window(pid)
        self.name = None
        self.state = "starting"                # shown in the app's client list
        self.last_result = ""
        self.result_until = 0.0
        self.hover = False
        self.size = (0, 0)
        self.visible = False

        self.top = tk.Toplevel(app.root)
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.configure(bg=STATUS_BG)
        self.canvas = tk.Canvas(self.top, bd=0, highlightthickness=0, bg=GREYED_FILL)
        self.status = tk.Label(self.top, text="", font=FONT, anchor="w", bg=STATUS_BG,
                               fg=STATUS_TEXT, bd=0, padx=4)
        self.canvas.bind("<Enter>", lambda e: self._set_hover(True))
        self.canvas.bind("<Leave>", lambda e: self._set_hover(False))
        self.canvas.bind("<Button-1>", lambda e: app.start_repair(self))
        self.top.update_idletasks()
        self._no_activate()
        self.top.withdraw()

    @property
    def busy(self):
        return self.app.busy is self

    def label(self):
        return self.name or f"pid {self.pid}"

    def _no_activate(self):
        """Clicks on the button must not take focus from the game."""
        hwnd = user32.GetParent(self.top.winfo_id()) or self.top.winfo_id()
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)

    def _set_hover(self, on):
        self.hover = on
        self.draw()

    def draw(self):
        """Draw the button the way the game draws its own; greyed out while the bot works."""
        c, (w, h) = self.canvas, self.size
        c.delete("all")
        if not w or not h:
            return
        greyed = self.app.busy is not None
        mix = lambda a, b, t: "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))
        for row in range(h):
            t = row / max(h - 1, 1)
            c.create_line(0, row, w, row, fill=GREYED_FILL if greyed else mix(FILL_TOP, FILL_BOTTOM, t))
            edge = GREYED_EDGE if greyed else mix(EDGE_TOP, EDGE_BOTTOM, t)
            c.create_rectangle(0, row, 0, row, outline=edge)
            c.create_rectangle(w - 1, row, w - 1, row, outline=edge)
        color = GREYED_TEXT if greyed else (TEXT_HOVER if self.hover else TEXT)
        scale = w / BUTTON_W
        for i, ch in enumerate(LABEL):
            c.create_text(round((TEXT_LEFT + ADVANCE * i) * scale), h // 2 + 1, text=ch, font=FONT,
                          fill=color, anchor="w")

    def say(self, text, result=False):
        self.status.configure(text=text)
        if result:
            self.last_result = text
            self.result_until = time.monotonic() + RESULT_SECONDS

    def alive(self):
        try:
            return self.mem.alive()
        except Exception:
            return False

    def where(self):
        """Screen rectangles (button, status) over the repair window, or None to hide."""
        if self.hwnd is None or not user32.IsWindow(self.hwnd):
            self.hwnd = game_window(self.pid)
            if self.hwnd is None:
                return None
        if self.name is None:
            self.name = self.reads.character_name()   # None until a character is logged in
        control = self.reads.control(RB.REPAIR_WINDOW)
        if not (control and self.reads.shown(control) is True):
            self.state = "repairing" if self.busy else "ready"
            return None
        if "(hidden)" in str(self.gui.describe(control)):
            self.state = "ready"
            return None
        self.state = "repairing" if self.busy else "repair window open"
        in_front = user32.GetForegroundWindow() == self.hwnd and not user32.IsIconic(self.hwnd)
        if not (in_front or self.busy):
            return None
        # The Repair button is the left of the two text buttons in the window's button bar.
        parts = RB.descendants(_ReadsAsGame(self.reads), self.gui, control)
        buttons = sorted((RB.rect_of(self.gui, o) for o, d in parts
                          if RB.class_of(d) == RB.TEXT_BUTTON_CLASS), key=lambda r: r[0])
        if len(buttons) != 2:
            return None
        (rx, ry, rw, rh), (cx, _, _, _) = buttons
        gw, gh = self.gui.size()
        ox, oy, cw, ch = client_origin_and_size(self.hwnd)
        sx, sy = cw / gw, ch / gh
        bx = rx + rw + GAP
        button = (ox + round(bx * sx), oy + round(ry * sy), round(BUTTON_W * sx), round(rh * sy))
        status_w = min(STATUS_W, cx - GAP - (bx + BUTTON_W + GAP))
        return button, (round((BUTTON_W + GAP) * sx), round(status_w * sx))

    def follow(self):
        """Show the button over the repair window, or hide it."""
        try:
            where = self.where()
        except Exception as e:      # memory moving under us: try again next poll
            log.debug("%s: placement read failed: %s", self.label(), e)
            where = None
        if where:
            (x, y, w, h), (status_x, status_w) = where
            show_status = self.busy or time.monotonic() < self.result_until
            total_w = status_x + status_w if show_status else w
            self.top.geometry(f"{total_w}x{h}+{x}+{y}")
            self.canvas.place(x=0, y=0, width=w, height=h)
            if self.size != (w, h):
                self.size = (w, h)
                self.draw()
            if show_status:
                self.status.place(x=status_x, y=0, width=status_w, height=h)
            else:
                self.status.place_forget()
            if not self.visible:
                self.top.deiconify()
                self._no_activate()
                self.visible = True
        elif self.visible:
            self.top.withdraw()
            self.visible = False

    def close(self):
        self.top.destroy()
        try:
            self.mem.close()
        except Exception:
            pass


# ---------------------------------------------------------------- the app

class App:
    def __init__(self):
        setup_logging(False)                     # first, so settings warnings are logged
        self.settings = load_settings()
        apply_verbose(self.settings["verbose_log"])
        I.dpi_aware()   # screen pixels, the same as the game's client coordinates
        self.clients = {}            # pid -> ClientButton
        self.busy = None             # the ClientButton whose Repair All is running
        self.events = queue.Queue()  # from the repair thread

        self.root = tk.Tk()
        self.root.title(APP_NAME)
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self._build_window()

    def _build_window(self):
        pad = dict(padx=10, pady=4)
        frame = ttk.Frame(self.root, padding=8)
        frame.grid(sticky="nsew")
        ttk.Label(frame, text="Clients", font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w", **pad)
        self.tree = ttk.Treeview(frame, columns=("state", "last"), height=4, selectmode="none")
        self.tree.heading("#0", text="Character")
        self.tree.heading("state", text="State")
        self.tree.heading("last", text="Last Repair All")
        self.tree.column("#0", width=110)
        self.tree.column("state", width=130)
        self.tree.column("last", width=150)
        self.tree.grid(row=1, column=0, columnspan=2, sticky="ew", **pad)

        ttk.Label(frame, text="Settings", font=("Segoe UI", 9, "bold")).grid(row=2, column=0, sticky="w", **pad)
        ttk.Label(frame, text="Stop a Repair All once it has spent").grid(row=3, column=0, sticky="w", **pad)
        self.max_macca = tk.StringVar(value=f"{self.settings['max_macca']:,}")
        entry = ttk.Entry(frame, textvariable=self.max_macca, width=14, justify="right")
        entry.grid(row=3, column=1, sticky="e", **pad)
        entry.bind("<FocusOut>", lambda e: self._save())
        entry.bind("<Return>", lambda e: self._save())
        self.close_after = tk.BooleanVar(value=self.settings["close_after"])
        ttk.Checkbutton(frame, text="Close the repair window after Repair All", variable=self.close_after,
                        command=self._save).grid(row=4, column=0, columnspan=2, sticky="w", **pad)
        self.verbose = tk.BooleanVar(value=self.settings["verbose_log"])
        ttk.Checkbutton(frame, text="Detailed log (overlay.log)", variable=self.verbose,
                        command=self._save).grid(row=5, column=0, columnspan=2, sticky="w", **pad)
        self.note = ttk.Label(frame, text=f"Closing this window quits {APP_NAME}.", foreground="#666")
        self.note.grid(row=6, column=0, columnspan=2, sticky="w", **pad)

    def _save(self):
        text = self.max_macca.get().replace(",", "").replace("'", "").replace(" ", "").lower()
        try:
            mult = 1_000_000 if text.endswith("m") else 1_000 if text.endswith("k") else 1
            value = int(float(text.rstrip("mk")) * mult)
            if value <= 0:
                raise ValueError
            self.settings["max_macca"] = value
        except ValueError:
            pass
        self.max_macca.set(f"{self.settings['max_macca']:,}")
        self.settings["close_after"] = bool(self.close_after.get())
        self.settings["verbose_log"] = bool(self.verbose.get())
        apply_verbose(self.settings["verbose_log"])
        save_settings(self.settings)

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
                self.clients[pid] = ClientButton(self, pid)
                log.info("watching client pid %s", pid)
            except Exception as e:      # e.g. a client still starting up
                log.debug("can't attach to pid %s yet: %s", pid, e)
        for pid in list(self.clients):
            client = self.clients[pid]
            if self.busy is not client and client.alive():
                try:    # a client can log out and back in as someone else
                    client.name = client.reads.character_name()
                except Exception:
                    pass
            if pid not in pids or not client.alive():
                if self.busy is client:
                    continue            # its repair thread will end with an error
                client.close()
                del self.clients[pid]
                log.info("client pid %s closed", pid)
        self.root.after(SCAN_MS, self.scan)

    def poll(self):
        while not self.events.empty():
            self.handle(*self.events.get())
        for client in list(self.clients.values()):
            client.follow()
        self._show_clients()
        self.root.after(POLL_MS, self.poll)

    def _show_clients(self):
        shown = set(self.tree.get_children())
        for pid, client in self.clients.items():
            iid = str(pid)
            values = (client.state, client.last_result)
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
            client.say(f"Busy: repairing on {self.busy.label()}", result=True)
            return
        self.busy = client
        client.say("Repairing...")
        for c in self.clients.values():
            c.draw()
        settings = dict(self.settings)
        threading.Thread(target=self.work, args=(client, settings), daemon=True).start()

    def work(self, client, settings):
        """Runs in its own thread, with its own Game, so the buttons' reads stay independent."""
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
            client.say(data[0])
            return
        self.busy = None
        if kind == "done":
            spent, repaired = data
            client.say(f"Repaired for {RB.short_macca(spent)}" if repaired else "Nothing to repair",
                       result=True)
            log.info("%s: Repair All: %s items for %s macca", client.label(), repaired, spent)
        else:
            client.say("Stopped, see overlay.log", result=True)
        for c in self.clients.values():
            c.draw()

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

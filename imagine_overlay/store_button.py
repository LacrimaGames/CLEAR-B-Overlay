"""The "Store in Tank" button under one client's inventory, and its list to tick.

While the inventory is open (and Tools, Material Tank Lookup, 'Enable "Store in Tank" Button'
is on), a button in the overlays' look (floating.COLORS: their own, or the Dashboard theme's)
sits under it: "Store in Tank (5)", the number being the bag's stacks the Material Tank takes (tank_items.py). A click opens a small
list: every such item once, with how many and in how many stacks, ticked or not as this
character left it last time; Select all, Deselect all, Cancel and Store. Store runs
tank_store.run in its own thread, and how it goes shows in a box next to the button, which ends
at the inventory's right edge (a longer message is cut short with "…").
"""
import logging
import queue
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

from . import popups, ready as R, safety as S, tank_store as TS, theme as T
from .repair import bot as RB
from .overlays import floating as F
from .winutil import client_origin_and_size, stay_on_top, force_foreground, in_front, not_closable, overlay_style

log = logging.getLogger("tank_store")

LABEL = "Store in Tank"
HEIGHT = 19                  # GUI pixels: the game's text buttons
GAP = 2                      # GUI pixels between the inventory and the button
STATUS_GAP = 3               # GUI pixels between the button and its message box
PAD = 8                      # screen pixels left and right of the button's text
SMALLEST_STATUS = 60         # screen pixels: the message box at least this wide
READ_EVERY = 0.5             # seconds between reads of the bag
RESULT_SECONDS = 10
PER_COLUMN = 14              # list lines in a column
ICON = 20


def label_for(count):
    return f"{LABEL} ({count})"


def fit(text, measure, room):
    """`text`, cut short with "…" where it is wider than `room` pixels (`measure(text)`: its width)."""
    if measure(text) <= room:
        return text
    while text and measure(text.rstrip() + "…") > room:
        text = text[:-1]
    return text.rstrip() + "…" if text.strip() else ""


def status_width(inv_right, status_left):
    """The message box's width (screen pixels): up to the inventory's right edge `inv_right`, from
    `status_left`, and at least SMALLEST_STATUS."""
    return max(SMALLEST_STATUS, inv_right - status_left)


def spot(inv, gui_h):
    """(x, y) in GUI pixels for the button: under the inventory `inv` (x, y, w, h), or above it
    without room under it."""
    x, y, w, h = inv
    below = y + h + GAP
    if below + HEIGHT <= gui_h:
        return x, below
    return x, max(0, y - GAP - HEIGHT)


def ticked_items(lines, off):
    """The items of `lines` ticked at first: those this character didn't untick last time."""
    off = {int(i) for i in off}
    return [ln.item for ln in lines if ln.item not in off]


def new_off(off, shown, ticked):
    """The character's unticked items after a Store: the shown ones left unticked join, the
    ticked ones leave; items not shown this time keep their tick."""
    return sorted(({int(i) for i in off} - set(ticked)) | (set(shown) - set(ticked)))


class StoreButton:
    def __init__(self, app, client):
        self.app, self.client = app, client
        self.events = queue.Queue()
        self.visible = False
        self.hover = False
        self.size = (0, 0)
        self.text = label_for(0)
        self.lines = []
        self.read_at = 0.0
        self.result_until = 0.0
        self.list = None             # the list window while it's open
        self.started = 0.0
        self.drawn = None
        self.message = ""
        self.fonts = {}              # (family, pixels, bold) -> Font

        self.top = tk.Toplevel(app.root)
        self.top.title("CLEAR-B Overlay: Store in Tank")
        self.top.overrideredirect(True)
        not_closable(self.top)
        self.top.attributes("-topmost", True)
        self.top.configure(bg=F.COLORS["bg"])
        self.canvas = tk.Canvas(self.top, bd=0, highlightthickness=0, bg=F.COLORS["bg"])
        self.status = tk.Label(self.top, text="", anchor="w", bg=F.COLORS["bg"], fg=F.COLORS["text"], bd=0,
                               padx=5, highlightthickness=1, highlightbackground=F.COLORS["border"])
        self.canvas.bind("<Enter>", lambda e: self._set_hover(True))
        self.canvas.bind("<Leave>", lambda e: self._set_hover(False))
        self.canvas.bind("<Button-1>", lambda e: self.open_list())
        self.top.update_idletasks()
        overlay_style(self.top)
        self.top.withdraw()

    # ------------------------------------------------------------ state

    @property
    def running(self):
        return getattr(self.app, "storing", None) is self.client

    def enabled(self):
        return bool(self.app.settings.get("tank_store_button", True))

    def stacks(self):
        return sum(len(ln.slots) for ln in self.lines)

    def name_of(self, item):
        names = getattr(self.app, "item_names", None)
        try:
            known = names.get(item) if names is not None else None
        except Exception:
            known = None
        if not known:
            from .gear import _known_names
            known = _known_names().get(str(item))
        return known

    def read_bag(self):
        try:
            self.lines = TS.lines(self.client.reads.inventory() or {}, TS.storable(self.app), self.name_of)
        except Exception as e:
            log.debug("%s: can't read the bag: %s", self.client.label(), e)
            self.lines = []

    def inventory(self):
        """The inventory's rectangle (GUI pixels) if it is open, else None."""
        reads, gui = self.client.reads, self.client.gui
        try:
            control = reads.control(S.INVENTORY_WINDOW)
            if control and reads.shown(control) is True and "(hidden)" not in str(gui.describe(control)):
                return RB.rect_of(gui, control)
        except Exception:
            pass
        return None

    def say(self, text, result=False):
        self.message = text                  # (fitted into its box as it is placed)
        if result:
            self.result_until = time.monotonic() + RESULT_SECONDS

    # ------------------------------------------------------------ the button

    def _set_hover(self, on):
        self.hover = on
        self.draw()

    def greyed(self):
        return self.running or R.busy(self.app) is not None or not self.lines

    def font(self, h, bold):
        """The overlays' heading font (floating.HEAD: theirs, or the Dashboard theme's), sized for
        a button `h` pixels tall."""
        key = (F.HEAD["family"], max(9, round(h * 0.58)), bold)
        if key not in self.fonts:
            self.fonts[key] = tkfont.Font(root=self.top, family=key[0], size=-key[1],
                                          weight="bold" if bold else "normal")
        return self.fonts[key]

    def draw(self):
        """In the overlays' look: their background and border (the accent while hovered over), their
        text; greyed out (faint text) while a run is under way, or with nothing to store."""
        c, (w, h) = self.canvas, self.size
        c.delete("all")
        if not w or not h:
            return
        greyed = self.greyed()
        c.configure(bg=F.COLORS["bg"])
        edge = F.COLORS["unlocked"] if self.hover and not greyed else F.COLORS["border"]
        c.create_rectangle(0, 0, w - 1, h - 1, fill=F.COLORS["bg"], outline=edge)
        c.create_text(w // 2, h // 2, text=self.text, font=self.font(h, True),
                      fill=F.COLORS["faint"] if greyed else F.COLORS["text"], anchor="center")

    def tick(self):
        """Every poll: show the button under the open inventory, or hide it."""
        self._drain()
        client = self.client
        if not self.running and not (self.enabled() and client.hwnd and client.name and not self.app.overlays_hidden()):
            self.hide()
            return
        try:
            inv = self.inventory()
        except Exception:
            inv = None
        if inv is None and not self.running:
            self.hide()
            return
        if not (self.running or in_front(client.hwnd) or self.list is not None):
            self.hide()
            return
        if not self.running and time.monotonic() - self.read_at >= READ_EVERY:
            self.read_at = time.monotonic()
            self.read_bag()
        showing_result = time.monotonic() < self.result_until
        if not (self.lines or self.running or showing_result or self.list is not None):
            self.hide()
            return
        if inv is None:                      # (running: the inventory closed under it; the run says)
            return
        try:
            gw, gh = client.gui.size()
            ox, oy, cw, ch = client_origin_and_size(client.hwnd)
        except Exception:
            return
        sx, sy = cw / gw, ch / gh
        text = label_for(self.stacks())
        bx, by = spot(inv, gh)
        h = round(HEIGHT * sy)
        w = self.font(h, True).measure(text) + 2 * PAD
        left = ox + round(bx * sx)
        status_x = w + round(STATUS_GAP * sx)
        status_w = status_width(ox + round((inv[0] + inv[2]) * sx), left + status_x)
        show_status = self.running or showing_result
        total_w = status_x + status_w if show_status else w
        self.top.geometry(f"{total_w}x{h}+{left}+{oy + round(by * sy)}")
        self.canvas.place(x=0, y=0, width=w, height=h)
        colors = (F.COLORS["bg"], F.COLORS["border"], F.COLORS["text"], F.COLORS["faint"], F.COLORS["unlocked"],
                  F.HEAD["family"])
        key = (w, h, text, self.greyed(), self.hover, colors)
        if key != self.drawn:
            self.drawn, self.size, self.text = key, (w, h), text
            self.top.configure(bg=F.COLORS["bg"])
            self.draw()
        if show_status:
            font = self.font(h, False)
            shown = fit(self.message, font.measure, status_w - 12)
            look = dict(text=shown, font=font, bg=F.COLORS["bg"], fg=F.COLORS["text"],
                        highlightbackground=F.COLORS["border"], highlightcolor=F.COLORS["border"])
            if any(str(self.status.cget(k)) != str(v) for k, v in look.items()):
                self.status.configure(**look)
            self.status.place(x=status_x, y=0, width=status_w, height=h)
        else:
            self.status.place_forget()
        if not self.visible:
            self.top.deiconify()
            overlay_style(self.top)
            self.visible = True

    def hide(self):
        if self.visible:
            self.top.withdraw()
            self.visible = False
        if self.list is not None and not self.running:
            self.close_list()

    def close(self):
        self.close_list()
        try:
            self.top.destroy()
        except tk.TclError:
            pass

    # ------------------------------------------------------------ the list

    def open_list(self):
        if self.running or self.list is not None:
            return
        why = R.logged_in(self.client) or R.busy(self.app)
        if why:
            self.say(why, result=True)
            return
        self.read_bag()
        if not self.lines:
            self.say("No inventory items can be stored in the Material Tank.", result=True)
            return
        self.list = StoreList(self, self.lines)

    def close_list(self):
        if self.list is not None:
            self.list.destroy()
            self.list = None

    def off(self):
        return list(self.app.char_settings(self.client.name).get("tank_store_off") or [])

    def store(self, shown, ticked):
        """Store (the list's button): the ticks kept for next time, the game in front, and the run."""
        settings = self.app.char_settings(self.client.name)
        settings["tank_store_off"] = new_off(settings.get("tank_store_off") or [], shown, ticked)
        self.app.save_settings()
        self.close_list()
        if not ticked:
            return
        why = R.logged_in(self.client) or R.busy(self.app)
        if why:
            self.say(why, result=True)
            return
        if self.client.hwnd:
            force_foreground(self.client.hwnd)
        self.app.storing = self.client
        self.started = time.monotonic()
        self.say("Storing…")
        self.draw()
        TS.escape_pressed()                   # (forget an Escape pressed before the start)
        log.info("%s: Store in tank: %s item(s)", self.client.label(), len(ticked))
        threading.Thread(target=self.work, args=(list(ticked), TS.storable(self.app)), daemon=True,
                         name="store in tank").start()

    def work(self, items, storable):
        send = self.events.put
        pressed = {"escape": False}
        done = {"n": 0}

        stopping = self.stopping = threading.Event()   # (set by stop_run: the item-loss guard)

        def stop():
            if not pressed["escape"] and TS.escape_pressed():
                pressed["escape"] = True
            return pressed["escape"] or stopping.is_set() or getattr(self.app, "closing", False)

        def progress(n, total, name):
            done["n"] = n
            send(("say", f"Storing {n + 1}/{total}: {name}"))
        try:
            stored, skipped = TS.run(self.client.pid, items, storable, progress, stop,
                                     notify=lambda text: send(("say", text)), name_of=self.name_of)
            log.info("%s: Store in tank: %s stack(s) stored, skipped %s", self.client.label(), stored, skipped)
            send(("done", TS.summary(stored, skipped)))
        except S.Cancelled:                    # (Escape; or while it waited for the mouse)
            log.info("%s: Store in tank stopped (Escape) after %s stack(s)", self.client.label(), done["n"])
            send(("done", (f"Stopped (Escape) after {done['n']} stacks" if done['n'] != 1 else
                           f"Stopped (Escape) after {done['n']} stack")))
        except S.Stop as e:
            log.error("%s: Store in tank stopped: %s", self.client.label(), e)
            send(("done", f"Stopped: {e}", str(e)))          # (and what went wrong: a popup)
        except Exception as e:
            why = RB.why_stopped(e)
            if why:
                log.error("%s: Store in tank stopped: %s (%s: %s)", self.client.label(), why[1], type(e).__name__, e)
                send(("done", why[0], why[1]))
            else:
                log.exception("%s: Store in tank crashed", self.client.label())
                send(("done", "Stopped. See overlay.log for details.", f"{type(e).__name__}: {e}"))

    def _drain(self):
        while not self.events.empty():
            kind, *data = self.events.get()
            if kind == "say":
                self.say(data[0])
            else:
                if self.running:
                    self.app.storing = None
                self.read_at = 0.0
                self.say(data[0], result=True)
                self.draw()
                if len(data) > 1 and getattr(self.app, "problems", None) is not None:
                    self.app.problems.show("store", self.client, [data[1]])


def stop_run(button):
    """Stop `button`'s (a StoreButton's) run under way, before its next stack."""
    stopping = getattr(button, "stopping", None)
    if stopping is not None:
        stopping.set()


class StoreList:
    """The list to tick: one line per item, Select all, Deselect all, Cancel, Store."""

    def __init__(self, button, lines):
        self.button, self.lines = button, lines
        app = button.app
        win = self.win = tk.Toplevel(app.root)
        win.title("Store in Material Tank")
        win.configure(bg=T.CARD)
        win.resizable(False, False)
        win.attributes("-topmost", True)
        T.dark_title_bar(win)
        self.build(win)
        win.protocol("WM_DELETE_WINDOW", self.cancel)
        win.bind("<Escape>", lambda e: self.cancel())
        win.bind("<Return>", lambda e: self.store())
        win.update_idletasks()
        x, y = button.top.winfo_rootx(), button.top.winfo_rooty()
        if not button.visible:
            x, y = win.winfo_screenwidth() // 2, win.winfo_screenheight() // 2
        y = y - win.winfo_reqheight() - 8 if y - win.winfo_reqheight() - 8 >= 0 else y + 30
        x = max(0, min(x, win.winfo_screenwidth() - win.winfo_reqwidth()))
        win.geometry(f"+{x}+{y}")
        popups.dress(win, app)
        stay_on_top(win)

    def build(self, win):
        """The list into `win` (its window, or the Material Tank page's preview)."""
        app = self.button.app
        lines = self.lines
        button = self.button
        self.images = []
        head = tk.Frame(win, bg=T.CARD)
        head.pack(fill="x", padx=14, pady=(12, 6))
        T.label(head, "Store in Material Tank", font=T.FONT_HEAD).pack(side="left")
        ttk.Button(head, text="Deselect All", style="Small.TButton", command=lambda: self.set_all(False)).pack(
            side="right")
        ttk.Button(head, text="Select All", style="Small.TButton", command=lambda: self.set_all(True)).pack(
            side="right", padx=(12, 6))
        rows = tk.Frame(win, bg=T.CARD)
        rows.pack(fill="x", padx=14)
        on = set(ticked_items(lines, button.off()))
        self.vars = []
        for i, ln in enumerate(lines):
            var = tk.BooleanVar(value=ln.item in on)
            var.trace_add("write", lambda *_: self.count())
            self.vars.append((ln.item, var))
            text = f"{ln.name}  ×{ln.count:,}" + (f"  ({len(ln.slots)} stacks)" if len(ln.slots) > 1 else "")
            image = None
            try:
                image = app.item_icon(ln.item, ICON)
            except Exception:
                pass
            if image is not None:
                self.images.append(image)
            ttk.Checkbutton(rows, text=text, variable=var, style="Card.TCheckbutton",
                            **({"image": image, "compound": "left"} if image is not None else {})).grid(
                row=i % PER_COLUMN, column=i // PER_COLUMN, sticky="w", padx=(0, 18), pady=1)
        foot = tk.Frame(win, bg=T.CARD)
        foot.pack(fill="x", padx=14, pady=(10, 12))
        T.label(foot, "Do not move the mouse while this runs. Press Escape to stop.", fg=T.FAINT, font=T.FONT_SMALL).pack(side="left")
        self.go = ttk.Button(foot, text="Store", style="Accent.TButton", command=self.store)
        self.go.pack(side="right")
        ttk.Button(foot, text="Cancel", style="Ghost.TButton", command=self.cancel).pack(side="right", padx=(0, 6))
        self.count()

    def ticked(self):
        return [item for item, var in self.vars if var.get()]

    def count(self):
        stacks = sum(len(ln.slots) for ln, (_, var) in zip(self.lines, self.vars) if var.get())
        self.go.configure(text=f"Store {stacks}" if stacks else "Store",
                          state="normal" if stacks else "disabled")

    def set_all(self, on):
        for _, var in self.vars:
            var.set(on)

    def store(self):
        if not self.ticked():
            return
        self.button.store([ln.item for ln in self.lines], self.ticked())

    def cancel(self):
        self.button.close_list()
        if self.button.client.hwnd:
            force_foreground(self.button.client.hwnd)

    def destroy(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass

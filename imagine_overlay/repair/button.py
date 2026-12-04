"""The "Repair All" button drawn over one client's repair window, next to its Repair button.

Whenever the client's repair window is open (with any repair NPC) and its game window is in
front, the button appears in the window's button bar. Clicking it asks the app to run Repair
All (see repair.py); the result shows next to the button, like "Repaired for 99.1k".
"""
import logging
import time
import tkinter as tk

from . import bot as RB
from ..winutil import client_origin_and_size, hide_overlay, in_front, overlay_style, show_overlay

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

log = logging.getLogger("repair.button")


class _ReadsAsGame:
    """repair.descendants() wants something with .reads; the button has no Game."""
    def __init__(self, reads):
        self.reads = reads


def mix(a, b, t):
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))


class RepairButton:
    def __init__(self, app, client):
        self.app, self.client = app, client
        self.state = "starting"                # shown in the app's client list
        self.last_result = ""
        self.result_until = 0.0
        self.hover = False
        self.size = (0, 0)
        self.visible = False

        self.top = tk.Toplevel(app.root)
        self.top.title("CLEAR-B Overlay: Repair All")
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.configure(bg=STATUS_BG)
        self.canvas = tk.Canvas(self.top, bd=0, highlightthickness=0, bg=GREYED_FILL)
        self.status = tk.Label(self.top, text="", font=FONT, anchor="w", bg=STATUS_BG,
                               fg=STATUS_TEXT, bd=0, padx=4)
        self.canvas.bind("<Enter>", lambda e: self._set_hover(True))
        self.canvas.bind("<Leave>", lambda e: self._set_hover(False))
        self.canvas.bind("<Button-1>", lambda e: app.start_repair(client))
        self.top.update_idletasks()
        overlay_style(self.top)
        hide_overlay(self.top, "repair button")

    @property
    def busy(self):
        return self.app.busy is self.client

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

    def window_open(self):
        """The repair window's control if it is open, else None."""
        reads, gui = self.client.reads, self.client.gui
        try:
            control = reads.control(RB.REPAIR_WINDOW)
            if control and reads.shown(control) is True and "(hidden)" not in str(gui.describe(control)):
                return control
        except Exception:
            pass
        return None

    def where(self):
        """Screen rectangles (button, status) over the repair window, or None to hide."""
        client = self.client
        reads, gui = client.reads, client.gui
        control = self.window_open()
        if not control:
            self.state = "repairing" if self.busy else "ready"
            return None
        self.state = "repairing" if self.busy else "repair window open"
        if not (in_front(client.hwnd) or self.busy):
            return None
        # The Repair button is the left of the two text buttons in the window's button bar.
        parts = RB.descendants(_ReadsAsGame(reads), gui, control)
        buttons = sorted((RB.rect_of(gui, o) for o, d in parts
                          if RB.class_of(d) == RB.TEXT_BUTTON_CLASS), key=lambda r: r[0])
        if len(buttons) != 2:
            return None
        (rx, ry, rw, rh), (cx, _, _, _) = buttons
        gw, gh = gui.size()
        ox, oy, cw, ch = client_origin_and_size(client.hwnd)
        sx, sy = cw / gw, ch / gh
        bx = rx + rw + GAP
        button = (ox + round(bx * sx), oy + round(ry * sy), round(BUTTON_W * sx), round(rh * sy))
        status_w = min(STATUS_W, cx - GAP - (bx + BUTTON_W + GAP))
        return button, (round((BUTTON_W + GAP) * sx), round(status_w * sx))

    def follow(self):
        """Show the button over the repair window, or hide it."""
        try:
            where = self.where() if self.client.hwnd else None
        except Exception as e:      # memory moving under us: try again next poll
            log.debug("%s: placement read failed: %s", self.client.label(), e)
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
                show_overlay(self.top, "repair button")
                overlay_style(self.top)
                self.visible = True
        elif self.visible:
            self.hide()

    def hide(self):
        if self.visible:
            hide_overlay(self.top, "repair button")
            self.visible = False

    def close(self):
        self.top.destroy()

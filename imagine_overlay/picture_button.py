"""The "Take picture" button under one client's Information window, for the dashboard's picture.

After the dashboard's Refresh picture (portrait.Watcher.wanted), while the game's Information
window is open, a button in the overlays' look (floating.COLORS, as Store in Tank's) sits under
it. The player turns (poses) the character in the window's view, on the VA Costume tab, and
presses it: the view is copied then (portrait.Watcher.take). Nothing is clicked or typed in the
game; the button goes once the picture is taken or the wait runs out.
"""
import tkinter as tk
import tkinter.font as tkfont

from . import portrait as PT
from .overlays import floating as F
from .store_button import GAP, HEIGHT, PAD
from .winutil import client_origin_and_size, hide_overlay, in_front, overlay_style, show_overlay

LABEL = "Take picture"
TAKING = "Taking the picture…"


def spot(window, gui_h):
    """(x, y) in GUI pixels for the button: under the Information window `window` (x, y, w, h),
    or above it without room under it."""
    x, y, w, h = window
    below = y + h + GAP
    if below + HEIGHT <= gui_h:
        return x, below
    return x, max(0, y - GAP - HEIGHT)


def label(watcher, pid):
    """The button's text: what it does, that it is at it, or why the last press took none."""
    if pid in watcher.busy:
        return TAKING
    return watcher.note(pid) or LABEL


class PictureButton:
    def __init__(self, app, client):
        self.app, self.client = app, client
        self.visible = False
        self.hover = False
        self.size = (0, 0)
        self.text = LABEL
        self.drawn = None
        self.fonts = {}
        self.top = tk.Toplevel(app.root)
        self.top.title("CLEAR-B Overlay: Take picture")
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.configure(bg=F.COLORS["bg"])
        self.canvas = tk.Canvas(self.top, bd=0, highlightthickness=0, bg=F.COLORS["bg"])
        self.canvas.place(x=0, y=0, relwidth=1, relheight=1)
        self.canvas.bind("<Enter>", lambda e: self._set_hover(True))
        self.canvas.bind("<Leave>", lambda e: self._set_hover(False))
        self.canvas.bind("<Button-1>", lambda e: self.press())
        self.top.update_idletasks()
        overlay_style(self.top)
        hide_overlay(self.top, "picture button")

    @property
    def watcher(self):
        return getattr(self.app, "portraits", None)

    def press(self):
        watcher = self.watcher
        if watcher is None or self.client.pid in watcher.busy:
            return
        watcher.take(self.client)
        self.tick()

    def _set_hover(self, on):
        self.hover = on
        self.draw()

    def font(self, h):
        key = (F.HEAD["family"], max(9, round(h * 0.58)))
        if key not in self.fonts:
            self.fonts[key] = tkfont.Font(root=self.top, family=key[0], size=-key[1], weight="bold")
        return self.fonts[key]

    def draw(self):
        c, (w, h) = self.canvas, self.size
        c.delete("all")
        if not w or not h:
            return
        busy = self.text == TAKING
        c.configure(bg=F.COLORS["bg"])
        edge = F.COLORS["unlocked"] if self.hover and not busy else F.COLORS["border"]
        c.create_rectangle(0, 0, w - 1, h - 1, fill=F.COLORS["bg"], outline=edge)
        c.create_text(w // 2, h // 2, text=self.text, font=self.font(h),
                      fill=F.COLORS["faint"] if busy else F.COLORS["text"], anchor="center")

    def tick(self):
        """Every poll: show the button under the open Information window while a picture is
        asked for, or hide it."""
        watcher, client = self.watcher, self.client
        if watcher is None or not (client.hwnd and client.name):
            self.hide()
            return
        watcher.collect()
        if not watcher.asked(client.pid) or not in_front(client.hwnd):
            self.hide()
            return
        window = PT.window_rect(client)
        if window is None:
            self.hide()
            return
        try:
            gw, gh = client.gui.size()
            ox, oy, cw, ch = client_origin_and_size(client.hwnd)
        except Exception:
            return
        sx, sy = cw / gw, ch / gh
        text = label(watcher, client.pid)
        bx, by = spot(window, gh)
        h = round(HEIGHT * sy)
        w = self.font(h).measure(text) + 2 * PAD
        self.top.geometry(f"{w}x{h}+{ox + round(bx * sx)}+{oy + round(by * sy)}")
        key = (w, h, text, self.hover, F.COLORS["bg"], F.COLORS["border"], F.COLORS["text"], F.HEAD["family"])
        if key != self.drawn:
            self.drawn, self.size, self.text = key, (w, h), text
            self.top.configure(bg=F.COLORS["bg"])
            self.draw()
        if not self.visible:
            show_overlay(self.top, "picture button")
            overlay_style(self.top)
            self.visible = True

    def hide(self):
        if self.visible:
            hide_overlay(self.top, "picture button")
            self.visible = False

    def close(self):
        try:
            self.top.destroy()
        except tk.TclError:
            pass

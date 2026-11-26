"""What the rotation bar, the target frame and the party frames have in common.

Each is a window of its own over the game, placed relative to a point of the game window (its
"anchor": bottom centre for the bar, top centre for the target, left for the party) and
dragged to where the user wants it while the overlays are unlocked. Each has a small gear next
to it that opens its quick settings (sizes, on/off).

Like the list, they let the mouse through to the game while locked, and take clicks (for
dragging) while unlocked; the gear always takes clicks, taking the focus while the cursor is on
it (BuffOverlay.watch_focus).
"""
import time
import tkinter as tk
from tkinter import font as tkfont

from .. import theme as T
from ..winutil import client_origin_and_size, overlay_style
from .presets import BUNDLES, pick

KEY = "#010203"           # the colour Windows makes see-through
GEAR = 18
BLINK_EVERY = 0.25
COLORS = {"bg": "#0b1118", "border": "#2a3a48", "head": "#7f93a3", "text": "#f2f6f8", "faint": "#5d7080",
          "shadow": "#000000", "ok": "#5fb0e0", "glow": "#ff4b3e", "off": "#3a4550", "unlocked": "#5fb0e0",
          "hp": "#2a8a4c", "hp_low": "#b8352c", "mp": "#3f7fd0", "bar_bg": "#1a222a", "mine": "#c9a0ff"}


def seconds_text(left):
    if left < 10:
        return f"{left:.1f}"
    if left < 60:
        return str(int(left))
    s = int(left)
    if s < 3600:
        return f"{s // 60}:{s % 60:02d}"
    return f"{s // 3600}h" if s < 86400 else f"{s // 86400}d"


def shows_off(settings, section, sid):
    """Whether a watched buff that is off still shows in `section` ("you", "partner", "bar",
    "party", "target"): always, never, or only the ones chosen in the picker ("If off")."""
    mode = settings[f"off_{section}"]
    return mode == "all" or (mode == "chosen" and sid in settings["buff_show_off"])


def watched_states(effects, left, watch):
    """[(status ID, seconds left or None, on)] for the IDs in `watch`, bundles included."""
    current = {sid: left.get(sid) for sid in effects}
    out = []
    for sid in watch:
        on = pick(BUNDLES[sid], current) if sid in BUNDLES else (sid if sid in current else None)
        out.append((sid, current.get(on) if on is not None else None, on is not None))
    return out


class Floating:
    title = "IMAGINE Overlay"
    position_key = ""          # the settings key of [dx, dy]
    anchor = (0.5, 0.5)        # (x, y) of the game window, and of this window, as fractions
    default = (0, 0)
    kind = ""                  # its quick settings

    def __init__(self, overlay):
        self.overlay, self.app = overlay, overlay.app
        self.visible, self.click_through, self.drag = False, None, None
        self.fonts = {}
        self.top = tk.Toplevel(self.app.root)
        self.top.title(self.title)
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.configure(bg=KEY)
        self.top.attributes("-transparentcolor", KEY)
        self.canvas = tk.Canvas(self.top, bd=0, highlightthickness=0, bg=KEY, width=10, height=10)
        self.canvas.pack()
        self.canvas.bind("<ButtonPress-1>", self._drag_start)
        self.canvas.bind("<B1-Motion>", self._drag_move)
        self.canvas.bind("<ButtonRelease-1>", self._drag_end)
        overlay.watch_focus(self.canvas)    # only reachable while unlocked
        self.top.update_idletasks()
        self.top.withdraw()

        self.gear = tk.Toplevel(self.app.root)
        self.gear.title(self.title + " settings")
        self.gear.overrideredirect(True)
        self.gear.attributes("-topmost", True)
        self.gear_canvas = tk.Canvas(self.gear, bd=0, highlightthickness=0, bg=COLORS["bg"],
                                     width=GEAR, height=GEAR, cursor="hand2")
        self.gear_canvas.pack()
        self.gear_canvas.bind("<Enter>", lambda e: self._draw_gear(True))
        self.gear_canvas.bind("<Leave>", lambda e: self._draw_gear(False))
        self.gear_canvas.bind("<Button-1>", lambda e: overlay.toggle_panel(self.kind, self.gear))
        overlay.watch_focus(self.gear_canvas)
        self._draw_gear(False)
        self.gear.update_idletasks()
        self.gear.withdraw()

    # ------------------------------------------------------------ for the kinds to fill in

    def enabled(self):
        return True

    def has_content(self):
        return False

    def size(self):
        return 100, 40

    def paint(self, c, w, h):
        pass

    # ------------------------------------------------------------ helpers

    def settings(self):
        return self.overlay.settings()

    def font(self, size, bold=False):
        key = (size, bold)
        if key not in self.fonts:
            self.fonts[key] = tkfont.Font(family="Segoe UI", size=size, weight="bold" if bold else "normal")
        return self.fonts[key]

    def text(self, c, x, y, text, color, font, anchor="center"):
        """Text with a dark edge, readable on anything."""
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (1, 1)):
            c.create_text(x + dx, y + dy, text=text, fill=COLORS["shadow"], font=font, anchor=anchor)
        c.create_text(x, y, text=text, fill=color, font=font, anchor=anchor)

    def fit(self, text, font, width):
        """`text`, shortened with "…" to fit `width` pixels."""
        if font.measure(text) <= width:
            return text
        while text and font.measure(text + "…") > width:
            text = text[:-1]
        return text.rstrip() + "…"

    def blink_off(self):
        return int(time.monotonic() / BLINK_EVERY) % 2 == 1

    def icon(self, c, sid, x, y, size, left, on, font, glow_below=None):
        """A status icon with its seconds left under it (greyed when off)."""
        glow = on and glow_below is not None and left is not None and left <= glow_below
        frame = COLORS["off"] if not on else COLORS["glow"] if glow else COLORS["ok"]
        if not (glow and self.blink_off()):
            c.create_rectangle(x - 1, y - 1, x + size, y + size, outline=frame, width=2 if size >= 24 else 1)
        c.create_image(x, y, image=self.app.icon_for(sid, size, grey=not on), anchor="nw")
        if on:
            label = "on" if left is None else seconds_text(left)
            self.text(c, x + size / 2, y + size + 5 + font.metrics("linespace") / 2, label,
                      COLORS["glow"] if glow else COLORS["text"], font)

    def hp_bar(self, c, x, y, w, h, fraction, color=None):
        c.create_rectangle(x, y, x + w, y + h, fill=COLORS["bar_bg"], outline="")
        if fraction is not None:
            color = color or (COLORS["hp_low"] if fraction <= 0.3 else COLORS["hp"])
            c.create_rectangle(x, y, x + w * fraction, y + h, fill=color, outline="")

    # ------------------------------------------------------------ placing

    def _offset(self):
        position = self.settings()[self.position_key]
        return tuple(position) if position else self.default

    def _xy(self, w, h):
        ox, oy, cw, ch = client_origin_and_size(self.overlay.client.hwnd)
        (ax, ay), (dx, dy) = self.anchor, self._offset()
        return int(ox + ax * cw + dx - ax * w), int(oy + ay * ch + dy - ay * h)

    def _place_gear(self):
        x, y = self.top.winfo_x(), self.top.winfo_y()
        self.gear.geometry(f"{GEAR}x{GEAR}+{x + self.top.winfo_width() + 2}+{y}")
        self.gear.lift()

    def _drag_start(self, e):
        if self.overlay.unlocked:
            self.drag = (e.x_root - self.top.winfo_x(), e.y_root - self.top.winfo_y())

    def _drag_move(self, e):
        if self.drag:
            self.top.geometry(f"+{e.x_root - self.drag[0]}+{e.y_root - self.drag[1]}")
            self._place_gear()

    def _drag_end(self, e):
        if not self.drag:
            return
        self.drag = None
        ox, oy, cw, ch = client_origin_and_size(self.overlay.client.hwnd)
        w, h = self.top.winfo_width(), self.top.winfo_height()
        (ax, ay) = self.anchor
        dx = round(self.top.winfo_x() + ax * w - (ox + ax * cw))
        dy = round(self.top.winfo_y() + ay * h - (oy + ay * ch))
        self.settings()[self.position_key] = [dx, dy]
        self.app.save_settings()

    def _draw_gear(self, hover):
        c = self.gear_canvas
        c.delete("all")
        on = hover or self.overlay.panel_is(self.kind)
        c.create_text(GEAR // 2, GEAR // 2, text="⚙", fill=T.ACCENT_HI if on else COLORS["head"],
                      font=("Segoe UI Symbol", 11))

    # ------------------------------------------------------------ every tick

    def show(self):
        unlocked = self.overlay.unlocked
        if not self.enabled() or not (unlocked or self.has_content()):
            self.hide()
            return
        w, h = self.size()
        c = self.canvas
        c.delete("all")
        c.configure(width=w, height=h)
        if unlocked:
            c.create_rectangle(1, 1, w - 2, h - 2, outline=COLORS["unlocked"], dash=(4, 3), fill=COLORS["bg"])
        self.paint(c, w, h)
        if unlocked and not self.has_content():
            self.text(c, w // 2, h // 2, self.title.split(": ")[-1], COLORS["text"], self.font(9, True))
        if not self.drag:
            x, y = self._xy(w, h)
            self.top.geometry(f"{w}x{h}+{x}+{y}")
        if not self.visible:
            self.top.deiconify()
            self.gear.deiconify()
            overlay_style(self.gear)
            self.visible, self.click_through = True, None
        through = not unlocked
        if self.click_through != through:
            self.click_through = through
            overlay_style(self.top, click_through=through)
        self.top.update_idletasks()
        self._place_gear()

    def hide(self):
        if self.visible:
            self.top.withdraw()
            self.gear.withdraw()
            self.visible = False
            self.overlay.close_panel(self.kind)

    def windows(self):
        return [self.top, self.gear] if self.visible else []

    def close(self):
        self.gear.destroy()
        self.top.destroy()

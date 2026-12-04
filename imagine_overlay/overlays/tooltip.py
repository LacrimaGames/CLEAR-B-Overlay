"""The tooltip every overlay shows over a buff or effect the cursor is on: its name, what it does,
and how long it has left ("Show what a buff does when pointing at it", Overlays tab, for all
characters, on).

Locked overlays let the mouse through, so they never hear of the cursor: each overlay looks up
where the cursor is when it redraws (a hit list of (x0, y0, x1, y1, what, seconds left)), and
shows or hides its tooltip. `what` is a status ID (its name and description from the game's
status table), or ("skill", name, description) for a switch skill.
"""
import tkinter as tk

from .. import theme as T
from ..winutil import hide_overlay, overlay_shown, overlay_style, show_overlay
from . import floating as F

WRAP = 280


def enabled(app):
    return bool(getattr(app, "settings", {}).get("buff_tooltips", True))


def describe(app, what, left):
    """(name, what it does, how long it has left) for a hit's `what`."""
    if isinstance(what, tuple):
        kind, name, about = what
        if kind == "cooldown":           # a skill on the rotation bar's skill row
            return name, about, "ready" if left is None else f"ready in {F.seconds_text(left)}"
        return name, about, "switch skill · on"
    status = app.status_table().get(what)
    name = status.name if status else f"Status {what}"
    about = (status.description if status else "").replace("\n", " ").strip()
    return name, about, "no timer" if left is None else f"{F.seconds_text(left)} left"


def hit_at(hits, x, y):
    return next((h for h in hits if h[0] <= x < h[2] and h[1] <= y < h[3]), None)


class Tooltip:
    def __init__(self, app, title):
        self.app, self.title = app, title
        self.top = None
        self.shown_for = None
        self.bg = None
        self.fonts = {}

    def _font(self, size, bold=False):
        key = (size, bold)
        if key not in self.fonts:
            self.fonts[key] = T.Font(family="Segoe UI", size=size, weight="bold" if bold else "normal")
        return self.fonts[key]

    def _make(self):
        c = F.COLORS
        self.bg = c["bg"]
        self.top = tk.Toplevel(self.app.root, bg=c["border"])
        self.top.title(self.title + " tooltip")
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        body = tk.Frame(self.top, bg=c["bg"], padx=10, pady=7)
        body.pack(padx=1, pady=1)
        self.name = tk.Label(body, bg=c["bg"], fg=c["text"], font=self._font(10, True), anchor="w")
        self.name.pack(anchor="w")
        self.about = tk.Label(body, bg=c["bg"], fg="#c9d3da", font=self._font(9), justify="left", anchor="w",
                              wraplength=WRAP)
        self.about.pack(anchor="w", pady=(2, 4))
        self.when = tk.Label(body, bg=c["bg"], fg=c["ok"], font=self._font(8, True), anchor="w")
        self.when.pack(anchor="w")
        hide_overlay(self.top, "tooltip")
        self.shown_for = None

    def show(self, text):
        """Show (name, about, when) by the cursor."""
        if self.top is not None and self.bg != F.COLORS["bg"]:      # the look changed (look.py)
            self.top.destroy()
            self.top = None
        if self.top is None:
            self._make()
        name, about, when = text
        if self.shown_for != text:
            self.shown_for = text
            self.name.configure(text=name)
            self.about.configure(text=about or "No description in the game's data.")
            self.when.configure(text=when)
        self.top.update_idletasks()
        px, py = self.top.winfo_pointerxy()
        tw, th = self.top.winfo_reqwidth(), self.top.winfo_reqheight()
        sw, sh = self.top.winfo_screenwidth(), self.top.winfo_screenheight()
        tx = px + 16 if px + 16 + tw < sw else px - tw - 8
        ty = py + 18 if py + 18 + th < sh else py - th - 8
        self.top.geometry(f"+{tx}+{ty}")
        if not overlay_shown(self.top):
            show_overlay(self.top, "tooltip")
            overlay_style(self.top, click_through=True)
        self.top.lift()

    def hide(self):
        if self.top is not None and overlay_shown(self.top):
            hide_overlay(self.top, "tooltip")

    def close(self):
        if self.top is not None:
            self.top.destroy()
            self.top = None

    def follow(self, window, hits):
        """Show the tooltip for the hit under the cursor in `window`, or hide it."""
        if not enabled(self.app):
            self.hide()
            return
        try:
            x, y = window.winfo_pointerxy()
            hit = hit_at(hits, x - window.winfo_rootx(), y - window.winfo_rooty())
        except tk.TclError:
            hit = None
        if hit is None:
            self.hide()
        else:
            self.show(describe(self.app, hit[4], hit[5]))

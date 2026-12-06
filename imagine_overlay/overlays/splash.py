"""The loading message over the game while CLEAR-B starts: a round badge, "CLEAR-B Starting
Up..." with a ring turning around it, at the bottom right of the game window, until that client's
overlays have what they need (buffs/overlay.py: BuffOverlay.booted). Click-through, so the game
plays on underneath.
"""
import time
import tkinter as tk

from .. import theme as T
from ..storage import asset
from ..winutil import client_origin_and_size, hide_overlay, move_window, overlay_style, show_overlay
from .floating import COLORS, KEY

TEXT = "CLEAR-B"
SUB = "Starting Up"
# after re-entering the game, while only your depository is waited for (the game's ITEM button's
# picture in the badge: opening the inventory speeds it up)
DEPOSITORY_TEXT = "Waiting for depository"
DEPOSITORY_SUB = "Click ITEM to speed it up"
SIZE = 184                  # the badge's diameter
CORNER_GAP = 36             # its distance from the game window's right and bottom edges
RING_TURN = 1.2             # seconds the turning ring takes for one turn
RING_LENGTH = 100           # degrees of the ring drawn
ITEM_PICTURE = "item-button.png"
PICTURE_GAP = 12
DOTS_EVERY = 0.4            # seconds per dot of the "..." that keeps counting
# while a character's overlays are unlocked (Unlock to drag): at the top of its game window
UNLOCKED_TEXT = "Preview active. Move overlays to your desired position"
UNLOCKED_SUB = "Click into the game to lock them again"
TOP_GAP = 60                # the unlocked banner's distance from the game window's top


class Splash:
    """A message over the game, click-through: the loading one (`dots`: "..." counting) in the
    middle, or another (`at_top`: near the top, as the unlocked banner)."""

    def __init__(self, app, client, text=TEXT, sub=SUB, dots=True, at_top=False):
        self.app, self.client = app, client
        self.text, self.sub, self.dots, self.at_top = text, sub, dots, at_top
        self.usual_sub = sub
        self.picture_name = None     # an asset shown at the left (ITEM_PICTURE), or None
        self.waiting = False         # only your depository waited for (waiting_for_depository)
        self.pictures = {}
        self.top = None
        self.visible = False

    def waiting_for_depository(self, waiting):
        """The message for re-entering the game while only your depository is waited for (with the
        ITEM button's picture), or the usual one."""
        self.sub = DEPOSITORY_SUB if waiting else self.usual_sub
        self.waiting = waiting
        self.picture_name = ITEM_PICTURE if waiting else None

    def _picture(self):
        name = self.picture_name
        if not name:
            return None
        if name not in self.pictures:
            try:
                self.pictures[name] = tk.PhotoImage(master=self.app.root, file=asset(name))
            except Exception:
                self.pictures[name] = None
        return self.pictures[name]

    def _build(self):
        top = tk.Toplevel(self.app.root)
        top.title("CLEAR-B Overlay: loading")
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        top.configure(bg=KEY)
        top.attributes("-transparentcolor", KEY)
        self.font = T.Font(family="Segoe UI", size=13, weight="bold")
        self.small = T.Font(family="Segoe UI", size=9)
        self.title_font = T.Font(family="Segoe UI", size=17, weight="bold")
        self.sub_font = T.Font(family="Segoe UI", size=11)
        self.canvas = tk.Canvas(top, bd=0, highlightthickness=0, bg=KEY, width=10, height=10)
        self.canvas.pack()
        top.update_idletasks()
        overlay_style(top, click_through=True)
        hide_overlay(top, "splash")
        self.top = top

    def show(self):
        if self.top is None:
            self._build()
        if self.at_top:
            self._show_banner()
        else:
            self._show_badge()

    def _show_badge(self):
        """The round loading badge at the bottom right of the game window."""
        dots = "." * (1 + int(time.monotonic() / DOTS_EVERY) % 3) if self.dots else ""
        d = SIZE
        r, mid = d / 2, d / 2
        c = self.canvas
        c.delete("all")
        c.configure(width=d, height=d)
        c.create_oval(1, 1, d - 2, d - 2, fill=COLORS["bg"], outline=COLORS["border"], width=2)
        c.create_oval(9, 9, d - 10, d - 10, outline=COLORS["bar_bg"], width=4)        # the ring's track
        start = -(time.monotonic() / RING_TURN * 360) % 360
        c.create_arc(9, 9, d - 10, d - 10, start=start, extent=RING_LENGTH, style="arc",
                     outline=COLORS["ok"], width=4)
        image = self._picture()
        if self.waiting:
            if image is not None:
                c.create_image(mid, mid - 28, image=image)
            c.create_text(mid - self.small.measure(DEPOSITORY_TEXT) / 2, mid + 18, text=DEPOSITORY_TEXT + dots,
                          anchor="w", fill=COLORS["text"], font=self.small)
            c.create_text(mid, mid + 36, text=self.sub, fill=COLORS["faint"], font=self.small)
        else:
            c.create_text(mid, mid - 12, text=self.text, fill=COLORS["text"], font=self.title_font)
            c.create_text(mid - self.sub_font.measure(self.sub) / 2, mid + 16, text=self.sub + dots, anchor="w",
                          fill=COLORS["faint"], font=self.sub_font)          # (the dots don't move the words)
        try:
            ox, oy, cw, ch = client_origin_and_size(self.client.hwnd)
        except Exception:
            return
        x, y = int(ox + cw - d - CORNER_GAP), int(oy + ch - d - CORNER_GAP)
        self._place(d, d, x, y)

    def _place(self, w, h, x, y):
        self.top.geometry(f"{w}x{h}+{x}+{y}")
        move_window(self.top, x, y)
        if not self.visible:
            show_overlay(self.top, "splash")
            overlay_style(self.top, click_through=True)
            self.visible = True

    def _show_banner(self):
        """A box with the message (the unlocked banner) near the top of the game window."""
        dots = "." * (1 + int(time.monotonic() / DOTS_EVERY) % 3) if self.dots else ""
        line = self.text + dots
        image = self._picture()
        indent = image.width() + PICTURE_GAP if image is not None else 0
        text_w = max(self.font.measure(self.text + ("..." if self.dots else "")),
                     self.small.measure(self.sub) if image is not None else 0)
        w = text_w + 48 + indent
        h = self.font.metrics("linespace") + self.small.metrics("linespace") + 30
        if image is not None:
            h = max(h, image.height() + 20)
        c = self.canvas
        c.delete("all")
        c.configure(width=w, height=h)
        c.create_rectangle(0, 0, w - 1, h - 1, fill=COLORS["bg"], outline=COLORS["border"])
        if image is not None:
            c.create_image(16, h / 2, image=image, anchor="w")
        text_h = self.font.metrics("linespace") + self.small.metrics("linespace") + 10
        top_y = (h - text_h) / 2 + self.font.metrics("linespace") / 2
        c.create_text(24 + indent, top_y, text=line, anchor="w", fill=COLORS["text"], font=self.font)
        c.create_text(24 + indent + (w - 48 - indent) / 2, (h + text_h) / 2 - self.small.metrics("linespace") / 2,
                      text=self.sub, fill=COLORS["faint"], font=self.small)
        try:
            ox, oy, cw, ch = client_origin_and_size(self.client.hwnd)
        except Exception:
            return
        x, y = int(ox + (cw - w) / 2), int(oy + TOP_GAP)
        self._place(w, h, x, y)

    def hide(self):
        if self.top is not None and self.visible:
            hide_overlay(self.top, "splash")
        self.visible = False

    def close(self):
        if self.top is not None:
            self.top.destroy()
            self.top = None
        self.visible = False

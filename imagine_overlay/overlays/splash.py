"""The loading message over the game while CLEAR-B starts: "Booting CLEAR-B and loading
overlays..." in the middle of the game window, until that client's overlays have what they need
(buffs/overlay.py: BuffOverlay.booted). Click-through, so the game plays on underneath.
"""
import time
import tkinter as tk

from .. import theme as T
from ..storage import asset
from ..winutil import client_origin_and_size, hide_overlay, move_window, overlay_style, show_overlay
from .floating import COLORS, KEY

TEXT = "Booting CLEAR-B and loading overlays"
SUB = "The overlays show once they're ready"
# after re-entering the game, while only your depository is waited for (the game's ITEM button's
# picture at the left: opening the inventory speeds it up)
DEPOSITORY_SUB = "Waiting for your depository: click ITEM in the game to speed it up"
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
        self.pictures = {}
        self.top = None
        self.visible = False

    def waiting_for_depository(self, waiting):
        """The message for re-entering the game while only your depository is waited for (with the
        ITEM button's picture), or the usual one."""
        self.sub = DEPOSITORY_SUB if waiting else self.usual_sub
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
        self.canvas = tk.Canvas(top, bd=0, highlightthickness=0, bg=KEY, width=10, height=10)
        self.canvas.pack()
        top.update_idletasks()
        overlay_style(top, click_through=True)
        hide_overlay(top, "splash")
        self.top = top

    def show(self):
        if self.top is None:
            self._build()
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
        x, y = int(ox + (cw - w) / 2), int(oy + (TOP_GAP if self.at_top else (ch - h) / 2))
        self.top.geometry(f"{w}x{h}+{x}+{y}")
        move_window(self.top, x, y)
        if not self.visible:
            show_overlay(self.top, "splash")
            overlay_style(self.top, click_through=True)
            self.visible = True

    def hide(self):
        if self.top is not None and self.visible:
            hide_overlay(self.top, "splash")
        self.visible = False

    def close(self):
        if self.top is not None:
            self.top.destroy()
            self.top = None
        self.visible = False

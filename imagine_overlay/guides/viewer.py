"""A route picture big: a window over the middle of the game, the picture as large as fits it (a
whole number smaller, never stretched), its caption and who made it above. ‹ › and the arrow
keys go to the dungeon's other pictures; ×, Esc or a click on the picture closes it.

It takes the mouse and keys while the cursor is on it (the game doesn't see those clicks) and
gives the game its focus back when closed.
"""
import logging
import math
import tkinter as tk

from .. import popups, theme as T
from ..winutil import client_origin_and_size, not_closable

log = logging.getLogger("guides")

FILL = 0.92          # of the game window the picture may take at most


def fit_scale(w, h, room_w, room_h):
    """The whole number a `w` x `h` picture is made smaller by to fit `room_w` x `room_h`."""
    return max(1, math.ceil(max(w / max(1, room_w), h / max(1, room_h))))


class Viewer:
    def __init__(self, overlay, pictures, index=0):
        self.overlay, self.app = overlay, overlay.app
        self.pictures, self.index = pictures, index
        self.image = None
        self.top = tk.Toplevel(self.app.root, bg=T.CARD, highlightthickness=1, highlightbackground=T.BORDER)
        self.top.title("CLEAR-B Overlay: route picture")
        self.top.withdraw()
        self.top.overrideredirect(True)
        not_closable(self.top, self.close)
        self.top.attributes("-topmost", True)
        head = tk.Frame(self.top, bg=T.CARD)
        head.pack(fill="x", padx=8, pady=(6, 4))
        self.caption = T.label(head, "", font=T.FONT_HEAD)
        self.caption.pack(side="left")
        for text, command in (("×", self.close), ("›", lambda: self.go(1)), ("‹", lambda: self.go(-1))):
            b = T.label(head, text, fg=T.MUTED, font=("Segoe UI", 13), cursor="hand2")
            b.pack(side="right", padx=(10, 0))
            b.bind("<Button-1>", lambda e, c=command: c())
        self.by = T.label(self.top, "", fg=T.MUTED, font=T.FONT_SMALL)
        self.by.pack(anchor="w", padx=8)
        self.picture = tk.Label(self.top, bg=T.CARD, fg=T.TEXT, font=T.FONT, cursor="hand2", bd=0)
        self.picture.pack(padx=8, pady=(4, 8))
        self.picture.bind("<Button-1>", lambda e: self.close())
        for key, command in (("<Escape>", self.close), ("<Left>", lambda: self.go(-1)), ("<Right>", lambda: self.go(1))):
            self.top.bind(key, lambda e, c=command: c())
        popups.dress(self.top, self.app)
        overlay.watch_focus(self.top)
        self.show()

    def go(self, step):
        if len(self.pictures) > 1:
            self.index = (self.index + step) % len(self.pictures)
            self.show()

    def show(self):
        p = self.pictures[self.index]
        try:
            ox, oy, cw, ch = client_origin_and_size(self.overlay.client.hwnd)
        except Exception:
            ox, oy, cw, ch = 0, 0, self.top.winfo_screenwidth(), self.top.winfo_screenheight()
        try:
            image = tk.PhotoImage(master=self.top, file=p["file"])
            k = fit_scale(image.width(), image.height(), cw * FILL - 16, ch * FILL - 70)
            if k > 1:
                small = tk.PhotoImage(master=self.top)
                small.tk.call(small, "copy", image, "-subsample", k, k)
                image = small
        except tk.TclError as e:
            log.warning("route picture %s not read: %s", p["file"], e)
            image = None
        self.image = image
        self.picture.configure(image=image if image is not None else "",
                               text="" if image is not None else "This picture could not be opened.")
        count = f"  ·  {self.index + 1} of {len(self.pictures)}" if len(self.pictures) > 1 else ""
        self.caption.configure(text=p["caption"] + count)
        self.by.configure(text=("From " + p["by"]) if p["by"] else "")
        self.top.update_idletasks()
        w, h = self.top.winfo_reqwidth(), self.top.winfo_reqheight()
        self.top.geometry(f"+{int(ox + max(0, (cw - w) / 2))}+{int(oy + max(0, (ch - h) / 2))}")
        self.top.deiconify()
        self.top.lift()
        self.top.focus_force()

    def close(self):
        try:
            self.top.destroy()
        except tk.TclError:
            pass
        self.overlay.top.after(150, self.overlay.give_back_focus)

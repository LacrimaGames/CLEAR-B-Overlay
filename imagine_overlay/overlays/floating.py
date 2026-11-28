"""What the rotation bar, the target frame and the party frames have in common.

Each is a window of its own over the game, placed relative to a point of the game window (its
"anchor": bottom centre for the bar, top centre for the target, left for the party) and
dragged to where the user wants it while the overlays are unlocked. Each has a header with its
name and, inside it on the right, a small gear that opens its quick settings (sizes, on/off),
like the buff list.

Like the list, they let the mouse through to the game while locked, and take clicks (for
dragging) while unlocked. The gear is drawn in the window itself: the window takes clicks, and
the focus, while the cursor is on it (buttons.py).
"""
import time
import tkinter as tk

from .. import theme as T
from ..winutil import client_origin_and_size, move_window, overlay_style
from ..buffs.presets import BUNDLES, pick
from .buttons import HasButtons

KEY = "#010203"           # the colour Windows makes see-through
GEAR = 18
HEAD_H = 20               # the header strip: the overlay's name, and its gear
BLINK_EVERY = 0.25
COLORS = {"bg": "#0b1118", "border": "#2a3a48", "head": "#7f93a3", "text": "#f2f6f8", "faint": "#5d7080",
          "shadow": "#000000", "ok": "#5fb0e0", "glow": "#ff4b3e", "off": "#3a4550", "unlocked": "#5fb0e0",
          "hp": "#2a8a4c", "hp_low": "#b8352c", "mp": "#3f7fd0", "bar_bg": "#1a222a", "mine": "#c9a0ff",
          "debuff": "#c0392b", "reflect": "#ff5a4e", "weak": "#5fd08a",
          "reflect_bg": "#b8261d", "drain_bg": "#7a2fb0"}
HEAD = {"family": "Segoe UI"}     # the headings' font family (look.py: a Dashboard theme's, or this)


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


class Floating(HasButtons):
    header = True              # False: no header strip; the gear sits at the right of the first line
    first_line = HEAD_H        # without a header: the first line's height (for the gear)
    title = "CLEAR-B Overlay"
    position_key = ""          # the settings key of [dx, dy]
    anchor = (0.5, 0.5)        # (x, y) of the game window, and of this window, as fractions
    default = (0, 0)
    kind = ""                  # its quick settings

    def __init__(self, overlay):
        self.overlay, self.app = overlay, overlay.app
        self.visible, self.drag = False, None
        self.init_buttons()
        self.dragged_to = None         # (x, y) the window was last dragged to
        self.fonts = {}
        self.hits = []             # [(x0, y0, x1, y1, status ID, seconds left)]: icons with a tooltip
        self.tip = None            # the tooltip window, made when first needed
        self.tip_for = None        # (status ID, text) it shows
        self.top = tk.Toplevel(self.app.root)
        self.top.title(self.title)
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.configure(bg=KEY)
        self.top.attributes("-transparentcolor", KEY)
        self.canvas = T.ReusingCanvas(self.top, bd=0, highlightthickness=0, bg=KEY, width=10, height=10)
        self.canvas.pack()
        self.canvas.bind("<ButtonPress-1>", lambda e: self.press(e) or self._drag_start(e))
        self.canvas.bind("<B1-Motion>", self._drag_move)
        self.canvas.bind("<ButtonRelease-1>", self._drag_end)
        overlay.watch_focus(self.canvas)    # reachable while unlocked, or on its ⚙
        self.top.update_idletasks()
        self.top.withdraw()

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

    def font(self, size, bold=False, family="Segoe UI"):
        key = (size, bold, family)
        if key not in self.fonts:
            self.fonts[key] = T.Font(family=family, size=size, weight="bold" if bold else "normal")
        return self.fonts[key]

    def head_font(self, size=8):
        """A heading's font: the theme's family (look.py)."""
        return self.font(size, True, HEAD["family"])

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
        frame = COLORS["off"] if not on else COLORS["glow"] if glow else \
            COLORS["debuff"] if self.app.is_debuff(sid) else COLORS["ok"]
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

    @staticmethod
    def put(window, x, y, w=None, h=None, on_top=True):
        """Move `window` to screen (x, y) now. Tk's own geometry only moves it once the app is
        idle, which, while a window is dragged over the game, can be seconds away. Tk is told
        too, so it keeps the place."""
        window.geometry((f"{w}x{h}" if w else "") + f"+{int(x)}+{int(y)}")
        move_window(window, x, y, on_top)

    def _drag_start(self, e):
        if self.overlay.unlocked:
            self.drag = (e.x_root - self.top.winfo_x(), e.y_root - self.top.winfo_y())
            self.dragged_to = (self.top.winfo_x(), self.top.winfo_y())

    def _drag_move(self, e):
        # (where it was dragged to is kept: winfo_x/winfo_y report the old place until Windows
        # has moved the window)
        if self.drag:
            x, y = e.x_root - self.drag[0], e.y_root - self.drag[1]
            self.dragged_to = (x, y)
            self.put(self.top, x, y, on_top=False)

    def _drag_end(self, e):
        if not self.drag:
            return
        self.drag = None
        ox, oy, cw, ch = client_origin_and_size(self.overlay.client.hwnd)
        w, h = self.top.winfo_width(), self.top.winfo_height()
        (ax, ay) = self.anchor
        x, y = self.dragged_to
        dx = round(x + ax * w - (ox + ax * cw))
        dy = round(y + ay * h - (oy + ay * ch))
        self.settings()[self.position_key] = [dx, dy]
        self.app.save_settings()

    # ------------------------------------------------------------ its buttons (buttons.py)

    def owner(self):
        return self.overlay

    def redraw(self):
        if self.visible:
            self.show()

    def pressed(self, name):
        if name == "gear":
            self.overlay.toggle_panel(self.kind, self.spot("gear"))

    def paint_buttons(self, c, w):
        """The ⚙, inside the header on the right (without a header: at the right of the first line)."""
        line = HEAD_H if self.header else self.first_line
        x, y = w - GEAR - 3, (line - GEAR) // 2 + 1
        self.zones["gear"] = (x, y, x + GEAR, y + GEAR)
        c.create_rectangle(x, y, x + GEAR - 1, y + GEAR - 1, fill=COLORS["bg"], outline="")
        c.create_text(x + GEAR // 2, y + GEAR // 2, text="⚙", font=("Segoe UI Symbol", 11),
                      fill=T.ACCENT_HI if self.button_colors("gear", self.kind) else COLORS["head"])

    # ------------------------------------------------------------ every tick

    def show(self):
        unlocked = self.overlay.unlocked
        if not self.enabled() or not (unlocked or self.has_content()):
            self.hide()
            return
        w, body_h = self.size()
        h = body_h + (HEAD_H if self.header else 0)
        c = self.canvas
        c.delete("all")
        c.configure(width=w, height=h)
        self.hits = []
        if unlocked:
            c.create_rectangle(1, 1, w - 2, body_h - 2, outline=COLORS["unlocked"], dash=(4, 3), fill=COLORS["bg"])
        self.paint(c, w, body_h)
        if unlocked and not self.has_content():
            self.text(c, w // 2, body_h // 2, self.title.split(": ")[-1], COLORS["text"], self.font(9, True))
        if self.header:
            c.move("all", 0, HEAD_H)               # the body goes under the header
            self.hits = [(x0, y0 + HEAD_H, x1, y1 + HEAD_H, *rest) for x0, y0, x1, y1, *rest in self.hits]
            c.create_rectangle(0, 0, w - 1, HEAD_H, fill=COLORS["bg"],
                               outline=COLORS["unlocked"] if unlocked else COLORS["border"])
            name = self.title.split(": ")[-1].upper() + ("  ·  drag" if unlocked else "")
            c.create_text(6, HEAD_H // 2 + 1, text=self.fit(name, self.head_font(), w - GEAR - 14), anchor="w",
                          fill=COLORS["head"], font=self.head_font())
        self.zones = {}
        self.paint_buttons(c, w)
        c.finish()
        if not self.drag:
            x, y = self._xy(w, h)
            self.put(self.top, x, y, w, h, on_top=False)
        else:
            # being dragged: where it was dragged to, not winfo_x/winfo_y, which still report the
            # old place until Windows has moved it (the buttons would jump back there)
            x, y = self.dragged_to
            self.top.geometry(f"{w}x{h}")
        if not self.visible:
            self.top.deiconify()
            self.visible, self.click_through = True, None
        self.mouse_style()
        self._hover()

    # ------------------------------------------------------------ tooltips

    # Locked, the window lets the mouse through, so it never hears of the cursor: where the
    # cursor is gets looked up every tick instead.

    def _hover(self):
        x, y = self.top.winfo_pointerxy()
        x, y = x - self.top.winfo_rootx(), y - self.top.winfo_rooty()
        hit = next((h for h in self.hits if h[0] <= x < h[2] and h[1] <= y < h[3]), None)
        if hit is None:
            self._hide_tip()
            return
        sid, left = hit[4], hit[5]
        status = self.app.status_table().get(sid)
        name = status.name if status else f"Status {sid}"
        about = (status.description if status else "").replace("\n", " ").strip()
        when = "no timer" if left is None else f"{seconds_text(left)} left"
        text = (name, about, when)
        if self.tip is not None and self.tip_bg != COLORS["bg"]:     # the look changed (look.py)
            self.tip.destroy()
            self.tip, self.tip_for = None, None
        if self.tip is None:
            self._make_tip()
        if self.tip_for != text:
            self.tip_for = text
            self.tip_name.configure(text=name)
            self.tip_about.configure(text=about or "No description in the game's data.")
            self.tip_when.configure(text=when)
        self.tip.update_idletasks()
        px, py = self.top.winfo_pointerxy()
        tw, th = self.tip.winfo_reqwidth(), self.tip.winfo_reqheight()
        sw, sh = self.tip.winfo_screenwidth(), self.tip.winfo_screenheight()
        tx = px + 16 if px + 16 + tw < sw else px - tw - 8
        ty = py + 18 if py + 18 + th < sh else py - th - 8
        self.tip.geometry(f"+{tx}+{ty}")
        if not self.tip.winfo_viewable():
            self.tip.deiconify()
            overlay_style(self.tip, click_through=True)
        self.tip.lift()

    def _make_tip(self):
        self.tip_bg = COLORS["bg"]
        self.tip = tk.Toplevel(self.app.root, bg=COLORS["border"])
        self.tip.title(self.title + " tooltip")
        self.tip.overrideredirect(True)
        self.tip.attributes("-topmost", True)
        body = tk.Frame(self.tip, bg=COLORS["bg"], padx=10, pady=7)
        body.pack(padx=1, pady=1)
        self.tip_name = tk.Label(body, bg=COLORS["bg"], fg=COLORS["text"], font=self.font(10, True), anchor="w")
        self.tip_name.pack(anchor="w")
        self.tip_about = tk.Label(body, bg=COLORS["bg"], fg="#c9d3da", font=self.font(9), justify="left",
                                  anchor="w", wraplength=280)
        self.tip_about.pack(anchor="w", pady=(2, 4))
        self.tip_when = tk.Label(body, bg=COLORS["bg"], fg=COLORS["ok"], font=self.font(8, True), anchor="w")
        self.tip_when.pack(anchor="w")
        self.tip.withdraw()

    def _hide_tip(self):
        if self.tip is not None and self.tip.winfo_viewable():
            self.tip.withdraw()

    def hide(self):
        self._hide_tip()
        self.lose_hover()
        if self.visible:
            self.top.withdraw()
            self.visible = False
            self.overlay.close_panel(self.kind)

    def windows(self):
        return [self.top] if self.visible else []

    def close(self):
        if self.tip is not None:
            self.tip.destroy()
        self.top.destroy()

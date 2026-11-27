"""The equipment durability overlay: one line like the game's own ("Equipment Durability (80%)");
its ▾ opens every item with a durability, worst first, as "name  current / maximum".

Once a piece's durability falls to its threshold (gear.warn_at: set in the Repair tab), the line
turns into a blinking warning, "Warning: Grid Top at 7 / 30", and the piece shows in red. The
durability is read from the client's memory (gear.py); nothing is clicked.
"""
import time
import tkinter as tk

from .. import gear as GR
from .. import theme as T
from ..winutil import overlay_style
from .floating import COLORS, GEAR, Floating

PAD = 8
READ_EVERY = 2.0             # seconds between reads of the durability
WARN = "#e2473c"
LOW_BG = "#3a1414"


class GearFrame(Floating):
    title = "CLEAR-B Overlay: equipment durability"
    position_key = "gear_position"
    anchor = (0.5, 0.0)          # top centre
    default = (0, 40)
    kind = "gear"
    header = False

    def __init__(self, overlay):
        super().__init__(overlay)
        self.items = []
        self.waiting = True          # the first read hasn't come back yet
        self.read_at = 0.0
        # the ▾ at the left of the line opens and closes the list of pieces (a quick panel, like
        # the ⚙'s; a click into the game closes it too). The overlay lets
        # clicks through to the game, so, like the ⚙, it is a small window of its own.
        self.arrow = tk.Toplevel(self.app.root)
        self.arrow.title(self.title + " list")
        self.arrow.overrideredirect(True)
        self.arrow.attributes("-topmost", True)
        self.arrow_canvas = tk.Canvas(self.arrow, bd=0, highlightthickness=0, bg=COLORS["bg"],
                                      width=GEAR, height=GEAR, cursor="hand2")
        self.arrow_canvas.pack()
        self.arrow_canvas.bind("<Enter>", lambda e: self._draw_arrow(True))
        self.arrow_canvas.bind("<Leave>", lambda e: self._draw_arrow(False))
        self.arrow_canvas.bind("<Button-1>", lambda e: overlay.toggle_panel("gear_list", self.arrow))
        overlay.watch_focus(self.arrow_canvas)
        self._draw_arrow(False)
        self.arrow.update_idletasks()
        self.arrow.withdraw()

    def enabled(self):
        return self.settings()["gear_enabled"]

    def read(self):
        if not self.enabled() or time.monotonic() - self.read_at < READ_EVERY:
            return
        self.read_at = time.monotonic()
        client = self.overlay.client
        tracker = getattr(client, "gear_tracker", None)
        if tracker is None:
            tracker = client.gear_tracker = GR.Tracker(self.app.item_names)
        self.items = tracker.read(client)
        self.waiting = not self.items and (tracker.scanning or not tracker.searched)

    def _draw_arrow(self, hover):
        c = self.arrow_canvas
        c.delete("all")
        c.configure(bg=LOW_BG if GR.low(self.items, self.settings()) and not self.blink_off() else COLORS["bg"])
        on = hover or self.overlay.panel_is("gear_list")
        c.create_text(GEAR // 2, GEAR // 2, text="▾", fill=T.ACCENT_HI if on else "#c9a24a",
                      font=("Segoe UI Symbol", 11))

    def _draw_gear(self, hover):
        super()._draw_gear(hover)
        if hasattr(self, "arrow_canvas"):       # (the base class draws its gear before the arrow exists)
            self._draw_arrow(False)        # (redrawn with the gears when a panel opens or closes)

    def buttons(self):
        """The small windows that take clicks, besides the ⚙."""
        return [self.arrow]

    def _place_gear(self, x=None, y=None, w=None):
        super()._place_gear(x, y, w)
        if x is None:
            x, y = self.top.winfo_x(), self.top.winfo_y()
        self.arrow.geometry(f"{GEAR}x{GEAR}+{x + 2}+{y + (self.first_line - GEAR) // 2 + 1}")
        self.arrow.lift()

    def show(self):
        super().show()
        if self.visible and self.arrow.state() == "withdrawn":
            self.arrow.deiconify()
            overlay_style(self.arrow)        # (placed by the show above, with the ⚙)
        elif not self.visible:
            self.arrow.withdraw()
        if self.visible:
            self._draw_arrow(False)

    def hide(self):
        super().hide()
        self.arrow.withdraw()
        self.overlay.close_panel("gear_list")

    def windows(self):
        return super().windows() + ([self.arrow] if self.visible else [])

    def close(self):
        self.arrow.destroy()
        super().close()

    def has_content(self):
        return bool(self.items) or self.waiting       # while the first search runs: "reading..."

    def _fonts(self):
        t = self.settings()["gear_text"]
        return self.font(t, True), self.font(t)

    def size(self):
        bold, _ = self._fonts()
        self.first_line = bold.metrics("linespace") + 10
        return self.settings()["gear_width"], self.first_line

    def paint(self, c, w, h):
        s = self.settings()
        bold, normal = self._fonts()
        c.create_rectangle(0, 0, w - 1, h - 1, fill=COLORS["bg"], outline=COLORS["border"])
        low = GR.low(self.items, s)
        y = self.first_line / 2
        if low:
            g = low[0]
            more = f"  (+{len(low) - 1} more)" if len(low) > 1 else ""
            if not self.blink_off():
                c.create_rectangle(1, 1, w - 2, self.first_line - 1, fill=LOW_BG, outline="")
            text = self.fit(f"Warning: {g.name} at {g.shown} / {g.most}{more}", bold, w - 2 * PAD - 38)
            c.create_text(PAD + 16, y, text=text, anchor="w", fill=WARN, font=bold)
        else:
            pct = GR.overall(self.items)
            c.create_text(PAD + 16, y, text=f"Equipment Durability ({pct}%)" if pct is not None else
                          "Equipment Durability (reading...)", anchor="w", fill=COLORS["text"], font=bold)

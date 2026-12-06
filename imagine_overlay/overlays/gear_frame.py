"""The equipment durability overlay: one line like the game's own ("Equipment Durability (80%)");
its + opens every item with a durability, worst first, as "name  current / maximum" (– while
open: the same buttons as the quest tracker and the Dungeon Guide).

Once a piece's durability falls to its threshold (gear.warn_at: set in the Repair tab), the line
turns into a blinking warning, "Warning: Grid Top at 7 / 30", and the piece shows in red. The
durability is read from the client's memory (gear.py); nothing is clicked.
"""
import time

from .. import gear as GR
from .. import theme as T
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
        self.ammo = []               # bullets and the like that expire (listed apart, by days left)
        self.waiting = True          # the first read hasn't come back yet
        self.read_at = 0.0
        # the + at the left of the line opens and closes the list of pieces (a quick panel, like
        # the ⚙'s; a click into the game closes it too): a button drawn in the line (buttons.py)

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
        self.ammo = list(tracker.ammo)
        self.waiting = not self.items and (tracker.scanning or not tracker.searched)

    def paint_buttons(self, c, w):
        super().paint_buttons(c, w)
        x, y = 2, (self.first_line - GEAR) // 2 + 1
        self.zones["arrow"] = (x, y, x + GEAR, y + GEAR)
        low = GR.low(self.items, self.settings()) and not self.blink_off()
        c.create_rectangle(x, y, x + GEAR - 1, y + GEAR - 1, fill=LOW_BG if low else COLORS["bg"], outline="")
        c.create_text(x + GEAR // 2, y + GEAR // 2, text="–" if self.overlay.panel_is("gear_list") else "+",
                      font=("Segoe UI", 11, "bold"),
                      fill=T.ACCENT_HI if self.button_colors("arrow", "gear_list") else "#c9a24a")

    def pressed(self, name):
        if name == "arrow":
            self.overlay.toggle_panel("gear_list", self.spot("arrow"))
        else:
            super().pressed(name)

    def hide(self):
        super().hide()
        self.overlay.close_panel("gear_list")

    def has_content(self):
        return bool(self.items) or self.waiting       # while the first search runs: "reading..."

    def _fonts(self):
        t = self.settings()["gear_text"]
        return self.font(t, True), self.font(t)

    def size(self):
        bold, _ = self._fonts()
        self.first_line = bold.metrics("linespace") + 10
        return self.settings()["gear_width"], self.first_line

    def kits_note(self):
        """How a kits run started from the list goes, or how it ended (for a few seconds)."""
        note = getattr(self.overlay.client, "kits_note", None)
        return note[0] if note and time.monotonic() < note[1] else None

    def paint(self, c, w, h):
        s = self.settings()
        bold, normal = self._fonts()
        c.create_rectangle(0, 0, w - 1, h - 1, fill=COLORS["bg"], outline=COLORS["border"])
        low = GR.low(self.items, s)
        y = self.first_line / 2
        note = self.kits_note()
        if note:
            c.create_text(PAD + 16, y, text=self.fit(note, bold, w - 2 * PAD - 38), anchor="w",
                          fill=COLORS["text"], font=bold)
        elif low:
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

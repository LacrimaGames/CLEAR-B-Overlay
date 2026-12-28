"""The bag space badge over the game: "Bag 41 / 60  19 free". Orange, with one chime, at
bag_warn free slots or fewer; red and blinking once the bag is full. Reading only: the bag's
contents (Reads.inventory) once a second, and its size from the inventory window's cells while
that is open (kept for when it's closed; BAG_SLOTS until first seen)."""
import time

from .. import i18n as L, plugins as PG, world
from ..buffs import sounds
from .floating import COLORS, GEAR, Floating

READ_EVERY = 1.0             # seconds between reads of the bag
BAG_SLOTS = 50               # the bag's size until the inventory window shows its cells
PAD = 6


def bag_state(used, size, warn):
    """("ok" | "low" | "full", free slots)."""
    free = max(0, size - used)
    if free <= 0:
        return "full", 0
    return ("low" if free <= warn else "ok"), free


class BagBadge(Floating):
    title = "CLEAR-B Overlay: bag space"
    position_key = "bag_position"
    anchor = (1.0, 1.0)          # bottom right
    default = (-20, -170)
    kind = "bag"
    header = False
    first_line = 24

    def __init__(self, overlay):
        super().__init__(overlay)
        self.used = None
        self.read_at = -1e9
        self.warned = False          # the chime played for this time it got low

    def enabled(self):
        return bool(self.settings().get("bag_enabled", True))

    def has_content(self):
        return self.used is not None

    def _size(self):
        s = self.settings()
        return int(s.get("bag_size") or BAG_SLOTS)

    def read(self):
        now = time.monotonic()
        if now - self.read_at < READ_EVERY:
            return
        self.read_at = now
        reads = self.overlay.client.reads
        try:
            held = world.bag(self.overlay.client) or {}
            self.used = sum(1 for slot in held if 0 <= slot < self._size())
        except Exception:
            self.used = None
            return
        try:                         # the bag's real size, while its window shows its cells
            control = reads.inventory_control()
            if control and reads.shown(control) is True:
                cells = reads.inventory_cells() or {}
                if len(cells) >= 10 and len(cells) != self.settings().get("bag_size"):
                    self.settings()["bag_size"] = len(cells)
                    self.app.save_settings()
        except Exception:
            pass
        state, _ = bag_state(self.used, self._size(), self.settings().get("bag_warn", 5))
        if state == "ok":
            self.warned = False
        elif not self.warned:
            self.warned = True
            if self.settings().get("bag_sound", True) and self.overlay.sounds_allowed():
                sounds.play("low")

    def show(self):
        s = self.settings()
        if (self.enabled() or s.get("bag_sound", True)) and PG.kind_on(self.app, self.kind):
            self.read()                      # (the chime works with the badge hidden too)
        super().show()

    def _font(self):
        return self.font(self.settings().get("bag_text", 10), True)

    def size(self):
        font = self._font()
        text = L.tr(self._text())            # (as it is drawn: other languages need more room)
        return font.measure(text) + 2 * PAD + GEAR + 8, max(font.metrics("linespace") + 2 * PAD, self.first_line)

    def _text(self):
        if self.used is None:
            return "Bag"
        size = self._size()
        state, free = bag_state(self.used, size, self.settings().get("bag_warn", 5))
        if state == "full":
            return "Bag full"
        return f"Bag {min(self.used, size)} / {size}   {free} free"

    def paint(self, c, w, h):
        font = self._font()
        state = "ok"
        if self.used is not None:
            state, _ = bag_state(self.used, self._size(), self.settings().get("bag_warn", 5))
        color = {"ok": COLORS["text"], "low": COLORS["low"], "full": COLORS["blink"]}[state]
        edge = {"ok": COLORS["border"], "low": COLORS["low"], "full": COLORS["blink"]}[state]
        c.create_rectangle(0, 0, w - 1, h - 1, fill=COLORS["bg"], outline=edge, width=1 if state == "ok" else 2)
        if state == "full" and self.blink_off():
            return
        self.text(c, PAD, h / 2, self._text(), color, font, anchor="w")

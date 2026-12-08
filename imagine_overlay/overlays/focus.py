"""The focus target (like FFXIV's): an enemy (or anyone) you keep an eye on while you target
something else. The focus hotkey (Ctrl+T at first; Hotkeys tab) makes your current target the
focus target; again on the same target, or the × on the frame, clears it.

It's the target frame (frames.TargetFrame) for that entity: its name, HP bar, effects and cast
bar, in the target frame's style, with a header saying FOCUS. Read only, as the target frame is.
It can't target the enemy in the game for you (that would be input to the game): it only shows it.

Out of the client's reach (too far, behind a loading screen) it greys out with its last HP; it
clears itself when the enemy dies, or has been out of reach for GONE_AFTER seconds.
"""
import time

from .. import world
from .floating import COLORS, GEAR, HEAD_H, Floating
from .frames import TargetFrame

GONE_AFTER = 30.0          # seconds out of reach before the focus target is let go
DEAD_AFTER = 2.0           # seconds at 0 HP before it is let go


class FocusFrame(TargetFrame):
    title = "CLEAR-B Overlay: focus"
    position_key = "focus_position"
    anchor = (0.5, 0.0)
    default = (330, 90)
    kind = "focus"
    header = True

    def __init__(self, overlay):
        super().__init__(overlay)
        self.eid = None           # the focus target's entity number
        self.name = None
        self.demon_type = None
        self.far_since = None     # out of reach since (time.monotonic())
        self.dead_since = None

    def enabled(self):
        return bool(self.settings().get("focus_enabled", True))

    def has_content(self):
        return self.eid is not None and self.unit is not None

    # ------------------------------------------------------------ setting it

    def set_to(self, unit):
        """Make `unit` (a world.Unit, the target) the focus target; None clears it."""
        if unit is None:
            self.clear()
            return
        self.eid, self.name, self.demon_type = unit.eid, unit.name, unit.demon_type
        self.unit, self.cast, self.watch = unit, None, None
        self.far_since = self.dead_since = None

    def clear(self):
        self.eid = self.unit = self.cast = self.watch = None
        self.name = self.demon_type = self.far_since = self.dead_since = None

    def toggle(self):
        """The focus hotkey: your target becomes the focus target, or (the same one again, or no
        target) the focus target is cleared. Returns the new focus target's name, or None."""
        client = self.overlay.client
        try:
            eid = client.reads.target()
        except Exception:
            eid = None
        if eid is None or eid < 0 or eid == self.eid:
            self.clear()
        else:
            self.set_to(world.target(client))
        self.show()
        return self.name

    # ------------------------------------------------------------ reading it

    def read(self):
        if self.eid is None or not self.enabled():
            return
        now = time.monotonic()
        unit = world.entity(self.overlay.client, self.eid, self.name)
        if unit is None:                         # out of reach: the last one seen, greyed
            self.far_since = self.far_since or now
            if now - self.far_since > GONE_AFTER:
                self.clear()
            return
        self.far_since = None
        unit.demon_type = self.demon_type
        self.unit = unit
        if unit.hp is not None and unit.hp <= 0:
            self.dead_since = self.dead_since or now
            if now - self.dead_since > DEAD_AFTER:
                self.clear()
        else:
            self.dead_since = None

    def update_cast(self):
        if self.far_since is not None:
            self.cast = None
            return
        super().update_cast()

    # ------------------------------------------------------------ drawing

    def _dims(self):
        s = self.settings()
        size = s.get("focus_text", 9)
        return s.get("focus_width", 260), s.get("focus_icon", 20), self.font(size + 1, True), \
            self.font(size), self.font(max(6, size - 1), True)

    def paint(self, c, w, h):
        super().paint(c, w, h)
        if self.unit is not None and self.far_since is not None:      # out of reach: greyed
            c.create_rectangle(0, 0, w - 1, h - 1, fill=COLORS["bg"], outline="", stipple="gray50")
            _, _, _, normal, _ = self._dims()
            self.text(c, w // 2, h // 2, "out of reach", COLORS["head"], normal)

    def head_name(self):
        return "FOCUS"

    def paint_buttons(self, c, w):
        """The ⚙ in the header, and an × left of it that clears the focus target."""
        Floating.paint_buttons(self, c, w)
        if self.eid is None:
            return
        x, y = w - 2 * GEAR - 8, (HEAD_H - GEAR) // 2 + 1
        self.zones["clear"] = (x, y, x + GEAR, y + GEAR)
        c.create_rectangle(x, y, x + GEAR - 1, y + GEAR - 1, fill=COLORS["bg"], outline="")
        c.create_text(x + GEAR // 2, y + GEAR // 2, text="×", font=("Segoe UI", 11, "bold"),
                      fill=COLORS["glow"] if self.zone_hovered("clear") else COLORS["head"])

    def zone_hovered(self, name):
        return getattr(self, "hover", None) == name

    def pressed(self, name):
        if name == "clear":
            self.clear()
            self.hide()
            return
        super().pressed(name)

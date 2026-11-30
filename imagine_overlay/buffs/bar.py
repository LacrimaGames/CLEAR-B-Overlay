"""The rotation bar: short buffs as big icons near the middle of the game window.

Buffs that last only seconds (procs, stances, the steps of a rotation) are watched here instead
of in the list, the way raid overlays do it: one big icon per buff with the seconds left under
it and a thin line that drains. An icon glows and blinks in its last seconds and is greyed
while its buff is off. A buff goes here on its own once its full duration is known to be short;
the buff picker can send any buff here, or keep it in the list. Its gear sets the icon and text
sizes.
"""
from ..overlays.floating import COLORS, Floating, seconds_text  # noqa: F401  (seconds_text: used by tests)
from .presets import in_rotation

GLOW_BELOW = 3.0          # seconds: the icon's frame turns red and blinks
PAD, GAP = 6, 8


def on_bar(row, settings):
    """Whether `row` (a status.Row) belongs on the rotation bar for this character: moved there
    by hand, a rotation buff (presets.ROTATION), or one known to last only seconds."""
    if not settings["bar_enabled"]:
        return False
    place = settings["buff_place"].get(str(row.sid))
    if place:
        return place in ("bar", "both")
    if in_rotation(row.sid):
        return True
    return row.full is not None and row.full <= settings["bar_max_seconds"]


def in_list(row, settings):
    """Whether `row` shows in the buff list: not on the bar, or put on both by hand."""
    return not on_bar(row, settings) or settings["buff_place"].get(str(row.sid)) == "both"


class RotationBar(Floating):
    title = "CLEAR-B Overlay: rotation bar"
    position_key = "bar_position"
    anchor = (0.5, 1.0)        # bottom centre
    default = (0, -260)
    kind = "bar"

    def __init__(self, overlay):
        super().__init__(overlay)
        self.rows = []         # [(who, [Row])]

    def enabled(self):
        return self.settings()["bar_enabled"]

    def has_content(self):
        return any(rows for _, rows in self.rows)

    def _dims(self):
        s = self.settings()
        icon = s["bar_icon"]
        small = self.font(s["bar_text"], True)
        row_h = icon + 6 + small.metrics("linespace") + 4
        return icon, small, row_h, max(icon, small.measure("0:00")) + GAP

    def size(self):
        icon, small, row_h, cell = self._dims()
        lines = [rows for _, rows in self.rows if rows] or [[]]
        most = max(max(len(r) for r in lines), 3 if not self.has_content() else 1)
        return most * cell - GAP + 2 * PAD, len(lines) * row_h + 2 * PAD

    def paint(self, c, w, h):
        icon, small, row_h, cell = self._dims()
        y = PAD + 2
        for who, rows in self.rows:
            if not rows:
                continue
            x = PAD
            for row in rows:
                ix = x + (cell - GAP - icon) // 2
                on = row.state != "missing"
                warn = self.limits()[1]
                long_ = row.full is not None and row.full > warn       # (short ones would always be orange)
                self.icon(c, row.sid, ix, y, icon, row.left if on else None, on, small, GLOW_BELOW,
                          warn_at=warn if long_ else None)
                frac = row.fraction
                if on and frac is not None:
                    by = y + icon + 2
                    c.create_rectangle(ix, by, ix + icon, by + 3, fill=COLORS["bar_bg"], outline="")
                    glow = row.left is not None and row.left <= GLOW_BELOW
                    c.create_rectangle(ix, by, ix + icon * frac, by + 3,
                                       fill=COLORS["blink"] if glow else COLORS["ok"], outline="")
                x += cell
            if who == "partner":
                self.text(c, PAD + 4, y + 6, "P", COLORS["text"], self.font(8, True))
            y += row_h

    def show_rows(self, rows):
        self.rows = rows
        self.show()

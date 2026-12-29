"""The rotation bar: short buffs as big icons near the middle of the game window.

Buffs that last only seconds (procs, stances, the steps of a rotation) are watched here instead
of in the list, the way raid overlays do it: one big icon per buff with the seconds left under
it and a thin line that drains. An icon glows and blinks in its last seconds and is greyed
while its buff is off. A buff goes here on its own once its full duration is known to be short;
the buff picker can send any buff here, or keep it in the list. Its gear sets the icon and text
sizes.
"""
import math

from .. import cooldowns as CD, plugins as PG
from ..overlays import skill_range as SR
from ..overlays.floating import COLORS, Floating, seconds_text, warn_colors
from .presets import in_rotation

SOON = 3.0                # seconds: a skill's cooldown is nearly over (orange)
PAD, GAP = 6, 8


def sweep(x, y, size, share):
    """The polygon over the part of a `size` square icon at (x, y) still cooling down: `share`
    of a turn, clockwise from twelve o'clock (what is left of the cooldown)."""
    cx, cy, half = x + size / 2, y + size / 2, size / 2
    points = [cx, cy]
    steps = max(2, int(72 * share))
    for i in range(steps + 1):
        a = 2 * math.pi * share * i / steps
        dx, dy = math.sin(a), -math.cos(a)
        t = half / max(abs(dx), abs(dy))          # to the square's edge
        points += [cx + dx * t, cy + dy * t]
    return points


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
        self.skill_items = []  # [(skill, name, icon, seconds left, full cooldown, about)]: the skill row
        self.far = {}          # {skill: how much closer to your target you have to be for it} (reach.py)
        self.kinds = None      # {skill: how your target reacts to it} (elements.py); None: no colours now

    def enabled(self):
        return self.settings()["bar_enabled"]

    def has_content(self):
        return any(rows for _, rows in self.rows) or bool(self.skill_items)

    def cooldowns(self):
        """The tracked skills (Rotation bar tab) with their time left, as the game counts it."""
        s = self.settings()
        skills = list(s.get("cooldown_skills") or [])
        if not (skills and s.get("cooldown_enabled", True)):
            return []
        client = self.overlay.client
        try:
            left = CD.left_of(client, skills)
        except Exception:
            return []
        learned = getattr(self.app, "cooldowns", None)
        out = []
        for n in skills:
            if n not in left:
                continue
            if learned is not None:
                learned.observe(n, left[n])
            full = learned.full.get(n) if learned is not None else None
            out.append((n, CD.name_of(self.app, client, n), CD.icon_of(client, n), left[n], full,
                        CD.about_of(client, n)))
        if learned is not None:
            learned.save()
        return out

    def show(self):
        try:
            self.skill_items = self.cooldowns() if PG.kind_on(self.app, self.kind) else []
        except Exception:
            self.skill_items = []
        ranges = getattr(self.overlay, "skill_range", None) if self.skill_items else None
        skills = [n for n, *_ in self.skill_items]
        self.far = ranges.on_the_row(skills) if ranges is not None else {}
        self.kinds = ranges.colours_on_the_row(skills) if ranges is not None else None
        super().show()

    def _dims(self):
        s = self.settings()
        icon = s["bar_icon"]
        small = self.font(s["bar_text"], True)
        row_h = icon + 6 + small.metrics("linespace") + 4
        return icon, small, row_h, max(icon, small.measure("0:00")) + GAP

    def size(self):
        icon, small, row_h, cell = self._dims()
        lines = [rows for _, rows in self.rows if rows]
        if self.skill_items:
            lines.append(self.skill_items)
        lines = lines or [[]]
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
                critical, warn, short = self.limits(row.sid, row.full)
                # (a long one: never orange for a warning longer than it lasts)
                long_ = short or (row.full is not None and row.full > warn)
                self.icon(c, row.sid, ix, y, icon, row.left if on else None, on, small, critical,
                          warn_at=warn if long_ else None, short=short)
                if on and row.stacks > 1:     # the stack count, small, on the icon's lower right corner
                    self.text(c, ix + icon - 1, y + icon, str(row.stacks), COLORS["text"], small, anchor="se")
                frac = row.fraction
                if on and frac is not None:
                    by = y + icon + 2
                    c.create_rectangle(ix, by, ix + icon, by + 3, fill=COLORS["bar_bg"], outline="")
                    glow = row.left is not None and row.left <= critical
                    c.create_rectangle(ix, by, ix + icon * frac, by + 3,
                                       fill=warn_colors(short)[0] if glow else COLORS["ok"], outline="")
                x += cell
            if who == "partner":
                self.text(c, PAD + 4, y + 6, "P", COLORS["text"], self.font(8, True))
            y += row_h
        if self.skill_items:
            self._paint_skills(c, y, icon, small, cell)

    def _paint_skills(self, c, y, icon, small, cell):
        """The tracked skills: lit with a green frame while ready; while cooling down, a dark
        sweep over what is left of the cooldown and the seconds left (orange in the last ones). Too
        far from your target: covered in dark red with the distance that is missing, or in a red frame
        while it is cooling down. With Skill Colours and a target, the frame is the colour of how it reacts
        (none: grey, as a ready skill's green is that of a weakness)."""
        big, style = self.font(max(8, icon // 3), True), self.settings().get("colours_style", SR.STYLES[0])
        x = PAD
        for n, name, icon_no, left, full, about in self.skill_items:
            ix = x + (cell - GAP - icon) // 2
            c.create_image(ix, y, image=self.app.skill_icon(icon_no, icon), anchor="nw")
            cooling, far, kind = left > 0.05, self.far.get(n), (self.kinds or {}).get(n)
            color = SR.colour_of(self.app, kind) if kind else COLORS["off"]
            soon = cooling and left <= SOON
            if cooling:
                share = min(1.0, left / full) if full else 1.0
                c.create_polygon(*sweep(ix, y, icon, share), fill="#000000", stipple="gray50", outline="")
                frame = COLORS["low"] if soon else COLORS["off"]
            elif far:
                frame = SR.FRAME
            else:
                frame = COLORS["ready"]
                self.text(c, ix + icon / 2, y + icon + 5 + small.metrics("linespace") / 2, "ready",
                          COLORS["ready"], small)
            SR.draw_skill(c, ix, y, icon, self.font, None if cooling else far, kind, style, color)
            if cooling:                          # (over the colour, beside its word or sign)
                self.text(c, ix + icon / 2, y + icon * SR.number_at(self.font, icon, kind, style), seconds_text(left),
                          COLORS["low"] if soon else COLORS["text"], big)
            if far and (cooling or not kind):
                frame = SR.FRAME
            elif self.kinds is not None and (kind or not cooling):
                frame = color
            c.create_rectangle(ix - 1, y - 1, ix + icon, y + icon, outline=frame, width=1 if cooling else 2)
            self.hits.append((ix - 2, y - 2, ix + icon + 2, y + icon + 2, ("cooldown", name, about),
                              left if cooling else None))
            x += cell

    def show_rows(self, rows):
        self.rows = rows
        self.show()

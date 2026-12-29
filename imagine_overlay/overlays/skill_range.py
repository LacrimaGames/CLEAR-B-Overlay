"""Skill Range and Skill Colours: what lies on your skills. Skill Range covers those that are too far from
your target (reach.py says which), with the distance that is missing; Skill Colours shows how the target
reacts to them (elements.py). Both are drawn here, in one window on the game's own skill bar; the Rotation
Bar's skill row (buffs/bar.py) and the rows at the Target Marker (marker.py) get the same from here.

The window lies on the skill bar: it moves and hides with it, and lets every click through to it. It has no
place of its own to drag, and no ⚙: its settings are on the Overlays tab, Skill Range and Skill Colours.
"""
import logging
import math
import time
from collections import namedtuple

from .. import cooldowns as CD
from .. import elements as EL
from .. import i18n as L
from .. import plugins as PG
from .. import reach as R
from ..winutil import client_origin_and_size, overlay_style
from .floating import COLORS, KEY, Floating

log = logging.getLogger("reach")

COVER, FRAME = "#4a0c10", "#ff5a4f"          # a skill that is too far: its dark red cover, and the line around it
TOO_FAR = "too far"
FAILED_AGAIN = 60.0                          # seconds between two log lines of the same failure
HOTBAR_AGAIN = 0.5                           # ... between looks at the skill bar for the Target Marker

STYLES = ("frame", "sign", "icon")           # Skill Colours' looks (the first is the default)
COLOURS = {"weak": "#57d48b", "resist": "#ecd24a", "null": "#4aa3ff", "reflect": "#ff4a3a"}     # until others are picked
WORD_BG = "#0a0f13"                          # behind a word or a sign
AT_THE_TARGET = 8                            # skills in a row at the Target Marker, at most

Shown = namedtuple("Shown", "icon far kind")             # a skill in a row at the Target Marker


def fonts(font, size):
    """(the number's font, the words' font) for a slot `size` pixels large; `font(size, bold)` gives them."""
    return font(-max(9, round(size * 0.38)), True), font(-max(7, round(size * 0.24)), True)


def _outlined(c, x, y, text, fill, font):
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        c.create_text(x + dx, y + dy, text=text, fill=COLORS["shadow"], font=font)
    c.create_text(x, y, text=text, fill=fill, font=font)


def draw_mark(c, x, y, size, missing, font):
    """The mark on a skill at (x, y), `size` pixels large: `missing` is how much closer you have to be,
    with "too far" under it if that fits."""
    big, small = fonts(font, size)
    c.create_rectangle(x, y, x + size, y + size, fill=COVER, outline="", stipple="gray75")
    c.create_rectangle(x, y, x + size - 1, y + size - 1, outline=FRAME)
    words = small.measure(L.tr(TOO_FAR)) <= size
    for text, at, f in ((str(missing), 0.36 if words else 0.5, big),) + (((TOO_FAR, 0.76, small),) if words else ()):
        _outlined(c, x + size / 2, y + size * at, text, COLORS["text"], f)


def colour_of(app, kind):
    """The colour of how a target reacts (elements.KINDS): the one picked, or the usual one."""
    key = EL.NULL if kind == EL.ABSORB else kind         # (nulls and absorbs share one)
    return getattr(app, "settings", {}).get(f"color_{key}") or COLOURS[key]


def _word_font(font, size, word, room):
    """The largest font for `word` in a slot `size` pixels large that needs at most `room`, or None."""
    for px in range(max(7, round(size * 0.27)), 6, -1):
        f = font(-px, True)
        if f.measure(L.tr(word)) <= room:
            return f
    return None


def _line(size):
    """How thick the frame of a colour is in a slot `size` pixels large."""
    return max(2, round(size * 0.07))


def number_at(font, size, kind, style):
    """How far down a slot the middle of a number goes (a share of its height), so that the word or the sign of
    `kind` doesn't cover it."""
    if not kind:
        return 0.5
    if style == "sign":
        return 0.66
    return 0.34 if _word_font(font, size, kind, size - 2 * _line(size) - 1) else 0.5


def _sign(c, x, y, size, kind, color, font):
    """The sign of `kind` in the middle of a square `size` pixels large at (x, y)."""
    mx, my, r = x + size / 2, y + size / 2, size * 0.28
    if kind in (EL.WEAK, EL.RESIST):             # (more damage, less damage)
        up = r if kind == EL.WEAK else -r
        c.create_polygon(mx - r, my + up, mx + r, my + up, mx, my - up, fill=color, outline="")
    elif kind == EL.REFLECT:                     # (an arrow back)
        c.create_line(mx + r, my - r, mx + r, my + r * 0.6, mx - r, my + r * 0.6, fill=color, width=max(1, round(size / 9)),
                      arrow="last", arrowshape=(size * 0.25, size * 0.25, size * 0.16))
    else:
        c.create_text(mx, my, text="0" if kind == EL.NULL else "♥", fill=color, font=font(-max(8, round(size * 0.75)), True))


def draw_skill(c, x, y, size, font, missing=None, kind=None, style=STYLES[0], color=None):
    """What lies on a skill at (x, y), `size` pixels large: `missing` as in draw_mark(), and how the target
    reacts to it (`kind`) in `color` and one of STYLES. With both, the distance is above, the colour around."""
    if not kind:
        if missing:
            draw_mark(c, x, y, size, missing, font)
        return
    big = fonts(font, size)[0]
    line, middle = _line(size), y + size * number_at(font, size, kind, style)
    if missing:
        c.create_rectangle(x, y, x + size, y + size, fill=COVER, outline="", stipple="gray75")
    if style == "sign":
        if missing:
            _outlined(c, x + size / 2, middle, str(missing), COLORS["text"], big)
        side = round(size * 0.42)
        c.create_rectangle(x + size - side, y, x + size - 1, y + side - 1, fill=WORD_BG, outline=color)
        _sign(c, x + size - side, y, side, kind, color, font)
        c.create_rectangle(x + 1, y + size - line - 1, x + size - 1, y + size - 1, fill=color, outline="")
        return
    word = _word_font(font, size, kind, size - 2 * line - 1)
    if missing:
        _outlined(c, x + size / 2, middle, str(missing), COLORS["text"], big)
    if style == "icon":
        if not missing:
            c.create_rectangle(x + 1, y + 1, x + size - 1, y + size - 1, fill=color, outline="", stipple="gray50")
        c.create_rectangle(x, y, x + size - 1, y + size - 1, outline=color)
        if word:
            _outlined(c, x + size / 2, y + size * 0.8, kind, COLORS["text"], word)
        return
    if word:
        high = max(round(size * 0.3), word.metrics("ascent") + 2) + line
        c.create_rectangle(x + line, y + size - high, x + size - line, y + size - line, fill=WORD_BG, outline="")
        c.create_text(x + size / 2, y + size - (high + line) / 2, text=kind, fill=color, font=word)
    for i in range(line):                        # (inside the slot, whatever the line's width)
        c.create_rectangle(x + i, y + i, x + size - 1 - i, y + size - 1 - i, outline=color)


class SkillRange(Floating):
    title = "CLEAR-B Overlay: skill range"
    kind = "skill_range"
    header = False

    def __init__(self, overlay):
        super().__init__(overlay)
        self.reach = R.SkillReach(overlay)
        self.bar = R.SkillBar(overlay.client)
        self.colours = EL.Reactions(overlay, self.reach)
        self.far = {}                    # {slot: how much closer you, or your demon, have to be}
        self.kinds = {}                  # {slot: how the target reacts to it (elements.KINDS)}
        self.hotbar, self.hotbar_at = [], -math.inf      # the skills on the page shown (for the Target Marker)
        self.drawn = self.spot_was = None        # what the window shows, and where it is
        self.failed = {}

    def beside(self):
        """It goes where the game's skill bar is (Arrange overlays leaves it out)."""
        return True

    def wants(self, key):
        """Whether setting `key` ("range_...", "colours_...") is on, and its plugin."""
        return PG.on(self.app, key.split("_")[0]) and bool(self.settings().get(key, True))

    def enabled(self):
        return any(self.wants(key) for key in ("range_hotbar", "range_demon", "colours_hotbar", "colours_demon"))

    def has_content(self):
        return bool(self.far or self.kinds)

    def style(self):
        return self.settings().get("colours_style", STYLES[0])

    def _too_far(self, skills, now):
        return self.reach.too_far(skills, now, running=self.settings().get("range_running", True))

    def on_the_row(self, skills):
        """{skill: how much closer you have to be} for the Rotation Bar's skill row (range_bar)."""
        if not self.wants("range_bar"):
            return {}
        return self._try(lambda: self._too_far(skills, time.monotonic())) or {}

    def colours_on_the_row(self, skills):
        """{skill: how the target reacts to it} for the Rotation Bar's skill row (colours_bar); None: no
        target, or turned off."""
        now = time.monotonic()
        if not self.wants("colours_bar") or self._try(lambda: self.reach.target(now)) is None:
            return None
        return self._try(lambda: self.colours.of(skills, now))

    def at_the_target(self, now):
        """((Shown, ...), ...): the rows of skills at the Target Marker: yours, your demon's, or both
        (marker_skills_of)."""
        s = self.settings()
        ranged, coloured = PG.on(self.app, "range"), self.wants("colours_marker")
        if not (ranged or coloured) or not s.get("marker_skills", True):
            return ()
        return self._try(lambda: self._rows_at_the_target(s, ranged, coloured, now)) or ()

    def _rows_at_the_target(self, s, ranged, coloured, now):
        if self.reach.target(now) is None:
            return ()
        client, rows, which = self.overlay.client, [], s.get("marker_skills_of", "both")
        self.reach.look_at_table(now)
        own = self._own_skills(now)[:AT_THE_TARGET] if which != "demon" else ()
        if own:
            far = self._too_far(own, now) if ranged else {}
            kinds = self.colours.of(own, now) if coloured else {}
            rows.append(tuple(Shown(CD.icon_of(client, n), far.get(n), kinds.get(n)) for n in own))
        if which != "player":
            far = self.reach.demon_too_far(now) if ranged else {}
            kinds = self.colours.of_demon(now) if coloured else {}
            rows.append(tuple(Shown(skill.icon, far.get(place), kinds.get(place))
                              for place, skill in sorted(self.reach.skills_of_demon(now).items())
                              if EL.at_enemies(skill.reach)))
        return tuple(row for row in rows if row)

    def _own_skills(self, now):
        """The skills for your row at the target: those on the game's skill bar that are used on enemies."""
        if now - self.hotbar_at >= HOTBAR_AGAIN:
            bar = self.bar.window()
            if bar:
                self._look_at_hotbar(bar, now)
        return [n for n in self.hotbar if EL.at_enemies(self.reach.reach(n))]

    def _look_at_hotbar(self, bar, now):
        """{slot: skill} of the page the skill bar shows."""
        skills = self.bar.skills(bar, now)
        self.hotbar, self.hotbar_at = list(dict.fromkeys(skills.values())), now
        return skills

    def _try(self, look):
        """look(), or None if it can't be read (memory moving under us, a loading screen)."""
        try:
            return look()
        except Exception as e:
            key, now = f"{type(e).__name__}: {e}", time.monotonic()
            if now - self.failed.get(key, -FAILED_AGAIN) >= FAILED_AGAIN:
                self.failed[key] = now
                log.debug("%s: the skills' ranges can't be read: %s", self.overlay.client.label(), key)
            return None

    def look(self, now):
        """(x, y, scale) of the skill bar on the screen, with what to show in self.far and self.kinds; or None."""
        self.far, self.kinds = {}, {}
        if self.reach.target(now) is None:       # (no enemy targeted: the bar needn't be read)
            return None
        client = self.overlay.client
        bar = self.bar.window()
        if not bar:
            return None
        x, y, w, h = self.bar.rect(bar)
        if (w, h) != R.BAR_SIZE:                 # (not the bar as it is known: no marks in the wrong place)
            return None
        if self.wants("range_hotbar") or self.wants("colours_hotbar"):
            skills = self._look_at_hotbar(bar, now)
            if self.wants("range_hotbar"):
                far = self._too_far(self.hotbar, now)
                self.far = {slot: far[n] for slot, n in skills.items() if n in far}
            if self.wants("colours_hotbar"):
                kinds = self._try(lambda: self.colours.of(self.hotbar, now)) or {}
                self.kinds = {slot: kinds[n] for slot, n in skills.items() if n in kinds}
        if self.wants("range_demon"):            # (its skills are in the first slots: a place is a slot)
            self.far.update(self.reach.demon_too_far(now))
        if self.wants("colours_demon"):
            self.kinds.update(self._try(lambda: self.colours.of_demon(now)) or {})
        ox, oy, cw, _ = client_origin_and_size(client.hwnd)
        gw = client.gui.size()[0]
        scale = cw / gw if gw else 1.0
        return ox + x * scale, oy + y * scale, scale

    def show(self):
        if not PG.kind_on(self.app, self.kind) or not self.enabled():
            self.hide()
            return
        at = self._try(lambda: self.look(time.monotonic()))
        if at is None or not self.has_content():
            self.hide()
            return
        x, y, scale = at
        w, h = (round(v * scale) for v in R.BAR_SIZE)
        style = self.style()
        colors = {kind: colour_of(self.app, kind) for kind in self.kinds.values()}
        what = (w, h, tuple(sorted(self.far.items())), tuple(sorted(self.kinds.items())), style, tuple(sorted(colors.items())))
        if what != self.drawn:                   # (drawn again only as what it says changes)
            self.drawn = what
            c = self.canvas
            c.delete("all")
            c.configure(width=w, height=h, bg=KEY)
            for slot in sorted({*self.far, *self.kinds}):
                sx, sy = R.slot_spot(slot)
                kind = self.kinds.get(slot)
                draw_skill(c, round(sx * scale), round(sy * scale), round(R.SLOT * scale), self.font, self.far.get(slot),
                           kind, style, colors.get(kind))
            c.finish()
        spot = (round(x), round(y), w, h)
        if spot != self.spot_was or not self.visible:
            self.spot_was = spot
            self.put(self.top, *spot, on_top=False)
        if not self.visible:
            self.top.deiconify()
            self.visible = True
            overlay_style(self.top, click_through=True)

    def redraw(self):
        self.drawn = None
        super().redraw()

    def mouse_style(self):
        pass                                     # (always clicked through, unlocked too)

    def _drag_start(self, e):
        pass

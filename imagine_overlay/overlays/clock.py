"""The game's time, the Moon and the server's time, on the game's compass window (game_clock.py).

Three looks (clock_style): a card under the compass, a strip under it, or in its title bar. It has
no place of its own: it follows the compass, hides with it, and lets every click through to it. The
title bar's small button, at its right end, stays uncovered.
"""
import logging
import math
import time

from .. import game_clock as GC
from .. import i18n as L
from .. import plugins as PG
from ..winutil import client_origin_and_size, overlay_style
from .floating import KEY, Floating

log = logging.getLogger("clock")

# The game's own window colours: it should look like a part of the compass.
BG, EDGE, TEXT, SOFT, SERVER = "#163448", "#4a7690", "#eef6fa", "#9cc0d2", "#ffd98a"
MOON_LIT, MOON_DARK, MOON_EDGE = "#f3ecc8", "#0a1a26", "#7f9fb0"
STYLES = ("card", "strip", "title")          # (the first is the default)
TITLE = (1, 1, 139, 16)      # x, y, w, h in the compass window: its title bar, up to its button
GAP = 2                      # pixels between the compass and what is under it
FITS = 9                     # up to this text size the strip and the card are as wide as the compass


# Its short names, as the translations list them: "Full" alone is said of an inventory there.
MOON_WORDS = {"New": "New (Moon)", "Half": "Half (Moon)", "Full": "Full (Moon)"}


def moon_word(phase):
    """"New", "3/8", "Half" or "Full", in the app's language."""
    name = GC.short_phase(phase)
    listed = MOON_WORDS.get(name, name)
    said = L.tr(listed)
    return name if said == listed else said


def next_full(when):
    """The strip's "Full 19:05" or "Full now", in the app's language."""
    return f"{moon_word(GC.FULL)} {L.tr(when)}"


def word_font(font, word, size, room):
    """The bold font for the Moon's `word`: `size` (points, or pixels below 0), or as much smaller as it takes
    to fit `room` pixels (its words are longer in Spanish and Portuguese)."""
    while abs(size) > 6 and font(size, True).measure(word) > room:
        size += 1 if size < 0 else -1
    return font(size, True)


def moon(c, cx, cy, r, phase):
    """The Moon as it is in `phase`: waxing it is lit from the right, waning on the left."""
    c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=MOON_DARK, outline=MOON_EDGE)
    lit = GC.lit(phase)
    if lit < 0.01:
        return
    side, n, points = 1 if phase <= GC.FULL else -1, 20, []
    for i in range(n + 1):
        a = -math.pi / 2 + math.pi * i / n
        points += [cx + side * r * math.cos(a), cy + r * math.sin(a)]
    for i in range(n + 1):
        a = math.pi / 2 - math.pi * i / n
        points += [cx + side * r * (1 - 2 * lit) * math.cos(a), cy + r * math.sin(a)]
    c.create_polygon(points, fill=MOON_LIT, outline="")


def moon_room(line):
    """How wide the card's Moon is, with its name under it, for lines `line` pixels high."""
    return round(line * 1.6)


def needs(style, text, font):
    """How wide the strip or the card is at the least with `text` points."""
    bold, soft = font(text, True), font(text, False)
    line = bold.metrics("linespace")
    if style == "strip":
        full = max(bold.measure(next_full(when)) for when in ("00:00", "now"))
        return round(line * 0.76) + full + font(max(7, text - 2), False).measure("SERVER") + bold.measure("00:00") + 28
    names = max(soft.measure(L.tr(t)) for t in ("Game", "Server", "Full Moon in", "New Moon in"))
    values = max(bold.measure(L.tr(t)) for t in ("0:00 h", "00 min", "now"))
    return moon_room(line) + names + values + 21


def fitting(style, text, width, font):
    """The text size to use on a compass `width` pixels wide: up to FITS made smaller until it fits;
    a larger one was asked for, and makes the clock wider than the compass."""
    while 7 < text <= FITS and needs(style, text, font) > width:
        text -= 1
    return text


def size_of(style, text, width, font, scale=1.0):
    """(w, h) of the clock in `style` under or on a compass `width` pixels wide, its text `text`
    points; `font(size, bold)` gives the fonts."""
    if style == "title":
        return round(TITLE[2] * scale), round(TITLE[3] * scale)
    text = fitting(style, text, width, font)
    line = font(text, True).metrics("linespace")
    return max(width, needs(style, text, font)), line + 6 if style == "strip" else 4 * line + 10


def moon_line(name, now):
    """"Full Moon in" (6:46 h), or "Full Moon" (now)."""
    return name if now else f"{name} in"


def draw(c, style, now, w, h, text, font, x=0, y=0):
    """The clock in `style`, `w` x `h` pixels at (x, y) of canvas `c`; `now`: a GC.Now."""
    c.create_rectangle(x, y, x + w - 1, y + h - 1, fill=BG, outline=BG if style == "title" else EDGE)
    mid = y + h / 2
    if style == "title":
        px = -max(9, round(h * 0.7))             # (as high as the bar, whatever the text size)
        bold, small = font(px, True), font(-max(7, round(h * 0.5)), False)
        r = h * 0.34
        moon(c, x + 4 + r, mid, r, now.phase)
        right, word = x + w - 3, moon_word(now.phase)
        c.create_text(right, mid, text=now.server_time(), fill=SERVER, font=bold, anchor="e")
        right -= bold.measure("00:00") + 3
        c.create_text(right, mid, text="SERVER", fill=SOFT, font=small, anchor="e")
        right -= small.measure("SERVER") + 4
        c.create_line(right, y + 3, right, y + h - 3, fill=EDGE)
        c.create_text(right - 4, mid, text=now.game_time(), fill=TEXT, font=bold, anchor="e")
        room = right - 4 - bold.measure("00:00") - 2 - (x + 7 + 2 * r)
        c.create_text(x + 7 + 2 * r, mid, text=word, fill=TEXT, font=word_font(font, word, px, room), anchor="w")
        return
    text = fitting(style, text, w, font)
    bold, soft = font(text, True), font(text, False)
    line = bold.metrics("linespace")
    if style == "strip":
        small = font(max(7, text - 2), False)
        r = line * 0.38
        moon(c, x + 5 + r, mid, r, now.phase)
        c.create_text(x + 9 + 2 * r, mid, text=next_full(now.when(GC.FULL)), fill=TEXT, font=bold, anchor="w")
        right = x + w - 5
        c.create_text(right, mid, text=now.server_time(), fill=SERVER, font=bold, anchor="e")
        right -= bold.measure("00:00") + 4
        c.create_text(right, mid, text="SERVER", fill=SOFT, font=small, anchor="e")
        right -= small.measure("SERVER") + 4
        c.create_line(right, y + 4, right, y + h - 4, fill=EDGE)
        return
    left = moon_room(line)                       # the card: the Moon, and four lines beside it
    r = left / 2 - 0.5
    cx = x + 6 + left / 2
    moon(c, cx, y + 5 + 1.5 * line, r, now.phase)
    word = moon_word(now.phase)
    c.create_text(cx, y + h - 5 - line / 2, text=word, fill=TEXT, font=word_font(font, word, text, left + 6))
    for i, (name, value, color) in enumerate((("Game", now.game_time(), TEXT), ("Server", now.server_time(), SERVER),
                                              (moon_line("Full Moon", now.phase == GC.FULL), now.until(GC.FULL), TEXT),
                                              (moon_line("New Moon", now.phase == GC.NEW), now.until(GC.NEW), TEXT))):
        ly = y + 5 + line * (i + 0.5)
        c.create_text(x + left + 11, ly, text=name, fill=SOFT, font=soft, anchor="w")
        c.create_text(x + w - 5, ly, text=value, fill=color, font=bold, anchor="e")


class ClockOverlay(Floating):
    title = "CLEAR-B Overlay: clock"
    kind = "clock"
    header = False

    def __init__(self, overlay):
        super().__init__(overlay)
        self.compass = GC.Compass(overlay.client)
        self.now, self.read_at = None, 0.0
        self.drawn = None                # what the window shows, as last drawn
        self.spot_was = None             # ... and where it is

    def beside(self):
        """It goes where the game's compass is (Arrange overlays leaves it out)."""
        return True

    def enabled(self):
        return bool(self.settings().get("clock_enabled", True))

    def has_content(self):
        return self.now is not None

    def look(self):
        """The game's time, every READ_EVERY seconds."""
        if time.monotonic() - self.read_at < GC.READ_EVERY:
            return
        self.read_at = time.monotonic()
        try:
            self.now = GC.read(self.overlay.client.mem)
        except Exception as e:
            log.debug("%s: the game's clock can't be read: %s", self.overlay.client.label(), e)
            self.now = None

    def anchor_rect(self):
        """(x, y, w, h, scale) of the shown compass on the screen, or None."""
        client = self.overlay.client
        win = self.compass.window()
        if not win:
            return None
        x, y, w, h = self.compass.rect(win)
        ox, oy, cw, ch = client_origin_and_size(client.hwnd)
        gw = client.gui.size()[0]
        scale = cw / gw if gw else 1.0
        if w <= 0 or not (-w < x < gw):          # (parked off the screen while the game hides it)
            return None
        return ox + x * scale, oy + y * scale, w * scale, h * scale, scale, oy + ch

    def show(self):
        if not PG.kind_on(self.app, self.kind) or not self.enabled():
            self.hide()
            return
        self.look()
        try:
            at = self.anchor_rect() if self.now is not None else None
        except Exception as e:
            log.debug("%s: the compass can't be read: %s", self.overlay.client.label(), e)
            at = None
        if at is None:
            self.hide()
            return
        x, y, w, h, scale, bottom = at
        s = self.settings()
        style, text = s.get("clock_style", STYLES[0]), s.get("clock_text", 9)
        cw, ch = size_of(style, text, round(w), self.font, scale)
        if style == "title":
            left, top = x + TITLE[0] * scale, y + TITLE[1] * scale
        else:                                    # (its right edge on the compass's; above it without room below)
            left, top = x + w - cw, y + h + GAP
            if top + ch > bottom:
                top = y - GAP - ch
        now = self.now
        what = (style, text, cw, ch, now.phase, now.game_time() if style != "strip" else "", now.server_time(),
                now.when(GC.FULL) if style == "strip" else "",
                (now.until(GC.FULL), now.until(GC.NEW)) if style == "card" else ())
        if what != self.drawn:                   # (drawn again only as what it says changes)
            self.drawn = what
            c = self.canvas
            c.delete("all")
            c.configure(width=cw, height=ch, bg=KEY)
            draw(c, style, now, cw, ch, text, self.font)
            c.finish()
        spot = (round(left), round(top), cw, ch)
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

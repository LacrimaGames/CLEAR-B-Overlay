"""A list overlay of lines that open and close (the quest tracker and the Dungeon Guide share it):
a header with buttons on the right (⚙ its quick settings, – folds it to the header), tabs if the
kind has them, then rows, each a line you click to open or close what is under it. Its width and
text size are the character's settings (width_key, text_key), set in the ⚙.

Like the other overlays it lets the mouse through to the game, except on its rows, tabs, pictures
and buttons (they're buttons.py zones), and is dragged while the overlays are unlocked.

It can pulse while folded (pulse(): the guide does on a new dungeon): its header fades to gold
and back, about once a second, until it is unfolded or PULSE_FOR seconds have passed.

When it would reach past the bottom of the game window it stops there and scrolls: the mouse
wheel over it, or the bar on its right (dragged, or clicked above or below its thumb). While it
scrolls, the whole of it takes the mouse (the wheel has to reach it), not only its buttons.

Kinds fill in build(): a list of items, laid out top to bottom:

  ("row", key, text, right, opened, tag[, image])   a line to click: ▸/▾, a picture (a demon's)
                                           if given, its text, a faint note on the right, a tag
                                           ("here"); its key goes to toggled()
  ("text", text, color, indent, style)     wrapped text; style "", "bold" or "small". The text
                                           may be [(words, colour)]: words in their own colours
  ("pic", image, text, color, indent, style)   a small picture (a face) with text beside it
  ("step", n, text, indent)                a numbered step: n in a circle, the text beside it
  ("kv", label, text, color, indent)       a faint label ("Where") and its text in a column
  ("icons", [(image, label, tip)], indent) pictures in a grid, a label under each ("15%"); the
                                           cursor on one shows its tip (the item's name)
  ("bar", have, need, indent)              a progress bar (kills: 7 of 10)
  ("image", Tk image, marks, scale[, key]) a picture (a map), numbered marks on it; with a key,
                                           a click on it goes to clicked(key)
  ("link", key, text)                      faint text to click (pressed(key))
  ("stepline", key, badge, text, tag, state)   a step to click: `badge` in a circle, its title, a tag on the
                                           right; state "done", "now", "lit" (looked at) or None
  ("card", key, text, note, lit)           a framed text to click, a note under it on the right
  ("tokens", label, [(image, runs)], indent, state)   a label, and beside it pictures with their words
  ("gap", pixels)
"""
import math
import re
import time
import tkinter as tk

from .. import i18n as L, theme as T
from ..winutil import client_origin_and_size
from .floating import COLORS, HEAD_H, Floating

PAD = 6
INDENT = 16
BUTTON = 18
TAG = "#5fb0e0"
BAR = "#5fb0e0"
MARK = "#c9a24a"
STEP_BG, STEP_FG = "#2b2a55", "#c9c4ff"      # a step's number in its circle
HOVER_BG = "#16212c"
NOW = "#f0a840"              # the step you are at
LIT_BG, LIT = "#17405a", "#3f8fb0"           # the row, card or line that is chosen or going on: its ground, its edge
OUT_OF_SIGHT = 600        # pixels above the window something still counts as in it, when scrolled (a long picture)
KV_LABELS = "Warning"                      # the label column is as wide as this
SCROLL_W = 8              # the scroll bar's width
WHEEL_STEP = 40           # pixels a turn of the mouse wheel scrolls
MOST_ROOM = 120           # it's never cut shorter than this
PULSE = "#f0c050"        # the colour a pulsing header fades to
PULSE_EVERY = 1.1         # seconds of one pulse
PULSE_FOR = 30.0          # seconds it pulses at most


mix = T.mix


def wrap(text, measure, width):
    """`text` in lines at most `width` wide (`measure(text)`: its width), broken between words
    (a word wider than a line: broken where it has to be)."""
    lines = []
    for paragraph in str(text).split("\n"):
        line = ""
        for word in paragraph.split():
            trial = f"{line} {word}" if line else word
            if measure(trial) <= width:
                line = trial
                continue
            if line:
                lines.append(line)
            while measure(word) > width and len(word) > 1:
                cut = len(word) - 1
                while cut > 1 and measure(word[:cut]) > width:
                    cut -= 1
                lines.append(word[:cut])
                word = word[cut:]
            line = word
        lines.append(line)
    return lines


def wrap_runs(segments, measure, width):
    """Words in their own colours ([(text, colour)]) in lines at most `width` wide: each line a
    list of runs [(x, text, colour)], a run being words of one colour side by side."""
    tokens = [(t, color) for text, color in segments for t in re.findall(r"\s+|\S+", str(text))]
    lines, line, x = [], [], 0
    for t, color in tokens:
        if t.isspace():
            if line:
                line.append((x, t, color))
                x += measure(t)
            continue
        w = measure(t)
        if line and x + w > width:
            while line and line[-1][1].isspace():
                x = line.pop()[0]
            lines.append(line)
            line, x = [], 0
        line.append((x, t, color))
        x += w
    while line and line[-1][1].isspace():
        line.pop()
    if line or not lines:
        lines.append(line)
    out = []
    for words in lines:                     # (side by side words of one colour: one run)
        runs = []
        for x, t, color in words:
            if runs and runs[-1][2] == color:
                runs[-1] = (runs[-1][0], runs[-1][1] + t, color)
            else:
                runs.append((x, t, color))
        out.append(runs)
    return out


class Panel(Floating):
    width_key = text_key = None       # its width and text size in the character's settings (the ⚙)
    default_width, default_text = 300, 9
    folded_width = 240

    def __init__(self, overlay):
        super().__init__(overlay)
        self.folded = False
        self.tab = None           # the tab shown (tabs()), None: the first
        self.drawn = []           # [(kind, ...)] laid out by size(), drawn by paint()
        self.row_zones = {}       # {zone name: (x0, y0, x1, y1)} of rows, tabs, links and pictures, in the body
        self.tips = {}            # {zone name: (title, text)}: what the cursor on a picture shows
        self.scroll = 0           # pixels scrolled down
        self.scroll_max = 0       # how far it can scroll (0: it all fits)
        self.full_h = 0           # the body's whole height
        self.scroll_drag = None   # (pointer y, scroll) when the bar's thumb was taken
        self.pulse_until = 0.0    # time.monotonic() it pulses until (pulse())
        canvas = getattr(self, "canvas", None)
        if canvas is not None:
            canvas.bind("<MouseWheel>", lambda e: self.wheel(e.delta))

    @property
    def width(self):
        return self._setting(self.width_key, self.default_width, 160, 1000)

    def text_size(self):
        return self._setting(self.text_key, self.default_text, 7, 20)

    def _setting(self, key, default, lo, hi):
        try:
            value = int(self.settings().get(key, default)) if key else default
        except (TypeError, ValueError, AttributeError):
            value = default
        return max(lo, min(hi, value))

    def pulse(self, now=None):
        """Pulse its folded header for PULSE_FOR seconds (or until it is unfolded)."""
        self.pulse_until = (time.monotonic() if now is None else now) + PULSE_FOR

    def pulse_share(self, now=None):
        """How far its header is faded to PULSE now (0 to 1), 0 when it isn't pulsing."""
        now = time.monotonic() if now is None else now
        if not (self.folded and self.has_content() and now < self.pulse_until):
            return 0.0
        since = now - (self.pulse_until - PULSE_FOR)      # (from its start: it begins dark)
        return (1 - math.cos(2 * math.pi * since / PULSE_EVERY)) / 2

    # ------------------------------------------------------------ for the kinds

    def build(self):
        return []

    def tabs(self):
        """[(key, label)] of its tabs (none: no tab strip)."""
        return []

    def shown_tab(self):
        keys = [k for k, _ in self.tabs()]
        return self.tab if self.tab in keys else (keys[0] if keys else None)

    def head_text(self):
        return self.title.split(": ")[-1].upper()

    def head_buttons(self):
        """[(name, symbol)] from the right (the ⚙ is drawn right of them all, paint_buttons). A symbol is a
        character, or a function that draws one: symbol(canvas, x, y, colour), in BUTTON pixels from (x, y)."""
        return [("unfold", "+") if self.folded else ("fold", "–")]

    def toggled(self, key):
        pass

    def clicked(self, name):
        """A header button or a link that isn't fold, unfold, a row or a tab."""
        pass

    # ------------------------------------------------------------ layout

    def icon_size(self):
        return max(20, self.text_size() * 3 + 1)

    def size(self):
        if not self.has_content():
            self.scroll_max = 0
            return 200, 30
        if self.folded:
            self.drawn, self.row_zones, self.tips, self.scroll_max = [], {}, {}, 0
            return self.folded_width, 0
        drawn, zones, tips = [], {}, {}
        y = self.lay_tabs(drawn, zones, PAD // 2)
        y = self.lay(self.build(), self.width, y, drawn, zones, tips) + PAD // 2
        self.drawn, self.row_zones, h = self.cut(drawn, zones, self.width, y, self.room())
        self.tips = tips
        return self.width, h

    def lay_tabs(self, drawn, zones, y):
        """The tab strip, from `y` down (nothing without tabs): where what comes under it begins."""
        tabs = self.tabs()
        if not tabs:
            return y
        small = self.font(self.text_size() - 1)
        shown, x, th = self.shown_tab(), PAD, small.metrics("linespace") + 6
        for key, label in tabs:
            tw = small.measure(L.tr(label)) + 18
            drawn.append(("tab", key, x, y + 2, tw, th, label, key == shown, small))
            zones["tab:" + key] = (x, y + 2, x + tw, y + 2 + th)
            x += tw + 2
        drawn.append(("rule", y + 2 + th))
        return y + th + 6

    def lay(self, items, w, y, drawn, zones, tips):
        """Lay `items` (build()'s kinds) out in a column `w` wide, from `y` down: into `drawn` (what paint_items
        draws), `zones` and `tips`. Returns where they end."""
        t = self.text_size()
        fonts = {"": self.font(t), "bold": self.font(t, True), "small": self.font(t - 1)}
        row_font, small, tiny = self.font(t, True), fonts["small"], self.font(max(6, t - 2))

        def lines(text, color, x, style, right=0):
            nonlocal y
            font = fonts.get(style, fonts[""])
            if isinstance(text, (list, tuple)):
                for runs in wrap_runs(text, font.measure, w - x - PAD - right):
                    drawn.append(("runs", x, y, runs, font))
                    y += font.metrics("linespace")
            else:
                for ln in wrap(L.tr(text), font.measure, w - x - PAD - right):
                    drawn.append(("text", x, y, ln, color, font))
                    y += font.metrics("linespace")

        for item in items:
            kind = item[0]
            if kind == "row":
                _, key, text, right, opened, tag, *image = item
                image = image[0] if image else None
                h = max(row_font.metrics("linespace") + 4, image.height() + 4 if image is not None else 0)
                drawn.append(("row", key, y, h, text, right, opened, tag, image))
                zones["row:" + str(key)] = (2, y, w - 2, y + h)
                y += h
            elif kind == "text":
                _, text, color, indent, style = item
                lines(text, color, PAD + indent, style)
            elif kind == "pic":
                _, image, text, color, indent, style = item
                x = PAD + indent
                top = y
                if image is not None:
                    drawn.append(("image", x, y, image))
                    x += image.width() + 4
                lines(text, color, x, style)
                if image is not None:
                    y = max(y, top + image.height() + 1)
            elif kind == "step":
                _, n, text, indent = item
                x = PAD + indent
                d = fonts[""].metrics("linespace")
                drawn.append(("step", x, y, d, str(n), tiny))
                lines(text, COLORS["text"], x + d + 5, "")
            elif kind == "kv":
                _, label, text, color, indent = item
                x = PAD + indent
                top = y
                drawn.append(("text", x, y, label, COLORS["faint"], small))
                lines(text, color, x + max(small.measure(L.tr(t_)) for t_ in (KV_LABELS, label)) + 8, "small")
                y = max(y, top + small.metrics("linespace"))
            elif kind == "icons":
                _, icons, indent = item
                size = self.icon_size()
                cell_w, cell_h = size + 8, size + tiny.metrics("linespace") + 4
                x0 = PAD + indent
                per_row = max(1, (w - x0 - PAD) // cell_w)
                for n, (image, label, tip) in enumerate(icons):
                    cx, cy = x0 + (n % per_row) * cell_w, y + (n // per_row) * cell_h
                    drawn.append(("icon", cx, cy, size, image, label, tiny))
                    if tip:
                        key = f"icon:{len(tips)}"
                        zones[key] = (cx, cy, cx + size + 2, cy + size + 2)
                        tips[key] = tip
                y += cell_h * ((len(icons) + per_row - 1) // per_row) if icons else 0
            elif kind == "bar":
                _, have, need, indent = item
                drawn.append(("bar", PAD + indent, y + 1, w - 2 * PAD - indent, have, need))
                y += 7
            elif kind == "image":
                _, image, marks, scale, *key = item
                drawn.append(("image", PAD + INDENT, y, image))
                if key and key[0]:
                    zones[key[0]] = (PAD + INDENT, y, PAD + INDENT + image.width(), y + image.height())
                for n, (mx, my) in enumerate(marks or (), 1):
                    drawn.append(("mark", PAD + INDENT + mx // scale, y + my // scale, str(n)))
                y += image.height() + 4
            elif kind == "link":
                _, key, text = item
                drawn.append(("link", key, PAD, y, text, small))
                zones[key] = (PAD, y, PAD + small.measure(text), y + small.metrics("linespace"))
                y += small.metrics("linespace") + 2
            elif kind == "stepline":
                _, key, badge, text, tag, state = item
                d = fonts[""].metrics("linespace") + 1
                x, tag_w, top = PAD + 2, small.measure(L.tr(tag)) + 10 if tag else 0, y
                font = fonts["bold"] if state in ("now", "lit") else fonts[""]
                said = wrap(text, font.measure, w - x - d - 7 - PAD - tag_w)
                line = font.metrics("linespace")
                h = max(d + 3, len(said) * line + 6)
                drawn.append(("stepline", key, top, h, d, badge, said, tag, state, font, small, tiny, w))
                zones[key] = (2, top, w - 2, top + h)
                y += h
            elif kind == "card":
                _, key, text, note, lit = item
                font = fonts["bold"] if lit else fonts[""]
                said = wrap(text, font.measure, w - 2 * PAD - 16)
                h = len(said) * font.metrics("linespace") + small.metrics("linespace") + 10
                drawn.append(("card", key, y, h, said, note, lit, font, small, w))
                zones[key] = (PAD, y, w - PAD, y + h)
                y += h + 4
            elif kind == "tokens":
                _, label, tokens, indent, state = item
                y = self._lay_tokens(label, tokens, PAD + indent, state, w, y, drawn, small)
            elif kind == "gap":
                y += item[1]
        return y

    @staticmethod
    def _lay_tokens(label, tokens, x0, state, w, y, drawn, font):
        """One row of a step ("Wave 2": 4 Nyarlathotep, 16 Will O'Wisp): its label, and beside it each picture
        with its words, as many to a line as fit. `state`: "done", "now" (framed) or None."""
        line = font.metrics("linespace")
        high = max([line + 2] + [image.height() + 2 for image, _ in tokens if image is not None])
        column = max(font.measure("Pack mix 1"), font.measure("✓ " + L.tr("Wave 1"))) + 8
        left, right = x0 + min(column, (w - x0) // 3), w - PAD
        top, spot, low = y, len(drawn), y
        for ln in wrap(("✓ " if state == "done" else "") + L.tr(label), font.measure, left - x0 - 6):
            drawn.append(("text", x0, low + (high - line) // 2, ln,
                          COLORS[{"done": "ready", "now": "low"}.get(state, "head")], font))
            low += line
        x = left
        for image, words in tokens:
            pic = image.width() + 4 if image is not None else 0
            if x > left and x + pic + sum(font.measure(text) for text, _ in words) > right:
                x, y = left, y + high
            if image is not None:
                drawn.append(("image", x, y + (high - image.height()) // 2, image))
            said = wrap_runs(words, font.measure, right - x - pic)
            for n, runs in enumerate(said):
                y += line if n else 0
                drawn.append(("runs", x + pic, y + (high - line) // 2, runs, font))
            end = said[-1][-1] if said[-1] else (0, "", "")
            x = right if len(said) > 1 else x + pic + end[0] + font.measure(end[1]) + 12
        y = max(y + high, low + high - line)
        if state == "now":
            drawn.insert(spot, ("frame", x0 - 4, top, right, y))
        return y + 1

    def cut(self, drawn, zones, w, full, room):
        """A column `w` wide and `full` high in a room `room` high (None: no limit): scrolled if it has to be.
        Returns (what to draw, the zones, its height)."""
        self.full_h = full
        self.scroll_max = max(0, full - room) if room else 0
        self.scroll = max(0, min(self.scroll, self.scroll_max))
        if not self.scroll_max:
            return drawn, zones, full
        h = room                               # cut at the game's bottom: moved up by what's scrolled
        zones = {k: (x0, y0 - self.scroll, x1, y1 - self.scroll) for k, (x0, y0, x1, y1) in zones.items()
                 if y1 - self.scroll > 0 and y0 - self.scroll < h}
        zones = {k: (min(x0, w - SCROLL_W - 2), max(0, y0), min(x1, w - SCROLL_W - 2), min(h, y1))
                 for k, (x0, y0, x1, y1) in zones.items()}
        zones["scrollbar"] = (w - SCROLL_W - 2, 0, w, h)
        zones["body"] = (0, 0, w, h)           # (last: the wheel works anywhere over it)
        return [("shift", -self.scroll)] + drawn, zones, h

    def room(self):
        """The body's height at most: down to the bottom of the game window (None: no limit known)."""
        try:
            ox, oy, cw, ch = client_origin_and_size(self.overlay.client.hwnd)
            top = self.dragged_to[1] if getattr(self, "drag", None) else self._xy(self.width, 100)[1]
        except Exception:
            return None
        return max(MOST_ROOM, oy + ch - top - HEAD_H - 4)

    def scroll_thumb(self, h):
        """The scroll bar's thumb: (top, bottom) in a body `h` high."""
        size = max(20, h * h // max(1, self.full_h))
        top = (h - size) * self.scroll // max(1, self.scroll_max)
        return top, top + size

    def wheel(self, delta):
        if not self.scroll_max:
            return
        self.scroll = max(0, min(self.scroll_max, self.scroll - (delta // 120 or (1 if delta > 0 else -1)) * WHEEL_STEP))
        self.redraw()

    def press(self, e):
        if self.zone_here(e.x, e.y) == "scrollbar":
            self.drag = None
            _, y0, _, y1 = self.row_zones["scrollbar"]
            h = y1 - y0
            top, bottom = self.scroll_thumb(h)
            y = e.y - HEAD_H - y0
            if top <= y < bottom:
                self.scroll_drag = (e.y, self.scroll)
            else:                               # above or below the thumb: a page up or down
                self.scroll = max(0, min(self.scroll_max, self.scroll + (h - 20) * (1 if y >= bottom else -1)))
                self.redraw()
            return True
        return super().press(e)

    def _drag_move(self, e):
        if self.scroll_drag is not None:
            y0, scroll0 = self.scroll_drag
            _, y1, _, y2 = self.row_zones.get("scrollbar", (0, 0, 0, 1))
            h = y2 - y1
            top, bottom = self.scroll_thumb(h)
            per_pixel = self.scroll_max / max(1, h - (bottom - top))
            self.scroll = max(0, min(self.scroll_max, round(scroll0 + (e.y - y0) * per_pixel)))
            self.redraw()
            return
        super()._drag_move(e)

    def _drag_end(self, e):
        if self.scroll_drag is not None:
            self.scroll_drag = None
            return
        super()._drag_end(e)

    def paint(self, c, w, h):
        if not self.has_content() or self.folded:
            return
        if not self.overlay.unlocked:          # (unlocked: the dashed frame for dragging is its edge)
            c.create_rectangle(0, 0, w - 1, h - 1, fill=COLORS["bg"], outline=COLORS["border"])
        self.paint_items(c, self.drawn, w, h)
        self.paint_scrollbar(c, w, h)

    def paint_items(self, c, drawn, w, h):
        """Draw what lay() and cut() made, into the column `w` x `h` at (0, 0) of `c`."""
        t = self.text_size()
        row_font, tag_font, small = self.font(t, True), self.font(t - 2, True), self.font(t - 1)
        right_edge = w - (SCROLL_W + 2 if self.scroll_max else 0)
        dy = 0
        for item in drawn:
            kind = item[0]
            if kind == "shift":
                dy = item[1]
                continue
            if dy:
                item = moved(item, dy)
                if not -OUT_OF_SIGHT < item[Y_AT.get(kind, 0)] < h:
                    continue
            if kind == "row":
                _, key, y, rh, text, right, opened, tag, image = item
                if y + rh < 0 or y > h:
                    continue
                if self.hover == "row:" + str(key):
                    c.create_rectangle(2, y, right_edge - 3, y + rh, fill=HOVER_BG, outline="")
                mid = y + rh / 2
                c.create_text(PAD + 4, mid, text="▾" if opened else "▸", fill=COLORS["faint"],
                              font=small, anchor="center")
                x = PAD + INDENT
                if image is not None:
                    c.create_image(x, mid, image=image, anchor="w")
                    x += image.width() + 5
                room = right_edge - x - 6
                right_w = small.measure(right) + 6 if right else 0
                tag_w = tag_font.measure(tag) + 12 if tag else 0
                if right:
                    c.create_text(right_edge - PAD, mid, text=right, fill=COLORS["faint"], font=small, anchor="e")
                name = self.fit(text, row_font, room - right_w - tag_w)
                c.create_text(x, mid, text=name, fill=COLORS["text"], font=row_font, anchor="w")
                if tag:
                    x = x + row_font.measure(name) + 6
                    half = tag_font.metrics("linespace") // 2 + 1
                    c.create_rectangle(x, mid - half, x + tag_w - 6, mid + half, outline=TAG, fill="")
                    c.create_text(x + (tag_w - 6) / 2, mid, text=tag, fill=TAG, font=tag_font)
            elif kind == "tab":
                _, key, x, y, tw, th, label, on, font = item
                lit = on or self.hover == "tab:" + key
                c.create_rectangle(x, y, x + tw, y + th, fill=HOVER_BG if on else COLORS["bg"],
                                   outline=COLORS["border"] if on else "")
                c.create_text(x + tw / 2, y + th / 2, text=label, font=font,
                              fill=COLORS["text"] if lit else COLORS["faint"])
            elif kind == "rule":
                c.create_line(PAD, item[1], w - PAD, item[1], fill=COLORS["border"])
            elif kind == "text":
                _, x, y, text, color, font = item
                c.create_text(x, y, text=text, fill=color, font=font, anchor="nw")
            elif kind == "runs":
                _, x, y, runs, font = item
                for dx, text, color in runs:
                    c.create_text(x + dx, y, text=text, fill=color, font=font, anchor="nw")
            elif kind == "step":
                _, x, y, d, n, font = item
                c.create_oval(x, y + 1, x + d - 2, y + d - 1, fill=STEP_BG, outline="")
                c.create_text(x + (d - 2) / 2, y + d / 2, text=n, fill=STEP_FG, font=font)
            elif kind == "icon":
                _, x, y, size, image, label, font = item
                c.create_rectangle(x, y, x + size + 1, y + size + 1, fill=HOVER_BG, outline=COLORS["border"])
                if image is not None:
                    c.create_image(x + 1 + size // 2, y + 1 + size // 2, image=image, anchor="center")
                if label:
                    c.create_text(x + size / 2 + 1, y + size + 3, text=label, fill=COLORS["text"], font=font,
                                  anchor="n")
            elif kind == "bar":
                _, x, y, bw, have, need = item
                c.create_rectangle(x, y, x + bw, y + 4, fill=COLORS["bar_bg"], outline="")
                if need:
                    c.create_rectangle(x, y, x + bw * min(1, (have or 0) / need), y + 4, fill=BAR, outline="")
            elif kind == "image":
                _, x, y, image = item
                c.create_image(x, y, image=image, anchor="nw")
            elif kind == "mark":
                _, x, y, n = item
                c.create_oval(x - 8, y - 8, x + 8, y + 8, fill=MARK, outline="#000000")
                c.create_text(x, y, text=n, fill="#000000", font=self.font(8, True))
            elif kind == "stepline":
                self._paint_step(c, item)
            elif kind == "card":
                _, key, y, ch, said, note, lit, font, small_, cw = item
                c.create_rectangle(PAD, y, cw - PAD, y + ch, fill=LIT_BG if lit else HOVER_BG if self.hover == key else
                                   COLORS["bg"], outline=LIT if lit else COLORS["border"])
                for n, ln in enumerate(said):
                    c.create_text(PAD + 8, y + 4 + n * font.metrics("linespace"), text=ln, fill=COLORS["text"], font=font,
                                  anchor="nw")
                c.create_text(cw - PAD - 8, y + ch - 3, text=note, fill=COLORS["head"], font=small_, anchor="se")
            elif kind == "frame":
                _, x, y, x1, y1 = item
                c.create_rectangle(x, y, x1, y1 + dy, fill=HOVER_BG, outline=LIT)
            elif kind == "link":
                _, key, x, y, text, font = item
                c.create_text(x, y, text=text, fill=COLORS["text"] if self.hover == key else COLORS["faint"],
                              font=font, anchor="nw")

    def paint_scrollbar(self, c, w, h):
        if self.scroll_max:
            top, bottom = self.scroll_thumb(h)
            x = w - SCROLL_W - 1
            c.create_rectangle(x, 1, x + SCROLL_W - 1, h - 1, fill=COLORS["bar_bg"], outline="")
            c.create_rectangle(x, top + 1, x + SCROLL_W - 1, bottom - 1, outline="",
                               fill=COLORS["text"] if self.hover == "scrollbar" or self.scroll_drag else COLORS["faint"])

    def _paint_step(self, c, item):
        """A step's line: its number in a circle (✓ done, + optional), its title, and a note on the right."""
        _, key, y, h, d, badge, said, tag, state, font, small, tiny, w = item
        if state in ("now", "lit"):
            c.create_rectangle(2, y, w - 2, y + h, fill=LIT_BG, outline="")
        elif self.hover == key:
            c.create_rectangle(2, y, w - 2, y + h, fill=HOVER_BG, outline="")
        x, line = PAD + 2, font.metrics("linespace")
        top = y + 3 + (line - d) / 2
        fill, ink = {"done": (COLORS["ready"], "#06281a"), "now": (NOW, "#2a1800")}.get(state, (STEP_BG, STEP_FG))
        c.create_oval(x, top, x + d, top + d, fill=fill, outline="")
        c.create_text(x + d / 2, top + d / 2, text="✓" if state == "done" else badge, fill=ink, font=tiny)
        color = COLORS["text"] if state in ("now", "lit") or self.hover == key else \
            COLORS["faint"] if state == "done" else COLORS["head"]
        for n, ln in enumerate(said):
            c.create_text(x + d + 7, y + 3 + n * line, text=ln, fill=color, font=font, anchor="nw")
        if tag:
            c.create_text(w - PAD, y + 3 + line / 2, text=tag, fill=COLORS["faint"], font=small, anchor="e")

    def note(self):
        """The cursor on a picture: its tip (the item's name and chance), by the cursor."""
        tip = self.tips.get(self.hover) if self.hover else None
        return (tip[0], tip[1], "") if tip else None

    # ------------------------------------------------------------ header and clicks

    def shown_buttons(self):
        """The header's buttons from the right: the ⚙ always (unlocked, with nothing to show yet,
        it is still there), the others once there is something to show."""
        return [("gear", "⚙")] + (self.head_buttons() if self.has_content() else [])

    def paint_head(self, c, w, unlocked, left=6):
        room = w - len(self.shown_buttons()) * (BUTTON + 2) - 10 - left
        name = self.head_text() + ("  ·  drag" if unlocked else "")
        share = 0.0 if unlocked else self.pulse_share()
        if share:                     # pulsing: the header fades to gold and back
            c.create_rectangle(0, 0, w - 1, HEAD_H, fill=mix(COLORS["bg"], PULSE, share * 0.18),
                               outline=mix(COLORS["border"], PULSE, share), width=2)
        c.create_text(left, HEAD_H // 2 + 1, text=self.fit_head(name, room), anchor="w",
                      fill=mix(COLORS["head"], PULSE, share) if share else COLORS["head"], font=self.head_font())

    def fit_head(self, name, room):
        """The header's text `name`, cut to `room` pixels."""
        return self.fit(name, self.head_font(), room)

    def paint_buttons(self, c, w):
        x = w - 3
        for name, symbol in self.shown_buttons():
            x -= BUTTON
            y = (HEAD_H - BUTTON) // 2 + 1
            self.zones[name] = (x, y, x + BUTTON, y + BUTTON)
            c.create_rectangle(x, y, x + BUTTON - 1, y + BUTTON - 1, fill=COLORS["bg"], outline="")
            color = COLORS["text"] if self.hover == name else COLORS["head"]
            if name == "gear":
                c.create_text(x + BUTTON // 2, y + BUTTON // 2, text=symbol, font=("Segoe UI Symbol", 11),
                              fill=T.ACCENT_HI if self.button_colors("gear", self.kind) else COLORS["head"])
            elif callable(symbol):
                symbol(c, x, y, color)
            else:
                c.create_text(x + BUTTON // 2, y + BUTTON // 2, text=symbol, font=("Segoe UI", 11, "bold"), fill=color)
            x -= 2
        if not self.folded:
            for name, (x0, y0, x1, y1) in self.row_zones.items():
                self.zones[name] = (x0, y0 + HEAD_H, x1, y1 + HEAD_H)

    def pressed(self, name):
        if name == "gear":
            self.overlay.toggle_panel(self.kind, self.spot("gear"))
            return
        if not self.has_content() or name.startswith("icon:") or name in ("body", "scrollbar"):
            return
        if name == "fold":
            self.folded = True
        elif name == "unfold":
            self.folded, self.pulse_until = False, 0.0
        elif name.startswith("tab:"):
            self.tab, self.scroll = name[4:], 0
        elif name.startswith("row:"):
            self.toggled(name[4:])
        else:
            self.clicked(name)
            return
        self.redraw()

    def button_colors(self, name, panel_kind):
        return self.hover == name or (name == "gear" and self.overlay.panel_is(panel_kind))


# Where each kind of drawn item keeps its y (to move it up by what's scrolled).
Y_AT = {"row": 2, "tab": 3, "rule": 1, "text": 2, "runs": 2, "step": 2, "icon": 2, "bar": 2, "image": 2,
        "mark": 2, "link": 3, "stepline": 2, "card": 2, "frame": 2}


def moved(item, dy):
    at = Y_AT.get(item[0])
    return item if at is None else item[:at] + (item[at] + dy,) + item[at + 1:]


def picture(root, png_text, scale):
    """A PNG (base64 text) as a Tk image thinned by `scale`, or None."""
    try:
        image = tk.PhotoImage(master=root, data=png_text, format="png")
        if scale > 1:
            small = tk.PhotoImage(master=root)
            small.tk.call(small, "copy", image, "-subsample", scale, scale)
            image = small
        return image
    except tk.TclError:
        return None

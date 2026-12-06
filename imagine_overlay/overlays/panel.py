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
  ("gap", pixels)
"""
import math
import re
import time
import tkinter as tk

from .. import theme as T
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
KV_LABELS = "Breaks if"                      # the label column is as wide as this
SCROLL_W = 8              # the scroll bar's width
WHEEL_STEP = 40           # pixels a turn of the mouse wheel scrolls
MOST_ROOM = 120           # it's never cut shorter than this
PULSE = "#f0c050"        # the colour a pulsing header fades to
PULSE_EVERY = 1.1         # seconds of one pulse
PULSE_FOR = 30.0          # seconds it pulses at most


def mix(a, b, share):
    """Colour `a` moved `share` (0 to 1) of the way to `b` (both "#rrggbb")."""
    try:
        x = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
        y = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    except (TypeError, ValueError):
        return b if share >= 0.5 else a
    return "#%02x%02x%02x" % tuple(round(p + (q - p) * share) for p, q in zip(x, y))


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
        """[(name, symbol)] from the right (the ⚙ is drawn right of them all, paint_buttons)."""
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
        w, t = self.width, self.text_size()
        fonts = {"": self.font(t), "bold": self.font(t, True), "small": self.font(t - 1)}
        row_font, small, tiny = self.font(t, True), fonts["small"], self.font(max(6, t - 2))
        drawn, zones, tips, y = [], {}, {}, PAD // 2

        def lines(text, color, x, style):
            nonlocal y
            font = fonts.get(style, fonts[""])
            if isinstance(text, (list, tuple)):
                for runs in wrap_runs(text, font.measure, w - x - PAD):
                    drawn.append(("runs", x, y, runs, font))
                    y += font.metrics("linespace")
            else:
                for ln in wrap(text, font.measure, w - x - PAD):
                    drawn.append(("text", x, y, ln, color, font))
                    y += font.metrics("linespace")

        tabs = self.tabs()
        if tabs:
            shown, x, th = self.shown_tab(), PAD, small.metrics("linespace") + 6
            for key, label in tabs:
                tw = small.measure(label) + 18
                drawn.append(("tab", key, x, y + 2, tw, th, label, key == shown, small))
                zones["tab:" + key] = (x, y + 2, x + tw, y + 2 + th)
                x += tw + 2
            drawn.append(("rule", y + 2 + th))
            y += th + 6
        for item in self.build():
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
                lines(text, color, x + small.measure(KV_LABELS) + 8, "small")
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
            elif kind == "gap":
                y += item[1]
        y += PAD // 2
        self.full_h = y
        room = self.room()
        self.scroll_max = max(0, y - room) if room else 0
        self.scroll = max(0, min(self.scroll, self.scroll_max))
        if self.scroll_max:                    # cut at the game's bottom: moved up by what's scrolled
            h = room
            drawn = [("shift", -self.scroll)] + drawn
            zones = {k: (x0, y0 - self.scroll, x1, y1 - self.scroll) for k, (x0, y0, x1, y1) in zones.items()
                     if y1 - self.scroll > 0 and y0 - self.scroll < h}
            zones = {k: (min(x0, w - SCROLL_W - 2), max(0, y0), min(x1, w - SCROLL_W - 2), min(h, y1))
                     for k, (x0, y0, x1, y1) in zones.items()}
            zones["scrollbar"] = (w - SCROLL_W - 2, 0, w, h)
            zones["body"] = (0, 0, w, h)       # (last: the wheel works anywhere over it)
            y = h
        self.drawn, self.row_zones, self.tips = drawn, zones, tips
        return w, y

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
            h = self.row_zones["scrollbar"][3]
            top, bottom = self.scroll_thumb(h)
            y = e.y - HEAD_H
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
            h = self.row_zones.get("scrollbar", (0, 0, 0, 1))[3]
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
        t = self.text_size()
        row_font, tag_font, small = self.font(t, True), self.font(t - 2, True), self.font(t - 1)
        right_edge = w - (SCROLL_W + 2 if self.scroll_max else 0)
        dy = 0
        for item in self.drawn:
            kind = item[0]
            if kind == "shift":
                dy = item[1]
                continue
            if dy:
                item = moved(item, dy)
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
            elif kind == "link":
                _, key, x, y, text, font = item
                c.create_text(x, y, text=text, fill=COLORS["text"] if self.hover == key else COLORS["faint"],
                              font=font, anchor="nw")
        if self.scroll_max:
            top, bottom = self.scroll_thumb(h)
            x = w - SCROLL_W - 1
            c.create_rectangle(x, 1, x + SCROLL_W - 1, h - 1, fill=COLORS["bar_bg"], outline="")
            c.create_rectangle(x, top + 1, x + SCROLL_W - 1, bottom - 1, outline="",
                               fill=COLORS["text"] if self.hover == "scrollbar" or self.scroll_drag else COLORS["faint"])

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
        c.create_text(left, HEAD_H // 2 + 1, text=self.fit(name, self.head_font(), room), anchor="w",
                      fill=mix(COLORS["head"], PULSE, share) if share else COLORS["head"], font=self.head_font())

    def paint_buttons(self, c, w):
        x = w - 3
        for name, symbol in self.shown_buttons():
            x -= BUTTON
            y = (HEAD_H - BUTTON) // 2 + 1
            self.zones[name] = (x, y, x + BUTTON, y + BUTTON)
            c.create_rectangle(x, y, x + BUTTON - 1, y + BUTTON - 1, fill=COLORS["bg"], outline="")
            if name == "gear":
                c.create_text(x + BUTTON // 2, y + BUTTON // 2, text=symbol, font=("Segoe UI Symbol", 11),
                              fill=T.ACCENT_HI if self.button_colors("gear", self.kind) else COLORS["head"])
            else:
                c.create_text(x + BUTTON // 2, y + BUTTON // 2, text=symbol, font=("Segoe UI", 11, "bold"),
                              fill=COLORS["text"] if self.hover == name else COLORS["head"])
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
        "mark": 2, "link": 3}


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

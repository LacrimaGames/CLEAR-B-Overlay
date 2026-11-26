"""The DPS tab's graph of a fight from the history: its DPS over time, like the meter's curve.

One line for you and your demon together ("Included in mine"), or one each ("Separate", the
demon's green, each only when it did damage). A dashed line is the fight's average DPS (counted
as the settings say). Hovering shows the DPS at that moment.
"""
import tkinter as tk

from .. import theme as T
from .history import curve_lists, fight_dps
from .meter import curve_of, short

HEIGHT = 150
PAD_L, PAD_R, PAD_T, PAD_B = 46, 10, 12, 20
COLORS = {"you": "#5fb0e0", "demon": "#3fbf6a", "both": "#5fb0e0", "avg": "#9b9bab", "grid": "#2a2a36",
          "bg": "#121218", "cursor": "#ececf2"}
NO_GRAPH = "No graph for this fight: fights from before version 1.4 kept no damage per second."


def mm_ss(seconds):
    seconds = int(seconds)
    return f"{seconds // 60}:{seconds % 60:02d}"


class FightGraph:
    def __init__(self, parent):
        self.canvas = tk.Canvas(parent, bg=COLORS["bg"], height=HEIGHT, highlightthickness=1,
                                highlightbackground=T.BORDER, bd=0)
        self.entry = None
        self.lines = []            # [(name, color, points)]
        self.average = 0.0
        self.canvas.bind("<Configure>", lambda e: self.draw())
        self.canvas.bind("<Motion>", self._hover)
        self.canvas.bind("<Leave>", lambda e: self.canvas.delete("cursor"))

    def pack(self, **kw):
        self.canvas.pack(**kw)

    def show(self, entry, mode, included):
        """Graph the kept fight `entry` (None: empty)."""
        self.entry = entry
        self.lines = []
        if entry is not None:
            curve = curve_lists(entry)
            n = max((len(v) for v in curve.values()), default=0)
            if included:
                both = [sum(v[i] if i < len(v) else 0 for v in curve.values()) for i in range(n)]
                self.lines = [("DPS", COLORS["both"], curve_of(both))] if n else []
            else:
                self.lines = [(name, COLORS[src], curve_of(curve[src] + [0] * (n - len(curve[src]))))
                              for src, name in (("you", "You"), ("demon", "Demon"))
                              if src in curve and sum(curve[src]) > 0]
            self.average = fight_dps(entry, mode, included)
        self.draw()

    def _area(self):
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        return PAD_L, PAD_T, max(w - PAD_R, PAD_L + 10), max(h - PAD_B, PAD_T + 10)

    def _top(self):
        return max([max(pts) for _, _, pts in self.lines if pts] + [self.average, 1.0])

    def draw(self):
        c = self.canvas
        c.delete("all")
        x0, y0, x1, y1 = self._area()
        small = T.FONT_SMALL
        if self.entry is None:
            c.create_text((x0 + x1) / 2, (y0 + y1) / 2, text="Pick a fight above for its graph.",
                          fill=T.FAINT, font=small)
            return
        if not self.lines or max(len(p) for _, _, p in self.lines) < 2:
            c.create_text((x0 + x1) / 2, (y0 + y1) / 2, text=NO_GRAPH, fill=T.FAINT, font=small)
            return
        top = self._top() * 1.08
        n = max(len(p) for _, _, p in self.lines)
        for frac in (0.0, 0.5, 1.0):                       # DPS gridlines and labels
            y = y1 - (y1 - y0) * frac
            c.create_line(x0, y, x1, y, fill=COLORS["grid"])
            c.create_text(x0 - 6, y, text=short(top * frac), anchor="e", fill=T.FAINT, font=small)
        for frac in (0.0, 0.25, 0.5, 0.75, 1.0):           # time labels
            x = x0 + (x1 - x0) * frac
            anchor = "nw" if frac == 0 else "ne" if frac == 1 else "n"     # the ends stay inside
            c.create_text(x, y1 + 4, text=mm_ss((n - 1) * frac), anchor=anchor, fill=T.FAINT, font=small)
        ya = y1 - (y1 - y0) * self.average / top
        c.create_line(x0, ya, x1, ya, fill=COLORS["avg"], dash=(4, 3))
        c.create_text(x1 - 2, ya - 2, text=f"average {short(self.average)}/s", anchor="se",
                      fill=COLORS["avg"], font=small)
        for name, color, pts in self.lines:
            step = (x1 - x0) / (n - 1)
            coords = []
            for i, v in enumerate(pts):
                coords += [x0 + i * step, y1 - (y1 - y0) * v / top]
            if len(coords) >= 4:
                c.create_line(*coords, fill=color, width=2)
        if len(self.lines) > 1:                            # a small legend, top left
            x = x0 + 6
            for name, color, _ in self.lines:
                c.create_line(x, y0 + 6, x + 12, y0 + 6, fill=color, width=2)
                t = c.create_text(x + 16, y0 + 6, text=name, anchor="w", fill=T.MUTED, font=small)
                x = c.bbox(t)[2] + 12

    def _hover(self, e):
        c = self.canvas
        c.delete("cursor")
        if not self.lines:
            return
        x0, y0, x1, y1 = self._area()
        n = max(len(p) for _, _, p in self.lines)
        if n < 2 or not x0 <= e.x <= x1:
            return
        i = round((e.x - x0) / (x1 - x0) * (n - 1))
        x = x0 + i * (x1 - x0) / (n - 1)
        c.create_line(x, y0, x, y1, fill=COLORS["cursor"], dash=(2, 2), tags="cursor")
        values = [(name, pts[i] if i < len(pts) else 0) for name, _, pts in self.lines]
        text = f"{mm_ss(i)}   " + "   ".join(
            (f"{name} " if len(values) > 1 else "") + f"{short(v)}/s" for name, v in values)
        anchor = "nw" if x < (x0 + x1) / 2 else "ne"
        t = c.create_text(x + (6 if anchor == "nw" else -6), y0 + 2, text=text, anchor=anchor,
                          fill=COLORS["cursor"], font=T.FONT_SMALL, tags="cursor")
        bx = c.bbox(t)
        r = c.create_rectangle(bx[0] - 4, bx[1] - 2, bx[2] + 4, bx[3] + 2, fill=COLORS["bg"],
                               outline=T.BORDER, tags="cursor")
        c.tag_lower(r, t)

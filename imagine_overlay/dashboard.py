"""The Dashboard tab: one character at a glance, in a theme of the player's choice.

A banner with the character's picture (portrait.py: taken when the player opens the game's
Information window on the VA Costume tab), name, level and classes; below it the character's
top 3 parses on each dungeon and boss (dps/records.py, with their ranks) and its watched buffs,
split into those on the rotation bar and the long ones in the buff list.

Everything is drawn on one canvas in the theme's colours, and drawn again only when something
in it changes (or the window's width does).
"""
import logging
import math
import os
import time
import tkinter as tk
from dataclasses import dataclass

from . import portrait
from . import theme as T
from .buffs import presets as P
from .buffs import status as B
from .buffs.bar import on_bar
from .dps import ranking
from .dps.history import fight_dps
from .dps.meter import short

log = logging.getLogger("dashboard")


@dataclass(frozen=True)
class Theme:
    style: str        # how the banner and the panels are decorated (_decorate, _panel)
    name: str
    bg: str           # the page
    banner: str       # the banner's backdrop
    panel: str        # a card below it
    line: str         # borders, decorations
    accent: str       # headings, the level
    accent2: str      # a second accent (pills, decorations)
    text: str
    muted: str
    pill: str         # class pills' fill
    pill_text: str
    title_font: tuple  # the character's name (family, size[, style])
    head_font: str    # headings
    upper: bool       # headings in capitals
    head_bg: str = "" # a strip behind panel headings ("" for none)
    name_fill: str = ""   # the name's colour, if not `text`


THEMES = {
    # the game's DIGITALIZE SYSTEM window: near-black teal, hexagons, cyan frames and digits
    "digitalize": Theme("digitalize", "Digitalize", "#021923", "#031f2d", "#03202e", "#1b6a80", "#53c2d1",
                        "#81c7cb", "#d6f4f6", "#6c9aa3", "#0a3748", "#a6e6ec", ("Bahnschrift SemiBold", 26),
                        "Bahnschrift", True, head_bg="#0a3748"),
    # the game's Demonic Compendium: brushed metal frame, green title band, slate-blue headers
    "compendium": Theme("compendium", "Compendium", "#2c3a4d", "#3a4658", "#33465e", "#9899a8", "#66cc9f",
                        "#c3c4cf", "#e6f6f7", "#a9bccb", "#4d698b", "#e6f6f7", ("Segoe UI Black", 24, "italic"),
                        "Segoe UI Semibold", False, head_bg="#576f8a", name_fill="#17332b"),
    # Golden Ark Casino: obsidian and gold
    "casino": Theme("casino", "Golden Ark Casino", "#100d0b", "#1e1915", "#18130f", "#8a6d32", "#c9a24a",
                    "#e3c27a", "#eadcc0", "#a8977a", "#3a2e1c", "#f0dcaa", ("Georgia", 26), "Georgia", False),
    "tokyo": Theme("tokyo", "Ruined Tokyo", "#0e0d11", "#1b1622", "#16131b", "#3b2b45", "#e0408a", "#2bd4c4",
                   "#ece7f2", "#9a8fa8", "#3a1830", "#ff9fcb", ("Bahnschrift SemiBold", 26), "Bahnschrift", True),
    "clean": Theme("clean", "Clean CLEAR-B", T.BG, T.CARD_HI, T.CARD, T.BORDER, T.ACCENT_HI, T.PINK,
                   T.TEXT, T.MUTED, T.ACCENT_SOFT, "#cdbcff", ("Segoe UI Semibold", 26), "Segoe UI Semibold", False),
}
DEFAULT_THEME = "digitalize"
BANNER_H = 250
PORTRAIT_H = 246                     # rows of the picture shown (head to about the knees)
PAD = 18
MOST_ENCOUNTERS = 8                  # dungeons and bosses shown (the best ones)


def theme_names():
    return [t.name for t in THEMES.values()]


def theme_key(name):
    return next((k for k, t in THEMES.items() if t.name == name), DEFAULT_THEME)


class Dashboard:
    def __init__(self, app, parent):
        self.app = app
        self.frame, content = T.scrolled(parent)
        self.canvas = tk.Canvas(content, highlightthickness=0, bd=0, height=600, bg=T.BG)
        self.canvas.pack(fill="x")
        self.width = 0
        self.canvas.bind("<Configure>", self._resized)
        self.key = None
        self.images = []                  # keep Tk images alive while drawn
        self.picture = None               # (path, mtime, PhotoImage)
        self.buttons = {}

    def _resized(self, e):
        if e.width != self.width:          # not its height: drawing sets that
            self.width = e.width
            self.refresh(force=True)

    # ------------------------------------------------------------ what is shown

    def theme(self):
        return THEMES.get(self.app.settings.get("dashboard_theme"), THEMES[DEFAULT_THEME])

    def _data(self, name):
        app = self.app
        s = app.char_settings(name)
        demon = s["dps_demon"] == "included"
        tops = []
        for enc in app.dps_records.encounters(name):
            top = app.dps_records.top(name, enc, demon)
            if top:
                tops.append((enc, top))
        tops.sort(key=lambda t: -fight_dps(t[1][0], demon))
        bar, long_ = [], []
        for who in ("you", "partner"):
            if who == "partner" and not s["buffs_partner"]:
                continue
            for sid in s[f"buff_watch_{who}"]:
                if sid in s[f"buff_hidden_{who}"]:
                    continue
                row = B.Row(sid, "", None, app.durations.full(sid), "ok")
                (bar if on_bar(row, s) else long_).append((sid, who))
        path = portrait.path_of(name)
        try:
            shot = os.path.getmtime(path)
        except OSError:
            shot = None
        return {"name": name, "level": s.get("level"), "classes": [P.BY_KEY[k].name for k in s["classes"] if k in P.BY_KEY],
                "tops": tops[:MOST_ENCOUNTERS], "more": max(0, len(tops) - MOST_ENCOUNTERS),
                "demon": demon, "bar": bar, "long": long_, "picture": (path, shot) if shot else None,
                "table": len(app.status_table()), "waiting": app.portrait_asked == name,
                "missed": getattr(app, "portrait_missed", None) == name}

    def refresh(self, force=False):
        name = self.app.current
        if not name or not self.frame.winfo_ismapped() or self.width < 2:
            return
        data = self._data(name)
        key = (self.theme().name, self.width, repr({k: v for k, v in data.items() if k != "tops"}),
               tuple((enc, tuple((p.get("when"), p.get("total")) for p in top)) for enc, top in data["tops"]),
               self.app.dps_records.version)
        if key == self.key and not force:
            return
        self.key = key
        self._draw(data)

    # ------------------------------------------------------------ drawing

    def _picture(self, path, mtime):
        if self.picture and self.picture[:2] == (path, mtime):
            return self.picture[2]
        try:
            full = tk.PhotoImage(file=path)
            part = tk.PhotoImage(width=full.width(), height=min(PORTRAIT_H, full.height()))
            part.tk.call(part, "copy", full, "-from", 0, 0, full.width(), min(PORTRAIT_H, full.height()))
        except tk.TclError as e:
            log.debug("picture unreadable: %s", e)
            return None
        self.picture = (path, mtime, part)
        return part

    def _head(self, t, text):
        return text.upper() if t.upper else text

    @staticmethod
    def _hexagons(c, x0, y0, x1, y1, color, r=11):
        """The DIGITALIZE window's honeycomb, in outline."""
        dx, dy = r * 1.732, r * 1.5
        row, y = 0, y0
        while y < y1 + r:
            x = x0 + (dx / 2 if row % 2 else 0)
            while x < x1 + dx:
                pts = []
                for k in range(6):
                    a = math.pi / 3 * k + math.pi / 6
                    pts += [x + r * math.cos(a), y + r * math.sin(a)]
                c.create_polygon(*pts, fill="", outline=color)
                x += dx
            y += dy
            row += 1

    def _decorate(self, c, t, w):
        """The theme's banner: its backdrop and decorations."""
        c.create_rectangle(0, 0, w, BANNER_H, fill=t.banner, outline="")
        if t.style == "digitalize":               # DIGITALIZE SYSTEM: title bar, honeycomb, cyan frame
            self._hexagons(c, w * 0.5, 30, w, BANNER_H, "#06303f")
            c.create_rectangle(0, 0, w, 22, fill="#0a3748", outline="")
            c.create_line(0, 22, w, 22, fill=t.line)
            c.create_text(10, 11, text="DIGITALIZE  SYSTEM", anchor="w", fill="#c9f1f5", font=("Bahnschrift", 9))
            for i, color in enumerate(("#2a6c86", "#a03030")):        # the little window buttons
                bx = w - 34 + i * 16
                c.create_rectangle(bx, 5, bx + 12, 17, fill=color, outline="#9fd8e0")
            c.create_rectangle(3, 25, w - 4, BANNER_H - 3, outline=t.line)
            c.create_line(0, BANNER_H - 1, w, BANNER_H - 1, fill=t.accent, width=2)
        elif t.style == "compendium":             # Demonic Compendium: metal frame, green band, a bolt
            c.create_rectangle(0, 0, w, BANNER_H, fill="#6f7182", outline="")
            for i, color in enumerate(("#555768", "#8e8fa0", "#c3c4cf", "#9899a8")):
                c.create_rectangle(i, i, w - 1 - i, BANNER_H - 1 - i, outline=color)
            c.create_rectangle(8, 8, w - 8, BANNER_H - 8, fill="#3a4658", outline="#555768")
            band_y0, band_y1 = 26, 78
            for i, color in enumerate(("#3fae7e", "#46c28a", "#56c795", "#66cc9f")):
                c.create_rectangle(8, band_y0 + i * 13, w - 8, band_y0 + (i + 1) * 13, fill=color, outline="")
            c.create_line(8, band_y1, w - 8, band_y1, fill="#b2cac9", width=2)
            c.create_polygon(w * 0.62, band_y0, w - 8, band_y0, w - 8, band_y1, w * 0.62 + 30, band_y1,
                             fill="#555768", outline="")
            c.create_line(w * 0.62, band_y0, w * 0.62 + 30, band_y1, fill="#c3c4cf", width=2)
            for rr, color in ((34, "#555768"), (28, "#9899a8"), (20, "#c3c4cf"), (12, "#6f7182")):
                c.create_oval(-rr + 30, -rr + 30, rr + 30, rr + 30, fill=color, outline="")
        elif t.style == "casino":                 # Golden Ark Casino: double gold frame
            c.create_rectangle(6, 6, w - 6, BANNER_H - 6, outline=t.accent)
            c.create_rectangle(11, 11, w - 11, BANNER_H - 11, outline=t.line)
            for x, y in ((11, 11), (w - 11, 11), (11, BANNER_H - 11), (w - 11, BANNER_H - 11)):
                c.create_polygon(x, y - 5, x + 5, y, x, y + 5, x - 5, y, fill=t.accent2, outline="")
        elif t.style == "tokyo":                  # a night skyline along the bottom
            x, i = w * 0.45, 0
            heights = (60, 110, 80, 150, 95, 130, 70, 120, 90, 160, 75, 105)
            while x < w:
                bh = heights[i % len(heights)]
                c.create_rectangle(x, BANNER_H - bh, x + 38, BANNER_H, fill="#231c2c", outline="")
                for wy in range(BANNER_H - bh + 10, BANNER_H - 8, 16):
                    if (wy + i) % 3:
                        c.create_rectangle(x + 8, wy, x + 13, wy + 5, fill=t.accent2 if i % 2 else t.accent, outline="")
                x += 44
                i += 1
            c.create_line(0, BANNER_H - 1, w, BANNER_H - 1, fill=t.accent, width=3)
        else:
            c.create_line(0, BANNER_H - 1, w, BANNER_H - 1, fill=t.line)

    def _draw(self, d):
        c, t = self.canvas, self.theme()
        c.delete("all")
        for b in self.buttons.values():
            b.destroy()
        self.buttons = {}
        self.images = []
        w = max(self.width, 640)
        c.configure(bg=t.bg)
        self._decorate(c, t, w)

        # the picture, or a frame asking for one
        px = PAD + 8
        pic = self._picture(*d["picture"]) if d["picture"] else None
        if pic:
            self.images.append(pic)
            c.create_image(px, BANNER_H - 2, image=pic, anchor="sw")
            pw = pic.width()
        else:
            pw = 150
            c.create_rectangle(px, 26, px + pw, BANNER_H - 18, outline=t.line, dash=(4, 3))
            c.create_text(px + pw / 2, BANNER_H / 2, text="No picture yet", fill=t.muted,
                          font=(t.head_font, 9), width=pw - 16)
        x = px + pw + 26
        if t.name_fill:                           # a dark title with a light rim, as on the band
            for ox, oy in ((-1, 0), (1, 0), (0, -1), (0, 1), (1, 1)):
                c.create_text(x + ox, 52 + oy, text=d["name"], anchor="w", fill="#e6f6f7", font=t.title_font)
        c.create_text(x, 52, text=d["name"], anchor="w", fill=t.name_fill or t.text, font=t.title_font)
        lv = f"Level {d['level']}" if d["level"] else "Level unknown until it is in game"
        c.create_text(x, 98, text=self._head(t, lv), anchor="w", fill=t.accent2 if t.style == "compendium"
                      else t.accent, font=(t.head_font, 12))
        cx = x
        for name in d["classes"] or ["No class picked"]:
            tw = len(name) * 7 + 18
            c.create_rectangle(cx, 114, cx + tw, 136, fill=t.pill, outline="")
            c.create_text(cx + tw / 2, 125, text=name, fill=t.pill_text, font=(t.head_font, 9))
            cx += tw + 8
        # classes changed (another build, a new class): pick them again
        classes = tk.Button(c, text="Change classes", relief="flat", bg=t.banner, fg=t.accent,
                            activebackground=t.line, activeforeground=t.text, font=(t.head_font, 8, "underline"),
                            cursor="hand2", padx=4, pady=0, bd=0,
                            command=lambda: self.app.open_classes(d["name"]))
        self.buttons["classes"] = classes
        c.create_window(cx + 2, 125, window=classes, anchor="w")
        if d["waiting"]:
            when = f"Waiting: open Status on {d['name']} in the game, then the VA Costume tab"
        elif d["missed"]:
            when = "No picture taken: the Information window wasn't opened. Refresh picture tries again"
        elif d["picture"]:
            when = time.strftime("Picture from %d.%m.%Y", time.localtime(d["picture"][1]))
        else:
            when = "Open Status in the game, on the VA Costume tab, for a picture"
        c.create_text(x, 160, text=when, anchor="w", fill=t.accent2 if d["waiting"] else t.muted,
                      font=(t.head_font, 8))
        button = tk.Button(c, text="Refresh picture", command=self.app.ask_portrait, relief="flat",
                           bg=t.pill, fg=t.pill_text, activebackground=t.line, activeforeground=t.text,
                           font=(t.head_font, 9), cursor="hand2", padx=10, pady=3, bd=0)
        self.buttons["refresh"] = button
        c.create_window(x, 192, window=button, anchor="w")

        # below: the top 3 across the whole width, then the buffs: long ones left, the rotation bar right
        y = self._tops(c, t, d, w, BANNER_H + PAD)
        bottom = self._buffs(c, t, d, w, y + PAD)
        c.configure(height=bottom + PAD)
        fit = getattr(self.frame, "fit", None)       # the page's scrollbar only when it is needed
        if fit:
            self.frame.after_idle(fit)

    def _box(self, c, t, x0, y0, x1, y1):
        """A panel's backdrop and frame, under what was drawn on it."""
        c.create_rectangle(x0, y0, x1, y1, outline=t.line)
        c.tag_lower(c.create_rectangle(x0, y0, x1, y1, fill=t.panel, outline=""))

    def _tops(self, c, t, d, w, y0):
        """The top 3 panel: each dungeon or boss a block of its #1 to #3, as many side by side as fit."""
        x0, x1 = PAD, w - PAD
        y = self._panel(c, t, x0, y0, x1, "Top 3 parses")
        if d["tops"]:
            button = tk.Button(c, text="Forget top 3", command=self.app._forget_bests, relief="flat",
                               bg=t.pill, fg=t.pill_text, activebackground=t.line, activeforeground=t.text,
                               font=(t.head_font, 8), cursor="hand2", padx=8, pady=1, bd=0)
            self.buttons["forget"] = button
            c.create_window(x1 - 10, y0 + 15, window=button, anchor="e")
        if not d["tops"]:
            c.create_text(x0 + 14, y + 10, text="No fights yet. Your three best on each dungeon and boss show here.",
                          anchor="nw", fill=t.muted, font=(t.head_font, 9))
            y += 44
        else:
            cols = max(1, min(3, int((x1 - x0) // 280)))
            colw = (x1 - x0 - 14) / cols
            block = 22 + 18 * 3 + 10
            for i, (enc, top) in enumerate(d["tops"]):
                bx, by = x0 + 14 + (i % cols) * colw, y + 4 + (i // cols) * block
                c.create_text(bx, by + 8, text=enc, anchor="w", fill=t.text, font=(t.head_font, 10))
                for place, p in enumerate(top, 1):
                    ry = by + 22 + (place - 1) * 18
                    r = ranking.rank(p, d["demon"])
                    c.create_text(bx + 8, ry + 7, text=f"#{place}", anchor="w", fill=t.accent2, font=(t.head_font, 9))
                    c.create_text(bx + 40, ry + 7, text=f"{short(fight_dps(p, d['demon']))} DPS",
                                  anchor="w", fill=t.text, font=(t.head_font, 9))
                    if r:
                        c.create_text(bx + 120, ry + 7, text=f"Rank {ranking.label(r)}", anchor="w", fill=r[1],
                                      font=(t.head_font, 9))
                    c.create_text(bx + colw - 24, ry + 7, anchor="e", fill=t.muted, font=(t.head_font, 8),
                                  text=time.strftime("%d.%m.%y", time.localtime(p.get("when", 0))))
            y += 4 + ((len(d["tops"]) + cols - 1) // cols) * block
            if d["more"]:
                c.create_text(x0 + 14, y + 4, text=f"and {d['more']} more: the DPS meter tab's history marks them",
                              anchor="w", fill=t.muted, font=(t.head_font, 8))
                y += 20
        y += 8
        self._box(c, t, x0, y0, x1, y)
        return y

    def _buffs(self, c, t, d, w, y0):
        """The watched buffs: the long ones left, those on the rotation bar right, a line between."""
        x0, x1 = PAD, w - PAD
        mid = (x0 + x1) / 2
        ends = []
        for (lx, rx), title, items in (((x0, mid), "Long buffs", d["long"]), ((mid, x1), "Rotation bar", d["bar"])):
            y = self._panel(c, t, lx, y0, rx, title)
            if not items:
                c.create_text(lx + 24, y + 12, text="None", anchor="w", fill=t.muted, font=(t.head_font, 9))
                y += 24
            for sid, who in items:
                icon = self.app.icon_for(sid)
                self.images.append(icon)
                c.create_image(lx + 24, y + 12, image=icon, anchor="w")
                status = self.app.status_table().get(sid)
                label = (status.name if status else f"Status {sid}") + ("  (demon)" if who == "partner" else "")
                c.create_text(lx + 48, y + 12, text=label, anchor="w", fill=t.text, font=(t.head_font, 9))
                y += 20
            ends.append(y + 12)
        y1 = max(ends)
        self._box(c, t, x0, y0, x1, y1)
        c.create_line(mid, y0 + 38, mid, y1 - 10, fill=t.accent, width=2)
        return y1

    def _panel(self, c, t, x0, y0, x1, title):
        if t.head_bg:                             # a header strip, as in the game's windows
            c.create_rectangle(x0 + 1, y0 + 1, x1 - 1, y0 + 30, fill=t.head_bg, outline="")
            if t.style == "compendium":           # its grey arrow markers
                for ax in (x0 + 14, x1 - 30):
                    c.create_polygon(ax, y0 + 28, ax + 8, y0 + 22, ax + 16, y0 + 28, fill="#9899a8", outline="")
        fill = t.text if t.head_bg else t.accent
        c.create_text(x0 + 14 + (22 if t.style == "compendium" else 0), y0 + 15, text=self._head(t, title),
                      anchor="w", fill=fill, font=(t.head_font, 11))
        if t.style == "digitalize":
            c.create_line(x0 + 1, y0 + 30, x1 - 1, y0 + 30, fill=t.accent)
        return y0 + 34

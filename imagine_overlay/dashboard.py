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
from .dps.history import biggest_total, clear_seconds, fight_dps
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
SORTS = {"dps": "DPS", "name": "name", "latest": "latest"}       # how the dungeons are listed
MEDALS = {1: ("#e5c158", "#fff1b0"), 2: ("#c0c6cc", "#eef2f5"), 3: ("#c8834a", "#f0c49a")}   # fill, rim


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
        self.opened = {}                  # character -> the dungeons opened in the top parses (▾)
        self.rows = []                    # (top, bottom, dungeon) of the rows drawn, for clicks
        self.canvas.bind("<Button-1>", self._click)
        self.canvas.bind("<Motion>", self._hover)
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
        order = self.app.settings.get("dashboard_sort", "dps")
        if order == "name":
            tops.sort(key=lambda t: t[0].lower())
        elif order == "latest":
            tops.sort(key=lambda t: -max(p.get("when", 0) for p in t[1]))
        else:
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
                "tops": tops, "order": order, "open": sorted(self.opened.get(name, ())),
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

    def _row_at(self, y):
        return next((enc for top, bottom, enc in self.rows if top <= y < bottom), None)

    def _click(self, e):
        enc = self._row_at(self.canvas.canvasy(e.y))
        if enc is not None:
            self._toggle(enc)

    def _hover(self, e):
        self.canvas.configure(cursor="hand2" if self._row_at(self.canvas.canvasy(e.y)) else "")

    def _toggle(self, enc):
        """Open a dungeon's row to its #1 to #3, or close it again."""
        opened = self.opened.setdefault(self.app.current, set())
        opened.symmetric_difference_update({enc})
        self.refresh(force=True)

    def _next_sort(self):
        keys = list(SORTS)
        now = self.app.settings.get("dashboard_sort", "dps")
        self.app.settings["dashboard_sort"] = keys[(keys.index(now) + 1) % len(keys)] if now in keys else keys[0]
        save = getattr(self.app, "save_settings", None)
        if save:
            save()
        self.refresh(force=True)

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
        self.rows = []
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

    def _medal(self, c, x, y, place, r=8):
        """The game's gold, silver or bronze box for the place, centred at (x, y) and 2.4 r
        wide; a disc with the place on it until the game folder is known."""
        image = self.app.icons.medal(place, round(r * 2.4)) if hasattr(self.app, "icons") else None
        if image is not None:
            self.images.append(image)
            c.create_image(x, y, image=image)
            return
        fill, rim = MEDALS[place]
        c.create_oval(x - r, y - r, x + r, y + r, fill=fill, outline=rim, width=2)
        c.create_text(x, y, text=str(place), fill="#1a1408", font=("Segoe UI", max(7, r - 1), "bold"))

    @staticmethod
    def _top_columns(x0, x1):
        """Right edges of the top parses' columns, from the right: date, clear time, biggest
        hit total, biggest hit, DPS (its rank right after it); the name fills what is left."""
        cols = {"date": x1 - 14}
        cols["clear"] = cols["date"] - 80
        cols["total"] = cols["clear"] - 90
        cols["max"] = cols["total"] - 110
        cols["dps"] = cols["max"] - 130
        cols["name_end"] = cols["dps"] - 50
        return cols

    def _fit_text(self, text, width, size, t):
        """`text` shortened with "…" to fit `width` pixels in the theme's heading font."""
        from tkinter import font as tkfont
        f = tkfont.Font(family=t.head_font, size=size)
        if f.measure(text) <= width:
            return text
        while text and f.measure(text + "…") > width:
            text = text[:-1]
        return text.rstrip() + "…"

    def _tops(self, c, t, d, w, y0):
        """The top parses: the podium (the three best, from three different dungeons or bosses),
        then each dungeon and boss with its own #1 to #3 on one line."""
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
            y += 8
            self._box(c, t, x0, y0, x1, y)
            return y

        cols = self._top_columns(x0, x1)

        def row(p, mid, place, medal_x, big=False, medal_r=12):
            """One parse in the columns: DPS (with its rank), biggest hit, biggest hit total,
            clear time, date."""
            r = ranking.rank(p, d["demon"])
            self._medal(c, medal_x, mid, place, r=medal_r)
            size = 11 if big else 9
            c.create_text(cols["dps"], mid, text=short(fight_dps(p, d["demon"])), anchor="e", fill=t.text,
                          font=(t.head_font, size, "bold"))
            if r:
                c.create_text(cols["dps"] + 6, mid, text=ranking.label(r), anchor="w", fill=r[1], font=(t.head_font, 8))
            secs = int(clear_seconds(p))
            total = biggest_total(p)
            for key, text in (("max", short(p.get("max", 0))), ("total", short(total) if total else "–"),
                              ("clear", f"{secs // 60}:{secs % 60:02d}")):
                c.create_text(cols[key], mid, text=text, anchor="e", fill=t.text, font=(t.head_font, size))
            c.create_text(cols["date"], mid, text=time.strftime("%d.%m.%y", time.localtime(p.get("when", 0))),
                          anchor="e", fill=t.muted, font=(t.head_font, 8))

        def heads(y):
            for key, text in (("dps", "DPS"), ("max", "Biggest hit"), ("total", "Biggest hit total"),
                              ("clear", "Clear time"), ("date", "Date")):
                c.create_text(cols[key], y, text=self._head(t, text), anchor="e", fill=t.muted, font=(t.head_font, 7))

        # the podium: each dungeon's best, the three best of those
        best = sorted(((top[0], enc) for enc, top in d["tops"]), key=lambda pe: -fight_dps(pe[0], d["demon"]))[:3]
        heads(y + 8)
        y += 18
        for place, (p, enc) in enumerate(best, 1):
            big = place == 1
            mid = y + (26 if big else 20)
            c.create_text(x0 + 66, mid, text=self._fit_text(enc, cols["name_end"] - x0 - 70, 12 if big else 10, t),
                          anchor="w", fill=t.text, font=(t.head_font, 12 if big else 10))
            row(p, mid, place, x0 + 36, big, medal_r=20 if big else 15)
            y += 54 if big else 42

        # every dungeon and boss: one row with its #1 (and a word on #2 and #3); a click opens
        # it to all three
        y += 6
        c.create_line(x0 + 14, y, x1 - 14, y, fill=t.line)
        y += 8
        c.create_text(x0 + 14, y + 10, text=self._head(t, "Per dungeon / boss"), anchor="w", fill=t.accent,
                      font=(t.head_font, 9))
        sort = tk.Label(c, text=f"Sort: {SORTS[d['order']]} ▾", bg=t.panel, fg=t.accent, cursor="hand2",
                        font=(t.head_font, 8))
        sort.bind("<Button-1>", lambda e: self._next_sort())
        self.buttons["sort"] = sort
        c.create_window(x0 + 170, y + 10, window=sort, anchor="w")
        heads(y + 10)
        y += 26
        opened = set(d["open"])
        for i, (enc, top) in enumerate(d["tops"]):
            is_open = enc in opened
            tag = ()
            top_y = y
            mid = y + 18
            c.create_text(x0 + 14, mid, text="▾" if is_open else "▸", anchor="w", fill=t.accent,
                          font=("Segoe UI Symbol", 13), tags=tag)
            name_w = cols["name_end"] - x0 - 106
            name = self._fit_text(enc, name_w, 10, t)

            def label(place, at):
                """ "#1" by the box, and the dungeon's name: on each of its rows."""
                c.create_text(x0 + 66, at, text=f"#{place}", anchor="w", fill=t.text,
                              font=(t.head_font, 10, "bold"), tags=tag)
                c.create_text(x0 + 96, at, text=name, anchor="w", fill=t.text, font=(t.head_font, 10), tags=tag)

            summary = not is_open and len(top) > 1
            label(1, mid - (7 if summary else 0))
            if summary:
                rest = "  ·  ".join(f"#{n} {short(fight_dps(p, d['demon']))}" for n, p in enumerate(top[1:], 2))
                c.create_text(x0 + 96, mid + 8, text=rest, anchor="w", fill=t.muted, font=(t.head_font, 8), tags=tag)
            row(top[0], mid, 1, x0 + 44, medal_r=12)
            y += 38
            if is_open:
                for place, p in enumerate(top[1:], 2):
                    label(place, y + 16)
                    row(p, y + 16, place, x0 + 44, medal_r=12)
                    y += 33
                y += 4
            self.rows.append((top_y, y, enc))      # the whole row takes the click (_click)
            if i < len(d["tops"]) - 1:
                c.create_line(x0 + 24, y, x1 - 24, y, fill=t.line, dash=(1, 3))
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

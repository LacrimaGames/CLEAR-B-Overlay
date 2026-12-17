"""The Dashboard tab: one character at a glance, in a theme of the player's choice.

A banner with the character's picture (portrait.py: taken from the game's Information window on
the VA Costume tab) and its demon's recording, looping (portrait.py: Record demon, from the
demon's Information window), arranged as Settings' Demon layout says (layouts.py: made in a
thread, shown "Beside you" until ready), name, level and classes; below it its watched buffs,
split into those on the rotation bar and the long ones in the buff list.

Everything is drawn on one canvas in the theme's colours, and drawn again only when something
in it changes (or the window's width does).
"""
import base64
import logging
import math
import os
import threading
import time
import tkinter as tk
from dataclasses import dataclass

from . import layouts as LY
from . import portrait
from . import theme as T
from . import winutil as WU
from .buffs import presets as P
from .buffs import status as B
from .buffs.bar import in_list, on_bar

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
    # Club Horai: magenta and pink, hearts, the hostess window's title band and ring
    "horai": Theme("horai", "Club Horai", "#170b14", "#2a0f22", "#210c1b", "#7a2a5a", "#ff5fa8", "#c48ae0",
                   "#f8e6f0", "#b48aa2", "#4a1838", "#ffc0de", ("Georgia", 26, "italic"), "Georgia", False,
                   head_bg="#5a1442"),
    # Church of the Messiah: blue-grey stone, cyan light in the pillars, the shield banners
    "messiah": Theme("messiah", "Church of the Messiah", "#0b131c", "#16222f", "#111b26", "#35617a", "#5fe3ea",
                     "#b9c7d6", "#e4edf4", "#8399ad", "#1d3a4c", "#bff4f7", ("Bahnschrift SemiBold", 26),
                     "Bahnschrift", True, head_bg="#1c3446"),
    # Gaian Temple: dark red stone, pillars and candles
    "gaian": Theme("gaian", "Gaian Temple", "#120807", "#22100b", "#1a0c09", "#6b2a1a", "#e8553a", "#f4b05a",
                   "#f3e3d6", "#a8867a", "#3e1810", "#ffc9a8", ("Georgia", 26), "Georgia", False),
    # Protopia: green halls under a steel roof, trees, the green floor markers
    "protopia": Theme("protopia", "Protopia", "#0e1612", "#1b261f", "#142019", "#3d6a4c", "#67e08c", "#d4e6d8",
                      "#eef5ef", "#90a796", "#1f3a29", "#c4f5d2", ("Segoe UI Semibold", 26), "Segoe UI Semibold",
                      False),
    "clean": Theme("clean", "Clean CLEAR-B", T.BG, T.CARD_HI, T.CARD, T.BORDER, T.ACCENT_HI, T.PINK,
                   T.TEXT, T.MUTED, T.ACCENT_SOFT, "#cdbcff", ("Segoe UI Semibold", 26), "Segoe UI Semibold", False),
}
DEFAULT_THEME = "digitalize"
BANNER_H = 250
PORTRAIT_H = 246                     # rows of the picture shown (head to about the knees)
BEHIND = ("guardian", "close_up", "back", "spirit")   # layouts with the demon behind the picture
KEEP = 3                             # layouts' Tk images kept (the one drawn, "Beside you", one more)
LOAD_EACH, LOAD_EVERY = 4, 15        # frames turned into Tk images at a time, and milliseconds between
BACK_FPS = 10                        # the demon's frames a second while another window has the focus
VIEW_CHECK = 0.5                     # seconds between two looks at whether the demon can be seen
HIDDEN_WAIT = 500                    # ms between those looks while it can't (nothing drawn meanwhile)
PAD = 18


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
        self.demon = None                 # ((path, mtime), [frame PhotoImage], frames a second)
        self.demon_item = None            # its image on the canvas, while drawn
        self.demon_i = 0                  # the frame shown
        self.demon_job = None             # the next frame's after()
        self.demon_t0 = time.monotonic()  # when its loop started (the frame shown follows the clock)
        self.view, self.view_at = "front", 0.0   # whether the demon can be seen (_view), and when looked
        self.layout_tk = {}               # key -> {"player", "frames", "fps", "glow", "glow_pad"} (None: couldn't)
        self.preparing = set()            # the keys of the layouts being made in a thread
        self.loading = None               # {"key", "pngs", "ready"}: the frames being turned into Tk images
        self.load_job = None              # the after() of the next few
        self.prep_done = {}               # key -> what the thread made (or the exception)
        self.prep_lock = threading.Lock()
        self.prep_job = None              # the after() looking for it
        self.buttons = {}

    def _resized(self, e):
        if e.width != self.width:          # not its height: drawing sets that
            self.width = e.width
            self.refresh(force=True)

    # ------------------------------------------------------------ what is shown

    def theme(self):
        return THEMES.get(self.app.settings.get("dashboard_theme"), THEMES[DEFAULT_THEME])

    def layout(self):
        return LY.of(self.app.settings.get("dashboard_layout"))

    def _data(self, name):
        app = self.app
        s = app.char_settings(name)
        bar, long_ = [], []
        for who in ("you", "partner"):
            if who == "partner" and not s["buffs_partner"]:
                continue
            for sid in s[f"buff_watch_{who}"]:
                if sid in s[f"buff_hidden_{who}"]:
                    continue
                row = B.Row(sid, "", None, app.durations.full(sid), "ok")
                if on_bar(row, s):
                    bar.append((sid, who))
                if in_list(row, s):
                    long_.append((sid, who))
        path = portrait.path_of(name)
        try:
            shot = os.path.getmtime(path)
        except OSError:
            shot = None
        demon_path = portrait.demon_paths(name)[0]
        meta = portrait.demon_meta(name)
        try:
            recorded = os.path.getmtime(demon_path) if meta else None
        except OSError:
            recorded = None
        return {"name": name, "level": s.get("level"), "classes": [P.BY_KEY[k].name for k in s["classes"] if k in P.BY_KEY],
                "bar": bar, "long": long_, "picture": (path, shot) if shot else None,
                "table": len(app.status_table()), "waiting": app.portrait_asked == name,
                "missed": getattr(app, "portrait_missed", None) == name,
                "demon": (demon_path, recorded, meta) if recorded else None,
                "demon_waiting": getattr(app, "demon_asked", None) == name,
                "demon_missed": getattr(app, "demon_missed", None) == name}

    def refresh(self, force=False):
        name = self.app.current
        if not name or not self.frame.winfo_ismapped() or self.width < 2:
            return
        data = self._data(name)
        key = (self.theme().name, self.layout().key, self.width, repr(data))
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

    def _layout_key(self, lay, t, d):
        demon = d["demon"]
        return (lay.key, d["picture"], (demon[0], demon[1]) if demon else None, t.accent, t.accent2)

    def _prepared(self, lay, t, d):
        """`lay`'s images for this picture and recording ({"player": PhotoImage or None, "frames":
        [PhotoImage] or None, "fps", "glow": PhotoImage or None, "glow_pad"}), or None while they
        are made (in a thread, started here) and turned into Tk images (a few a moment: _load_step),
        or when they couldn't be made."""
        key = self._layout_key(lay, t, d)
        if key in self.layout_tk:
            return self.layout_tk[key]
        if self.loading is not None and self.loading["key"] == key:
            return None
        with self.prep_lock:
            got = self.prep_done.pop(key, None)
        if got is None:
            if key not in self.preparing:
                self._start_prep(key, lay, t, d)
            return None
        if isinstance(got, Exception):
            log.debug("layout %s couldn't be made: %s", lay.key, got)
            self._keep(key, None)
            return None
        self._start_load(key, got, d)
        return None

    def _keep(self, key, ready):
        """Keeps `ready` for `key`, with at most KEEP layouts (the one drawn, "Beside you")."""
        self.layout_tk[key] = ready
        while len(self.layout_tk) > KEEP:
            self.layout_tk.pop(next(iter(self.layout_tk)))

    @staticmethod
    def _image(png):
        return tk.PhotoImage(data=base64.b64encode(png).decode("ascii"))

    def _start_load(self, key, got, d):
        """Tk images of what the thread made: the picture and the glow now (small), the frames a
        few at a time (_load_step)."""
        try:
            demon = got["demon"]
            meta = d["demon"][2] if d["demon"] else {}
            self.loading = {"key": key, "pngs": list(demon["frames"]) if demon and d["demon"] else [],
                            "ready": {"player": self._image(got["player"]) if got["player"] else None,
                                      "frames": [], "fps": max(1, min(30, int(meta.get("fps") or 12))),
                                      "glow": None, "glow_pad": 0}}
            if demon and demon["glow"]:
                small = self._image(demon["glow"])
                glow = tk.PhotoImage(width=small.width() * 2, height=small.height() * 2)
                glow.tk.call(glow, "copy", small, "-zoom", 2, 2)
                self.loading["ready"]["glow"], self.loading["ready"]["glow_pad"] = glow, demon["glow_pad"]
        except (tk.TclError, KeyError, TypeError, ValueError) as e:
            log.debug("layout unreadable: %s", e)
            self.loading = None
            self._keep(key, None)
            return
        try:                                      # (not now: this runs while the banner is drawn)
            self.load_job = self.canvas.after(LOAD_EVERY, self._load_step)
        except tk.TclError:
            self.loading = None

    def _load_step(self):
        """LOAD_EACH frames into Tk images, then the next ones a moment later; once all are in,
        the banner is drawn again with them."""
        self.load_job = None
        loading = self.loading
        if loading is None:
            return
        try:
            for _ in range(LOAD_EACH):
                if not loading["pngs"]:
                    break
                loading["ready"]["frames"].append(self._image(loading["pngs"].pop(0)))
        except tk.TclError as e:
            log.debug("a frame unreadable: %s", e)
            self.loading = None
            self._keep(loading["key"], None)
            return
        if loading["pngs"]:
            try:
                self.load_job = self.canvas.after(LOAD_EVERY, self._load_step)
            except tk.TclError:
                pass
            return
        ready = loading["ready"]
        ready["frames"] = ready["frames"] or None
        self.loading = None
        self._keep(loading["key"], ready)
        self.key = None                           # (drawn the next time, even if not shown now)
        self.refresh()

    def _start_prep(self, key, lay, t, d):
        self.preparing.add(key)
        picture = d["picture"][0] if d["picture"] else None
        demon = d["demon"]
        accent, accent2 = t.accent, t.accent2

        def work():
            try:
                pic_png = strip_png = None
                if picture and lay.player != "full":
                    with open(picture, "rb") as f:
                        pic_png = f.read()
                if demon:
                    with open(demon[0], "rb") as f:
                        strip_png = f.read()
                result = LY.prepare(lay, pic_png, strip_png, int(demon[2]["frames"]) if demon else 0,
                                    accent, accent2)
            except Exception as e:
                result = e
            with self.prep_lock:
                self.prep_done[key] = result
        threading.Thread(target=work, daemon=True, name="dashboard layout").start()
        if self.prep_job is None:
            self.prep_job = self.canvas.after(150, self._prep_poll)

    def _prep_poll(self):
        """Draws the banner again once a layout being made is ready (it then loads: _load_step)."""
        self.prep_job = None
        with self.prep_lock:
            done = {k for k in self.preparing if k in self.prep_done}
        if done or not self.preparing:
            self.preparing -= done
            self.key = None
            self.refresh()
        if self.preparing:
            try:
                self.prep_job = self.canvas.after(150, self._prep_poll)
            except tk.TclError:
                pass

    def _animate(self, view="front"):
        if self.demon_job is None and self.demon:
            fps = self.demon[2] if view == "front" else min(self.demon[2], BACK_FPS)
            self.demon_job = self.canvas.after(int(1000 / fps), self._step)

    def _view(self):
        """"front": the Dashboard has the focus; "back": it can be seen, another window has the
        focus (on a second monitor, say): the demon at BACK_FPS; "hidden": minimized, or the
        demon covered by other windows (the game in front of it): no frames drawn at all. Looked
        at every VIEW_CHECK seconds."""
        now = time.monotonic()
        if now - self.view_at < VIEW_CHECK:
            return self.view
        self.view_at = now
        try:
            top = WU.toplevel_hwnd(self.canvas.winfo_toplevel())
            if not WU.on_screen(top):
                view = "hidden"
            elif WU.in_front(top):
                view = "front"
            else:
                view = "hidden" if WU.covered_share(self._demon_area(), WU.windows_above(top, os.getpid()),
                                                    grid=(8, 6)) >= 1.0 else "back"
        except Exception as e:                    # (can't tell: drawn as before)
            log.debug("dashboard: can't tell whether the demon is seen: %s", e)
            view = "front"
        self.view = view
        return view

    def _demon_area(self):
        """The demon's (x, y, width, height) on the screen, the part the page shows (it scrolls)."""
        c = self.canvas
        x0, y0, x1, y1 = c.bbox(self.demon_item)
        cx, cy = c.winfo_rootx(), c.winfo_rooty()
        fx, fy = self.frame.winfo_rootx(), self.frame.winfo_rooty()
        l, t = max(cx + x0, fx), max(cy + y0, fy)
        r = min(cx + x1, fx + self.frame.winfo_width())
        b = min(cy + y1, fy + self.frame.winfo_height())
        return l, t, max(0, r - l), max(0, b - t)

    def _step(self):
        """The demon's next frame, while it is drawn and the page is shown (refresh starts it
        again). The frame follows the clock, so the loop runs at its speed at fewer frames a
        second too; none are drawn while it can't be seen."""
        self.demon_job = None
        if not self.demon or self.demon_item is None:
            return
        try:
            if not self.frame.winfo_ismapped():
                return
            view = self._view()
            if view == "hidden":
                self.demon_job = self.canvas.after(HIDDEN_WAIT, self._step)
                return
            frames = self.demon[1]
            i = int((time.monotonic() - self.demon_t0) * self.demon[2]) % len(frames)
            if i != self.demon_i:
                self.demon_i = i
                self.canvas.itemconfigure(self.demon_item, image=frames[i])
        except tk.TclError:
            return
        self._animate(view)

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
        elif t.style == "horai":                  # Club Horai: title band, a heart and its pips, a ring
            c.create_rectangle(0, 0, w, 22, fill=t.head_bg, outline="")
            c.create_line(0, 22, w, 22, fill=t.accent)
            c.create_text(w - 12, 11, text="Club Horai", anchor="e", fill=t.pill_text, font=("Georgia", 10, "italic"))
            self._heart(c, w - 70, 66, 2.0, fill=t.pill, outline=t.accent, width=3)
            for i in range(5):
                self._heart(c, w - 126 + i * 14, 116, 0.42, fill=t.accent, outline="")
            cx, cy = w - 60, BANNER_H - 52
            c.create_oval(cx - 30, cy - 30, cx + 30, cy + 30, outline=t.accent2, width=2)
            c.create_oval(cx - 20, cy - 20, cx + 20, cy + 20, fill=t.pill, outline="#ff8cc4")
            c.create_line(0, BANNER_H - 1, w, BANNER_H - 1, fill=t.accent, width=2)
        elif t.style == "messiah":                # Church of the Messiah: an arch lit cyan, a shield banner
            x0, x1 = w * 0.62, w * 0.62 + 120
            c.create_rectangle(x0, 80, x1, BANNER_H, fill="#101a24", outline=t.line)
            c.create_arc(x0, 20, x1, 140, start=0, extent=180, style="chord", fill="#101a24", outline=t.line)
            c.create_line(x0 + 1, 80, x1, 80, fill="#101a24")
            for x in (x0 + 40, x1 - 43):
                c.create_rectangle(x, 90, x + 3, BANNER_H - 10, fill=t.accent, outline="")
            for x in (12, w - 14):
                c.create_rectangle(x, 30, x + 2, BANNER_H - 20, fill=t.accent, outline="")
            bx = w - 70
            c.create_rectangle(bx, 30, bx + 44, 110, fill=t.pill, outline="#5fa8b8")
            c.create_polygon(bx + 10, 42, bx + 34, 42, bx + 34, 74, bx + 22, 88, bx + 10, 74,
                             fill="", outline=t.pill_text, width=2)
            c.create_line(bx + 14, 50, bx + 30, 50, fill=t.pill_text, width=2)
            c.create_line(bx + 22, 50, bx + 22, 80, fill=t.pill_text, width=2)
            c.create_line(bx + 17, 74, bx + 22, 80, bx + 27, 74, fill=t.pill_text, width=2)
            c.create_line(0, BANNER_H - 1, w, BANNER_H - 1, fill=t.accent, width=2)
        elif t.style == "gaian":                  # Gaian Temple: stone pillars, candles on a red floor
            floor = BANNER_H - 40
            c.create_rectangle(0, floor, w, BANNER_H, fill="#3a140d", outline="")
            c.create_rectangle(w - 215, 12, w - 5, 24, fill="#3a2420", outline=t.line)
            for x in (w - 200, w - 40):
                c.create_rectangle(x, 24, x + 26, floor, fill="#3a2420", outline=t.line)
            for i, x in enumerate((w - 262, w - 238, w - 150, w - 120, w - 90)):   # (clear of the text)
                top = floor - (22 if i % 2 else 16)
                c.create_oval(x - 9, top - 24, x + 15, top + 2, fill="#4a2a16", outline="")   # (its glow)
                c.create_rectangle(x, top, x + 6, floor + 4, fill="#e8d6c0", outline="")
                c.create_oval(x - 1, top - 14, x + 7, top, fill=t.accent2, outline="")
            c.create_line(0, BANNER_H - 1, w, BANNER_H - 1, fill=t.accent, width=3)
        elif t.style == "protopia":               # Protopia: a steel roof with lamps, trees, floor markers
            c.create_line(0, 10, w, 10, fill=t.line)
            c.create_line(0, 26, w, 26, fill=t.line)
            c.create_line(*[v for x in range(0, int(w) + 30, 30) for v in (x, 26 if (x // 30) % 2 == 0 else 10)],
                          fill=t.line)
            for x in range(60, int(w), 120):
                c.create_oval(x - 2, 16, x + 2, 20, fill=t.accent2, outline="")
            ground = BANNER_H - 30
            for x, r in ((w - 150, 26), (w - 70, 34)):
                c.create_rectangle(x - 3, ground - 40, x + 3, ground, fill="#4a3a2a", outline="")
                c.create_oval(x - r, ground - 40 - r * 1.6, x + r, ground - 40 + r * 0.4, fill="#2e5a3a", outline="")
            for x, y in ((w * 0.55, BANNER_H - 20), (w - 110, BANNER_H - 14), (w - 30, BANNER_H - 22)):
                c.create_polygon(x - 10, y, x, y - 5, x + 10, y, x, y + 5, fill="", outline=t.accent, width=2)
            c.create_line(0, BANNER_H - 1, w, BANNER_H - 1, fill=t.accent, width=2)
        else:
            c.create_line(0, BANNER_H - 1, w, BANNER_H - 1, fill=t.line)

    @staticmethod
    def _heart(c, x, y, scale, **style):
        """A heart centred on (x, y), about 32 x 26 pixels times `scale`."""
        pts = []
        for k in range(40):
            a = 2 * math.pi * k / 40
            pts += [x + 16 * math.sin(a) ** 3 * scale / 2,
                    y - (13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)) * scale / 2]
        return c.create_polygon(*pts, **style)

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

        # the picture (or a frame asking for one) and the demon's recording, looping, as the
        # Demon layout arranges them ("Beside you" while the layout's images are made)
        lay = self.layout()
        ready = self._prepared(lay, t, d)
        if ready is None and lay.key != "beside":
            lay = LY.of("beside")
            ready = self._prepared(lay, t, d)
        pic = ready["player"] if ready and ready["player"] is not None else (
            self._picture(*d["picture"]) if d["picture"] else None)
        pw, ph = (pic.width(), pic.height()) if pic else (150, 0)
        frames = ready["frames"] if ready and d["demon"] else None
        if frames:
            key = self._layout_key(lay, t, d)
            if not self.demon or self.demon[0] != key:
                self.demon = (key, frames, ready["fps"])
                self.demon_i, self.demon_t0 = 0, time.monotonic()
        dw, dh = (frames[0].width(), frames[0].height()) if frames else (0, 0)
        spot = LY.place(lay, w, PAD + 8, pw, ph, dw, dh)
        self.demon_item = None

        def draw_picture():
            px = spot["player"][0]
            if pic:
                self.images.append(pic)
                c.create_image(px, BANNER_H - 2, image=pic, anchor="sw")
            else:
                c.create_rectangle(px, 26, px + pw, BANNER_H - 18, outline=t.line, dash=(4, 3))
                c.create_text(px + pw / 2, BANNER_H / 2, text="No picture yet", fill=t.muted,
                              font=(t.head_font, 9), width=pw - 16)

        def draw_demon():
            if not frames:
                return
            dx, dy = spot["demon"]
            if ready and ready["glow"] is not None:
                pad = ready["glow_pad"]
                c.create_image(dx - pad, dy - pad, image=ready["glow"], anchor="nw")
            self.demon_i %= len(frames)
            self.demon_item = c.create_image(dx, dy, image=frames[self.demon_i], anchor="nw")
            self._animate()
        for part in ((draw_demon, draw_picture) if lay.key in BEHIND else (draw_picture, draw_demon)):
            part()
        x = spot["text"]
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
        meta = d["demon"][2] if d["demon"] else None
        if meta and meta.get("name"):
            about = " · ".join(str(v) for v in (meta["name"], f"Lv {meta['level']}" if meta.get("level") else None,
                                                  meta.get("family")) if v)
            c.create_text(x, 152, text=about, anchor="w", fill=t.accent2, font=(t.head_font, 10))
        if d["waiting"]:
            when = (f"Waiting for {d['name']}: open Status, select the VA Costume tab, rotate your character, then "
                    "select Take Picture.")
        elif d["missed"]:
            when = ("No picture was captured because Take Picture was not pressed in time. Select Refresh Picture "
                    "to try again.")
        elif d["demon_waiting"]:
            when = ("Waiting for you to open your demon’s Information window in the game and select its Status "
                    "tab.")
        elif d["demon_missed"]:
            when = ("No recording was captured because the demon’s Information window was not opened. Select "
                    "Record Demon to try again.")
        else:
            when = (time.strftime("Picture from %d.%m.%Y", time.localtime(d["picture"][1])) if d["picture"]
                    else "Open Status in the game and select the VA Costume tab to capture a picture.")
            if d["demon"]:
                when += time.strftime(" · Demon recorded %d.%m.%Y", time.localtime(d["demon"][1]))
        busy = d["waiting"] or d["demon_waiting"]
        c.create_text(x, 172, text=when, anchor="w", fill=t.accent2 if busy else t.muted,
                      font=(t.head_font, 8))
        bx = x
        for key, text, command in (("refresh", "Refresh picture", self.app.ask_portrait),
                                   ("demon", "Record demon", getattr(self.app, "ask_demon", None))):
            if command is None:
                continue
            button = tk.Button(c, text=text, command=command, relief="flat",
                               bg=t.pill, fg=t.pill_text, activebackground=t.line, activeforeground=t.text,
                               font=(t.head_font, 9), cursor="hand2", padx=10, pady=3, bd=0)
            self.buttons[key] = button
            c.create_window(bx, 200, window=button, anchor="w")
            bx += button.winfo_reqwidth() + 8

        # below: the buffs: long ones left, the rotation bar right
        bottom = self._buffs(c, t, d, w, BANNER_H + PAD)
        c.configure(height=bottom + PAD)
        fit = getattr(self.frame, "fit", None)       # the page's scrollbar only when it is needed
        if fit:
            self.frame.after_idle(fit)

    def _box(self, c, t, x0, y0, x1, y1):
        """A panel's backdrop and frame, under what was drawn on it."""
        c.create_rectangle(x0, y0, x1, y1, outline=t.line)
        c.tag_lower(c.create_rectangle(x0, y0, x1, y1, fill=t.panel, outline=""))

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

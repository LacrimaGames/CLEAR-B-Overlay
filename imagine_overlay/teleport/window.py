"""The teleport window: every place at once, over the game, while the game's Choose Destination list
is open (an Ariadne's Thread or the Ariadne skill was used). A click on a place warps there
(teleport.page.TeleportPage.go: the list that is open is used). It closes with the game's list.

Three looks (teleport_style): the game's groups on the left and the picked one's pictures beside
them ("groups"), everything in one list ("all"), or your favourites big with the groups as tiles
below ("favourites"). The favourites (teleport_places) are also what Ctrl+F1 to Ctrl+F12 warp to; the
star on a place adds or removes it. The search box narrows any of them down.

draw() draws one onto any canvas at any size, so the Teleporter tab's preview is the same drawing.
"""
import logging
import os
import time
import tkinter as tk

from .. import plugins as PG, safety as S, theme as T
from ..overlays.floating import COLORS, HEAD, Floating, tag_of
from ..tank import GameWindow
from ..winutil import client_origin_and_size, force_foreground, overlay_style, toplevel_hwnd, wine_mode
from . import places as P
from .pictures import scaled

log = logging.getLogger("teleport")

STYLES = ("groups", "all", "favourites")
SIZES = {"groups": (760, 530), "favourites": (760, 664)}     # at 100 % ("all" is as high as it needs)
HEAD_H = 40                      # the window's own header, at 100 %
CARD, CARD_W, CARD_H = 96, 111, 150      # a big picture, and the room it takes with its name
SMALL = 64                       # ... when there are too many for big ones
ROW, GROUP_ROW, COLUMN = 25, 26, 204     # "all": a place's line, a group's, a column's width
COLUMNS = 5
LOOK_EVERY = 0.2                 # seconds between looks whether the game's list is open
SAY_FOR = 5.0                    # seconds a warp's result shows
MOST_FAVOURITES = 20
FAVOURITES = "★ Favourites"


class DestinationList(GameWindow):
    """The game's Choose Destination window."""

    window_class = S.WARP_CLASS


def grouped(entries):
    """[(group, [place])] of a destination list [(name, is a group heading)], in its order."""
    out = {}
    for group, name in P.places(entries):
        out.setdefault(group, []).append((group, name))
    return list(out.items())


def found(groups, text):
    """The places whose name or group has every word of `text`."""
    words = text.lower().split()
    return [p for _, places in groups for p in places if all(w in P.label(p).lower() for w in words)]


def columns_of(groups, count=COLUMNS):
    """The groups spread over `count` columns in their order, the tallest column as low as it
    goes: [[(group, places)]]."""
    height = lambda g: GROUP_ROW + ROW * len(g[1]) + 8

    def fill(most):
        cols, used = [[]], 0
        for g in groups:
            if used and used + height(g) > most:
                cols.append([])
                used = 0
            cols[-1].append(g)
            used += height(g)
        return cols
    if not groups:
        return []
    most = max(map(height, groups))
    while len(fill(most)) > count:
        most += ROW
    return fill(most)


def all_size(groups):
    cols = columns_of(groups)
    tall = max((sum(GROUP_ROW + ROW * len(v) + 8 for _, v in col) for col in cols), default=ROW)
    return 12 + COLUMN * max(3, len(cols)), max(240, 58 + tall)


def size_of(style, groups):
    """(w, h) of the window at 100 %."""
    return SIZES.get(style) or all_size(groups)


class Shown:
    """What the window shows: the `groups` [(group, [place])], the `favourites` [place], the picked
    `group` (None: the favourites, or "favourites" look's tiles), the `search` text, the zone under
    the pointer (`hover`), the place being warped to (`going`), a `message` (text, failed),
    whether it can't warp now (`dim`), and the `hovered` place's hotkey (as shown, whether another
    program has it) or None."""

    def __init__(self, groups, favourites, group=None, search="", hover=None, going=None, message=None, dim=False,
                 hotkey=None):
        self.hotkey = hotkey
        self.groups, self.favourites, self.group, self.search = groups, favourites, group, search
        self.hover, self.going, self.message, self.dim = hover, going, message, dim

    def key(self):
        """Everything the drawing depends on, to tell whether it changed."""
        return (tuple((g, tuple(v)) for g, v in self.groups), tuple(self.favourites), self.group, self.search,
                self.hover, self.going, self.message, self.dim, self.hotkey)


class Drawing:
    """One drawing of the window on canvas `c`, at `k` times its size, from (x0, y0). `pictures(place,
    size)` gives a place's picture (or None), `font(px, bold, family)` the fonts. Its buttons are
    left in `zones` {name: rectangle}: "place:<key>", "star:<key>", "group:<name>", "back", "close",
    "gear", "search"; the first one that has the point counts."""

    def __init__(self, c, k, pictures, font, x0=0, y0=0):
        self.c, self.k, self.pictures, self.font_of, self.x0, self.y0 = c, k, pictures, font, x0, y0
        self.zones, self.stars = {}, {}

    # ---- helpers: everything in the window's own pixels at 100 %

    def at(self, x, y):
        return self.x0 + x * self.k, self.y0 + y * self.k

    def font(self, px, bold=False, family="Segoe UI"):
        return self.font_of(-max(6, round(px * self.k)), bold, family)

    def box(self, x0, y0, x1, y1, **kw):
        self.c.create_rectangle(*self.at(x0, y0), *self.at(x1, y1), **{"outline": "", **kw})

    def line(self, *points):
        flat = [v for i in range(0, len(points), 2) for v in self.at(points[i], points[i + 1])]
        self.c.create_line(*flat, fill=COLORS["border"])

    def fit(self, text, font, room):
        room *= self.k
        if font.measure(text) <= room:
            return text
        while text and font.measure(text + "…") > room:
            text = text[:-1]
        return text.rstrip() + "…"

    def text(self, x, y, text, px=12, color="text", bold=False, anchor="w", family="Segoe UI", room=None):
        font = self.font(px, bold, family)
        self.c.create_text(*self.at(x, y), text=self.fit(text, font, room) if room else text, font=font,
                           fill=COLORS[color], anchor=anchor)

    def heading(self, x, y, text, px=15, room=None):
        self.text(x, y, text, px, "head", True, family=HEAD["family"], room=room)

    def zone(self, name, x0, y0, x1, y1):
        self.zones[name] = (*self.at(x0, y0), *self.at(x1, y1))

    def picture(self, place, x, y, size, letters):
        image = self.pictures(place, round(size * self.k))
        if image is not None:
            self.c.create_image(*self.at(x, y), image=image, anchor="nw")
        else:
            self.box(x, y, x + size, y + size, fill=COLORS["bar_bg"])
            self.text(x + size / 2, y + size / 2, letters, max(8, size // 3), "head", True, "center", HEAD["family"])

    def star(self, place, x, y, px, anchor, look):
        """A place's star: filled for a favourite, an outline to click under the pointer."""
        kept, k = place in look.favourites, P.key(place)
        near = look.hover in (f"place:{k}", f"star:{k}")
        if not kept and not near:
            return
        lit = look.hover == f"star:{k}"
        size = px + 8
        left, y0 = x - size + 4, y - 3 if anchor == "ne" else y - size / 2
        self.stars[f"star:{k}"] = (left, y0, left + size, y0 + size)
        if anchor == "ne":                       # (on a picture: on a dark ground, to be seen)
            self.box(left + 1, y0 + 2, left + size - 1, y0 + size - 2, fill=COLORS["bg"])
        self.text(x, y, "★" if kept else "☆", px, "ok" if lit else "head", anchor=anchor)

    # ---- the parts

    def card(self, place, x, y, size, look, sub=None, lines=2):
        """A place's picture with its name under it, in at most so many `lines`."""
        name = f"place:{P.key(place)}"
        hot = look.hover in (name, f"star:{P.key(place)}") or look.going == place
        self.picture(place, x, y, size, tag_of(place[1]))
        if look.dim and look.going != place:
            self.box(x, y, x + size, y + size, fill=COLORS["bg"], stipple="gray50")
        self.box(x - 1, y - 1, x + size, y + size, outline=COLORS["ok" if hot else "border"], width=2 if hot else 1)
        self.star(place, x + size - 4, y + 2, 14, "ne", look)
        font, room, text = self.font(12), size + (12 if lines > 1 else 20), place[1].replace("\u3000", " ")
        lines = self.wrap(text, font, room) if lines > 1 else [self.fit(text, font, room)]
        for i, text in enumerate(lines):
            self.text(x + size / 2, y + size + 5 + 15 * i, text, 12, "ok" if hot else "text", anchor="n")
        if sub:
            self.text(x + size / 2, y + size + 5 + 15 * len(lines), sub, 11, "faint", anchor="n", room=room)
        self.zone(name, x - 5, y - 1, x + size + 5, y + size + 5 + 15 * (len(lines) + (1 if sub else 0)))

    def wrap(self, text, font, room):
        """`text` in at most two lines, `room` wide."""
        lines = [""]
        for word in text.split():
            longer = (lines[-1] + " " + word).strip()
            if font.measure(longer) <= room * self.k or not lines[-1]:
                lines[-1] = longer
            else:
                lines.append(word)
        if len(lines) > 2:
            lines = [lines[0], " ".join(lines[1:])]
        return [self.fit(line, font, room) for line in lines]

    def cards(self, places, x, y, w, h, look, sub=False):
        """The places as cards in the room given: big ones, smaller ones if there are many."""
        per, size, tall = int(w // CARD_W), CARD, CARD_H
        if len(places) > per * int(h // tall):
            size, tall = SMALL, SMALL + (57 if sub else 42)
            per = int(w // (SMALL + 18))
        step = w / per
        most = per * int(h // tall)
        for i, place in enumerate(places[:most]):
            cx = x + (i % per) * step + (step - size) / 2
            self.card(place, cx, y + (i // per) * tall, size, look, sub=place[0] if sub else None)
        if len(places) > most:
            self.text(x + w - 4, y + h - 4, f"{len(places) - most} more. Use the search box to narrow the list.",
                      11, "faint", anchor="se")

    def header(self, w, look):
        if look.message:
            text, failed = look.message
            self.text(14, HEAD_H / 2, text, 13, "glow" if failed else "ok", True, room=w - 300)
        elif look.hover and look.hover.startswith(("place:", "star:")):     # (in full: names are cut below)
            name, room = P.label(P.from_key(look.hover.partition(":")[2])), w - 300
            if look.hotkey:
                from .page import TAKEN
                shown, taken = look.hotkey
                font, line = self.font(12), TAKEN.format(key=shown) if taken else shown
                wide = font.measure(line) / self.k + 12
                left = min(room - wide, self.font(13, True).measure(name) / self.k)
                self.text(14 + left + 12, HEAD_H / 2, line, 12, "low" if taken else "head", room=wide)
                room = left
            self.text(14, HEAD_H / 2, name, 13, "text", True, room=room + 1)
        else:
            self.heading(14, HEAD_H / 2, "TELEPORT")
        self.box(w - 268, 8, w - 70, 32, fill=COLORS["bar_bg"], outline=COLORS["border"])
        self.text(w - 260, 20, look.search or "Search destinations…", 12, "text" if look.search else "faint")
        self.zone("search", w - 268, 8, w - 70, 32)
        for name, x, sign, px in (("gear", w - 48, "⚙", 16), ("close", w - 20, "✕", 14)):
            self.text(x, 20, sign, px, "ok" if look.hover == name else "head", anchor="center")
            self.zone(name, x - 13, 6, x + 13, 34)
        self.line(1, HEAD_H, w - 1, HEAD_H)

    # ---- the three looks

    def groups(self, w, h, look):
        self.line(176, HEAD_H, 176, h - 1)
        rows = [(FAVOURITES, None, look.favourites)] + [(g, g, v) for g, v in look.groups]
        step = min(27, (h - HEAD_H - 16) / max(1, len(rows)))
        y = 50
        for text, group, places in rows:
            name = f"group:{group or ''}"
            on = group == look.group and not look.search
            if on or look.hover == name:
                self.box(2, y, 175, y + step - 1, fill=COLORS["bar_bg"])
            if on:
                self.box(2, y, 5, y + step - 1, fill=COLORS["head"])
            self.text(14, y + step / 2, text, 13, "head" if on or group is None else "text", on, room=128)
            self.text(166, y + step / 2, str(len(places)), 11, "faint", anchor="e")
            self.zone(name, 2, y, 175, y + step)
            y += step
        if look.search:
            self.results(188, w, h, look)
            return
        self.heading(194, 60, look.group or FAVOURITES, room=230)
        self.text(w - 16, 60, "Select a destination to warp · ★ adds it to Favourites", 11, "faint", anchor="e")
        self.cards(self.picked(look), 188, 84, w - 200, h - 88, look)
        if look.group is None and not look.favourites:
            self.none_kept(194, 96)

    def picked(self, look):
        if look.group is None:
            return look.favourites
        return dict(look.groups).get(look.group, [])

    def none_kept(self, x, y):
        self.text(x, y, "No favourites yet. Open a group, then select ☆ on a destination.", 12, "faint")

    def all(self, w, h, look):
        cols = columns_of(look.groups)
        hits = set(found(look.groups, look.search)) if look.search else None
        for i, col in enumerate(cols):
            x, y = 12 + i * COLUMN, 50
            for group, places in col:
                self.box(x, y, x + COLUMN - 12, y + 21, fill=COLORS["bar_bg"])
                self.text(x + 7, y + 10, group, 12, "head", True, family=HEAD["family"], room=COLUMN - 26)
                y += GROUP_ROW
                for place in places:
                    self.row(place, x, y, look, hits is None or place in hits)
                    y += ROW
                y += 8

    def row(self, place, x, y, look, wanted):
        """A place's line (`wanted`: it is one the search looks for)."""
        k = P.key(place)
        name, right = f"place:{k}", x + COLUMN - 12
        hot = wanted and look.hover in (name, f"star:{k}") or look.going == place
        if hot:
            self.box(x, y, right, y + ROW - 2, fill=COLORS["bar_bg"], outline=COLORS["ok"])
        self.picture(place, x + 3, y + 2, 20, "")
        if not wanted or look.dim:
            self.box(x + 3, y + 2, x + 23, y + 22, fill=COLORS["bg"], stipple="gray50")
        self.text(x + 30, y + 11, place[1].replace("\u3000", " "), 12,
                  "ok" if hot else "text" if wanted else "off", room=COLUMN - 62)
        if wanted:
            self.star(place, right - 5, y + 11, 12, "e", look)
            self.zone(name, x, y, right, y + ROW - 1)

    def favourites(self, w, h, look):
        if look.search:
            self.results(12, w, h, look)
            return
        if look.group is not None:                # (a group's tile was clicked: its places)
            lit = look.hover == "back"
            self.text(16, 60, "‹ Back", 13, "ok" if lit else "head", True)
            self.zone("back", 8, 46, 116, 74)
            self.heading(126, 60, look.group, room=260)
            self.text(w - 16, 60, "Select a destination to warp · ★ adds it to Favourites", 11, "faint", anchor="e")
            self.cards(self.picked(look), 12, 84, w - 24, h - 88, look)
            return
        self.heading(16, 60, FAVOURITES)
        places = look.favourites
        if places:
            size, per, rows = (CARD, 6, 1) if len(places) <= 6 else (SMALL, 8, 1) if len(places) <= 8 else (48, 10, 2)
            step = (w - 24) / per
            for i, place in enumerate(places[:rows * per]):
                x, y = 12 + (i % per) * step + (step - size) / 2, 80 + (i // per) * 82
                self.card(place, x, y, size, look, sub=place[0] if rows == 1 else None, lines=rows == 1 and 2 or 1)
        else:
            self.none_kept(16, 96)
        self.line(16, 246, w - 16, 246)
        self.heading(16, 266, "All destinations")
        self.text(w - 16, 266, "Select a group to see its destinations", 11, "faint", anchor="e")
        lines = max(1, -(-len(look.groups) // 4))
        tall = min(74, (h - 290) / lines)
        for i, (group, places) in enumerate(look.groups):
            x, y = 16 + (i % 4) * 183, 286 + (i // 4) * tall
            name, bottom = f"group:{group}", y + tall - 10
            hot = look.hover == name
            self.box(x, y, x + 175, bottom, fill=COLORS["bar_bg"], outline=COLORS["ok" if hot else "border"])
            side = bottom - y - 12
            first = next((p for p in places if P.icon_path(p)), places[0])
            self.picture(first, x + 6, y + 6, side, tag_of(group))
            mid = (y + bottom) / 2
            self.text(x + side + 14, mid - 10, group, 13, "ok" if hot else "text", True, room=175 - side - 18)
            self.text(x + side + 14, mid + 10, "1 destination" if len(places) == 1 else f"{len(places)} destinations",
                      11, "faint")
            self.zone(name, x, y, x + 175, bottom)

    def results(self, x, w, h, look):
        """The places the search found, in place of the picked group's."""
        places = found(look.groups, look.search)
        self.heading(x + 6, 60, "No destinations found" if not places else
                     "1 destination found" if len(places) == 1 else f"{len(places)} destinations found")
        self.cards(places, x, 84, w - x - 12, h - 88, look, sub=True)

    # ---- all of it

    def draw(self, style, look):
        """Draw the window: its size (w, h) on the canvas."""
        w, h = size_of(style, look.groups)
        self.box(0, 0, w - 1, h - 1, fill=COLORS["bg"], outline=COLORS["border"])
        self.zones, self.stars = {}, {}
        self.header(w, look)
        getattr(self, style)(w, h, look)
        # (a star lies on its place: it is asked first; anywhere else in the window: nothing, but the
        # click stays in the window)
        stars = {n: (*self.at(r[0], r[1]), *self.at(r[2], r[3])) for n, r in self.stars.items()}
        self.zones = {**stars, **self.zones, "window": (*self.at(0, 0), *self.at(w, h))}
        return round(w * self.k), round(h * self.k)


class Images:
    """The places' pictures in the few sizes the window needs (pictures.Pictures keeps one size). Making
    one small takes 10 to 20 ms, so only a few are made at a time: begin() before a drawing; `waiting`
    after it when some are still to come (drawn as letters until then)."""

    AT_ONCE = 0.02                   # seconds spent making pictures in one drawing
    MOST = 400                       # pictures kept

    def __init__(self, root):
        self.root, self.made = root, {}
        self.until, self.waiting = 0.0, False

    def begin(self):
        self.until, self.waiting = time.perf_counter() + self.AT_ONCE, False

    def get(self, place, size):
        path = P.icon_path(place)
        if not path:
            return None
        try:
            key = (path, os.path.getmtime(path), size)      # (a new own picture shows at once)
        except OSError:
            return None
        if key not in self.made:
            if time.perf_counter() > self.until:
                self.waiting = True
                return None
            if len(self.made) >= self.MOST:                 # (the window's size was changed often)
                self.made.clear()
            try:
                self.made[key] = scaled(self.root, path, size)
            except tk.TclError:
                self.made[key] = None
        return self.made[key]


def images_of(teleports, root):
    """The window's pictures, one lot for every client and the preview (kept on the Teleporter page)."""
    images = getattr(teleports, "window_images", None)
    if images is None:
        images = teleports.window_images = Images(root)
    return images


class TeleportWindow(Floating):
    title = "CLEAR-B Overlay: teleport window"
    position_key = "teleport_window_position"
    kind = "teleport_window"
    header = False
    anchor = (0.5, 0.5)
    default = (0, 0)

    def __init__(self, overlay):
        super().__init__(overlay)
        self.list = DestinationList(overlay.client)
        self.open = False                # the game's list is open
        self.shut = False                # ✕: not until the list opens again
        self.looked_at = 0.0
        self.group = None                # the group picked
        self.said = None                 # (text, until, failed)
        self.drawn = None                # what is drawn now, and its size
        self.dims = (0, 0)
        self.search = tk.StringVar(master=self.top)
        self.field = tk.Entry(self.top, textvariable=self.search, bd=0, relief="flat", highlightthickness=0)
        self.field.bind("<Button-1>", lambda e: self.type_here())
        self.field.bind("<Escape>", lambda e: self.stop_typing(clear=True))
        self.field.bind("<Return>", lambda e: self.stop_typing())
        self.typing = False

    # ------------------------------------------------------------ whether it shows

    def enabled(self):
        return bool(self.settings().get("teleport_enabled", True))

    def look(self):
        """Whether the game's Choose Destination list is open."""
        now = time.monotonic()
        if now - self.looked_at < LOOK_EVERY:
            return
        self.looked_at = now
        try:
            is_open = bool(self.list.window())
        except Exception as e:
            log.debug("%s: the destination list can't be read: %s", self.overlay.client.label(), e)
            is_open = False
        if is_open and not self.open:              # opened: from the start again
            self.shut, self.group = False, None
            self.search.set("")
            if not self.favourites() and self.style() == "groups":
                groups = self.places()
                self.group = groups[0][0] if groups else None
        self.open = is_open

    def message(self):
        if self.said and time.monotonic() < self.said[1]:
            return self.said[0], self.said[2]
        return None

    def has_content(self):
        return self.open and not self.shut

    # ------------------------------------------------------------ what it shows

    def style(self):
        return self.settings().get("teleport_style", STYLES[0])

    def places(self):
        from .page import entries_of
        return grouped(entries_of(self.settings()))

    def favourites(self):
        return [p for p in (P.from_key(k) for k in self.settings()["teleport_places"]) if p]

    def why(self):
        teleports = getattr(self.app, "teleports", None)
        if teleports is None or not hasattr(teleports, "why_not"):
            return None
        try:
            return teleports.why_not(self.overlay.client)
        except Exception:
            return None

    def shown(self):
        why, message = self.why(), self.message()
        if message is None and why and self.hover and self.hover.startswith("place:"):
            message = (why, True)
        hover = None if self.hover in ("window", "search") else self.hover
        return Shown(self.places(), self.favourites(), self.group, self.search.get().strip(), hover,
                     self.app.teleports.going(self.overlay.client), message, why is not None, self.hotkey_of(hover))

    def hotkey_of(self, hover):
        """The hotkey of the favourite hovered over (App.favourite_hotkey), or None."""
        kind, _, k = (hover or "").partition(":")
        places, find = self.settings()["teleport_places"], getattr(self.app, "favourite_hotkey", None)
        return find(places.index(k)) if find is not None and kind in ("place", "star") and k in places else None

    def scale(self, w, h):
        """Its size setting, and small enough for the game window."""
        k = self.settings().get("teleport_window_size", 100) / 100
        try:
            _, _, cw, ch = client_origin_and_size(self.overlay.client.hwnd)
            if cw > 0 and ch > 0:
                k = min(k, (cw - 16) / w, (ch - 16) / h)
        except Exception:
            pass
        return max(0.4, k)

    # ------------------------------------------------------------ drawing it

    def show(self):
        if not PG.kind_on(self.app, self.kind) or not self.enabled():
            self.open = False
            self.hide()
            return
        self.look()
        if not (self.overlay.unlocked or self.has_content()):
            self.hide()
            return
        look, style = self.shown(), self.style()
        k = self.scale(*size_of(style, look.groups))
        what = (style, round(k, 3), look.key(), self.overlay.unlocked, COLORS["bg"], COLORS["head"], HEAD["family"])
        if what != self.drawn:                      # (up to 300 parts: drawn again only as it changes)
            self.drawn = what
            self.dims = self.render(self.canvas, look)
            if images_of(self.app.teleports, self.app.root).waiting:
                self.drawn = None                   # (more of its pictures at the next look)
            self.place_field()
        w, h = self.dims
        x, y = self.dragged_to if self.drag else self._xy(w, h)
        if not self.drag:
            self.put(self.top, x, y, w, h, on_top=False)
        if not self.visible:
            self.top.deiconify()
            self.visible, self.click_through = True, None
        self.mouse_style()

    def render(self, c, look=None):
        """Draw it into canvas `c` (its own, or Arrange overlays'): its size (w, h)."""
        look, style = look or self.shown(), self.style()
        images = images_of(self.app.teleports, self.app.root)
        images.begin()
        c.delete("all")
        drawing = Drawing(c, self.scale(*size_of(style, look.groups)), images.get, self.font)
        w, h = drawing.draw(style, look)
        if self.overlay.unlocked:
            c.create_rectangle(1, 1, w - 2, h - 2, outline=COLORS["unlocked"], dash=(4, 3), fill="")
        c.configure(width=w, height=h)
        if hasattr(c, "finish"):
            c.finish()
        if c is self.canvas:
            self.zones = drawing.zones
        return w, h

    def place_field(self):
        """The search box's own field, over where it is drawn."""
        x0, y0, x1, y1 = self.zones["search"]
        if self.overlay.unlocked:
            self.field.place_forget()
            return
        self.field.configure(bg=COLORS["bar_bg"], fg=COLORS["text"], insertbackground=COLORS["text"],
                             font=self.font(-max(8, round((y1 - y0) / 2))))
        # (empty and not typed in: the canvas shows "Search a place...", the field only takes the click)
        if self.typing or self.search.get():
            self.field.place(x=x0 + 6, y=y0 + 2, width=x1 - x0 - 10, height=y1 - y0 - 3)
        else:
            self.field.place_forget()

    def mouse_style(self):
        """Unlike the other overlays it takes every click on it: beside a place there is no game to
        click, only the window (in Wine mode it takes them all the time it shows)."""
        through = not self.overlay.unlocked and self.hover is None and not wine_mode()
        if self.click_through != through:
            self.click_through = through
            overlay_style(self.top, click_through=through)

    def hide(self):
        if self.typing:
            self.stop_typing(clear=True, focus=False)
        super().hide()

    def note(self):
        return None

    # ------------------------------------------------------------ the search box

    def type_here(self):
        """The search box was clicked: it gets the keyboard until Enter, Escape or a click elsewhere."""
        self.typing, self.drawn = True, None
        self.place_field()
        if not wine_mode():
            force_foreground(toplevel_hwnd(self.top))
        self.field.focus_force()
        self.overlay.typing = self.top

    def stop_typing(self, clear=False, focus=True):
        if clear:
            self.search.set("")
        self.typing, self.drawn = False, None
        if self.overlay.typing is self.top:
            self.overlay.typing = None
        if focus:
            self.overlay.give_back_focus()
            self.redraw()
        return "break"

    # ------------------------------------------------------------ clicks

    def say(self, text, failed=False):
        self.said = (text, time.monotonic() + SAY_FOR, failed)
        self.redraw()

    def pressed(self, name):
        kind, _, what = name.partition(":")
        if kind == "gear":
            super().pressed(name)
        elif kind == "search":
            self.type_here()
        elif kind == "close":
            self.shut = True
            self.hide()
            self.overlay.give_back_focus()
        elif kind == "back":
            self.group = None
            self.redraw()
        elif kind == "group":
            self.group = what or None
            self.search.set("")
            self.typing = False
            self.redraw()
        elif kind == "star":
            self.keep(what)
        elif kind == "place":
            why = self.why()
            if why:
                self.say(why, True)
            else:
                if self.typing:                     # (the game gets the keyboard back for the warp)
                    self.stop_typing()
                self.hide()                         # (at once: the list the warp clicks in is under it)
                self.app.teleports.go(self.overlay.client, P.from_key(what))
                self.overlay.hand_back()            # (or the warp waits for the game until the mouse moves)

    def keep(self, k):
        """The star: the place joins the favourites, or leaves them."""
        places = self.settings()["teleport_places"]
        if k in places:
            places.remove(k)
        elif len(places) >= MOST_FAVOURITES:
            self.say(f"You can keep up to {MOST_FAVOURITES} favourites. Remove one first.", True)
            return
        else:
            places.append(k)
        self.app.save_settings()
        changed = getattr(self.app, "settings_changed", None)
        if changed is not None:
            changed()                               # (the Teleporter tab's list, if it shows this character)
        self.redraw()

    def redraw(self):
        self.drawn = None
        super().redraw()

    def press(self, e):
        """Unlocked, it is dragged by anything but its buttons."""
        name = self.zone_here(e.x, e.y)
        if name == "window" or (self.overlay.unlocked and name != "gear"):
            return False
        return super().press(e)

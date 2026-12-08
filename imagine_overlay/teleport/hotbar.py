"""The teleport hotbar: a row of place pictures over the game. A click on one warps there
(teleport.page.TeleportPage.go), with an Ariadne's Thread or the Ariadne skill.

Like the other overlays it lets the mouse through to the game, except on its buttons (the
places and the ⚙), and is dragged while the overlays are unlocked. The header names the place
under the pointer, and what the last warp did.

With "Group my places" on (groups.py), each group is a bar of its own (GroupBar): its name and/or
icon in the header, its pictures in one row or one column, its own place; the places in no group
stay on this bar. The picture size is the same for all (the ⚙).
"""
import os
import time
import tkinter as tk

from ..overlays.floating import COLORS, GEAR, HEAD_H, Floating, tag_of
from . import groups as GR, places as P

PAD, GAP = 5, 4
SAY_FOR = 5.0             # seconds a warp's result stays in the header


def scaled(root, path, size):
    """The picture at `path` (ICON_SIZE square) as a Tk image `size` pixels square, averaged down."""
    image = tk.PhotoImage(master=root, file=path)
    n = image.width()
    if size >= n:
        return image
    rows = [row.split() for row in image.tk.splitlist(image.tk.call(image, "data"))]
    px = [[(int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)) for c in row] for row in rows]
    lines = []
    for y in range(size):
        y0, y1 = y * n // size, max(y * n // size + 1, (y + 1) * n // size)
        line = []
        for x in range(size):
            x0, x1 = x * n // size, max(x * n // size + 1, (x + 1) * n // size)
            cells = [px[j][i] for j in range(y0, y1) for i in range(x0, x1)]
            line.append("#%02x%02x%02x" % tuple(sum(c[k] for c in cells) // len(cells) for k in range(3)))
        lines.append("{" + " ".join(line) + "}")
    small = tk.PhotoImage(master=root, width=size, height=size)
    small.put(" ".join(lines))
    return small


class Pictures:
    """The places' pictures, by size, made once."""

    def __init__(self, root):
        self.root, self.images, self.size = root, {}, None

    def get(self, place, size):
        if size != self.size:                 # a new size: the old pictures go
            self.images, self.size = {}, size
        path = P.icon_path(place)
        try:
            changed = os.path.getmtime(path) if path else None     # (a new own picture shows at once)
        except OSError:
            changed = None
        key = (tuple(place), size, path, changed)
        if key not in self.images:
            try:
                self.images[key] = scaled(self.root, path, size) if path else None
            except tk.TclError:
                self.images[key] = None
        return self.images[key]


class Hotbar(Floating):
    title = "CLEAR-B Overlay: teleport"
    position_key = "teleport_position"
    anchor = (0.5, 1.0)          # bottom centre
    default = (0, -360)
    kind = "teleport"
    CLICKS_IN_WINE = True        # (a bar of buttons: they take clicks in Wine mode too)

    def __init__(self, overlay):
        super().__init__(overlay)
        self.said = None         # (text, until, failed): the last warp's result, in the header

    def keys(self):
        """The place keys this bar shows: all of them, or with groups on, the ones in no group."""
        s = self.settings()
        if s.get("teleport_grouped"):
            return GR.places_in(s, None)
        return list(s["teleport_places"])

    def places(self):
        return [p for p in (P.from_key(k) for k in self.keys()) if p]

    # ------------------------------------------------------------ the groups' bars

    def group_bars(self):
        """The groups' bars (GroupBar), made and closed as the groups come and go."""
        bars = self.__dict__.setdefault("bars", {})
        s = self.settings()
        wanted = [g["id"] for g in GR.groups(s)] if s.get("teleport_grouped") else []
        for gid in [g for g in bars if g not in wanted]:
            bars.pop(gid).close()
        for i, gid in enumerate(wanted):
            if gid not in bars:
                bars[gid] = GroupBar(self.overlay, gid, i)
        return [bars[g] for g in wanted]

    def close(self):
        for bar in self.__dict__.get("bars", {}).values():
            bar.close()
        self.__dict__["bars"] = {}
        super().close()

    def enabled(self):
        return self.settings()["teleport_enabled"]

    def has_content(self):
        return bool(self.places())

    def _grid(self):
        s = self.settings()
        return s["teleport_icon"], max(1, s["teleport_per_row"])

    def least_width(self):
        return 150

    def size(self):
        icon, per = self._grid()
        n = max(len(self.places()), 1 if self.has_content() else 4)
        per = min(per, n)
        cols, lines = per, (n + per - 1) // per
        return max(cols * (icon + GAP) - GAP + 2 * PAD, self.least_width()), lines * (icon + GAP) - GAP + 2 * PAD

    def spot_of(self, i):
        icon, per = self._grid()
        return PAD + (i % per) * (icon + GAP), PAD + (i // per) * (icon + GAP)

    def paint(self, c, w, h):
        icon, _ = self._grid()
        pictures = self.app.teleports.pictures
        font = self.font(max(8, icon // 4), True)
        dim = self.why() is not None
        for i, place in enumerate(self.places()):
            x, y = self.spot_of(i)
            image = pictures.get(place, icon)
            if image is not None:
                c.create_image(x, y, image=image, anchor="nw")
            else:
                c.create_rectangle(x, y, x + icon, y + icon, fill=COLORS["bar_bg"], outline="")
                self.text(c, x + icon / 2, y + icon / 2, tag_of(place[1]), COLORS["text"], font)
            if dim:                              # (can't warp now: greyed out, the reason on hover)
                c.create_rectangle(x, y, x + icon, y + icon, fill=COLORS["bg"], outline="", stipple="gray50")

    def paint_buttons(self, c, w):
        super().paint_buttons(c, w)              # the ⚙
        icon, _ = self._grid()
        going = self.app.teleports.going(self.overlay.client)
        for i, place in enumerate(self.places()):
            x, y = self.spot_of(i)
            y += HEAD_H
            name = f"place:{i}"
            self.zones[name] = (x, y, x + icon, y + icon)
            lit = self.hover == name or going == place
            c.create_rectangle(x - 1, y - 1, x + icon, y + icon, width=2 if lit else 1,
                               outline=COLORS["ok"] if lit else COLORS["border"])
        text, color = self.header_text()
        self.header_cut = None
        if text:
            self.header_line(c, w, text, color)

    def header_text(self):
        """What the header says instead of its name: the warp under way, its result for a few
        seconds, or the place under the pointer."""
        going = self.app.teleports.going(self.overlay.client)
        if going:
            return f"Warping to {P.label(going)}...", COLORS["ok"]
        if self.said and time.monotonic() < self.said[1]:
            return self.said[0], COLORS["glow"] if self.said[2] else COLORS["ok"]
        if self.hover and self.hover.startswith("place:"):
            places = self.places()
            i = int(self.hover.split(":")[1])
            if i < len(places):
                why = self.why()
                if why:
                    return why, COLORS["faint"]
                return P.label(places[i]), COLORS["text"]
        return "", None

    def say(self, text, failed=False):
        self.said = (text, time.monotonic() + SAY_FOR, failed)
        self.redraw()

    def note(self):
        """The full reason the places are dimmed, or a message too long for the header, while
        the pointer is on the hotbar."""
        if not self.pointer_on_me():
            return None
        if self.hover and self.hover.startswith("place:"):
            why = self.why()
            if why:
                return "Teleport hotbar", why + ".", "Not ready yet"
        cut = getattr(self, "header_cut", None)
        if cut:
            return "Teleport hotbar", cut, ""
        return None

    def why(self):
        """Why no warp can start now (the places dimmed, the reason on hover), or None."""
        teleports = getattr(self.app, "teleports", None)
        if teleports is None or not hasattr(teleports, "why_not") or teleports.going(self.overlay.client):
            return None
        try:
            return teleports.why_not(self.overlay.client)
        except Exception:
            return None

    def pressed(self, name):
        if name.startswith("place:"):
            places = self.places()
            i = int(name.split(":")[1])
            why = self.why()
            if why and i < len(places):
                self.say(why, True)
                return
            if i < len(places):
                self.app.teleports.go(self.overlay.client, places[i])
            return
        super().pressed(name)


class GroupBar(Hotbar):
    """One teleport group's bar (groups.py): its places, its name and/or icon in the header, in one
    row or one column, kept where it was dragged (in its group)."""

    def __init__(self, overlay, gid, index=0):
        self.gid = gid
        self.default = (0, -360 - 80 * (index + 1))      # (above the usual bar, one above the other)
        super().__init__(overlay)
        self.head_pictures = Pictures(self.app.root)     # (its own: Pictures keeps one size at a time)

    @property
    def position_key(self):
        return f"teleport_group:{self.gid}"              # (Arrange overlays tells the bars apart by it)

    @property
    def title(self):
        g = self.group()
        return "CLEAR-B Overlay: " + (GR.label(g) if g else "Teleport group")

    def group(self):
        return GR.find(self.settings(), self.gid)

    def keys(self):
        return GR.places_in(self.settings(), self.gid)

    def enabled(self):
        s = self.settings()
        return bool(s["teleport_enabled"] and s.get("teleport_grouped") and self.group())

    def group_bars(self):
        return []

    def _grid(self):
        s, g = self.settings(), self.group()
        n = max(1, len(self.keys()))
        return s["teleport_icon"], (1 if g and g["layout"] == "vertical" else n)

    def least_width(self):
        """Room for the header: the icon, the name and the ⚙."""
        g = self.group() or {}
        name = (g.get("name") or "").upper()
        icon = HEAD_H if (g.get("symbol") or g.get("picture")) else 0
        text = self.head_font().measure(name) + 6 if name else 0
        return max(GEAR + 16 + icon + text, 2 * PAD + 24)

    def saved_position(self):
        g = self.group()
        return g["position"] if g else []

    def keep_position(self, offset):
        g = self.group()
        if g is not None:
            g["position"] = list(offset)

    def head_name(self):
        g = self.group()
        return (g["name"] if g else "").upper()

    def paint_head(self, c, w, unlocked, left=6):
        g = self.group()
        size = HEAD_H - 6
        if g and g["picture"]:
            image = self.head_pictures.get(GR.picture_place(self.gid), size)
            if image is not None:
                c.create_image(left, 3, image=image, anchor="nw")
                left += size + 5
        elif g and g["symbol"]:
            GR.draw_symbol(c, g["symbol"], left, 3, size, COLORS["head"], hole=COLORS["bg"])
            left += size + 5
        if self.head_name() or unlocked:
            super().paint_head(c, w, unlocked, left)

    def note(self):
        found = super().note()
        if found and found[0] == "Teleport hotbar":
            g = self.group()
            return ((GR.label(g) if g else "Teleport group"),) + tuple(found[1:])
        return found

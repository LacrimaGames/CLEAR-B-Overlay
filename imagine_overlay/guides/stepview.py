"""The Dungeon Guide's window for a dungeon BABEL has steps and maps of (steps.py), in two sizes:

  large   on the left the map of the floor you are on: its walls and doors, the enemies still alive, you, and
          the places of the step shown. Under it the wave going on. On the right the steps, the one you are at
          opened; the other tabs (Enemies, Drops, Players’ Routes, Your Notes) show there too
  small   the room you are in (or the floor, on the way to the next one), the step and what is left of it

Both follow you by themselves (steps.Follower, fed by rooms.Here). A step you select stays shown, with its
places on the map, until you select Return to My Step or walk on to another floor. Where a dungeon can go more
than one way, the way you came in by is shown; another one can be selected.

popup.GuidePopup owns the window, its header and its tabs, and hands its size(), paint() and clicks to a
StepView when there is one, or to its FloorView (floorview.py) in a dungeon without steps.
"""
import logging
import math
import os

from .. import i18n as L
from ..overlays.floating import COLORS, HEAD_H
from ..overlays.panel import HOVER_BG, INDENT, LIT, LIT_BG, NOW, PAD, SCROLL_W, wrap
from . import mapart as MA, mapview as MV, steps as ST

log = logging.getLogger("guides")

LARGE, SMALL = "large", "small"
LARGE_W, SMALL_W = 900, 270           # their widths, unless set (the ⚙)
LIST_SHARE = 0.37                     # the steps' part of the large guide's width
SHAPE = 0.53                          # the large guide's height by its width
SMALL_SHAPE = 0.66                    # the small guide's map: its height by its width
LEAST_W, LEAST_H, LEAST_MAP = 560, 300, 120       # it is never smaller than this, however small the game window
CHIP = 6                              # pixels above and below a floor's name
BAR_H = 34                            # the line with the wave
MARK_R, STEP_R = 7, 10                # a place's circle on the map; one of the step shown
TEXT_LINES = 5                        # the small guide's step: lines of its text at most
LOOK_AGAIN = 5.0                      # seconds a laid out list is kept (a picture may have come meanwhile)
SQUARE = ("object", "exit")           # places drawn as a square: doors, gates, switches, stairs


class Column:
    """Canvas `c`, with everything drawn (dx, dy) further: a column of the window."""

    def __init__(self, c, dx, dy):
        self.c, self.dx, self.dy = c, dx, dy

    def __getattr__(self, name):
        real = getattr(self.c, name)
        if not name.startswith("create_"):
            return real
        return lambda *xy, **kw: real(*(v + (self.dy if i % 2 else self.dx) for i, v in enumerate(xy)), **kw)


class Mark:
    """A place on the map as it is drawn."""

    def __init__(self, look, badge, x, y, place, label=None, spot=None):
        self.look, self.badge, self.x, self.y = look, badge, x, y     # look: "start", "done", "pack", "square",
        self.place, self.label = place, label                         #       "place" (the step's), "later"
        self.r = STEP_R if look in ("pack", "place") else MARK_R
        self.spot, self.label_at = spot, None    # (where it is on the map itself; its label in the picture)


def crosses(box, line):
    """Whether a line (x0, y0, x1, y1) goes through the box (x0, y0, x1, y1)."""
    a, b, (x0, y0, x1, y1) = line[:2], line[2:], box
    if max(a[0], b[0]) < x0 or min(a[0], b[0]) > x1 or max(a[1], b[1]) < y0 or min(a[1], b[1]) > y1:
        return False
    return any(x0 <= x <= x1 and y0 <= y <= y1 for x, y in (a, b)) or \
        ST.crosses(a, b, (x0, y0, x1, y1)) or ST.crosses(a, b, (x0, y1, x1, y0))


class StepView:
    has_steps = True             # (FloorView: only the map)
    least_w, list_share = LEAST_W, LIST_SHARE
    hint_text = "The map and the steps follow you automatically. Select a step to see its locations on the map."

    def __init__(self, popup, guide, room):
        self.popup, self.app = popup, popup.app
        self.name = guide.name
        self.own = ST.Follower(guide, room)      # where nothing follows you (yet): the guide's first step
        self.picked = self.floor_picked = None   # the step and the floor looked at instead of yours
        self.was = None                          # (floor, step) you were at
        self.bring = True                        # scroll the list to the step shown
        self.wait = False                        # draw a map at once (previews), not in the background
        self.kept = None                         # (key, drawn, zones, tips, height): the list as laid out
        self.marks_kept = None                   # (key, [Mark])
        self.at = {}                             # where the large guide's parts are: {name: (x, y, w, h)}
        self.map_marks = []                      # [(Mark, x, y)] in the window, for note()

    # ------------------------------------------------------------ what is shown

    @property
    def here(self):
        """rooms.Here of this client, while it is about this dungeon."""
        here = getattr(self.popup.overlay.client, "_here", None)
        follower = getattr(here, "follower", None)
        return here if follower is not None and follower.guide.name == self.name else None

    @property
    def follower(self):
        here = self.here
        return here.follower if here is not None else self.own

    @property
    def state(self):
        return getattr(self.here, "state", None)

    @property
    def step(self):
        """The step shown: the one you selected, else the one you are at."""
        f = self.follower
        return self.picked if self.picked is not None and self.picked < len(f.way.steps) else f.at

    @property
    def floor(self):
        """The floor shown: the one you selected, else the step's (the one you are on, if it is that too)."""
        f = self.follower
        if self.floor_picked in f.guide.floors or self.floor_picked and self.floor_picked == f.elsewhere:
            return self.floor_picked
        maps = f.way.steps[self.step].maps
        if f.standing is not None and (self.picked is None or f.standing in maps):
            return f.standing
        return maps[0] if maps else f.standing or f.way.maps[0]

    def shown_map(self):
        """(the map file of the floor shown, whether that is the floor you are on)."""
        f, floor = self.follower, self.floor
        return (f.guide.floors[floor]["file"] if floor in f.guide.floors else floor), floor == f.standing

    def look(self):
        """Before each drawing: have you walked on?"""
        f = self.follower
        now = (f.standing, f.at, f.way_n)
        if now == self.was:
            return
        if self.was is not None and self.was[0] != now[0]:
            self.picked = self.floor_picked = None         # (another floor: back to following you)
        if self.picked is None:
            self.bring = True
        self.was = now

    def head_text(self):
        f = self.follower
        n = f.way.number(f.at)
        step = L.tr("Optional Step") if n is None else L.tr(f"Step {n} of {f.way.count()}")
        name = self.popup.name()
        if self.popup.view == SMALL and not self.popup.folded:
            return f"{name}  ·  {step}"
        return f"{L.tr('DUNGEON GUIDE')}  ·  {name}  ·  {step}"

    # ------------------------------------------------------------ the list of steps

    def _state_of(self, i):
        """How step `i` is drawn: "now", "lit" (selected), "done" or None."""
        f = self.follower
        return "now" if i == f.at else "lit" if i == self.step else "done" if f.done(i) else None

    def items(self):
        """The Steps tab: the ways the dungeon can go, and the steps of the one shown."""
        p, f, faint = self.popup, self.follower, COLORS["faint"]
        ways, items = f.guide.ways, []
        if len(ways) > 1:
            items.append(p.row("ways", f"Route {f.way_n + 1} of {len(ways)}"))
            if p.is_open("ways"):
                items.append(("text", f"This dungeon has {len(ways)} routes. The app selects the one you "
                                      "entered. Select another one to see its steps.", faint, 0, "small"))
                for n, way in enumerate(ways):
                    items.append(("card", f"way:{n}", way.title, f"{way.count()} steps", n == f.way_n))
                if f.chosen is not None:
                    items.append(("link", "way:auto", "Select the Route Automatically"))
                items.append(("gap", 4))
            else:
                items += [("text", f.way.title, faint, INDENT, "small"), ("gap", 4)]
        for i, step in enumerate(f.way.steps):
            n = f.way.number(i)
            items.append(("stepline", f"step:{i}", "+" if n is None else str(n), step.title,
                          "optional" if step.optional else "", self._state_of(i)))
            if i == self.step:
                items += self.details(i, step)
        if f.way.fails and f.way.fails != "None known.":
            items += [("gap", 4), ("kv", "Warning", f.way.fails, COLORS["null"], 0)]
        return items + self.prep()

    def details(self, i, step):
        """What there is under the step shown: its text, its rows, and more once you ask for it."""
        p, indent = self.popup, INDENT + 6
        items = [("gap", 2), ("text", step.text, COLORS["text"], indent, ""), ("gap", 3)]
        wave, done = self._wave(step)
        for row in step.rows:
            label = row.get("label") or ""
            n = int(label[5:]) if label.startswith("Wave ") and label[5:].isdigit() else None
            state = None if n is None or wave is None else "done" if n <= done else "now" if n == wave else None
            items.append(("tokens", label, self.tokens(row), indent, state))
        if step.more:
            items.append(p.row(f"more:{i}", "More Details"))
            if p.is_open(f"more:{i}"):
                items += [("text", f"•  {text}", COLORS["head"], indent, "small") for text in step.more]
        items.append(("gap", 5))
        return items

    def _wave(self, step):
        """(the wave of `step`'s fight going on, how many of them are beaten), or (None, 0)."""
        state = self.state
        for pack in state.packs if state is not None else ():
            if pack.place is not None and pack.place.key in step.packs:
                return pack.wave, pack.finished
        return None, 0

    def tokens(self, row):
        """A row's enemies, items, choices, ... as [(picture, runs)]."""
        out, text, faint = [], COLORS["text"], COLORS["faint"]
        for t in row.get("tokens") or ():
            name = t.get("name") or self._place_name(t.get("place"))
            words = [(f"{t['n']} {name}" if t.get("n") else name, text)]
            if t.get("note"):
                words.append((f" ({t['note']})", faint))
            if t.get("to"):
                words.append((f" → {self._place_name(t['to'])}", COLORS["head"]))
            if t.get("gives"):
                words.append((f" → {t['gives'].get('name', '')}", COLORS["ready"]))
            out.append((self.picture(t.get("icon")), words))
        for mix in row.get("mixes") or ():
            *parts, made = [x.get("name", "") for x in mix.get("parts") or ()] or [""]
            to = f" → {mix['to']}" if mix.get("to") else ""
            out.append((None, [(" + ".join(parts) + " = ", faint), (made, text), (to, COLORS["head"])]))
        return out

    def _place_name(self, key):
        place = self.follower.guide.places.get(key)
        return place.label if place is not None else str(key or "")

    def picture(self, icon):
        """The game's picture `icon`, small, or None."""
        get = getattr(self.app, "game_picture", None)
        if get is None or not icon:
            return None
        name = os.path.splitext(icon.rsplit("/", 1)[-1])[0]
        try:
            return get(name, self.popup.font(self.popup.text_size() - 1).metrics("linespace") + 3)
        except Exception as e:
            log.debug("no picture %s: %s", icon, e)
            return None

    def prep(self):
        """What two dungeons need to know beforehand (the Diasporas)."""
        prep, p, items = self.follower.guide.prep, self.popup, []
        for key, title in (("facts", "Before You Enter"), ("needs", "What You Need"), ("recipes", "Recipes")):
            if prep.get(key):
                items.append(p.row(f"prep:{key}", title))
                if p.is_open(f"prep:{key}"):
                    items += [("text", f"•  {text}", COLORS["text"], INDENT, "small") for text in prep[key]]
        if prep.get("expect"):
            items.append(p.row("prep:expect", "What to Expect"))
            if p.is_open("prep:expect"):
                items.append(("text", prep["expect"], COLORS["text"], INDENT, "small"))
        return items

    def _list(self, w, now):
        """The right column, laid out: (drawn, zones, tips, height). Kept while nothing of it changes."""
        p, f, tab = self.popup, self.follower, self.popup.shown_tab()
        key = (tab, w, p.text_size(), p.floor, tuple(sorted(p.opened.items())), L.current(), int(now / LOOK_AGAIN))
        if tab == "steps":
            key += (f.way_n, f.chosen, self.step, f.at, tuple(map(f.done, range(len(f.way.steps)))),
                    self._wave(f.way.steps[self.step]))
        if self.kept is not None and self.kept[0] == key:
            return self.kept[1:]
        drawn, zones, tips = [], {}, {}
        high = p.lay(p.build(), w, 2, drawn, zones, tips) + PAD
        self.kept = (key, drawn, zones, tips, high)
        return self.kept[1:]

    # ------------------------------------------------------------ the large guide

    def size(self, now=0.0):
        self.look()
        return self._small_size() if self.popup.view == SMALL else self._large_size(now)

    def _large_size(self, now):
        p = self.popup
        w, room = p._setting("guide_large_width", LARGE_W, 640, 1400), p.room()
        w = max(self.least_w, min(w, p.across() or w))
        h = max(LEAST_H, min(round(w * SHAPE), room or 10 ** 6))
        list_w = round(w * self.list_share)
        left = w - list_w
        self.strip, zones = [], {}
        top = p.lay_tabs(self.strip, zones, PAD // 2)
        p.col_w = list_w - SCROLL_W - 2
        drawn, rows, tips, high = self._list(p.col_w, now)
        if self.bring and p.shown_tab() == "steps":        # (the step before it stays in view)
            self.bring = False
            y = rows.get(f"step:{self.step}", (0, 0, 0, 0))[1]
            p.scroll = max(0, y - 2 * p.font(p.text_size()).metrics("linespace") - 6) if y > (h - top) * 0.4 else 0
        p.drawn, rows, _ = p.cut(drawn, rows, list_w, high, h - top)
        zones.update({k: (x0 + left, y0 + top, x1 + left, y1 + top) for k, (x0, y0, x1, y1) in rows.items()})
        # the left column, from both ends: what is over the map, and what is under it
        x, wide, small = PAD, left - 2 * PAD, p.font(p.text_size() - 1)
        line = small.metrics("linespace")
        y = self._lay_floors(x, top + 2, wide, small, zones)
        hint = wrap(L.tr(self.hint_text), small.measure, wide)
        low = h - PAD - len(hint) * line
        self.hint = (x, low, hint)
        self.at["legend"] = (x, low - line - 5, wide, line)
        self.at["bar"] = (x, low - line - 12 - BAR_H, wide, BAR_H)
        self.at["map"] = (x, y, wide, max(LEAST_MAP, self.at["bar"][1] - 6 - y))
        self.at["list"], self.at["window"] = (left, top, list_w, h - top), (w, h)
        p.row_zones, p.tips = zones, tips
        return w, h

    def _lay_floors(self, x, y, wide, font, zones):
        """The floors' names over the map; on the right what the map follows, or the way back to it."""
        p, f, self.floors = self.popup, self.follower, []
        high, left = font.metrics("linespace") + CHIP, x
        for m in f.way.maps + ([f.elsewhere] if f.elsewhere else []):
            label = "This Floor" if m == f.elsewhere else f.guide.label(m)
            w = font.measure(L.tr(label)) + 16
            if left > x and left + w > x + wide:
                left, y = x, y + high + 3
            self.floors.append((f"floor:{m}", left, y, w, high, label, m == self.floor, m == f.standing))
            zones[f"floor:{m}"] = (left, y, left + w, y + high)
            left += w + 4
        self.back = None
        if self.picked is not None or self.floor_picked is not None:
            text = L.tr("Return to My Step")
            w = font.measure(text) + 16
            if left + w > x + wide:
                y += high + 3
            self.back = (x + wide - w, y, w, high, text)
            zones["follow"] = (x + wide - w, y, x + wide, y + high)
        return y + high + 5

    def paint(self, c, w, h, unlocked):
        p = self.popup
        if not unlocked:
            c.create_rectangle(0, 0, w - 1, h - 1, fill=COLORS["bg"], outline=COLORS["border"])
        if p.view == SMALL:
            return self._paint_small(c, w, h)
        left, top, list_w, high = self.at["list"]
        column = Column(c, left, top)
        p.paint_items(column, p.drawn, list_w, high)
        p.paint_scrollbar(column, list_w, high)
        if p.scroll:                                       # (what is scrolled out of the column, under the tabs)
            c.create_rectangle(1, 0, w - 2, top - 2, fill=COLORS["bg"], outline="")
        p.paint_items(c, self.strip, w, top)
        c.create_line(left, top + 2, left, h - PAD, fill=COLORS["border"])
        small, bold = p.font(p.text_size() - 1), p.font(p.text_size() - 1, True)
        for name, x, y, cw, ch, label, on, mine in self.floors:
            c.create_rectangle(x, y, x + cw, y + ch, fill=LIT_BG if on else HOVER_BG if p.hover == name else COLORS["bg"],
                               outline=LIT if on else COLORS["border"])
            c.create_text(x + cw / 2, y + ch / 2, text=label, font=small,
                          fill=COLORS["text"] if on or p.hover == name else COLORS["head"])
            if mine and not on:                            # (the floor you are on)
                c.create_oval(x + cw - 5, y + 2, x + cw - 1, y + 6, fill=MV.YOU, outline="")
        if self.back is not None:
            x, y, cw, ch, text = self.back
            c.create_rectangle(x, y, x + cw, y + ch, outline=NOW, fill=HOVER_BG if p.hover == "follow" else COLORS["bg"])
            c.create_text(x + cw / 2, y + ch / 2, text=text, font=small, fill=NOW)
        self.paint_map(c, *self.at["map"], bold)
        self._paint_bar(c, *self.at["bar"])
        self._paint_legend(c, *self.at["legend"], small)
        x, y, lines = self.hint
        for n, line in enumerate(lines):
            c.create_text(x, y + n * small.metrics("linespace"), text=line, fill=COLORS["faint"], font=small, anchor="nw")

    def _paint_bar(self, c, x, y, w, h):
        """The fight in your room: which wave it is and how many are left."""
        from ..overlays.enemies_left import sentence
        p, state, mid = self.popup, self.state, y + h / 2
        big, normal = p.font(p.text_size() + 2, True), p.font(p.text_size())
        c.create_rectangle(x, y, x + w - 1, y + h - 1, fill=HOVER_BG, outline=COLORS["border"])
        if state is None or state.kind != "fight":
            text, color = ("There are no enemies near you.", "faint") if state is None else sentence(state)
            c.create_text(x + 10, mid, text=text, fill=COLORS[color], font=normal, anchor="w")
            return
        at = x + 10
        waves = state.waves is not None and state.waves > 1
        for text, color in ((L.tr(f"Wave {state.wave} of {state.waves}") if waves else state.label, "text"),
                            (L.tr(f"{state.left} of {state.of} left"), "low" if state.optional else "blink")):
            text = p.fit(text, big, max(40, w * 0.42))
            c.create_text(at, mid, text=text, fill=COLORS[color], font=big, anchor="w")
            at += big.measure(text) + 14
        if x + w - 12 - at > 40:
            c.create_rectangle(at, mid - 5, x + w - 12, mid + 5, fill=COLORS["bar_bg"], outline="")
            share = 1 - state.left / max(state.left, state.of, 1)
            if share > 0:
                c.create_rectangle(at, mid - 5, at + (x + w - 12 - at) * share, mid + 5, fill=COLORS["ready"], outline="")

    def legend(self):
        """[(colour, a square?, what it stands for)] under the map."""
        friends = [(MV.ALLY, False, "Ally")] if self.here is not None and self.here.rooms.allies else []
        return [(COLORS["blink"], False, "Enemy"), *friends, (COLORS["ready"], False, "Cleared"),
                (NOW, False, "This step"), (MV.DOOR, True, "Door")]

    def credit(self):
        return "Guide and map: BABEL by Rubito"

    def _paint_legend(self, c, x, y, w, h, font):
        mid, r = y + h / 2, 4
        credit = L.tr(self.credit())
        c.create_text(x + w, mid, text=credit, fill=COLORS["head"], font=font, anchor="e")
        right = x + w - font.measure(credit) - 10
        for color, square, text in self.legend():
            text = L.tr(text)
            if x + 2 * r + 5 + font.measure(text) > right:
                return
            (c.create_rectangle if square else c.create_oval)(x, mid - r, x + 2 * r, mid + r, fill=color, outline="")
            c.create_text(x + 2 * r + 5, mid, text=text, fill=COLORS["head"], font=font, anchor="w")
            x += 2 * r + font.measure(text) + 18

    # ------------------------------------------------------------ the map

    def paint_map(self, c, x, y, w, h, font, labels=True):
        """The map of the floor shown, with the step's places, the enemies and you."""
        file, mine = self.shown_map()
        outline = ST.outline(file) if file else None
        c.create_rectangle(x, y, x + w - 1, y + h - 1, fill=MA.GROUND_HEX, outline=COLORS["border"])
        self.map_marks = []
        rooms = self.here.rooms if self.here is not None and mine else None
        if outline is None:
            return self.no_map(c, x, y, w, h, font)
        view = MA.View(self.box(outline, rooms.me if rooms is not None else None), w, h, pad=16)
        image = MA.maps(self.app).get(file, view, [q for p in self.places() for q in p.at], self.wait)
        if image is not None:
            c.create_image(x, y, image=image, anchor="nw")
        else:
            c.create_text(x + w / 2, y + h / 2, text="Loading the map…", fill=COLORS["faint"], font=font)
        foes = rooms.foes() if rooms is not None else []
        fighting = {p.place.key for p in rooms.packs.values() if p.place is not None and p.left} if rooms is not None else ()
        me = view.at(*rooms.me) if rooms is not None and rooms.me is not None else None
        friends = {place.key: foe for foe, place in rooms.allies.values()} if rooms is not None else {}
        for m in self.marks(view, outline, font, labels):
            if m.place.key in friends:                     # (shown where it is now, below)
                continue
            self.map_marks.append((m, x + m.x, y + m.y))
            if not (m.look == "pack" and m.place.key in fighting):
                MV.mark(c, m.look, m.badge, x + m.x, y + m.y, m.r, self.popup.font(max(6, font.cget("size") - 1), True))
            if m.label_at is not None:
                MV.said(c, x + m.label_at[0], y + m.label_at[1], m.label,
                        MV.YOU if m.look == "start" else NOW, font)
        MV.enemies(c, view, x, y, foes)
        MV.allies(c, view, x, y, friends.values())         # (named in the legend: a label would cover others)
        if me is not None:
            MV.you(c, view, x, y, rooms.me, rooms.heading, 1.15, label="You" if labels else None, font=font)

    def box(self, outline, me):
        """The part of the map that is shown: all of it."""
        return outline.box

    def no_map(self, c, x, y, w, h, font):
        """The floor shown has no map."""

    def places(self):
        """The places the guide knows on the floor shown."""
        return self.follower.guide.on.get(self.floor, ())

    def marks(self, view, outline, font, labels):
        """[Mark] of the places on the floor shown that this way through the dungeon goes by."""
        f, shown, floor = self.follower, self.step, self.floor
        key = (floor, view.key(), f.way_n, shown, frozenset(f.beaten), labels, L.current())
        if self.marks_kept is not None and self.marks_kept[0] == key:
            return self.marks_kept[1]
        out, steps = [], f.way.steps
        for place in self.places():
            mine = [i for i, s in enumerate(steps) if place.key in s.show]
            if not mine:
                continue
            lit = shown in mine
            must = next((i for i in mine if not steps[i].optional), None)
            badge = "+" if must is None else str(f.way.number(shown if lit and not steps[shown].optional else must))
            look = "start" if place.kind == "start" else "done" if place.fight and place.key in f.beaten else \
                None if not lit and not place.fight else "later" if not lit else "pack" if place.fight else \
                "square" if place.kind in SQUARE else "place"
            if look is None:
                continue
            groups = f.guide.groups(place) if place.fight or place.kind == "chest" else [[q] for q in place.at]
            for n, group in enumerate(g for g in groups if g):
                middle = sum(q[0] for q in group) / len(group), sum(q[1] for q in group) / len(group)
                x, y = view.at(*middle)
                label = None if n else L.tr("Entrance") if look == "start" else place.label if lit else None
                out.append(Mark(look, "!" if look == "pack" else badge, x, y, place, label if labels else None, middle))
        rank = {"later": 0, "done": 1, "square": 2, "start": 3, "place": 4, "pack": 5}
        out.sort(key=lambda m: rank[m.look])
        self._put_labels(out, view, font, outline)
        self.marks_kept = (key, out)
        return out

    @staticmethod
    def _put_labels(marks, view, font, outline):
        """Where each label goes: near its mark (a pack's: over or under its room, where no enemies are), on no
        other mark or label and on as few walls as can be. One with no room for it has none: hovering over
        the mark shows it."""
        line = font.metrics("linespace")
        k, ox, oy = view.k, view.ox, view.oy
        walls = [(a * k + ox, b * k + oy, x * k + ox, y * k + oy) for a, b, x, y in outline.lines + outline.doors]
        taken = [(m.x - m.r, m.y - m.r, m.x + m.r, m.y + m.r) for m in marks]
        for m in sorted((m for m in marks if m.label), key=lambda m: m.look != "pack"):
            half, far, spots = font.measure(m.label) / 2, m.r + 3, []
            if m.look in ("pack", "done"):
                _, y0, _, y1 = outline.room([m.spot], 200)
                spots = [(-1, m.x, view.at(0, y0)[1] - line / 2 - 5), (-1, m.x, view.at(0, y1)[1] + line / 2 + 5)]
            for n in range(4):
                d = far + n * 11
                spots += [(n, m.x, m.y - d - line / 2), (n, m.x, m.y + d + line / 2), (n, m.x + d + half, m.y),
                          (n, m.x - d - half, m.y)]
                spots += [(n + 0.3, m.x + a * half, m.y + b * (d + line / 2)) for b in (-1, 1) for a in (1, -1)]
            best = None
            x0, x1 = min(x for _, x, _ in spots) - half, max(x for _, x, _ in spots) + half
            y0, y1 = min(y for *_, y in spots) - line, max(y for *_, y in spots) + line
            near = [s for s in walls if min(s[0], s[2]) <= x1 and max(s[0], s[2]) >= x0 and
                    min(s[1], s[3]) <= y1 and max(s[1], s[3]) >= y0]
            for n, x, y in spots:
                if best is not None and n >= best[0]:
                    continue                     # (it cannot be better)
                x = max(half + 3, min(view.w - half - 3, x)) if abs(x - m.x) < 1 else x
                box = (x - half, y - line / 2 + 1, x + half, y + line / 2 - 1)
                if box[0] < 2 or box[1] < 2 or box[2] > view.w - 2 or box[3] > view.h - 2 or \
                        any(box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in taken):
                    continue
                cost = n + 1.5 * sum(crosses(box, s) for s in near) + \
                    2 * outline.inside((x - view.ox) / view.k, (y - view.oy) / view.k)
                if best is None or cost < best[0]:
                    best = (cost, x, y, box)
            if best is not None:
                m.label_at = best[1:3]
                taken.append(best[3])

    def note(self):
        """The place on the map the cursor is on: (its name, what it is, "")."""
        p = self.popup
        if not self.map_marks or not p.pointer_on_me():
            return None
        px, py = p.top.winfo_pointerxy()
        px, py = px - p.top.winfo_rootx(), py - p.top.winfo_rooty() - HEAD_H
        near = min(((math.hypot(px - x, py - y), n) for n, (_, x, y) in enumerate(self.map_marks)), default=None)
        if near is None or near[0] > 12:
            return None
        place = self.map_marks[near[1]][0].place
        return place.label, place.tip, ""

    # ------------------------------------------------------------ the small guide

    def _small_lines(self, w):
        """[(line, colour, font)] under the small guide's map."""
        from ..overlays.enemies_left import sentence
        p, state = self.popup, self.state
        step, t = self.follower.way.steps[self.step], p.text_size()
        bold, normal, small = p.font(t, True), p.font(t), p.font(t - 1)
        out = [(ln, "text", bold) for ln in wrap(step.title, bold.measure, w)]
        if state is not None:
            if state.kind == "fight":
                left = L.tr(f"{state.left} left")
                if state.waves is not None and state.waves > 1:
                    left = L.tr(f"Wave {state.wave} of {state.waves}") + "  ·  " + left
                out.append((left, "low" if state.optional else "blink", bold))
            text, color = sentence(state)
            return out + ([(ln, color, normal) for ln in wrap(L.tr(text), normal.measure, w)] if text else [])
        said = wrap(step.text, small.measure, w)
        if len(said) > TEXT_LINES:
            said = said[:TEXT_LINES - 1] + [p.fit(said[TEXT_LINES - 1] + " …", small, w)]
        return out + [(ln, "head", small) for ln in said]

    def _small_size(self):
        p = self.popup
        w = p._setting("guide_small_width", SMALL_W, 200, 500)
        self.at["small map"] = (PAD, PAD, w - 2 * PAD, round((w - 2 * PAD) * SMALL_SHAPE))
        self.lines = self._small_lines(w - 2 * PAD - 4)
        p.drawn, p.row_zones, p.tips, p.scroll_max = [], {}, {}, 0
        return w, self.at["small map"][3] + 2 * PAD + 2 + sum(f.metrics("linespace") + 1 for *_, f in self.lines) + PAD

    def _paint_small(self, c, w, h):
        from ..overlays.enemies_left import paint_room
        p, state = self.popup, self.state
        x, y, mw, mh = self.at["small map"]
        tiny = p.font(max(7, p.text_size() - 1), True)
        self.map_marks = []
        if state is not None and state.kind != "clear":
            paint_room(self.app, c, x, y, mw, mh, state, self.here.rooms, tiny, self.wait)
            c.create_rectangle(x, y, x + mw - 1, y + mh - 1, outline=COLORS["border"])
        else:
            self.paint_map(c, x, y, mw, mh, tiny, labels=False)
        y += mh + 6
        for text, color, font in self.lines:
            c.create_text(x + 2, y, text=text, fill=COLORS[color], font=font, anchor="nw")
            y += font.metrics("linespace") + 1

    # ------------------------------------------------------------ clicks

    def clicked(self, name):
        """A click on something of its own: whether it was."""
        f = self.follower
        if name.startswith("step:"):
            n = int(name[5:])
            self.picked = None if n in (self.picked, f.at) else n
            self.floor_picked = None
        elif name.startswith("floor:"):
            m = name[6:]
            self.floor_picked = None if self.picked is None and m == f.standing else m
        elif name == "follow":
            self.picked = self.floor_picked = None
            self.bring = True
        elif name.startswith("way:"):
            f.choose(int(name[4:]) if name[4:].isdigit() else None)
            self.picked = self.floor_picked = None
            self.popup.opened["ways"] = False
            self.bring = True
        else:
            return False
        return True

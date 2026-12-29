"""The Dungeon Guide over the game: when you enter a dungeon (tracker.py), it opens with what BABEL's
database knows of it (megaten.py) and your own guide for it if you made one (the route, the map,
your bosses and loot, floor by floor).

It shows the map you are on, with you and the enemies still alive, in a large or a small size; three symbols in
the header switch: four arrows (large), a small screen in a big one (small), – (the header alone). For the 85 dungeons BABEL has steps of, it shows those as well and follows you
through them (stepview.py); for the others the lines below (floorview.py). Without a map (a floor the game has
no map file of, your own guide shown from the guide maker) it is only the lines.

The lines are like the quest tracker's: you click them to open or close, in up to three tabs (the last two are
the same for all dungeons):

  Guide   the mechanics as BABEL lays them out (each outcome a line, its numbered steps with
          where and what they need, what breaks it), each boss and enemy with the game's picture
          of it and its affinities in colour (weak green, as extra damage: "Elec +100%"; resists
          yellow, "Fire −50%"; null orange; reflects and absorbs red), your route, map, bosses
          and loot
  Players’ Routes
          the route pictures players made for it (routes.py), each with its caption and who
          made it; a click on one opens it big (viewer.py)
  Drops   the game's own pictures of what drops, with the chance under each (the boss's, the
          enemies', the end chest's, the other chests'); the cursor on one shows its name.
          Macca and Magnetite are left out; every DCM has the same picture (dcm.png).

When it would reach past the bottom of the game window it scrolls (overlays/panel.py).

It folds down to its header (–; how it opens: "guide_open_as"), ‹ › go through your guide's floors, and it goes
away by itself when you leave the dungeon (a room outside the dungeons, other than the one it opened in).
"Don't show for this dungeon again" stops it for that dungeon (Tools, Dungeon Guide, Show them
again).

Like the other overlays it lets the mouse through to the game, except on its lines and buttons,
and is dragged while the overlays are unlocked (its place is kept per character). It only reads
which room your character is in (zones.py); it never clicks anything in the game.
"""
import logging
import math
import time

import os
import tkinter as tk

from .. import i18n as L, megaten as MT, zones as Z
from ..overlays import placing as PL
from ..overlays.floating import COLORS, HEAD_H  # noqa: F401  (HEAD_H: for the tests)
from ..overlays.panel import INDENT, PAD, SCROLL_W, Panel, picture, wrap  # noqa: F401  (wrap: for the tests)
from ..storage import asset
from ..winutil import client_origin_and_size
from . import data as D, floorview as FV, routes as RT, stepview as SV, steps as ST, tracker as TR

log = logging.getLogger("guides")

LOOK_EVERY = 0.5          # seconds between looks at which room your character is in
WIDTH = 330
MAP_MOST_H = 260          # the map's height at most
MOST_ENEMIES = 30
LEFT_OUT = {799, 800}     # Macca and Magnetite: not shown in Drops
DCM_PICTURE = asset(os.path.join("guides", "dcm.png"))    # every DCM's picture in Drops
OPEN_FIRST = {"mech:0", "route", "map", "boss", "own"}      # what's open when the guide opens
HEADER_W = 380            # the header's width with a map; every size is placed by it (GuidePopup.placed)
LEAST_NAME = 40           # a dungeon's name in the header is cut to this many pixels at least
# With a map: how it opens (the first is the default)
OPENS = {"header": "Header only", "small": "Small guide", "large": "Large guide"}
STEP_TEXT = INDENT + 20   # where a step's Where / Needs line up (under its text)
# The header's symbols, by what they show: (the title, what it says) while the cursor is on one
SYMBOL_NOTES = {"large": (OPENS["large"], "Shows the map with all steps, enemies, and drops."),
                "small": (OPENS["small"], "Shows the map of your room and the current step."),
                "fold": (OPENS["header"], "Shows only the header.")}


def large_symbol(c, x, y, color):
    """Four arrows, one to each corner."""
    for sx in (-1, 1):
        for sy in (-1, 1):
            def at(dx, dy):                      # (from the middle, which lies between two pixels)
                return x + (8 + dx if sx > 0 else 9 - dx), y + (8 + dy if sy > 0 else 9 - dy)
            _dots(c, color, [at(5, 5), at(4, 5), at(3, 5), at(5, 4), at(5, 3), at(4, 4), at(3, 3), at(2, 2)])


def small_symbol(c, x, y, color):
    """A big screen with a small one in its corner."""
    for x0, y0, x1, y1 in ((4, 4, 14, 5), (3, 5, 4, 13), (14, 5, 15, 8), (4, 13, 8, 14), (9, 9, 15, 14)):
        c.create_rectangle(x + x0, y + y0, x + x1, y + y1, fill=color, outline="")


def _dots(c, color, dots):
    for px, py in dots:
        c.create_rectangle(px, py, px + 1, py + 1, fill=color, outline="")


def map_scale(w, h, room_w, room_h=MAP_MOST_H):
    """The whole number a map `w` x `h` is thinned by to fit `room_w` x `room_h` (1: as it is)."""
    return max(1, math.ceil(max(w / max(1, room_w), h / max(1, room_h))))


def affinity_lines(aff):
    """[(text, colour key)] of an enemy's affinities: weak, resists, null, reflects and absorbs
    (the colour keys are floating.COLORS': they follow colour-blind mode)."""
    out = []
    if aff["weak"]:
        out.append(("Weak: " + ", ".join(f"{e} +{p}%" for e, p in aff["weak"]), "weak"))
    if aff["resist"]:
        out.append(("Resists: " + ", ".join(f"{e} −{p}%" for e, p in aff["resist"]), "resist"))
    if aff["null"]:
        out.append(("Null: " + ", ".join(aff["null"]), "null"))
    bad = [f"{label}: " + ", ".join(aff[kind]) for kind, label in (("reflect", "Reflects"), ("absorb", "Absorbs"))
           if aff[kind]]
    if bad:
        out.append(("  ·  ".join(bad), "absorb"))
    return out


def drop_groups(place):
    """[(title, [drop])] for the Drops tab: each boss's, the enemies' (each item once, at its best
    chance), the end chest, the other chests and the rewards; Macca and Magnetite left out."""
    def kept(drops):
        return [d for d in drops if d.get("id") not in LEFT_OUT]

    def best_first(drops):
        return sorted(drops, key=lambda d: -(d.get("rate") or 0))

    groups = []
    for boss in place.get("bosses") or ():
        if kept(boss["drops"]):
            groups.append((f"Boss drops  ·  {boss['name']}", best_first(kept(boss["drops"]))))
    seen = {}
    for e in place.get("enemies") or ():
        for d in kept(e["drops"]):
            k = d.get("id") or d["name"]
            if k not in seen or (d.get("rate") or 0) > (seen[k].get("rate") or 0):
                seen[k] = d
    if seen:
        groups.append(((f"Enemy drops  ·  {len(seen)} items" if len(seen) != 1 else
                        f"Enemy drops  ·  {len(seen)} item"), best_first(seen.values())))
    for key, title in (("chest", "End chest"), ("chests", "Other chests"), ("rewards", "Rewards")):
        drops = kept(place.get(key) or ())
        if drops:
            groups.append(((f"{title}  ·  {len(drops)} items" if len(drops) != 1 else
                            f"{title}  ·  {len(drops)} item"), drops))
    return groups


class GuidePopup(Panel):
    title = "CLEAR-B Overlay: dungeon guide"
    anchor = (0.5, 0.0)            # top centre
    kind = "guide"
    position_key = "guide_position"
    default = (-385, 90)           # left of the target frame, which the header and the small guide leave free
    steps, view = None, SV.LARGE   # with a map: its stepview.StepView or floorview.FloorView, and its size
    width_key, text_key = "guide_width", "guide_text"
    default_width = WIDTH
    folded_width = 300

    def __init__(self, overlay):
        super().__init__(overlay)
        self.what = None            # {"own": your guide or None, "room": the room's name}
        self.key = None             # the dungeon's key (data.key)
        self.floor = 0              # your guide's floor shown
        self.mode = None            # "open", or None (closed)
        self.place = self.mech = None
        self.opened = {}            # {line key: open?}, clicked since it opened
        self.look_at = 0.0
        self.maps = {}
        self.zone = None            # the room your character is in (look())
        self.opened_in = None       # the room it opened in
        self.routes = []            # the dungeon's route pictures (routes.py)
        self.thumbs = {}            # {(file, scale): Tk image}
        self.dcm = None             # the DCM picture (Tk image), read once

    @property
    def stepped(self):
        """Whether the guide has steps (its parts are tabs of their own then)."""
        return self.steps is not None and self.steps.has_steps

    @property
    def small(self):
        return self.steps is not None and self.view == SV.SMALL

    # ------------------------------------------------------------ its place: one for every size

    def placed(self, offset, w, h, cw, ch):
        """Its top left corner stays where the header's is, however large it is. Only a size that would reach out
        of the game window moves, as far as it has to (not one whose header was dragged out of it)."""
        x, y = PL.anchored_xy(self.anchor, offset, HEADER_W, HEAD_H, cw, ch)
        by_hand = tuple(offset) != tuple(self.default)
        if 0 <= x <= cw - HEADER_W or not by_hand:
            x = max(0, min(x, cw - w))
        if 0 <= y <= ch - HEAD_H or not by_hand:
            y = max(0, min(y, ch - h))
        return x, y

    def offset_at(self, x, y, w, h, cw, ch):
        return PL.anchored_offset(self.anchor, x, y, HEADER_W, HEAD_H, cw, ch)

    # ------------------------------------------------------------ what it shows

    @property
    def guide(self):
        return (self.what or {}).get("own")

    def enabled(self):
        return bool(self.app.settings.get("dungeon_guide", True))

    def has_content(self):
        return self.what is not None and self.mode is not None

    def open(self, what, floor=0):
        """Show the guide `what` ({"own", "room"}; a guide of yours alone: {"own": it}) at `floor`.
        A new dungeon's guide comes folded to its header, pulsing (Panel.pulse) until you open it; one with
        maps the way you want it (OPENS)."""
        alone = "own" not in what
        if alone:
            what = {"own": what, "room": what.get("dungeon")}
        was = self.key if self.mode else None
        self.what, self.mode = what, "open"
        own = what.get("own")
        room = what.get("room") or (own or {}).get("dungeon")
        self.place, self.mech = MT.place(room), MT.mechanics(room)
        if self.place and self.place.get("kind") != "Dungeon":
            self.place = None
        self.key = D.key(own["dungeon"] if own else (self.place or {}).get("name") or room)
        file = what.get("file")
        with_maps = ST.guide_of(room, what.get("others") or (), file)
        if self.key != was:             # a new dungeon (another floor: as it was)
            how = self.app.settings.get("guide_open_as", "header") if with_maps or FV.has_map(file) else "header"
            self.view = SV.SMALL if how == "small" else SV.LARGE
            self.folded = how == "header"
            self.pulse_until = 0.0
            if self.folded:
                self.pulse()
            self.steps = None
        if with_maps is not None:
            if self.steps is None or not self.steps.has_steps or self.steps.name != with_maps.name:
                self.steps = SV.StepView(self, with_maps, room)
        elif self.steps is None or self.steps.has_steps or self.steps.name != self.name():
            self.steps = FV.FloorView(self, self.name(), file) if FV.has_map(file) else None
        self.folded_width = HEADER_W if self.steps else GuidePopup.folded_width
        self.routes = RT.pictures_for((self.place or {}).get("name") or (own or {}).get("dungeon") or room)
        self.floor = max(0, min(floor or 0, len(own["floors"]) - 1)) if own else 0
        if self.steps is None or self.key != was:
            self.opened, self.tab = {}, None
        if self.steps is not None and alone:
            self.tab = "notes" if self.steps.has_steps else "guide"
            self.view, self.folded = SV.LARGE, False                         # (the editor's Show Guide)
        self.opened_in = self.zone
        log.info("%s: dungeon guide %s (floor %s)", self.overlay.client.label(), self.name(), self.floor + 1)
        self.redraw()

    def close_guide(self):
        self.mode = None
        self.hide()

    def name(self):
        if self.guide:
            return self.guide["dungeon"]
        name = (self.place or {}).get("name") or (self.what or {}).get("room") or "Dungeon"
        return Z.HIDDEN_DUNGEON if Z.hidden_name(name) else name

    def look(self):
        """Every LOOK_EVERY seconds: which room is your character in? A guide to show there opens."""
        now = time.monotonic()
        if now - self.look_at < LOOK_EVERY or not self.enabled():
            return
        self.look_at = now
        app, client = self.app, self.overlay.client
        tracker = getattr(app, "guide_tracker", None)
        if tracker is None:
            return
        try:
            zone = int(client.reads.zone())
        except Exception:
            return                          # (a loading screen, logged out: next time)
        self.zone = zone
        if self.mode and zone != self.opened_in and (Z.area(zone) or Z.DUNGEON_FROM) < Z.DUNGEON_FROM:
            log.info("%s: left the dungeon: dungeon guide closed", client.label())
            self.close_guide()              # (out of the dungeons: no × needed)
        names = getattr(app, "zone_names", None)
        name = self.full_name(zone, Z.room_name(names, client.pid, zone))
        hidden = set(app.settings.get("guide_hidden") or ())
        others = Z.other_names(app, zone) if name else ()
        dungeon = (Z.area(zone) or 0) >= Z.DUNGEON_FROM
        file = names.file(client.pid, zone) if dungeon and hasattr(names, "file") else None
        mapped = FV.has_map(file)
        rooms = getattr(getattr(client, "_here", None), "rooms", None)
        said = tracker.feed(client.pid, zone, name, getattr(app, "guides", None) or {}, now, hidden, others, file,
                            mapped and rooms is not None and rooms.zone == zone and bool(rooms.packs))
        if said:
            _, what, floor = said
            self.open({**what, "others": others, "file": file}, floor)
        elif mapped and self.mode and self.steps is None and self.zone_of_it(zone):
            self.steps = FV.FloorView(self, self.name(), file)     # (it opened on a floor without a map)
            self.folded_width = HEADER_W
            self.redraw()

    def zone_of_it(self, zone):
        """Whether `zone` is on the map the guide opened on."""
        return self.opened_in is not None and self.opened_in // 100 == zone // 100

    def full_name(self, zone, room):
        """The room's dungeon with its difficulty: the room table says "Nakano Underground Ruins",
        the game's 'You have entered' line "Nakano Underground Ruins (Bronze)" (zones.Entered);
        kept per map (zones.Rooms) for when that line has scrolled away."""
        if not room or (Z.area(zone) or 0) < Z.DUNGEON_FROM:
            return room
        return Z.place_name(self.app, self.overlay.client, zone, room)

    # ------------------------------------------------------------ its lines

    def head_text(self):
        if not self.has_content():
            return "DUNGEON GUIDE"
        if self.steps is not None:
            return self.steps.head_text()
        text = "DUNGEON  ·  " + self.name()
        if self.guide and (len(self.guide["floors"]) > 1 or self.folded):
            text += "  ·  " + self.guide["floors"][self.floor]["name"]
        return text

    def fit_head(self, name, room):
        """The title in `room` pixels: "DUNGEON GUIDE" goes first, then the end of the dungeon's name. The step
        after it stays."""
        font = self.head_font()
        _, dungeon, rest = name.partition(self.name())
        if font.measure(name) <= room or not dungeon:
            return super().fit_head(name, room)
        left = room - font.measure(rest)
        return super().fit_head(dungeon + rest, room) if left < LEAST_NAME else self.fit(dungeon, font, left) + rest

    def head_buttons(self):
        """The two other ways to show it, always in the same order; without a map there is no small one."""
        now = "fold" if self.folded else "small" if self.small else "large"
        ways = [("fold", "–"), ("small", small_symbol), ("large", large_symbol)]
        out = [way for way in ways if way[0] != now and (way[0] != "small" or self.steps is not None)]
        if not self.folded and self.guide and len(self.guide["floors"]) > 1 and \
                (self.steps is None or not self.small and self.shown_tab() in ("notes", "guide")):
            out += [("next", "›"), ("prev", "‹")]
        return out

    def is_open(self, key):
        return self.opened.get(key, key in OPEN_FIRST or key.split(":")[0] in OPEN_FIRST or
                               self.stepped and key in ("enemies", "loot"))

    def row(self, key, text, right="", image=None):
        return ("row", key, text, right, self.is_open(key), "", image)

    def tabs(self):
        routes = [("routes", "Players’ Routes")] if self.routes else []
        drops = [("drops", "Drops")] if self.place and drop_groups(self.place) else []
        if not self.stepped:
            return [("guide", "Guide")] + routes + drops
        enemies = [("enemies", "Enemies")] if (self.place or {}).get("bosses") or (self.place or {}).get("enemies") else []
        return [("steps", "Steps")] + enemies + drops + routes + ([("notes", "Your Notes")] if self.guide else [])

    def build(self):
        tab = self.shown_tab()
        items = (self.drops_items() if tab == "drops" else self.routes_items() if tab == "routes"
                 else self.steps.items() if tab == "steps" else self.guide_items(tab))
        items.append(("gap", 4))
        if self.place or self.mech:
            items.append(("text", ("From BABEL’s database (public-server data; details may differ from the live "
                                   "game)."),
                          COLORS["faint"], 0, "small"))
        items.append(("link", "never", "Don’t Show for This Dungeon Again"))
        return items

    def guide_items(self, tab="guide"):
        """The Guide tab; of a dungeon with steps its parts, the "enemies" tab and the "notes" (your guide)."""
        items, faint, text = [], COLORS["faint"], COLORS["text"]
        own = self.guide if tab != "enemies" else None
        floor = own["floors"][self.floor] if own else None
        p = self.place if tab != "notes" else None
        about = []
        if p:
            about += [f"Lv {p['levels']}" if p.get("levels") else "", f"{p['areas']} areas" if p.get("areas") else ""]
        if own:
            about += [f"Lv {own['level']}" if own["level"] and not p else "", f"Party {own['party']}" if own["party"] else "",
                      f"Floor {self.floor + 1} of {len(own['floors'])}" if len(own["floors"]) > 1 else ""]
        about = "  ·  ".join(a for a in about if a)
        if about:
            items.append(("text", about, faint, 0, "small"))
        for i, outcome in enumerate(self.mech or ()):
            steps = outcome.get("steps") or ()
            key = f"mech:{i}"
            title = outcome.get("result") or "Mechanics"
            items.append(self.row(key, title, (f"{len(steps)} steps" if len(steps) != 1 else
                                               f"{len(steps)} step")))
            if not self.is_open(key):
                continue
            for n, step in enumerate(steps, 1):
                items.append(("step", n, step.get("do") or "", INDENT))
                if step.get("where"):
                    items.append(("kv", "Where", step["where"], text, STEP_TEXT))
                if step.get("needs"):
                    items.append(("kv", "Needs", step["needs"], text, STEP_TEXT))
            if outcome.get("fails") and outcome["fails"] != "None known.":
                items.append(("kv", "Warning", outcome["fails"], COLORS["null"], INDENT))
            items.append(("gap", 3))
        if floor and floor["route"]:
            items.append(self.row("route", "Your route"))
            if self.is_open("route"):
                for n, step in enumerate(floor["route"], 1):
                    items.append(("step", n, step, INDENT))
        if floor and floor.get("map"):
            items.append(self.row("map", "Map"))
            if self.is_open("map"):
                image, k = self.map_image(floor)
                if image is not None:
                    items.append(("image", image, floor["map"]["marks"], k))
        for i, boss in enumerate((p or {}).get("bosses") or ()):
            key = f"boss:{i}"
            items.append(self.row(key, "Boss: " + boss["name"], f"Lv {boss['level']}" if boss.get("level") else "",
                                  self.demon_picture(boss, self.icon_size() - 6)))
            if self.is_open(key):
                for line, color in affinity_lines(boss["aff"]):
                    items.append(("text", line, COLORS[color], INDENT, ""))
                extra = [f"HP {boss['hp']:,}" if boss.get("hp") else "", boss.get("where") or ""]
                extra = "  ·  ".join(e for e in extra if e)
                if extra:
                    items.append(("text", extra, faint, INDENT, "small"))
        for i, boss in enumerate((floor or {}).get("bosses") or ()):
            key = f"own:{i}"
            items.append(self.row(key, "Boss: " + (boss["name"] or "(your notes)")))
            if self.is_open(key):
                if boss["weak"]:
                    items.append(("text", "Weak: " + ", ".join(boss["weak"]), COLORS["weak"], INDENT, ""))
                if boss["watch"]:
                    items.append(("text", boss["watch"], text, INDENT, ""))
        if p and p["enemies"]:
            items.append(self.row("enemies", "Enemies", str(len(p["enemies"]))))
            if self.is_open("enemies"):
                size = self.font(self.text_size() - 1).metrics("linespace") + 4
                for e in p["enemies"][:MOST_ENEMIES]:
                    words = [(f"{e['name']}  Lv {e['level']}", text)]
                    for line, color in affinity_lines(e["aff"]):
                        words += [("  ·  ", faint), (line, COLORS[color])]
                    items.append(("pic", self.demon_picture(e, size), words, text, INDENT, "small"))
        if floor and floor["loot"]:
            items.append(self.row("loot", "Your loot", str(len(floor["loot"]))))
            if self.is_open("loot"):
                items.append(("text", "  ·  ".join(floor["loot"]), text, INDENT, "small"))
        if not items or items == [("text", about, faint, 0, "small")]:
            items.append(("text", "There is no guide for this dungeon yet. The map shows your position and the enemies "
                                  "that are still alive." if self.steps is not None else
                          "No information is available for this dungeon yet.", faint, 0, ""))
        return items

    def drops_items(self):
        """The Drops tab: the game's pictures of the items, their chance under each."""
        items = []
        icon = getattr(self.app, "item_icon", None)
        size = self.icon_size() - 4
        for title, drops in drop_groups(self.place or {}):
            items.append(("text", title, COLORS["head"], 0, "small"))
            cells = []
            for d in drops:
                image = self.drop_picture(d, size, icon)
                most = f"  (up to {d['max']:,})" if d.get("max") else ""
                cells.append((image, MT.rate_text(d.get("rate")), (d["name"], f"{MT.rate_text(d.get('rate'))} chance{most}")))
            items.append(("icons", cells, 2))
            items.append(("gap", 2))
        if not items:
            items.append(("text", "No drops are recorded for this dungeon.", COLORS["faint"], 0, ""))
        items.append(("text", "Hover over a picture to see its name.", COLORS["faint"], 0, "small"))
        return items

    def routes_items(self):
        """The Routes tab: each picture with its caption, who made it above each run of theirs."""
        items, by = [], None
        room = self.col_w - 2 * PAD - INDENT - SCROLL_W - 2
        for i, r in enumerate(self.routes):
            if r["by"] != by:
                by = r["by"]
                if by:
                    items.append(("text", "From " + by, COLORS["faint"], 0, "small"))
            items.append(("text", f"{i + 1}. {r['caption']}", COLORS["text"], 0, ""))
            thumb = self.route_thumb(r["file"], room)
            if thumb is not None:
                items.append(("image", thumb, [], 1, f"pic:{i}"))
            items.append(("gap", 2))
        items.append(("text", "Select a picture to enlarge it.", COLORS["faint"], 0, "small"))
        return items

    def route_thumb(self, path, room):
        """The picture at `path` made a whole number smaller to fit `room` wide, or None."""
        try:
            image = tk.PhotoImage(master=self.app.root, file=path) if (path, 0) not in self.thumbs else self.thumbs[(path, 0)]
        except tk.TclError as e:
            log.warning("route picture %s not read: %s", path, e)
            return None
        self.thumbs[(path, 0)] = image
        k = max(1, math.ceil(image.width() / max(1, room)))
        if (path, k) not in self.thumbs:
            small = image
            if k > 1:
                small = tk.PhotoImage(master=self.app.root)
                small.tk.call(small, "copy", image, "-subsample", k, k)
            self.thumbs[(path, k)] = small
        return self.thumbs[(path, k)]

    def demon_picture(self, enemy, size):
        """The game's picture of an enemy (its icon, from the game folder), or None."""
        pictures = getattr(self.app, "game_picture", None)
        if pictures is None or not enemy.get("icon"):
            return None
        try:
            return pictures(enemy["icon"], size)
        except Exception as e:
            log.debug("no picture for %s: %s", enemy.get("name"), e)
            return None

    def drop_picture(self, d, size, icon=None):
        """An item's picture: the DCM picture for every DCM, else the game's (by its item ID, else
        by the name of its icon); None if there's none."""
        if str(d.get("name", "")).startswith("DCM"):
            if self.dcm is None:
                try:
                    self.dcm = tk.PhotoImage(master=self.app.root, file=DCM_PICTURE)
                except tk.TclError as e:
                    log.warning("the DCM picture can't be read: %s", e)
                    self.dcm = False
            icons = getattr(self.app, "icons", None)
            if self.dcm and icons is not None:
                return icons.sized(self.dcm, size)
            if self.dcm:
                k = max(1, math.ceil(self.dcm.width() / size))
                key = ("dcm", k)
                if key not in self.thumbs:
                    small = tk.PhotoImage(master=self.app.root)
                    small.tk.call(small, "copy", self.dcm, "-subsample", k, k)
                    self.thumbs[key] = small
                return self.thumbs[key]
            return None
        image = None
        try:
            if icon is not None and d.get("id"):
                image = icon(d["id"], size)
            if image is None and d.get("icon") and getattr(self.app, "game_picture", None):
                image = self.app.game_picture(d["icon"], size)
        except Exception as e:
            log.debug("no picture for item %s: %s", d.get("id"), e)
        return image

    def map_image(self, floor):
        m = floor["map"]
        k = map_scale(m["w"], m["h"], self.col_w - 2 * 6 - INDENT)
        key = (self.key, self.floor, len(m["png"]), k)
        if key not in self.maps:
            if len(self.maps) > 8:
                self.maps.clear()
            self.maps[key] = picture(self.app.root, m["png"], k)
        return self.maps[key], k

    # ------------------------------------------------------------ large, small, or as wide as the lists

    @property
    def col_w(self):
        """The width the tabs' lines have (the large guide gives them a column)."""
        return self.__dict__.get("_col_w") if self.steps is not None and self.__dict__.get("_col_w") else self.width

    @col_w.setter
    def col_w(self, width):
        self.__dict__["_col_w"] = width

    def size(self):
        if self.steps is None or self.folded or not self.has_content():
            return super().size()
        return self.steps.size(time.monotonic())

    def across(self):
        """The game window's width (None: not known), less a little."""
        try:
            return client_origin_and_size(self.overlay.client.hwnd)[2] - 8
        except Exception:
            return None

    def paint(self, c, w, h):
        if self.steps is None or self.folded or not self.has_content():
            return super().paint(c, w, h)
        self.steps.paint(c, w, h, self.overlay.unlocked)

    def note(self):
        if self.hover in SYMBOL_NOTES:
            return (*SYMBOL_NOTES[self.hover], "")
        if self.steps is None or self.folded:
            return super().note()
        return super().note() or self.steps.note()

    # ------------------------------------------------------------ clicks

    def toggled(self, key):
        self.opened[key] = not self.is_open(key)

    def clicked(self, name):
        if name in ("large", "small"):
            self.folded, self.pulse_until = False, 0.0
            self.view = SV.SMALL if name == "small" else SV.LARGE
            if self.steps is not None:
                self.steps.bring = True
            self.redraw()
        elif self.steps is not None and self.steps.clicked(name):
            self.redraw()
        elif name.startswith("pic:") and name[4:].isdigit() and int(name[4:]) < len(self.routes):
            from .viewer import Viewer
            Viewer(self.overlay, self.routes, int(name[4:]))
        elif name in ("prev", "next") and self.guide:
            self.floor = (self.floor + (1 if name == "next" else -1)) % len(self.guide["floors"])
            self.redraw()
        elif name == "never":
            hidden = list(self.app.settings.get("guide_hidden") or [])
            if self.key not in hidden:
                hidden.append(self.key)
            self.app.settings["guide_hidden"] = hidden
            self.app.save_settings()
            log.info("dungeon guide: %s won't show again", self.name())
            self.close_guide()


lookup = TR.lookup

"""The Dungeon Guide over the game: when you enter a dungeon (tracker.py), it opens with what BABEL's
database knows of it (megaten.py) and your own guide for it if you made one (the route, the map,
your bosses and loot, floor by floor). It looks like the quest tracker: lines you click to open
or close, in up to three tabs:

  Guide   the mechanics as BABEL lays them out (each outcome a line, its numbered steps with
          where and what they need, what breaks it), each boss and enemy with the game's picture
          of it and its affinities in colour (weak green, as extra damage: "Elec +100%"; resists
          yellow, "Fire −50%"; null orange; reflects and absorbs red), your route, map, bosses
          and loot
  Routes  the route pictures players made for it (routes.py), each with its caption and who
          made it; a click on one opens it big (viewer.py)
  Drops   the game's own pictures of what drops, with the chance under each (the boss's, the
          enemies', the end chest's, the other chests'); the cursor on one shows its name.
          Macca and Magnetite are left out; every DCM has the same picture (dcm.png).

When it would reach past the bottom of the game window it scrolls (overlays/panel.py).

It folds down to its header (–), ‹ › go through your guide's floors, and it goes away by itself
when you leave the dungeon (a room outside the dungeons, other than the one it opened in).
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

from .. import megaten as MT, zones as Z
from ..overlays.floating import COLORS, HEAD_H  # noqa: F401  (HEAD_H: for the tests)
from ..overlays.panel import INDENT, PAD, SCROLL_W, Panel, picture, wrap  # noqa: F401  (wrap: for the tests)
from ..storage import asset
from . import data as D, routes as RT, tracker as TR

log = logging.getLogger("guides")

LOOK_EVERY = 0.5          # seconds between looks at which room your character is in
WIDTH = 330
MAP_MOST_H = 260          # the map's height at most
MOST_ENEMIES = 30
LEFT_OUT = {799, 800}     # Macca and Magnetite: not shown in Drops
DCM_PICTURE = asset(os.path.join("guides", "dcm.png"))    # every DCM's picture in Drops
OPEN_FIRST = {"mech:0", "route", "map", "boss", "own"}      # what's open when the guide opens
STEP_TEXT = INDENT + 20   # where a step's Where / Needs line up (under its text)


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
    position_key = "guide_position"
    anchor = (0.5, 0.0)            # top centre
    default = (0, 90)
    kind = "guide"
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
        A new dungeon's guide comes folded to its header, pulsing (Panel.pulse) until you open it."""
        if "own" not in what:
            what = {"own": what, "room": what.get("dungeon")}
        was = self.key if self.mode else None
        self.what, self.mode = what, "open"
        own = what.get("own")
        room = what.get("room") or (own or {}).get("dungeon")
        self.place, self.mech = MT.place(room), MT.mechanics(room)
        if self.place and self.place.get("kind") != "Dungeon":
            self.place = None
        self.key = D.key(own["dungeon"] if own else (self.place or {}).get("name") or room)
        if self.key != was:             # a new dungeon: folded, its header pulsing (another floor: as it was)
            self.folded = True
            self.pulse()
        self.routes = RT.pictures_for((self.place or {}).get("name") or (own or {}).get("dungeon") or room)
        self.floor = max(0, min(floor or 0, len(own["floors"]) - 1)) if own else 0
        self.opened, self.tab, self.opened_in = {}, None, self.zone
        log.info("%s: dungeon guide %s (floor %s)", self.overlay.client.label(), self.name(), self.floor + 1)
        self.redraw()

    def close_guide(self):
        self.mode = None
        self.hide()

    def name(self):
        if self.guide:
            return self.guide["dungeon"]
        return (self.place or {}).get("name") or (self.what or {}).get("room") or "Dungeon"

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
        name = self.full_name(zone, names.of(client.pid, zone) if names is not None else None)
        hidden = set(app.settings.get("guide_hidden") or ())
        others = ()
        if name and (Z.area(zone) or 0) >= Z.DUNGEON_FROM and hasattr(names, "others"):
            rooms = getattr(app, "dungeon_rooms", None)       # (its map's other rooms, with the difficulty)
            others = [Z.full_name(zone, o, rooms.get(zone) if rooms is not None else None) for o in names.others(zone)]
        said = tracker.feed(client.pid, zone, name, getattr(app, "guides", None) or {}, now, hidden, others)
        if said:
            _, what, floor = said
            self.open(what, floor)

    def full_name(self, zone, room):
        """The room's dungeon with its difficulty: the room table says "Nakano Underground Ruins",
        the game's 'You have entered' line "Nakano Underground Ruins (Bronze)" (zones.Entered);
        kept per map (zones.Rooms) for when that line has scrolled away."""
        if not room or (Z.area(zone) or 0) < Z.DUNGEON_FROM:
            return room
        client, rooms = self.overlay.client, getattr(self.app, "dungeon_rooms", None)
        entered = self.__dict__.setdefault("entered", Z.Entered())
        try:
            said = entered.read(client.reads, client.mem)
        except Exception as e:
            log.debug("%s: entered line not read: %s", client.label(), e)
            said = None
        full = Z.full_name(zone, room, said)
        if rooms is not None:
            if full != room:
                rooms.learn(zone, full)
            else:
                full = Z.full_name(zone, room, rooms.get(zone))
        return full

    # ------------------------------------------------------------ its lines

    def head_text(self):
        if not self.has_content():
            return "DUNGEON GUIDE"
        text = "DUNGEON  ·  " + self.name()
        if self.guide and (len(self.guide["floors"]) > 1 or self.folded):
            text += "  ·  " + self.guide["floors"][self.floor]["name"]
        return text

    def head_buttons(self):
        out = super().head_buttons()
        if not self.folded and self.guide and len(self.guide["floors"]) > 1:
            out += [("next", "›"), ("prev", "‹")]
        return out

    def is_open(self, key):
        return self.opened.get(key, key in OPEN_FIRST or key.split(":")[0] in OPEN_FIRST)

    def row(self, key, text, right="", image=None):
        return ("row", key, text, right, self.is_open(key), "", image)

    def tabs(self):
        return ([("guide", "Guide")] + ([("routes", "Routes")] if self.routes else [])
                + ([("drops", "Drops")] if self.place and drop_groups(self.place) else []))

    def build(self):
        tab = self.shown_tab()
        items = (self.drops_items() if tab == "drops" else self.routes_items() if tab == "routes"
                 else self.guide_items())
        items.append(("gap", 4))
        if self.place or self.mech:
            items.append(("text", ("From BABEL’s database (public-server data; details may differ from the live "
                                   "game)."),
                          COLORS["faint"], 0, "small"))
        items.append(("link", "never", "Don’t Show for This Dungeon Again"))
        return items

    def guide_items(self):
        items, faint, text = [], COLORS["faint"], COLORS["text"]
        own = self.guide
        floor = own["floors"][self.floor] if own else None
        p = self.place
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
                items.append(("kv", "Breaks if", outcome["fails"], COLORS["null"], INDENT))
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
            items.append(("text", "No information is available for this dungeon yet.", faint, 0, ""))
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
        room = self.width - 2 * PAD - INDENT - SCROLL_W - 2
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
        k = map_scale(m["w"], m["h"], self.width - 2 * 6 - INDENT)
        key = (self.key, self.floor, len(m["png"]), k)
        if key not in self.maps:
            if len(self.maps) > 8:
                self.maps.clear()
            self.maps[key] = picture(self.app.root, m["png"], k)
        return self.maps[key], k

    # ------------------------------------------------------------ clicks

    def toggled(self, key):
        self.opened[key] = not self.is_open(key)

    def clicked(self, name):
        if name.startswith("pic:") and name[4:].isdigit() and int(name[4:]) < len(self.routes):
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

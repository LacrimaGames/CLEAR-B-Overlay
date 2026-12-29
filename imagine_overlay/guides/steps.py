"""What to do in a dungeon, step by step, and the maps the steps are about: BABEL's guides (assets/megaten:
dungeon-guides.json, guide-maps.json; by Rubito, MIT licence), and where in them your character is. The maps
of the floors BABEL has none of are made from the game's own files (megaten.floor_maps).

A guide (Guide) has floors (one map each), places on them (packs, bosses, doors, chests, ...) and one or
more ways the dungeon can go ("stories": another boss, another way in), each a list of steps. A step names
the places it is about.

The maps are in the game's own coordinates, 20 of its units to one of the map's, with north at the top
(to_map), so where your character stands, and each enemy, can be shown on them as it is.

Follower says which step you are at: from the map you are on, the packs you have beaten (rooms.py) and the
places you come near. No reads and no windows here.
"""
import functools
import logging
import math
import re

from .. import megaten as MT, zones as Z

log = logging.getLogger("guides")

UNIT = 20.0                       # the game's units in one of the map's
PACKS = ("camp", "enemy", "boss")
NEAR = 28.0                       # map units: this near a place, you are at it
TOGETHER = 60.0                   # ... this near each other, two points are in one room
PACK_REACH = 170.0                # ... and an enemy this near a pack's place can be one of the pack
ON_THE_WALL = 14.0                # ... a place this near a wall still counts as inside it
RAYS = 32                         # directions looked in for a room's walls (Outline.room)
STARTS_HERE = 45.0                # ... how near a map's start you are when you come in by it
NUMBERS = {w: n for n, w in enumerate(("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"), 1)}
ONE_AFTER = re.compile(r"\b(?P<n>\w+)(?: \w+)? (?:waves?|packs?)\b(?: of \w+(?: packs)?(?: each)?)?(?:,)? "
                       r"(?:appear )?one after (?:another|the other)", re.I)
WAVES = re.compile(r"\b(?P<n>\w+) waves\b(?! of the)", re.I)
OPENS_NOTHING = re.compile(r"\bopens? nothing\b|\bnothing hangs on it\b|\bno door needs it\b", re.I)
OPENS = re.compile(r"\b(opens?|unlocks?|pulled)\b", re.I)
TURN = re.compile(r"(first|second|third|fourth|fifth|last)(, appears at once)?", re.I)      # the Four Kings
TURNS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "last": 99}
ALLY = re.compile(r"\bfights on your side\b|\byour ally\b", re.I)     # Susano-o in Mound of Masakado


def to_map(x, y):
    """The game's coordinates as a map's."""
    return x / UNIT, -y / UNIT


# ---------------------------------------------------------------- the walls

NUMBER = re.compile(r"[MmLlHhVvZz]|-?\d*\.?\d+(?:e-?\d+)?")


def polygons(path):
    """The outlines of an SVG path of straight lines (M L H V Z): [[(x, y), ...]]."""
    out, line, x, y, x0, y0, command = [], [], 0.0, 0.0, 0.0, 0.0, None
    words = NUMBER.findall(path or "")
    i = 0
    while i < len(words):
        if words[i].isalpha():
            command = words[i]
            i += 1
            if command in "Zz":
                if len(line) > 1:
                    out.append(line + [line[0]] if line[0] != line[-1] else line)
                x, y, line = x0, y0, []
                continue
        if command in "Mm":
            if len(line) > 1:
                out.append(line)
            a, b = float(words[i]), float(words[i + 1])
            i += 2
            x, y = (x + a, y + b) if command == "m" else (a, b)
            x0, y0, line = x, y, [(x, y)]
            command = "l" if command == "m" else "L"
            continue
        if not line:
            line = [(x, y)]
        if command in "Ll":
            a, b = float(words[i]), float(words[i + 1])
            i += 2
            x, y = (x + a, y + b) if command == "l" else (a, b)
        elif command in "Hh":
            x = (x if command == "h" else 0.0) + float(words[i])
            i += 1
        elif command in "Vv":
            y = (y if command == "v" else 0.0) + float(words[i])
            i += 1
        else:
            raise ValueError(f"unknown in a map's outline: {command!r}")
        line.append((x, y))
    if len(line) > 1:
        out.append(line)
    return out


def _segments(lines):
    return [(a[0], a[1], b[0], b[1]) for line in lines for a, b in zip(line, line[1:])]


def _closing(lines):
    """What closes the outlines that end somewhere else than they began: no walls, but floor all the same."""
    return [(*line[-1], *line[0]) for line in lines if len(line) > 2 and line[0] != line[-1]]


def _off(px, py, ax, ay, bx, by):
    """How far (px, py) is from the line between two points."""
    dx, dy = bx - ax, by - ay
    long = dx * dx + dy * dy
    k = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / long)) if long else 0.0
    return math.hypot(px - ax - k * dx, py - ay - k * dy)


def crosses(a, b, s):
    """Whether the way from `a` to `b` goes through segment `s`."""
    ax, ay = a
    bx, by = b
    cx, cy, dx, dy = s

    def side(px, py, qx, qy, rx, ry):
        return (qx - px) * (ry - py) - (qy - py) * (rx - px)
    return (side(ax, ay, bx, by, cx, cy) > 0) != (side(ax, ay, bx, by, dx, dy) > 0) and \
        (side(cx, cy, dx, dy, ax, ay) > 0) != (side(cx, cy, dx, dy, bx, by) > 0)


class Outline:
    """One map's walls and doors."""

    def __init__(self, raw):
        self.box = tuple(raw["box"])
        self.walls, self.gates = polygons(raw["d"]), polygons(raw.get("gates"))
        self.lines, self.doors = _segments(self.walls), _segments(self.gates)
        self.shape = self.lines + _closing(self.walls)        # what is floor lies within these
        self.door_shape = self.doors + _closing(self.gates)
        self.rooms = {}                 # {(points, reach): room()}: asked for again with every step looked at

    def inside(self, x, y):
        """Whether (x, y) is on the floor: an odd number of walls to one side of it. (Rooms whose walls are
        several open lines: to both sides, or both above and below.)"""
        n = sum((y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0) for x0, y0, x1, y1 in self.shape)
        if n % 2 == 1:
            return True
        left = right = above = below = 0
        for x0, y0, x1, y1 in self.lines:
            if (y0 > y) != (y1 > y):
                if x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
                    right += 1
                else:
                    left += 1
            if (x0 > x) != (x1 > x):
                if y < y0 + (x - x0) * (y1 - y0) / (x1 - x0):
                    below += 1
                else:
                    above += 1
        return left % 2 == right % 2 == 1 or above % 2 == below % 2 == 1

    def holds(self, x, y):
        """Whether your character can stand at (x, y): on the floor, or right by a wall."""
        x0, y0, x1, y1 = self.box
        if not (x0 - ON_THE_WALL <= x <= x1 + ON_THE_WALL and y0 - ON_THE_WALL <= y <= y1 + ON_THE_WALL):
            return False
        return self.inside(x, y) or any(_off(x, y, *s) <= ON_THE_WALL for s in self.lines + self.doors)

    def room(self, points, reach=700.0):
        """The box (x0, y0, x1, y1) of the room the points are in: as far as one sees from them, up to
        the walls and doors."""
        key = (tuple(map(tuple, points)), reach)
        if key not in self.rooms:
            self.rooms[key] = self._room(points, reach)
        return self.rooms[key]

    def _room(self, points, reach):
        # (only what is within reach of a point can stop its sight)
        x0, x1 = min(p[0] for p in points) - reach, max(p[0] for p in points) + reach
        y0, y1 = min(p[1] for p in points) - reach, max(p[1] for p in points) + reach
        lines = [s for s in self.lines + self.doors if min(s[0], s[2]) <= x1 and max(s[0], s[2]) >= x0 and
                 min(s[1], s[3]) <= y1 and max(s[1], s[3]) >= y0]
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        for px, py in points:
            for n in range(RAYS):
                dx, dy = math.cos(2 * math.pi * n / RAYS), math.sin(2 * math.pi * n / RAYS)
                far = reach
                for x0, y0, x1, y1 in lines:
                    ex, ey = x1 - x0, y1 - y0
                    d = dx * ey - dy * ex
                    if abs(d) < 1e-9:
                        continue
                    t = ((x0 - px) * ey - (y0 - py) * ex) / d
                    if 1.0 < t < far and -1e-6 <= ((x0 - px) * dy - (y0 - py) * dx) / d <= 1 + 1e-6:
                        far = t
                if far < reach:
                    xs.append(px + dx * far)
                    ys.append(py + dy * far)
        return min(xs), min(ys), max(xs), max(ys)

    def in_sight(self, a, b):
        """Whether nothing is between two points: no wall and no door."""
        return not any(crosses(a, b, s) for s in self.lines) and not any(crosses(a, b, s) for s in self.doors)


@functools.lru_cache(maxsize=24)
def outline(file):
    """The Outline of map `file` ("MD02_002_05"), or None."""
    raw = MT.guide_maps().get(file) or MT.floor_maps().get(file)
    if not raw:
        return None
    try:
        return Outline(raw)
    except (KeyError, ValueError, IndexError, TypeError) as e:
        log.warning("map %s not read: %s", file, e)
        return None


# ---------------------------------------------------------------- a guide

def letters(name):
    """A name without what its spellings differ in ("Susano-o", "Susano-O")."""
    return "".join(ch for ch in (name or "").casefold() if ch.isalnum())


class Place:
    """A place on a map: a pack, a boss, a door, chests, ..."""

    def __init__(self, key, raw):
        self.key, self.map, self.kind = key, raw["map"], raw.get("kind") or "spot"
        self.at = [tuple(p) for p in raw.get("at") or ()]
        self.tip, self.name, self.icon, self.color = (raw.get(k) or "" for k in ("tip", "name", "icon", "color"))
        self.label = raw.get("label") or self.name or self.tip.split(" · ")[0]
        self.ally = self.kind in PACKS and bool(ALLY.search(f"{self.tip} · {self.label}"))
        self.fight = self.kind in PACKS and not self.ally
        turn = next(filter(None, map(TURN.fullmatch, self.tip.split(" · ")[1:])), None) if self.fight else None
        self.turn = TURNS[turn[1].lower()] if turn else 0        # packs that come one after another, each at its place

    def off(self, x, y):
        """How far (x, y) is from it (from the nearest of its points)."""
        return min((math.hypot(x - a, y - b) for a, b in self.at), default=math.inf)

    def middle(self):
        n = max(1, len(self.at))
        return sum(a for a, _ in self.at) / n, sum(b for _, b in self.at) / n

    def waves(self):
        """How many packs come here one after another, as far as its text says so (else None)."""
        found = ONE_AFTER.search(self.tip) or WAVES.search(self.tip)
        word = found["n"].lower() if found else ""
        return int(word) if word.isdigit() else NUMBERS.get(word)

    def says(self):
        """The part of its text about what beating it does ("Beat it to open the door east."), or ""."""
        for part in self.tip.split(" · ")[1:]:
            for sentence in part.split("; "):
                if OPENS.search(sentence):
                    sentence = sentence.strip().rstrip(".")
                    return sentence[:1].upper() + sentence[1:] + "."
        return ""

    def opens_nothing(self):
        return bool(OPENS_NOTHING.search(self.tip))


class Step:
    def __init__(self, n, raw, places):
        self.n = n                                      # its number in the guide (the same in every way)
        self.title, self.text = raw.get("title") or "", raw.get("text") or ""
        self.more, self.rows = raw.get("more") or [], raw.get("rows") or []
        self.optional = bool(raw.get("optional"))
        self.show = [k for k in raw.get("show") or () if k in places]
        self.maps = list(dict.fromkeys(places[k].map for k in self.show)) or ([raw["map"]] if raw.get("map") else [])
        self.packs = [k for k in self.show if places[k].fight]


class Way:
    """One way the dungeon can go."""

    def __init__(self, raw, steps):
        self.title, self.fails = raw.get("result") or "", raw.get("fails") or ""
        self.steps = [steps[n] for n in raw.get("steps") or () if 0 <= n < len(steps)]
        self.maps = list(dict.fromkeys(m for s in self.steps for m in s.maps))
        self.places = {k for s in self.steps for k in s.show}

    def number(self, i):
        """The number step `i` shows: only the ones you have to do are counted (None: optional)."""
        return None if self.steps[i].optional else sum(not s.optional for s in self.steps[:i + 1])

    def count(self):
        return sum(not s.optional for s in self.steps)

    def optional(self, place):
        """Whether pack `place` is only part of optional steps, or opens nothing."""
        mine = [s for s in self.steps if place.key in s.show]
        return place.opens_nothing() or bool(mine) and all(s.optional for s in mine)

    def last_of(self, place):
        """Whether nothing you have to do comes after beating pack `place`."""
        must = [s for s in self.steps if not s.optional and s.packs]
        return bool(must) and place.key in must[-1].packs


class Guide:
    def __init__(self, raw):
        self.name, self.home = raw["name"], raw.get("from") or ""
        self.floors = {m["id"]: m for m in raw["maps"]}
        self.places = {k: Place(k, p) for k, p in raw["places"].items() if p.get("map") in self.floors}
        self.steps = [Step(n, s, self.places) for n, s in enumerate(raw["steps"])]
        self.ways = [Way(s, self.steps) for s in raw["stories"]]
        self.prep = raw.get("prep") or {}
        self._groups = {}
        self.on = {m: [p for p in self.places.values() if p.map == m] for m in self.floors}
        self.allies = {(p.map, letters(p.name)): p for p in self.places.values() if p.ally}

    def groups(self, place):
        """The points of pack `place`, those in one room together: [[(x, y), ...], ...] ("Four rooms off the
        corridor, one pack each" are four)."""
        if place.key not in self._groups:
            walls, out = self.outline(place.map), []
            for p in place.at:
                mine = next((g for g in out if any(math.dist(p, q) <= TOGETHER or
                                                   walls is not None and walls.in_sight(p, q) for q in g)), None)
                if mine is None:
                    out.append([p])
                else:
                    mine.append(p)
            self._groups[place.key] = out or [[]]
        return self._groups[place.key]

    def label(self, floor):
        return self.floors[floor].get("label") or self.name

    def has(self, file):
        """Whether map `file` is one of its floors."""
        return any(f["file"] == file for f in self.floors.values())

    def outline(self, floor):
        return outline(self.floors[floor]["file"]) if floor in self.floors else None

    def floor(self, file, path, entered=None, now=None, steps=(), left=None):
        """The floor (its map's id) your character is on, or None while it can't be told.
        `file`: the map file the game's zone table names (zones.Names.file), or None; `path`: where it has
        been in this room, on the map; `entered`: where it came in; `now`: the floor shown before;
        `steps`: the maps of the steps to come, soonest first; `left`: the floor you just came from."""
        fit = [m for m, f in self.floors.items() if f["file"] == file] if file else []
        if not fit and file and outline(file) is not None:
            return None                          # (a floor the guide has nothing of: Follower.elsewhere)
        if not fit:
            def off_it(m):
                o = self.outline(m)
                return sum(not o.holds(*p) for p in path) if o and path else math.inf
            if now in self.floors and off_it(now) <= len(path) // 3:
                return now                       # (a step beside the walls doesn't change the floor)
            fit = [m for m in self.floors if off_it(m) == 0]
            fit = [m for m in fit if m != left] or fit
        if len(fit) < 2:
            return fit[0] if fit else None
        if now in fit:
            return now
        if entered:
            starts = {m: min((p.off(*entered) for p in self.on[m] if p.kind in ("start", "exit", "spot")),
                             default=math.inf) for m in fit}
            best = min(starts.values())
            fit = [m for m in fit if best <= STARTS_HERE and starts[m] <= best + 5] or fit
        return next((m for m in steps if m in fit), fit[0] if file or len(fit) == 1 else None)

    def ally(self, floor, name):
        """The place of the one called `name` who fights on your side on `floor` (the game lists them with
        the enemies), or None."""
        return self.allies.get((floor, letters(name))) if self.allies else None

    def after(self, seen):
        """The pack that comes next after those `seen` (Places) of packs that take turns, or None."""
        turns = [p for p in seen if p.turn]
        last = max(turns, key=lambda p: p.turn, default=None)
        keys = {p.key for p in turns}
        steps = [s for s in self.steps if last is not None and last.key in s.packs]
        later = [p for p in self.on.get(last.map if last else None, ()) if p.turn > last.turn and p.key not in keys and
                 any(p.key in s.packs for s in steps)]
        return min(later, key=lambda p: p.turn, default=None)

    def pack_at(self, floor, x, y, way=None):
        """The pack an enemy that shows up at (x, y) of `floor` belongs to, or None: the nearest one, one of
        your `way` through the dungeon first."""
        best = None
        for p in self.on.get(floor, ()):
            if not p.fight:
                continue
            off = p.off(x, y)
            if off > PACK_REACH:
                continue
            rank = (off + (0 if way is None or p.key in way.places else PACK_REACH), p.key)
            if best is None or rank < best[0]:
                best = (rank, p)
        return best[1] if best else None


@functools.lru_cache(maxsize=4)
def _made(name, number):
    return Guide(MT.step_guides(name)[number])


def guides(room):
    """Every guide with maps for the dungeon that room `room` is in (five dungeons share their name with
    another one; a room several ways into a dungeon share is the dungeon's)."""
    for name in dict.fromkeys((room, (Z.route_of(room) or (None,))[0])):
        found = MT.step_guides(name) if name else []
        if found:
            try:
                return [_made(name, n) for n in range(len(found))]
            except (KeyError, TypeError, ValueError) as e:
                log.warning("the guide for %s is not as expected: %s", name, e)
                return []
    return []


def guide(room, file=None):
    """The guide with maps for room `room` (with map `file`, where two dungeons share the name), or None."""
    found = guides(room)
    if file:
        found = [g for g in found if g.has(file)] or found
    return found[0] if found else None


def names_of(name, others=(), file=None):
    """The names to look a room up by, one after another. `others`: the names of the other rooms on its map;
    `file`: its map file, where that is known.

    The game hides some rooms' names ("???"), and BABEL calls Mound of Masakado "???": a hidden room goes by its
    map's named rooms first (Satan's room is End of Days - Ichigaya's), then by "???" (Masakado's first rooms); a
    named one by its own name, then by its map's hidden rooms (Masakado's last room, "Masakado"). A guide with
    maps found by another name than the room's own counts only with this floor on it; and a room that nobody
    knows is of the dungeon whose guide has it (the floors "Satan" of End of Days - Ichigaya, "Egg Space")."""
    named, hidden = [n for n in others if n and not Z.hidden_name(n)], [n for n in others if Z.hidden_name(n)]
    out = named + [name] if Z.hidden_name(name) else [name] + hidden
    if file:
        def fits(n):
            g = guide(n, file)
            return g is not None and g.has(file)
        out = [n for n in out if n and (n == name and not Z.hidden_name(n) or fits(n) or guide(n) is None)]
        if name and not known(name):
            out += [n for n in named if fits(n)]
    return [n for n in dict.fromkeys(out) if n]


def known(name):
    """Whether BABEL's database knows the room by this name."""
    return guide(name) is not None or (MT.place(name) or {}).get("kind") == "Dungeon" or bool(MT.mechanics(name))


def guide_of(name, others=(), file=None):
    """guide() for a room, by the names it goes by (names_of; tracker.lookup does the same)."""
    return next((g for n in names_of(name, others, file) for g in [guide(n, file)] if g is not None), None)


# ---------------------------------------------------------------- where you are in it

class Follower:
    """One client's way through a dungeon with a guide. feed() it what is seen; it says which floor you are
    on (floor), which way the dungeon goes (way), the step you are at (at) and those done (done)."""

    def __init__(self, guide, room=None):
        self.guide = guide
        self.room = room
        self.floor = None
        self.file = None
        self.path, self.entered = [], None
        self.beaten = set()           # the packs that are dead
        self.fought = set()           # the packs seen
        self.visited = []             # the floors you have been on
        self.near = set()             # the places you have been at
        self.main = 0                 # the step you have to do now (its place in the way's steps)
        self.side = None              # the optional step you are at instead
        self.chosen = None            # the way the player picked (None: chosen here)
        self.way_n = self._first_way()

    @property
    def way(self):
        return self.guide.ways[self.way_n]

    @property
    def at(self):
        return self.side if self.side is not None else self.main

    @property
    def elsewhere(self):
        """The map file of the floor you are on while the guide has nothing of that floor, else None."""
        return self.file if self.file and self.floor is None and not self.guide.has(self.file) and \
            outline(self.file) is not None else None

    @property
    def standing(self):
        """The floor you are on: one of the guide's, or elsewhere."""
        return self.floor or self.elsewhere

    def _first_way(self):
        """The way named after the room you came in by ("Home II Ichigaya Ruins Route"), else the first."""
        route = Z.route_of(self.room)
        if route:
            words = [w for w in route[1][len(route[0]):].lower().split() if w not in ("route",)]
            scores = [sum(w in w_.title.lower() for w in words) for w_ in self.guide.ways]
            if max(scores, default=0):
                return scores.index(max(scores))
        return 0

    def choose(self, n):
        """The player picked way `n` (None: the app chooses again)."""
        self.chosen = n if n is not None and 0 <= n < len(self.guide.ways) else None
        self.way_n = self.chosen if self.chosen is not None else self._best_way()
        self._step()

    def _best_way(self):
        """The way that fits what has been seen: the floors you were on and the packs you met."""
        def fits(w):
            return (sum(m in w.maps for m in self.visited), sum(k in w.places for k in self.fought | self.beaten),
                    sum(k in w.places for k in self.near))
        now = self.way_n
        best = max(range(len(self.guide.ways)), key=lambda n: (fits(self.guide.ways[n]), n == now, -n))
        return best

    def entered_zone(self, file=None):
        """Another room: where you are on its map is not known yet."""
        self.file, self.path, self.entered, self.floor = file, [], None, None

    def feed(self, x, y, packs=(), file=None):
        """Your character is at (x, y) of the map; `packs`: {pack key: beaten?} of those seen so far."""
        if file and file != self.file:
            self.file = file
            self.floor = None
        if self.entered is None:
            self.entered = (x, y)
        if not self.path or all(math.hypot(x - a, y - b) >= 12 for a, b in self.path):
            self.path = (self.path + [(x, y)])[-8:]
        if self.floor is None or not self.file:
            coming = [m for s in self.way.steps[self.main:] for m in s.maps]
            floor = self.guide.floor(self.file, self.path, self.entered, self.floor, coming,
                                     self.visited[-1] if self.visited and self.floor is None else None)
            if floor is not None and floor != self.floor:
                self.floor = floor
                if not self.visited or self.visited[-1] != floor:
                    self.visited.append(floor)
        self.fought |= set(packs)
        self.beaten |= {k for k, beaten in dict(packs).items() if beaten}
        self.near |= {p.key for p in self.guide.on.get(self.floor, ()) if p.off(x, y) <= NEAR}
        if self.chosen is None:
            self.way_n = self._best_way()
        self._step((x, y), {k for k, beaten in dict(packs).items() if not beaten})

    def cleared(self, step):
        return bool(step.packs) and all(k in self.beaten for k in step.packs)

    def _step(self, me=None, alive=()):
        steps = self.way.steps
        main = 0
        for i, s in enumerate(steps):
            if s.optional:
                continue
            here = self.floor in s.maps and s.show
            begun = any(k in self.fought or k in self.beaten for k in s.packs) or \
                any(k in self.near and self._first_with(k) == i for k in s.show)
            first_here = here and not any(self.floor in t.maps and t.show and not t.optional for t in steps[:i])
            if begun or first_here:
                main = max(main, i)
        while main < len(steps) - 1 and (self.cleared(steps[main]) or steps[main].optional or
                                         not steps[main].show and self.floor is not None):
            after = next((j for j in range(main + 1, len(steps)) if not steps[j].optional), None)
            if after is None:
                break
            main = after
        self.main = main
        self.side = next((i for i, s in enumerate(steps) if s.optional and me and self._at_side(s, me, alive)), None)

    def _first_with(self, key):
        return next((i for i, s in enumerate(self.way.steps) if key in s.show and not s.optional), None)

    def _at_side(self, step, me, alive):
        """Whether you are at optional step `step`: at a place, or by a living pack, that only it has."""
        if any(k in alive for k in self.way.steps[self.main].packs):
            return False                          # (in the middle of what you have to do)
        walls, main = self.guide.outline(self.floor), self.way.steps[self.main]
        if self._after_the_end(step, main) and not (self.cleared(main) or self.near & set(main.show)):
            return False                          # ("After the fight" waits for the boss chest)
        for k in step.show:
            p = self.guide.places[k]
            if p.map != self.floor or p.kind in ("start", "exit") or any(k in s.show for s in self.way.steps if not s.optional):
                continue
            if p.fight and k in self.beaten:
                continue
            if p.off(*me) <= NEAR or k in alive and p.off(*me) <= 110 and \
                    (walls is None or any(walls.in_sight(me, a) for a in p.at)):
                return True
        return False

    def _after_the_end(self, step, main):
        """Whether `step` comes after the last thing you have to do, `main`, and on the same floor."""
        steps = self.way.steps
        last = max((i for i, s in enumerate(steps) if not s.optional), default=0)
        return self.main == last and steps.index(step) > last and self.floor in main.maps

    def done(self, i):
        """Whether step `i` is behind you."""
        step = self.way.steps[i]
        if step.optional:
            return self.cleared(step)
        return i < self.main or self.cleared(step)

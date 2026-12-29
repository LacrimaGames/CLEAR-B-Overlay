"""The packs of enemies around a client's character: how many of the room you are in are still alive, which
wave it is, and whether more come. For the Enemy Tracker overlay (overlays/enemies_left.py) and the Dungeon
Guide (guides/), which follows you by the packs you have beaten. Reading only.

The game knows of every enemy that is there, drawn on your screen or not: where it stands and its HP. Here
each is put to the pack it came with:

- In a dungeon BABEL has a guide with maps of (guides/steps.py), to the pack that stands at that place of the
  map. The guide's text says how many packs come there one after another, and what beating them opens.
- Anywhere else, to the enemies that appeared near it. How many packs come one after another is learned
  from your own runs (Learned, rooms_learned.json): it counts once three runs in a row were the same.

A pack with nobody left is followed by the next one, or beaten. An enemy the game no longer lists although
it was alive (far away) still counts, until you stand where it was.

Whoever fights on your side there, by the guide's word, is in no pack and never counts (Rooms.allies).
"""
import json
import logging
import math
import os
import re
import struct
import time

from . import enemies as EN, world, zones as Z
from .guides import steps as ST
from .storage import DATA_DIR, atomic_write

log = logging.getLogger("rooms")

LOOK_EVERY = 0.2           # seconds between looks
TOGETHER = ST.TOGETHER     # map units (20 of the game's): enemies that appear this near each other are one pack
ONE_ROOM = 260.0           # ... packs in sight of each other this near stand in one room
AROUND = 260.0             # ... a room's enemies count for you while one is this near
WAS_THERE = 90.0           # ... this near to where a vanished enemy stood, you would see it
QUIET = 4.0                # seconds nothing new came, and a pack that could go on counts as beaten
CLEAR_FOR = 4.0            # seconds "the room is clear" shows
NEXT_FOR = 25.0            # seconds "the next wave is coming" shows at most
SURE = 3                   # runs in a row that must agree before what was learned counts
RUNS_KEPT = 6
BOX_STEP = 60.0            # map units: the small map grows in steps of this
SAME_SPOT = 45.0           # map units: a pack learned this near is the same one
PATH = os.path.join(DATA_DIR, "rooms_learned.json")
UNREAD_FOR = 1.0           # seconds a new enemy may be listed without its HP before it counts as alive
FLIES = re.compile(r"\bfl(?:y|ies)\b", re.I)


class Pack:
    """The enemies that stand, or came one after another, at one place."""

    def __init__(self, key, place, at, waves, sure, most=0):
        self.key, self.place, self.at = key, place, at
        self.waves, self.sure = waves, sure        # how many have to be beaten one after another (None: not known)
        self.most = max(most, waves or 0)          # ... and with those you can leave alive (Learned.most)
        self.living, self.away = {}, {}            # {entity: Foe}: listed now; gone from the list, but alive
        self.dead = set()                          # ... and those that died, while they are still listed
        self.counts = []                           # how many each wave had, so far
        self.dead_since = None
        self.met = False                           # you were in its room
        self.finished = 0                          # waves beaten

    @property
    def left(self):
        return len(self.living) + len(self.away)

    @property
    def wave(self):
        return max(1, len(self.counts))

    @property
    def of(self):
        return self.counts[-1] if self.counts else 0

    def add(self, eid, foe):
        """Another enemy of this pack. After all were dead it is the next wave, if there can be one (else
        some of the last one had been too far away to be seen)."""
        if not self.counts or self.dead_since is not None and (self.waves is None or self.wave < self.most):
            self.counts.append(0)
        self.dead_since = None
        self.counts[-1] += 1
        self.living[eid] = foe

    def settle(self, now):
        """After each look: has the last of a wave died?"""
        if self.left or not self.counts:
            self.dead_since = None if self.left else self.dead_since
        elif self.dead_since is None:
            self.dead_since = now
            self.finished = len(self.counts)

    def beaten(self, now):
        """Whether all of it is dead, as far as is known."""
        if self.left or self.dead_since is None:
            return False
        if self.waves is not None:
            return self.finished >= self.waves
        return now - self.dead_since >= QUIET

    def more(self):
        """Whether another wave surely follows this one."""
        return self.waves is not None and self.wave < self.waves


class Foe:
    __slots__ = ("name", "x", "y", "hp", "max_hp", "eid")

    def __init__(self, name, x, y, eid=None):
        self.name, self.x, self.y, self.hp, self.max_hp, self.eid = name, x, y, None, None, eid


class State:
    """What there is to say about the room you are in."""

    def __init__(self, kind, label, left=0, of=0, wave=1, waves=None, says="", optional=False, door=False,
                 packs=(), foes=(), box=None):
        self.kind = kind              # "fight", "next" (another wave comes), "maybe" (more may come), "clear"
        self.label, self.left, self.of, self.wave, self.waves = label, left, of, wave, waves
        self.says, self.optional, self.door = says, optional, door
        self.packs, self.foes, self.box = list(packs), list(foes), box


class Learned:
    """What your runs showed of each place enemies come at: {zone: [{"at": [x, y], "runs": [[12, 8], ...]}]},
    a run being how many each wave had, a wave you left alive as a negative number."""

    def __init__(self, path=PATH):
        self.path, self.zones = path, {}
        try:
            with open(path, encoding="utf-8") as f:
                for zone, spots in json.load(f).items():
                    self.zones[int(zone)] = [
                        {"at": (float(s["at"][0]), float(s["at"][1])),
                         "runs": [[int(n) for n in run] for run in s["runs"]][-RUNS_KEPT:]} for s in spots]
        except FileNotFoundError:
            pass
        except Exception as e:
            log.warning("rooms_learned.json unreadable (%s); starting again", e)
            self.zones = {}

    def _spot(self, zone, at):
        near = [(math.dist(s["at"], at), n, s) for n, s in enumerate(self.zones.get(zone, ()))]
        near = min(near, default=None)
        return near[2] if near and near[0] <= SAME_SPOT else None

    def runs(self, zone, at):
        spot = self._spot(zone, at)
        return spot["runs"][-SURE:] if spot else []

    def waves(self, zone, at):
        """How many waves have to be beaten there, or None: fewer than SURE runs, or they differ."""
        runs = self.runs(zone, at)
        need = {sum(n > 0 for n in run) for run in runs}
        return need.pop() if len(runs) == SURE and len(need) == 1 and need != {0} else None

    def most(self, zone, at):
        """How many waves came there at most, with those you left alive."""
        return max((len(run) for run in self.runs(zone, at)), default=0)

    def optional(self, zone, at, wave):
        """Whether you left wave number `wave` alive in each of the last runs."""
        runs = self.runs(zone, at)
        return len(runs) == SURE and all(len(run) >= wave and run[wave - 1] < 0 for run in runs)

    def add(self, zone, found):
        """The run of `zone` is over: `found` [(at, [counts])] of the packs you met."""
        for at, run in found:
            spot = self._spot(zone, at)
            if spot is None:
                spot = {"at": (round(at[0], 1), round(at[1], 1)), "runs": []}
                self.zones.setdefault(zone, []).append(spot)
            spot["runs"] = (spot["runs"] + [run])[-RUNS_KEPT:]
        if found:
            try:
                atomic_write(self.path, json.dumps({str(z): s for z, s in sorted(self.zones.items())},
                                                   separators=(",", ":")))
            except Exception as e:
                log.debug("rooms_learned.json not saved: %s", e)


class Rooms:
    """One client's packs. look() reads them (at most every LOOK_EVERY seconds)."""

    def __init__(self, client, learned=None):
        self.client, self.learned = client, learned
        self.at = -math.inf
        self.zone, self.me, self.heading = None, None, None      # (me: on the map; heading: radians, where you go)
        self.guide = self.floor = self.way = None                # where in which guide (guide_is)
        self.file = None                                         # the floor's map file, by the game (Here)
        self.packs, self.known = {}, {}                          # {key: Pack}, {entity: its pack}
        self.allies = {}                                         # {entity: (Foe, its place)}: on your side
        self.unread, self.bodies = {}, set()                     # {entity: since when its HP isn't known};
        #                                                          those already dead when first seen
        self.room = ()                                           # the packs of the room you are in
        self._box = None                                         # (room, its box): room_box()
        self.numbers = 0

    # ------------------------------------------------------------ what is read

    def guide_is(self, guide, floor, way):
        """The Dungeon Guide's word on where you are: enemies are put to its packs from now on."""
        if guide is not self.guide or floor != self.floor:
            self.guide, self.floor = guide, floor
            self._again()
        self.way = way

    def look(self, now=None):
        """Read the enemies and where you are. Returns whether it was time to."""
        now = time.monotonic() if now is None else now
        if 0 <= now - self.at < LOOK_EVERY:
            return False
        self.at = now
        reads, mem = self.client.reads, self.client.mem
        zone = int(reads.zone())
        if zone != self.zone:
            self.leave()
            self.zone = zone
        place = reads.position(reads.me())
        if not place:
            return False
        me = ST.to_map(place["x"], place["y"])
        if self.me is not None and math.dist(me, self.me) >= 1.5:
            self.heading = math.atan2(me[1] - self.me[1], me[0] - self.me[0])
            self.me = me
        elif self.me is None:
            self.me = me
        listed = {}
        for eid, e in EN.nearby(self.client).look(self.client, now, patient=True).items():
            if e.at is None:
                continue
            x, y = ST.to_map(*e.at)
            foe = Foe(e.name, x, y, eid)
            if e.record is not None:
                try:
                    foe.max_hp, foe.hp = struct.unpack("<ii", mem.read(e.record + world.MAX_HP_AT, 8))
                except Exception:
                    pass
            listed[eid] = (foe, e.ignored)
        self.feed(listed, now)
        return True

    def feed(self, listed, now):
        """The enemies listed now: {entity: (Foe, one the app ignores?)}."""
        self.allies = {}
        for eid, (foe, ignored) in listed.items():
            friend = self.guide.ally(self.floor, foe.name) if self.guide and self.floor else None
            if friend is not None:
                if foe.hp is None or foe.hp > 0:
                    self.allies[eid] = (foe, friend)
                continue
            pack = self.known.get(eid)
            dead = foe.hp is not None and foe.hp <= 0
            if pack is not None and eid in pack.dead:
                if dead or foe.hp is None:
                    continue
                pack.dead -= {eid}
                pack = None                            # (its number was given to a new one)
            if pack is None:
                if dead or foe.hp is None and eid in self.bodies:
                    self.bodies.add(eid)
                    continue
                if foe.hp is None and not ignored and now - self.unread.setdefault(eid, now) < UNREAD_FOR:
                    continue                           # (its HP comes with one of the next looks: it may be dead)
                pack = self._pack_for(foe, ignored)
                if pack is None:
                    continue
                self.known[eid] = pack
                pack.add(eid, foe)
            elif dead:
                pack.living.pop(eid, None)
                pack.away.pop(eid, None)
                pack.dead.add(eid)
            else:
                pack.away.pop(eid, None)
                pack.living[eid] = foe
        self.unread = {e: t for e, t in self.unread.items() if e in listed and e not in self.known}
        self.bodies = {e for e in self.bodies if e in listed and e not in self.known}
        for pack in self.packs.values():
            for eid in [e for e in pack.living if e not in listed]:
                pack.away[eid] = pack.living.pop(eid)
            for eid, foe in list(pack.away.items()):
                if self.me is None or math.dist((foe.x, foe.y), self.me) <= WAS_THERE:
                    del pack.away[eid]                 # (it isn't there: it died between two looks)
                    self.known.pop(eid, None)
            for eid in [e for e in pack.dead if e not in listed]:
                pack.dead -= {eid}
                self.known.pop(eid, None)
            pack.settle(now)
        self._which_room(now)

    # ------------------------------------------------------------ packs

    def _pack_for(self, foe, ignored):
        place = self.guide.pack_at(self.floor, foe.x, foe.y, self.way) if self.guide and self.floor else None
        if ignored and not (place and FLIES.search(place.tip + " " + place.name)):
            return None
        if place is not None:
            groups = self.guide.groups(place)
            n = min(range(len(groups)), key=lambda i: min(math.dist(q, (foe.x, foe.y)) for q in groups[i]))
            key = (place.key, n)
            if key not in self.packs:
                at = tuple(sum(q[i] for q in groups[n]) / len(groups[n]) for i in (0, 1))
                self.packs[key] = Pack(key, place, at, self._learned_waves(at) or place.waves() or 1, True,
                                       self._most_waves(at))
            return self.packs[key]
        near = min(((math.dist(p.at, (foe.x, foe.y)), str(p.key), p) for p in self.packs.values()
                    if p.place is None), default=None)
        if near and near[0] <= TOGETHER:
            return near[2]
        for p in self.packs.values():
            if p.place is None and any(math.dist((f.x, f.y), (foe.x, foe.y)) <= TOGETHER for f in p.living.values()):
                return p
        self.numbers += 1
        key, at = f"?{self.numbers}", (foe.x, foe.y)
        waves = self._learned_waves(at)
        self.packs[key] = Pack(key, None, at, waves, waves is not None, self._most_waves(at))
        return self.packs[key]

    def _learned_waves(self, at):
        return self.learned.waves(self.zone, at) if self.learned is not None else None

    def _most_waves(self, at):
        return self.learned.most(self.zone, at) if self.learned is not None else 0

    def _again(self):
        """Another floor of the guide is known now: the enemies are put to its packs anew."""
        self.packs, self.known, self.allies, self.room = {}, {}, {}, ()

    def leave(self):
        """The zone is left: what its packs were like is learned."""
        if self.learned is not None and self.zone is not None and self.packs and \
                (Z.area(self.zone) or 0) >= Z.DUNGEON_FROM:
            found = [(p.at, [n if i < p.finished else -n for i, n in enumerate(p.counts)])
                     for p in self.packs.values() if p.met and p.counts and p.finished]
            self.learned.add(self.zone, found)
        self._again()
        self.guide = self.floor = self.way = None
        self.me = self.heading = None

    def beaten(self, now=None):
        """{pack key of the guide: is it beaten, in every room it is in?} of the packs seen on this floor.
        (An ally's key is among them, as seen: which way the dungeon goes can depend on them.)"""
        now, out = self.at if now is None else now, {place.key: [False] for _, place in self.allies.values()}
        for p in self.packs.values():
            if p.place is not None:
                out.setdefault(p.place.key, []).append(p.beaten(now))
        return {k: all(done) and len(done) == len(self.guide.groups(self.guide.places[k])) for k, done in out.items()}

    # ------------------------------------------------------------ the room you are in

    def map_file(self):
        """The map file of the floor you are on: the guide's, else the one the game's zone table names."""
        return self.guide.floors[self.floor]["file"] if self.guide and self.floor else self.file

    def _outline(self):
        file = self.map_file()
        return ST.outline(file) if file else None

    def _together(self, pack):
        """The packs in one room with `pack`: near it, with no wall or door between."""
        walls = self._outline()
        return [p for p in self.packs.values() if p is pack or p.place is not None and pack.place is not None
                and math.dist(p.at, pack.at) <= ONE_ROOM and (walls is None or walls.in_sight(p.at, pack.at))]

    def _seen_from_here(self, pack):
        walls = self._outline()
        if walls is None:
            return True
        spots = [pack.at] + [(f.x, f.y) for f in list(pack.living.values())[:4]]
        return any(math.dist(s, self.me) <= 40 or walls.in_sight(self.me, s) for s in spots)

    def _which_room(self, now):
        if self.me is None:
            return
        near = []
        for p in self.packs.values():
            foes = list(p.living.values()) + list(p.away.values())
            off = min((math.dist((f.x, f.y), self.me) for f in foes), default=math.inf)
            if off <= AROUND and (p.met or self._seen_from_here(p)):
                near.append((off, str(p.key), p))
        for _, _, p in near:
            p.met = True
        near.sort(key=lambda n: n[:2])
        here = [n for n in near if n[2] in self.room]
        if here and (near[0][2] in self.room or near[0][0] > here[0][0] / 2):
            pick = here[0][2]
        elif near:
            pick = near[0][2]
        else:
            return                                      # (the last room's packs stay, for "clear" and "next")
        self.room = tuple(self._together(pick))

    def room_box(self):
        """(x0, y0, x1, y1) of the map around the room you are in: its walls and doors, and any of its enemies
        that went further. Changes in steps, so a picture of it can be kept."""
        packs = self.room
        if not packs:
            return None
        spots = [q for p in packs for q in (self.guide.groups(p.place)[p.key[1]] if p.place is not None and
                                            self.guide else [p.at])]
        walls, key = self._outline(), (self.map_file(), self.floor, tuple(sorted(str(p.key) for p in packs)))
        if self._box is None or self._box[0] != key:
            self._box = (key, walls.room(spots) if walls is not None else
                         (min(x for x, _ in spots) - 60, min(y for _, y in spots) - 60,
                          max(x for x, _ in spots) + 60, max(y for _, y in spots) + 60))
        x0, y0, x1, y1 = self._box[1]
        more = [(f.x, f.y) for p in packs for f in list(p.living.values()) + list(p.away.values())]
        if self.me is not None and math.dist(self.me, min(more or spots, key=lambda q: math.dist(q, self.me))) <= AROUND:
            more = more + [self.me]
        for x, y in more:
            x0, x1 = (min(x0, BOX_STEP * math.floor(x / BOX_STEP)), max(x1, BOX_STEP * math.ceil(x / BOX_STEP)))
            y0, y1 = (min(y0, BOX_STEP * math.floor(y / BOX_STEP)), max(y1, BOX_STEP * math.ceil(y / BOX_STEP)))
        return x0 - 12, y0 - 12, x1 + 12, y1 + 12

    def state(self, now=None):
        """The State of the room you are in, or None: nothing to say."""
        now = self.at if now is None else now
        packs = [p for p in self.room if p.counts]
        if not packs:
            return None
        first = min(packs, key=lambda p: (not p.left, -(p.place.turn if p.place is not None else 0), -p.of))
        left = sum(p.left for p in packs)
        going = [p for p in packs if p.left]
        if self.me is None:
            return None
        label, says, door = self._words(first, packs)
        optional = bool(going) and all(self._optional(p) for p in going)
        foes = [(f, self._optional(p)) for p in packs for f in list(p.living.values()) + list(p.away.values())]
        common = {"wave": first.wave, "waves": first.waves if first.sure and first.wave <= (first.waves or 0) else None,
                  "packs": packs, "foes": foes}
        if left:
            if min((math.dist((f.x, f.y), self.me) for f, _ in foes), default=math.inf) > AROUND:
                return None
            return State("fight", label, left, sum(p.of for p in going), says=says, optional=optional, **common)
        since = now - max(p.dead_since if p.dead_since is not None else now for p in packs)
        if any(p.more() for p in packs):
            return State("next", label, says=says, **common) if since <= NEXT_FOR else None
        coming = self.guide.after([p.place for p in packs if p.place is not None]) if self.guide else None
        if coming is not None:                               # (it comes at a place of its own)
            return State("next", coming.label, says=says, **common) if since <= NEXT_FOR else None
        if any(p.waves is None for p in packs):              # (not known whether another wave comes)
            return State("maybe", label, **common) if since <= QUIET else None
        if since > CLEAR_FOR:
            return None
        return State("clear", label, says=says, door=door, **common)

    def foes(self):
        """[(Foe, optional?)] of every enemy still alive on this floor, as far as the game has shown them."""
        return [(f, self._optional(p)) for p in self.packs.values() for f in [*p.living.values(), *p.away.values()]]

    def _optional(self, pack):
        if self.learned is not None and self.learned.optional(self.zone, pack.at, pack.wave):
            return True
        return pack.place is not None and self.way is not None and self.way.optional(pack.place)

    @staticmethod
    def _words(first, packs):
        """(the room's name, what beating it does, whether that opens a door)."""
        place = first.place
        if place is None:
            return "This Room", "", False
        says = next((s for p in packs if p.place for s in [p.place.says()] if s), "")
        return place.label, says, bool(re.search(r"\b(door|gate)s?\b", says, re.I))


class Here:
    """Where one client's character is: its Rooms, and in a dungeon with a guide its Follower. look() every
    fifth of a second, in dungeons only; `state` is the room's State (or None) at the last look."""

    NAME_EVERY = 1.0          # seconds between looks for the dungeon's name, until its guide is known

    def __init__(self, app, client):
        self.app, self.client = app, client
        self.rooms = Rooms(client, learned(app))
        self.follower = None
        self.zone = self.name = self.file = None
        self.name_at = -math.inf
        self.state = None

    def look(self, now=None):
        """Whether something was read."""
        now = time.monotonic() if now is None else now
        zone = int(self.client.reads.zone())
        if zone != self.zone:
            self.zone, self.name, self.file, self.name_at = zone, None, None, -math.inf
            if (Z.area(zone) or 0) < Z.DUNGEON_FROM:       # (out of the dungeons)
                self.rooms.leave()
                self.rooms.zone = zone
                self.follower = self.state = None
        if (Z.area(zone) or 0) < Z.DUNGEON_FROM:
            return False
        if (self.name is None or self.file is None) and now - self.name_at >= self.NAME_EVERY:
            self.name_at = now
            self._find_guide(zone)
        self.rooms.file = self.file
        if not self.rooms.look(now):
            return False
        f, r = self.follower, self.rooms
        if f is not None and r.me is not None:
            f.feed(*r.me, r.beaten(now), self.file)
            r.guide_is(f.guide if f.floor is not None else None, f.floor, f.way)
        self.state = r.state(now)
        return True

    def _find_guide(self, zone):
        """The dungeon's name and its guide, as soon as they are known."""
        names, pid = getattr(self.app, "zone_names", None), self.client.pid
        name = Z.place_name(self.app, self.client, zone, Z.room_name(names, pid, zone))
        file = names.file(pid, zone) if hasattr(names, "file") else None
        if name is None or (name, file) == (self.name, self.file):
            return
        new_zone = self.name is None
        self.name, self.file = name, file
        guide = ST.guide_of(name, Z.other_names(self.app, zone), file)
        if guide is None:
            self.follower = None
        elif self.follower is None or self.follower.guide is not guide:
            self.follower = ST.Follower(guide, name)
            log.info("%s: guide with maps: %s (map %s)", self.client.label(), guide.name, file)
        elif new_zone:
            self.follower.entered_zone(file)


def learned(app):
    """The app's Learned (read when first needed)."""
    kept = app.__dict__.get("_rooms_learned")
    if kept is None:
        kept = app.__dict__["_rooms_learned"] = Learned()
    return kept


def here(app, client):
    """`client`'s Here (made when first needed)."""
    kept = getattr(client, "_here", None)
    if kept is None:
        kept = client._here = Here(app, client)
    return kept

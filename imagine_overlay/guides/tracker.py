"""When the Dungeon Guide shows: told where each client's character is, it says when to show
which guide at which floor.

  - Entering a dungeon that has a guide of yours, or that BABEL's database knows (megaten.py):
    it shows, at the floor you're on (else the first).
  - A place nobody knows shows as well once it is known to be a dungeon (`fight`: the popup has its map,
    and enemies were seen there), a moment later: the game's chat may still say which dungeon it is.
  - A new floor of that dungeon: it shows again (at that floor) only if the floor has something
    of its own (a route, a map, a boss or loot); a floor without anything stays quiet.
  - Every time you go in: leaving the dungeon closes the guide (popup.py), so coming back shows it again,
    however soon that is. (Until 1.23.0 it stayed closed within RUN_GAP: who ran a dungeon again and again
    saw it in the first run only.)
  - Once for both clients: a run belongs to the client that went in first; the other one's character doesn't
    show it while that one is still in there.
  - A dungeon you said "Don't show again" for never shows.

No reads, no windows: guides/popup.py reads the zone and shows what this says.
"""
from .. import megaten as MT, zones as Z
from . import data as D, steps as ST

RUN_GAP = 300.0          # seconds nothing was seen of a run before it is over in any case (logged out inside)
NOBODY_KNOWS = 3.0       # seconds in a place nobody knows before its map shows


class Tracker:
    def __init__(self, find=None):
        self.find = find          # (guides, zone, name, others) -> (key, what, floor) or None: lookup()
        self.runs = {}            # {dungeon key: {"owner": client, "last": seen in it, "floor": index}}
        self.where = {}           # {client: (zone, dungeon key or None)}
        self.inside = {}          # {client: the key of the dungeon it is in}
        self.unknown = {}         # {client: (zone, since when it is in it)}: a place nobody knows

    def feed(self, client, zone, name, guides, now, hidden=(), others=(), file=None, fight=False):
        """Client `client`'s character is in room `zone` (named `name`, None while not known),
        at time `now`. ("show", what, floor index) when the guide should show on that client (what:
        {"own": your guide or None, "room": the room's name}),
        else None. `guides`: {key: guide}; `hidden`: the keys of dungeons not to show; `others`:
        the names of the other rooms on its map, `file`: its map file (lookup()); `fight`: whether its map can
        be shown and enemies are there."""
        found = self.find(guides, zone, name, others) if self.find else lookup(guides, zone, name, others, file)
        if found is None:
            found = self._unknown(client, zone, name, others, now, fight)
        else:
            self.unknown.pop(client, None)
        if (Z.area(zone) or Z.DUNGEON_FROM) < Z.DUNGEON_FROM:
            self.inside.pop(client, None)                  # (a town, a field, a dungeon's lobby)
        if found is None:
            self.where[client] = (zone, None)
            return None
        k, what, floor = found
        was = self.where.get(client)
        self.where[client] = (zone, k)
        entered = (Z.area(zone) or 0) >= Z.DUNGEON_FROM and self.inside.get(client) != k
        if entered:
            self.inside[client] = k
        run = self.runs.get(k)
        shown = run is not None and run["owner"] != client and self.inside.get(run["owner"]) == k
        if run is None or now - run["last"] > RUN_GAP or entered and not shown:
            self.runs[k] = {"owner": client, "last": now, "floor": floor if floor is not None else 0}
            return None if k in hidden else ("show", what, self.runs[k]["floor"])
        run["last"] = now
        if run["owner"] is None:          # (its client closed: this one carries on)
            run["owner"] = client
        if was == (zone, k) or run["owner"] != client or k in hidden:
            return None
        guide = what.get("own")
        if guide is None or floor is None or floor == run["floor"]:
            return None
        run["floor"] = floor
        return ("show", what, floor) if D.floor_has_content(guide["floors"][floor]) else None

    def _unknown(self, client, zone, name, others, now, fight):
        """What lookup() would say of a dungeon nobody knows, or None: not one, or not for sure yet."""
        named = next((n for n in [name, *others] if n and not Z.hidden_name(n)), None)
        if named is None or (Z.area(zone) or 0) < Z.DUNGEON_FROM:
            self.unknown.pop(client, None)
            return None
        if self.unknown.get(client, (None,))[0] != zone:
            self.unknown[client] = (zone, now)
        if not fight or now - self.unknown[client][1] < NOBODY_KNOWS:
            return None
        named = MT.dungeon_name(named)
        return D.key(named), {"own": None, "room": named}, None

    def forget(self, client):
        """A client closed: its runs can be taken over by the other one."""
        self.where.pop(client, None)
        self.inside.pop(client, None)
        self.unknown.pop(client, None)
        for run in self.runs.values():
            if run["owner"] == client:
                run["owner"] = None



def lookup(guides, zone, name, others=(), file=None):
    """(key, {"own": your guide or None, "room": the room's name}, floor index or None) for room
    `zone` named `name`: a guide of yours first (data.find), else a dungeon BABEL's database knows
    (only dungeons: no towns, fields or their lobbies); None if neither.

    `others`: the names of the other rooms on its map; `file`: its map file (steps.names_of)."""
    for n in ST.names_of(name, others, file) or [name]:
        found = _lookup(guides, zone, n)
        if found:
            return found
    return None


def _lookup(guides, zone, name):
    found = D.find(guides, zone, name)
    if found:
        guide, floor = found
        return D.key(guide["dungeon"]), {"own": guide, "room": name}, floor
    if name and (Z.area(zone) or 0) >= Z.DUNGEON_FROM:
        place = MT.place(name)
        if place and place.get("kind") == "Dungeon":
            return D.key(place["name"]), {"own": None, "room": name}, None
        steps = MT.step_guides(name)
        if steps:
            return D.key(steps[0]["name"]), {"own": None, "room": name}, None
    return None

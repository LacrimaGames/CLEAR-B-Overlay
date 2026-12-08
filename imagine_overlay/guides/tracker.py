"""When the Dungeon Guide shows: told where each client's character is, it says when to show
which guide at which floor.

  - Entering a dungeon that has a guide of yours, or that BABEL's database knows (megaten.py):
    it shows, at the floor you're on (else the first).
  - A new floor of that dungeon: it shows again (at that floor) only if the floor has something
    of its own (a route, a map, a boss or loot); a floor without anything stays quiet.
  - Once a run: going out and back in within RUN_GAP (a death, say) is still the same run.
  - Once for both clients: a run belongs to the client that went in first; the other one's
    character in the same dungeon doesn't show it again.
  - A dungeon you said "Don't show again" for never shows.

No reads, no windows: guides/popup.py reads the zone and shows what this says.
"""
from .. import megaten as MT, zones as Z
from . import data as D

RUN_GAP = 300.0          # seconds out of a dungeon before going in again is a new run


class Tracker:
    def __init__(self, find=None):
        self.find = find          # (guides, zone, name, others) -> (key, what, floor) or None: lookup()
        self.runs = {}            # {dungeon key: {"owner": client, "last": seen in it, "floor": index}}
        self.where = {}           # {client: (zone, dungeon key or None)}

    def feed(self, client, zone, name, guides, now, hidden=(), others=()):
        """Client `client`'s character is in room `zone` (named `name`, None while not known),
        at time `now`. ("show", what, floor index) when the guide should show on that client (what:
        {"own": your guide or None, "room": the room's name}),
        else None. `guides`: {key: guide}; `hidden`: the keys of dungeons not to show; `others`:
        the names of the other rooms on its map (lookup())."""
        found = (self.find or lookup)(guides, zone, name, others)
        if found is None:
            self.where[client] = (zone, None)
            return None
        k, what, floor = found
        was = self.where.get(client)
        self.where[client] = (zone, k)
        run = self.runs.get(k)
        if run is None or now - run["last"] > RUN_GAP:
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

    def forget(self, client):
        """A client closed: its runs can be taken over by the other one."""
        self.where.pop(client, None)
        for run in self.runs.values():
            if run["owner"] == client:
                run["owner"] = None



def lookup(guides, zone, name, others=()):
    """(key, {"own": your guide or None, "room": the room's name}, floor index or None) for room
    `zone` named `name`: a guide of yours first (data.find), else a dungeon BABEL's database knows
    (only dungeons: no towns, fields or their lobbies); None if neither.

    `others`: the names of the other rooms on its map. The game hides some rooms' names ("???"),
    and BABEL calls Mound of Masakado "???": a hidden room goes by its map's named rooms first
    (Satan's room is End of Days - Ichigaya's), then by "???" (Masakado's first rooms); a named
    room nothing is known for, by its map's hidden rooms (Masakado's last room, "Masakado")."""
    if Z.hidden_name(name):
        names = [o for o in others if o and not Z.hidden_name(o)] + [name]
    else:
        names = [name] + [o for o in others if Z.hidden_name(o)]
    for n in dict.fromkeys(names):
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
    return None

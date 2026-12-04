"""Teleport groups (Teleporter tab, "Group my places"; per character): the places sorted into
groups, each group a bar of its own over the game (hotbar.GroupBar), with a name and/or an icon in
its header instead of "TELEPORT", its pictures in one row (horizontal) or one column (vertical).

Kept per character:
  teleport_grouped   the switch
  teleport_groups    [{"id", "name", "symbol", "picture", "layout", "position"}], in their order:
                     symbol one of SYMBOLS (or ""), picture True for an own picture (Add image or
                     Screenshot, kept like a place's: own_pictures, under picture_place(id))
  teleport_group_of  {place key: group id}; a place in no group stays on the usual Teleport bar

The places keep their one list (teleport_places): its order is each bar's order, the hotkeys'
(Ctrl+F1...) and the 20 places at most, whatever the groups.
"""
import math

SYMBOLS = ("castle", "house", "tree", "skull", "star", "flag")
SYMBOL_NAMES = {"castle": "Castle (dungeons)", "house": "House (towns)", "tree": "Tree (fields)",
                "skull": "Skull (bosses)", "star": "Star", "flag": "Flag"}
LAYOUTS = ("horizontal", "vertical")
MOST_GROUPS = 10
MOST_NAME = 24


def picture_place(gid):
    """The stand-in "place" a group's own picture is kept under (own_pictures.path_of)."""
    return ("Teleport group", str(gid))


def clean_groups(value):
    """The saved groups with anything malformed dropped."""
    out, seen = [], set()
    for g in value if isinstance(value, list) else ():
        if not isinstance(g, dict) or not isinstance(g.get("id"), str) or not g["id"] or g["id"] in seen:
            continue
        seen.add(g["id"])
        position = g.get("position")
        out.append({"id": g["id"], "name": str(g.get("name") or "")[:MOST_NAME],
                    "symbol": g.get("symbol") if g.get("symbol") in SYMBOLS else "",
                    "picture": bool(g.get("picture")),
                    "layout": g.get("layout") if g.get("layout") in LAYOUTS else "horizontal",
                    "position": [int(v) for v in position] if isinstance(position, list) and len(position) == 2
                    and all(type(v) is int for v in position) else []})
    return out[:MOST_GROUPS]


def clean_group_of(value):
    return {str(k): v for k, v in (value.items() if isinstance(value, dict) else ())
            if isinstance(k, str) and " / " in k and isinstance(v, str) and v}


def groups(s):
    return [g for g in s.get("teleport_groups") or () if isinstance(g, dict)]


def find(s, gid):
    return next((g for g in groups(s) if g["id"] == gid), None)


def group_of(s, key):
    """The group id of place `key`, or None (no group, or its group is gone)."""
    gid = (s.get("teleport_group_of") or {}).get(key)
    return gid if gid and find(s, gid) else None


def places_in(s, gid):
    """The place keys of group `gid` (None: the ones in no group), in the places' order."""
    return [k for k in s.get("teleport_places") or () if group_of(s, k) == gid]


def label(g):
    """How a group is called in the Teleporter tab."""
    return g["name"] or SYMBOL_NAMES.get(g["symbol"], "") or ("Picture group" if g["picture"] else "Group")


def new_group(s, name=""):
    """A new horizontal group at the end; its id, or None with MOST_GROUPS already."""
    have = groups(s)
    if len(have) >= MOST_GROUPS:
        return None
    used = {g["id"] for g in have}
    n = 1
    while f"g{n}" in used:
        n += 1
    s["teleport_groups"] = have + [{"id": f"g{n}", "name": str(name)[:MOST_NAME], "symbol": "", "picture": False,
                                    "layout": "horizontal", "position": []}]
    return f"g{n}"


def put(s, key, gid):
    """Place `key` into group `gid` (None: out of every group)."""
    of = dict(s.get("teleport_group_of") or {})
    if gid and find(s, gid):
        of[key] = gid
    else:
        of.pop(key, None)
    s["teleport_group_of"] = of


def delete(s, gid):
    """Group `gid` gone; its places back on the usual bar."""
    s["teleport_groups"] = [g for g in groups(s) if g["id"] != gid]
    s["teleport_group_of"] = {k: v for k, v in (s.get("teleport_group_of") or {}).items() if v != gid}


def forget_place(s, key):
    of = s.get("teleport_group_of") or {}
    if key in of:
        s["teleport_group_of"] = {k: v for k, v in of.items() if k != key}


def move_to(s, key, gid, before=None):
    """Place `key` dragged into group `gid` (None: out of every group): just before place `before`
    if given (and not `key` itself), else after the group's last place (at the end without any).
    The order is the places' one list's (teleport_places)."""
    places = s.get("teleport_places") or []
    if key not in places:
        return
    put(s, key, gid)
    places.remove(key)
    if before and before != key and before in places:
        places.insert(places.index(before), key)
        return
    rest = [k for k in places if group_of(s, k) == (gid if gid and find(s, gid) else None)]
    places.insert(places.index(rest[-1]) + 1 if rest else len(places), key)


def neighbour(s, key, step):
    """The place next to `key` in its own group (or among the ungrouped), `step` -1 or +1, or None."""
    same = places_in(s, group_of(s, key))
    if key not in same:
        return None
    i = same.index(key) + step
    return same[i] if 0 <= i < len(same) else None


# ---------------------------------------------------------------- the built-in icons

def draw_symbol(c, symbol, x, y, size, color, hole="#000000"):
    """Draw icon `symbol` (SYMBOLS) on canvas `c` in a `size` square at (x, y), in `color` (its
    door and eyes in `hole`: the background it sits on)."""
    s = size
    p = lambda fx, fy: (x + fx * s, y + fy * s)
    if symbol == "castle":
        pts = [p(0.1, 0.95), p(0.1, 0.25), p(0.25, 0.25), p(0.25, 0.38), p(0.4, 0.38), p(0.4, 0.25),
               p(0.6, 0.25), p(0.6, 0.38), p(0.75, 0.38), p(0.75, 0.25), p(0.9, 0.25), p(0.9, 0.95)]
        c.create_polygon([v for pt in pts for v in pt], fill=color, outline="")
        c.create_rectangle(*p(0.42, 0.62), *p(0.58, 0.95), fill=hole, outline="")
    elif symbol == "house":
        c.create_polygon([v for pt in (p(0.5, 0.08), p(0.95, 0.5), p(0.05, 0.5)) for v in pt], fill=color, outline="")
        c.create_rectangle(*p(0.18, 0.5), *p(0.82, 0.92), fill=color, outline="")
        c.create_rectangle(*p(0.42, 0.62), *p(0.58, 0.92), fill=hole, outline="")
    elif symbol == "tree":
        c.create_polygon([v for pt in (p(0.5, 0.05), p(0.88, 0.72), p(0.12, 0.72)) for v in pt], fill=color, outline="")
        c.create_rectangle(*p(0.42, 0.72), *p(0.58, 0.95), fill=color, outline="")
    elif symbol == "skull":
        c.create_oval(*p(0.15, 0.08), *p(0.85, 0.72), fill=color, outline="")
        c.create_rectangle(*p(0.3, 0.6), *p(0.7, 0.92), fill=color, outline="")
        c.create_oval(*p(0.28, 0.32), *p(0.45, 0.5), fill=hole, outline="")
        c.create_oval(*p(0.55, 0.32), *p(0.72, 0.5), fill=hole, outline="")
    elif symbol == "star":
        pts = []
        for i in range(10):
            r = 0.47 if i % 2 == 0 else 0.2
            a = -math.pi / 2 + i * math.pi / 5
            pts += p(0.5 + r * math.cos(a), 0.52 + r * math.sin(a))
        c.create_polygon(pts, fill=color, outline="")
    elif symbol == "flag":
        c.create_rectangle(*p(0.18, 0.05), *p(0.26, 0.95), fill=color, outline="")
        c.create_polygon([v for pt in (p(0.26, 0.08), p(0.88, 0.28), p(0.26, 0.5)) for v in pt], fill=color, outline="")

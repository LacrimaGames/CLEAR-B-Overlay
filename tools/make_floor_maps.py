"""Make assets/guides/maps/floor-maps.json: the walls and doors of the dungeon floors that BABEL has no map of
(assets/megaten/guide-maps.json, update_megaten_data.py), from the game's own map files, in the same form.

A map file (Map/Zone/Model/<name>.qmp): the version (a float, 1.0); its parts (number, kind, name); then the
walls in groups, one per square of the map (a square's own number, size, middle and four smaller squares),
each a list of lines (the part's number, x0, y0, x1, y1), followed by the points its walkers go by. Kind 0
is a wall; 1, 2 and 3 are what can open or close (doors, barriers, seals). Checked 2026-12-29: made this way,
all 164 maps BABEL has are the same, line by line.

Which floors: those the game's zone table names for a dungeon zone (zone_maps.json in the app's data folder:
the app writes it while the game runs).

Run after the game got new dungeons:  py -3.14 tools/make_floor_maps.py <the game's folder>
(It only reads there.)
"""
import argparse
import json
import os
import re
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from imagine_overlay import storage, zones as Z  # noqa: E402
from imagine_overlay.guides import steps as ST  # noqa: E402

OUT = os.path.join(ROOT, "assets", "guides", "maps", "floor-maps.json")
THEIRS = os.path.join(ROOT, "assets", "megaten", "guide-maps.json")
NAME = re.compile(r"[A-Z0-9_]+")


def read(data):
    """({part: kind}, [(part, x0, y0, x1, y1)]) of a map file's bytes."""
    at = 0

    def take(form):
        nonlocal at
        values = struct.unpack_from("<" + form, data, at)
        at += struct.calcsize("<" + form)
        return values

    version, count = take("fI")
    if version != 1.0:
        raise ValueError(f"version {version}")
    kinds, lines = {}, []
    for _ in range(count):
        number, kinds_kind, length = take("IBB")
        kinds[number] = kinds_kind
        at += length
    for _ in range(take("I")[0]):
        take("8i")
        for _ in range(take("I")[0]):
            lines.append(take("I4i"))
        for _ in range(take("I")[0]):
            *_, ways = take("IiiI")
            for _ in range(ways):
                take("If")
    if at != len(data):
        raise ValueError(f"{len(data) - at} bytes too many")
    if any(line[0] not in kinds for line in lines) or not set(kinds.values()) <= {0, 1, 2, 3}:
        raise ValueError("a part of an unknown kind")
    return kinds, lines


def chains(lines):
    """[(x0, y0, x1, y1)] joined end to end: [[(x, y), ...]], one closed (its first point again at its end)
    wherever they go round."""
    ends, left = {}, {}
    for a, b, c, d in lines:
        key = frozenset(((a, b), (c, d)))
        if len(key) == 2 and key not in left:        # (no line twice, none without a length)
            left[key] = ((a, b), (c, d))
            ends.setdefault((a, b), []).append(key)
            ends.setdefault((c, d), []).append(key)

    def on(point):
        """The other end of a line not used yet at `point`."""
        for key in ends[point]:
            if key in left:
                a, b = left.pop(key)
                return b if a == point else a
        return None

    out = []
    # (open ones first, from an end only one line has; what is left goes round)
    for start in [p for p, keys in ends.items() if len(keys) % 2] + list(ends):
        while (point := on(start)) is not None:
            line = [start, point]
            while line[-1] != start and (point := on(line[-1])) is not None:
                line.append(point)
            out.append(line)
    return out


def path(polygons):
    """The SVG path of [[(x, y), ...]], as BABEL writes them."""
    out = []
    for line in polygons:
        closed = line[0] == line[-1] and len(line) > 3
        (x, y), rest = line[0], line[1:-1] if closed else line[1:]
        out.append(f"M{x} {y}")
        for a, b in rest:
            out.append(f"l{a - x} {b - y}")
            x, y = a, b
        if closed:
            out.append("Z")
    return "".join(out)


def outline(data):
    """{"box", "d", "gates"} of a map file's bytes."""
    kinds, lines = read(data)
    walls, gates = [], []
    for part, *ends in lines:
        a, b, c, d = (round(v) for v in (*ST.to_map(*ends[:2]), *ST.to_map(*ends[2:])))
        (gates if kinds[part] else walls).append((a, b, c, d))
    if not walls:
        raise ValueError("no walls")
    xs, ys = [v for w in walls for v in w[0::2]], [v for w in walls for v in w[1::2]]
    out = {"box": [min(xs), min(ys), max(xs), max(ys)], "d": path(chains(walls))}
    if gates:
        out["gates"] = path(chains(gates))
    return out


def map_files(game):
    """{name: path} of the game's map files."""
    folder = os.path.join(game, "Map", "Zone", "Model")
    return {f[:-4]: os.path.join(folder, f) for f in os.listdir(folder) if f.lower().endswith(".qmp") and NAME.fullmatch(f[:-4])}


def wanted(zone_maps, theirs):
    """The floors of dungeon zones that BABEL has no map of."""
    return sorted({f for zone, f in zone_maps.items() if f and f not in theirs and Z.area(int(zone)) >= Z.DUNGEON_FROM})


def main():
    args = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    args.add_argument("game", help="the game's folder")
    game = args.parse_args().game
    with open(os.path.join(storage.DATA_DIR, "zone_maps.json"), encoding="utf-8") as f:
        zones = json.load(f)
    with open(THEIRS, encoding="utf-8") as f:
        theirs = json.load(f)
    files, out = map_files(game), {}
    for name in wanted(zones, theirs):
        if name not in files:
            print(f"{name}: the game has no such file")
            continue
        with open(files[name], "rb") as f:
            try:
                out[name] = outline(f.read())
            except (ValueError, struct.error) as e:
                print(f"{name}: left out: {e}")
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"kept {len(out)} floors: {os.path.getsize(OUT):,} bytes")


if __name__ == "__main__":
    main()

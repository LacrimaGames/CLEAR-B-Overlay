"""Fetch the dungeon and quest data from MegaTen Player Tools (BABEL, by Rubito; MIT licence) and keep
what CLEAR-B Overlay uses in assets/megaten:

  dungeons.json        each dungeon's enemies (bosses marked), their level, HP and affinities, the
                       drops and chests with chances, and the names of the items in them
  dungeon-guides.json  what to do in each dungeon: its ways through it ("stories"), step by step, and the
                       places on its maps they are about; for the rest, the mechanics as text ("outcomes")
  guide-maps.json      those maps: {file: {"box", "d", "gates"}}, the walls and the doors as outlines
  quest-guide.json     every quest's steps: who to talk to and where, the answers, the kill goals
  digitalize.json      Digitalize: each family's name, what unlocks it and the level each of its
                       demons needs; the special demons any one of a few family levels lets you take
  digi-gear.json       the gear that adds Digitalize Duration: by item (its characteristics, its
                       appearance bonus), the sets, and the tarots and soul stones (by enchant number)
  enchants.json        every tarot and soul stone by the enchant number an item record holds: its word
                       in a piece's name, the slot a soul stone is for, and its effects in the game's
                       own words (BABEL's enchant table, enchants-game.tsv)
  fusion.json          the fusion rules (its Fusion Planner's fusion-data.json, without the tri-fusion
                       tables and the pictures): the demons (number, name, race, family, level,
                       alignment, base form, flags, Mitama form), the race chart, the elementals' and
                       Mitamas' rules, the special fusions and the plugins they need
  npc-pictures.json    the NPCs' faces for the quest tracker ({NPC id: file}), the files in
  npc-pictures/        npc-pictures (small PNGs)
  LICENSE.txt          their licence (it must come along with the data)
  SOURCE.txt           where and when it was taken

Run before a release:  py -3.14 tools/update_megaten_data.py  [--from <folder with the files>]
Only the guides and their maps:  ... --guides
"""
import argparse
import concurrent.futures
import datetime
import json
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from imagine_overlay import tls  # noqa: E402

REPO = "carlosrijo/megaten-player-tools"
RAW = f"https://raw.githubusercontent.com/{REPO}/{{ref}}/{{path}}"
FILES = {"dungeons.json": "app/ui/dungeons.json", "dungeon-guides.json": "app/ui/dungeon-guides.json",
         "quest-guide.json": "app/ui/quest-guide.json", "digi-planner.json": "app/ui/digi-planner.json",
         "gear-db.json": "app/ui/gear-db.json", "enchants-game.tsv": "reference/enchants-game.tsv",
         "fusion-data.json": "app/ui/fusion-data.json",
         "LICENSE": "LICENSE"}
OUT = os.path.join(ROOT, "assets", "megaten")


def fetch(path, ref):
    with urllib.request.urlopen(RAW.format(ref=ref, path=path), timeout=60, context=tls.context()) as r:
        return r.read()


def latest_commit():
    url = f"https://api.github.com/repos/{REPO}/commits?per_page=1"
    with urllib.request.urlopen(url, timeout=30, context=tls.context()) as r:
        return json.loads(r.read())[0]["sha"]


def trim_dungeons(data):
    """Only what the Dungeon Guide shows: no skills or stats; items by name. The enemies' and
    items' icons by the name of the game's own picture ("icon_D3_08_007a": Interface\tga), which
    the app reads from the game folder."""
    mob_fields = ("name", "race", "level", "hp", "aff")
    used_mobs, used_items = set(), set()
    places = []
    for d in data["dungeons"]:
        place = {k: d[k] for k in ("name", "kind", "from", "areas", "levels") if k in d}
        place["mobs"] = []
        for m in d.get("mobs") or ():
            ref = {k: m[k] for k in ("m", "boss", "where", "own", "drops") if k in m}
            used_mobs.add(m["m"])
            used_items.update(x["i"] for x in m.get("drops") or ())
            place["mobs"].append(ref)
        for k in ("bossChest", "chests", "rewards", "shared"):
            if d.get(k):
                place[k] = d[k]
                used_items.update(x["i"] for x in d[k])
        places.append(place)
    mobs = {}
    for k, v in data["mobs"].items():
        if k in used_mobs:
            mobs[k] = {f: v[f] for f in mob_fields if f in v}
            if icon_name(v.get("icon")):
                mobs[k]["icon"] = icon_name(v["icon"])
    items = {str(i): data["items"][str(i)][0] for i in sorted(used_items) if str(i) in data["items"]}
    icons = {str(i): icon_name(data["items"][str(i)][2]) for i in sorted(used_items)
             if str(i) in data["items"] and len(data["items"][str(i)]) > 2 and icon_name(data["items"][str(i)][2])}
    return {"generatedAt": data.get("generatedAt"), "dungeons": places, "mobs": mobs, "items": items,
            "itemIcons": icons}


PLACE_KEYS = ("map", "kind", "at", "tip", "label", "name", "color")
MAP_FILE = re.compile(r"[A-Z0-9_]+")


def _token(t):
    out = {k: t[k] for k in ("kind", "name", "n", "note", "place", "to", "gives") if t.get(k) is not None}
    icon = icon_name(t.get("icon"))
    return {**out, "icon": icon} if icon else out


def trim_guides(data):
    """What to do in each dungeon, for the Dungeon Guide (guides/steps.py). A guide with maps: its "maps",
    "places" and "stories" as BABEL has them, but each step once ("steps"; a story holds their numbers:
    most stories share most of their steps), and the pictures by the game's own names. A guide without:
    its "outcomes", as they are."""
    guides = []
    for g in data["guides"]:
        out = {k: g[k] for k in ("name", "from") if g.get(k)}
        if not g.get("stories"):
            if g.get("outcomes"):
                guides.append({**out, "outcomes": g["outcomes"]})
            continue
        out["maps"] = [{k: m[k] for k in ("id", "label", "file")} for m in g["maps"]]
        out["places"] = {}
        for key, p in g["places"].items():
            place = {k: p[k] for k in PLACE_KEYS if p.get(k)}
            icon = icon_name(p.get("icon"))
            out["places"][key] = {**place, "icon": icon} if icon else place
        steps, numbers = [], {}
        out["stories"] = []
        for s in g["stories"]:
            story = {k: s[k] for k in ("result", "fails", "inferred") if s.get(k)}
            story["steps"] = []
            for c in s["chapters"]:
                step = {k: c[k] for k in ("title", "text", "more", "show", "map", "optional") if c.get(k)}
                rows = []
                for r in c.get("rows") or ():
                    row = {"label": r.get("label") or "", "tokens": [_token(t) for t in r.get("tokens") or ()]}
                    if r.get("mixes"):
                        row["mixes"] = [{"parts": [_token(t) for t in m["parts"]], **({"to": m["to"]} if m.get("to") else {})}
                                        for m in r["mixes"]]
                    rows.append(row)
                if rows:
                    step["rows"] = rows
                key = json.dumps(step, sort_keys=True)
                if key not in numbers:
                    numbers[key] = len(steps)
                    steps.append(step)
                story["steps"].append(numbers[key])
            out["stories"].append(story)
        out["steps"] = steps
        if g.get("prep"):
            out["prep"] = g["prep"]
        guides.append(out)
    return {"generatedAt": data.get("generatedAt"), "source": data.get("source"), "guides": guides}


def fetch_maps(guides, ref, folder=None):
    """{file: {"box", "d", "gates"}} of every map the trimmed `guides` name."""
    files = sorted({m["file"] for g in guides["guides"] for m in g.get("maps") or ()})

    def get(name):
        if not MAP_FILE.fullmatch(name):
            raise ValueError(f"not a map file's name: {name!r}")
        if folder:
            with open(os.path.join(folder, "guide-maps", name + ".json"), "rb") as f:
                return name, json.loads(f.read())
        return name, json.loads(fetch(f"app/ui/guide-maps/{name}.json", ref))
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        found = dict(pool.map(get, files))
    if any(m.get("unit") != 20 for m in found.values()):
        raise ValueError("a map in another scale than 20 of the game's units: guides/steps.py UNIT")
    return {name: {k: m[k] for k in ("box", "d", "gates") if m.get(k)} for name, m in found.items()}


def keep(name, value):
    with open(os.path.join(OUT, name), "w", encoding="utf-8", newline="\n") as f:
        json.dump(value, f, ensure_ascii=False, separators=(",", ":"))
    print(f"kept {name}: {os.path.getsize(os.path.join(OUT, name)):,} bytes")


def write_source(ref, only_guides=False):
    """SOURCE.txt: the commit and the day everything was taken, and the guides' own if they are newer."""
    path = os.path.join(OUT, "SOURCE.txt")
    today = datetime.date.today().isoformat()
    text = (f"From MegaTen Player Tools (BABEL) by Rubito: https://github.com/{REPO}\n"
            f"Commit: {ref}\nTaken: {today}\n"
            "Licence: MIT (LICENSE.txt). Cut down to what CLEAR-B Overlay uses (tools/update_megaten_data.py).\n")
    if only_guides:
        with open(path, encoding="utf-8") as f:
            text = "".join(line for line in f if not line.startswith("The dungeon guides and maps:"))
        text += f"The dungeon guides and maps: commit {ref}, taken {today}\n"
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def trim_digitalize(data):
    """Only what the Digitalize hover box shows (digitalize.py): {"families": {family: {"name",
    "unlock": [[family, level]], "demons": {base demon: level}, "time": {assist: minutes}}},
    "special": {base demon: [[family, level]]}}, families, demons and assists by the game's own
    numbers ("time": the assists that make a Digitalize last longer, "Duration time +2 minutes")."""
    families = {}
    for r in data["races"]:
        time = {}
        for _, choices in r.get("assists") or ():
            for assist, text in choices:
                found = re.match(r"Duration time \+(\d+) minutes?$", str(text))
                if found:
                    time[str(assist)] = int(found.group(1))
        families[str(r["id"])] = {"name": r["name"], "unlock": [[int(a), int(b)] for a, b in r.get("unlock") or ()],
                                  "demons": {str(d[0]): int(d[2]) for d in r.get("demons") or ()}, "time": time}
    special = {str(s[0]): [[int(a), int(b)] for a, b in s[4]] for s in data.get("special") or ()}
    return {"cap": data.get("cap"), "plainCap": data.get("plainCap"), "families": families, "special": special}


DIGI_TEXT = re.compile(r"Digitalize Duration \+(\d+)%(?: \((.*)\))?$")


def digi_of(texts):
    """The Digitalize Duration % in a list of BABEL's effect texts ("Digitalize Duration +10%"):
    (plain %, [[%, condition]]) - a condition is the text in brackets ("needs Class 9 Pursuit")."""
    plain, conditional = 0, []
    for text in texts or ():
        found = DIGI_TEXT.match(str(text).strip())
        if not found:
            continue
        if found.group(2):
            conditional.append([int(found.group(1)), re.sub(r";? *from the game's text$", "", found.group(2))])
        else:
            plain += int(found.group(1))
    return plain, conditional


def trim_digi_gear(gear_db, enchants_tsv):
    """The gear that adds Digitalize Duration (digitalize.py), from BABEL's gear database and
    enchant table: {"special": {item: %}, the characteristics of an item (a fused piece: of its
    special-effect item); "appearance": {item: %}, an item's appearance bonus (while worn);
    "sets": [[[item, ...] per piece (any one of: the male and female versions), %]];
    "enchants": {"t<number>" / "s<number>": % or [%, condition]}, a tarot or soul stone by the
    enchant number an item record holds}. A value with a condition ("needs Class 9 Pursuit")
    isn't counted, only told."""
    items = gear_db["items"]
    by_name = {}
    for item in items:
        by_name.setdefault(item.get("name"), []).append(int(item["id"]))
    special, appearance, sets, seen = {}, {}, [], set()
    for item in items:
        iid = int(item["id"])
        plain, _ = digi_of(item.get("effects"))
        if plain:
            special[str(iid)] = plain
        plain, _ = digi_of(item.get("appearance"))
        if plain:
            appearance[str(iid)] = plain
        for group in item.get("sets") or ():
            plain, _ = digi_of(group.get("effects"))
            pieces = [by_name.get(item.get("name"), [iid])] + [by_name.get(n, []) for n in group.get("with") or ()]
            if not plain or not all(pieces):
                continue
            key = (frozenset(frozenset(p) for p in pieces), plain)
            if key not in seen:
                seen.add(key)
                sets.append([sorted(sorted(p) for p in pieces), plain])
    by_crystal = {int(i["id"]): i for i in items}
    enchants = {}
    for line in enchants_tsv.splitlines():
        cols = line.split("\t")
        if len(cols) < 4 or not cols[0].isdigit() or cols[3] not in ("tarot", "soul") or not cols[2].isdigit():
            continue
        plain, conditional = digi_of((by_crystal.get(int(cols[2])) or {}).get(cols[3]))
        key = ("t" if cols[3] == "tarot" else "s") + cols[0]
        if plain:
            enchants[key] = plain
        elif conditional:
            enchants[key] = conditional[0]
    return {"special": special, "appearance": appearance, "sets": sets, "enchants": enchants}


ENCHANT_TEXT = 9                # enchants-game.tsv: the column of the game's own text (" / " between lines)
SLOT_LINE = re.compile(r"^-\s*(.+?)\s*-$")
GOES_ON = re.compile(r"(,|\b(and|or|with|the|of|to|by|for|a|an|is|are|in|on|at|from|while|when))$", re.I)
CONDITION = re.compile(r"^(When|If|While|Against|For every)\b")


def _joined(lines):
    """The game's lines with a sentence broken over two put back together (the next one starts in
    lower case, or this one ends on a comma or a word like "and")."""
    out = []
    for x in lines:
        unfinished = bool(out) and bool(out[-1]) and CONDITION.match(out[-1]) is not None \
            and not out[-1].endswith((":", ".", ",")) and not re.search(r"\d", out[-1]) \
            and not CONDITION.match(x or "")         # (a condition broken over two lines: "... of the Great")
        if out and x and out[-1] and not out[-1].endswith(":") and (x[0].islower() or GOES_ON.search(out[-1])
                                                                     or unfinished):
            out[-1] = out[-1] + " " + x
        else:
            out.append(x)
    return out


def trim_enchants(enchants_tsv):
    """{"t<number>" / "s<number>": {"w": its word in a piece's name, "for": the slot a soul stone
    goes on ("Ring"; or absent), "e": [its effects, a line each, in the game's words; "If Player is
    LAW:" heads the lines under it]}} of every tarot and soul stone, by the enchant number an item
    record holds (equip.py, analyze.py). One with no text is left out."""
    out = {}
    for line in enchants_tsv.splitlines():
        cols = line.split("\t")
        if len(cols) <= ENCHANT_TEXT or not cols[0].isdigit() or cols[3] not in ("tarot", "soul"):
            continue
        lines = [x.strip() for x in cols[ENCHANT_TEXT].split(" / ")]
        entry = {"w": cols[4].strip().lstrip("@").strip()}
        if lines and SLOT_LINE.match(lines[0]):
            entry["for"] = SLOT_LINE.match(lines.pop(0)).group(1)
        effects = []
        for x in _joined(lines):
            if x and not (effects and effects[-1] == x):
                effects.append(x)
        if not effects or effects == ["does nothing, silly!"]:
            continue
        entry["e"] = effects
        out[("t" if cols[3] == "tarot" else "s") + cols[0]] = entry
    return out


def trim_fusion(data):
    """The fusion rules fusion.py uses: the demons without their pictures, the plugins' names."""
    keep = ("races", "families", "raceOrder", "raceMap", "elemAdjust", "elemMitama", "elementals", "mitamas",
            "rangeFlag", "specials")
    out = {k: data[k] for k in keep}
    out["demons"] = [row[:9] for row in data["demons"]]
    out["plugins"] = {k: v.get("name", "") for k, v in data["plugins"].items()}
    return out


def icon_name(path):
    """"dungeon-icons/icon_D3_08_007a.png" -> "icon_D3_08_007a" (None if it isn't one)."""
    name = os.path.splitext(os.path.basename(str(path or "")))[0]
    return name if name.startswith("icon_") and name.replace("_", "").isalnum() else None


def fetch_faces(ref, folder=None):
    """The NPCs' faces: npc-pictures.json and each picture it names, into OUT (from `folder`'s
    npc-pictures.json and npc-pictures/ if given)."""
    def get(path):
        if folder:
            with open(os.path.join(folder, path.replace("app/ui/", "")), "rb") as f:
                return f.read()
        return fetch(path, ref)
    faces = json.loads(get("app/ui/npc-pictures.json"))
    keep, files = {}, {}
    for npc, path in faces.items():
        name = os.path.basename(str(path))
        if not name.lower().endswith(".png") or "/" in name or "\\" in name:
            continue
        keep[str(npc)] = name
        files[name] = "app/ui/" + str(path)
    out = os.path.join(OUT, "npc-pictures")
    os.makedirs(out, exist_ok=True)
    for name, path in sorted(files.items()):
        try:
            data = get(path)
        except OSError as e:          # (named in their list, but not in their repository: HTTP 404)
            data = b""
            print(f"  {name}: {e}")
        if not data.startswith(b"\x89PNG"):
            print(f"  {name}: not a PNG, left out")
            keep = {k: v for k, v in keep.items() if v != name}
            continue
        with open(os.path.join(out, name), "wb") as f:
            f.write(data)
    with open(os.path.join(OUT, "npc-pictures.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(keep, f, separators=(",", ":"))
    print(f"kept {len(files)} NPC pictures for {len(keep)} NPCs")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="folder", help="a folder holding the files already (no download)")
    ap.add_argument("--guides", action="store_true", help="only the dungeon guides and their maps")
    args = ap.parse_args()
    ref = "local" if args.folder else latest_commit()
    if args.guides:
        if args.folder:
            with open(os.path.join(args.folder, "dungeon-guides.json"), "rb") as f:
                guides = trim_guides(json.loads(f.read()))
        else:
            guides = trim_guides(json.loads(fetch(FILES["dungeon-guides.json"], ref)))
        maps = fetch_maps(guides, ref, args.folder)
        keep("dungeon-guides.json", guides)
        keep("guide-maps.json", maps)
        write_source(ref, only_guides=True)
        return
    raw = {}
    for name, path in FILES.items():
        if args.folder:
            with open(os.path.join(args.folder, name), "rb") as f:
                raw[name] = f.read()
        else:
            raw[name] = fetch(path, ref)
        print(f"{name}: {len(raw[name]):,} bytes")
    os.makedirs(OUT, exist_ok=True)
    dungeons = trim_dungeons(json.loads(raw["dungeons.json"]))
    guides = trim_guides(json.loads(raw["dungeon-guides.json"]))
    quests = json.loads(raw["quest-guide.json"])
    digitalize = trim_digitalize(json.loads(raw["digi-planner.json"]))
    digi_gear = trim_digi_gear(json.loads(raw["gear-db.json"]), raw["enchants-game.tsv"].decode("utf-8"))
    fusion = trim_fusion(json.loads(raw["fusion-data.json"]))
    enchants = trim_enchants(raw["enchants-game.tsv"].decode("utf-8"))
    for name, value in (("dungeons.json", dungeons), ("dungeon-guides.json", guides), ("quest-guide.json", quests),
                        ("digitalize.json", digitalize), ("digi-gear.json", digi_gear), ("fusion.json", fusion),
                        ("enchants.json", enchants), ("guide-maps.json", fetch_maps(guides, ref, args.folder))):
        keep(name, value)
    fetch_faces(ref, args.folder)
    with open(os.path.join(OUT, "LICENSE.txt"), "wb") as f:
        f.write(raw["LICENSE"])
    write_source(ref)


if __name__ == "__main__":
    main()

"""The community spreadsheet "SnowSheet: New Moon Gear Reference" (by Darkpawra), saved as .xlsx:
every gear row of its dungeon, fragment exchange and quest tabs, matched to the game's item
numbers, and merged into the Item Lookup's data. It is the more up-to-date of the two sheets, so
its slots win; the DataTickets sheet (from the game files) fills what it leaves out.

  rows(xlsx)                      every item row: its tab, plate, ticket, names, Item ID, type,
                                  M/F and its three slots (Slot 1 the set or appearance bonus,
                                  Slot 2 the basic features, Slot 3 the characteristics)
  match(rows, items, tickets, game_names)
                                  each row's game item numbers, and how they were found
  merge(items, tickets, rows, game_names)
                                  the lookup's items with the SnowSheet's slots, places and names

No Excel library: an .xlsx is a zip of XML. Its pictures (most of its size) are never read.
"""
import collections
import difflib
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
ID = re.compile(r"Item\s*ID\s*:?\s*(\d+(?:\s*,\s*\d+)*)", re.I)     # "Item ID: 22174, 22175" (M, F)
NOT_GEAR = ("Landing Page", "Run Labels for Copying", "Blank for Copying", "Style Guide")
# the gear tabs' columns: ticket, the ticket picked inside it, item, type, M/F, Slot 2, Slot 3, Slot 1
COLUMNS = {"dt": 2, "sub": 3, "item": 4, "type": 5, "mf": 6, "s2": 7, "s3": 8, "s1": 9}
COLUMNS_WIP = {"dt": 2, "sub": None, "item": 3, "type": 4, "mf": 5, "s2": 6, "s3": 7, "s1": 8}
VALUE_PACK = re.compile(r"^(Bronze|Silver|Gold|Unknown Plate|Normal)\b.*\(Value Pack", re.I)
DEFENSE = re.compile(r"^(PDEF|MDEF)\(")                   # the game files' defense: the SnowSheet never lists it


# ---------------------------------------------------------------- reading the .xlsx

def _col_row(ref):
    m = re.match(r"([A-Z]+)(\d+)", ref)
    col = 0
    for ch in m.group(1):
        col = col * 26 + ord(ch) - 64
    return col, int(m.group(2))


def _text(node):
    return "".join(t.text or "" for t in node.iter("{%s}t" % NS["m"]))


def sheets(path):
    """[(tab name, {(column, row): text})] with each merged range's text in every cell it covers."""
    z = zipfile.ZipFile(path)
    shared = [_text(si) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS)]
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    out = []
    for s in ET.fromstring(z.read("xl/workbook.xml")).find("m:sheets", NS):
        target = rels[s.get(RID)].lstrip("/")
        root = ET.fromstring(z.read(target if target.startswith("xl/") else "xl/" + target))
        cells = {}
        for c in root.iter("{%s}c" % NS["m"]):
            v = c.find("m:v", NS)
            if c.get("t") == "s" and v is not None:
                text = shared[int(v.text)]
            elif c.get("t") == "inlineStr":
                text = _text(c)
            elif v is not None:
                text = v.text
            else:
                continue
            if text and text.strip():
                cells[_col_row(c.get("r"))] = text
        for m in root.iter("{%s}mergeCell" % NS["m"]):
            a, b = m.get("ref").split(":")
            (c1, r1), (c2, r2) = _col_row(a), _col_row(b)
            v = cells.get((c1, r1))
            if v is not None:
                for col in range(c1, c2 + 1):
                    for row in range(r1, r2 + 1):
                        cells.setdefault((col, row), v)
        out.append((s.get("name"), cells))
    return out


def _named(text):
    """'Name\\nItem ID: 123, 124' -> ([names], [123, 124])."""
    names, numbers_ = [], []
    for line in (text or "").split("\n"):
        line = line.strip()
        m = ID.search(line)
        if m:
            numbers_ += [int(n) for n in re.findall(r"\d+", m.group(1))]
        elif line:
            names.append(line)
    return names, numbers_


def _lines(text):
    out = [s.strip() for s in (text or "").split("\n")]
    while out and not out[0]:
        out.pop(0)
    while out and not out[-1]:
        out.pop()
    return out


def rows(path):
    """Every item row of the gear tabs (see the module's docstring)."""
    out = []
    for tab, cells in sheets(path):
        if tab in NOT_GEAR or tab.startswith("Vanities"):
            continue
        cols = COLUMNS_WIP if tab.startswith("Saien") else COLUMNS
        last = max((r for _, r in cells), default=0)
        plate = ""
        for r in range(2, last + 1):
            item = cells.get((cols["item"], r))
            dt = cells.get((cols["dt"], r))
            texts = {v for (c, rr), v in cells.items() if rr == r}
            if len(texts) == 1 and (dt or item):
                plate = next(iter(texts)).strip()           # a plate heading across the row: "Gold - WILDCAT",
                continue                                    # "Dark Babel Door - 666: Abaddon"
            if not item:
                continue
            names, given = _named(item)
            if names and VALUE_PACK.match(names[0]):
                plate = names[0]
                continue
            dt_names, dt_ids = _named(dt) if dt else ([], [])
            sub_names, sub_ids = _named(cells.get((cols["sub"], r))) if cols["sub"] else ([], [])
            out.append({"tab": tab, "plate": plate, "dt": dt_names, "dt_id": (dt_ids or [None])[0],
                        "sub": sub_names, "sub_id": (sub_ids or [None])[0], "names": names,
                        "id": (given or [None])[0], "more_ids": given[1:],
                        "type": " / ".join(_lines(cells.get((cols["type"], r)))),
                        "mf": (cells.get((cols["mf"], r)) or "").strip(),
                        "s1": _lines(cells.get((cols["s1"], r))), "s2": _lines(cells.get((cols["s2"], r))),
                        "s3": _lines(cells.get((cols["s3"], r)))})
    return out


# ---------------------------------------------------------------- matching rows to item numbers

def norm(s):
    s = unicodedata.normalize("NFKC", s or "").casefold()
    s = s.replace("’", "'").replace("‘", "'").replace("♂", "m").replace("♀", "f")
    return re.sub(r"[\s\-_・·.,:;!?'\"()\[\]（）「」【】]+", "", s)


def plain(name):
    """A name without its male/female mark: Eyepatch♂, Knuckles(M), Robe・Black (F)."""
    v = re.sub(r"[♂♀]\s*$", "", name.strip())
    v = re.sub(r"\s*[(（]\s*[MFＭＦ]\s*[)）]\s*$", "", v)
    return v.replace("・", " (", 1) + ")" if "・" in v and not v.endswith(")") else v


KIND_WORDS = {
    "Top": "jacket coat top tops robe robes shirt dress suit suits vest vestments uniform avatar undergarment "
           "undergarments cloth clothes clothing armor gusoku longcoat blazer tuxedo kimono".split(),
    "Bottom": "slacks skirt pants bottom bottoms miniskirt shorts trousers hakama".split(),
    "Shoes": "shoes boots pumps sandals heels geta loafers".split(),
    "Gloves": "gloves glove mittens bracelet armguards armguard gauntlets scrunchie".split(),
    "Head": "hat cap veil helm helmet kabuto headgear beret hairpin headset crown hood tiara headband browband "
            "hachigane mask".split(),
    "Face": "shades eyepatch glasses goggles mask visor".split(),
    "Back": "wing wings cloak mantle cape".split(),
}
JP_WORDS = {
    "Top": "ジャケット シャツ コート ドレス スーツ ベスト ローブ トップス アバター クロース ブレザー 制服 衣 鎧 具足".split(),
    "Bottom": "スラックス スカート パンツ ボトムス".split(),
    "Shoes": "シューズ ブーツ パンプス ミュール サンダル".split(),
    "Gloves": "グローブ グラップル 小手 ブレスレット".split(),
    "Head": "ハット キャップ ヴェール ヘッド 帽 兜 ベレー".split(),
    "Face": "マスク 仮面 グラス アイパッチ".split(),
    "Back": "ウイング ウィング 翼 マント".split(),
}


def kinds(name):
    """The pieces a name says it is: {"Shoes"} for 'Force Boots (Black)' or 'スプラッタブーツ'."""
    words = set(re.findall(r"[a-z]+", (name or "").casefold()))
    out = {k for k, ws in KIND_WORDS.items() if words & set(ws)}
    return out | {k for k, ws in JP_WORDS.items() if any(w in (name or "") for w in ws)}


PIECES = ("Head", "Face", "Top", "Bottom", "Gloves", "Shoes", "Back", "Neck", "Earring", "Ring", "Talisman",
          "Extra", "COMP", "Weapon", "Epitaph")
WEAPONS = {"2-Hand", "1-Hand", "Handgun", "Rifle", "Shotgun", "Spear", "Stabbing", "Primitive", "Martial-Arts", "Axe"}
SAME_PIECE = {"Comp": "COMP", "Ear": "Earring", "Hat": "Head"}
NAME_PIECES = (("Earring", ("earring", "earing")), ("Ring", ("ring",)),
               ("Neck", ("necklace", "pendant", "rosary", "rosario", "carcanet")), ("COMP", ("comp",)))


def piece(kind, *names):
    """The piece an item is, one of PIECES, or "": its SnowSheet type ("Earring", "2-Hand / Slash"
    -> "Weapon"), else what its names say (one piece only: "Force Boots (Black)" -> "Shoes")."""
    kind = (kind or "").split(" / ")[0].split("\n")[0].strip()
    kind = SAME_PIECE.get(kind, kind)
    if kind in WEAPONS:
        return "Weapon"
    if kind in PIECES:
        return kind
    found = set().union(*[kinds(n) for n in names if n])
    if len(found) == 1:
        return next(iter(found))
    if found:
        return ""
    words = " ".join(n.casefold() for n in names if n)
    return next((p for p, ws in NAME_PIECES if any(re.search(rf"\b{w}", words) for w in ws)), "")


def plus(name):
    m = re.search(r"\+\s*(\d*)\s*$", (name or "").strip())
    return (m.group(1) or "+") if m else ""


def numbers(lines):
    return {abs(float(n)) for line in lines for n in re.findall(r"[-+]?\d+(?:\.\d+)?", line)}


def match(snow, items, tickets, game_names, stat=lambda s: s):
    """Each row with "ids" (the game's item numbers) and "how": its Item ID (when the name agrees),
    its name (narrowed by its ticket when several items share it), a near spelling among its
    ticket's items (the same piece, and the same stats unless the spelling is close), or the one
    item of its ticket nothing else took. "conflict" (its Item ID's item has another name),
    "ambiguous" and "unmatched" rows get none. `stat` turns the lookup's S2 codes into words."""
    def name_of(i):
        return game_names.get(str(i)) or (items.get(str(i)) or {}).get("n", "")

    by_name = collections.defaultdict(set)
    for source in (game_names.items(), ((k, v["n"]) for k, v in items.items())):
        for k, v in source:
            by_name[norm(v)].add(int(k))
            if plain(v) != v:
                by_name[norm(plain(v))].add(int(k))
    by_ticket_name = collections.defaultdict(set)
    for t, v in tickets.items():
        for n in (v["n"], game_names.get(str(t), "")):
            if norm(n):
                by_ticket_name[norm(n)].add(t)

    def name_ids(x):
        return set().union(*[by_name.get(norm(n), set()) for n in x["names"]]) if x["names"] else set()

    def ticket_keys(x):
        keys = {str(i) for i in (x["dt_id"], x["sub_id"]) if i and str(i) in tickets}
        for names in (x["sub"], x["dt"]):
            if names and norm(names[0]):
                keys |= by_ticket_name.get(norm(names[0]), set())
        return keys

    def ticket_items(keys):
        return {i for k in keys for _, its in tickets[k]["c"] for i, _ in its}

    def stat_score(x, i):
        a = numbers(x["s2"])
        b = numbers(stat(s) for s in (items.get(str(i)) or {}).get("s2", ()))
        return len(a & b) / len(a | b) if a and b else None

    out = []
    for x in snow:
        x = dict(x, ids=[], how="unmatched")
        named = name_ids(x)
        keys = ticket_keys(x)
        in_ticket = ticket_items(keys)
        if x["id"] and str(x["id"]) in game_names:
            if any(norm(n) == norm(game_names[str(x["id"])]) for n in x["names"]) or not named:
                x["ids"] = [i for i in [x["id"]] + list(x.get("more_ids") or ()) if str(i) in game_names]
                x["how"] = "id"
            else:
                x["how"] = "conflict"
        elif named:
            if len(named) > 2 and named & in_ticket:
                named = named & in_ticket
            if len(named) == 2:                 # two items by that name: the one whose stats agree
                scores = {i: stat_score(x, i) for i in named}
                if all(s is not None for s in scores.values()):
                    a, b = sorted(named, key=lambda i: -scores[i])
                    if scores[a] - scores[b] >= 0.3:
                        named = {a}
            if len(named) <= 2:
                x["ids"], x["how"] = sorted(named), "name"
            else:
                x["how"] = "ambiguous"
        elif in_ticket:
            mine = kinds(" ".join(x["names"])) | ({x["type"]} if x["type"] in KIND_WORDS else set())
            best = []
            for i in in_ticket:
                g = name_of(i)
                k = kinds(g)
                if mine and k and not mine & k:
                    continue                                    # another piece (shoes for a jacket)
                if {plus(n) for n in x["names"]} != {plus(g)}:
                    continue                                    # +5 is not the plain item
                r = max(difflib.SequenceMatcher(None, norm(n), norm(g)).ratio() for n in x["names"]) \
                    if x["names"] else 0
                st = stat_score(x, i)
                if r < 0.85 and not (st is not None and st >= 0.75 and mine and k and mine & k):
                    continue                                    # not close, nor the same piece and stats
                best.append((r + (st or 0) * 0.5, r, st, i, g))
            best.sort(reverse=True)
            if best and best[0][1] < 0.85:
                tied = [b for b in best if b[0] >= best[0][0] - 0.001]
                if len({b[4] for b in tied}) > 1:
                    best = []                                   # two pieces alike: can't tell which
            if best:
                x["ids"] = sorted(b[3] for b in best if b[0] >= best[0][0] - 0.001)
                x["how"] = "ticket-near"
        x["keys"] = sorted(keys)
        out.append(x)
    # a ticket's items no row took: the only one left, or the only one left of the row's piece
    by_ticket = collections.defaultdict(list)
    for x in out:
        for k in x["keys"]:
            by_ticket[k].append(x)
    for k, those in by_ticket.items():
        taken = {i for x in those for i in x["ids"]}
        left = collections.defaultdict(set)
        for _, its in tickets[k]["c"]:
            for i, _ in its:
                if i not in taken:
                    left[name_of(i)].add(i)
        todo = [x for x in those if x["how"] == "unmatched"]
        if len(todo) == 1 and len(left) == 1:
            todo[0]["ids"], todo[0]["how"] = sorted(next(iter(left.values()))), "ticket-left"
            continue
        for x in todo:
            if x["type"] not in KIND_WORDS:
                continue
            fit = [ids for n, ids in left.items() if x["type"] in kinds(n)]
            if len(fit) == 1 and sum(1 for y in todo if y["type"] == x["type"]) == 1:
                x["ids"], x["how"] = sorted(fit[0]), "ticket-left"
    return out


# ---------------------------------------------------------------- merging

WORDING = [                               # the SnowSheet's shorthand, as the lookup words it
    (re.compile(r"\bLB\b"), "Limit Break"),
    (re.compile(r"\bCLS-R\b"), "Close-range"),
    (re.compile(r"\bLNG-R\b"), "Long-range"),
    (re.compile(r"\bCritical Defence\b"), "Critical Defense"),
    (re.compile(r"\bFinal Critical Correction\b"), "Final Crit"),
    (re.compile(r"\bDaamge\b"), "Damage"),
    (re.compile(r"\bCritial\b"), "Critical"),
    (re.compile(r":\s*(?=[+\-−]?\s*(?:\d|Level|Lv))"), " "),   # "Max HP: +20" -> "Max HP +20"
]


THREE = [                                # one line for the three kinds, as three lines (as the game files)
    (re.compile(r"^(Partner's )?(?:Close-range|CLS)(?:-R)?, ?(?:Long-range|LNG)(?:-R)?, ?Spell( Attack)? (.+)$"),
     ("Close-range Attack", "Long-range Attack", "Spell Attack")),
    (re.compile(r"^(Partner's )?Damage Received()? (.+)$"),
     ("Close-range Damage Taken", "Long-range Damage Taken", "Magic Damage Taken")),
    (re.compile(r"^(Partner's )?Damage()? ([+\-−].+)$"), ("Close-range Damage", "Long-range Damage", "Magic Damage")),
]
SAME = [                                 # the game files' words for the same stat
    (re.compile(r"^(Partner's )?Cooldown (?=[+\-−])"), r"\1Cooldown Time "),
    (re.compile(r"^(Partner's )?XP (?=[+\-−])"), r"\1EXP Gained "),
    (re.compile(r"^(Partner's )?Spell Damage (?=[+\-−])"), r"\1Magic Damage "),
    (re.compile(r"^(Partner's )?Macca Gain (?=[+\-−])"), r"\1Macca Gained "),
    (re.compile(r"^(Partner's )?Expertise (?:Earned|Gain) (?=[+\-−])"), r"\1Expertise Gained "),
]


def words(line):
    """A SnowSheet line in the lookup's words: [lines] ("Damage: +8%" is three)."""
    for pattern, new in WORDING:
        line = pattern.sub(new, line)
    line = re.sub(r"\s{2,}", " ", line).strip()
    for pattern, new in SAME:
        line = pattern.sub(new, line)
    for pattern, names in THREE:
        m = pattern.match(line)
        if m:
            return [f"{m.group(1) or ''}{n} {m.group(3)}" for n in names]
    return [line]


def is_note(line):
    """A note under a ticket's name, not a name: "! DATA TICKET IS NOT IMPLEMENTED ...", "Costs 15
    Silver Fragments.", "UNCONFIRMED WHETHER IT DROPS HERE"."""
    line = line.strip()
    letters = re.sub(r"[^A-Za-z]", "", line)
    return line.startswith(("!", "Also ", "You get", "Costs ")) or line.endswith((".", "!")) or \
        (len(letters) > 8 and letters.isupper())


def english(names):
    return next((n for n in names if n.isascii() and re.search(r"[A-Za-z]", n) and not is_note(n)), "")


def place(x):
    """"Dark Babel · Abyss Tower - Alice · Black Lacquered Armor Set DT", and the notes under it."""
    ticket = english(x["sub"]) or english(x["dt"])
    where = " · ".join(p for p in (x["tab"], x["plate"], ticket) if p)
    notes = [n for n in x["dt"] if n.isascii() and n != ticket and (is_note(n) or n is not x["dt"][0])] \
        if x["dt"] else []
    return [where, notes]


def ticket_names(snow, tickets):
    """{ticket number: its English name} of the tickets the SnowSheet names (DataTickets often has
    only the Japanese one)."""
    out = {}
    for x in snow:
        for number, names in ((x["dt_id"], x["dt"]), (x["sub_id"], x["sub"])):
            en = english(names or [])
            if number and str(number) in tickets and en and str(number) not in out:
                out[str(number)] = en
    return out


def merge(items, tickets, snow, game_names, stat=lambda s: s):
    """The lookup's items, the SnowSheet's merged in (a new dict; `items` is left as it was):
    - a slot the SnowSheet fills is its lines ("src" says so), except that S2 keeps the game
      files' defense lines (it never lists defense) and S1 the set's pieces (it names them in words);
    - a slot it leaves empty stays the game files';
    - "from": where it drops (tab, plate, ticket and notes); "en": its English name where the game
      only has a Japanese one; "type" and "mf"; items only the SnowSheet has are added.
    Returns (items, the matched rows)."""
    matched = match(snow, items, tickets, game_names, stat)
    out = {k: dict(v) for k, v in items.items()}
    taken = collections.defaultdict(set)                 # (item, slot) the SnowSheet has filled
    for x in matched:
        for i in x["ids"]:
            k = str(i)
            item = out.get(k)
            if item is None:
                item = out[k] = {"n": game_names.get(k) or english(x["names"]) or x["names"][0],
                                 "s1": [], "s2": [], "s3": [], "t": []}
            game = items.get(k) or {}
            for slot in ("s1", "s2", "s3"):
                if not x[slot] or slot in taken[k]:
                    continue
                taken[k].add(slot)
                lines = [w for s in x[slot] for w in words(s)]
                kept = []
                if slot == "s2":
                    kept = [s for s in game.get("s2", ()) if DEFENSE.match(s)]
                elif slot == "s1":
                    kept = [s for s in game.get("s1", ()) if s.startswith("[") or s.lower().startswith("set equipment")]
                item[slot] = kept + lines
                src = item.setdefault("src", {})
                src[slot] = "snow+game" if kept else "snow"
            where = place(x)
            if where[0] and where[0] not in [w[0] for w in item.setdefault("from", [])]:
                item["from"].append(where)
            if not re.search(r"[A-Za-z]", item["n"]) and not (game_names.get(k) or "").isascii():
                en = english(x["names"])
                if en and "en" not in item:
                    item["en"] = en
            for key in ("type", "mf"):
                if x[key] and key not in item:
                    item[key] = x[key]
    return out, matched

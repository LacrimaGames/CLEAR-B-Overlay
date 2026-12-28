"""Item Lookup: every item a ticket or voucher gives, and the gear the dungeons drop, with its
three slots, searchable.

The data is two community spreadsheets, merged by tools/update_item_lookup.py into
assets/items/item_lookup.json: "SnowSheet: New Moon Gear Reference" (the more up to date: its
slots win, and it says where each item drops) and "DataTickets" (extracted from the game files:
every ticket's choices, and the slots the SnowSheet hasn't). Each item has up to three slots:

  S1  the set: its pieces, then the set bonus
  S2  the basic stats (the sheet's codes, "PDEF(0) +11", shown in words: "Phys. Defense +11")
  S3  the characteristics (special effects)

A line saying who or when for the lines under it ("Partner's", "While Digitalized") is shown as a
small heading. Search a name, an item number or a line, in one slot or all.

Where it shows: Tools, Item Lookup (LookupPage); over the game (LookupPanel, its hotkey Ctrl+I,
with quick settings by its gear); and a label by an item you hover over in your bag, a box, the
Material Tank or another player's bazaar stall (HoverSlots): an item's slots, a ticket's choices
and set bonuses, or an upgrade's base item. All of it reads only: it never clicks or presses anything.
"""
import ctypes
import json
import logging
import os
import re
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

from . import theme as T
from .overlays import placing as PL
from .storage import asset

log = logging.getLogger("item lookup")

PATH = asset(os.path.join("items", "item_lookup.json"))
SLOTS = ("S1", "S2", "S3")
SLOT_NAMES = {"S1": "Set", "S2": "Stats", "S3": "Effects"}
PIECES = ("Head", "Face", "Top", "Bottom", "Gloves", "Shoes", "Back", "Neck", "Earring", "Ring", "Talisman",
          "Extra", "COMP", "Weapon", "Epitaph")     # the Piece filter (an item's "p": tools/snowsheet.py)
SLOT_COLORS = {"S1": "#f0a54a", "S2": "#5fb8f0", "S3": "#c58af9"}
NOTE_COLOR = "#f0a54a"           # an upgrade shown by its base item
MOST = 300                       # results listed at most
TYPING_MS = 180                  # the search runs this long after the last key

# ---------------------------------------------------------------- the stats in words

WORDS = {
    "PDEF": "Phys. Defense", "MDEF": "Mag. Defense", "STR": "Strength", "MAGIC": "Magic", "VIT": "Vitality",
    "INT": "Intelligence", "SPEED": "Speed", "LUCK": "Luck", "HP_MAX": "Max HP", "MP_MAX": "Max MP",
    "HP_REGEN": "HP Regen", "MP_REGEN": "MP Regen", "CLSR": "Close-range Attack", "LNGR": "Long-range Attack",
    "SPELL": "Spell Attack", "SUPPORT": "Support", "RATE_CLSR": "Close-range Damage",
    "RATE_LNGR": "Long-range Damage", "RATE_SPELL": "Magic Damage", "RATE_CLSR_TAKEN": "Close-range Damage Taken",
    "RATE_LNGR_TAKEN": "Long-range Damage Taken", "RATE_SPELL_TAKEN": "Magic Damage Taken",
    "COOLDOWN_TIME": "Cooldown Time", "RATE_XP": "EXP Gained", "RATE_MACCA": "Macca Gained",
    "RATE_EXPERTISE": "Expertise Gained", "RATE_HEAL": "Healing", "RES_STATUS": "Ailment Resistance",
    "CRITICAL": "Critical", "CRIT_DEF": "Critical Defense", "LB_CHANCE": "Limit Break Chance",
    "LB_DAMAGE": "Limit Break Damage", "FINAL_CRIT_CHANCE": "Final Crit", "MOVE2": "Movement Speed",
    "RATE_MAG": "Magnetite Gain", "SUMMON_SPEED": "Summoning Speed",
}
for _code, _word in {"FIRE": "Fire", "ICE": "Ice", "ELEC": "Elec", "FORCE": "Force", "EXPEL": "Expel",
                     "CURSE": "Curse", "ALMIGHTY": "Almighty", "MAGICFORCE": "Magic Force", "MIND": "Mind",
                     "NERVE": "Nerve", "SLASH": "Slash", "SPREAD": "Spread"}.items():
    WORDS[f"RES_{_code}"] = f"{_word} Resistance"
    WORDS[f"BOOST_{_code}"] = f"{_word} Boost"
PERCENT = {"LB_CHANCE", "LB_DAMAGE", "FINAL_CRIT_CHANCE"}     # flat numbers that are percentages
STAT = re.compile(r"^([A-Z_0-9]+)\(([012])\)\s*([+-]?\d+(?:\.\d+)?)$")
QUALIFIERS = ("To all Party members", "While Digitalized", "Partner's")


def stat(text):
    """'PDEF(0) +11' -> 'Phys. Defense +11'; (1) a percentage; (2) a percentage applied last."""
    m = STAT.match(text.strip())
    if not m:
        return text.strip()
    code, kind, value = m.groups()
    if not value.startswith(("+", "-")):
        value = "+" + value
    unit = {"0": "%" if code in PERCENT else "", "1": "%", "2": "% (applied last)"}[kind]
    return f"{WORDS.get(code, code)} {value}{unit}"


def is_heading(line):
    """A line that says who or when for the lines under it ("Partner's", "When using Fire Skills,")."""
    s = line.strip()
    if s in QUALIFIERS or s.endswith((",", ":", "'s")):
        return True
    return s.startswith(("When ", "While ", "Against ")) and not re.search(r"[+-]\d", s)


# ---------------------------------------------------------------- the data

SOURCE_NAMES = {"snow": "SnowSheet", "snow+game": "SnowSheet + game files", None: "game files"}
SAME_WORDS = (("limit break power", "limit break damage"),)     # one stat, two names: either finds both
UPGRADE = re.compile(r"\s*\+\s*\d*\s*$")                         # "White Shoes + 1", "DBOR-BLACK+"


def searchable(text):
    text = text.casefold()
    for a, b in SAME_WORDS:
        text = text.replace(a, b)
    return text


class Item:
    __slots__ = ("number", "name", "other", "slots", "tickets", "text", "src", "places", "kind", "names",
                 "where", "piece")

    def __init__(self, number, raw, game_name=None, same=None):
        """`same(x)`: the one shared copy of an equal string or tuple (Data's: thousands of lines
        repeat, "Set Bonus:", "Close-range Damage +8%")."""
        same = same or (lambda x: x)
        self.number = number
        sheet = (raw.get("n") or "").strip()
        english = (raw.get("en") or "").strip()
        # the sheet's name in English, else the game's English one, else the SnowSheet's, else the
        # sheet's (in Japanese)
        if sheet and sheet.isascii():
            self.name = sheet
        elif game_name and game_name.isascii() and game_name.strip():
            self.name = game_name.strip()
        elif english:
            self.name = english
        else:
            self.name = sheet or (game_name or "").strip() or f"Item {number}"
        self.other = next((n for n in (sheet, (game_name or "").strip()) if n and n != self.name), "")
        pieces = [x.strip("[]").strip() for x in raw.get("s1", ()) if x.startswith("[")]
        bonus = [x for x in raw.get("s1", ()) if not x.startswith("[") and not x.lower().startswith("set equipment")]
        s1 = ([("line", "Set: " + ", ".join(pieces))] if pieces else []) + _tagged(bonus)
        s2 = _tagged([stat(x) for x in raw.get("s2", ())])
        s3 = _tagged(raw.get("s3", ()))
        self.slots = {k: same(tuple(same((kind, same(t))) for kind, t in v))
                      for k, v in (("S1", s1), ("S2", s2), ("S3", s3))}
        self.tickets = tuple(int(t) for t in raw.get("t", ()))
        src = raw.get("src") or {}
        self.src = same(tuple((k, src.get(k.lower())) for k in SLOTS))
        self.places = same(tuple(same((same(p[0]), same(tuple(same(n) for n in (p[1] if len(p) > 1 else ())))))
                                 for p in raw.get("from", ()) if p))
        self.kind = same(" · ".join(x for x in (raw.get("type", "").replace("\n", " / "), raw.get("mf", ""))
                                    if x and x != "N/A"))
        self.name, self.other = same(self.name), same(self.other)
        self.piece = same(raw.get("p") or "")         # one of PIECES, or "" (not known)
        self._searchable(same)

    def _searchable(self, same=lambda x: x):
        """What a search looks through, lower case: its names (and number), each slot's lines (one
        string, a line each) and the places it drops."""
        self.names = searchable(f"{self.name}\n{self.other}")
        self.text = {k: same("\n".join(searchable(t) for kind, t in v if kind == "line")) for k, v in self.slots.items()}
        self.where = same("\n".join(p.casefold() for p, _ in self.places))

    def source(self, slot):
        return dict(self.src).get(slot)

    def lines(self, slot=None):
        """(slot, line) of its lines (not the headings), of one slot or all."""
        return [(k, t) for k in SLOTS if slot in (None, k) for kind, t in self.slots[k] if kind == "line"]

    def empty(self):
        return not any(self.slots.values())


class Fused:
    """A piece as it is: an SI'd one (other pieces of its kind fused into it gave it their S2 and/or
    S3; its S1 is always its own), or one with a tarot or soul stone, or one the sheets don't have.
    `slots`: {slot: (the item number it comes from, or None: its own; that item's name; its lines of
    that slot, or None: not known)}; `item`: its Item, or None (not in the sheets); `where` it is
    (Bag, a box's name, a gear slot); `worn`; `tarot`, `soul`: its tarot's and soul stone's numbers
    (enchants.NONE: none)."""
    __slots__ = ("number", "item", "name", "slots", "where", "worn", "tarot", "soul", "slot_name")

    def __init__(self, number, item, name, slots, where="", worn=False, tarot=0, soul=0, slot_name=""):
        self.number, self.item, self.name, self.slots = number, item, name, slots
        self.where, self.worn, self.tarot, self.soul = where, worn, tarot, soul
        self.slot_name = slot_name              # (its gear slot's name, for one not in the sheets)

    @property
    def key(self):
        return (self.number,) + tuple(self.slots[k][0] for k in SLOTS) + (self.tarot, self.soul)

    @property
    def kind(self):
        if self.item is not None:
            return self.item.kind
        return " · ".join(x for x in (self.slot_name, "not in the sheets") if x)

    def enchanted(self):
        from .enchants import NONE
        return self.tarot not in NONE or self.soul not in NONE

    def fused_slots(self):
        return [k for k in SLOTS if self.slots[k][0] is not None]


def _tagged(lines):
    return [("head" if is_heading(x) else "line", x) for x in lines]


def _line_at(blob, text):
    """The index of the line of `blob` ("\\n" between them) that has `text`, or None."""
    at = blob.find(text)
    return None if at < 0 else blob.count("\n", 0, at)


class Data:
    def __init__(self, raw, game_names=None):
        game_names = game_names or {}
        self.game_names = game_names
        shared = {}
        same = lambda x: shared.setdefault(x, x)          # noqa: E731  (one copy of each equal line)
        self.items = {int(k): Item(int(k), v, game_names.get(str(k)), same)
                      for k, v in (raw.get("items") or {}).items()}
        self.tickets = {int(k): v for k, v in (raw.get("tickets") or {}).items()}
        self.source = raw.get("source") or {}
        self._pieces_in_english(same)
        self.order = sorted(self.items.values(), key=lambda i: (not i.name.isascii(), i.name.casefold(), i.number))
        self._by_name = None
        self._sharing = None           # (name -> the items with it: number_for)

    def _pieces_in_english(self, same=lambda x: x):
        """A set's pieces the sheet names in Japanese, by their English names where an item has one."""
        english = {i.other: i.name for i in self.items.values() if i.other and i.name.isascii()}
        for item in self.items.values():
            s1 = item.slots["S1"]
            if s1 and s1[0][1].startswith("Set: ") and not s1[0][1].isascii():
                pieces = [english.get(p, p) for p in s1[0][1][5:].split(", ")]
                item.slots = dict(item.slots, S1=same((same(("line", same("Set: " + ", ".join(pieces)))),) + s1[1:]))
                item._searchable(same)

    def ticket_name(self, number):
        """Its name in English where one is known (the sheet's, the game's, the SnowSheet's)."""
        ticket = self.tickets.get(number) or {}
        names = [ticket.get("n") or "", self.game_names.get(str(number)) or "", ticket.get("en") or ""]
        return next((n for n in names if n and n.isascii()), next((n for n in names if n), f"Ticket {number}"))

    def search_counted(self, text, slot=None, most=MOST, piece=None):
        """([(Item, the line that matched ("" for a name or number))], how many there are in all)
        of `text` in a name, an item number or a line (of `slot` only, when given), or where it
        drops ("Drops: ..."): names first, at most `most` listed. With `piece` ("Ring"), only that
        piece; with a piece and no text, every item of it."""
        text = searchable((text or "").strip())
        if not text:
            if not piece:
                return [], 0
            found = [(item, "") for item in self.order if item.piece == piece]
            return found[:most], len(found)
        named, lined, placed = [], [], []
        number = text if text.isdigit() else None
        for item in self.order:
            if piece and item.piece != piece:
                continue
            if slot is None and (text in item.names or number == str(item.number)):
                named.append((item, ""))
                continue
            for k in SLOTS if slot is None else (slot,):
                hit = _line_at(item.text[k], text)
                if hit is not None:
                    lined.append((item, item.lines(k)[hit][1]))
                    break
            else:
                if slot is None and text in item.where:
                    placed.append((item, "Drops: " + item.places[_line_at(item.where, text)][0]))
        found = named + lined + placed
        return found[:most], len(found)

    def search(self, text, slot=None, most=MOST, piece=None):
        return self.search_counted(text, slot, most, piece)[0]

    def count(self, text, slot=None, piece=None):
        return self.search_counted(text, slot, 0, piece)[1]

    def base_of(self, number):
        """(the base Item, the upgraded item's name) of an upgrade the data hasn't ("White Shoes + 1"
        -> White Shoes), or None."""
        name = (self.game_names.get(str(number)) or "").strip()
        base = UPGRADE.sub("", name)
        if not name or base == name or not base:
            return None
        if self._by_name is None:
            self._by_name = {}
            for item in self.order:
                for n in (item.name, item.other, self.game_names.get(str(item.number), "")):
                    if n:
                        self._by_name.setdefault(n.strip().casefold(), item)
        item = self._by_name.get(base.casefold())
        return (item, name) if item is not None and not item.empty() else None

    def name_of(self, number):
        """(its Item, or its base item's for an upgrade the data hasn't, or None; its name)"""
        item = self.items.get(number)
        if item is not None and not item.empty():
            return item, item.name
        base = self.base_of(number)
        if base is not None:
            return base
        name = (self.game_names.get(str(number)) or "").strip()
        return None, name or (item.name if item is not None else f"Item {number}")

    def number_for(self, name):
        """The item number for a name several items share (a bazaar stall shows names only), when
        every one of them has the same slots (so any of them shows right); else None."""
        if self._sharing is None:
            by = {}
            for item in self.items.values():
                if not item.empty():
                    for n in {item.name, item.other}:
                        if n:
                            by.setdefault(n, []).append(item)
            self._sharing = by
        items = self._sharing.get(name) or []
        if not items:
            return None
        slots = {tuple(tuple(item.slots[k]) for k in SLOTS) for item in items}
        return min(i.number for i in items) if len(slots) == 1 else None

    def fused(self, number, stats, special, where="", worn=False, always=False, tarot=0, soul=0, slot_name=""):
        """The Fused piece of an item whose S2 comes from item `stats` and S3 from `special` (as
        read from its record: -1, 0 or its own number: its own), with its `tarot` and `soul` stone,
        or None: not SI'd and none of those (`always`: then too, all its slots its own), or no name
        known. A piece the sheets don't have: its own slots not known (`slot_name`: its gear slot's)."""
        from .enchants import NONE
        own, name = self.name_of(number)
        if own is None and (number in self.tickets or not (self.game_names.get(str(number)) or "").strip()):
            return None                         # (a ticket; or an item no one names: not a piece)
        froms = {k: n if isinstance(n, int) and n > 0 and n != number else None
                 for k, n in (("S2", stats), ("S3", special))}
        if not any(froms.values()) and not always and tarot in NONE and soul in NONE:
            return None
        mine = (lambda k: own.slots[k]) if own is not None else (lambda k: None)
        slots = {"S1": (None, name, mine("S1"))}
        for k, n in froms.items():
            if n is None:
                slots[k] = (None, name, mine(k))
            else:
                source, source_name = self.name_of(n)
                slots[k] = (n, source_name, source.slots[k] if source is not None else None)
        return Fused(number, own, name, slots, where, worn, tarot or 0, soul or 0, slot_name)

    def pointed(self, number, si=None, slot_name=None):
        """What to show for an item number hovered over: ("item", Item), ("ticket", number),
        ("base", Item, the upgrade's name), ("si", Fused) (`si`: (S2 from, S3 from[, tarot, soul
        stone]) as read from its record, and it is SI'd), ("piece", Fused) (not SI'd, but with a
        tarot or soul stone; or `slot_name` given: a worn piece, shown whatever it is), or None."""
        if si:
            tarot, soul = (tuple(si[2:4]) + (0, 0))[:2]
            worn = len(si) > 4 and bool(si[4])          # (worn: gear, so one the sheets don't have shows too)
            fused = self.fused(number, si[0], si[1], always=slot_name is not None or worn, tarot=tarot, soul=soul,
                               slot_name=slot_name or "")
            if fused is not None:
                if fused.fused_slots():
                    return ("si", fused)
                if fused.enchanted() or fused.item is None or slot_name is not None:
                    return ("piece", fused)
        item = self.items.get(number)
        if item is not None and not item.empty():
            return ("item", item)
        ticket = self.tickets.get(number)
        if ticket and ticket.get("c"):
            return ("ticket", number)
        base = self.base_of(number)
        return ("base",) + base if base else None


_DATA = []
_LOCK = threading.Lock()
_LOADING = []                    # the thread reading it, once started


def _read():
    try:
        with open(PATH, encoding="utf-8") as f:
            raw = json.load(f)
        try:
            from .gear import _known_names
            names = _known_names()
        except Exception:
            names = {}
        started = time.perf_counter()
        d = Data(raw, names)
        log.info("item lookup: %d items, %d tickets read in %.2f s", len(d.items), len(d.tickets),
                 time.perf_counter() - started)
        return d
    except Exception as e:
        log.warning("the item lookup's data can't be read: %s", e)
        return None


def data():
    """The lookup's data, read once (None if it can't be read). While start_loading()'s thread
    reads it, this waits for it."""
    if not _DATA:
        with _LOCK:
            if not _DATA:
                _DATA.append(_read())
    return _DATA[0]


def ready():
    """Whether the data has been read (data() won't wait)."""
    return bool(_DATA)


def start_loading():
    """Read the data on a thread of its own, once (the app's start isn't held up by it: 0.3 s)."""
    if _DATA or _LOADING:
        return
    thread = threading.Thread(target=data, name="item lookup data", daemon=True)
    _LOADING.append(thread)
    thread.start()


# ---------------------------------------------------------------- drawing an item

_FONTS = {}                      # {text size: its fonts}, of the Tk they were made in (_FONTS["root"])


def fonts(size):
    """The lookup's fonts at a text size, made once per size (every label drawn reuses them)."""
    size = max(7, min(16, int(size)))
    root = tk._default_root
    if _FONTS.get("root") is not root:
        _FONTS.clear()
        _FONTS["root"] = root
    if size not in _FONTS:
        _FONTS[size] = _make_fonts(size)
    return _FONTS[size]


def _make_fonts(size):
    return {"text": tkfont.Font(family="Segoe UI", size=size),
            "small": tkfont.Font(family="Segoe UI", size=max(7, size - 1)),
            "bold": tkfont.Font(family="Segoe UI Semibold", size=size),
            "head": tkfont.Font(family="Segoe UI Semibold", size=size + 1),
            "tag": tkfont.Font(family="Segoe UI Semibold", size=max(7, size - 1))}


def _slot_head(parent, slot, f, bg, note="", note_fg=None, note_wrap=0):
    top = tk.Frame(parent, bg=bg)
    top.pack(fill="x")
    tk.Label(top, text=slot, bg=SLOT_COLORS[slot], fg="#111118", font=f["tag"], padx=5).pack(side="left")
    tk.Label(top, text=SLOT_NAMES[slot], bg=bg, fg=SLOT_COLORS[slot], font=f["bold"]).pack(side="left", padx=(6, 0))
    if note:
        tk.Label(top, text=note, bg=bg, fg=note_fg or T.FAINT, font=f["small"], wraplength=note_wrap,
                 justify="left", anchor="w").pack(side="left", padx=(8, 0))


def _lines_into(box, lines, f, wrap, bg):
    for kind, text in lines:
        label = tk.Label(box, text=text, bg=bg, fg=T.FAINT if kind == "head" else T.TEXT,
                         font=f["small"] if kind == "head" else f["text"], wraplength=wrap, justify="left",
                         anchor="w")
        label.pack(anchor="w", padx=(0 if kind == "head" else 4, 0))
        label.line = True                    # (a line: may be left out of a label too tall for the game)


def _two_columns(parent, bg):
    """(left, right): two columns side by side in `parent` (a label too tall for the game window)."""
    cols = tk.Frame(parent, bg=bg)
    cols.pack(fill="x")
    left, right = tk.Frame(cols, bg=bg), tk.Frame(cols, bg=bg)
    left.pack(side="left", anchor="n", padx=(0, 14))
    right.pack(side="left", anchor="n")
    return left, right


def _descendants(widget):
    for k in widget.winfo_children():
        yield k
        yield from _descendants(k)


def draw_item(parent, item, f, wrap=380, bg=T.CARD, sources=True, on_ticket=None, note="", places=None,
              columns=False):
    """An item's name, number, kind and three slots (each with its coloured tag and where its lines
    come from) into `parent`; `note` above the slots (an upgrade shown by its base item); with
    `sources`, the tickets it comes from (on_ticket(number) when one is clicked) and every place it
    drops; `places` caps those (the label on hover: 1). `columns`: S1 (and where it drops)
    on the left, S2 and S3 on the right; returns the two columns then."""
    head = tk.Frame(parent, bg=bg)
    head.pack(fill="x")
    tk.Label(head, text=item.name, bg=bg, fg=T.TEXT, font=f["head"], anchor="w", justify="left",
             wraplength=wrap - 70).pack(side="left")
    tk.Label(head, text=f"ID {item.number}", bg=bg, fg=T.FAINT, font=f["small"]).pack(side="right")
    for text in (item.other, item.kind):
        if text:
            tk.Label(parent, text=text, bg=bg, fg=T.FAINT, font=f["small"], wraplength=wrap,
                     justify="left").pack(anchor="w")
    if note:
        tk.Label(parent, text=note, bg=bg, fg=NOTE_COLOR, font=f["small"], wraplength=wrap,
                 justify="left").pack(anchor="w", pady=(2, 0))
    cols = _two_columns(parent, bg) if columns else None
    for slot in SLOTS:
        box = tk.Frame(cols[slot != "S1"] if cols else parent, bg=bg)
        box.pack(fill="x", pady=(6, 0))
        lines = item.slots[slot]
        _slot_head(box, slot, f, bg, SOURCE_NAMES.get(item.source(slot), "") if lines else "")
        if not lines:
            tk.Label(box, text="–", bg=bg, fg=T.FAINT, font=f["text"]).pack(anchor="w", padx=(4, 0))
        _lines_into(box, lines, f, wrap, bg)
    if cols:
        parent = cols[0]                            # (where it drops: under S1)
    shown = item.places if places is None else item.places[:places]
    if shown:
        tk.Label(parent, text="DROPS FROM", bg=bg, fg=T.FAINT, font=f["tag"]).pack(anchor="w", pady=(10, 2))
        for where, notes in shown:
            tk.Label(parent, text=where, bg=bg, fg=T.TEXT, font=f["text"], anchor="w", justify="left",
                     wraplength=wrap).pack(anchor="w")
            for n in notes if places is None else ():
                tk.Label(parent, text=n, bg=bg, fg=T.FAINT, font=f["small"], anchor="w", justify="left",
                         wraplength=wrap).pack(anchor="w", padx=(8, 0))
        if len(item.places) > len(shown):
            tk.Label(parent, text=f"+{len(item.places) - len(shown)} more", bg=bg, fg=T.FAINT,
                     font=f["small"]).pack(anchor="w")
    if sources and item.tickets:
        d = data()
        tk.Label(parent, text="FROM", bg=bg, fg=T.FAINT, font=f["tag"]).pack(anchor="w", pady=(10, 2))
        for number in item.tickets[:6]:
            label = tk.Label(parent, text=d.ticket_name(number), bg=bg, fg=T.ACCENT_HI, font=f["text"],
                             cursor="hand2" if on_ticket else "", anchor="w", justify="left", wraplength=wrap)
            label.pack(anchor="w")
            if on_ticket:
                label.bind("<Button-1>", lambda e, n=number: on_ticket(n))
        if len(item.tickets) > 6:
            tk.Label(parent, text=f"+{len(item.tickets) - 6} more", bg=bg, fg=T.FAINT, font=f["small"]).pack(anchor="w")
    return cols


SI_NOTE = {("S2",): "SI’d: S2 inherited from another item", ("S3",): "SI’d: S3 inherited from another item",
           ("S2", "S3"): "SI’d: S2 and S3 inherited from other items"}


def draw_fused(parent, fused, f, wrap=380, bg=T.CARD, card=False, pointed=False, columns=False):
    """An SI'd piece: its name, number and kind, and its three slots as they are, each saying which
    piece it comes from. `card`: smaller, with where it is (the list of every SI'd piece);
    `pointed`: marked as the one hovered over. `columns`: S1 on the left, S2 and S3 on the right;
    returns the two columns then."""
    head = tk.Frame(parent, bg=bg)
    head.pack(fill="x")
    tk.Label(head, text=fused.name, bg=bg, fg=T.TEXT, font=f["bold" if card else "head"], anchor="w",
             justify="left", wraplength=wrap - (0 if card else 70)).pack(side="left")
    if not card:
        tk.Label(head, text=f"ID {fused.number}", bg=bg, fg=T.FAINT, font=f["small"]).pack(side="right")
    where = (fused.where + (" · worn" if fused.worn else "")) if fused.where else ""
    small = "   ".join(x for x in (fused.kind, where, f"ID {fused.number}" if card else "") if x)
    if small:
        tk.Label(parent, text=small, bg=bg, fg=T.FAINT, font=f["small"], wraplength=wrap,
                 justify="left").pack(anchor="w")
    if pointed:
        tk.Label(parent, text="the one you hovered over", bg=bg, fg=T.ACCENT_HI, font=f["small"]).pack(anchor="w")
    elif not card and fused.fused_slots():
        tk.Label(parent, text=SI_NOTE.get(tuple(fused.fused_slots()), ""), bg=bg, fg=T.ACCENT_HI,
                 font=f["small"]).pack(anchor="w", pady=(2, 0))
    cols = _two_columns(parent, bg) if columns else None
    if fused.item is None and not fused.fused_slots():
        tk.Label(cols[0] if cols else parent, text="This item’s slot data is not available in the spreadsheets.", bg=bg, fg=T.FAINT,
                 font=f["small"]).pack(anchor="w", pady=(5, 0))
    for slot in SLOTS:
        source, name, lines = fused.slots[slot]
        if fused.item is None and not fused.fused_slots():
            break
        box = tk.Frame(cols[slot != "S1"] if cols else parent, bg=bg)
        box.pack(fill="x", pady=(5 if card else 6, 0))
        if source is None:
            _slot_head(box, slot, f, bg, "its own")
        else:
            _slot_head(box, slot, f, bg, "from " + name, T.ACCENT_HI, max(80, wrap - 2 * f["bold"].measure(slot) - 50))
        if lines is None:
            tk.Label(box, text="(this item’s slot data is not available in the spreadsheets)", bg=bg, fg=T.FAINT,
                     font=f["small"]).pack(anchor="w", padx=(4, 0))
        elif not lines:
            tk.Label(box, text="–", bg=bg, fg=T.FAINT, font=f["text"]).pack(anchor="w", padx=(4, 0))
        else:
            _lines_into(box, lines, f, wrap, bg)
    draw_enchants(cols[1] if cols else parent, fused, f, wrap, bg, card)
    return cols


ENCHANT_COLORS = {"T": "#f0c040", "SS": "#5fd0d0"}


def draw_enchants(parent, piece, f, wrap=380, bg=T.CARD, card=False):
    """A piece's tarot and soul stone (`piece`: anything with .tarot and .soul), each with its
    effects in the game's words (enchants.effect); nothing for none."""
    from . import enchants as EN
    for tag, kind, title, number in (("T", "t", "Tarot", piece.tarot), ("SS", "s", "Soul Stone", piece.soul)):
        if number in EN.NONE or not number:
            continue
        found = EN.effect(kind, number)
        box = tk.Frame(parent, bg=bg)
        box.pack(fill="x", pady=(5 if card else 6, 0))
        top = tk.Frame(box, bg=bg)
        top.pack(fill="x")
        tk.Label(top, text=tag, bg=ENCHANT_COLORS[tag], fg="#111118", font=f["tag"], padx=5).pack(side="left")
        tk.Label(top, text=title, bg=bg, fg=ENCHANT_COLORS[tag], font=f["bold"]).pack(side="left", padx=(6, 0))
        tk.Label(top, text=EN.word(kind, number) or f"No. {number}", bg=bg, fg=T.TEXT, font=f["small"],
                 wraplength=max(80, wrap - 2 * f["bold"].measure(title) - 40), justify="left",
                 anchor="w").pack(side="left", padx=(8, 0))
        if found and found.get("for"):
            tk.Label(top, text="for " + found["for"], bg=bg, fg=T.FAINT, font=f["small"]).pack(side="left", padx=(6, 0))
        if found and found.get("e"):
            _lines_into(box, _tagged(found["e"]), f, wrap, bg)
        else:
            tk.Label(box, text="(effects unknown)", bg=bg, fg=T.FAINT,
                     font=f["small"]).pack(anchor="w", padx=(4, 0))


SI_LIST_ABOUT = ("Your inventory (including equipped gear) and any depository boxes you have opened. Each slot "
                 "shows which item it came from.")
THEIR_ABOUT = ("The player selected in the game’s Analyze window: all equipped items, the source item for each "
               "slot, and each item’s tarot and soul stone.")


HEADLINE_FONT = (T.FONT_TITLE[0], 17)


def draw_fused_list(parent, pieces, f, wrap=500, bg=T.CARD, who="", note="", pointed=None, title="SI'd items",
                    about=SI_LIST_ABOUT, empty="No SI’d items found.", headline=""):
    """Every SI'd piece (`pieces`: [Fused]), two cards to a row; `pointed` (a Fused's key) first and
    framed. `note`: what isn't in the list (boxes not opened). `headline`: big, on top ("Showing
    Hero's gear set"). The holder's `title_row` is the row with the title and the count."""
    holder = tk.Frame(parent, bg=bg)
    holder.pack(fill="both", expand=True)
    if headline:
        tk.Label(holder, text=headline, bg=bg, fg=T.ACCENT_HI, font=HEADLINE_FONT, wraplength=wrap,
                 justify="left", anchor="w").pack(anchor="w", pady=(0, 4))
    top = tk.Frame(holder, bg=bg)
    top.pack(fill="x")
    holder.title_row = top
    tk.Label(top, text=title + (f" · {who}" if who else ""), bg=bg, fg=T.TEXT, font=f["head"]).pack(side="left")
    tk.Label(top, text=f"{len(pieces)} found", bg=bg, fg=T.FAINT, font=f["small"]).pack(side="right")
    tk.Label(holder, text=about, bg=bg, fg=T.FAINT, font=f["small"], wraplength=wrap,
             justify="left").pack(anchor="w")
    if note:
        tk.Label(holder, text=note, bg=bg, fg=NOTE_COLOR, font=f["small"], wraplength=wrap,
                 justify="left").pack(anchor="w", pady=(2, 0))
    tk.Frame(holder, bg=bg, height=6).pack(fill="x")
    if not pieces:
        tk.Label(holder, text=empty, bg=bg, fg=T.MUTED, font=f["text"]).pack(anchor="w")
        return holder
    pieces = sorted(pieces, key=lambda p: p.key != pointed)          # (the one hovered over first)
    grid = tk.Frame(holder, bg=bg)
    grid.pack(fill="x")
    grid.columnconfigure(0, weight=1, uniform="p")
    grid.columnconfigure(1, weight=1, uniform="p")
    for k, piece in enumerate(pieces):
        hi = pointed is not None and piece.key == pointed
        card = tk.Frame(grid, bg=T.CARD_HI, padx=10, pady=8, highlightthickness=2 if hi else 1,
                        highlightbackground=T.ACCENT if hi else T.BORDER)
        draw_fused(card, piece, f, wrap // 2 - 30, T.CARD_HI, card=True, pointed=hi)
        card.grid(row=k // 2, column=k % 2, sticky="nsew", padx=(0, 8), pady=(0, 8))
    return holder


NOT_NAMES = {"HP", "MP", "Align.", "Sex", "Level", "G1-Trial Best Time", "Law", "Neutral", "Chaos", "♂", "♀"}


def name_choices(header):
    """The Analyze window's texts that could be the player's name (not its labels, alignment, sex
    or numbers): its name first (the window's second such text; its first is their title), then the
    rest in the window's order."""
    out = []
    for text in header or ():
        text = " ".join(str(text).split())
        if text and text not in NOT_NAMES and not text.isdigit() and text not in out:
            out.append(text)
    return out[1:2] + out[:1] + out[2:]


def showing(name):
    """The big headline over a gear set: "Showing Hero's gear set"."""
    return f"Showing {name}'s gear set" if name else "Showing their gear set"


def _when(iso):
    """An ISO time as "16 Dec 2026, 14:52" ("" if not one)."""
    import datetime
    try:
        t = datetime.datetime.fromisoformat(str(iso))
    except ValueError:
        return ""
    return f"{t.day} {t:%b %Y, %H:%M}"


def pieces_of(gear):
    """[Fused] of a player's pieces (`gear`: {gear slot: (item, S2 from, S3 from, tarot, soul
    stone)}, analyze.read_gear's; a saved player's), by gear slot: every one, SI'd or not."""
    from .analyze import SLOT_NAMES
    d = data()
    out = []
    for slot in sorted(gear, key=int):
        item, s2, s3, *ench = (list(gear[slot]) + [0, 0])[:5]
        name = SLOT_NAMES[int(slot)] if 0 <= int(slot) < len(SLOT_NAMES) else ""
        if d is None:
            continue
        piece = d.fused(item, s2, s3, always=True, tarot=ench[0], soul=ench[1], slot_name=name)
        if piece is None:                       # (no one names it: listed all the same, so the count is right)
            piece = Fused(item, None, f"Item {item}", {k: (None, "", None) for k in SLOTS}, tarot=ench[0] or 0,
                          soul=ench[1] or 0, slot_name=name)
        out.append(piece)
    return out


def worn_pieces(bag):
    """[Fused] of the pieces worn in a bag ({slot: equip.Piece}), in gear-slot order (Head first)."""
    from .analyze import SLOT_NAMES
    d = data()
    out = []
    for p in (bag or {}).values():
        if not p.worn or d is None:
            continue
        piece = d.fused(p.item, p.stats, p.special, always=True, tarot=p.tarot, soul=p.soul)
        if piece is None:
            piece = Fused(p.item, None, f"Item {p.item}", {k: (None, "", None) for k in SLOTS}, tarot=p.tarot,
                          soul=p.soul)
        out.append(piece)
    order = {name: i for i, name in enumerate(SLOT_NAMES)}
    return sorted(out, key=lambda x: (order.get(getattr(x.item, "piece", "") or "", len(order)), x.number))


def read_fused(app, client, box_names=()):
    """([Fused] of every SI'd piece of a client: its bag (what it wears too) and the depository's
    boxes the game has loaded (opened in this game session), what's left out (a note, or "")).
    Reading only."""
    from .hover_prices import pointed_for
    d = data()
    if d is None:
        return [], "The item data is missing: reinstall CLEAR-B Overlay."
    out, notes = [], []
    bag = pointed_for(app, client).bag()
    if bag is None:
        notes.append("Your inventory could not be read.")
    for slot in sorted(bag or {}):
        p = bag[slot]
        fused = d.fused(p.item, p.stats, p.special, "Bag", p.worn, tarot=p.tarot, soul=p.soul)
        if fused is not None and not fused.fused_slots():
            fused = None                              # (the SI'd ones only)
        if fused is not None:
            out.append(fused)
    post = getattr(getattr(client, "prices", None), "post", None)
    boxes, loaded = post.boxes_state(full=True, si=True) if post is not None else (None, None)
    if boxes is None:
        notes.append("The app is still locating the Item Depository in game memory. Its boxes will appear when "
                     "the scan completes; try again in a minute.")
    else:
        names = list(box_names or ())
        left = 0
        for i, box in enumerate(boxes):
            if loaded is not None and i < len(loaded) and not loaded[i]:
                left += 1
                continue
            where = names[i] if i < len(names) and names[i] else f"Box {i + 1}"
            for row in box:
                if len(row) >= 7:                     # (slot, item, count, tarot, soul stone, S2 from, S3 from)
                    fused = d.fused(row[1], row[5], row[6], where, tarot=row[3], soul=row[4])
                    if fused is not None and fused.fused_slots():
                        out.append(fused)
        if left:
            notes.append((f"{left} boxes not yet opened during this game session. Open each once at the Item "
                          "Depository to include their SI'd items." if left != 1 else
                          f"{left} box not yet opened during this game session. Open it once at the Item "
                          "Depository to include its SI'd items."))
    return out, " ".join(notes)


def set_bonuses(number):
    """[(the set's pieces, its bonus lines)] of a ticket's choices, each set once: the S1 of the
    first item of each choice that has one."""
    d = data()
    out, seen = [], set()
    for _, given in (d.tickets.get(number) or {}).get("c", ()):
        for item_number, _ in given:
            item = d.items.get(item_number)
            if item is None or not item.slots["S1"]:
                continue
            lines = item.slots["S1"]
            pieces = lines[0][1] if lines[0][1].startswith("Set: ") else ""
            bonus = [x for x in lines if x[1] != pieces]
            key = tuple(t for _, t in bonus)
            if not key:
                continue                            # (only its pieces: the next item may have the bonus)
            if key not in seen:
                seen.add(key)
                out.append((pieces, bonus))
            break
    return out


def draw_ticket(parent, number, f, wrap=380, bg=T.CARD, on_item=None, sets=False, most=None, columns=False):
    """A ticket's choices, each with its items (on_item(number) when one is clicked); with `sets`,
    each set's S1 bonus under them; `most` choices at most (the label on hover). `columns`:
    the choices on the left, the set bonuses on the right; returns the two columns then."""
    d = data()
    ticket = d.tickets.get(number) or {}
    tk.Label(parent, text=d.ticket_name(number), bg=bg, fg=T.TEXT, font=f["head"], anchor="w", justify="left",
             wraplength=wrap).pack(anchor="w")
    tk.Label(parent, text="Choose one of these:" if len(ticket.get("c", ())) > 1 else "Gives:", bg=bg, fg=T.FAINT,
             font=f["small"]).pack(anchor="w", pady=(0, 4))
    choices = list(ticket.get("c", ()))
    cols = _two_columns(parent, bg) if columns else None
    if cols:
        parent = cols[0]
    for i, (name, given) in enumerate(choices[:most]):
        box = tk.Frame(parent, bg=bg)
        box.pack(fill="x", pady=(4, 0))
        if name:
            tk.Label(box, text=choice_name(name, i), bg=bg, fg=T.MUTED, font=f["bold"], anchor="w", justify="left",
                     wraplength=wrap).pack(anchor="w")
        for number_, quantity in given:
            item = d.items.get(number_)
            text = (item.name if item else d.game_names.get(str(number_)) or f"Item {number_}") \
                + (f"  ×{quantity}" if quantity > 1 else "")
            label = tk.Label(box, text=text, bg=bg, fg=T.ACCENT_HI if on_item else T.TEXT, font=f["text"],
                             cursor="hand2" if on_item else "", anchor="w", justify="left", wraplength=wrap)
            label.pack(anchor="w", padx=(6, 0))
            label.line = True
            if on_item and item is not None:
                label.bind("<Button-1>", lambda e, n=number_: on_item(n))
    if most is not None and len(choices) > most:
        tk.Label(parent, text=f"+{len(choices) - most} more choices (Tools, Item Lookup)", bg=bg, fg=T.FAINT,
                 font=f["small"]).pack(anchor="w", pady=(4, 0))
    if sets:
        for pieces, bonus in set_bonuses(number)[:most]:
            box = tk.Frame(cols[1] if cols else parent, bg=bg)
            box.pack(fill="x", pady=(8, 0))
            _slot_head(box, "S1", f, bg)
            if pieces:
                tk.Label(box, text=pieces, bg=bg, fg=T.MUTED, font=f["small"], wraplength=wrap,
                         justify="left").pack(anchor="w", padx=(4, 0))
            _lines_into(box, bonus, f, wrap, bg)
    return cols


def choice_name(name, i):
    """A choice's name as shown: "男/..." -> "♂ Male", "女/..." -> "♀ Female" (with its English rest,
    if any); no name: "Choice 2"."""
    name = (name or "").strip()
    for mark, word in (("男/", "♂ Male"), ("女/", "♀ Female")):
        if name.startswith(mark):
            rest = name[len(mark):].strip()
            return f"{word} · {rest}" if rest and rest.isascii() else word
    return name or f"Choice {i + 1}"


def piece_card(parent, item, f, wrap, skip_s1=False, on_item=None):
    """One piece of a ticket: its name (a click shows it), kind and number, and its slots."""
    bg = T.CARD_HI
    card = tk.Frame(parent, bg=bg, padx=10, pady=8, highlightthickness=1, highlightbackground=T.BORDER)
    name = tk.Label(card, text=item.name, bg=bg, fg=T.ACCENT_HI if on_item else T.TEXT, font=f["bold"],
                    anchor="w", justify="left", wraplength=wrap, cursor="hand2" if on_item else "")
    name.pack(anchor="w")
    if on_item:
        name.bind("<Button-1>", lambda e: on_item(item.number))
    tk.Label(card, text="   ".join(x for x in (item.kind, f"ID {item.number}") if x), bg=bg, fg=T.FAINT,
             font=f["small"]).pack(anchor="w")
    for slot in SLOTS:
        if slot == "S1" and skip_s1:
            continue
        lines = item.slots[slot]
        box = tk.Frame(card, bg=bg)
        box.pack(fill="x", pady=(5, 0))
        _slot_head(box, slot, f, bg, SOURCE_NAMES.get(item.source(slot), "") if lines else "")
        if not lines:
            tk.Label(box, text="–", bg=bg, fg=T.FAINT, font=f["text"]).pack(anchor="w", padx=(4, 0))
        _lines_into(box, lines, f, wrap, bg)
    return card


def draw_ticket_full(parent, number, f, wrap=500, bg=T.CARD, on_item=None, from_game=False, choice=0):
    """A ticket in the app: its name, where it drops, its choices as tabs (♂ Male · 2 pieces), the
    picked choice's set bonus once and every piece with its stats, two to a row."""
    d = data()
    ticket = d.tickets.get(number) or {}
    choices = list(ticket.get("c", ()))
    choice = max(0, min(choice, len(choices) - 1)) if choices else 0
    holder = tk.Frame(parent, bg=bg)
    holder.pack(fill="both", expand=True)
    top = tk.Frame(holder, bg=bg)
    top.pack(fill="x")
    tk.Label(top, text=d.ticket_name(number), bg=bg, fg=T.TEXT, font=f["head"], anchor="w", justify="left",
             wraplength=wrap - 90).pack(side="left")
    tk.Label(top, text=f"Ticket   ID {number}", bg=bg, fg=T.FAINT, font=f["small"]).pack(side="right")
    if from_game:
        tk.Label(holder, text="Opened from the game: every piece and its stats", bg=bg, fg=T.ACCENT_HI,
                 font=f["small"]).pack(anchor="w")
    pieces = [d.items.get(n) for _, given in choices for n, _ in given]
    places = next((i.places for i in pieces if i is not None and i.places), [])
    if places:
        tk.Label(holder, text="DROPS FROM", bg=bg, fg=T.FAINT, font=f["tag"]).pack(anchor="w", pady=(8, 0))
        for where, notes in places[:3]:
            tk.Label(holder, text=where, bg=bg, fg=T.TEXT, font=f["text"], wraplength=wrap,
                     justify="left").pack(anchor="w")
            for n in notes:
                tk.Label(holder, text=n, bg=bg, fg=T.FAINT, font=f["small"], wraplength=wrap,
                         justify="left").pack(anchor="w", padx=(8, 0))
    if not choices:
        return holder
    tk.Label(holder, text="Choose one of these:" if len(choices) > 1 else "Gives:", bg=bg, fg=T.FAINT,
             font=f["small"]).pack(anchor="w", pady=(10, 2))
    if len(choices) > 1:
        def pick(i):
            holder.destroy()
            draw_ticket_full(parent, number, f, wrap, bg, on_item, from_game, i)
        row, used = None, wrap                      # (the tabs flow onto more rows when they don't fit)
        for i, (name, given) in enumerate(choices):
            text = (f"{choice_name(name, i)}  ·  {len(given)} pieces" if len(given) != 1 else
                    f"{choice_name(name, i)}  ·  {len(given)} piece")
            width = f["bold"].measure(text) + 24
            if row is None or used + width > wrap:
                row, used = tk.Frame(holder, bg=bg), 0
                row.pack(fill="x", pady=(0, 2))
            used += width
            tab = tk.Label(row, text=text, bg=T.ACCENT_SOFT if i == choice else bg,
                           fg=T.TEXT if i == choice else T.MUTED, font=f["bold"], padx=8, pady=2, cursor="hand2")
            tab.pack(side="left", padx=(0, 4))
            tab.bind("<Button-1>", lambda e, i=i: pick(i))
    tk.Frame(holder, bg=bg, height=4).pack(fill="x")
    _, given = choices[choice]
    items = [(d.items.get(n), q, n) for n, q in given]
    # the set bonus once, when its pieces share it
    s1s = {tuple(t for _, t in i.slots["S1"]) for i, _, _ in items if i is not None and i.slots["S1"]}
    shared = len(s1s) == 1 and sum(1 for i, _, _ in items if i is not None and i.slots["S1"]) > 1
    if shared:
        box = tk.Frame(holder, bg=bg)
        box.pack(fill="x", pady=(2, 8))
        first = next(i for i, _, _ in items if i is not None and i.slots["S1"])
        _slot_head(box, "S1", f, bg, "the set, for all its pieces")
        _lines_into(box, first.slots["S1"], f, wrap, bg)
    grid = tk.Frame(holder, bg=bg)
    grid.pack(fill="x")
    grid.columnconfigure(0, weight=1, uniform="p")
    grid.columnconfigure(1, weight=1, uniform="p")
    for k, (item, quantity, n) in enumerate(items):
        if item is None:
            card = tk.Frame(grid, bg=T.CARD_HI, padx=10, pady=8, highlightthickness=1, highlightbackground=T.BORDER)
            tk.Label(card, text=d.game_names.get(str(n)) or f"Item {n}", bg=T.CARD_HI, fg=T.TEXT,
                     font=f["bold"]).pack(anchor="w")
            tk.Label(card, text=f"×{quantity}   ID {n}   (no slots known)", bg=T.CARD_HI, fg=T.FAINT,
                     font=f["small"]).pack(anchor="w")
        else:
            card = piece_card(grid, item, f, wrap // 2 - 30, skip_s1=shared, on_item=on_item)
        card.grid(row=k // 2, column=k % 2, sticky="nsew", padx=(0, 8), pady=(0, 8))
    return holder


# ---------------------------------------------------------------- the search (tab, panel, preview)

class LookupView:
    """The filter (All, S1, S2, S3), the search box, the results and, in `details` (or under the
    results when compact), the picked item."""

    def __init__(self, parent, details=None, compact=False, on_field=None, text_size=9, rows=12, wrap=380):
        self.data = data() if ready() else None     # (else read on a thread: shown once it's there)
        self.on_ready = []                          # called once the data is there
        self.compact = compact
        self.f = fonts(text_size)
        self.wrap = wrap
        self.slot = None
        self.piece = None               # the Piece filter: one of PIECES, or None (any)
        self.typing = None
        self.found = []
        self.frame = tk.Frame(parent, bg=T.CARD)
        f = self.frame
        if self.data is None and ready():
            T.label(f, "The item data is missing: reinstall CLEAR-B Overlay.", fg=T.RED).pack(anchor="w")
            self.details = None
            return
        filters = tk.Frame(f, bg=T.CARD)
        filters.pack(fill="x")
        self.filter_labels = {}
        for key, text in ((None, "All"), ("S1", "S1 · Set"), ("S2", "S2 · Stats"), ("S3", "S3 · Effects")):
            label = tk.Label(filters, text=text, bg=T.CARD, fg=T.MUTED, font=self.f["bold"], padx=8, pady=2,
                             cursor="hand2")
            label.pack(side="left", padx=(0, 4))
            label.bind("<Button-1>", lambda e, k=key: self.pick_slot(k))
            self.filter_labels[key] = label
        self._piece_filter(f)
        self.text = tk.StringVar()
        self.field = tk.Entry(f, textvariable=self.text, bg=T.CARD_HI, fg=T.TEXT, insertbackground=T.TEXT,
                              relief="flat", font=self.f["text"], highlightthickness=1,
                              highlightbackground=T.BORDER, highlightcolor=T.ACCENT)
        self.field.var = self.text
        self.field.pack(fill="x", pady=(6, 0), ipady=3)
        if on_field is not None:
            on_field(self.field)
        self.field.bind("<Return>", lambda e: self._pick_row(0))
        self.text.trace_add("write", lambda *_: self._typed())
        self.count = tk.Label(f, text="Search by name, ID, or stat, such as Limit Break Damage.", bg=T.CARD,
                              fg=T.FAINT, font=self.f["small"], anchor="w")
        self.count.pack(fill="x", pady=(4, 2))
        style = f"Lookup{self.f['text'].cget('size')}.Treeview"
        s = ttk.Style()
        s.configure(style, font=self.f["text"], rowheight=self.f["text"].metrics("linespace") + 6)
        s.configure(style + ".Heading", font=self.f["small"])
        self.tree = ttk.Treeview(f, columns=("name", "id", "line"), show="headings", height=rows,
                                 selectmode="browse", style=style)
        for col, text, width, anchor in (("name", "Item", 170, "w"), ("id", "ID", 56, "e"),
                                         ("line", "Matching line", 210, "w")):
            self.tree.heading(col, text=text, anchor=anchor)
            self.tree.column(col, width=width, anchor=anchor, stretch=col != "id")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._picked())
        if details is None:
            tk.Frame(f, bg=T.BORDER, height=1).pack(fill="x", pady=(8, 6))
            details = tk.Frame(f, bg=T.CARD)
            details.pack(fill="both", expand=True)
        self.details = details
        self.pick_slot(None)
        if self.data is None:
            self.count.configure(text="Loading items…")
            self.frame.after(2500, start_loading)      # (the app starts it 2 s after its own start: not
            self.frame.after(100, self._wait)           # during it; this only if that hasn't happened)

    def _wait(self):
        """Until the data is read (on its thread): then the search typed meanwhile runs."""
        if not self.frame.winfo_exists():
            return
        if not ready():
            self.frame.after(100, self._wait)
            return
        self.data = data()
        if self.data is None:
            self.count.configure(text="The item data is missing: reinstall CLEAR-B Overlay.", fg=T.RED)
            return
        self.run()
        for call in self.on_ready:
            call()

    def _piece_filter(self, f):
        """Piece: chips in the app (they flow onto a second row), a drop-down over the game."""
        self.piece_labels = {}
        self.piece_box = None
        if self.compact:
            bar = tk.Frame(f, bg=T.CARD)
            bar.pack(fill="x", pady=(6, 0))
            tk.Label(bar, text="Piece", bg=T.CARD, fg=T.FAINT, font=self.f["small"]).pack(side="left", padx=(0, 6))
            self.piece_box = ttk.Combobox(bar, values=("Any",) + PIECES, state="readonly", width=10)
            self.piece_box.set("Any")
            self.piece_box.pack(side="left")
            self.piece_box.bind("<<ComboboxSelected>>",
                                lambda e: self.pick_piece(None if self.piece_box.get() == "Any" else self.piece_box.get()))
            return
        tk.Label(f, text="Piece", bg=T.CARD, fg=T.FAINT, font=self.f["small"]).pack(anchor="w", pady=(6, 2))
        row, used = None, self.wrap + 140
        for p in (None,) + PIECES:
            text = p or "Any"
            width = self.f["small"].measure(text) + 18
            if row is None or used + width > self.wrap + 140:
                row, used = tk.Frame(f, bg=T.CARD), 0
                row.pack(fill="x", pady=(0, 2))
            used += width
            chip = tk.Label(row, text=text, bg=T.CARD_HI, fg=T.MUTED, font=self.f["small"], padx=6, pady=1,
                            cursor="hand2")
            chip.pack(side="left", padx=(0, 4))
            chip.bind("<Button-1>", lambda e, p=p: self.pick_piece(p))
            self.piece_labels[p] = chip
        self._show_piece()

    def _show_piece(self):
        for p, chip in self.piece_labels.items():
            on = p == self.piece
            chip.configure(bg=T.ACCENT_SOFT if on else T.CARD_HI, fg=T.TEXT if on else T.MUTED)
        if self.piece_box is not None:
            self.piece_box.set(self.piece or "Any")

    def pick_piece(self, piece):
        self.piece = piece
        self._show_piece()
        self.run()

    def pick_slot(self, slot):
        self.slot = slot
        for k, label in self.filter_labels.items():
            label.configure(bg=T.ACCENT_SOFT if k == slot else T.CARD, fg=T.TEXT if k == slot else T.MUTED)
        self.run()

    def _typed(self):
        if self.typing is not None:
            self.frame.after_cancel(self.typing)
        self.typing = self.frame.after(TYPING_MS, self.run)

    def run(self):
        """The search, now: the results listed, the first one shown."""
        self.typing = None
        if self.data is None:
            return
        text = self.text.get()
        self.found, total = self.data.search_counted(text, self.slot, piece=self.piece)
        self.tree.delete(*self.tree.get_children())
        for i, (item, line) in enumerate(self.found):
            self.tree.insert("", "end", iid=str(i), values=(item.name, item.number, line))
        if not text.strip() and not self.piece:
            self.count.configure(text="Search by name, ID, or stat, such as Limit Break Damage.")
        else:
            where = " · ".join(x for x in (self.slot if text.strip() else None, self.piece) if x)
            self.count.configure(text=(f"{total:,} items" if total != 1 else
                                       f"{total:,} item") + (f" in {where}" if where else "")
                                      + (f" (the first {MOST} listed)" if total > MOST else ""))
        if self.found:
            self.tree.selection_set("0")
            self.tree.see("0")
        else:
            self.clear_details()

    def _pick_row(self, i):
        if i < len(self.found):
            self.tree.selection_set(str(i))

    def _picked(self):
        chosen = self.tree.selection()
        if chosen and chosen[0].isdigit() and int(chosen[0]) < len(self.found):
            self.show_item(self.found[int(chosen[0])][0].number)

    def clear_details(self):
        if self.details is not None:
            for w in self.details.winfo_children():
                w.destroy()

    def show_item(self, number):
        item = self.data.items.get(number) if self.data else None
        self.clear_details()
        if item is not None:
            draw_item(self.details, item, self.f, self.wrap, on_ticket=self.show_ticket,
                      sources=True)

    def show_ticket(self, number, from_game=False):
        """A ticket: in the app every piece with its stats (draw_ticket_full); over the game (compact)
        its choices and their items."""
        self.clear_details()
        if self.compact:
            draw_ticket(self.details, number, self.f, self.wrap, on_item=self.show_item)
        else:
            draw_ticket_full(self.details, number, self.f, max(self.wrap, 500), on_item=self.show_item,
                             from_game=from_game)



class LookupPage:
    """Tools, Item Lookup."""

    def __init__(self, app, parent):
        self.app = app
        self.frame, outer = T.scrolled(parent)
        outer.columnconfigure(0, weight=1, uniform="c")
        outer.columnconfigure(1, weight=1, uniform="c")
        left, right = tk.Frame(outer, bg=T.BG), tk.Frame(outer, bg=T.BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        # left: the switches over the game, then the search; right: Picked item (a piece, a ticket,
        # every SI'd piece, an analysed or saved player's gear)
        game = app._section(left, "In-game panel", "Applies to all characters. Use ⚙ on the in-game panel to "
                                                   "change its width, text size, and number of results.")
        body = app._section(left, "Item Lookup", "Browse items obtained from tickets and vouchers, as well as "
                                                 "gear dropped in dungeons. Each item includes all three slots: "
                                                 "S1 (set and set bonus), S2 (stats), and S3 (effects), plus its "
                                                 "drop location. Search by name, ID, stat line, or location "
                                                 "across one or all slots. Item Lookup is also available in-game "
                                                 "through its hotkey (Hotkeys tab).")
        body.columnconfigure(0, weight=1)
        self.card = body.master                  # (the "This is new:" tour frames it)
        self.ticks = {}
        for row, (key, text) in enumerate((
                ("lookup_panel", "Show Item Lookup over the game (use its hotkey to toggle it)"),
                ("lookup_point", "Show item details on hover in bazaar stalls and the Analyze window"),
                ("lookup_point_own", ("Also show item details in your inventory, depository boxes, and Material "
                                      "Tank"))),
                start=2):
            var = tk.BooleanVar(value=bool(app.settings.get(key, key != "lookup_point_own")))
            tick = ttk.Checkbutton(game, text=text, style="Card.TCheckbutton", variable=var,
                                   command=lambda k=key, v=var: self._switch(k, v))
            tick.grid(row=row, column=0, sticky="w", pady=2)
            self.ticks[key] = (tick, var)
        game.columnconfigure(0, weight=1)
        picked = app._section(right, "Selected item", "Select an item or ticket to view its details here.")
        self.picked = picked.master                 # (a ticket opened from the game scrolls to it)
        picked.columnconfigure(0, weight=1)
        bar = tk.Frame(picked, bg=T.CARD)          # (saved gear sets: picked, then loaded; your own gear)
        bar.grid(row=2, column=0, sticky="ew", pady=(0, 8))          # (under the card's subtitle)
        self.saved_box = ttk.Combobox(bar, state="readonly", width=26)
        self.saved_box.pack(side="left")
        self.load_button = ttk.Button(bar, text="Load Saved Gear Set", command=self._pick_saved)
        self.load_button.pack(side="left", padx=(6, 0))
        self.si_button = ttk.Button(bar, text="Show My Current Gear", style="Accent.TButton",
                                    command=lambda: self.show_mine())
        self.si_button.pack(side="right")
        self._refresh_saved()
        holder = tk.Frame(picked, bg=T.CARD)
        holder.grid(row=3, column=0, sticky="nsew")
        self.view = LookupView(body, details=holder, rows=14)
        self.view.frame.grid(row=2, column=0, columnspan=4, sticky="nsew")
        self.note = T.label(left, "", fg=T.FAINT, font=T.FONT_SMALL, cursor="hand2", wraplength=540,
                            justify="left", bg=T.BG)
        self.note.pack(anchor="w", pady=(2, 0))
        if self.view.data is not None:
            self._source()
        else:
            self.view.on_ready.append(self._source)

    def _switch(self, key, var):
        self.app.settings[key] = bool(var.get())
        self.app.save_settings()
        changed = getattr(self.app, "settings_changed", None)
        if changed:
            changed()

    def _source(self):
        """The note under the search: where the data comes from (a click opens the sheet)."""
        d = self.view.data
        if d is None or not d.source.get("sheet"):
            return
        snow, saved, taken = (d.source.get(k, "") for k in ("snow", "snow_taken", "taken"))
        self.note.configure(text=(f"Data comes from two community spreadsheets: the {snow} (saved {saved}) and "
                                  f"DataTickets (taken {taken}, extracted from the game files). If they differ, the "
                                  "first one is used.") if snow else
                            f"Data comes from the community spreadsheet DataTickets (taken {taken}, extracted from "
                            "the game files).")
        self.note.bind("<Button-1>", lambda e: __import__("webbrowser").open(d.source["sheet"]))

    def open_ticket(self, number):
        """(from the game: the label on hover, Ctrl+O) The ticket with every piece and its
        stats, scrolled into view."""
        if self.view.data is None:
            self.view.data = data()                 # (opened before its thread was done: waits for it)
            if self.view.data is None:
                return
        self.view.show_ticket(number, from_game=True)
        self._scroll_to_picked()

    def show_fused(self, client=None, pointed=None):
        """(its button; the label on hover, Ctrl+O) Every SI'd piece of a character in Picked
        item: `client`'s (from the game), else the character picked in the app's; `pointed` (the
        Fused hovered over in the game) first and framed."""
        if self.view.data is None:
            self.view.data = data()
            if self.view.data is None:
                return
        app = self.app
        who = getattr(app, "current", None)
        if client is None and who:
            finder = getattr(app, "_client_of", None)
            client = finder(who) if finder is not None else None
        self.view.clear_details()
        f, wrap = self.view.f, max(self.view.wrap, 500)
        if client is None:
            tk.Label(self.view.details, text=f"{who or 'The character picked'} is not logged in. Log in with this "
                                             "character, or select a character that is logged in.", bg=T.CARD,
                     fg=T.MUTED, font=f["text"],
                     wraplength=wrap, justify="left").pack(anchor="w")
        else:
            names = app.char_settings(client.name).get("depository_boxes") or () if client.name else ()
            pieces, note = read_fused(app, client, names)
            draw_fused_list(self.view.details, pieces, f, wrap, who=client.name or "", note=note,
                            pointed=pointed.key if pointed is not None else None)
        self._scroll_to_picked()

    def show_mine(self, client=None):
        """Show my current gear: every piece the character wears (`client`'s, else the one picked in
        the app's), as an analysed player's: its slots with what they came from, its tarot and soul stone."""
        if self.view.data is None:
            self.view.data = data()
            if self.view.data is None:
                return
        app = self.app
        who = getattr(app, "current", None)
        if client is None and who:
            finder = getattr(app, "_client_of", None)
            client = finder(who) if finder is not None else None
        self.view.clear_details()
        f, wrap = self.view.f, max(self.view.wrap, 500)
        if client is None:
            tk.Label(self.view.details, text=f"{who or 'The character picked'} is not logged in. Log in with this "
                                             "character, or select a character that is logged in.", bg=T.CARD,
                     fg=T.MUTED, font=f["text"],
                     wraplength=wrap, justify="left").pack(anchor="w")
            self._scroll_to_picked()
            return
        from .hover_prices import pointed_for
        bag = pointed_for(app, client).bag()
        draw_fused_list(self.view.details, worn_pieces(bag), f, wrap, title="Currently equipped", who=client.name or "",
                        about="Shows every equipped item, the source item for each slot (SI’d items are "
                              "highlighted in purple), and each item’s tarot and soul stone.", headline=showing(client.name or "your"),
                        empty="Your inventory could not be read. Try again in a moment." if bag is None else "No gear "
                                                                                                      "equipped.")
        self._scroll_to_picked()

    def show_analyzed(self, client, number=None):
        """(the label on the Analyze window, Ctrl+O there) Every piece of the player analysed in
        `client`'s game, in Picked item; the one hovered over (item `number`) first and framed."""
        if self.view.data is None:
            self.view.data = data()
            if self.view.data is None:
                return
        slots = getattr(client, "hover_slots", None)
        pieces = slots.analyzed_pieces() if slots is not None else []
        gear = dict(getattr(slots, "analyze_gear", None) or {}) if slots is not None else {}
        header = getattr(slots, "analyze_header", None) or ()
        self.view.clear_details()
        pointed = next((p.key for p in pieces if p.number == number), None)
        names = name_choices(header)
        holder = draw_fused_list(self.view.details, pieces, self.view.f, max(self.view.wrap, 500), title="Their gear",
                                 about=THEIR_ABOUT, pointed=pointed,
                                 empty="Open the Analyze window for a player in-game, then try again.",
                                 headline=showing(names[0] if names else "") if gear else "")
        if gear:
            self._save_row(holder, gear, name_choices(header))
        self._scroll_to_picked()

    def _ask(self, headline, text, yes, do):
        """A yes / Cancel question in the app's own window card (problems.card)."""
        from .problems import card
        self.asked = card(self.app, headline, items=[("", text)], buttons=(("Cancel", None, False), (yes, do, True)))

    SAVED_HINT = "Saved gear sets…"

    def _refresh_saved(self):
        from .analyze import saved
        players = saved()
        self.saved_names = [p["name"] for p in players]
        self.saved_box.configure(values=[f"{p['name']} · {_when(p.get('at'))}" for p in players] or ["(no "
                                                                                                     "saved "
                                                                                                     "gear "
                                                                                                     "sets)"])
        self.saved_box.set(self.SAVED_HINT)

    def _pick_saved(self):
        """Load saved gear set: the one picked in the list (nothing happens on picking alone)."""
        at = self.saved_box.current()
        if 0 <= at < len(getattr(self, "saved_names", ())):
            self.show_saved(self.saved_names[at])
        else:
            self.view.clear_details()
            tk.Label(self.view.details, text=("Select a saved gear set from the list, then choose Load Saved Gear "
                                              "Set.")
                     if getattr(self, "saved_names", None) else "No gear sets have been saved yet. Analyze a "
                                                                "player in-game, then select Save As in their "
                                                                "gear list.", bg=T.CARD, fg=T.MUTED, font=self.view.f["text"]).pack(anchor="w")

    def _save_row(self, holder, gear, names):
        """Under Their gear's title: "Save as [name] Save": a text field with the player's name filled
        in (name_choices' first), to change at will. Replacing a saved one asks first."""
        from .analyze import saved, save_player
        f = self.view.f
        row = tk.Frame(holder, bg=T.CARD)
        row.pack(after=holder.title_row, fill="x", pady=(6, 6))
        tk.Label(row, text="Save as", bg=T.CARD, fg=T.MUTED, font=f["small"]).pack(side="left")
        entry = ttk.Entry(row, width=28)
        entry.insert(0, names[0] if names else "")
        entry.pack(side="left", padx=6)
        self.save_name = entry
        said = tk.Label(row, text="", bg=T.CARD, fg=T.FAINT, font=f["small"])

        def write(name):
            if save_player(name, gear):
                said.configure(text="Saved. Select it under Saved Gear Sets, then choose Load Saved Gear Set.", fg=T.GREEN)
                self._refresh_saved()

        def save():
            name = " ".join(entry.get().split())
            if not name:
                said.configure(text="Enter or select a name first.", fg=T.PINK)
                return
            old = next((p for p in saved() if p["name"] == name), None)
            if old is None:
                write(name)
                return
            self._ask(f"Replace {name}?", f"Saved {_when(old.get('at'))}. Saving again replaces it with this "
                      "player’s current gear.",
                      "Replace", lambda: write(name))
        self.save_button = ttk.Button(row, text="Save", style="Accent.TButton", command=save)
        self.save_button.pack(side="left")
        entry.bind("<Return>", lambda e: save())
        said.pack(side="left", padx=(10, 0))

    def show_saved(self, name):
        """A saved player's gear in Picked item, as it was when saved, with Remove."""
        from .analyze import remove_saved, saved
        if self.view.data is None:
            self.view.data = data()
            if self.view.data is None:
                return
        player = next((p for p in saved() if p["name"] == name), None)
        self.view.clear_details()
        if player is None:
            return
        f = self.view.f
        holder = draw_fused_list(self.view.details, pieces_of(player["gear"]), f, max(self.view.wrap, 500),
                                 title="Saved gear set", who=f"saved {_when(player.get('at'))}",
                                 about="Captured from the game’s Analyze window: the player’s equipped items, "
                                       "the source item for each slot, and each item’s tarot and soul stone.", headline=showing(name))
        row = tk.Frame(holder, bg=T.CARD)
        row.pack(after=holder.title_row, fill="x", pady=(6, 6))

        def remove():
            remove_saved(name)
            self._refresh_saved()
            self.view.clear_details()
            tk.Label(self.view.details, text=f"{name}'s saved gear set deleted.", bg=T.CARD, fg=T.FAINT,
                     font=f["small"]).pack(anchor="w")
        self.remove_button = ttk.Button(row, text="Delete Saved Gear Set", command=lambda: self._ask(
            f"Delete {name}'s saved gear set?", f"Saved {_when(player.get('at'))}. This cannot be undone.",
            "Delete", remove))
        self.remove_button.pack(side="left")
        self._scroll_to_picked()

    def _scroll_to_picked(self):
        """Picked item scrolled into view."""
        self.frame.update_idletasks()
        canvas = next((w for w in self.frame.winfo_children() if isinstance(w, tk.Canvas)), None)
        inner = canvas.winfo_children()[0] if canvas is not None and canvas.winfo_children() else None
        if inner is not None and inner.winfo_height() > 1:
            y = self.picked.winfo_rooty() - inner.winfo_rooty() - 8
            canvas.yview_moveto(max(0.0, y / inner.winfo_height()))

    def refresh(self):
        """(settings changed elsewhere: the quick settings over the game) The ticks as they are now."""
        for key, (_, var) in self.ticks.items():
            var.set(bool(self.app.settings.get(key, True)))


# ---------------------------------------------------------------- over the game

def _game_panel():
    from .tank import GamePanel
    return GamePanel


SIZES_KEYS = ("lookup_width", "lookup_text", "lookup_rows")


class LookupPanel(_game_panel()):
    """The Item Lookup over the game: its hotkey opens and closes it; its gear has the quick
    settings (BuffOverlay's "lookup" panel); unlocked, it is dragged by its title."""

    title = "CLEAR-B Overlay: item lookup"
    setting = "lookup_panel"
    kind = "lookup"
    DEFAULT = (20, 110)              # its place on the game window at first

    def __init__(self, app, client):
        super().__init__(app, client)
        self.opened = False
        self.view = None
        self.built_with = None
        self.drag = None

    def settings(self):
        return self.app.char_settings(self.client.name) if self.client.name else {}

    def sizes(self):
        s = self.settings()
        return tuple(int(s.get(k) or d) for k, d in zip(SIZES_KEYS, (440, 9, 6)))

    def toggle(self):
        self.opened = not self.opened
        if not self.opened:
            overlay = getattr(self.client, "buffs", None)
            if overlay is not None:
                overlay.close_panel(self.kind)

    def wanted(self):
        return self.opened

    def find(self):
        return self.client.hwnd if self.opened else None

    def read(self):
        pass

    def build(self, body):
        self.body = body
        self._fill()

    def _fill(self):
        body = self.body
        for w in body.winfo_children():
            w.destroy()
        width, text, rows = self.built_with = self.sizes()
        head = tk.Frame(body, bg=T.CARD, cursor="fleur" if self._unlocked() else "")
        head.pack(fill="x")
        title = T.label(head, "Item Lookup", font=("Segoe UI Semibold", max(10, text + 1)))
        title.pack(side="left")
        shut = T.label(head, "×", fg=T.MUTED, font=("Segoe UI", 12), cursor="hand2")
        shut.pack(side="right")
        shut.bind("<Button-1>", lambda e: self.toggle())
        self.gear = T.label(head, "⚙", fg=T.MUTED, font=("Segoe UI", 11), cursor="hand2")
        self.gear.pack(side="right", padx=(0, 8))
        self.gear.bind("<Button-1>", lambda e: self._quick())
        for w in (head, title):
            w.bind("<ButtonPress-1>", self._drag_start)
            w.bind("<B1-Motion>", self._drag_move)
            w.bind("<ButtonRelease-1>", self._drag_end)

        def keyboard(field):
            field.bind("<Button-1>", lambda e: self._take_focus(field))
            field.bind("<Escape>", lambda e: self._give_back(field))
        self.view = LookupView(body, compact=True, on_field=keyboard, text_size=text, rows=rows,
                               wrap=max(200, width - 50))
        self.view.frame.pack(fill="both", expand=True, pady=(6, 0))
        self.field = self.view.field

    def _quick(self):
        overlay = getattr(self.client, "buffs", None)
        if overlay is not None:
            overlay.toggle_panel(self.kind, self.gear)

    def _unlocked(self):
        overlay = getattr(self.client, "buffs", None)
        return bool(overlay is not None and overlay.unlocked)

    def _drag_start(self, e):
        if self._unlocked() and self.top is not None:
            self.drag = (e.x_root - self.top.winfo_x(), e.y_root - self.top.winfo_y())

    def _drag_move(self, e):
        if self.drag:
            x, y = e.x_root - self.drag[0], e.y_root - self.drag[1]
            self.top.geometry(f"+{int(x)}+{int(y)}")
            self.dragged_to = (x, y)

    def _drag_end(self, e):
        if not self.drag:
            return
        self.drag = None
        from .winutil import client_origin_and_size
        try:
            game = client_origin_and_size(self.client.hwnd)
        except Exception:
            return
        if not PL.usable(game) or not hasattr(self, "dragged_to"):
            return
        ox, oy, _, _ = game
        self.settings()["lookup_position"] = [int(self.dragged_to[0] - ox), int(self.dragged_to[1] - oy)]
        self.app.save_settings()
        self.geometry = None

    def refresh(self):
        from .winutil import client_origin_and_size
        if self.sizes() != self.built_with:          # (its quick settings changed a size)
            self._fill()
        if self.drag:
            return
        try:
            ox, oy, cw, ch = client_origin_and_size(self.client.hwnd)
        except Exception:
            return
        dx, dy = PL.sane(self.settings().get("lookup_position")) or self.DEFAULT
        self.put(self.built_with[0], ox + dx, oy + dy)


class HoverSlots(_game_panel()):
    """A label by the item you hover over in another player's bazaar stall, the game's Analyze window
    (another player's gear: analyze.py) and, with lookup_point_own, your bag, a box and the Material
    Tank: its three slots (and where it drops); a ticket's choices and each set's bonus; an upgrade
    the data hasn't ("+1"), its base item's slots, marked so. Nothing for what the lookup doesn't
    know. Below the price label when that one shows too. On the Analyze window: "Show ALL their
    pieces in the app", or that it can't tell whose pieces they are (never another player's).

    An SI'd piece in your bag or a box: its slots as they are, each saying which piece it came from.

    The mouse goes through it, except on a ticket and an SI'd piece: then it has "Open in app and
    show all gear pieces" or "Show ALL SI'd items in the app" (Ctrl+O does the same), and it stays on
    that item for LEAVE seconds off any item, until the pointer rests REST seconds on another item
    (so the pointer can go to the button across other items), and while the pointer is on its
    button, or moves on it (resting ON_LABEL seconds elsewhere on it, it goes). Taller than the game
    window, it is laid out in two columns, and if that is still too tall, the last lines are left
    out (it says how many). It never takes the focus from the game."""

    title = "CLEAR-B Overlay: item slots"
    setting = "lookup_point"
    WIDTH = 300
    TICKET_WIDTH = 340
    CHOICES = 8                         # a ticket's choices shown at most (all of them: Tools, Item Lookup)
    REST = 0.25                         # seconds on another item before it replaces a ticket
    LEAVE = 0.3                         # seconds off any item before a ticket's label goes
    ON_LABEL = 1.0                      # seconds resting on the label (off its button) before it goes
    MARGIN = 8                          # pixels the label keeps from the game window's bottom

    def __init__(self, app, client):
        super().__init__(app, client)
        from .hover_prices import StallWindow, pointed_for
        self.pointed = pointed_for(app, client)     # (the price label's too: one read for both)
        shared = getattr(getattr(client, "stall_prices", None), "stall", None)
        self.stall = shared if shared is not None else StallWindow(client)     # (one reader for both)
        self.stall_cells = []           # [(rect, item, None, the stall's rect)] of the stall shown
        self.stall_read_at = 0.0
        self.names = None
        self.spot = None
        self.shown = None
        self.f = None
        self.held = None                # the item number of the ticket or SI'd piece shown (with its button), or None
        self.held_what = None           # what it shows then (pointed())
        self.other = None               # (what the pointer is on instead, since when) while one is held
        self.clicks = False             # the label takes clicks (a ticket), else the mouse goes through
        self.button = None              # its button (a ticket's, an SI'd piece's), or None
        self.label_at = None            # (where the pointer rests on the label, since when)
        self.columns = None             # the two columns it is laid out in, or None
        from .analyze import AnalyzeWindow, Analyzed
        self.analyze_win = AnalyzeWindow(client)
        self.analyzed = Analyzed(client)
        self.analyze_cells = []         # [(rect, item, None, window rect, (S2 from, S3 from), source)]
        self.analyze_gear = {}          # {gear slot: (item, S2 from, S3 from)} of the player analysed
        self.analyze_read_at = 0.0

    def _build(self):
        """Only a label: the mouse goes through it, and it never takes the keyboard."""
        from .winutil import not_closable, overlay_style
        from . import popups
        top = tk.Toplevel(self.app.root, bg=T.CARD, highlightthickness=1, highlightbackground=T.BORDER)
        top.title(self.title)
        top.overrideredirect(True)
        not_closable(top)
        top.attributes("-topmost", True)
        top.withdraw()
        self.top = top
        self.body = tk.Frame(top, bg=T.CARD, padx=8, pady=6)
        self.body.pack(fill="both", expand=True)
        popups.dress(top, self.app)
        top.attributes("-alpha", 0.97)           # (a layered window needs its see-through set to show)
        top.update_idletasks()
        overlay_style(top, click_through=True)

    def _read_stall(self):
        """The listings of another player's stall, when one is open (every READ_EVERY seconds)."""
        import time
        from .hover_prices import READ_EVERY, unique_names
        now = time.monotonic()
        if now - self.stall_read_at < READ_EVERY:
            return
        self.stall_read_at = now
        cells = []
        try:
            win = self.stall.window()
            if win:
                window = self.stall.rect(win)
                prices = getattr(self.client, "stall_prices", None)      # (its listings, when it has just
                if prices is not None and getattr(prices, "read_win", None) == win \
                        and now - getattr(prices, "read_at", 0.0) < READ_EVERY:      # read this stall)
                    listings = prices.listings
                else:
                    if self.names is None:
                        self.names = unique_names()
                    listings = self.stall.listings(win, self.names)
                d = data() if ready() else None
                cells = []
                for l in listings:
                    item = l.item if l.item is not None else (d.number_for(l.name) if d is not None else None)
                    if item is not None:
                        cells.append((l.rect, item, None, window, None, "stall"))
        except Exception as e:
            log.debug("%s: the stall can't be read: %s", self.client.label(), e)
        self.stall_cells = cells

    ANALYZE_EVERY = 1.0                 # seconds between reads of the Analyze window and its player
    WORN_BY = "Worn by the player you analyse"

    def _own(self):
        """Whether the label shows in your own bag, boxes and Tank too (lookup_point_own)."""
        app = getattr(self, "app", None)
        return bool(app is not None and app.settings.get("lookup_point_own", False))

    def _read_analyze(self):
        """The Analyze window's cells and the pieces of the player it shows (analyze.py), every
        ANALYZE_EVERY seconds while it is open on its Equipment tab."""
        import time
        from .analyze import CELL_SLOTS, FOUND
        now = time.monotonic()
        if now - getattr(self, "analyze_read_at", 0.0) < self.ANALYZE_EVERY:
            return
        self.analyze_read_at = now
        cells, gear = [], {}
        try:
            win = self.analyze_win.window()
            grid = self.analyze_win.grid(win) if win else None
            if grid:
                window = self.analyze_win.rect(win)
                header = self.analyze_win.header(win)
                state, found = self.analyzed.gear(header, self.analyze_win.marked(grid))
                self.analyze_header = header if found else ()
                gear = found or {}
                for cell, place in grid:
                    rect, slot = self.analyze_win.rect(cell), CELL_SLOTS[place]
                    if state != FOUND:
                        cells.append((rect, -1, None, window, None, state))
                    elif slot in gear:
                        item, *si = gear[slot]                  # (S2 from, S3 from, tarot, soul stone)
                        cells.append((rect, item, None, window, tuple(si), "analyze", slot))
        except Exception as e:
            self._warn_once("analyze", "%s: the Analyze window can't be read: %s", self.client.label(), e)
        self.analyze_cells, self.analyze_gear = cells, gear

    def _warn_once(self, what, *args):
        """A read that failed: in the log as a warning the first time, at debug level after."""
        told = self.__dict__.setdefault("_warned", set())
        (log.debug if what in told else log.warning)(*args)
        told.add(what)

    def analyzed_pieces(self):
        """[Fused] of every piece of the player analysed (all their slots, SI'd or not), by gear slot."""
        return pieces_of(getattr(self, "analyze_gear", None) or {})

    def find(self):
        if self._own():
            self.pointed.read()
        self._read_stall()
        self._read_analyze()
        return bool((self.pointed.cells if self._own() else ()) or self.stall_cells or self.analyze_cells) or None

    def read(self):
        pass

    def at(self, point, own=None):
        """The Spot under `point`: in a stall, the Analyze window and (`own`; None: as set) your
        bag, boxes and Tank."""
        from .hover_prices import Spot, inside
        spot = self.pointed.at(point) if (self._own() if own is None else own) else None
        for cells in (self.stall_cells, getattr(self, "analyze_cells", ())):
            if spot is None:
                found = next((c for c in cells if inside(c[0], point)), None)
                spot = Spot(*found) if found else None
        return spot

    def what(self, spot):
        """data().pointed() of the Spot's item, or None (nothing while the data is still being read);
        on the Analyze window while its player isn't known: ("unsure", analyze.SEARCHING or UNSURE)."""
        if spot is None:
            return None
        if spot.item == -1:
            state = getattr(spot, "source", None)
            if state == "missing":
                self._tell_missing()
            return ("unsure", state)
        if not ready():
            start_loading()
            return None
        d = data()
        analyze = getattr(spot, "source", None) == "analyze"
        if d is None:
            return None
        key = (id(d), spot.item, getattr(spot, "si", None), getattr(spot, "source", None), getattr(spot, "slot", None))
        last = getattr(self, "_what_last", None)
        if last is not None and last[0] == key:
            return last[1]                      # (asked up to three times a tick for the same spot)
        what = self._what(d, spot, analyze)
        self._what_last = (key, what)
        return what

    def _what(self, d, spot, analyze):
        if analyze:
            from .analyze import SLOT_NAMES
            slot = getattr(spot, "slot", None)
            what = d.pointed(spot.item, spot.si or (-1, -1), slot_name=SLOT_NAMES[slot] if slot is not None else "")
        else:
            what = d.pointed(spot.item, getattr(spot, "si", None))
        if what is not None and what[0] in ("si", "piece") and analyze:
            what[1].where = self.WORN_BY
        return what

    _missing_told = []                  # (the popup about the players' lists: once per run)

    def _tell_missing(self):
        if self._missing_told:
            return
        self._missing_told.append(True)
        try:
            from .problems import error
            head, text = self.UNSURE["missing"]
            error(self.app, head, text, ("Other Item Lookup features remain available, including your inventory, "
                                         "depository boxes, and bazaar stalls."))
        except Exception:
            log.debug("the popup couldn't be shown", exc_info=True)

    def _target(self, what, spot):
        """What its button (and Ctrl+O) opens for `what` at `spot`: ("ticket", number), ("si",
        Fused), ("analyzed", item number) on the Analyze window, or None."""
        if what is None:
            return None
        if getattr(spot, "source", None) == "analyze" and what[0] in ("item", "base", "si", "piece"):
            return ("analyzed", spot.item)
        return what if what[0] in ("ticket", "si") else None

    @staticmethod
    def _cursor():
        """The pointer on the screen (x, y), or None."""
        try:
            from .hover_prices import W as WT
            point = WT.POINT()
            ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
            return point.x, point.y
        except Exception:
            return None

    @staticmethod
    def _over(widget, point):
        try:
            x, y = widget.winfo_rootx(), widget.winfo_rooty()
            return x <= point[0] < x + widget.winfo_width() and y <= point[1] < y + widget.winfo_height()
        except Exception:
            return False

    def _pointer_on_label(self):
        if self.top is None or not self.visible:
            return False
        point = self._cursor()
        return point is not None and self._over(self.top, point)

    def _pointer_on_button(self):
        button = getattr(self, "button", None)
        point = self._cursor()
        return button is not None and point is not None and self._over(button, point)

    def _keeps_on_label(self, now):
        """Whether the pointer on the label keeps it: on its button, or moving on it (resting
        ON_LABEL seconds elsewhere on it, not)."""
        if not self._pointer_on_label():
            self.label_at = None
            return False
        if self._pointer_on_button():
            return True
        point = self._cursor()
        if getattr(self, "label_at", None) is None or self.label_at[0] != point:
            self.label_at = (point, now)
        return now - self.label_at[1] < self.ON_LABEL

    def wanted(self):
        import time
        from .hover_prices import pointer_on
        spot = self.at(pointer_on(self.client))
        new = spot if self.what(spot) is not None else None
        if self.held is not None and self.visible:
            if (new is not None and new.item == self.held) or self._keeps_on_label(time.monotonic()):
                self.other = None
                if new is not None:
                    self.spot = new
                return True
            key = new.item if new is not None else None
            if self.other is None or self.other[0] != key:
                self.other = (key, time.monotonic())
            if time.monotonic() - self.other[1] < (self.REST if new is not None else self.LEAVE):
                return True                          # (on its way to the button, perhaps)
            self.held = self.other = None
        self.spot = new
        return self.spot is not None

    def pointed_target(self):
        """(Ctrl+O) What the pointer is on, a ticket ("ticket", number) or an SI'd piece ("si",
        Fused), or the one the label holds, or None."""
        from .hover_prices import pointer_on
        try:
            self.find()
            self.pointed.read()                    # (Ctrl+O: your own items too, whatever is set)
            spot = self.at(pointer_on(self.client), own=True)
            target = self._target(self.what(spot), spot)
        except Exception as e:
            self._warn_once("ctrl+o", "%s: what the pointer is on can't be read (Ctrl+O): %s",
                            getattr(getattr(self, "client", None), "name", None), e)
            target = None
        if target is not None:
            return target
        return self.held_what if self.visible and self.held is not None else None

    def _open(self, what):
        """Its button: the ticket, every SI'd piece, or every piece of the player analysed, in the app."""
        self.held = self.held_what = self.other = None
        self.hide()
        name, args = {"ticket": ("open_ticket", (what[1],)), "si": ("open_fused", (self.client, what[1])),
                      "analyzed": ("open_analyzed", (self.client, what[1]))}[what[0]]
        opener = getattr(self.app, name, None)
        if opener is not None:
            opener(*args)

    def _clicks(self, on):
        """The label takes clicks (a ticket's button) or lets the mouse through."""
        if on == self.clicks or self.top is None:
            return
        from .winutil import overlay_style
        self.clicks = on
        overlay_style(self.top, click_through=not on)

    IN_STALL = ("Bazaar stall data is shown as listed in the spreadsheets. SI, tarot, and soul stone details "
                "cannot be read here.")
    BUTTONS = {"ticket": "Show All Gear in the App", "si": "Show All SI’d Items in the App",
               "analyzed": "Show All Set Pieces in the App"}
    UNSURE = {"searching": ("Reading gear…", "Locating the analyzed player’s gear in game memory. The "
                                                     "initial scan may take a few seconds."),
              "missing": ("Could not find this player’s gear", "Could not locate the player-gear data in game memory. "
                                                          "A game update may have changed its structure. Report "
                                                          "this to Lacrima on Discord (.lacrima)."),
              "unsure": ("Could not identify this player", "The app identifies players by their SI’d items "
                                                          "(marked with a purple + in this window). If the "
                                                          "player has no SI’d items, or shares the same SI’d "
                                                          "items as another analyzed player, no gear is shown "
                                                          "rather than displaying a guess.")}

    def _draw(self, what, size, columns=False, target=None):
        """The label's content; `columns`: in two columns (too tall for the game window); `target`:
        what its button opens (_target), or None (no button). Returns the columns, or None."""
        for w in self.body.winfo_children():
            w.destroy()
        self.f = fonts(size)
        self.button = None
        if target is None and what[0] in ("ticket", "si"):
            target = what
        if what[0] == "unsure":
            head, text = self.UNSURE.get(what[1], self.UNSURE["unsure"])
            tk.Label(self.body, text=head, bg=T.CARD, fg=T.TEXT, font=self.f["head"]).pack(anchor="w")
            tk.Label(self.body, text=text, bg=T.CARD, fg=T.MUTED, font=self.f["small"], wraplength=self.TICKET_WIDTH - 30,
                     justify="left").pack(anchor="w", pady=(2, 0))
            return None
        wide = target is not None
        if what[0] == "ticket":
            cols = draw_ticket(self.body, what[1], self.f, wrap=self.TICKET_WIDTH - 30, sets=True,
                               most=self.CHOICES, columns=columns)
        elif what[0] == "si" or what[0] == "piece" and (what[1].item is None or what[1].item.empty()):
            cols = draw_fused(self.body, what[1], self.f, wrap=self.TICKET_WIDTH - 30, columns=columns)
        elif what[0] == "piece":                # (not SI'd: the item as the sheets have it, its tarot and soul stone)
            piece = what[1]
            cols = draw_item(self.body, piece.item, self.f, wrap=self.TICKET_WIDTH - 30, sources=False, places=1,
                             columns=columns)
            if piece.where:
                tk.Label(self.body, text=piece.where, bg=T.CARD, fg=T.FAINT,
                         font=self.f["small"]).pack(anchor="w", pady=(4, 0))
            draw_enchants(cols[1] if cols else self.body, piece, self.f, self.TICKET_WIDTH - 30)
        else:
            note = ((f"{what[2]}: not found in the spreadsheets. Showing the base item’s slots; the upgraded item "
                     "may have stronger stats.")
                    if what[0] == "base" else "")
            cols = draw_item(self.body, what[1], self.f, wrap=(self.TICKET_WIDTH if wide else self.WIDTH) - 30,
                             sources=False, places=1, columns=columns, note=note)
            if wide and getattr(getattr(self, "spot", None), "source", None) == "analyze":
                tk.Label(self.body, text=self.WORN_BY, bg=T.CARD, fg=T.FAINT,
                         font=self.f["small"]).pack(anchor="w", pady=(4, 0))
            if getattr(getattr(self, "spot", None), "source", None) == "stall":
                tk.Label(self.body, text=self.IN_STALL, bg=T.CARD, fg=T.FAINT, font=self.f["small"],
                         wraplength=self.WIDTH - 30, justify="left").pack(anchor="w", pady=(4, 0))
        if target is not None:
            tk.Frame(self.body, bg=T.BORDER, height=1).pack(fill="x", pady=(10, 8))
            self.button = ttk.Button(self.body, text=self.BUTTONS[target[0]], style="Accent.TButton",
                                     command=lambda t=target: self._open(t))
            self.button.pack(fill="x")
            tk.Label(self.body, text="or press Ctrl+O while hovering", bg=T.CARD, fg=T.FAINT,
                     font=self.f["small"]).pack(pady=(4, 0))
        return cols

    def _layout(self, what, size, room, target=None):
        """Drawn to fit `room` pixels of height: as it is, else in two columns, else in two columns
        with the last lines of the taller one left out (and how many said)."""
        if target is None and what[0] in ("ticket", "si"):
            target = what
        self.columns = self._draw(what, size, target=target)
        self.top.update_idletasks()
        if self.top.winfo_reqheight() <= room:
            return
        self.columns = self._draw(what, size, columns=True, target=target)
        if not self.columns:
            return
        cut = {}
        for _ in range(12):                     # (a few rounds: each leaves out as many lines as it needs to)
            self.top.update_idletasks()
            over = self.top.winfo_reqheight() - (room - 24)      # (room for the note too)
            if over <= 0:
                break
            col = max(self.columns, key=lambda c: c.winfo_reqheight())
            lines = [w for w in _descendants(col) if getattr(w, "line", False)]
            if not lines:
                break
            gone = 0
            while lines and gone < over:
                line = lines.pop()
                gone += line.winfo_reqheight()
                line.destroy()
                cut[col] = cut.get(col, 0) + 1
        where = "Ctrl+O shows all" if target is not None else "Tools, Item Lookup shows all"
        for col, n in cut.items():
            tk.Label(col, text=(f"+{n} more lines: {where}" if n != 1 else
                                f"+{n} more line: {where}"), bg=T.CARD, fg=T.FAINT,
                     font=self.f["small"]).pack(anchor="w", pady=(4, 0))

    def refresh(self):
        from .hover_prices import on_screen
        from .winutil import client_origin_and_size
        what = self.what(self.spot)
        if what is None:
            return
        size = int(self.app.char_settings(self.client.name).get("lookup_text") or 9) if self.client.name else 9
        try:
            x, y, w, h = on_screen(self.client, self.spot.window or self.spot.rect)
            ox, oy, cw, ch = client_origin_and_size(self.client.hwnd)
        except Exception:
            return
        source = getattr(getattr(self, "spot", None), "source", None)
        panel = self._panel_above(source)
        under = None                            # (the panel it goes under, or None)
        if panel is not None:
            below = panel.top.winfo_y() + panel.top.winfo_height() + 4
            if oy + ch - below - self.MARGIN >= self.MIN_UNDER:
                under, y = panel, below
            elif source == "stall":             # (no room under the stall's price panel: the stall's other side)
                source = "other side"
        room = oy + ch - y - self.MARGIN
        target = self._target(what, self.spot)
        key = (what[0], getattr(what[1], "key", getattr(what[1], "number", what[1])), size, room,
               target and (target[0], getattr(target[1], "key", target[1])))
        if self.shown != key:
            self.shown = key
            self._layout(what, size, room, target)
        self.held = self.spot.item if target is not None else None
        self.held_what = target
        self._clicks(target is not None)
        self.top.update_idletasks()
        wide = target is not None or what[0] == "unsure"
        most = (self.TICKET_WIDTH if wide else self.WIDTH) * (2 if self.columns else 1)
        width = max(220, min(most, self.top.winfo_reqwidth()))
        height = self.top.winfo_reqheight()
        if under is not None:                   # (under a price panel, lined up with its outer edge)
            left = under.top.winfo_x()
            px = left + under.top.winfo_width() - width if left < x else left
        elif source == "other side":            # (the stall's price panel is on one side: this on the other)
            px = x + w + 4 if self._panel_left_of(x) else x - width - 4
        elif source is not None and source != "stall":
            px = x - width - 4                  # (the Analyze window: on its left, clear of the game's tooltip)
            if px < ox:
                px = x + w + 4
        else:
            px = x + w + 4
            if px + width > ox + cw:
                px = x - width - 4
        if under is None and y + height > oy + ch:      # (all of it on the game window: moved up)
            y = max(oy, oy + ch - height)
        self.put(width, px, y)

    MIN_UNDER = 150                     # pixels under a price panel the label needs, else it goes elsewhere

    def _panel_above(self, source):
        """The price panel the label goes under: the stall's (in a stall), the price label (in your
        bag, a box, the Tank); None when it isn't showing."""
        name = "stall_prices" if source == "stall" else "hover_price" if source is None else None
        panel = getattr(self.client, name, None) if name else None
        if panel is None or not getattr(panel, "visible", False) or getattr(panel, "top", None) is None:
            return None
        return panel

    def _panel_left_of(self, x):
        panel = getattr(self.client, "stall_prices", None)
        top = getattr(panel, "top", None)
        return top is not None and top.winfo_x() < x

"""The game's Analyze window (another player's gear: "Analyze > Human", its Equipment tab) and that
player's pieces, with what their S2 and S3 come from (SI), read from the game's memory. Reading only.

What the game keeps (found 2026-12-16, checked on two analysed players):
- The window: class WINDOW_CLASS; its Equipment tab has a grid of 15 cells (CELL_CLASS, 37 pixels
  apart, five to a row), each with its place in the grid at CELL_INDEX_AT (0 top left, 14 bottom
  right). The cells hold no item number; CELL_SLOTS says which gear slot each place shows. A cell
  whose piece is SI'd has a child of class MARK_CLASS (the purple "+"; 13 marks for a player with
  13 SI'd pieces, none on their empty slot and their one piece without SIs).
- Every player the game knows of (those around you, those you've analysed) has a holder object
  (class HOLDER_CLASS) with, at GEAR_AT, a tree of their worn pieces (head, count): a node is left,
  parent, right, the gear slot (0-14), the slot again, the item number (ITEM_AT), its tarot and soul
  stone (u16 at ENCHANT_AT; 0: none), ..., the items its S2 and S3 come from (STATS_AT, SPECIAL_AT;
  -1: its own). The tarot, soul stone, S2 and S3 are filled in only when the player is analysed (0
  and -1 for everyone else), and kept afterwards.
- Nothing links the window to its player's holder. So: the one holder whose SI'd slots are the
  window's marked cells; of several alike, the one found for the same window header before, or
  whose SIs were just filled in. Else (no marks: no SI'd piece to tell them by) it can't tell, and
  says so: never another player's pieces.
"""
import datetime
import json
import logging
import os
import struct
import threading
import time

from .tank import GameWindow

log = logging.getLogger("analyze")

WINDOW_CLASS = 0x171A844
CELL_CLASS = 0x174F7AC
CELL_INDEX_AT = 0x160
CELLS = 15
# The gear slot (the tree's keys: equip.GEAR_SLOTS) each place in the grid shows, left to right and
# top to bottom (seen: weapon, ammo, ring, earring...; Pure Drop +2 at place 3, Halo Disk +3 at 9;
# 7 and 8 by the marks: the piece without SIs, slot 2, unmarked at 8).
CELL_SLOTS = (13, 14, 8, 9, 12, 0, 1, 7, 2, 11, 3, 4, 5, 6, 10)
MARK_CLASS = 0x16EC0E0
HOLDER_CLASS = 0x016CB914
GEAR_AT = 0x48
KEY_AT, ITEM_AT, ENCHANT_AT, STATS_AT, SPECIAL_AT = 0x0C, 0x14, 0x18, 0x28, 0x2C
# The gear slots by the names the Item Lookup's pieces have (the game calls 1 and 2 "License")
SLOT_NAMES = ("Head", "Face", "Neck", "Top", "Gloves", "Bottom", "Shoes", "COMP", "Ring", "Earring", "Extra",
              "Back", "Talisman", "Weapon", "Ammo")
NODE_READ = 0x30
SEARCH_AGAIN = 30.0             # seconds before holders are looked for again (new players around)
SETTLE = 1.5                    # seconds a newly opened window waits for its player's SIs before "can't tell"
FOUND, SEARCHING, UNSURE, MISSING = "found", "searching", "unsure", "missing"   # (MISSING: no player lists found at all)


class AnalyzeWindow(GameWindow):
    """A client's Analyze window, shown on its Equipment tab (its grid of 15 cells)."""

    window_class = WINDOW_CLASS
    not_found_again = 300.0             # (made when first opened: the look at new controls finds it; a
                                        # search through all of them every 30 s cost 0.2-0.4 s each)

    def is_it(self, c):
        return self.grid(c) is not None

    def grid(self, win):
        """[(cell, place in the grid)] of the window's shown grid, or None."""
        reads = self.client.reads
        level = [win]
        for _ in range(3):
            level = [k for o in level for k in (reads.children(o) or ())]
            for k in level:
                kids = reads.children(k) or []
                if len(kids) == CELLS and self._is(kids[0], CELL_CLASS):
                    out = []
                    for cell in kids:
                        if reads.shown(cell) is not True:
                            return None                 # (another tab)
                        place = self.client.mem.u32(cell + CELL_INDEX_AT)
                        if not 0 <= place < CELLS:
                            return None
                        out.append((cell, place))
                    return out
        return None

    def marked(self, grid):
        """The gear slots whose cells show the SI mark."""
        reads, mem = self.client.reads, self.client.mem
        return frozenset(CELL_SLOTS[place] for cell, place in grid
                         if any(mem.u32(k) == MARK_CLASS for k in (reads.children(cell) or ())))

    def header(self, win):
        """The window's texts that tell a player (title, name, level, alignment), not their HP/MP."""
        return tuple(t.strip() for _, t in self._texts(win, 3) if t and t.strip() and "/" not in t)


def read_gear(mem, holder):
    """{gear slot: (item, S2 from, S3 from, tarot, soul stone)} of a holder's tree, or None if it isn't one."""
    head, count = struct.unpack("<2I", mem.read(holder + GEAR_AT, 8))
    if count == 0:
        return {}
    if count > CELLS or not head or head & 3:
        return None
    root = struct.unpack("<I", mem.read(head + 4, 4))[0]
    out, todo, seen = {}, [root], {head}
    while todo:
        n = todo.pop()
        if n in seen or not n:
            continue
        seen.add(n)
        if len(seen) > CELLS + 1:
            return None
        raw = mem.read(n, NODE_READ)
        left, _, right = struct.unpack_from("<3I", raw)
        key, again, item = struct.unpack_from("<3I", raw, KEY_AT)
        if key != again or key >= CELLS:
            return None
        out[key] = (item,) + struct.unpack_from("<2i", raw, STATS_AT) + struct.unpack_from("<2H", raw, ENCHANT_AT)
        todo += [left, right]
    return out if len(out) == count else None


def fused(gear):
    """The gear slots of a player's SI'd pieces (filled in once they are analysed)."""
    return frozenset(slot for slot, (item, s2, s3, *_) in gear.items() if any(s not in (-1, 0, item) for s in (s2, s3)))


def find_holders(pid):
    """The holders in the client's memory (a search through all of it, in a Memory of its own)."""
    from .bundle import memory as M
    from .gear import ANY_SIZE, SCAN_LOCK, _regions
    pattern = struct.pack("<I", HOLDER_CLASS)
    found = []
    with SCAN_LOCK:
        for _, _, base, data in _regions(pid, ANY_SIZE):
            i = data.find(pattern)
            while i != -1:
                if (base + i) % 4 == 0 and base + i not in found:
                    found.append(base + i)
                i = data.find(pattern, i + 1)
    return found


class Analyzed:
    """Whose pieces a client's Analyze window shows (see the module's notes)."""

    def __init__(self, client):
        self.client = client
        self.holders = []               # every holder found
        self.searched_at = 0.0
        self.searching = False
        self.seen = {}                  # holder -> its pieces at the last look (for what changed)
        self.pairs = {}                 # window header -> the holder found for it
        self.key = None                 # (header, marked) at the last look
        self.changed_at = 0.0           # when that last changed
        self.chosen = None              # the holder of the player shown, or None
        self.retried = None             # the window (header, marks) a quick search was made for

    def _search(self):
        try:
            found = find_holders(self.client.pid)
        except Exception as e:
            log.debug("%s: the Analyze window's players can't be looked for: %s", self.client.label(), e)
            found = None
        if found is not None:
            self.holders = found
        self.searched_at = time.monotonic()
        self.searching = False
        (log.info if self.holders else log.warning)(
            "%s: %s player holders found for the Analyze window", self.client.label(), len(self.holders))

    def _start(self):
        self.searching = True
        threading.Thread(target=self._search, daemon=True, name="analyze search").start()

    def _look(self):
        """{holder: pieces} of the holders that have pieces now."""
        out = {}
        for h in self.holders:
            try:
                gear = read_gear(self.client.mem, h)
            except Exception:
                gear = None
            if gear:
                out[h] = gear
        return out

    def gear(self, header, marked):
        """(FOUND, {gear slot: (item, S2 from, S3 from, tarot, soul)}) of the player the window shows (`header`:
        AnalyzeWindow.header(), `marked`: AnalyzeWindow.marked()), or (SEARCHING, None) while it is
        being found, or (UNSURE, None) when it can't tell whose."""
        now = time.monotonic()
        if (header, marked) != self.key:
            self.key, self.changed_at, self.chosen = (header, marked), now, None
        fresh = now - self.changed_at < SETTLE
        if self.chosen is not None:             # (the same window: only its player's list read again)
            try:
                mine = read_gear(self.client.mem, self.chosen)
            except Exception:
                mine = None
            if mine and fused(mine) == marked:
                self.seen[self.chosen] = mine
                return FOUND, mine
            self.chosen = None
        if not self.holders:
            if not self.searching and now - self.searched_at >= SEARCH_AGAIN:
                self._start()
            if self.searching or not self.searched_at or fresh:
                return SEARCHING, None
            return MISSING, None                        # (searched, and none at all: a game update?)
        looked = self._look()
        alike = [h for h, g in looked.items() if marked and fused(g) == marked]
        newly = [h for h in alike if self.seen.get(h) != looked[h]]
        self.seen = looked
        if self.chosen not in alike:
            if len(alike) == 1:
                self.chosen = alike[0]
            elif self.pairs.get(header) in alike:
                self.chosen = self.pairs[header]        # (the same player again)
            elif len(newly) == 1:
                self.chosen = newly[0]                  # (just analysed: its SIs filled in now)
            else:
                self.chosen = None
        if self.chosen is not None:
            self.pairs[header] = self.chosen
            return FOUND, looked[self.chosen]
        if marked and not alike and not self.searching and (now - self.searched_at >= SEARCH_AGAIN
                                                             or self.retried != self.key):
            self.retried = self.key                     # (a player analysed since the last search: look
            self._start()                               # again now, once for this window)
        return (SEARCHING, None) if fresh or (self.searching and marked and not alike) else (UNSURE, None)


# ---------------------------------------------------------------- saved players

SAVED_FILE = "saved_players.json"


def _saved_path():
    from . import storage
    return os.path.join(storage.DATA_DIR, SAVED_FILE)


def saved():
    """The players saved from the Analyze window: [{"name", "at" (when, ISO), "gear": {gear slot (str):
    [item, S2 from, S3 from, tarot, soul stone]}}], newest first. Kept in the app's data folder only."""
    try:
        with open(_saved_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    out = [p for p in data if isinstance(p, dict) and p.get("name") and isinstance(p.get("gear"), dict)] \
        if isinstance(data, list) else []
    return sorted(out, key=lambda p: p.get("at") or "", reverse=True)


def _write(players):
    from .storage import atomic_write
    os.makedirs(os.path.dirname(_saved_path()), exist_ok=True)
    atomic_write(_saved_path(), json.dumps(players, ensure_ascii=False, indent=1))


def save_player(name, gear, when=None):
    """Save a player's pieces (`gear`: read_gear's) as `name` (one of the same name is replaced)."""
    name = " ".join(str(name).split())[:60]
    if not name or not gear:
        return False
    when = when or datetime.datetime.now().isoformat(timespec="minutes")
    entry = {"name": name, "at": when, "gear": {str(k): list(v) for k, v in sorted(gear.items())}}
    _write([entry] + [p for p in saved() if p["name"] != name])
    log.info("a player's gear saved (%s pieces)", len(gear))
    return True


def remove_saved(name):
    _write([p for p in saved() if p["name"] != name])

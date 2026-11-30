"""The game's own party list: where each member's row is (reading only).

The party frames can sit beside the game's party list instead of in a window of their own
(Overlays tab: "Beside the game's party list"). The game's rows stay the game's: clicking a
name there, or the small picture of a member's demon, targets them as always (with a skill
queued, too). The app never clicks them; it only reads where they are, to draw each member's
watched buffs and demon next to their row.

The party list is a window of class LIST_CLASS. Each member's row (ROW_CLASS, 162x37 at 100 %)
holds the name (NAME_CLASS: its text is UTF-16 at [[label+0x100]+0x1C]+4, its length before it),
the HP and MP bars, and the demon's picture (DEMON_CLASS, 37x37).
"""
import logging
import struct
import time
import types

from . import safety as S

log = logging.getLogger("overlay")

LIST_CLASS = 0x1742DAC
ROW_CLASS = 0x17421CC
NAME_CLASS = 0x175111C
DEMON_CLASS = 0x174B1C4
NAME_LABEL_AT, NAME_TEXT_AT = 0x100, 0x1C
MOST_NAME = 32                  # characters
LOOK_AGAIN = 3.0                # seconds between searches for the list while it isn't found


class Row:
    """A member's row in the game's party list: name, rect (x, y, w, h in the game window's
    client pixels), and the demon picture's rect (or None)."""

    def __init__(self, name, rect, demon=None):
        self.name, self.rect, self.demon = name, rect, demon

    def __repr__(self):
        return f"Row({self.name!r}, {self.rect}, {self.demon})"


def _cls(desc, cls):
    return f"class {cls:#x})" in desc


class PartyList:
    """Finds a client's party list (its control number is kept) and reads its rows."""

    def __init__(self, client):
        self.client = client
        self.number = None
        self.searched = 0.0

    def _describe(self, obj):
        return str(self.client.gui.describe(obj))

    def _shown(self, obj):
        return bool(obj) and self.client.reads.shown(obj) is True and "(hidden)" not in self._describe(obj)

    def _rect(self, obj):
        (x, y, w, h), _ = self.client.gui.geometry(obj)
        return x, y, w, h

    def _kids(self, obj, cls, depth=4):
        out, level = [], [obj]
        for _ in range(depth):
            level = [k for o in level for k in (self.client.reads.children(o) or ()) if self._shown(k)]
            out += level
        return [k for k in out if _cls(self._describe(k), cls)]

    def window(self):
        """The party list, if it is shown."""
        reads = self.client.reads
        if self.number is not None:
            c = reads.find_control(self.number)
            if c and _cls(self._describe(c), LIST_CLASS):
                return c if self._shown(c) else None
            self.number = None
        if time.monotonic() - self.searched < LOOK_AGAIN:
            return None
        self.searched = time.monotonic()
        for n, c in S.controls(types.SimpleNamespace(reads=reads)):
            if _cls(self._describe(c), LIST_CLASS):
                self.number = n
                return c if self._shown(c) else None
        return None

    def name_of(self, label):
        m = self.client.mem
        text = struct.unpack("<I", m.read(struct.unpack("<I", m.read(label + NAME_LABEL_AT, 4))[0] + NAME_TEXT_AT,
                                          4))[0]
        size = struct.unpack("<I", m.read(text, 4))[0]
        if not 0 < size <= MOST_NAME:
            return ""
        return m.read(text + 4, 2 * size).decode("utf-16-le", "replace")

    def rows(self):
        """The shown rows, top to bottom ([] if the list isn't shown)."""
        win = self.window()
        if not win:
            return []
        out = []
        for row in self._kids(win, ROW_CLASS):
            rect = self._rect(row)
            names = self._kids(row, NAME_CLASS, 1)
            if not names or rect[2] <= 0 or rect[3] <= 0:
                continue
            try:
                name = self.name_of(names[0])
            except Exception as e:
                log.debug("party list: a name can't be read: %s", e)
                continue
            pictures = [self._rect(k) for k in self._kids(row, DEMON_CLASS, 1)]
            demon = next((r for r in pictures if r[2] >= 24 and r[3] >= 24), None)   # not a small button
            out.append(Row(name, rect, demon))
        return sorted(out, key=lambda r: r.rect[1])

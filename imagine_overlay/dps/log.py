"""Reading the game's damage log out of the chat window (read only).

The chat window is GUI control 6. It keeps one list of lines per kind of message, 12 bytes
apart: at +0x414 the damage log, at +0x39C the system messages. Each is a list head {first, last}
of doubly linked lines, each node: u32 next, u32 prev, u32 channel (16 = the damage log), u32 a
running number, then the line as NUL-terminated Shift-JIS text. The game keeps about 140 lines
a list; reading several times a second, nothing is missed. The game writes these lines whether
or not the chat shows them (its "Show Damage Log" option only changes what the chat displays).

From the system messages it notes the dungeon the game says you entered ('You have entered
"Mound of Masakado"'), for the DPS meter's dungeon runs.
"""
import logging
import re
import struct

log = logging.getLogger("dps.log")

CHAT_CONTROL, LOG_AT, SYSTEM_AT = 6, 0x414, 0x39C
DAMAGE_CHANNEL = 16
LINE_MAX = 200
MOST_LINES = 400        # a walk never goes further back than this
ENTERED = re.compile(r'^You have entered "(?P<name>.+)"\.?\s*$')


class _Lines:
    """One of the chat window's line lists: the lines added since the last look."""

    def __init__(self, at, channel=None):
        self.at, self.channel = at, channel
        self.seen = None         # the running number of the newest line already handed out

    def new(self, reads, m):
        """The lines (of `channel`, if given) written since the last call, oldest first. The
        first call only notes where the list is: what was there before isn't handed out."""
        try:
            head = struct.unpack("<I", m.read(reads.control(CHAT_CONTROL) + self.at, 4))[0]
            first, last = struct.unpack("<II", m.read(head, 8))
        except Exception as e:
            log.debug("no chat lines at %#x: %s", self.at, e)
            return []
        lines, node = [], last
        newest = None
        for _ in range(MOST_LINES):
            if not node or node == head:
                break
            try:
                nxt, prev, channel, number = struct.unpack("<IIII", m.read(node, 16))
            except Exception:
                break
            if newest is None:
                newest = number
            if self.seen is not None and number <= self.seen:
                break
            if self.channel is None or channel == self.channel:
                try:
                    text = m.read(node + 16, LINE_MAX).split(b"\0", 1)[0].decode("cp932", "replace")
                except Exception:
                    break
                lines.append(text)
            if node == first:
                break
            node = prev
        if newest is None:
            return []
        if self.seen is None or newest < self.seen:      # first look, or the game restarted its count
            self.seen = newest
            return []
        self.seen = newest
        lines.reverse()
        return lines


class DamageLog:
    def __init__(self, client):
        self.client = client
        self.damage = _Lines(LOG_AT, DAMAGE_CHANNEL)
        self.system = _Lines(SYSTEM_AT)
        self.entered = []        # dungeons the game said you entered since the last look (names)

    def new_lines(self):
        """The damage lines written since the last call, oldest first (and any dungeon the
        game said you entered, into `entered`)."""
        reads, m = self.client.reads, self.client.mem
        for text in self.system.new(reads, m):
            hit = ENTERED.match(text)
            if hit:
                self.entered.append(hit["name"])
        return self.damage.new(reads, m)

"""Reading the game's damage log out of the chat window (read only).

The chat window is GUI control 6. At +0x414 it points to the damage log: a list head {first, last}
of doubly linked lines, each node: u32 next, u32 prev, u32 channel (16 = the damage log), u32 a
running number, then the line as NUL-terminated Shift-JIS text. The game keeps about 140 lines;
reading several times a second, nothing is missed. The game writes these lines whether or not
the chat shows them (its "Show Damage Log" option only changes what the chat displays).
"""
import logging
import struct

log = logging.getLogger("dps.log")

CHAT_CONTROL, LOG_AT = 6, 0x414
DAMAGE_CHANNEL = 16
LINE_MAX = 200
MOST_LINES = 400        # a walk never goes further back than this


class DamageLog:
    def __init__(self, client):
        self.client = client
        self.seen = None         # the running number of the newest line already handed out

    def new_lines(self):
        """The damage lines written since the last call, oldest first. The first call only notes
        where the log is: what was there before the meter started isn't counted."""
        reads, m = self.client.reads, self.client.mem
        try:
            head = struct.unpack("<I", m.read(reads.control(CHAT_CONTROL) + LOG_AT, 4))[0]
            first, last = struct.unpack("<II", m.read(head, 8))
        except Exception as e:
            log.debug("no damage log: %s", e)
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
            if channel == DAMAGE_CHANNEL:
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

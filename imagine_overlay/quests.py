"""Your quests in progress, read from the game (reading only) for the quest tracker overlay.

Ported from MegaTen Player Tools (BABEL, by Rubito; MIT: assets/megaten/LICENSE.txt),
crates/imagine/src/game/demon_reader.rs: the own character's record (vtable RECORD, flag 0x100 at
+8) points at its progress object (+24, vtable PROGRESS). In it:

  +0x598  the quests in progress: a std::map {head, size}, one node per quest: +12 its id (u16),
          +18 its step (the game's phase, 0-based), +20 five counters (kills so far, one per goal)
  +1712   the room (zone) your character is in

The progress object is found once by looking through the game's memory (about a second and a
half, in a thread of its own), then read every few seconds (a few small reads). The addresses
belong to the current game client: an update of the game can move them.
"""
import ctypes
import logging
import struct
import threading
import time

from . import zones as Z

log = logging.getLogger("quests")

RECORD, PROGRESS = 0x16CB8F4, 0x16CB964
ACTIVE_AT, ZONE_AT = 0x598, 1712
COUNTERS = 5
MOST_QUESTS = 500
SEARCH_RETRY = 20.0          # seconds before a search that found nothing is tried again
LOW = 0x02000000             # the objects live above this


class Quest:
    def __init__(self, qid, step, counters):
        self.id, self.step, self.counters = qid, step, list(counters)

    def __eq__(self, other):
        return isinstance(other, Quest) and (self.id, self.step, self.counters) == (other.id, other.step,
                                                                                   other.counters)

    def __repr__(self):
        return f"Quest({self.id}, step {self.step}, {self.counters})"


class State:
    def __init__(self, zone, quests):
        self.zone, self.quests = zone, quests


def read_tree(read, head, size, node_bytes):
    """The nodes of a std::map {head, size} (their first `node_bytes` bytes), or None if it can't
    be read whole. `read(address, n)`: bytes or None."""
    if head < 0x10000 or not 0 <= size <= MOST_QUESTS:
        return None
    if size == 0:
        return []
    hb = read(head, 8)
    if not hb or len(hb) < 8:
        return None
    nodes, seen, stack = [], set(), [struct.unpack_from("<I", hb, 4)[0]]
    while stack:
        n = stack.pop()
        if n < 0x10000 or n == head or n in seen or len(seen) > size + 1:
            continue
        seen.add(n)
        nb = read(n, node_bytes)
        if not nb or len(nb) < node_bytes:
            return None
        nodes.append(nb)
        stack += [struct.unpack_from("<I", nb, 0)[0], struct.unpack_from("<I", nb, 8)[0]]
    return nodes if len(nodes) == size else None


def read_state(read, at):
    """The room and the quests as the progress object at `at` has them now, or None when `at` is no
    longer one (logged out, another character: search again)."""
    b = read(at, ZONE_AT + 4)
    if not b or len(b) < ZONE_AT + 4 or struct.unpack_from("<I", b, 0)[0] != PROGRESS:
        return None
    zone = struct.unpack_from("<I", b, ZONE_AT)[0]
    head, size = struct.unpack_from("<Ii", b, ACTIVE_AT)
    nodes = read_tree(read, head, size, 20 + 4 * COUNTERS)
    quests = None if nodes is None else sorted(
        (Quest(struct.unpack_from("<H", nb, 12)[0], nb[18], struct.unpack_from(f"<{COUNTERS}i", nb, 20))
         for nb in nodes), key=lambda q: q.id)
    return State(zone if 0 < zone < 100_000_000 else None, quests)


class Process:
    """A read-only handle on a game client."""

    def __init__(self, pid):
        self.k32 = Z._api()
        self.h = self.k32.OpenProcess(Z.PROCESS_VM_READ | Z.PROCESS_QUERY_INFORMATION, False, pid)

    def read(self, address, n):
        if not self.h:
            return None
        buf, got = ctypes.create_string_buffer(n), ctypes.c_size_t()
        if not self.k32.ReadProcessMemory(self.h, ctypes.c_void_p(address), buf, n, ctypes.byref(got)):
            return None
        return buf.raw[:got.value]

    def regions(self):
        """(base, size) of the readable memory above LOW."""
        addr, mbi = LOW, Z._MBI()
        while self.h and addr < 0x7FFF0000 and self.k32.VirtualQueryEx(self.h, ctypes.c_void_p(addr),
                                                                        ctypes.byref(mbi), ctypes.sizeof(mbi)):
            base, size = mbi.BaseAddress or 0, mbi.RegionSize
            if mbi.State == Z.MEM_COMMIT and mbi.Protect & Z.READABLE and not mbi.Protect & Z.PAGE_GUARD:
                yield base, size
            addr = base + size

    def close(self):
        if self.h:
            self.k32.CloseHandle(self.h)
            self.h = None


def find_progress(proc):
    """The own character's progress object, or None (none, or two that disagree)."""
    pat, found = struct.pack("<I", RECORD), None
    for base, size in proc.regions():
        data = proc.read(base, size) or b""
        i = data.find(pat)
        while i != -1:
            if i % 4 == 0 and i + 28 <= len(data) and struct.unpack_from("<I", data, i + 8)[0] & 0x100:
                prog = struct.unpack_from("<I", data, i + 24)[0]
                v = proc.read(prog, 4) if prog >= 0x10000 else None
                if v and len(v) == 4 and struct.unpack("<I", v)[0] == PROGRESS:
                    if found is not None and found != prog:
                        return None
                    found = prog
            i = data.find(pat, i + 4)
    return found


class Reader:
    """A client's quests: the progress object searched for in the background, then read."""

    def __init__(self, pid, process=None):
        self.pid = pid
        self.proc = process
        self.at = None
        self.searching = False
        self.search_at = -SEARCH_RETRY

    def _search(self):
        try:
            if self.proc is None:
                self.proc = Process(self.pid)
            started = time.monotonic()
            at = find_progress(self.proc)
            log.info("pid %s: quests %s (%.1f s)", self.pid, "found" if at else "not found", time.monotonic() - started)
            self.at = at
        except Exception as e:
            log.debug("pid %s: quest search failed: %s", self.pid, e)
        finally:
            self.searching = False

    def state(self):
        """The quests now (State), or None while not found yet (a search starts in the background)."""
        if self.at is not None and self.proc is not None:
            s = read_state(self.proc.read, self.at)
            if s is not None:
                return s
            self.at = None                       # (logged out or another character: search again)
        now = time.monotonic()
        if not self.searching and now - self.search_at >= SEARCH_RETRY:
            self.searching, self.search_at = True, now
            threading.Thread(target=self._search, daemon=True, name="quest search").start()
        return None

    def close(self):
        if self.proc is not None:
            self.proc.close()

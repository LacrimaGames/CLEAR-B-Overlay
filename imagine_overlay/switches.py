"""Switch skills that are on (Radiant Hands, Lord of Armor...), read from the client's memory.

A switch skill isn't a status effect: the game keeps no buff for it. Instead the client has a
table of every skill (a few thousand), a tree keyed by the skill's number, and each entry has a
byte that is 1 while that switch is on for the logged-in character (found by switching Radiant
Hands off and on and watching which byte follows it). So no list of switches is needed: any skill
with that byte set is a switch that is on.

What the game keeps (reading only):

- The tree's holder: the address of its end marker and the number of skills (the numbers
  around it differ from client to client); a second tree of the same skills, whose entries
  differ, has its holder right after it.
- The end marker: left (smallest), parent (the root), right (largest).
- An entry, 36 bytes: left, parent, right, the skill's number, the number again, an address,
  the skill's data, an address, then +32 a byte (0 or 1) and +33 the "switched on" byte.
- A skill's data: its number, its name (a C++ string at +8), its description (a C++ string at
  +0x24), its icon number (u16 at +0x3c, in the game's skill icon table).

The tree isn't at a fixed address: it is looked for once per client by the entries of skills
every character has (find_tree), in the background and paced (about half a minute, like the status table's search). After that,
reading every switch byte takes about a millisecond. If the game changes this, nothing breaks:
no switch shows.
"""
import logging
import struct
import threading
import time

log = logging.getLogger("switches")

# Skills every character has: Basic Attack, Basic Guard, Basic Dodge. The tree holds only the
# character's own skills (3,000-odd, not the same on two characters), so a skill some classes
# never learn (Agi, Lord of Armor: used until 1.17.1) left it unfound for them.
ANCHORS = (5401, 5416, 5504)
NODE_SIZE = 36
KEY, NUMBER, DATA, FLAG, ON = 12, 16, 24, 32, 33
NAME_AT, ABOUT_AT, ICON_AT = 0x08, 0x24, 0x3C
MOST_SKILLS = 50_000
SAMPLE = 24                 # entries checked when telling the right tree from the other
SPAN_GAP = 4096             # entries closer than this are read together
RETRY = 300                 # seconds before looking again when it wasn't found
MIN_SKILLS = 100            # fewer entries: not the skill table (a character's has 3,000-odd; 2026-12-06:
                            # a 4-entry look-alike at the remembered spot was taken and lost again for 27 min)
SMALL_RETRY = 30            # seconds before looking again when only a too-small tree was seen (one being built?)
MOVED_WAIT = 5              # seconds after the table moved before it is looked for again
MOVED_LOG_EVERY = 60        # seconds between two "moved" lines in the log (the rest: debug)
ABOUT_MOST = 400            # characters of the description kept (its first paragraph)


def read_string(m, at, raw=None):
    """A 32-bit MSVC std::string at `at`: 16 bytes (the text, or its address when longer than
    15), its length, its capacity. None if it doesn't look like one."""
    raw = raw if raw is not None else m.read(at, 24)
    size, cap = struct.unpack_from("<II", raw, 16)
    if cap < 15 or size > cap or size > 20_000:
        return None
    data = raw[:size] if cap < 16 else m.read(struct.unpack_from("<I", raw, 0)[0], size)
    return data.decode("cp932", "replace")


def first_paragraph(text):
    """A description's first paragraph, its lines joined (the game breaks them for its window)."""
    para = (text or "").replace("\r", "").split("\n\n", 1)[0]
    para = " ".join(line.strip() for line in para.split("\n") if line.strip())
    return para if len(para) <= ABOUT_MOST else para[:ABOUT_MOST - 1].rstrip() + "…"


def _entry(m, at):
    return struct.unpack("<9I", m.read(at, NODE_SIZE))


def looks_like_tree(m, head, count):
    """Whether `head` is the end marker of the skill tree with the switch bytes (not the other
    tree of the same skills, nor anything else)."""
    left, root, right = struct.unpack("<3I", m.read(head, 12))
    if not root or root == head or count < MIN_SKILLS:
        return False
    if struct.unpack("<I", m.read(root + 4, 4))[0] != head:     # (the root's parent is the end marker)
        return False
    seen, stack = 0, [root]
    while stack and seen < SAMPLE:
        at = stack.pop()
        if at in (head, 0):
            continue
        w = _entry(m, at)
        raw = m.read(at, NODE_SIZE)
        if w[3] != w[4] or not 0 < w[3] < 10_000_000 or raw[FLAG] > 1 or raw[ON] > 1:
            return False
        number = struct.unpack("<I", m.read(w[6], 4))[0]     # the skill's data names the skill
        if number != w[3]:
            return False
        seen += 1
        stack += [w[0], w[2]]
    return seen >= min(SAMPLE, count)


def end_marker(m, entry):
    """The end marker of the tree `entry` is in: up the parent links to the top, where the root
    and the end marker are each other's parent; the end marker is the one whose left is the
    smallest entry and whose right the largest, which link back to it (left of the smallest,
    right of the largest)."""
    seen, at = [], entry
    while at not in seen and len(seen) < 64:
        seen.append(at)
        at = struct.unpack("<I", m.read(at + 4, 4))[0]
    for x in seen[seen.index(at):] if at in seen else []:
        left, parent, right = struct.unpack("<3I", m.read(x, 12))
        if left and right and struct.unpack("<I", m.read(left, 4))[0] == x \
                and struct.unpack("<I", m.read(right + 8, 4))[0] == x:
            return x
    return None


def count_entries(m, head):
    root = struct.unpack("<I", m.read(head + 4, 4))[0]
    stack, n, seen = [root], 0, set()
    while stack and n <= MOST_SKILLS:
        at = stack.pop()
        if at in (head, 0) or at in seen:
            continue
        seen.add(at)
        n += 1
        left, parent, right = struct.unpack("<3I", m.read(at, 12))
        stack += [left, right]
    return n


def find_tree(pid, m, small=None):
    """(head, count) of the client's skill tree, or None. Slow: run it in the background.

    The tree's holder looks different from client to client, so the tree is found by its
    entries instead: the entry of a skill every character has (Basic Attack...: ANCHORS): its
    number twice, then two addresses later its data, which starts with the number too. Up from
    there is the end marker; the other tree of the same skills is told apart by its bytes.
    A tree with fewer than MIN_SKILLS entries isn't taken; its size goes in the list `small`."""
    from .gear import CHUNK, SCAN_LOCK, _regions
    patterns = [struct.pack("<II", n, n) for n in ANCHORS]
    tried = set()
    with SCAN_LOCK:
        for region, size, base, data in _regions(pid):
            for pattern, number in zip(patterns, ANCHORS):
                i = data.find(pattern)
                while i != -1 and i < CHUNK:
                    if (base + i) % 4 == 0 and i >= KEY and i + 12 <= len(data):
                        entry = base + i - KEY
                        try:
                            data_at = struct.unpack_from("<I", data, i + DATA - KEY)[0]
                            if struct.unpack("<I", m.read(data_at, 4))[0] == number:
                                head = end_marker(m, entry)
                                if head and head not in tried:
                                    tried.add(head)
                                    count = count_entries(m, head)
                                    if count and looks_like_tree(m, head, count):
                                        return head, count
                                    if 0 < count < MIN_SKILLS and small is not None:
                                        small.append(count)
                        except Exception:
                            pass
                    i = data.find(pattern, i + 4)
    return None


class Switches:
    """One client's switch skills."""

    def __init__(self, pid, memory):
        self.pid, self.m = pid, memory
        self.head = None
        self.count = 0
        self.entries = []          # [(address, skill number)], by address
        self.spans = []            # [(start, end)] read at once
        self.skills = {}           # skill number -> (name, first paragraph, icon number)
        self.searching = False
        self.search_at = 0.0       # when to look (again)
        self.moved_logged = 0.0    # when "the skill table moved" was last logged
        self.moves = 0             # moves since then (logged with the next line)
        self.lock = threading.Lock()

    def _kept(self):
        """(head, count) where an earlier search found the tree while this game runs (finds.json:
        CLEAR-B started again), if it is still the tree there; else None."""
        from . import finds
        head = finds.get(self.pid, "switch skills")
        if not isinstance(head, int):
            return None
        try:
            count = count_entries(self.m, head)
            if count and looks_like_tree(self.m, head, count):
                return head, count
        except Exception:
            pass
        return None

    def _search(self):
        from . import finds
        started = time.monotonic()
        found = self._kept()
        small = []
        if found is None:
            try:
                found = find_tree(self.pid, self.m, small)
            except Exception as e:
                found = None
                log.debug("switch skill search failed: %s", e)
            if found:
                finds.put(self.pid, "switch skills", found[0])
        with self.lock:
            if found:
                self.head, self.count = found
                self._walk()
            else:
                self.search_at = time.monotonic() + (SMALL_RETRY if small else RETRY)
            self.searching = False
        log.info("switch skills: %s (%.0f s)", f"table found, {found[1]} skills" if found else
                 "table not found" + (f" (only a tree of {max(small)} entries)" if small else ""),
                 time.monotonic() - started)

    def _walk(self):
        """Every entry's address, once (the tree only changes when the client loads its skills)."""
        root = struct.unpack("<I", self.m.read(self.head + 4, 4))[0]
        stack, entries, seen = [root], [], set()
        while stack and len(entries) <= MOST_SKILLS:
            at = stack.pop()
            if at in (self.head, 0) or at in seen:
                continue
            seen.add(at)
            left, parent, right, key = struct.unpack("<4I", self.m.read(at, 16))
            entries.append((at, key))
            stack += [left, right]
        entries.sort()
        spans = []
        for at, _ in entries:
            if spans and at - spans[-1][1] <= SPAN_GAP:
                spans[-1][1] = at + NODE_SIZE
            else:
                spans.append([at, at + NODE_SIZE])
        self.entries, self.spans = entries, [tuple(s) for s in spans]

    def _still_there(self):
        left, root, right = struct.unpack("<3I", self.m.read(self.head, 12))
        return root and struct.unpack("<I", self.m.read(root + 4, 4))[0] == self.head

    def on(self):
        """The numbers of the switch skills that are on, or [] (also while the table is looked for)."""
        with self.lock:
            if self.head is None:
                if not self.searching and time.monotonic() >= self.search_at:
                    self.searching = True
                    threading.Thread(target=self._search, daemon=True, name="switch skill search").start()
                return []
            try:
                if not self._still_there():
                    raise ValueError("the skill table moved")
                out, i = [], 0
                for start, end in self.spans:
                    data = self.m.read(start, end - start)
                    while i < len(self.entries) and self.entries[i][0] < end:
                        at, key = self.entries[i]
                        if data[at - start + ON] == 1 and data[at - start + FLAG] <= 1:
                            out.append(key)
                        i += 1
                return out
            except Exception as e:           # the client reloaded its skills: look again
                self._moved(e)
                return []

    def _moved(self, why):
        """The table isn't where it was: forget it, and the spot remembered for it (finds.json:
        it would only be taken again), and look again shortly. Logged at most once a minute."""
        from . import finds
        self.head, self.entries, self.spans = None, [], []
        self.search_at = time.monotonic() + MOVED_WAIT
        try:
            finds.put(self.pid, "switch skills", None)
        except Exception:
            pass
        self.moves += 1
        if time.monotonic() - self.moved_logged >= MOVED_LOG_EVERY:
            more = f" ({self.moves - 1} more time(s) since the last line)" if self.moves > 1 else ""
            log.info("switch skills: %s; looking again%s", why, more)
            self.moved_logged, self.moves = time.monotonic(), 0
        else:
            log.debug("switch skills: %s; looking again", why)

    def skill(self, number):
        """(name, short description, icon number) of skill `number`, read once."""
        if number not in self.skills:
            info = (f"Skill {number}", "", 0)
            at = next((a for a, k in self.entries if k == number), None)
            if at is not None:
                try:
                    data = struct.unpack("<I", self.m.read(at + DATA, 4))[0]
                    raw = self.m.read(data, ICON_AT + 2)
                    if struct.unpack_from("<I", raw, 0)[0] == number:
                        name = read_string(self.m, data + NAME_AT, raw[NAME_AT:NAME_AT + 24])
                        about = read_string(self.m, data + ABOUT_AT, raw[ABOUT_AT:ABOUT_AT + 24])
                        icon = struct.unpack_from("<H", raw, ICON_AT)[0]
                        info = (name or info[0], first_paragraph(about), icon)
                except Exception as e:
                    log.debug("skill %s: can't read its data: %s", number, e)
            self.skills[number] = info
        return self.skills[number]

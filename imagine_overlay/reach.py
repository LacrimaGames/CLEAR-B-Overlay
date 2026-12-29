"""Which of your skills, and your demon's, reach your target from where you stand (overlays/
skill_range.py: the game's skill bar, the Rotation Bar's skill row, the Target Marker). Read only:
nothing is clicked or used.

The rule is the game client's own, the one by which your character walks closer before it uses a skill
(its code at 0x67E6B3 and 0x6778E0, read 2026-12-29):

    the skill's range * 10 + your body (100) + the demon's body (its size * 10)

in the units of the world, those of the Target Frame's distance. For a skill of your demon's, its own body
(its size * 10) counts instead of the 100. In a skill's record (its entry in the skill table, switches.py,
has the address at +20):

  +0x08  byte  its element (elements.py)
  +0x19  byte  what it does (3 shot, 4 rapid; 0 attack, 2 rush, 5 guard, 7 dodge, 11 support, ...)
  +0x50  u16   its range (Agi 50, Arm Snipe 150; 0 for what you use on yourself)
  +0x52  byte  who it is used on (6 an enemy; 0 nobody, 1 an ally, 3 your demon, 4 your party, ...)

A demon type's size is the u32 at +0x36C of its record in the devil table (affinities.py). The server
adds what a skill of yours gives (BONUSES): of 887 recorded kills with Boogie-Woogie (range 55) and
Extended Scope on, the distances end where a range of 80 does, not one of 55.

A skill fires some time after its key is pressed (0.47 to 0.7 s, 2026-12-29), and you keep running until
then. The distance that counts is the one at the shot: SkillReach.ahead looks AHEAD seconds on, the way you
run. (Of 34 recorded presses while running, that is off by 94 units in the middle, the distance at the press
by 217; looking further ahead is worse again, as nobody runs straight on.)

A skill that takes you to the target itself (DASHES) has no limit of this kind: of 9 presses of Rolling Guard
from 156 to 898 beyond it, all 9 fired (2026-12-29). It is never marked.

The skill bar's contents are one part of the client (SLOTS): 10 pages of 16 slots, 0x38 bytes each,
from +0xA0; in one: +8 a byte (1: empty), +9 what it holds (2 a skill, 4 an item, 1 a command), +0x10
its number. On the screen the bar has two rows of 12; the upper row's first 8 aren't among the 16: they are
the skills your demon has set (DemonSkills), on every page.

Those are kept with the demon's entity (found 2026-12-29, the same on two clients): the address at +SET_AT of
its object, there the one at +DATA_AT, and there a std::map (its head at +MAP_AT) with one node for each skill:
+0/+4/+8 left, parent, right, +0x10 the skill, +0x14 its record's address, +0x18 its texts' (with its icon's
number), +0x30 its place, 0 to 7.
"""
import logging
import math
import struct
import time
from collections import namedtuple

from . import cooldowns as CD, safety as S
from .tank import GameWindow

log = logging.getLogger("reach")

INFO_AT = 20                                 # in a skill's entry of the table: its record's address
ELEMENT_AT, ACTION_AT, RANGE_AT, WHO_AT = 0x08, 0x19, 0x50, 0x52
ENEMY = 6                                    # who a skill is used on: an enemy
STEP = 10                                    # units of the world in one of a skill's range
YOUR_BODY = 100
BODY_AT = 0x36C
# {skill that is switched on: (range it adds, for these kinds of action)}: "All Rapid and Shot action-based
# skills gains ... +25 Range"
BONUSES = {160740: (25, frozenset({3, 4}))}  # Extended Scope
DASHES = frozenset({160738})                 # Rolling Guard: it dashes to the target, from beyond its range too
ROUND = 10                                   # what is missing is said in steps of this, rounded up
TABLE_EVERY = 1.0                            # seconds between looks at the skill table, and which are switched on (1 ms)
SIZE_AGAIN = 30.0                            # ... before a demon's size that couldn't be read is tried again
LOOK_EVERY = 0.05                            # ... between two of the places (the bar and the row ask one after the other)
AHEAD = 0.35                                 # seconds it looks ahead while you run
RUN_OVER = (0.1, 0.35)                       # your speed is measured over at least and at most this many seconds
MOST_SPEED = 1500                            # units a second: anything faster is a warp or a leap, not running

SLOTS, SLOTS_CLASS = 78, 0x16CF0E0           # the client's part with the skill bar's contents, and its class
SLOTS_AGAIN = 2.0                            # seconds between looks for it
FIRST_AT, SLOT_SIZE, ON_A_PAGE = 0xA0, 0x38, 16
SKILL = 2
BAR_SIZE = (477, 81)                         # the bar in the game's pixels; its slots:
SLOT, LEFT, TOP, IN_A_ROW, FIRST = 37, 6, 5, 12, 8       # FIRST: the first slot that is among the 16

# the skills your demon has set: from its entity's object to what holds them
SET_AT, DATA_AT = 0x12C, 0x1C                # in the object: an address; there: another one, its data's
TYPE_AT, MAP_AT, COUNT_AT = 0x0C, 0x1C, 0x20 # in the data: the demon type; the map's head; how many are set
NODE = 0x34                                  # as much of a node as is needed
NUMBER_IN, RECORD_IN, TEXT_IN, PLACE_IN = 0x10, 0x14, 0x18, 0x30
ICON_AT = 0x3C                               # in the texts: the icon's number (u16), as in switches.py
SET_MOST = 8

Reach = namedtuple("Reach", "range who action element", defaults=(0,))
Spot = namedtuple("Spot", "dtype far ahead demon")       # the target: its type, your distance to it, the one when a
#                                                          skill pressed now fires, your demon's distance (or None)
DemonSkill = namedtuple("DemonSkill", "number icon reach")


def slot_spot(i):
    """(x, y) of slot `i` (0 to 23) in the bar, in the game's pixels."""
    return LEFT + SLOT * (i % IN_A_ROW), TOP + SLOT * (i // IN_A_ROW)


def limit(reach, size, bonus=0, body=YOUR_BODY):
    """How far from a demon of `size` the skill can be used, in units of the world; `body`: its user's."""
    return (reach.range + bonus) * STEP + body + size * STEP


def parse_record(raw, skill):
    """The Reach in a skill's record (its first WHO_AT + 1 bytes), or None if it isn't `skill`'s."""
    if not raw or len(raw) <= WHO_AT or struct.unpack_from("<I", raw)[0] != skill:
        return None
    return Reach(struct.unpack_from("<H", raw, RANGE_AT)[0], raw[WHO_AT], raw[ACTION_AT], raw[ELEMENT_AT])


def rounded(missing):
    """What is missing, as it is said: in steps of ROUND, never 0."""
    return max(ROUND, math.ceil(missing / ROUND) * ROUND)


class SkillBar(GameWindow):
    """The game's skill bar: which skill is in which slot."""

    window_class = S.HOTBAR_CLASS

    def __init__(self, client):
        super().__init__(client)
        self.numbers = [61]                  # (where it usually is: no search needed then)
        self.page_text = (None, None)        # (the bar, its page number's control)
        self.part, self.part_at = None, -math.inf

    def is_it(self, obj):
        return True

    @property
    def m(self):                             # (as safety.hotbar_page wants its game)
        return self.client.mem

    def page(self, bar):
        """The page it shows (1 to 10), or None."""
        if self.page_text[0] != bar:
            found = [k for k in self.client.reads.children(bar) or () if self.m.u32(k) == S.HOTBAR_NUMBER_CLASS]
            self.page_text = (bar, found[0] if len(found) == 1 else None)
        at = self.page_text[1]
        try:
            page = S.hotbar_page(self, at) if at and self.m.u32(at) == S.HOTBAR_NUMBER_CLASS else None
        except Exception:
            page = None
        if page is None:
            self.page_text = (None, None)    # (looked for anew next time)
        return page

    def _slots(self, now):
        """Where the client keeps the bar's contents, or None."""
        try:
            if self.part and self.m.u32(self.part) == SLOTS_CLASS:
                return self.part
        except Exception:
            pass
        self.part = None
        if now - self.part_at >= SLOTS_AGAIN:
            self.part_at = now
            at = self.client.reads.subsystem(SLOTS)
            self.part = at if at and self.m.u32(at) == SLOTS_CLASS else None
        return self.part

    def skills(self, bar, now):
        """{slot (8 to 23): the skill in it} on the page `bar` shows."""
        page, part = self.page(bar), self._slots(now)
        if page is None or part is None:
            return {}
        raw = self.m.read(part + FIRST_AT + (page - 1) * ON_A_PAGE * SLOT_SIZE, ON_A_PAGE * SLOT_SIZE)
        out = {}
        for i in range(ON_A_PAGE):
            empty, kind = raw[i * SLOT_SIZE + 8], raw[i * SLOT_SIZE + 9]
            number = struct.unpack_from("<I", raw, i * SLOT_SIZE + 0x10)[0]
            if kind == SKILL and not empty and number:
                out[FIRST + i] = number
        return out


class DemonSkills:
    """The skills your summoned demon has set, as the first eight slots of the game's skill bar show them."""

    def __init__(self, client):
        self.client = client
        self.known = {}                      # {(skill, its record's address): (Reach, its icon)}

    def look(self, at, dtype):
        """{place (0 to 7): DemonSkill} of the demon of type `dtype` whose entity's object is at `at`."""
        m = self.client.mem
        data = m.u32(m.u32(at + SET_AT) + DATA_AT)
        if not data or m.u32(data + TYPE_AT) != dtype:           # (another demon's, or something else by now)
            return {}
        count, head = m.u32(data + COUNT_AT), m.u32(data + MAP_AT)
        if not 0 < count <= SET_MOST:
            return {}
        out, todo, seen = {}, [m.u32(head + 4)], {head, 0}
        while todo and len(seen) <= 2 * SET_MOST + 2:
            node = todo.pop()
            if node in seen:
                continue
            seen.add(node)
            raw = m.read(node, NODE)
            left, right = struct.unpack_from("<I4xI", raw)
            number, record, text, place = (struct.unpack_from("<I", raw, i)[0]
                                           for i in (NUMBER_IN, RECORD_IN, TEXT_IN, PLACE_IN))
            todo += [left, right]
            skill = self._skill(number, record, text)
            if skill is not None and place < SET_MOST:
                out[place] = skill
        return out

    def _skill(self, number, record, text):
        key = (number, record)
        if key not in self.known:
            m = self.client.mem
            reach = parse_record(m.read(record, WHO_AT + 1), number) if record else None
            if reach is None:
                return None
            if len(self.known) > 200:                            # (many demons later)
                self.known.clear()
            self.known[key] = DemonSkill(number, struct.unpack("<H", m.read(text + ICON_AT, 2))[0] if text else 0, reach)
        return self.known[key]


class SkillReach:
    """One client's skills and its demon's, and how much closer you (or it) have to be for each."""

    def __init__(self, overlay):
        self.overlay, self.app, self.client = overlay, overlay.app, overlay.client
        self.known = {}                      # {(skill, its entry's address): Reach}
        self.sizes, self.size_failed = {}, -math.inf     # {demon type: its size}, and when one couldn't be read
        self.entries, self.bonuses, self.table_at = {}, [], -math.inf    # {skill: its entry's address}, BONUSES on
        self.looked, self.found = -math.inf, None        # (when, the target's Spot)
        self.trail = []                      # [(when, x, y)] where you were, the last moments
        self.demon_skills = DemonSkills(self.client)
        self.partner, self.partner_at = None, -math.inf  # (your demon's entity, its type), and when it was looked for
        self.set, self.set_at = {}, -math.inf            # {place: DemonSkill}, and when they were read
        self.failed = set()                              # what couldn't be read of the demon (logged once)

    def look_at_table(self, now):
        """Which skills the client has and which of them are switched on, every TABLE_EVERY seconds."""
        if now - self.table_at < TABLE_EVERY:
            return
        self.table_at = now
        switches = getattr(self.client, "switches", None)
        self.entries = CD.addresses(switches) if switches is not None else {}
        self.bonuses = [BONUSES[n] for n in switches.on() if n in BONUSES] if self.entries else []

    def reach(self, skill):
        """The skill's Reach, or None if the client has no such skill."""
        at = self.entries.get(skill)
        if not at:
            return None
        if (skill, at) not in self.known:
            m = self.client.mem
            record = struct.unpack("<I", m.read(at + INFO_AT, 4))[0]
            reach = parse_record(m.read(record, WHO_AT + 1), skill) if record else None
            if reach is None:                                    # (not its record)
                return None
            self.known[skill, at] = reach
        return self.known[skill, at]

    def bonus(self, action):
        """The range your skills that are switched on add to one with this kind of action."""
        return sum(more for more, actions in self.bonuses if action in actions)

    def size(self, dtype, now):
        """How large demons of type `dtype` are, or None."""
        if dtype not in self.sizes:
            if now - self.size_failed < SIZE_AGAIN:
                return None
            try:
                at = self.app.affinities.address(self.client, dtype)
                self.sizes[dtype] = None if at is None else struct.unpack("<I", self.client.mem.read(at + BODY_AT, 4))[0]
            except Exception:
                self.size_failed = now
                raise
        return self.sizes[dtype]

    def target(self, now):
        """The Spot of the enemy you have targeted, or None."""
        if 0 <= now - self.looked < LOOK_EVERY:
            return self.found
        self.looked, self.found = now, None
        marker, me = self.overlay.marker, self.overlay.me
        unit = marker.target(now)
        if unit is not None and me is not None:
            mine, its = marker.eye.place(me, now), marker.eye.place(unit.eid, now)
            if mine is not None and its is not None:
                far = math.hypot(mine[0] - its[0], mine[1] - its[1])
                vx, vy = self.running(mine, now)
                ahead = math.hypot(mine[0] + vx * AHEAD - its[0], mine[1] + vy * AHEAD - its[1])
                partner = self.demon(now)
                beside = marker.eye.place(partner[0], now) if partner is not None else None
                self.found = Spot(unit.demon_type, far, ahead,
                                  None if beside is None else math.hypot(beside[0] - its[0], beside[1] - its[1]))
        return self.found

    def running(self, mine, now):
        """(x, y) how fast you run, in units a second, with you at `mine` now; (0, 0): not, or not known yet."""
        least, most = RUN_OVER
        self.trail = [t for t in self.trail if 0 < now - t[0] <= most]
        (when, x, y) = self.trail[0] if self.trail else (now, 0.0, 0.0)
        self.trail.append((now, mine[0], mine[1]))
        if now - when < least:
            return 0.0, 0.0
        vx, vy = (mine[0] - x) / (now - when), (mine[1] - y) / (now - when)
        return (vx, vy) if math.hypot(vx, vy) <= MOST_SPEED else (0.0, 0.0)

    def demon(self, now):
        """(the entity, the demon type) of your summoned demon, or None; looked for every TABLE_EVERY seconds."""
        if now - self.partner_at >= TABLE_EVERY:
            self.partner_at, self.partner = now, None
            found = self._of_demon(lambda: (self.client.reads.partner() or {}).get("partner"))
            if found and found.get("entityID") is not None and found.get("type"):
                self.partner = found["entityID"], found["type"]
        return self.partner

    def _of_demon(self, look):
        """look(), or None if it can't be read: your own skills are marked all the same."""
        try:
            return look()
        except Exception as e:                   # (it was just summoned or sent back, a loading screen)
            key = f"{type(e).__name__}: {e}"
            if key not in self.failed and len(self.failed) < 20:
                self.failed.add(key)
                log.debug("%s: the demon's skills can't be read: %s", self.client.label(), key)
            return None

    def skills_of_demon(self, now):
        """{place on the skill bar (0 to 7): DemonSkill} your demon has set; read every TABLE_EVERY seconds."""
        if now - self.set_at >= TABLE_EVERY:
            self.set_at, self.set = now, {}
            partner = self.demon(now)
            at = self.overlay.marker.eye.object(partner[0], now) if partner is not None else None
            if at:
                self.set = self._of_demon(lambda: self.demon_skills.look(at, partner[1])) or {}
        return self.set

    def too_far(self, skills, now=None, running=False):
        """{skill: how much closer you have to be} for those of `skills` that don't reach your target; with
        `running`, for where you are when a skill pressed now fires. Nothing without an enemy as your
        target; skills used on yourself or on others, and those that dash to the target, aren't in it."""
        now = time.monotonic() if now is None else now
        target = self.target(now) if skills else None
        size = self.size(target.dtype, now) if target is not None else None
        if size is None:
            return {}
        self.look_at_table(now)
        out = {}
        for n in skills:
            reach = self.reach(n)
            if reach is None or reach.who != ENEMY or not reach.range or n in DASHES:
                continue
            missing = (target.ahead if running else target.far) - limit(reach, size, self.bonus(reach.action))
            if missing > 0:
                out[n] = rounded(missing)
        return out

    def demon_too_far(self, now):
        """{place on the skill bar: how much closer your demon has to be} for its skills that don't reach."""
        target = self.target(now)
        if target is None or target.demon is None or self.partner is None:
            return {}
        size, own = self.size(target.dtype, now), self.size(self.partner[1], now)
        if size is None or own is None:
            return {}
        out = {}
        for place, skill in self.skills_of_demon(now).items():
            if skill.reach.who != ENEMY or not skill.reach.range:
                continue
            missing = target.demon - limit(skill.reach, size, 0, own * STEP)
            if missing > 0:
                out[place] = rounded(missing)
        return out

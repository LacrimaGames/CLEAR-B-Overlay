"""Skill Range (reach.py, overlays/skill_range.py): which skills are too far from the target, on the game's skill
bar and on the Rotation Bar's skill row."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import copy
import ctypes
import math
import struct
import threading
import tkinter as tk
import types
import unittest
from unittest import mock

from imagine_overlay import affinities as AF, app as A, i18n as L, plugins as PG, previews as PV, reach as R
from imagine_overlay import safety as S, theme as T, whatsnew as WN
from imagine_overlay.buffs import overlay as OV
from imagine_overlay.buffs.bar import RotationBar
from imagine_overlay.overlays import skill_range as SR
from imagine_overlay.winutil import toplevel_hwnd
from imagine_overlay.world import Unit

BOOGIE, AGI, ARM_SNIPE, GUARD, HEAL, RUSH, SCOPE = 5517, 110, 5450, 5416, 200, 300, 160740
# {skill: (its range, who it is used on, what it does)}, as the game has them
SKILLS = {BOOGIE: (55, 6, 4), AGI: (50, 6, 3), ARM_SNIPE: (150, 6, 3), GUARD: (0, 0, 5), HEAL: (60, 1, 0x0B),
          RUSH: (20, 6, 2), SCOPE: (0, 0, 0x0B)}
ONI, GIANT, WOLF = 7, 8, 9                       # demon types: a size of 12, one of 25; your demon's: 20
BITE, ROAR, MEND, SPREAD = 98, 5206, 5306, 656   # the skills your demon has set
DEMON = {2: (BITE, 10090, 50, 6, 1), 3: (ROAR, 15206, 30, 6, 3), 0: (MEND, 15306, 50, 0, 0x0B), 7: (SPREAD, 16501, 0, 6, 0)}
AREA = (100, 50, 954, 1000)                      # the game window, as large as the game draws it (954 wide)


class Memory:
    """Pieces of memory, by their address."""

    def __init__(self):
        self.pieces, self.reads = {}, 0

    def read(self, at, size):
        self.reads += 1
        for start, data in self.pieces.items():
            if start <= at and at + size <= start + len(data):
                return bytes(data[at - start:at - start + size])
        raise OSError(f"{at:#x}")

    def u32(self, at):
        return struct.unpack("<I", self.read(at, 4))[0]


def record(skill, range_, who, action):
    raw = bytearray(0x60)
    struct.pack_into("<I", raw, 0, skill)
    raw[R.ACTION_AT], raw[R.WHO_AT] = action, who
    struct.pack_into("<H", raw, R.RANGE_AT, range_)
    return raw


def slots(contents):
    """The part of the client with the skill bar's contents: {(page, place among its 16): (kind, number, empty)}."""
    raw = bytearray(R.FIRST_AT + 10 * R.ON_A_PAGE * R.SLOT_SIZE)
    struct.pack_into("<I", raw, 0, R.SLOTS_CLASS)
    for (page, i), (kind, number, empty) in contents.items():
        at = R.FIRST_AT + ((page - 1) * R.ON_A_PAGE + i) * R.SLOT_SIZE
        raw[at + 8], raw[at + 9] = empty, kind
        struct.pack_into("<I", raw, at + 0x10, number)
    return raw


def page_number(text):
    raw = bytearray(0x180)
    struct.pack_into("<I", raw, 0, S.HOTBAR_NUMBER_CLASS)
    raw[S.HOTBAR_TEXT_AT:S.HOTBAR_TEXT_AT + 2 * len(text)] = text.encode("utf-16-le")
    struct.pack_into("<I", raw, S.HOTBAR_LENGTH_AT, len(text))
    return raw


def devil(size, slots=None):
    """A demon type's record: its size, and {slot: (resistance, special affinity)}."""
    raw = bytearray(0x480)
    struct.pack_into("<I", raw, R.BODY_AT, size)
    for slot, (resist, special) in (slots or {}).items():
        struct.pack_into("<h", raw, AF.RESIST_AT + 2 * slot, resist)
        struct.pack_into("<h", raw, AF.SPECIAL_AT + 2 * slot, special)
    return raw


def set_skills(m, dtype=9, skills=None):
    """Your demon's object and its set skills in memory `m`, as the game keeps them: {place: (skill, icon,
    range, who, action)}. (A std::map by skill number, whose nodes hang from its head.)"""
    skills = DEMON if skills is None else skills
    m.pieces[OBJECT] = bytes(R.SET_AT) + struct.pack("<I", 0x301000)
    m.pieces[0x301000] = bytes(R.DATA_AT) + struct.pack("<I", 0x302000)
    data = m.pieces[0x302000] = bytearray(0x40)
    struct.pack_into("<I", data, R.TYPE_AT, dtype)
    struct.pack_into("<II", data, R.MAP_AT, 0x303000, len(skills))
    order = sorted(skills.items(), key=lambda s: s[1][0])
    at = [0x304000 + 0x100 * i for i in range(len(order))]
    head = 0x303000

    def tree(lo, hi):
        if lo >= hi:
            return head
        mid = (lo + hi) // 2
        place, (number, icon, range_, who, action) = order[mid]
        node = bytearray(0x50)
        struct.pack_into("<3I", node, 0, tree(lo, mid), head, tree(mid + 1, hi))
        struct.pack_into("<4I", node, 0x0C, number, number, at[mid] + 0x10000, at[mid] + 0x20000)
        struct.pack_into("<I", node, R.PLACE_IN, place)
        m.pieces[at[mid]] = node
        m.pieces[at[mid] + 0x10000] = record(number, range_, who, action)
        m.pieces[at[mid] + 0x20000] = bytes(R.ICON_AT) + struct.pack("<H", icon)
        return at[mid]
    m.pieces[head] = struct.pack("<3I", head, tree(0, len(order)), head)


BAR, NUMBER, OTHER, PART, OBJECT = 0x100000, 0x110000, 0x120000, 0x200000, 0x300000


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        T.setup(self.root)
        self.addCleanup(self.root.destroy)
        self.addCleanup(L.use, "en")
        self.s = copy.deepcopy(A.CHARACTER_DEFAULTS)
        m = self.memory = Memory()
        entries = []
        for i, (n, what) in enumerate(SKILLS.items()):
            entry, at = 0x10000 + 0x100 * i, 0x20000 + 0x100 * i
            m.pieces[entry] = struct.pack("<9I", 0, 0, 0, n, n, at, 0, 0, 0)
            m.pieces[at] = record(n, *what)
            entries.append((entry, n))
        for i, size in enumerate((12, 25, 20)):
            m.pieces[0x50000 + 0x1000 * i] = devil(size)
        m.pieces[NUMBER], m.pieces[OTHER] = page_number("01"), struct.pack("<I", 0x1234)
        m.pieces[PART] = slots({(1, 0): (2, BOOGIE, 0), (1, 1): (4, 101, 0), (1, 2): (2, AGI, 1), (1, 3): (2, ARM_SNIPE, 0),
                                (1, 4): (2, GUARD, 0), (1, 15): (2, RUSH, 0), (2, 0): (2, AGI, 0)})
        self.on, self.asked = [], []
        switches = types.SimpleNamespace(entries=entries, lock=threading.Lock(), on=self.look_at_toggles,
                                         skill=lambda n: (f"Skill name {n}", "About it.", 7))
        self.parts = {R.SLOTS: PART}
        self.partner = None                                      # (your demon isn't summoned)
        reads = types.SimpleNamespace(subsystem=self.subsystem, children=lambda c: [OTHER, NUMBER], _clock_now=lambda: 10.0,
                                      partner=lambda: self.partner, m=m)
        client = types.SimpleNamespace(hwnd=1, name="Hero", pid=1, label=lambda: "Hero", mem=m, reads=reads, switches=switches,
                                       gui=types.SimpleNamespace(size=lambda: (954, 1000)), devil_index={ONI: 0x50000, GIANT: 0x51000, WOLF: 0x52000})
        self.app = types.SimpleNamespace(root=self.root, settings={}, affinities=AF.Table(), skill_icon=lambda *a: self.blank,
                                         save_settings=lambda: None)
        self.blank = tk.PhotoImage(master=self.root, width=1, height=1)
        self.unit = Unit(5, "Oni", hp=620, max_hp=1000, demon_type=ONI)
        self.places = {1: (0.0, 0.0, 0.0), 5: (0.0, 800.0, 50.0)}
        eye = types.SimpleNamespace(place=lambda eid, now: self.places.get(eid),
                                    object=lambda eid, now: OBJECT if eid == 6 and eid in self.places else None)
        self.overlay = types.SimpleNamespace(
            app=self.app, client=client, settings=lambda: self.s, unlocked=False, watch_focus=lambda w: None,
            panel_is=lambda kind: False, close_panel=lambda kind: None, me=1,
            marker=types.SimpleNamespace(eye=eye, target=lambda now: self.unit))
        self.now = 100.0

    def summon(self, at=(0.0, 0.0, 0.0), **kw):
        """Your demon (entity 6, a WOLF) stands at `at`, with the skills of set_skills()."""
        self.partner, self.places[6] = {"partner": {"entityID": 6, "type": WOLF}}, at
        set_skills(self.memory, **kw)

    def look_at_toggles(self):
        self.asked.append("toggles")
        return list(self.on)

    def subsystem(self, number):
        self.asked.append(number)
        return self.parts.get(number, 0)


class TheRule(Base):
    def far(self, *skills, at=None, after=5.0):
        self.now += after
        if at is not None:
            self.places[5] = (at * 0.6, at * 0.8, 400.0)         # (how much higher it stands doesn't count)
        self.reach = self.__dict__.get("reach") or R.SkillReach(self.overlay)
        return self.reach.too_far(skills or list(SKILLS), self.now)

    def test_ten_steps_and_both_bodies(self):
        self.assertEqual(R.limit(R.Reach(55, 6, 4), 12), 770)
        self.assertEqual(R.limit(R.Reach(55, 6, 4), 25, 25), 1150)
        self.assertEqual(self.far(BOOGIE, at=769), {})
        self.assertEqual(self.far(BOOGIE, at=771), {BOOGIE: 10})
        self.assertEqual(self.far(BOOGIE, at=1000), {BOOGIE: 230})
        self.unit.demon_type = GIANT                             # (a larger body: reached from farther away)
        self.assertEqual(self.far(BOOGIE, at=1000), {BOOGIE: 100})

    def test_each_skill_by_its_own_range(self):
        self.assertEqual(self.far(at=800), {BOOGIE: 30, AGI: 80, RUSH: 380})
        self.assertEqual(self.far(at=2000), {BOOGIE: 1230, AGI: 1280, ARM_SNIPE: 280, RUSH: 1580})
        self.assertEqual(self.far(at=100), {})

    def test_extended_scope_adds_to_shots_and_rapid_skills(self):
        self.on = [SCOPE]
        self.assertEqual(self.far(at=1100), {BOOGIE: 80, AGI: 130, RUSH: 680})
        self.on = [GUARD]
        self.assertEqual(self.far(at=1100), {BOOGIE: 330, AGI: 380, RUSH: 680})

    def test_rolling_guard_dashes_to_the_target_and_has_no_mark(self):
        m, rolling = self.memory, 160738
        m.pieces[0x30000], m.pieces[0x31000] = struct.pack("<9I", 0, 0, 0, rolling, rolling, 0x31000, 0, 0, 0), \
            record(rolling, 20, 6, 2)
        self.overlay.client.switches.entries.append((0x30000, rolling))
        self.assertEqual(self.far(RUSH, rolling, at=1200), {RUSH: 780})      # (another rush skill keeps its mark)
        self.assertEqual(self.reach.reach(rolling), R.Reach(20, 6, 2))       # (it is read, for Skill Colours)

    def test_only_with_an_enemy_as_the_target(self):
        self.unit = None
        self.assertEqual(self.far(at=5000), {})
        self.unit = Unit(5, "Oni", hp=1, max_hp=1, demon_type=99)            # (a type the game's table lacks)
        self.assertEqual(self.far(at=5000), {})
        self.unit.demon_type = ONI
        self.assertTrue(self.far(at=5000))
        self.overlay.me = None
        self.assertEqual(self.far(at=5000), {})
        self.overlay.me = 1
        del self.places[5]                                       # (out of the client's reach)
        self.assertEqual(self.far(), {})

    def test_what_isnt_known_isnt_marked(self):
        self.assertEqual(self.far(99999, at=5000), {})
        self.memory.pieces[0x20000] = record(1, 55, 6, 4)        # (another skill's record: the table moved)
        self.assertEqual(self.far(BOOGIE, at=5000), {})

    def test_it_reads_little(self):
        self.far(at=800)
        self.asked.clear()
        reads = self.memory.reads
        for _ in range(9):                                       # (within a second)
            self.assertEqual(self.far(at=800, after=0.1), {BOOGIE: 30, AGI: 80, RUSH: 380})
        self.assertEqual((self.asked, self.memory.reads), ([], reads))
        self.far(after=1.1)
        self.assertIn("toggles", self.asked)

    def test_one_look_at_the_places_serves_the_bar_and_the_row(self):
        looks = []
        eye = self.overlay.marker.eye
        eye.place = lambda eid, now: looks.append(eid) or self.places.get(eid)
        self.far(BOOGIE)
        self.far(AGI, after=0.01)
        self.assertEqual(looks, [1, 5])
        self.far(AGI, after=0.1)
        self.assertEqual(looks, [1, 5, 1, 5])

    def test_a_size_that_cant_be_read_is_not_tried_with_every_look(self):
        del self.memory.pieces[0x50000]
        with self.assertRaises(OSError):
            self.far(at=5000)
        self.assertEqual(self.far(), {})
        with self.assertRaises(OSError):
            self.far(after=R.SIZE_AGAIN)

    def test_looking_ahead_while_you_run(self):
        reach = R.SkillReach(self.overlay)

        def run(speed, seconds=1.0, every=0.1, start=1200.0):
            """You run towards the demon (or away) for a while; what is marked now, and without looking ahead."""
            self.now += 60
            for i in range(round(seconds / every) + 1):
                self.now += every
                self.places[1] = (0.0, 0.0, 0.0)
                self.places[5] = (0.0, 5000.0, 0.0)
                self.places[1] = (0.0, 5000.0 - start + speed * i * every, 0.0)
                spot = reach.target(self.now)
            return spot, reach.too_far([BOOGIE], self.now, running=True), reach.too_far([BOOGIE], self.now)
        spot, ahead, plain = run(0)
        self.assertEqual((round(spot.far), round(spot.ahead)), (1200, 1200))             # (standing: as before)
        self.assertEqual((ahead, plain), ({BOOGIE: 430}, {BOOGIE: 430}))
        spot, ahead, plain = run(400)                            # (800 away now, 660 when it fires)
        self.assertEqual((round(spot.far), round(spot.ahead)), (800, 660))
        self.assertEqual((ahead, plain), ({}, {BOOGIE: 30}))
        spot, ahead, plain = run(-100, start=600.0)              # (away from it: 700 now, 735; still in reach)
        self.assertEqual((round(spot.far), round(spot.ahead), ahead, plain), (700, 735, {}, {}))
        spot, ahead, plain = run(-300, start=450.0)
        self.assertEqual((ahead, plain), ({BOOGIE: 90}, {}))
        spot, ahead, plain = run(4000, seconds=0.2)              # (a warp isn't running)
        self.assertEqual(spot.far, spot.ahead)

    def test_your_speed_needs_a_moment_and_ends_soon(self):
        reach = R.SkillReach(self.overlay)
        self.assertEqual(reach.running((0, 0), 1.0), (0.0, 0.0))
        self.assertEqual(reach.running((0, 40), 1.05), (0.0, 0.0))                      # (too short to tell)
        self.assertEqual([round(v) for v in reach.running((0, 80), 1.1)], [0, 800])
        for i in range(1, 5):                                    # (standing again)
            speed = reach.running((0, 80), 1.1 + i * 0.1)
        self.assertEqual(speed, (0.0, 0.0))
        self.assertEqual(reach.running((0, 9000), 9.0), (0.0, 0.0))                     # (not looked at for a while)
        self.assertLessEqual(len(reach.trail), 2)

    def test_your_demons_skills_from_where_it_stands(self):
        self.summon(at=(0.0, 0.0, 0.0))
        reach = R.SkillReach(self.overlay)
        self.places[1], self.places[5] = (0.0, 790.0, 0.0), (0.0, 800.0, 0.0)            # (you stand beside the target)
        # 50 * 10 + its body (200) + the target's (120)
        self.assertEqual(reach.demon_too_far(200.0), {3: 180})
        self.places[5] = (0.0, 830.0, 0.0)
        self.assertEqual(reach.demon_too_far(201.0), {2: 10, 3: 210})
        self.assertEqual(reach.too_far([BOOGIE], 201.0), {})
        self.places[6] = (0.0, 800.0, 0.0)
        self.assertEqual(reach.demon_too_far(202.0), {})

    def test_the_skills_your_demon_has_set(self):
        self.summon()
        reach = R.SkillReach(self.overlay)
        found = reach.skills_of_demon(200.0)
        self.assertEqual({k: (s.number, s.icon) for k, s in found.items()},
                         {k: v[:2] for k, v in DEMON.items()})
        self.assertEqual(found[2].reach[:3], (50, 6, 1))
        reads = self.memory.reads
        self.assertIs(reach.skills_of_demon(200.5), found)       # (looked at once a second)
        self.assertEqual(self.memory.reads, reads)
        set_skills(self.memory, skills={0: (ROAR, 15206, 30, 6, 3)})
        self.assertEqual(list(reach.skills_of_demon(201.1)), [0])

    def test_no_demon_or_another_ones_memory(self):
        reach = R.SkillReach(self.overlay)
        self.assertEqual((reach.skills_of_demon(200.0), reach.demon_too_far(200.0)), ({}, {}))
        self.summon(dtype=GIANT)                                 # (the type there isn't your demon's)
        self.assertEqual(reach.skills_of_demon(202.0), {})
        self.summon()
        struct.pack_into("<I", self.memory.pieces[0x302000], R.COUNT_AT, 4000)
        self.assertEqual(reach.skills_of_demon(204.0), {})
        self.summon()
        self.memory.pieces[0x304000 + 0x10000][0] ^= 1           # (BITE's record isn't one of its own)
        self.assertEqual(sorted(reach.skills_of_demon(206.0)), [0, 3, 7])

    def test_a_demon_that_cant_be_read_leaves_your_own_marks(self):
        self.summon()
        del self.memory.pieces[0x303000]
        reach = R.SkillReach(self.overlay)
        self.places[5] = (0.0, 800.0, 0.0)
        with self.assertLogs("reach", "DEBUG") as logged:
            self.assertEqual((reach.demon_too_far(200.0), reach.too_far([BOOGIE], 200.0)), ({}, {BOOGIE: 30}))
            self.overlay.client.reads.partner = mock.Mock(side_effect=OSError("gone"))
            self.assertEqual((reach.demon_too_far(202.0), reach.too_far([BOOGIE], 202.0)), ({}, {BOOGIE: 30}))
            self.assertEqual((reach.demon_too_far(204.0), reach.too_far([BOOGIE], 204.0)), ({}, {BOOGIE: 30}))
        self.assertEqual(len(logged.output), 2)                  # (each once)

    def test_a_tree_that_goes_round_ends(self):
        self.summon()
        for node in range(0x304000, 0x304400, 0x100):
            struct.pack_into("<I", self.memory.pieces[node], 0, 0x304000)
        self.assertLessEqual(len(R.SkillReach(self.overlay).skills_of_demon(200.0)), 8)

    def test_said_in_tens_and_never_zero(self):
        self.assertEqual([R.rounded(v) for v in (0.2, 10, 10.1, 95, 230)], [10, 10, 20, 100, 230])


class TheSkillBar(Base):
    def setUp(self):
        super().setUp()
        self.bar = R.SkillBar(self.overlay.client)

    def test_the_skills_of_the_page_shown(self):
        self.assertEqual(self.bar.skills(BAR, 1.0), {8: BOOGIE, 11: ARM_SNIPE, 12: GUARD, 23: RUSH})     # (no items)
        self.memory.pieces[NUMBER] = page_number("02")
        self.assertEqual(self.bar.skills(BAR, 2.0), {8: AGI})
        self.memory.pieces[NUMBER] = page_number("10")
        self.assertEqual(self.bar.skills(BAR, 3.0), {})

    def test_a_page_that_cant_be_read(self):
        for text in ("xx", "11", "0", ""):
            self.memory.pieces[NUMBER] = page_number(text)
            self.assertEqual(self.bar.skills(BAR, 1.0), {}, text)
        del self.memory.pieces[NUMBER]
        self.assertRaises(OSError, self.bar.page, BAR)           # (the overlay shows nothing then)
        self.memory.pieces[NUMBER] = page_number("01")
        self.assertEqual(self.bar.page(BAR), 1)

    def test_another_part_is_never_taken_for_it(self):
        self.memory.pieces[PART][0] ^= 1
        self.assertEqual(self.bar.skills(BAR, 10.0), {})
        self.memory.pieces[PART][0] ^= 1
        self.assertEqual(self.bar.skills(BAR, 10.5), {})         # (looked for again after a while only)
        self.assertTrue(self.bar.skills(BAR, 10.0 + R.SLOTS_AGAIN))
        self.asked.clear()
        self.assertTrue(self.bar.skills(BAR, 99.0))
        self.assertEqual(self.asked, [])                         # (kept)
        self.parts[R.SLOTS] = PART + 0x100000                    # (a new login: elsewhere)
        self.memory.pieces[PART + 0x100000] = self.memory.pieces.pop(PART)
        self.assertTrue(self.bar.skills(BAR, 100.0))

    def test_where_the_slots_are(self):
        self.assertEqual([R.slot_spot(i) for i in (0, 8, 11, 12, 23)], [(6, 5), (302, 5), (413, 5), (6, 42), (413, 42)])
        for i in range(24):
            x, y = R.slot_spot(i)
            self.assertLessEqual((x + R.SLOT <= R.BAR_SIZE[0], y + R.SLOT <= R.BAR_SIZE[1]), (True, True))


class OnTheBar(Base):
    def setUp(self):
        super().setUp()
        real = SR.client_origin_and_size
        self.area = AREA
        SR.client_origin_and_size = lambda hwnd: self.area
        self.addCleanup(setattr, SR, "client_origin_and_size", real)
        self.marks = SR.SkillRange(self.overlay)
        self.addCleanup(self.marks.close)
        self.at, self.looked = (200, 900, 477, 81), []
        self.marks.bar.window = lambda: self.looked.append(1) or (BAR if self.at else None)
        self.marks.bar.rect = lambda bar: self.at

    def show(self):
        self.marks.reach.looked = -math.inf
        self.marks.show()
        self.root.update()
        return self.marks.visible

    def texts(self, c=None):
        c = c or self.marks.canvas
        return [c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text" and c.itemcget(i, "state") != "hidden"
                and c.itemcget(i, "fill") == SR.COLORS["text"]]

    def rect(self):
        class Rect(ctypes.Structure):
            _fields_ = [(k, ctypes.c_long) for k in "xyrb"]
        r = Rect()
        ctypes.windll.user32.GetWindowRect(ctypes.c_void_p(toplevel_hwnd(self.marks.top)), ctypes.byref(r))
        return r.x, r.y, r.r - r.x, r.b - r.y

    def test_the_marks_lie_on_their_slots(self):
        self.assertTrue(self.show())
        self.assertEqual(self.marks.far, {8: 30, 23: 380})
        self.assertEqual(self.rect(), (300, 950, 477, 81))
        c = self.marks.canvas
        spots = {tuple(round(v) for v in c.coords(i)[:2]) for i in c.find_all()
                 if c.type(i) == "rectangle" and c.itemcget(i, "state") != "hidden"}
        self.assertEqual(spots, {R.slot_spot(8), R.slot_spot(23)})
        self.assertEqual([t for t in self.texts() if t.isdigit()], ["30", "380"])

    def test_a_larger_game_window(self):
        self.area = (100, 50, 1908, 2000)                        # (drawn twice as large)
        self.show()
        self.assertEqual(self.rect(), (500, 1850, 954, 162))

    def test_your_demons_marks_lie_on_the_first_slots(self):
        self.summon()
        self.assertTrue(self.show())
        self.assertEqual(self.marks.far, {3: 180, 8: 30, 23: 380})
        c = self.marks.canvas
        spots = {tuple(round(v) for v in c.coords(i)[:2]) for i in c.find_all()
                 if c.type(i) == "rectangle" and c.itemcget(i, "state") != "hidden"}
        self.assertEqual(spots, {R.slot_spot(i) for i in (3, 8, 23)})
        self.s["range_demon"] = False                            # (each on its own)
        self.show()
        self.assertEqual(self.marks.far, {8: 30, 23: 380})
        self.s["range_demon"], self.s["range_hotbar"] = True, False
        self.show()
        self.assertEqual(self.marks.far, {3: 180})

    def test_the_running_speed_setting(self):
        self.show()
        with mock.patch.object(self.marks.reach, "too_far", return_value={}) as far:
            self.show()
            self.marks.on_the_row([BOOGIE])
            self.s["range_running"] = False
            self.show()
            self.marks.on_the_row([BOOGIE])
        self.assertEqual([call.kwargs["running"] for call in far.call_args_list], [True, True, False, False])

    def test_nothing_too_far_nothing_shown(self):
        self.show()
        self.places[5] = (0.0, 100.0, 0.0)
        self.assertFalse(self.show())
        self.places[5] = (0.0, 800.0, 0.0)
        self.assertTrue(self.show())

    def test_without_a_target_the_bar_isnt_read(self):
        self.unit = None
        self.assertFalse(self.show())
        self.assertEqual(self.looked, [])

    def test_it_hides_with_the_bar(self):
        self.show()
        self.at = None
        self.assertFalse(self.show())
        self.at = (200, 900, 81, 477)                            # (not the bar as it is known)
        self.assertFalse(self.show())

    def test_turned_off(self):
        self.show()
        self.s["range_hotbar"] = self.s["range_demon"] = False
        self.assertFalse(self.show())
        self.s["range_hotbar"] = True
        self.app.settings.update({PG.CHOSEN: True, PG.ON: ["combat", "marker"], PG.KNOWN: list(PG.LATER)})
        self.assertFalse(self.show())
        self.assertEqual(self.marks.on_the_row([BOOGIE]), {})
        self.app.settings[PG.ON] = ["range"]                     # (on its own)
        self.assertTrue(self.show())

    def test_a_failing_read_only_hides_it(self):
        self.show()
        del self.memory.pieces[NUMBER]
        with self.assertLogs("reach", "DEBUG") as logged:
            self.assertFalse(self.show())
            self.assertFalse(self.show())
        self.assertEqual(len(logged.output), 1)
        self.memory.pieces[NUMBER] = page_number("01")
        self.assertTrue(self.show())

    def test_drawn_again_only_as_it_changes(self):
        with mock.patch.object(SR, "draw_mark", wraps=SR.draw_mark) as draw:
            for _ in range(4):
                self.show()
            self.assertEqual(draw.call_count, 2)
            self.at = (210, 900, 477, 81)                        # (moved: not drawn again)
            self.show()
            self.assertEqual((draw.call_count, self.rect()[:2]), (2, (310, 950)))
            self.places[5] = (0.0, 900.0, 0.0)
            self.show()
            self.assertGreater(draw.call_count, 2)

    def test_the_mouse_goes_through_it_always(self):
        for self.overlay.unlocked in (False, True):
            self.show()
            style = ctypes.windll.user32.GetWindowLongW(ctypes.c_void_p(toplevel_hwnd(self.marks.top)), -20)
            self.assertTrue(style & 0x20)
        self.assertTrue(self.marks.beside())
        self.marks._drag_start(None)
        self.assertIsNone(self.marks.drag)

    def test_the_words_only_where_they_fit(self):
        c = T.ReusingCanvas(self.root)
        for lang in ("en", "es", "pt"):
            L.use(lang)
            for size, words in ((R.SLOT, True), (R.SLOT * 2, True), (R.SLOT, False)):
                c.delete("all")
                with mock.patch.object(SR, "TOO_FAR", SR.TOO_FAR if words else "too far from your target"):
                    SR.draw_mark(c, 0, 0, size, 1230, self.marks.font)
                c.finish()
                self.assertEqual(len(self.texts(c)), 2 if words else 1, (lang, size))
                for i in c.find_all():
                    if c.type(i) == "text" and c.itemcget(i, "state") != "hidden" and words:
                        x0, _, x1, _ = c.bbox(i)
                        self.assertTrue(x0 >= -3 and x1 <= size + 3, (lang, size, c.itemcget(i, "text"), x0, x1))


class OnTheRow(Base):
    def setUp(self):
        super().setUp()
        self.s["cooldown_skills"] = [BOOGIE, ARM_SNIPE]
        for entry, _ in self.overlay.client.switches.entries:
            self.memory.pieces[entry] = self.memory.pieces[entry] + struct.pack("<2f", 0.0, 0.0)
        self.overlay.skill_range = SR.SkillRange(self.overlay)
        self.addCleanup(self.overlay.skill_range.close)
        self.bar = RotationBar(self.overlay)
        self.addCleanup(self.bar.close)

    def show(self, left=0.0):
        self.overlay.skill_range.reach.looked = -math.inf
        with mock.patch("imagine_overlay.buffs.bar.CD.left_of", lambda client, skills: {n: left for n in skills}), \
                mock.patch("imagine_overlay.overlays.floating.client_origin_and_size", lambda hwnd: AREA):
            self.bar.show()
        c = self.bar.canvas
        return [c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text" and c.itemcget(i, "state") != "hidden"
                and c.itemcget(i, "fill") != "#000000"]

    def test_the_mark_beside_the_cooldowns(self):
        said = self.show()
        self.assertEqual(self.bar.far, {BOOGIE: 30})
        self.assertEqual((said.count("30"), said.count("too far"), said.count("ready")), (1, 1, 1))
        said = self.show(left=12.0)                              # (cooling down: its seconds stay)
        self.assertEqual((said.count("12"), said.count("30"), said.count("too far")), (2, 0, 0))
        c = self.bar.canvas
        self.assertEqual([c.itemcget(i, "outline") for i in c.find_all() if c.type(i) == "rectangle"
                          and c.itemcget(i, "state") != "hidden"].count(SR.FRAME), 1)
        self.places[5] = (0.0, 100.0, 0.0)
        self.assertEqual(self.show().count("ready"), 2)

    def test_turned_off(self):
        self.s["range_bar"] = False
        self.assertEqual(self.show().count("ready"), 2)
        self.s["range_bar"], self.s["range_hotbar"] = True, False        # (each on its own)
        self.assertEqual(self.show().count("ready"), 1)

    def test_no_skills_no_look(self):
        self.s["cooldown_skills"] = []
        with mock.patch.object(self.overlay.skill_range, "on_the_row") as look:
            self.show()
        self.assertFalse(look.called)


class InTheApp(unittest.TestCase):
    def test_its_settings_and_its_place(self):
        d = A.CHARACTER_DEFAULTS
        self.assertTrue(d["range_hotbar"] and d["range_bar"] and d["range_demon"] and d["range_running"])
        own = PG.BY_KEY["range"]
        self.assertEqual((own.kinds, own.overlay_tabs), (("skill_range",), ("skill_range",)))
        self.assertNotIn("skill_range", PG.BY_KEY["combat"].kinds + PG.BY_KEY["combat"].overlay_tabs)
        self.assertEqual((OV.OF_ANOTHER["range_bar"], PG.used("range", {"characters": {"Hero": {}}})), ("range", "new"))
        title, _, options = dict(zip(A.App.PREVIEW_TABS, A.App.OVERLAY_CARDS))["skill_range"]
        self.assertEqual((title, [k for k, kind, _ in options if kind == "check"]),
                         ("Skill Range", ["range_hotbar", "range_demon", "range_bar", "range_running"]))
        self.assertIn(("skill_range", "Skill Range"), A.App.OVERLAY_TABS)
        self.assertIn("range_bar", [k for k, _ in OV.SWITCHES["bar"]])
        self.assertIn("skill_range", WN.SPOTS)
        self.assertIn(("skill_range",), [s[2] for s in WN.STEPS if s[0] == "1.23.0"])
        self.assertIn(("skill_range",), [s[1] for s in PG.GUIDES["range"]])


class ThePreview(unittest.TestCase):
    def setUp(self):
        root = tk.Tk()
        root.withdraw()
        T.setup(root)
        self.addCleanup(root.destroy)
        self.addCleanup(L.use, "en")
        s = self.s = copy.deepcopy(A.CHARACTER_DEFAULTS)
        blank = tk.PhotoImage(master=root, width=1, height=1)
        app = types.SimpleNamespace(
            root=root, current="Hero", settings=copy.deepcopy(A.GLOBAL_DEFAULTS), char_settings=lambda n: s,
            status_table=lambda: {}, is_debuff=lambda sid: False, icon_for=lambda *a, **k: blank,
            skill_icon=lambda *a, **k: blank, save_settings=lambda: None,
            durations=types.SimpleNamespace(full=lambda sid: 600, observe=lambda *a: None, flush=lambda **k: None))
        self.pv = PV.Previews(app)
        self.c = T.ReusingCanvas(root)

    def draw(self, stage=1):
        self.pv.started = PV.time.monotonic() - PV.STAY * stage - 1
        self.pv.draw("skill_range", self.c)
        return [self.c.itemcget(i, "text") for i in self.c.find_all() if self.c.type(i) == "text"
                and self.c.itemcget(i, "state") != "hidden" and self.c.itemcget(i, "fill") != "#000000"]

    def test_more_skills_are_too_far_as_the_target_moves_away(self):
        marks = [self.draw(i).count("too far") for i in range(3)]
        self.assertEqual(marks[0], 0)
        self.assertLess(marks[1], marks[2])
        self.assertIn("Distance to the target: 760", self.draw(1))
        self.assertIn("ready", self.draw(1))

    def test_each_part_while_it_is_turned_on(self):
        said = self.draw()
        self.assertTrue("Your skills on the game’s skill bar" in said and "Tracked skills on the Rotation Bar" in said)
        self.assertIn("Your demon’s skills, measured from your demon", said)
        self.s["range_hotbar"] = False
        said = self.draw()
        self.assertIn("Your skills are not marked.", said)
        self.assertEqual(said.count("too far"), 1)               # (your demon stands closer)
        self.assertEqual(self.draw(2).count("too far"), 4 + 3)
        self.s["range_demon"] = False
        said = self.draw(2)
        self.assertIn("Your demon’s skills are not marked.", said)
        self.assertEqual(said.count("too far"), 3)
        self.s["range_bar"] = False
        self.assertEqual(self.draw().count("too far"), 0)
        self.assertFalse(self.pv._overlay().bar.far or self.pv._overlay().bar.skill_items)

    def test_it_fits_beside_the_settings(self):
        for lang in ("en", "es", "pt"):
            L.use(lang)
            for on in (True, False):
                self.s["range_hotbar"] = self.s["range_bar"] = self.s["range_demon"] = on
                self.draw(2)
                x0, _, x1, _ = self.c.bbox("all")
                self.assertLessEqual(x1, 390, (lang, on))


if __name__ == "__main__":
    unittest.main()

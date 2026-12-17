"""Digitalize info (digitalize.py): what the panel says, which COMP slot an icon is, the levels read
from the progress object, and the panel under the Digitalize window. No window is shown; nothing is read
from a game."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import json
import os
import struct
import sys
import tempfile
import types
import unittest
from unittest import mock

from imagine_overlay import app as A, digitalize as DG, equip as E

DATA = {"families": {
    "112": {"name": "Tyrant", "unlock": [[4, 7], [51, 8], [101, 8]], "demons": {"1234": 1, "1222": 8},
            "time": {"36": 1, "324": 2, "540": 2}},
    "8": {"name": "Raptor", "unlock": [[11, 4]], "demons": {"163": 5}},
    "4": {"name": "Vile", "unlock": [], "demons": {}},
    "51": {"name": "Reaper", "unlock": [], "demons": {}},
    "101": {"name": "Foul", "unlock": [], "demons": {}},
    "11": {"name": "Wild Bird", "unlock": [], "demons": {}}},
    "special": {"1221": [[112, 6], [4, 9]]}}
GEAR = {"special": {"24000": 20}, "appearance": {"37314": 10, "32690": 5},
        "sets": [[[[22256], [22587], [35203, 35204]], 30]],
        "enchants": {"t333": 2, "s3087": 10, "t3105": [2, "needs Class 9 Pursuit"]}}
BEELZEBUB = {"name": "Proud Lord Beelzebub", "family": 112, "base": 1221, "mitama": True, "alignment": "CHAOS"}
CAMAZOTZ = {"name": "Camazotz", "family": 8, "base": 163}
KING_FROST = {"name": "King Frost", "family": 112, "base": 1234}


def texts(lines):
    return [t if k is not None else "".join(w for w, _ in t) for t, k in lines]


class WhatItSays(unittest.TestCase):
    def test_can_digitalize(self):
        title, lines = DG.info(CAMAZOTZ, {8: 7}, DATA)
        self.assertEqual(title, "DIGITALIZE  ·  RAPTOR")
        self.assertEqual(lines, [("Raptor Lv 7", "plain"), ("Can digitalize", "ok")])

    def test_what_is_missing(self):
        _, lines = DG.info(CAMAZOTZ, {8: 4}, DATA)
        self.assertEqual(lines[-1], ("Needs Raptor Lv 5 (you: 4)", "missing"))

    def test_a_special_demon_any_one_of(self):
        _, lines = DG.info(BEELZEBUB, {112: 5, 4: 3}, DATA)
        self.assertEqual(texts(lines), ["Tyrant Lv 5", "Needs any one of:", "  Tyrant Lv 6 (you: 5)",
                                        "  Vile Lv 9 (you: 3)"])
        self.assertEqual({k for _, k in lines[2:]}, {"missing"})
        _, lines = DG.info(BEELZEBUB, {112: 0, 4: 9}, DATA)             # (one of them is enough)
        self.assertIn(("Can digitalize", "ok"), lines)

    def test_a_locked_family_and_what_unlocks_it(self):
        _, lines = DG.info(KING_FROST, {112: 0, 4: 7, 51: 2, 101: 8}, DATA)
        self.assertEqual(lines[0], ([("Tyrant ", "plain"), ("locked", "missing")], None))
        self.assertEqual(texts(lines), ["Tyrant locked", "Unlocks with:",
                                        "  Vile Lv 7 (you: 7)  ✓", "  Reaper Lv 8 (you: 2)", "  Foul Lv 8 (you: 8)  ✓",
                                        "Needs Tyrant Lv 1 (you: 0)"])
        self.assertEqual([k for _, k in lines[2:5]], ["ok", "missing", "ok"])

    def test_levels_not_read_yet_and_not_listed(self):
        _, lines = DG.info(CAMAZOTZ, None, DATA)
        self.assertEqual(lines, [("Your Digitalize levels are not available yet.", "faint"), ("Needs Raptor Lv 5", "plain")])
        _, lines = DG.info({"name": "Slime", "family": 99, "base": 5}, {8: 7}, DATA)
        self.assertEqual(lines, [("Not in the game's Digitalize lists", "faint")])

    def test_the_shipped_data(self):
        data = DG.load()
        self.assertEqual(data["families"]["112"]["name"], "Tyrant")
        self.assertEqual(data["special"]["1221"], [[112, 6], [4, 9]])                 # Beelzebub (Fly)
        self.assertEqual(data["families"]["8"]["demons"]["163"], 5)                   # Camazotz: Raptor 5

    def test_unreadable_data(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "digitalize.json")
            with open(path, "w", encoding="utf-8") as f:
                f.write("[1, 2]")
            self.assertEqual(DG.load(path), {"families": {}, "special": {}})


class WhichDemon(unittest.TestCase):
    def test_icon_to_slot(self):
        rect = (697, 69, 32, 32)
        self.assertEqual(DG.slot_from(5, 66, (385, 104), rect), (0, rect))
        self.assertEqual(DG.slot_from(5 + 36 * 3, 66, (385, 104), rect)[0], 3)
        self.assertEqual(DG.slot_from(5 + 36 * 9, 66, (385, 104), rect)[0], 9)
        self.assertIsNone(DG.slot_from(5 + 36 * 10, 66, (385, 104), rect))       # (past the last)
        self.assertIsNone(DG.slot_from(20, 66, (385, 104), rect))                # (between icons)
        self.assertIsNone(DG.slot_from(5, 30, (385, 104), rect))                 # (not the icon row)
        self.assertIsNone(DG.slot_from(5, 66, (370, 327), rect))                 # (another window)

    def gui(self, icon_class=DG.ICON_CLASS, window_class=DG.WINDOW_CLASS):
        names = {1: f"0x1 (class {icon_class:#x}) at (733, 69) 32x32", 2: f"0x2 (class {window_class:#x}) at (692, 3)"}
        places = {1: ((733, 69, 32, 32), 0), 2: ((692, 3, 385, 104), 0)}
        return types.SimpleNamespace(hovered=lambda: 1, window_at_cursor=lambda: 2,
                                     describe=lambda o: names[o], geometry=lambda o: places[o])

    def test_the_hovered_icon(self):
        self.assertEqual(DG.slot_at(self.gui()), (1, (733, 69, 32, 32), (692, 3, 385, 104)))
        self.assertIsNone(DG.slot_at(self.gui(icon_class=0x16EC0E0)))
        self.assertIsNone(DG.slot_at(self.gui(window_class=0x171A424)))           # (an inventory cell)

    def test_the_demon_table(self):
        DG.Demons.by_type = None
        self.addCleanup(setattr, DG.Demons, "by_type", None)
        reads = types.SimpleNamespace(devil_data=lambda: [
            [15423, list(b"Proud Lord Beelzebub"), 1221, 79, 0, 9, 112, 10000],
            [227, list(b"Harpy"), 227, 66, 10227, 2, 11, -5600], ["bad"]])
        self.assertEqual(DG.Demons.of(reads, 15423), BEELZEBUB)                  # (fusion options 9: Mitama)
        self.assertFalse(DG.Demons.of(reads, 227)["mitama"])                    # (2: not)
        self.assertIsNone(DG.Demons.of(reads, 1))


class FakeMemory:
    """A progress object and its std::map of levels, in bytes."""

    def __init__(self, levels):
        self.bytes = {}
        self.record, self.progress, self.head = 0x100000, 0x200000, 0x300000
        nodes = [0x400000 + i * 0x100 for i in range(len(levels))]
        self.put(self.record, struct.pack("<I", DG.RECORD_VTABLE) + b"\0" * 20 + struct.pack("<I", self.progress))
        self.put(self.progress, struct.pack("<I", DG.PROGRESS_VTABLE))
        self.put(self.progress + DG.LEVELS_AT, struct.pack("<Ii", self.head, len(levels)))
        self.put(self.head, struct.pack("<II", 0, nodes[0] if nodes else 0))
        for i, (n, (family, level)) in enumerate(zip(nodes, levels.items())):     # a chain: each node's right
            right = nodes[i + 1] if i + 1 < len(nodes) else self.head
            self.put(n, struct.pack("<III", 0, 0, right) + bytes([family, 0xAA, 0xAA, 0xAA])
                     + struct.pack("<bxxxi", level, 0))

    def put(self, address, data):
        for i, b in enumerate(data):
            self.bytes[address + i] = b

    def read(self, address, n):
        return bytes(self.bytes.get(address + i, 0) for i in range(n))


class YourLevels(unittest.TestCase):
    def test_the_map(self):
        mem = FakeMemory({112: 10, 8: 7, 0: 0, 11: 0})
        self.assertEqual(DG.read_levels(mem.read, mem.progress), {112: 10, 8: 7, 11: 0})

    def test_not_that_map(self):
        mem = FakeMemory({112: 99})
        self.assertIsNone(DG.read_levels(mem.read, mem.progress))           # (a level no family has)
        mem = FakeMemory({112: 10, 8: 7})
        mem.put(mem.progress + DG.LEVELS_AT + 4, struct.pack("<i", 5))       # (more nodes said than there are)
        self.assertIsNone(DG.read_levels(mem.read, mem.progress))

    def test_kept_and_looked_for_again(self):
        mem = FakeMemory({112: 10})
        lv = DG.Levels(7, mem)
        with mock.patch.object(DG, "find_records", return_value=[mem.record]) as find, \
                mock.patch.object(DG.threading, "Thread") as thread:
            thread.side_effect = lambda target, **kw: types.SimpleNamespace(start=target)
            self.assertIsNone(lv.get(now=100.0))                          # (not found yet: the search starts)
            self.assertEqual(find.call_count, 1)
            self.assertEqual(lv.get(now=106.0), {112: 10})
            mem.put(mem.record, struct.pack("<I", 0))                     # (the record went: looked for again)
            self.assertIsNone(lv.get(now=112.0))
            self.assertEqual(find.call_count, 2)
            lv.get(now=113.0)                                             # (kept for LEVELS_EVERY seconds)
            self.assertEqual(find.call_count, 2)
            lv.levels, lv.record = None, None
            find.return_value = []
            lv.get(now=150.0)                                             # (a search a minute at most)
            self.assertEqual(find.call_count, 2)


class TheTime(unittest.TestCase):
    def test_the_assists_minutes(self):
        self.assertEqual(DG.time_minutes(DATA, 112, {36, 324, 7}), 3)
        self.assertEqual(DG.time_minutes(DATA, 8, {36}), 0)
        self.assertIsNone(DG.time_minutes(DATA, 112, None))

    def test_the_lines(self):
        wall = 1_000_020.0                                                      # (on a whole minute)
        until = __import__("time").strftime("%H:%M", __import__("time").localtime(wall + 3600))
        self.assertEqual(DG.time_lines(3, 3590, True, now_wall=wall),
                         [("Assists +3 min", "plain"), (f"Beef Bowl · +100% · expires at {until}", "bowl"),
                          ("⏱ 18 min", "time")])                               # ((6 + 3) x 2: Artisan)
        self.assertEqual(DG.time_lines(0, None, False),
                         [("Beef Bowl: off", "faint"), ("⏱ 3 min", "time")])  # (Novice)
        self.assertEqual(DG.time_lines(None, None, True), [("Beef Bowl: off", "faint")])   # (assists unread)

    def test_the_gear(self):
        self.assertEqual(DG.time_lines(3, None, True, gear=10),
                         [("Assists +3 min", "plain"), ("Gear +10%", "plain"), ("Beef Bowl: off", "faint"),
                          ("⏱ 9 min 54 s", "time")])                         # ((6 + 3) x 1.1)
        self.assertEqual(DG.time_lines(3, 3590, True, now_wall=1_000_020.0, gear=10)[-1],
                         ("⏱ 18 min 54 s", "time"))                          # ((6 + 3) x (1 + 1 + 0.1): added)
        self.assertEqual(DG.time_lines(1, 600, False, now_wall=1_000_020.0, gear=15)[-1],
                         ("⏱ 8 min 36 s", "time"))                           # ((3 + 1) x 2.15: seen in game, 8:34-8:38)
        self.assertEqual(DG.time_lines(0, None, False, gear=0)[-1], ("⏱ 3 min", "time"))

    def test_the_gear_lines(self):
        self.assertEqual(DG.time_lines(3, None, True, gear=15, maybe=[(2, "needs Class 9 Pursuit")])[:3],
                         [("Assists +3 min", "plain"), ("Gear +15%", "plain"),
                          ("Not counted: +2% (needs Class 9 Pursuit)", "faint")])
        self.assertEqual(DG.time_lines(3, None, True, gear=15, typed=True)[1], ("Gear +15% (from Settings)", "plain"))
        self.assertEqual(DG.time_lines(3, None, True, maybe=[(2, "x")])[-1], ("⏱ 9 min", "time"))   # (not counted)

    def test_the_mode_and_alignment(self):
        self.assertEqual(DG.mode(True), "Artisan")
        self.assertEqual(DG.mode(False), "Novice · Lv up to 5")
        self.assertEqual([DG.alignment(v) for v in (-6800, -5000, 1500, 4999, 5000, 5900)],
                         ["LAW", "LAW", "NEUTRAL", "NEUTRAL", "CHAOS", "CHAOS"])

    def test_the_assists_mask(self):
        mask = bytearray(256)
        for n in (1, 289, 324):
            mask[n // 8] |= 1 << (n % 8)
        self.assertEqual(DG.read_assists(bytes(mask)), {1, 289, 324})
        both = bytearray(mask)
        both[37 // 8] |= 1 << (37 % 8)                                           # (1 and 37: one level's two choices)
        self.assertIsNone(DG.read_assists(bytes(both)))
        junk = bytearray(mask)
        junk[100] = 1
        self.assertIsNone(DG.read_assists(bytes(junk)))


def piece(item, special=-1, tarot=0, soul=0, broken=False):
    return E.Piece(0, item, 1, tarot=tarot, soul=soul, worn=True, special=special, broken=broken)


class YourGear(unittest.TestCase):
    def test_appearance_bonuses_add_up(self):
        self.assertEqual(DG.gear_percent([piece(37314), piece(32690), piece(5474)], GEAR), (15, []))   # (yours: 10 + 5)

    def test_a_fused_piece_has_its_special_items_characteristics(self):
        self.assertEqual(DG.gear_percent([piece(35599, special=24000)], GEAR), (20, []))
        self.assertEqual(DG.gear_percent([piece(24000)], GEAR), (20, []))                # (its own)
        self.assertEqual(DG.gear_percent([piece(24000, special=5823)], GEAR), (0, []))   # (fused with another's)

    def test_tarots_and_soul_stones(self):
        self.assertEqual(DG.gear_percent([piece(1, tarot=333, soul=3087)], GEAR), (12, []))
        self.assertEqual(DG.gear_percent([piece(1, tarot=3105)], GEAR), (0, [(2, "needs Class 9 Pursuit")]))
        self.assertEqual(DG.gear_percent([piece(1, tarot=0, soul=32767)], GEAR), (0, []))         # (none)

    def test_a_set_counts_once_complete(self):
        ring, necklace = piece(22256), piece(22587)
        self.assertEqual(DG.gear_percent([ring, necklace], GEAR)[0], 0)
        self.assertEqual(DG.gear_percent([ring, necklace, piece(35204)], GEAR)[0], 30)   # (either version)

    def test_a_broken_piece_gives_only_its_appearance(self):
        self.assertEqual(DG.gear_percent([piece(37314, tarot=333, broken=True), piece(24000, broken=True)], GEAR),
                         (10, []))

    def test_the_shipped_table(self):
        data = DG.load_gear()
        self.assertEqual((data["appearance"]["37314"], data["appearance"]["32690"]), (10, 5))   # (Skylark Fist, Astroid Cancer - N+)
        self.assertEqual(data["enchants"]["t3105"], [2, "needs Class 9 Pursuit"])                  # (Ogami's)
        self.assertIsNone(DG.load_gear(os.path.join(tempfile.gettempdir(), "no-such-digi-gear.json")))

    def test_the_bag_record(self):
        raw = bytearray(E.SPECIAL_AT + 4)
        struct.pack_into("<5I", raw, 0, 3, 0, 3, 35599, 77)
        struct.pack_into("<H", raw, E.RECORD_COUNT, 1)
        raw[E.WORN_MARK_AT] = 1
        struct.pack_into("<HB", raw, 30, 0, 30)                       # (durability 0 of 30: broken)
        struct.pack_into("<2H", raw, E.TAROT_AT, 333, 0)
        struct.pack_into("<i", raw, E.SPECIAL_AT, 24000)

        class Mem:
            def read(self, address, size, *rest):
                if 1000 <= address < 1000 + len(raw):
                    return bytes(raw[address - 1000:address - 1000 + size])
                raise OSError

        mem = Mem()
        reads = types.SimpleNamespace(inventory=lambda: (mem.read(1008, 20), {3: (35599, 1)})[1])
        p = E.read_bag(reads, mem)[3]
        self.assertEqual((p.item, p.special, p.tarot, p.worn, p.broken), (35599, 24000, 333, True, True))


class ThePanel(unittest.TestCase):
    def setUp(self):
        DG.Demons.by_type = {15423: BEELZEBUB}
        self.addCleanup(setattr, DG.Demons, "by_type", None)
        self.client = types.SimpleNamespace(pid=7, mem=FakeMemory({112: 10}), hwnd=1, label=lambda: "Hero",
                                            gui=WhichDemon().gui(),
                                            reads=types.SimpleNamespace(comp=lambda: {1: {"type": 15423, "level": 95}}))
        self.app = types.SimpleNamespace(settings={"digi_info": True}, root=None)
        self.overlay = types.SimpleNamespace(app=self.app, client=self.client,
                                             effects=({"600": 1}, {"600": 3000.0}, 0.0))
        self.box = DG.DigiInfo(self.overlay)
        self.box.levels = types.SimpleNamespace(start=lambda: None, get=lambda now=None: {112: 10}, assists={36, 324})
        self.shown = []
        self.box.show = lambda *a, bounds=None: self.shown.append(a) or self.bounds.append(bounds)
        self.bounds = []
        self.box.hide = lambda: self.shown.append("hidden")
        self.box._read_gear = lambda: None                                    # (gear not readable)

    def test_right_under_the_digitalize_window(self):
        with mock.patch.object(DG, "client_origin_and_size", return_value=(100, 50, 1280, 960)), \
                mock.patch.object(DG, "load", return_value=DATA):
            self.box.tick()
        name, left, mode, lines, x, y, w = self.shown[-1]
        self.assertEqual(self.bounds[-1], (100, 50, 1280, 960))      # (kept on the game's own monitor)
        self.assertEqual(name, "Proud Lord Beelzebub")
        self.assertEqual(left, [("Family", "Tyrant"), ("Alignment", "CHAOS"), ("Level", "95")])
        self.assertEqual(mode, "Artisan")
        self.assertEqual(texts(lines)[:3], ["Tyrant Lv 10", "Can digitalize", "Assists +3 min"])
        self.assertEqual(lines[-1], ("⏱ 18 min", "time"))                           # ((6 + 3) x 2: the bowl is on)
        self.assertEqual((x, y, w), (100 + 692, 50 + 3 + 104, 385))                # (static, the window's width)

    def test_the_typed_gear_when_it_cant_be_read(self):
        self.client.name = "Hero"
        self.app.settings["characters"] = {"Hero": {"digi_gear": 10}}
        with mock.patch.object(DG, "client_origin_and_size", return_value=(0, 0, 1280, 960)), \
                mock.patch.object(DG, "load", return_value=DATA):
            self.box.tick()
        lines = self.shown[-1][3]
        self.assertIn(("Gear +10% (from Settings)", "plain"), lines)
        self.assertEqual(lines[-1], ("⏱ 18 min 54 s", "time"))
        self.app.settings["characters"] = {"Hero": {"digi_gear": "10"}}            # (not a number: none)
        self.box.tick()
        self.assertEqual(self.shown[-1][3][-1], ("⏱ 18 min", "time"))

    def test_the_gear_read_wins(self):
        self.client.name = "Hero"
        self.app.settings["characters"] = {"Hero": {"digi_gear": 99}}
        self.box._read_gear = lambda: (15, [])
        with mock.patch.object(DG, "client_origin_and_size", return_value=(0, 0, 1280, 960)), \
                mock.patch.object(DG, "load", return_value=DATA):
            self.box.tick()
        lines = self.shown[-1][3]
        self.assertIn(("Gear +15%", "plain"), lines)
        self.assertEqual(lines[-1], ("⏱ 19 min 21 s", "time"))                    # ((6 + 3) x (1 + 1 + 0.15))

    def test_the_gear_is_read_again_each_second(self):
        reads = []
        self.box._read_gear = lambda: reads.append(1) or (5, [])
        self.assertEqual(self.box._gear(now=100.0), (5, False, []))
        self.box._gear(now=100.5)
        self.assertEqual(len(reads), 1)
        self.box._gear(now=101.0)
        self.assertEqual(len(reads), 2)

        def broken():
            raise OSError("gone")
        self.box._read_gear = broken
        self.assertEqual(self.box._gear(now=102.0), (0, True, []))                  # (nothing typed either)

    def test_hidden_off_an_icon_an_empty_slot_or_switched_off(self):
        self.client.reads.comp = lambda: {}
        self.box.tick()
        self.assertEqual(self.shown[-1], "hidden")
        self.client.reads.comp = lambda: {1: {"type": 15423}}
        self.client.gui.hovered = lambda: 0
        self.box.tick()
        self.assertEqual(self.shown[-1], "hidden")
        self.app.settings["digi_info"] = False
        self.box.tick()
        self.assertEqual(self.shown, ["hidden"] * 3)

    def test_on_by_default(self):
        self.assertTrue(A.GLOBAL_DEFAULTS["digi_info"])

    def test_the_gear_field(self):
        self.assertEqual(A.CHARACTER_DEFAULTS["digi_gear"], 0)
        self.assertIn("digi_gear", A.NEW_CHARACTER_KEYS)                          # (a new character's gear differs)
        self.assertEqual([A.percent(t, 7) for t in ("10", "10%", " +25 % ", "0", "-5", "9999", "ten", "")],
                         [10, 10, 25, 0, 0, A.DIGI_GEAR_MOST, 7, 7])
        self.assertEqual(A._checked({"digi_gear": 9999}, {"digi_gear": 0})["digi_gear"], A.DIGI_GEAR_MOST)
        self.assertEqual(A._checked({"digi_gear": "10"}, {"digi_gear": 0})["digi_gear"], 0)


class UpdateTool(unittest.TestCase):
    def test_trimmed(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
        self.addCleanup(sys.path.pop, 0)
        import update_megaten_data as U
        out = U.trim_digitalize({"cap": 10, "plainCap": 5, "races": [
            {"id": 112, "name": "Tyrant", "side": "CHAOS", "unlock": [[4, 7]], "xp": [1, 2],
             "demons": [[1234, "King Frost", 1, 40]], "extend": [],
             "assists": [[2, [[36, "Duration time +1 minute"], [72, "Cool-down time -15 minutes"]]],
                         [6, [[324, "Duration time +2 minutes"], [360, "Basic Stat Increase"]]]]}],
            "special": [[1221, "Beelzebub (Fly)", 112, 95, [[112, 6], [4, 9]]]]})
        self.assertEqual(out, {"cap": 10, "plainCap": 5, "families": {
            "112": {"name": "Tyrant", "unlock": [[4, 7]], "demons": {"1234": 1}, "time": {"36": 1, "324": 2}}},
            "special": {"1221": [[112, 6], [4, 9]]}})
        json.dumps(out)

    def test_the_gear_trimmed(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
        self.addCleanup(sys.path.pop, 0)
        import update_megaten_data as U
        gear_db = {"items": [
            {"id": 37314, "name": "Skylark Fist", "appearance": ["Cooldown −15%", "Digitalize Duration +10%"]},
            {"id": 24000, "name": "Old Ring", "effects": ["Digitalize Duration +20%"]},
            {"id": 22256, "name": "Fire Ring", "sets": [{"with": ["Fire Talisman"], "effects": ["Digitalize Duration +30%"]}]},
            {"id": 35203, "name": "Fire Talisman", "sets": [{"with": ["Fire Ring"], "effects": ["Digitalize Duration +30%"]}]},
            {"id": 35204, "name": "Fire Talisman"},
            {"id": 8122, "name": "Purgatory Ore", "tarot": ["Digitalize Duration +2%", "Pursuit Chance +3% (while digitalized)"]},
            {"id": 54015, "name": "Ogami Stone", "tarot": ["Digitalize Duration +2% (needs Class 9 Pursuit; from the game's text)"]},
            {"id": 9, "name": "Nothing", "effects": ["Digitalize Points +100%"]}]}
        enchants = "#id\tx\titem\tside\n333\t0\t8122\ttarot\n333\t0\t8122\tsoul\n3105\t1944\t54015\ttarot\n"
        self.assertEqual(U.trim_digi_gear(gear_db, enchants), {
            "special": {"24000": 20}, "appearance": {"37314": 10},
            "sets": [[[[22256], [35203, 35204]], 30]],                                 # (once, not per piece)
            "enchants": {"t333": 2, "t3105": [2, "needs Class 9 Pursuit"]}})


if __name__ == "__main__":
    unittest.main()

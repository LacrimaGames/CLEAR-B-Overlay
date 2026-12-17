"""Reported (1.15.0-1.15.2): for one player nothing showed as worn, Save current gear stayed greyed
out, and the Gear Swapper took worn pieces off: the app read an old worn-gear list (the game
makes a new one on re-entering the game and leaves the old one readable; their entity number
didn't change, and the list's place was kept from before the app started). The game marks a worn
piece in its inventory record (its E, at WORN_MARK_AT): the list is checked against that, and a
piece marked worn is never double-clicked."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import os
import struct
import sys
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from imagine_overlay import app as A, equip as E  # noqa: E402


def record(slot, item, instance, worn):
    raw = bytearray(struct.pack("<5I", slot, 0, slot, item, instance)) + bytearray(E.SOUL_AT + 2 - 20)
    struct.pack_into("<H", raw, E.RECORD_COUNT, 1)
    raw[E.WORN_MARK_AT] = 1 if worn else 0
    return bytes(raw)


class TheMark(unittest.TestCase):
    def test_read_with_each_bag_piece(self):
        records = {1000: record(3, 900, 77, True), 2000: record(4, 901, 78, False)}

        class Mem:
            def read(self, address, size, *rest):
                for at, raw in records.items():
                    if at <= address < at + len(raw):
                        return raw[address - at:address - at + size]
                raise OSError

        mem = Mem()

        class Reads:
            def inventory(self):
                for at in records:
                    mem.read(at + 8, 20)                   # (the bundle's reader: from its +8)
                return {3: (900, 1), 4: (901, 1)}
        bag = E.read_bag(Reads(), mem)
        self.assertEqual((bag[3].worn, bag[4].worn), (True, False))
        self.assertEqual(E.marked(bag), {77})

    def test_not_known_for_every_piece(self):
        bag = {3: E.Piece(3, 900, 77, worn=True), 4: E.Piece(4, 901, 0)}      # (a record not read)
        self.assertIsNone(E.marked(bag))
        self.assertTrue(E.agrees({0: 5}, None))

    def test_an_old_list_disagrees(self):
        self.assertTrue(E.agrees({0: 77, 3: 78}, {77, 78}))
        self.assertFalse(E.agrees({}, {77, 78}))                 # (emptied at logout)
        self.assertFalse(E.agrees({0: 77, 3: 60}, {77, 78}))    # (gear as it was then)


class AnOldList(unittest.TestCase):
    def worn(self, lists):
        w = E.Worn(types.SimpleNamespace(mem=None, label=lambda: "Hero", reads=types.SimpleNamespace(me=lambda: 5)))
        w.head, w.me = 111, 5
        self.addCleanup(setattr, E, "walk_worn", E.walk_worn)
        E.walk_worn = lambda mem, head: lists.get(head)
        started = []
        self.addCleanup(setattr, E.threading, "Thread", E.threading.Thread)
        E.threading.Thread = lambda target, args, **k: types.SimpleNamespace(start=lambda: started.append(args))
        return w, started

    def test_looked_for_again_without_it(self):
        w, started = self.worn({111: {}})
        self.assertEqual(w.read({77, 78}, {77, 78}), {})          # (once: the game mid-change, maybe)
        self.assertIsNone(w.read({77, 78}, {77, 78}))             # (twice: an old one)
        self.assertIn(111, w.stale)
        self.assertEqual(len(started), 1)
        self.assertEqual(started[0][2], {77, 78})                 # (the search checks the marks too)

    def test_the_games_own_list_is_kept(self):
        w, started = self.worn({111: {0: 77, 3: 78}})
        for _ in range(3):
            self.assertEqual(w.read({77, 78}, {77, 78}), {0: 77, 3: 78})
        self.assertEqual((w.stale, started), (set(), []))


class NeverTakenOff(unittest.TestCase):
    def test_planned_as_worn_by_its_mark(self):
        bag = {3: E.Piece(3, 900, 77, worn=True)}
        planned = E.plan([[2, 900, 77, 0, 0]], {}, bag)            # (the list read nothing worn)
        self.assertEqual(planned[0].status, E.WORN)

    def run_one(self, worn_mark_after):
        steps = []
        bag = {7: E.Piece(7, 900, 70)}

        class G:
            def allow_items(self, items): pass
            def in_conversation(self): return False

            def _double_click_item(self, slot):
                steps.append(("on", slot))
                if worn_mark_after:                              # (the game puts it on: its E)
                    bag[7] = E.Piece(7, 900, 70, worn=True)

        class Inp:
            def allow_items(self, items): pass
            def depository_open(self): return False
        self.addCleanup(setattr, E, "STEP_WAIT", E.STEP_WAIT)
        E.STEP_WAIT = 0.05
        planned = [E.Planned(2, 900, 70, E.BAG, bag_slot=7)]
        report = E.run(G(), Inp(), planned, lambda: {}, lambda: dict(bag), [])   # (an old list: {})
        return report, steps, bag

    def test_put_on_seen_by_its_mark(self):
        report, steps, _ = self.run_one(worn_mark_after=True)
        self.assertEqual(report[0][1], None)                      # (not "the game didn't put it on")

    def test_a_piece_marked_worn_isnt_double_clicked(self):
        g_steps = []
        bag = {7: E.Piece(7, 900, 70, worn=True)}

        class G:
            def allow_items(self, items): pass
            def in_conversation(self): return False
            def _double_click_item(self, slot): g_steps.append(slot)

        class Inp:
            def allow_items(self, items): pass
            def depository_open(self): return False
        planned = [E.Planned(2, 900, 70, E.BAG, bag_slot=7)]       # (planned before it was put on)
        report = E.run(G(), Inp(), planned, lambda: {}, lambda: dict(bag), [])
        self.assertEqual(g_steps, [])                             # (a double click would take it off)
        self.assertEqual(report[0][1], None)


class TheOldConclusionIsDropped(unittest.TestCase):
    def test_1_15_2s_flag_isnt_taken(self):
        self.assertNotIn("gear_double_click_ok", A.GLOBAL_DEFAULTS)
        s = A._checked({"gear_double_click_ok": "no"}, A.GLOBAL_DEFAULTS)
        self.assertEqual(s["gear_double_clicks"], "")
        self.assertNotIn("gear_double_click_ok", s)


if __name__ == "__main__":
    unittest.main()

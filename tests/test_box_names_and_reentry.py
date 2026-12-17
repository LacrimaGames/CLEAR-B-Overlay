"""The Gear Swapper after a player's report: the boxes' names read from the box rows only (an
"Unused" label elsewhere in the Item Depository List isn't a box), the worn-gear list looked for
again after re-entering the game (the old one is left behind, never updated), and a box that
doesn't show as loaded waited for briefly."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import os
import sys
import time
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from imagine_overlay import bazaar as BZ, equip as E, safety as S                # noqa: E402
from test_equip import worn_tree                                                 # noqa: E402

NAMES = ["Item Depository", "Gear", "Plugins", "Farming", "Keep", "DCMs", "Tarots", "Consumables",
         "Miscs", "Luck"]
LIST, TITLE, UNUSED, BUTTONS = 500, 600, 601, 602


def depository_list(names=NAMES, rows=10, unnamed=()):
    """A fake Item Depository List: `rows` box rows (listed out of screen order), each with its
    expiry label below its name label and an empty full-row label; beside them the title and an
    "Unused" label above the rows. ({control: children}, {control: (y, text)})."""
    kids, at = {LIST: [TITLE, UNUSED, BUTTONS]}, {LIST: (286, ""), TITLE: (286, "Item Depository List"),
                                                  UNUSED: (340, "Unused"), BUTTONS: (760, "")}
    for k in reversed(range(rows)):
        row, y = 1000 + 10 * k, 390 + 37 * k
        kids[LIST].append(row)
        kids[row] = [row + 1, row + 2, row + 3]
        at[row] = (y, "")
        at[row + 1] = (y + 19, f"Expires in {k + 3} Day(s)" if k else "")
        at[row + 2] = (y + 5, "" if k in unnamed else names[k])
        at[row + 3] = (y, "")
    return kids, at


def is_row(o):
    return 1000 <= o < 1200 and o % 10 == 0


class SafetyBoxNames(unittest.TestCase):
    """safety.EquipInput.list_names (the names a run opens the boxes by)."""

    def names(self, **kw):
        kids, at = depository_list(**kw)

        class Reads:
            def children(self, o): return kids.get(o, [])
            def shown(self, o): return True

        class Gui:
            def describe(self, o): return f"{o:#x} (class {S.BOX_ROW_CLASS if is_row(o) else 1:#x})"
            def geometry(self, o): return (1461, at[o][0], 312, 36), None

        inp = S.EquipInput.__new__(S.EquipInput)
        inp._g, inp._gui = types.SimpleNamespace(reads=Reads()), Gui()
        inp._shown_windows = lambda cls, fresh=False: [LIST] if cls == S.BOX_LIST_CLASS else []
        inp._titles_of = lambda o: [at[o][1]] if at[o][1] else []
        return inp.list_names()

    def test_one_per_row_top_to_bottom_and_no_unused(self):
        self.assertEqual(self.names(), NAMES)

    def test_none_unless_every_box_shows(self):
        self.assertEqual(self.names(rows=9), [])

    def test_none_with_a_row_without_a_name(self):
        self.assertEqual(self.names(unnamed={4}), [])


class BazaarBoxNames(unittest.TestCase):
    """bazaar.DepotList.names (the names kept per character)."""

    def names(self, **kw):
        kids, at = depository_list(**kw)
        client = types.SimpleNamespace(
            reads=types.SimpleNamespace(children=lambda o: kids.get(o, []), shown=lambda o: True),
            gui=types.SimpleNamespace(describe=lambda o: f"{o:#x} (class {BZ.ROW_CLASS if is_row(o) else 1:#x})",
                                      geometry=lambda o: ((1461, at[o][0], 312, 36), None)))
        d = BZ.DepotList(client)
        d.text_of = lambda o: at[o][1]
        return d.names(LIST)

    def test_one_per_row_top_to_bottom_and_no_unused(self):
        self.assertEqual(self.names(), NAMES)

    def test_none_unless_every_box_shows(self):
        self.assertEqual(self.names(rows=11, names=NAMES + ["Extra"]), [])


class ReenteringTheGame(unittest.TestCase):
    """equip.Worn: the list found under one entity number is dropped when it changes (re-entering
    the game), kept through a zone change; the search then passes the old one by."""

    def worn(self, me):
        mem, head, _ = worn_tree({0: 101, 3: 103})
        who = {"me": me}
        client = types.SimpleNamespace(mem=mem, pid=1, label=lambda: "Hero",
                                       reads=types.SimpleNamespace(me=lambda: who["me"]))
        w = E.Worn(client)
        w.head, w.me = head, me
        return w, who, mem, head

    def test_kept_while_the_entity_is_the_same(self):
        w, who, _, head = self.worn(8)
        self.assertEqual(w.read(), {0: 101, 3: 103})
        self.assertEqual(w.read(), {0: 101, 3: 103})              # (a zone change: still E8)
        self.assertEqual(w.head, head)

    def test_dropped_when_it_changes(self):
        w, who, _, head = self.worn(8)
        who["me"] = 10                                          # re-entered the game
        self.assertIsNone(w.read())                             # ("finding your worn gear")
        self.assertIsNone(w.head)
        self.assertIn(head, w.stale)
        self.assertEqual(w.looked_at, 0.0)                      # (looked for at once, not in 30 s)

    def test_a_list_found_by_a_run_takes_the_entity_now(self):
        w, who, _, head = self.worn(8)
        who["me"] = 10
        w.read()
        w.head = head                                           # (a run found one: here the same memory)
        w.stale.clear()
        self.assertEqual(w.read(), {0: 101, 3: 103})            # not dropped again
        self.assertEqual(w.me, 10)

    def test_entity_unreadable_keeps_the_list(self):
        w, who, _, head = self.worn(8)
        who["me"] = None                                        # (a loading screen)
        self.assertEqual(w.read(), {0: 101, 3: 103})

    def test_the_search_passes_the_old_list_by(self):
        mem, head, _ = worn_tree({0: 101, 3: 103})
        data = mem.read(0x1000, 0x1400)
        old = E._regions
        E._regions = lambda pid, *a, **k: iter([(0x1000, len(data), 0x1000, data)])
        self.addCleanup(setattr, E, "_regions", old)
        self.assertEqual(E.find_worn_head(1, mem, {101}), head)
        self.assertIsNone(E.find_worn_head(1, mem, {101}, {head}))


class DepositoryAfterReentering(unittest.TestCase):
    """bazaar.BazaarPost: yours told apart from the game's look-alike by where it lives (the game
    program's own data: in_program), even with every box unloaded; after re-entering the game
    (the entity number changes, a zone change keeps it) looked for again, soon and repeatedly
    while only the look-alike is found."""

    LOOK_ALIKE, YOURS = 0x100, 0x200

    def post(self, me):
        who = {"me": me}
        client = types.SimpleNamespace(mem=None, pid=None, label=lambda: "Hero",
                                       reads=types.SimpleNamespace(me=lambda: who["me"]))
        post = BZ.BazaarPost(client)
        post.holders, post.look_alikes, post.me = [self.LOOK_ALIKE, self.YOURS], {self.LOOK_ALIKE}, me
        self.searches = 0

        def start():
            self.searches += 1
            post.looking = True
        post._start = start                                          # (no search here)
        loaded = self.loaded = {self.LOOK_ALIKE: [False] * 10, self.YOURS: [False] * 10}
        for name, fake in (("read_boxes", lambda mem, h, full=False, si=False: [[(h, 1, 1)]] + [[]] * 9),
                           ("loaded_boxes", lambda mem, h: loaded[h])):
            self.addCleanup(setattr, BZ, name, getattr(BZ, name))
            setattr(BZ, name, fake)
        return post, who

    def found(self, post, holders, ago):
        post.holders, post.looking, post.looked_at = list(holders), False, time.monotonic() - ago

    def test_yours_even_with_nothing_loaded(self):
        post, who = self.post(8)
        boxes, loaded = post.boxes_state()
        self.assertEqual(boxes[0], [(self.YOURS, 1, 1)])             # never the look-alike's
        self.assertTrue(post.found_yours())
        self.assertEqual(self.searches, 0)

    def test_kept_while_the_entity_is_the_same(self):
        post, who = self.post(8)
        post.check_reentry()
        self.assertEqual(post.holders, [self.LOOK_ALIKE, self.YOURS])

    def test_dropped_and_looked_for_again_when_it_changes(self):
        post, who = self.post(8)
        who["me"] = 10
        self.assertEqual(post.boxes_state(), (None, None))           # not the boxes from before
        self.assertEqual(post.holders, [])
        self.assertTrue(post.fresh)                                  # (not from finds.json)
        self.assertEqual(self.searches, 1)                           # looked for at once

    def test_yours_again_where_it_was(self):
        post, who = self.post(8)
        who["me"] = 10
        post.boxes_state()
        self.found(post, [self.LOOK_ALIKE, self.YOURS], 0)           # (the same address again: taken)
        boxes, loaded = post.boxes_state()
        self.assertEqual(boxes[0], [(self.YOURS, 1, 1)])
        self.assertEqual(self.searches, 1)

    def test_only_the_look_alike_yet_looked_for_again_soon(self):
        post, who = self.post(8)
        who["me"] = 10
        post.boxes_state()
        self.found(post, [self.LOOK_ALIKE], BZ.YOURS_LOOK - 1)
        self.assertEqual(post.boxes_state(), (None, None))           # (never the look-alike's)
        self.assertEqual(self.searches, 1)                           # (not yet)
        self.found(post, [self.LOOK_ALIKE], BZ.YOURS_LOOK)
        post.boxes_state()
        self.assertEqual(self.searches, 2)                           # 10 s after, not minutes

    def test_entity_unreadable_keeps_them(self):
        post, who = self.post(8)
        who["me"] = None
        post.check_reentry()
        self.assertEqual(post.holders, [self.LOOK_ALIKE, self.YOURS])

    def test_found_without_the_entity_takes_it_now(self):
        post, who = self.post(None)
        who["me"] = 10
        post.check_reentry()
        self.assertEqual((post.holders, post.me), ([self.LOOK_ALIKE, self.YOURS], 10))

    def test_the_look_alike_is_in_the_program(self):
        import os
        here = id(BZ.YOURS_LOOK)                                     # (this program's own heap)
        self.assertEqual(BZ.in_program(os.getpid(), [here]), set())
        import ctypes
        k32 = ctypes.WinDLL("kernel32")
        k32.GetModuleHandleW.restype = ctypes.c_void_p
        image = k32.GetModuleHandleW(None)                           # (this program's own file)
        self.assertEqual(BZ.in_program(os.getpid(), [image]), {image})
        self.assertEqual(BZ.in_program(None, [image]), set())


class EquipWaitsForTheDepository(unittest.TestCase):
    """The Gear Swapper's equip, greyed out while your depository isn't found (a set with a piece
    in a box), not for a set from the bag."""

    def test_greyed_out_while_finding_it(self):
        from imagine_overlay import equip_page as EP
        from test_guards import app
        bag = {0: E.Piece(0, 5001, 101)}
        boxes = [[(3, 5002, 1)]] + [[]] * 9                            # (as last seen)
        post = BZ.BazaarPost(types.SimpleNamespace(mem=None, pid=None, label=lambda: "Hero"))
        client = types.SimpleNamespace(name="Hero", pid=1, prices=types.SimpleNamespace(post=post))
        p = EP.GearPage.__new__(EP.GearPage)
        p.app, p.running = app(), None
        p.worn = {1: types.SimpleNamespace(none_found=lambda: False)}
        p._read = lambda c: ({}, bag, boxes, [])
        boxed = {"name": "Boss", "pieces": [[0, 5001, 101, 0, 0], [1, 5002, 102, 0, 0]]}
        from_bag = {"name": "Bag", "pieces": [[0, 5001, 101, 0, 0]]}
        self.assertEqual(p.why_not_equip(client, boxed), EP.FINDING_DEPOSITORY)
        self.assertIsNone(p.why_not_equip(client, from_bag))
        post.holders, post.look_alikes = [0x100], {0x100}            # only the look-alike yet
        self.assertEqual(p.why_not_equip(client, boxed), EP.FINDING_DEPOSITORY)
        post.holders = [0x100, 0x300]                                # yours found
        self.assertIsNone(p.why_not_equip(client, boxed))


class BoxNotLoaded(unittest.TestCase):
    """equip.run: a box that doesn't show as loaded is waited for BOX_LOAD_WAIT (not STEP_WAIT),
    then its piece is taken from where it was planned."""

    def test_waited_for_briefly_then_taken_as_planned(self):
        waits, real = [], E._wait

        def quick(check, seconds=E.STEP_WAIT, every=0.05):
            waits.append(seconds)
            return real(check, min(seconds, 0.05), every)
        E._wait = quick
        self.addCleanup(setattr, E, "_wait", real)
        steps, bag_, worn_ = [], {40: E.Piece(40, 9, 500)}, {3: 500}

        class G:
            def allow_items(self, items): pass
            def in_conversation(self): return False
            def _double_click_item(self, slot):
                worn_[3] = bag_[slot].instance

        class Inp:
            def allow_items(self, items): pass
            def list_names(self): return []
            def depository_open(self): return not any(s == ("close",) for s in steps)
            def swap_in(self, box_, name, box_slot, bag_slot, item):
                steps.append(("swap", box_, box_slot))
                bag_[bag_slot] = E.Piece(bag_slot, item, 1000)
            def take_out(self, *a): raise AssertionError
            def prepare(self, names, indices=None): return True
            def close_depository(self):
                steps.append(("close",))
                return True

        planned = [E.Planned(3, 36000, 1, E.BOX, bag_slot=40, box=1, box_slot=4, variant=(0, 0))]
        report = E.run(G(), Inp(), planned, lambda: worn_, lambda: dict(bag_), ["A", "B"],
                       box_now=lambda b: None)
        self.assertEqual(E.BOX_LOAD_WAIT, 1.0)
        self.assertIn(E.BOX_LOAD_WAIT, waits)
        self.assertIn(("swap", 1, 4), steps)
        self.assertEqual([why for _, why in report], [None])


if __name__ == "__main__":
    unittest.main()

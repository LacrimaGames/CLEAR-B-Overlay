"""Store in Tank (tank_items.py, tank_store.py, store_button.py, safety.TankGame): the list of
storable items, the bag's lines, the guard on every double click, the store loop on a fake game,
and the ticks kept per character. No window is shown."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import importlib
import time
import tkinter as tk
import types
import unittest
from unittest import mock

from imagine_overlay import tank_items as TI
from calm_game import setUpModule, tearDownModule  # noqa: F401  (no vendor open, the game in front)


def bundle_installed():
    try:
        importlib.import_module("imagine_overlay.bundle")
        return True
    except Exception:
        return False


MASAKADO_FRAGMENT, DIAMOND, PEARL = 123472, 701, 702
HEALING = 1                     # (not a tank item)
KIT, THREAD = 339, 263


class TankItems(unittest.TestCase):
    def test_the_shipped_list(self):
        self.assertEqual(len(TI.SHIPPED), 306)
        for item in (MASAKADO_FRAGMENT, DIAMOND, PEARL):
            self.assertIn(item, TI.SHIPPED)
        for item in (HEALING, KIT, THREAD):
            self.assertNotIn(item, TI.SHIPPED)

    def test_learns_a_new_item_from_the_tank(self):
        tank = set(TI.SHIPPED) | {999001}
        self.assertEqual(TI.learn(tank), {999001})
        self.assertEqual(TI.learn(tank, learned=[999001]), set())
        self.assertIn(999001, TI.storable([999001]))
        self.assertIn(999001, TI.storable(["999001"]))         # (settings.json keeps what it keeps)

    def test_learns_nothing_from_a_look_alike(self):
        """A tree elsewhere in memory with a few tank items isn't the tank: nothing is learned."""
        look_alike = set(sorted(TI.SHIPPED)[:100]) | {HEALING, 999001}
        self.assertEqual(TI.learn(look_alike), set())
        self.assertEqual(TI.learn(set()), set())


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class Lines(unittest.TestCase):
    def setUp(self):
        from imagine_overlay import tank_store as TS
        self.TS = TS

    def test_one_line_per_item_bag_only(self):
        bag = {3: (DIAMOND, 5), 0: (MASAKADO_FRAGMENT, 250), 7: (DIAMOND, 2), 9: (HEALING, 30),
               12: (PEARL, 0), 50: (PEARL, 9), 61: (MASAKADO_FRAGMENT, 4)}     # 50+: not the bag
        names = {DIAMOND: "Diamond", MASAKADO_FRAGMENT: "Masakado's Soul Fragment"}
        lines = self.TS.lines(bag, TI.SHIPPED, names.get)
        self.assertEqual([(ln.item, ln.name, ln.slots, ln.count) for ln in lines],
                         [(MASAKADO_FRAGMENT, "Masakado's Soul Fragment", [0], 250), (DIAMOND, "Diamond", [3, 7], 7)])

    def test_unnamed_item(self):
        self.assertEqual(self.TS.lines({1: (PEARL, 1)}, TI.SHIPPED)[0].name, f"Item {PEARL}")

    def test_summary(self):
        self.assertEqual(self.TS.summary(3, []), "Stored 3 stacks")
        self.assertEqual(self.TS.summary(1, []), "Stored 1 stack")
        self.assertEqual(self.TS.summary(0, []), "Nothing was stored")
        self.assertEqual(self.TS.summary(2, ["Diamond"]), "Stored 2 stacks. Skipped Diamond (tank full?)")


class Bag:
    """A fake bag, as watched in the game: a double click on a slot makes your character cast for
    a few reads of its action, and stores the stack (empties the slot) unless its item is `full`
    (the cast runs all the same; the stack stays). An item in `silent` starts no cast at all; a
    slot in `ignore_once` ignores its first double click (the game was busy); an item in `late`
    leaves the bag only just after its cast is over."""

    def __init__(self, slots, full=(), ignore_once=(), silent=(), late=()):
        self.slots, self.full, self.ignore_once = dict(slots), set(full), set(ignore_once)
        self.silent, self.late = set(silent), set(late)
        self.clicked = []
        self.casting = 0
        self.clicked_casting = 0       # double clicks while a cast was still under way
        self.leaving = None            # (slot, when): a late stack, once its cast is over
        self.fail_every = 0            # every n-th read of the bag fails (the game changed it mid-read)
        self.reads_made = 0

    def phase(self):
        """Your character's action phase: 7 as the cast begins, 2 while casting, then idle (0)."""
        if self.casting:
            self.casting -= 1
            return 7 if self.casting == 3 else 2
        if self.leaving and self.leaving[1] is None:
            self.leaving = (self.leaving[0], time.monotonic() + 0.02)
        return 0

    def inventory(self):
        self.reads_made += 1
        if self.fail_every and self.reads_made % self.fail_every == 0:
            raise RuntimeError("no two reads in a row agreed in 5")
        if self.leaving and self.leaving[1] is not None and time.monotonic() >= self.leaving[1]:
            self.slots.pop(self.leaving[0], None)
            self.leaving = None
        return dict(self.slots)


class FakeGame:
    def __init__(self, bag):
        self.reads = bag

    def _double_click_item(self, slot):
        bag = self.reads
        bag.clicked.append(slot)
        bag.clicked_casting += bool(bag.casting)
        if slot in bag.ignore_once:
            bag.ignore_once.discard(slot)
            return
        item = bag.slots[slot][0]
        if item in bag.silent:
            return
        bag.casting = 4
        if item in bag.late:
            bag.leaving = (slot, None)
        elif item not in bag.full:
            del bag.slots[slot]

    def __getattr__(self, name):
        return lambda *a, **k: name


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class Guard(unittest.TestCase):
    """safety.TankGame: only a bag slot that holds an item the tank takes is ever double-clicked."""

    def setUp(self):
        from imagine_overlay import safety as S
        self.S = S
        patches = [mock.patch.object(S, "hands_off", lambda *a, **k: False),
                   mock.patch.object(S, "_resync", lambda: None)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def game(self, slots):
        bag = Bag(slots)
        g = self.S.TankGame(FakeGame(bag))
        g.allow_items(TI.storable() | {KIT, THREAD})      # (a list that wrongly held them: still never)
        return g, bag

    def test_stores_a_tank_item_in_the_bag(self):
        g, bag = self.game({0: (DIAMOND, 3), 4: (MASAKADO_FRAGMENT, 99)})
        g._double_click_item(0)
        g._double_click_item(4)
        self.assertEqual(bag.clicked, [0, 4])

    def test_refuses_anything_else(self):
        g, bag = self.game({1: (HEALING, 5), 2: (KIT, 1), 3: (THREAD, 1), 5: (DIAMOND, 0), 50: (DIAMOND, 4)})
        for slot in (1, 2, 3, 5, 50, 9, -1, "1"):       # healing, kit, thread, empty stack, not the bag, empty
            with self.assertRaises(self.S.Forbidden, msg=slot):
                g._double_click_item(slot)
        self.assertEqual(bag.clicked, [])

    def test_nothing_allowed_until_told(self):
        bag = Bag({0: (DIAMOND, 3)})
        g = self.S.TankGame(FakeGame(bag))
        with self.assertRaises(self.S.Forbidden):
            g._double_click_item(0)

    def test_no_other_action(self):
        g, _ = self.game({})
        for name in ("force_discard", "_double_click", "_click", "_click_slot", "use_item", "talk", "choose",
                     "close_window", "drop_item", "sell_item"):
            with self.assertRaises(self.S.Forbidden, msg=name):
                getattr(g, name)
        self.assertEqual(g.open_inventory(), "open_inventory")


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class StoreLoop(unittest.TestCase):
    def setUp(self):
        from imagine_overlay import safety as S, tank_store as TS
        self.S, self.TS = S, TS
        patches = [mock.patch.object(S, "hands_off", lambda *a, **k: False),
                   mock.patch.object(S, "_resync", lambda: None),
                   mock.patch.object(TS.KITS, "open_inventory", lambda g: None)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def run_store(self, slots, items, full=(), stop=lambda: False, paced=False, ignore_once=(), gap=0,
                  silent=(), late=(), store_wait=0.05, full_grace=0.05, fail_every=0, bag_unreadable=5.0):
        bag = Bag(slots, full, ignore_once, silent, late)
        bag.fail_every = fail_every
        g = self.S.TankGame(FakeGame(bag))
        g.allow_items(TI.storable())
        said = []
        result = self.TS.store(g, items, lambda n, total, name: said.append((n, total, name)), stop,
                               store_wait=store_wait, gap=gap, phase=bag.phase if paced else None,
                               cast_start_wait=0.05, idle_wait=0.5, full_grace=full_grace,
                               bag_unreadable=bag_unreadable)
        return result, bag, said

    def test_every_stack_of_the_ticked_items(self):
        (done, skipped), bag, said = self.run_store(
            {0: (DIAMOND, 3), 2: (PEARL, 1), 5: (DIAMOND, 1), 8: (HEALING, 4)}, [DIAMOND, PEARL])
        self.assertEqual((done, skipped), (3, []))
        self.assertEqual(bag.clicked, [0, 5, 2])
        self.assertEqual(bag.slots, {8: (HEALING, 4)})
        self.assertEqual([(n, total) for n, total, _ in said], [(0, 3), (1, 3), (2, 3)])

    def test_unticked_items_stay(self):
        (done, _), bag, _ = self.run_store({0: (DIAMOND, 3), 2: (PEARL, 1)}, [PEARL])
        self.assertEqual((done, bag.slots), (1, {0: (DIAMOND, 3)}))

    def test_a_full_tank_skips_that_item_and_goes_on(self):
        (done, skipped), bag, _ = self.run_store(
            {0: (DIAMOND, 3), 1: (DIAMOND, 2), 2: (PEARL, 1)}, [DIAMOND, PEARL], full={DIAMOND})
        self.assertEqual(done, 1)
        self.assertEqual(len(skipped), 1)
        self.assertEqual(bag.clicked, [0, 2])            # (the second Diamond stack isn't tried)

    def test_escape_stops_it(self):
        with self.assertRaises(self.TS.Cancelled):
            self.run_store({0: (DIAMOND, 3)}, [DIAMOND], stop=lambda: True)

    def test_paced_by_the_cast_not_a_fixed_pause(self):
        started = time.monotonic()
        (done, skipped), bag, _ = self.run_store(
            {0: (DIAMOND, 3), 2: (PEARL, 1), 5: (DIAMOND, 1)}, [DIAMOND, PEARL], paced=True, gap=5)
        self.assertEqual((done, skipped, bag.clicked), (3, [], [0, 5, 2]))
        self.assertLess(time.monotonic() - started, 2)       # (no 5 s gap between stacks)
        self.assertEqual(bag.clicked_casting, 0)              # (each next stack only once the cast was over)

    def test_an_ignored_double_click_is_given_once_more(self):
        (done, skipped), bag, _ = self.run_store({0: (DIAMOND, 3), 2: (PEARL, 1)}, [DIAMOND, PEARL],
                                                 paced=True, ignore_once={0})
        self.assertEqual((done, skipped, bag.clicked), (2, [], [0, 0, 2]))

    def test_a_full_tank_paced_is_skipped_once_its_cast_is_over(self):
        """(Watched: a full item's cast runs its whole way and the stack stays.) Skipped right
        after the cast, not after the most wait; once, and the item's other stacks aren't tried."""
        started = time.monotonic()
        (done, skipped), bag, _ = self.run_store({0: (DIAMOND, 3), 1: (DIAMOND, 2), 2: (PEARL, 1)},
                                                 [DIAMOND, PEARL], paced=True, full={DIAMOND}, store_wait=5)
        self.assertEqual((done, len(skipped), bag.clicked), (1, 1, [0, 2]))
        self.assertLess(time.monotonic() - started, 2)       # (no 5 s wait on the full one)

    def test_no_cast_at_all_is_tried_twice_then_skipped(self):
        started = time.monotonic()
        (done, skipped), bag, _ = self.run_store({0: (DIAMOND, 3), 2: (PEARL, 1)}, [DIAMOND, PEARL],
                                                 paced=True, silent={DIAMOND}, store_wait=5)
        self.assertEqual((done, len(skipped), bag.clicked), (1, 1, [0, 0, 2]))
        self.assertLess(time.monotonic() - started, 2)

    def test_a_stack_leaving_just_after_its_cast_is_stored(self):
        (done, skipped), bag, _ = self.run_store({0: (DIAMOND, 3), 2: (PEARL, 1)}, [DIAMOND, PEARL],
                                                 paced=True, late={DIAMOND}, full_grace=0.3)
        self.assertEqual((done, skipped, bag.clicked, bag.slots), (2, [], [0, 2], {}))

    def test_a_bag_read_failing_now_and_then_doesnt_stop_it(self):
        """(Seen 2026-12-06, twice: one read of the bag that didn't settle crashed the whole run.)"""
        for every in (2, 3, 5):
            (done, skipped), bag, _ = self.run_store({0: (DIAMOND, 3), 2: (PEARL, 1), 5: (DIAMOND, 1)},
                                                     [DIAMOND, PEARL], paced=True, fail_every=every,
                                                     store_wait=1, full_grace=0.3)
            self.assertEqual((done, skipped, bag.slots), (3, [], {}), every)
            self.assertEqual(sorted(bag.clicked), [0, 2, 5], every)      # (no stack double-clicked twice)

    def test_a_bag_that_cant_be_read_stops_it_cleanly(self):
        started = time.monotonic()
        with self.assertRaises(self.S.Stop) as stopped:
            self.run_store({0: (DIAMOND, 3)}, [DIAMOND], fail_every=1, bag_unreadable=0.2)
        self.assertNotIsInstance(stopped.exception, self.TS.Cancelled)
        self.assertIn("could not be read", str(stopped.exception))
        self.assertLess(time.monotonic() - started, 2)

    def test_nothing_to_store(self):
        (done, skipped), bag, _ = self.run_store({8: (HEALING, 4)}, [DIAMOND])
        self.assertEqual((done, skipped, bag.clicked), (0, [], []))


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class Ticks(unittest.TestCase):
    def setUp(self):
        from imagine_overlay import store_button as SB, tank_store as TS
        self.SB, self.TS = SB, TS

    def test_unticked_stay_unticked(self):
        lines = self.TS.lines({0: (DIAMOND, 1), 1: (PEARL, 1)}, TI.SHIPPED)
        self.assertEqual(self.SB.ticked_items(lines, []), [DIAMOND, PEARL])
        self.assertEqual(self.SB.ticked_items(lines, [PEARL]), [DIAMOND])
        self.assertEqual(self.SB.ticked_items(lines, [str(PEARL)]), [DIAMOND])

    def test_new_off(self):
        SB = self.SB
        self.assertEqual(SB.new_off([], [DIAMOND, PEARL], [DIAMOND]), [PEARL])
        self.assertEqual(SB.new_off([PEARL], [DIAMOND, PEARL], [DIAMOND, PEARL]), [])
        self.assertEqual(SB.new_off([MASAKADO_FRAGMENT], [DIAMOND], [DIAMOND]), [MASAKADO_FRAGMENT])   # (not shown: kept)

    def test_the_button_sits_under_the_inventory(self):
        SB = self.SB
        self.assertEqual(SB.spot((100, 200, 300, 400), 768), (100, 200 + 400 + SB.GAP))
        self.assertEqual(SB.spot((100, 300, 300, 460), 768), (100, 300 - SB.GAP - SB.HEIGHT))   # (no room under it)

    def test_the_message_fits_the_inventory(self):
        SB = self.SB
        measure = lambda text: 7 * len(text)                # (7 pixels a character)
        self.assertEqual(SB.fit("Stored 11 stacks", measure, 200), "Stored 11 stacks")
        cut = SB.fit("Storing 3/11: Masakado's Soul Fragment", measure, 140)
        self.assertTrue(cut.endswith("…"))
        self.assertLessEqual(measure(cut), 140)
        self.assertEqual(SB.fit("Stored", measure, 3), "")
        self.assertEqual(SB.status_width(900, 700), 200)     # (up to the inventory's right edge)
        self.assertEqual(SB.status_width(900, 880), SB.SMALLEST_STATUS)

    def test_the_button_follows_the_overlays_look(self):
        from imagine_overlay.overlays import floating as F
        SB = self.SB
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        b = SB.StoreButton.__new__(SB.StoreButton)
        b.top, b.fonts, b.size, b.text, b.hover = root, {}, (130, 20), "Store in Tank (3)", True
        b.canvas = tk.Canvas(root)
        greyed = {"on": False}
        b.greyed = lambda: greyed["on"]

        def drawn():
            b.draw()
            rect = b.canvas.find_withtag("all")
            box = next(i for i in rect if b.canvas.type(i) == "rectangle")
            text = next(i for i in rect if b.canvas.type(i) == "text")
            return (b.canvas.itemcget(box, "fill"), b.canvas.itemcget(box, "outline"),
                    b.canvas.itemcget(text, "fill"), b.canvas.itemcget(text, "text"))
        self.assertEqual(drawn(), (F.COLORS["bg"], F.COLORS["unlocked"], F.COLORS["text"], "Store in Tank (3)"))
        greyed["on"] = True                                   # (nothing to store, or a run under way)
        self.assertEqual(drawn()[1:3], (F.COLORS["border"], F.COLORS["faint"]))

    def test_select_all_and_deselect_all(self):
        SB = self.SB
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        lines = self.TS.lines({0: (DIAMOND, 1), 1: (PEARL, 1), 2: (PEARL, 4)}, TI.SHIPPED)
        stored = []
        lst = SB.StoreList.__new__(SB.StoreList)
        lst.lines = lines
        lst.vars = [(ln.item, tk.BooleanVar(master=root, value=True)) for ln in lines]
        lst.go = types.SimpleNamespace(configured={}, configure=lambda **k: lst.go.configured.update(k))
        lst.button = types.SimpleNamespace(store=lambda shown, ticked: stored.append((shown, ticked)))
        lst.count()
        self.assertEqual(lst.go.configured, {"text": "Store 3", "state": "normal"})
        lst.set_all(False)
        lst.count()
        self.assertEqual(lst.go.configured, {"text": "Store", "state": "disabled"})
        lst.store()
        self.assertEqual(stored, [])                     # (nothing ticked: nothing happens)
        lst.vars[1][1].set(True)
        lst.count()
        self.assertEqual(lst.go.configured["text"], "Store 2")
        lst.store()
        self.assertEqual(stored, [([DIAMOND, PEARL], [PEARL])])
        lst.set_all(True)
        self.assertEqual(lst.ticked(), [DIAMOND, PEARL])


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class OneRunAtATime(unittest.TestCase):
    def test_storing_blocks_the_others(self):
        from imagine_overlay import ready as R
        client = types.SimpleNamespace(label=lambda: "x")
        app = types.SimpleNamespace(busy=None, storing=client)
        self.assertEqual(R.busy(app, "repair"), "Wait for Store in Tank to finish")
        self.assertIsNone(R.busy(app, "store"))
        app.storing, app.busy = None, client
        self.assertEqual(R.busy(app, "store"), "Wait for the repair on x to finish")


if __name__ == "__main__":
    unittest.main()

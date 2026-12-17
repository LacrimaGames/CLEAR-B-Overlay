"""Reported by a player (1.15.0 / 1.15.1): their PC's double clicks never reached the game as such
(the teleporter had fallen back to single clicks there too), so the Gear Swapper swapped pieces
out of boxes (what was worn there went into the box) and then couldn't put any on: the slots
were left empty. Their downloads from the price site failed with "certificate has expired",
the site's certificate being fine. Their gear sets bar, switched off from its own ⚙, couldn't be
switched on again. A box whose name wasn't known was looked for as "Box 8"."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from imagine_overlay import equip as E, safety as S, tls  # noqa: E402


def fakes(ignored, depository_open=False):
    """A game whose double clicks put pieces on unless `ignored`, and a depository."""
    steps = []
    bag = {7: E.Piece(7, 900, 70), 40: E.Piece(40, 9, 500)}
    worn = {3: 500}
    state = {"open": depository_open}

    class G:
        def allow_items(self, items): pass
        def in_conversation(self): return False

        def _double_click_item(self, slot):
            steps.append(("on", slot))
            if not ignored:
                worn[{7: 2, 40: 3}[slot]] = bag[slot].instance

    class Inp:
        def allow_items(self, items): pass
        def list_names(self): return ["A", "B"]
        def row_names(self): return ["A", "B"]

        def depository_open(self):
            if not state["open"] and any(s[0] == "on" for s in steps) or depository_open:
                state["open"] = True                     # (the player opens it once asked)
            return state["open"] and not any(s == ("close",) for s in steps)

        def swap_in(self, box, name, box_slot, bag_slot, item):
            steps.append(("swap", bag_slot))
            bag[bag_slot] = E.Piece(bag_slot, item, 1000)

        def prepare(self, names, indices=None):
            steps.append(("prepare", tuple(names)))
            return True

        def close_depository(self):
            steps.append(("close",))
            return True

    planned = [E.Planned(2, 900, 1, E.BAG, bag_slot=7),
               E.Planned(3, 36000, 2, E.BOX, bag_slot=40, box=1, box_slot=4)]
    return G(), Inp(), planned, (lambda: worn), (lambda: dict(bag)), steps


class TheDoubleClickFirst(unittest.TestCase):
    def setUp(self):
        for name, value in (("STEP_WAIT", 0.05), ("CLOSE_WAIT", 0.3)):
            self.addCleanup(setattr, E, name, getattr(E, name))
            setattr(E, name, value)

    def run_it(self, ignored, clicks_ok=None, depository_open=False):
        g, inp, planned, worn, bag, steps = fakes(ignored, depository_open)
        seen = []
        report = E.run(g, inp, planned, worn, bag, ["A", "B"], clicks_ok=clicks_ok, clicks_seen=seen.append)
        return report, steps, seen

    def test_a_bag_piece_goes_on_first_then_the_boxes(self):
        report, steps, seen = self.run_it(ignored=False)
        self.assertEqual(steps[0], ("on", 7))                         # (before the depository)
        self.assertIn(("swap", 40), steps)
        self.assertEqual([why for _, why in report], [None, None])
        self.assertIn(True, seen)

    def test_ignored_nothing_is_taken_out_of_a_box(self):
        report, steps, seen = self.run_it(ignored=True)
        self.assertEqual(steps, [("on", 7)])                          # (no swap: nothing worn went into a box)
        self.assertEqual(report[0][1], E.NOT_PUT_ON)
        self.assertEqual(report[1][1], E.CLICKS_IGNORED)
        self.assertEqual(seen, [False])

    def test_known_ignored_with_the_depository_open_already(self):
        # (no test possible: a double click while it's open would send the piece into a box)
        report, steps, seen = self.run_it(ignored=True, clicks_ok=False, depository_open=True)
        self.assertNotIn(("swap", 40), steps)
        self.assertEqual(report[1][1], E.CLICKS_IGNORED)

    def test_after_two_not_done_the_rest_stay_in_the_bag(self):
        g, inp, planned, worn, bag, steps = fakes(ignored=True)
        bag_ = bag()
        for k in range(4):
            bag_[10 + k] = E.Piece(10 + k, 800 + k, 80 + k)
        planned = [E.Planned(6 + k, 800 + k, 1, E.BAG, bag_slot=10 + k) for k in range(4)]
        seen = []
        report = E.run(g, inp, planned, worn, lambda: dict(bag_), [], clicks_seen=seen.append)
        self.assertEqual(len([s for s in steps if s[0] == "on"]), E.IGNORED_AFTER)
        self.assertEqual([why for _, why in report][E.IGNORED_AFTER:], [E.STILL_IN_BAG] * 2)
        self.assertEqual(seen, [False])


class Certificates(unittest.TestCase):
    def test_certifis_list_is_added(self):
        import certifi
        ctx = tls.context()
        self.assertIs(ctx, tls.context())                             # (made once)
        self.assertGreater(len(ctx.get_ca_certs()), 0)
        self.assertTrue(os.path.isfile(certifi.where()))

    def test_a_failed_check_says_what_to_do(self):
        e = "<urlopen error [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: certificate has expired>"
        self.assertIn("date and time", tls.explained(e))
        self.assertEqual(tls.explained("timed out"), "timed out")

    def test_both_downloads_use_it(self):
        here = os.path.join(os.path.dirname(__file__), "..", "imagine_overlay")
        for name in ("prices.py", "enchants.py"):
            with open(os.path.join(here, name), encoding="utf-8") as f:
                self.assertIn("context=tls.context()", f.read(), name)


class GearSetsBarTick(unittest.TestCase):
    def page(self, on):
        from imagine_overlay import equip_page as EP
        s = {"gear_sets_enabled": on}
        saved = []
        page = EP.GearPage.__new__(EP.GearPage)
        page.app = types.SimpleNamespace(save_settings=lambda: saved.append(1))
        page.settings = lambda: s
        page.v_bar = types.SimpleNamespace(value=None)
        page.v_bar.get = lambda: page.v_bar.value
        page.v_bar.set = lambda v: setattr(page.v_bar, "value", v)
        return page, s, saved

    def test_switched_on_again_from_the_tab(self):
        page, s, saved = self.page(False)               # (switched off from the bar's own ⚙)
        page.sync_bar()
        self.assertFalse(page.v_bar.get())
        page.v_bar.set(True)                            # ticked
        page.save_bar()
        self.assertTrue(s["gear_sets_enabled"])
        self.assertEqual(saved, [1])

    def test_follows_the_quick_settings(self):
        page, s, _ = self.page(True)
        page.sync_bar()
        s["gear_sets_enabled"] = False
        page.sync_bar()
        self.assertFalse(page.v_bar.get())


class BoxesByPosition(unittest.TestCase):
    def inp(self, names):
        rows = list(range(1000, 1000 + len(names)))
        labels = {2000 + k: n for k, n in enumerate(names)}

        class Reads:
            def children(self, o):
                if o == 500:
                    return rows
                return [2000 + o - 1000] if 1000 <= o < 1100 else []

            def shown(self, o):
                return True

        class Gui:
            def describe(self, o):
                return f"{o:#x} (class {S.BOX_ROW_CLASS if 1000 <= o < 1100 else 1:#x})"

            def geometry(self, o):
                return (10, 300 + 36 * (o % 100), 312, 36), None

        inp = S.EquipInput.__new__(S.EquipInput)
        inp._g, inp._gui = types.SimpleNamespace(reads=Reads()), Gui()
        inp._shown_windows = lambda cls, fresh=False: [500] if cls == S.BOX_LIST_CLASS else []
        inp._titles_of = lambda k: [labels[k]] if labels.get(k) else []
        return inp

    def test_row_names_even_with_one_unreadable(self):
        names = [f"Box {k}" for k in range(10)]
        names[3] = ""
        inp = self.inp(names)
        self.assertEqual(inp.row_names()[3], "")
        self.assertEqual(inp.row_names()[8], "Box 8")
        self.assertEqual(inp.list_names(), [])          # (not every row named)

    def test_open_box_with_its_number_goes_by_position(self):
        inp = self.inp(["Item Depository"] + ["Same"] * 9)
        opened = []
        inp.open_box_at = opened.append
        inp.box_window = lambda name: 7000 if opened else None
        self.assertEqual(inp.open_box("Box 8", 7), 7000)
        self.assertEqual(opened, [7])                   # (the 8th row, not a row named "Box 8")

    def test_the_run_uses_the_rows_names(self):
        g, inp, planned, worn, bag, steps = fakes(ignored=False, depository_open=True)
        inp.list_names = lambda: []
        inp.row_names = lambda: ["", "Spare gear"] + [""] * 8
        E.run(g, inp, planned[1:], worn, bag, [])
        self.assertIn(("prepare", ("Spare gear",)), steps)


if __name__ == "__main__":
    unittest.main()

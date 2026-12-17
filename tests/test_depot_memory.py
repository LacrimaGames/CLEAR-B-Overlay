"""Remembering what's in the depository boxes (depot_memory), the boxes the game has loaded
(bazaar.loaded_boxes), and the Gear Swapper finding a piece again once its box is open."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import json
import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from imagine_overlay import bazaar as BZ, debug, depot_memory as DM, equip as E      # noqa: E402

RING, BELT = 36000, 36001
NOW = 1_000_000.0


def box(*entries):
    return [tuple(e) for e in entries]


class Merging(unittest.TestCase):
    def test_a_loaded_box_is_taken_as_the_game_has_it_and_kept(self):
        live = [box((4, RING, 1, 0, 0))] + [[]] * 9
        loaded = [True] + [False] * 9
        boxes, seen, kept, changed = DM.merge(live, loaded, [], NOW)
        self.assertEqual(boxes[0], [(4, RING, 1, 0, 0)])
        self.assertIsNone(seen[0])
        self.assertTrue(changed)
        self.assertEqual(kept[0], {"at": NOW, "items": [[4, RING, 1, 0, 0]]})
        self.assertEqual(kept[1:], [None] * 9)

    def test_a_box_not_loaded_is_what_was_last_seen(self):
        kept = [None, {"at": NOW - 3600, "items": [[7, BELT, 1, 0, 0]]}]
        boxes, seen, new, changed = DM.merge([[]] * 10, [False] * 10, kept, NOW)
        self.assertEqual(boxes[1], [(7, BELT, 1, 0, 0)])
        self.assertEqual(seen[1], NOW - 3600)
        self.assertEqual((boxes[0], seen[0]), ([], None))            # never seen
        self.assertFalse(changed)

    def test_an_empty_box_not_loaded_never_wipes_what_was_seen(self):
        kept = [{"at": NOW - 60, "items": [[1, RING, 1, 0, 0]]}]
        boxes, _, new, changed = DM.merge([[]] * 10, [False] * 10, kept, NOW)
        self.assertEqual(new[0]["items"], [[1, RING, 1, 0, 0]])
        self.assertFalse(changed)

    def test_a_loaded_box_that_really_is_empty_is_kept_empty(self):
        kept = [{"at": NOW - 60, "items": [[1, RING, 1, 0, 0]]}]
        boxes, seen, new, changed = DM.merge([[]] * 10, [True] + [False] * 9, kept, NOW)
        self.assertEqual((boxes[0], seen[0], new[0]["items"], changed), ([], None, [], True))

    def test_unknown_loaded_bytes_keep_nothing(self):
        kept = [None, {"at": NOW - 60, "items": [[2, BELT, 1, 0, 0]]}]
        live = [box((4, RING, 1, 0, 0))] + [[]] * 9
        boxes, seen, new, changed = DM.merge(live, None, kept, NOW)
        self.assertEqual(boxes[0], [(4, RING, 1, 0, 0)])               # what the game has
        self.assertEqual(boxes[1], [(2, BELT, 1, 0, 0)])               # an empty one: as last seen
        self.assertFalse(changed)
        self.assertIsNone(new[0])

    def test_boxes_not_found_yet_are_all_as_last_seen(self):
        kept = [{"at": NOW - 60, "items": [[2, BELT, 1, 0, 0]]}]
        boxes, seen, _, changed = DM.merge(None, None, kept, NOW)
        self.assertEqual((boxes[0], seen[0], changed), ([(2, BELT, 1, 0, 0)], NOW - 60, False))

    def test_saved_again_only_when_changed_or_after_a_while(self):
        live, loaded = [box((4, RING, 1, 0, 0))] + [[]] * 9, [True] + [False] * 9
        _, _, kept, _ = DM.merge(live, loaded, [], NOW)
        self.assertFalse(DM.merge(live, loaded, kept, NOW + 30)[3])
        self.assertTrue(DM.merge(live, loaded, kept, NOW + DM.REFRESH)[3])
        moved = [box((9, RING, 1, 0, 0))] + [[]] * 9
        self.assertTrue(DM.merge(moved, loaded, kept, NOW + 30)[3])

    def test_the_setting_is_cleaned(self):
        dirty = [{"at": 5, "items": [[1, RING, 1, 0, 0], [99, 1, 1, 0, 0], [1, 2], "x", [2, 0, 1, 0, 0]]},
                 None, "junk", {"items": []}, {"at": "x", "items": []}] + [None] * 20
        self.assertEqual(DM.clean(dirty), [{"at": 5.0, "items": [[1, RING, 1, 0, 0]]}] + [None] * 4 + [None] * 5)
        self.assertEqual(DM.clean("nope"), [])

    def test_age_in_words(self):
        self.assertEqual(DM.age(NOW - 10, NOW), "just now")
        self.assertEqual(DM.age(NOW - 60, NOW), "1 minute ago")
        self.assertEqual(DM.age(NOW - 3 * 3600, NOW), "3 hours ago")
        self.assertEqual(DM.age(NOW - 2 * 86400 - 5, NOW), "2 days ago")


class LoadedBytes(unittest.TestCase):
    """bazaar.loaded_boxes: one byte per box, LOADED_BEFORE before the first box's holder."""

    def mem(self, raw):
        start = 0x5000 - BZ.BOXES_BEFORE_POST - BZ.LOADED_BEFORE
        return types.SimpleNamespace(read=lambda at, n: raw[at - start:at - start + n])

    def test_read(self):
        self.assertEqual(BZ.loaded_boxes(self.mem(bytes([1, 1, 1, 0, 0, 0, 0, 0, 0, 0])), 0x5000),
                         [True] * 3 + [False] * 7)

    def test_not_the_boxes(self):
        self.assertIsNone(BZ.loaded_boxes(self.mem(bytes([1, 2, 0, 0, 0, 0, 0, 0, 0, 0])), 0x5000))

    def test_yours_over_the_empty_look_alike(self):
        post = BZ.BazaarPost(types.SimpleNamespace(mem=object(), pid=None, label=lambda: "Hero"))
        post.holders = [1, 2]                        # 1: the game's empty look-alike; 2: yours, nothing in it yet
        real_boxes, real_loaded = BZ.read_boxes, BZ.loaded_boxes
        BZ.read_boxes = lambda mem, holder, full=False, si=False: [[]] * 10
        BZ.loaded_boxes = lambda mem, holder: [holder == 2] + [False] * 9
        self.addCleanup(setattr, BZ, "read_boxes", real_boxes)
        self.addCleanup(setattr, BZ, "loaded_boxes", real_loaded)
        boxes, loaded = post.boxes_state()
        self.assertEqual(loaded[0], True)


class Relocating(unittest.TestCase):
    def piece(self, slot=4, variant=(0, 0)):
        return E.Planned(3, RING, 1, E.BOX, bag_slot=40, box=1, box_slot=slot, variant=variant)

    def test_still_there(self):
        self.assertEqual(E.relocate(self.piece(), box((4, RING, 1, 0, 0), (8, RING, 1, 0, 0)), set()), 4)

    def test_moved_in_the_box(self):
        self.assertEqual(E.relocate(self.piece(), box((9, RING, 1, 0, 0)), set()), 9)

    def test_not_one_with_another_tarot(self):
        self.assertIsNone(E.relocate(self.piece(variant=(5, 5)), box((9, RING, 1, 0, 0)), set()))
        self.assertEqual(E.relocate(self.piece(variant=(5, 5)), box((9, RING, 1, 0, 0), (2, RING, 1, 5, 5)),
                                    set()), 2)

    def test_not_one_this_run_took(self):
        self.assertEqual(E.relocate(self.piece(), box((4, RING, 1, 0, 0), (6, RING, 1, 0, 0)), {(1, 4)}), 6)

    def test_gone(self):
        self.assertIsNone(E.relocate(self.piece(), box((4, BELT, 1, 0, 0)), set()))

    def test_planned_with_the_variant_found(self):
        p = E.plan([[3, RING, 999, 5, 5]], {}, {}, [[], box((4, RING, 1, 0, 0))])     # (another tarot: said)
        self.assertEqual((p[0].status, p[0].box, p[0].box_slot, p[0].variant), (E.BOX, 1, 4, (0, 0)))


class RunFromWhatWasSeen(unittest.TestCase):
    """equip.run with box_now: a piece planned from what was last seen is taken from where it is
    now, and one no longer in its box is skipped (the others go on)."""

    def run_it(self, live):
        steps, bag_, worn_ = [], {40: E.Piece(40, 9, 500)}, {3: 500}

        class G:
            def allow_items(self, items): pass
            def in_conversation(self): return False
            def _double_click_item(self, slot):
                steps.append(("on", slot))
                worn_[{40: 3, 0: 5}[slot]] = bag_[slot].instance

        class Inp:
            def allow_items(self, items): pass
            def list_names(self): return ["A", "B"]
            def depository_open(self): return not any(s == ("close",) for s in steps)
            def swap_in(self, box_, name, box_slot, bag_slot, item):
                steps.append(("swap", box_, box_slot))
                bag_[bag_slot] = E.Piece(bag_slot, item, 1000)
            def take_out(self, box_, name, box_slot, item):
                steps.append(("take", box_, box_slot))
                bag_[0] = E.Piece(0, item, 1001)
            def prepare(self, names, indices=None): return True
            def close_depository(self):
                steps.append(("close",))
                return True

        planned = [E.Planned(3, RING, 1, E.BOX, bag_slot=40, box=1, box_slot=4, variant=(0, 0)),
                   E.Planned(5, BELT, 2, E.BOX, bag_slot=None, box=0, box_slot=5, variant=(0, 0))]
        report = E.run(G(), Inp(), planned, lambda: worn_, lambda: dict(bag_), ["A", "B"],
                       box_now=lambda b: live[b])
        return steps, report

    def test_taken_from_where_it_is_now(self):
        steps, report = self.run_it([box((5, BELT, 1, 0, 0)), box((12, RING, 1, 0, 0))])
        self.assertIn(("swap", 1, 12), steps)
        self.assertIn(("take", 0, 5), steps)
        self.assertEqual([why for _, why in report], [None, None])

    def test_gone_is_skipped_and_said(self):
        steps, report = self.run_it([box((5, BELT, 1, 0, 0)), []])
        self.assertNotIn("swap", [s[0] for s in steps])
        self.assertIn(("take", 0, 5), steps)                       # the other still taken out
        why = dict((p.item, w) for p, w in report)
        self.assertIn("not in box B any more", why[RING])
        self.assertIsNone(why[BELT])


class FakeDepository:
    """The Item Depository for equip.setup: `flags` the boxes the game has; opening one loads it
    (unless it is in `stuck`); `refuse`: a box whose opening is refused (Forbidden)."""

    def __init__(self, flags, open_=True, stuck=(), refuse=None):
        self.flags, self.open, self.stuck, self.refuse = list(flags), open_, set(stuck), refuse
        self.steps = []

    def depository_open(self):
        return self.open

    def open_box_at(self, i):
        from imagine_overlay import safety as S
        if i == self.refuse:
            raise S.Forbidden("that control is in an inventory window: not clicking it")
        self.steps.append(("open", i))
        if i not in self.stuck:
            self.flags[i] = True

    def close_open_box(self):
        self.steps.append(("close",))
        return True

    def close_depository(self):
        self.steps.append(("close all",))
        self.open = False
        return True

    def loaded(self):
        return list(self.flags)


class Setup(unittest.TestCase):
    """equip.setup: every box the game hasn't loaded opened once and closed again."""

    def setUp(self):
        for name, value in (("SETUP_OPEN_WAIT", 0.05), ("CLOSE_WAIT", 0.05)):
            old = getattr(E, name)
            setattr(E, name, value)
            self.addCleanup(setattr, E, name, old)

    def test_only_the_boxes_not_loaded_in_order(self):
        d = FakeDepository([True, False, True] + [False] * 7)
        said = []
        count, failed = E.setup(d, d.loaded, said.append)
        self.assertEqual((count, failed), (10, []))
        self.assertEqual([s for s in d.steps if s[0] == "open"], [("open", i) for i in [1] + list(range(3, 10))])
        self.assertEqual(d.steps[:2], [("open", 1), ("close",)])        # each closed again (Close)
        self.assertEqual(d.steps[-1], ("close all",))                  # the depository at the end
        self.assertEqual(d.steps.count(("close all",)), 1)
        self.assertEqual((said[0].kind, said[0].title, said[0].count, said[0].total),
                         (E.RUNNING, "Setup · box 2 of 10", 2, 10))

    def test_all_loaded_already(self):
        d = FakeDepository([True] * 10)
        self.assertEqual(E.setup(d, d.loaded), (10, []))
        self.assertEqual(d.steps, [])

    def test_a_box_that_doesnt_open_is_said_and_the_rest_go_on(self):
        d = FakeDepository([False] * 10, stuck={4})
        count, failed = E.setup(d, d.loaded)
        self.assertEqual((count, failed), (9, [(4, "it didn't open")]))
        self.assertIn(("open", 9), d.steps)

    def test_a_refusal_stops_the_rest(self):
        d = FakeDepository([False] * 10, refuse=2)
        count, failed = E.setup(d, d.loaded)
        self.assertEqual(count, 2)
        self.assertEqual([b for b, _ in failed], list(range(2, 10)))
        self.assertNotIn(("open", 3), d.steps)

    def test_cancelled(self):
        d = FakeDepository([False] * 10)
        stop = {"now": False}

        def said(text):
            if "box 3" in str(text):
                stop["now"] = True
        count, failed = E.setup(d, d.loaded, said, lambda: stop["now"])
        self.assertLess(count, 10)
        self.assertTrue(all(why == "cancelled" for _, why in failed))

    def test_the_depository_not_opened(self):
        d = FakeDepository([False] * 10, open_=False)
        said = []
        self.assertEqual(E.setup(d, d.loaded, said.append), (0, [(None, "the item depository wasn't opened")]))
        self.assertEqual((said[0].kind, said[0].title), (E.NEEDS, "Open the Item Depository"))
        self.assertIn("Remote Item Depository skill", said[0].detail)
        self.assertEqual(d.steps, [])

    def test_loaded_bytes_unknown(self):
        d = FakeDepository([False] * 10)
        self.assertEqual(E.setup(d, lambda: None), (0, [(None, "can't tell which boxes the game has")]))
        self.assertEqual(d.steps, [])


class OpenBoxAt(unittest.TestCase):
    """safety.EquipInput.open_box_at: the row by its position, then Open; nothing else. The list's
    left button says Open (greyed out until a row is picked) or Close (the picked row's box is
    open: reported, box 10 skipped because box 9 stayed open and the click on its row didn't take)."""

    def inp(self, rows=10, left=("Open",), boxes_open=False):
        from imagine_overlay import safety as S
        self.S = S
        self.addCleanup(setattr, S, "OPEN_WAIT", S.OPEN_WAIT)
        S.OPEN_WAIT = 0.05
        clicks = self.clicks = []
        ys = [300 + 36 * k for k in range(rows)]
        rows_ = [1000 + k for k in reversed(range(rows))]          # (not in screen order)
        state = {"left": list(left), "boxes": [7000] if boxes_open else []}
        LEFT, CLOSE_ALL, RENT = 2000, 2001, 2002

        class Reads:
            def children(self, o):
                return rows_ + [LEFT, RENT, CLOSE_ALL] if o == 500 else []

            def shown(self, o):
                return True

        class Gui:
            def describe(self, o):
                cls = S.BOX_ROW_CLASS if 1000 <= o < 1100 else S.BOX_BUTTON_CLASS if o >= 2000 else 1
                greyed = o == LEFT and state["left"][0] == "Open (greyed)"
                return f"{o:#x} (class {cls:#x})" + (" (greyed out)" if greyed else "")

            def geometry(self, o):
                return (10, ys[o - 1000] if 1000 <= o < 1100 else 0, 312, 36), None

        def caption(b):
            return {LEFT: state["left"][0].replace(" (greyed)", ""), RENT: "Rent", CLOSE_ALL: "Close All"}[b]

        def click(c):
            clicks.append(c)
            if c == LEFT and state["left"][0] == "Close":                # (Close: the box shuts)
                state["boxes"] = []
            if len(state["left"]) > 1:                                   # (the next look's caption)
                state["left"].pop(0)

        inp = S.EquipInput.__new__(S.EquipInput)
        inp._g, inp._gui = types.SimpleNamespace(reads=Reads()), Gui()
        inp._shown_windows = lambda cls, fresh=False: [500] if cls == S.BOX_LIST_CLASS else list(state["boxes"])
        inp._inventories = lambda: []
        inp.arrange = lambda w, also=(): None
        inp._click = click
        inp._caption = caption
        inp.depository_open = lambda: True
        self.LEFT, self.CLOSE_ALL, self.RENT = LEFT, CLOSE_ALL, RENT
        return inp

    def test_the_row_then_open(self):
        self.inp().open_box_at(3)
        self.assertEqual(self.clicks, [1003, 2000])

    def test_not_with_another_number_of_rows(self):
        inp = self.inp(rows=9)
        with self.assertRaises(self.S.Stop):
            inp.open_box_at(3)
        self.assertEqual(self.clicks, [])

    def test_a_greyed_out_open_isnt_clicked(self):
        inp = self.inp(left=("Open (greyed)",))
        with self.assertRaises(self.S.Stop):
            inp.open_box_at(0)
        self.assertEqual(self.clicks, [1000, 1000])                  # (the row twice, never Open)

    def test_another_box_still_open_is_closed_by_close_then_the_row_again(self):
        # the row's click didn't take: Close (box 9's), then the row again, then Open
        inp = self.inp(left=("Close", "Close", "Open", "Open"), boxes_open=True)
        inp.open_box_at(9)
        self.assertEqual(self.clicks, [1009, self.LEFT, 1009, self.LEFT])
        self.assertNotIn(self.RENT, self.clicks)

    def test_never_rent_extend_or_search(self):
        inp = self.inp()
        for caption in ("Rent", "Extend", "Search", "Open All"):
            with self.assertRaises(self.S.Forbidden):
                inp._list_button(500, caption)

    def test_close_open_box_by_the_lists_close_not_its_x(self):
        inp = self.inp(left=("Close",), boxes_open=True)
        inp._close_window = lambda w: self.fail("a box window's × clicked")
        self.assertTrue(inp.close_open_box())
        self.assertEqual(self.clicks, [self.LEFT])
        self.assertTrue(inp.close_open_box())                        # (none open: nothing clicked)
        self.assertEqual(self.clicks, [self.LEFT])

    def test_a_close_button_showing_a_moment_later_is_waited_for(self):
        """(2026-12-06: "the Item Depository List's Close button isn't there" right after the
        boxes were placed; it showed a moment later.)"""
        import time
        inp = self.inp(left=("Close",), boxes_open=True)
        shown_at = time.monotonic() + 0.3
        caption = inp._caption
        inp._caption = lambda b: "Open" if b == self.LEFT and time.monotonic() < shown_at else caption(b)
        self.assertTrue(inp.close_open_box())
        self.assertEqual(self.clicks, [self.LEFT])

    def test_a_close_button_that_never_shows_stops_it(self):
        inp = self.inp(left=("Open",), boxes_open=True)
        self.addCleanup(setattr, self.S, "LIST_BUTTON_WAIT", self.S.LIST_BUTTON_WAIT)
        self.S.LIST_BUTTON_WAIT = 0.1
        with self.assertRaises(self.S.Stop):
            inp.close_open_box()
        self.assertEqual(self.clicks, [])                            # (nothing clicked)

    def test_a_box_over_the_lists_buttons_is_moved_off_first(self):
        # (reported: a box's window opened over the list's Close button)
        inp = self.inp(left=("Close",), boxes_open=True)
        moved = []
        inp.arrange = lambda w, also=(): moved.append((w, len(self.clicks)))
        self.assertTrue(inp.close_open_box())
        self.assertIn((7000, 0), moved)                              # (the box moved before the click)
        self.assertIn((500, 0), moved)                               # (the list kept clear of the inventory)
        self.assertTrue(inp.list_needed)
        self.assertEqual(self.clicks, [self.LEFT])

    def test_close_all(self):
        inp = self.inp(boxes_open=True)

        def click(c):
            self.clicks.append(c)
            inp._shown_windows = lambda cls, fresh=False: []         # (Close All: everything shut)
        inp._click = click
        inp.depository_open = lambda: False
        self.assertTrue(inp.close_depository())
        self.assertEqual(self.clicks, [self.CLOSE_ALL])

    def test_not_a_box_that_isnt_there(self):
        inp = self.inp()
        with self.assertRaises(self.S.Forbidden):
            inp.open_box_at(10)
        self.assertEqual(self.clicks, [])


class SetupButton(unittest.TestCase):
    """The gear sets bar's Setup shows while nothing of the depository is remembered yet."""

    def page(self, seen):
        from imagine_overlay.equip_page import GearPage
        page = GearPage.__new__(GearPage)
        page.app = types.SimpleNamespace(char_settings=lambda name: {"depository_seen": seen})
        return page

    def test_shown_until_every_box_is_remembered(self):
        client = types.SimpleNamespace(name="Hero", pid=1)
        seen = {"at": 1.0, "items": []}
        self.assertTrue(self.page([]).needs_setup(client))
        self.assertTrue(self.page([None] * 10).needs_setup(client))
        self.assertTrue(self.page([seen] * 3 + [None] * 7).needs_setup(client))     # (3 opened by hand)
        self.assertTrue(self.page([seen] * 3).needs_setup(client))
        self.assertFalse(self.page([seen] * 10).needs_setup(client))
        self.assertFalse(self.page([]).needs_setup(types.SimpleNamespace(name=None, pid=1)))
        self.assertFalse(self.page([]).needs_setup(None))


class DebugReport(unittest.TestCase):
    def test_box_contents_left_out(self):
        settings = {"characters": {"Hero": {"depository_seen": [{"at": 5.0, "items": [[1, RING, 3, 0, 0]]}, None],
                                            "other": 1}}}
        text = debug.without_box_contents(json.dumps(settings))
        self.assertNotIn(str(RING), text)
        got = json.loads(text)["characters"]["Hero"]
        self.assertEqual(got["depository_seen"], ["seen (left out)", None])
        self.assertEqual(got["other"], 1)
        self.assertEqual(debug.without_box_contents("not json {"), "not json {")


if __name__ == "__main__":
    unittest.main()

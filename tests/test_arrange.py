"""Overlay places: never saved against a minimized game window (reported through Wine: the
overlays dragged then were 32000 pixels off, "under the game"), and Arrange overlays (arrange.py),
which moves them in a window of the app's own."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import copy
import tkinter as tk
import types
import unittest

from imagine_overlay import app as A, arrange as AR, theme as T
from imagine_overlay.buffs.overlay import BuffOverlay
from imagine_overlay.overlays import floating as FL, placing as PL

MINIMIZED = (-32000, -32000, 0, 0)


class Placing(unittest.TestCase):
    def test_a_minimized_window_isnt_placed_against(self):
        self.assertFalse(PL.usable(MINIMIZED))
        self.assertFalse(PL.usable((0, 0, 0, 0)))
        self.assertTrue(PL.usable((-1920, 0, 1280, 960)))           # (on the left monitor)

    def test_places_from_a_minimized_window_are_dropped(self):
        self.assertIsNone(PL.sane([32776, 32338]))                 # (what the report's settings had)
        self.assertIsNone(PL.sane([]))
        self.assertEqual(PL.sane([-276, 40]), (-276, 40))
        self.assertEqual(A._clean("buff_position", [32776, 32338]), [])
        self.assertEqual(A._clean("teleport_window_position", [32997, 32224]), [])
        self.assertEqual(A._clean("bar_position", [12, -260]), [12, -260])
        self.assertEqual(A._clean("gear_sets_position", [1.5, 2]), [])

    def test_there_and_back(self):
        for x in (10, 900):                                         # left half, right half
            offset = PL.list_offset(x, 50, 260, 1280)
            self.assertEqual(PL.list_xy(offset, 1280), (x, 50))
        self.assertLess(PL.list_offset(900, 50, 260, 1280)[0], 0)   # (kept to the right edge)
        for anchor in ((0.5, 1.0), (0.0, 0.5), (0.5, 0.0)):
            offset = PL.anchored_offset(anchor, 300, 200, 120, 40, 1280, 960)
            self.assertEqual(PL.anchored_xy(anchor, offset, 120, 40, 1280, 960), (300, 200))


class Fixture(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        T.setup(self.root)
        self.addCleanup(self.root.destroy)
        self.s = s = copy.deepcopy(A.CHARACTER_DEFAULTS)
        s.update(buff_watch_you=[101, 102], party_enabled=True, party_beside=False)
        blank = tk.PhotoImage(master=self.root, width=1, height=1)
        self.saved = []
        self.app = types.SimpleNamespace(
            root=self.root, current="Hero", settings=copy.deepcopy(A.GLOBAL_DEFAULTS), arranger=None,
            char_settings=lambda n: s, status_table=lambda: {}, is_debuff=lambda sid: False,
            icon_for=lambda *a, **k: blank, skill_icon=lambda *a, **k: blank, item_icon=lambda *a, **k: None,
            durations=types.SimpleNamespace(full=lambda sid: 600, observe=lambda *a: None, flush=lambda **k: None),
            save_settings=lambda: self.saved.append(True), unlock_changed=lambda ov: None)
        self.client = types.SimpleNamespace(name="Hero", pid=0, hwnd=0, label=lambda: "Hero",
                                            status_table=lambda: {})
        self.ov = BuffOverlay(self.app, self.client)
        self.addCleanup(self.ov.close)


class Dragging(Fixture):
    def test_a_drag_ending_on_a_minimized_game_keeps_the_old_place(self):
        self.addCleanup(setattr, FL, "client_origin_and_size", FL.client_origin_and_size)
        FL.client_origin_and_size = lambda hwnd: MINIMIZED
        bar = self.ov.bar
        bar.drag, bar.dragged_to = (5, 5), (776, 338)
        bar._drag_end(None)
        self.assertEqual(self.s["bar_position"], [])
        self.assertEqual(self.saved, [])
        FL.client_origin_and_size = lambda hwnd: (100, 50, 1280, 960)
        bar.drag = (5, 5)
        bar._drag_end(None)
        self.assertTrue(all(abs(v) < PL.MOST for v in self.s["bar_position"]))
        self.assertEqual(self.saved, [True])

    def test_a_saved_place_from_a_minimized_game_is_the_usual_one(self):
        self.s["bar_position"] = [32776, 32338]
        self.assertEqual(self.ov.bar._offset(), self.ov.bar.default)
        self.s["buff_position"] = [32776, 32338]
        self.assertEqual(self.ov._offset(), self.ov.default_offset())


class Arranging(Fixture):
    def arranger(self):
        self.ov.game_size = (1000, 800)
        a = AR.Arranger(self.app, self.ov)
        self.addCleanup(lambda: a.top.winfo_exists() and a.close())
        return a

    def test_every_enabled_overlay_is_there(self):
        a = self.arranger()
        self.assertEqual(a.size, (1000, 800))
        keys = {p.key for p in a.pieces}
        self.assertTrue({AR.LIST, "bar_position", "target_position", "party_position"} <= keys)
        self.assertFalse(self.ov.unlocked)                    # (drawn as unlocked, left locked)
        for p in a.pieces:
            self.assertTrue(0 <= p.x <= 1000 - p.w and 0 <= p.y <= 800 - p.h, p.name)

    def test_off_and_tied_overlays_arent(self):
        self.s["target_enabled"] = False
        self.s["party_beside"] = True                         # (goes where the game's party list is)
        keys = {p.key for p in self.arranger().pieces}
        self.assertNotIn("target_position", keys)
        self.assertNotIn("party_position", keys)

    def test_saved_where_they_were_put(self):
        a = self.arranger()
        bar = next(p for p in a.pieces if p.key == "bar_position")
        lst = next(p for p in a.pieces if p.key == AR.LIST)
        bar.x, bar.y = 100, 120
        lst.x, lst.y = 700, 30
        a.save()
        self.assertEqual(self.saved, [True])
        self.assertIsNone(self.app.arranger)
        cw, ch = 1000, 800
        self.assertEqual(PL.anchored_xy(self.ov.bar.anchor, self.s["bar_position"], bar.w, bar.h, cw, ch), (100, 120))
        self.assertLess(self.s["buff_position"][0], 0)        # (right half: from the right edge)
        self.assertEqual(PL.list_xy(self.s["buff_position"], cw), (700, 30))

    def test_kept_on_the_game_window_and_the_usual_places(self):
        a = self.arranger()
        p = a.pieces[0]
        p.x, p.y = 5000, -300
        a._clamp(p)
        self.assertEqual((p.x, p.y), (1000 - p.w, 0))
        a.usual_places()
        bar = next(q for q in a.pieces if q.key == "bar_position")
        self.assertEqual((bar.x, bar.y), AR.default_of(self.ov, bar.key, bar.part, bar.w, bar.h, a.size))

    def test_cancel_saves_nothing(self):
        a = self.arranger()
        a.pieces[0].x = 3
        a.close()
        self.assertEqual(self.saved, [])
        self.assertEqual(self.s["buff_position"], [])

    def test_no_game_window_seen_yet(self):
        self.ov.game_size = None
        self.assertEqual(AR.game_size(self.ov), (AR.FALLBACK_SIZE, False))


class Guards(unittest.TestCase):
    def test_an_unchanged_guard_leaves_the_widget_alone(self):
        from tkinter import ttk
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        b = ttk.Button(root, text="x")
        calls = []
        real = b.state
        b.state = lambda *a: calls.append(a) or real(*a)
        T._apply_guard(b, lambda: "Not yet")
        T._apply_guard(b, lambda: "Not" + " yet")              # (an equal reason, another string)
        self.assertEqual(len(calls), 1)
        T._apply_guard(b, lambda: None)
        self.assertEqual(len(calls), 2)
        self.assertFalse(b.instate(["disabled"]))


if __name__ == "__main__":
    unittest.main()

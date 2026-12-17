"""Stack counts (Grit, the Kajas...) on the rotation bar and the buff list."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import os
import tempfile
import tkinter as tk
import types
import unittest

from imagine_overlay.buffs import bar as BAR
from imagine_overlay.buffs import presets as P
from imagine_overlay.buffs import status as B


class StacksOf(unittest.TestCase):
    def test_a_single_buff_its_own_count(self):
        self.assertEqual(B.stacks_of(7, {7: 5}), 5)
        self.assertEqual(B.stacks_of(7, {"7": 3}), 3)           # (keys as text too)
        self.assertEqual(B.stacks_of(7, {7: 0}), 1)
        self.assertEqual(B.stacks_of(7, {7: None}), 1)
        self.assertEqual(B.stacks_of(7, {}), 1)

    def test_the_kajas_the_lowest_of_the_four(self):
        self.assertEqual(B.stacks_of(P.KAJAS, {71: 4, 72: 2, 73: 3, 74: 4}), 2)
        self.assertEqual(B.stacks_of(P.KAJAS, {71: 4, 81: 1, 72: 4, 73: 4, 74: 4}), 4)   # a slot's best
        self.assertEqual(B.stacks_of(P.KAJAS, {71: 4, 72: 4, 73: 4}), 1)                 # one is off

    def test_any_version_the_one_on(self):
        self.assertEqual(B.stacks_of(P.MOMENTUM, {7013: 3}), 3)


class TrackerRows(unittest.TestCase):
    def setUp(self):
        self.old = B.DURATIONS_PATH
        B.DURATIONS_PATH = os.path.join(tempfile.mkdtemp(), "durations.json")
        self.t = B.Tracker(B.Durations())
        self.table = B.add_bundles({i: B.Status(i, f"S{i}", "", 0, 1) for i in (71, 72, 73, 74, 160, 600)})

    def tearDown(self):
        B.DURATIONS_PATH = self.old

    def test_rows_carry_the_count(self):
        fx = {160: 7, 600: 1, 71: 3, 72: 2, 73: 2, 74: 3}
        left = {160: 30.0, 600: None, 71: 50.0, 72: 50.0, 73: 50.0, 74: 50.0}
        rows = {r.sid: r for r in self.t.update(fx, left, [160, 600, P.KAJAS, 114], self.table, 300, 60)[0]}
        self.assertEqual(rows[160].stacks, 7)
        self.assertEqual(rows[600].stacks, 1)
        self.assertEqual(rows[P.KAJAS].stacks, 2)
        self.assertEqual((rows[114].state, rows[114].stacks), ("missing", 1))


class Drawing(unittest.TestCase):
    def test_the_bar_draws_counts_of_two_or_more(self):
        texts = []
        stub = types.SimpleNamespace(
            _dims=lambda: (32, None, 50, 40), limits=lambda sid, full: (5, 10, False),
            icon=lambda *a, **k: None, text=lambda c, x, y, t, *a, **k: texts.append(t), skill_items=[],
            rows=[("you", [B.Row(1, "Grit", 20.0, 30.0, "ok", 4), B.Row(2, "One", 20.0, 30.0, "ok", 1),
                           B.Row(3, "Off", None, 30.0, "missing", 5)])])
        canvas = types.SimpleNamespace(create_rectangle=lambda *a, **k: None)
        BAR.RotationBar.paint(stub, canvas, 200, 60)
        self.assertEqual(texts, ["4"])

    def test_the_list_draws_counts_of_two_or_more(self):
        from imagine_overlay import app as A
        from imagine_overlay import theme as T
        from imagine_overlay.buffs import overlay as OV
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        s = dict(A.CHARACTER_DEFAULTS)
        o = OV.BuffOverlay.__new__(OV.BuffOverlay)
        o.app = types.SimpleNamespace(root=root, icon_for=lambda sid, size: "", is_debuff=lambda sid: False)
        o.client = types.SimpleNamespace(label=lambda: "Hero", hwnd=0)
        o.fonts, o.fitted, o.panel, o.floating, o.unlocked, o.visible = {}, {}, None, (), False, True
        o.init_buttons()
        o.switches, o.hits = [], []
        o.settings = lambda: s
        o.top = tk.Toplevel(root)
        o.top.withdraw()
        o.canvas = T.ReusingCanvas(o.top, width=200, height=20)
        o.sections = [("you", "Hero", [B.Row(1, "Grit", 20.0, 30.0, "ok", 6), B.Row(2, "Doping", 200.0, 600.0, "ok"),
                                       B.Row(3, "Ward", None, None, "untimed", 2)])]
        o.draw()
        shown = [o.canvas.itemcget(i, "text") for i in o.canvas.find_all() if o.canvas.type(i) == "text"
                 and o.canvas.itemcget(i, "state") != "hidden"]
        self.assertEqual(shown.count("6"), 6)        # five dark edges and the count
        self.assertEqual(shown.count("2"), 6)
        self.assertNotIn("1", shown)


if __name__ == "__main__":
    unittest.main()

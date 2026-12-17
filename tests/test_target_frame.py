"""The target frame, as a slim bar (overlays/frames.py), and its fast cast loop (app.py)."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import copy
import time
import tkinter as tk
import types
import unittest

from imagine_overlay import app as A, enemy_casts as E, theme as T
from imagine_overlay.overlays import frames as F
from imagine_overlay.world import Unit


class SlimTarget(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        T.setup(self.root)
        self.addCleanup(self.root.destroy)
        self.s = copy.deepcopy(A.CHARACTER_DEFAULTS)
        blank = tk.PhotoImage(master=self.root, width=1, height=1)
        from imagine_overlay import affinities as AF
        found = [AF.Affinity(7, 0, 1002), AF.Affinity(6, -50, 0)]
        app = types.SimpleNamespace(root=self.root, is_debuff=lambda sid: False, status_table=lambda: {},
                                    icon_for=lambda *a, **k: blank,
                                    affinities=types.SimpleNamespace(of=lambda client, dtype: found))
        client = types.SimpleNamespace(hwnd=1, label=lambda: "Hero", name="Hero")
        self.overlay = types.SimpleNamespace(app=app, client=client, settings=lambda: self.s, unlocked=False,
                                             watch_focus=lambda w: None, panel_is=lambda kind: False)
        self.frame = F.TargetFrame(self.overlay)
        self.addCleanup(self.frame.close)
        self.frame.unit = Unit(1, "Jack Frost", hp=3400, max_hp=5000, effects={}, left={}, demon_type=0)
        self.canvas = T.ReusingCanvas(self.root)

    def texts(self):
        c = self.canvas
        return [c.itemcget(i, "text") for i in c.find_all()
                if c.type(i) == "text" and c.itemcget(i, "state") != "hidden"]

    def test_no_header_the_name_percent_and_hp_numbers(self):
        self.assertFalse(self.frame.header)
        self.frame.render(self.canvas)
        texts = self.texts()
        for text in ("Jack Frost", "68%", "3,400 / 5,000", "↩ICE"):
            self.assertIn(text, texts)
        self.assertIn("gear", self.frame.zones)                  # the gear, on the first line

    def test_the_cast_line_says_what_and_when(self):
        cast = E.Cast(E.Skill(1, "Bufudyne", "Ice", 150), time.monotonic() - 1.0, 2.5, False, True, 820)
        self.frame.cast = cast
        self.assertAlmostEqual(self.frame.cast_left(), 1.5, delta=0.1)
        self.frame.render(self.canvas)
        texts = self.texts()
        self.assertIn("▶ Bufudyne (Ice ×150) → you", texts)
        self.assertTrue(any(t.startswith("~820") and t.endswith("s") for t in texts), texts)
        unknown = E.Cast(E.Skill(1, "Agi", None, None), time.monotonic(), None, False, False, None)
        self.frame.cast = unknown
        self.assertIsNone(self.frame.cast_left())             # its time isn't learned: no seconds
        landing = E.Cast(E.Skill(1, "Agi", None, None), time.monotonic(), 2.0, True, False, None)
        self.frame.cast = landing
        self.assertEqual(self.frame.cast_left(), 0.0)

    def test_show_debuffs_off_leaves_out_every_debuff(self):
        self.overlay.app.is_debuff = lambda sid: sid in (20, 21)
        self.s["buff_watch_target"] = [21]                    # (watched too: still left out)
        self.frame.unit = Unit(1, "Jack Frost", hp=1, max_hp=2, effects={10: 1, 20: 1, 21: 1},
                               left={10: 30, 20: 30, 21: 30}, demon_type=0)
        self.assertEqual(sorted(e[0] for e in self.frame._effects()), [10, 20, 21])
        self.s["target_debuffs"] = False
        self.assertEqual([e[0] for e in self.frame._effects()], [10])

    def test_the_cast_makes_it_taller(self):
        w, h = self.frame.size()
        self.frame.cast = E.Cast(E.Skill(1, "Bufudyne", "Ice", 150), time.monotonic(), 2.5, False, True, None)
        self.assertGreater(self.frame.size()[1], h)

    def test_every_style_draws_with_and_without_a_cast(self):
        cast = E.Cast(E.Skill(1, "Bufudyne", "Ice", 150), time.monotonic() - 1.0, 2.5, False, True, 820)
        heights = {}
        for style in A.CHOICES["target_style"]:
            self.s["target_style"] = style
            for c in (None, cast):
                self.frame.cast = c
                w, h = self.frame.render(self.canvas)
                self.assertIn("Jack Frost", self.texts(), style)
                if c:
                    self.assertTrue(any(t.startswith("▶ Bufudyne") for t in self.texts()), style)
                heights[style, c is not None] = h
        for style in A.CHOICES["target_style"]:
            self.assertGreater(heights[style, True], heights[style, False], style)   # the cast's line

    def test_minimal_has_no_hp_numbers_and_a_red_edge_while_aimed_at_you(self):
        self.s["target_style"] = "minimal"
        self.frame.render(self.canvas)
        self.assertNotIn("3,400 / 5,000", self.texts())


class FastCastLoop(unittest.TestCase):
    def test_a_new_target_at_once_and_casts_between_reads(self):
        calls = []
        frame = types.SimpleNamespace(
            unit=Unit(5, "Old", effects={}), cast=None, enabled=lambda: True,
            read=lambda: calls.append("read"), show=lambda fresh=True: calls.append(("show", fresh)),
            update_cast=lambda: calls.append("cast"))
        ov = types.SimpleNamespace(target=frame, game_shown=lambda: True, talking=False, mixing=lambda: False)
        target = {"eid": 9}
        client = types.SimpleNamespace(name="Hero", buffs=ov,
                                       reads=types.SimpleNamespace(target=lambda: target["eid"]))
        app = types.SimpleNamespace(closing=False, clients={1: client}, allowed=lambda n: True,
                                    root=types.SimpleNamespace(after=lambda ms, f: calls.append(("after", ms))),
                                    _cast_tick=None, overlays_hidden=lambda: False)
        A.App._cast_tick(app)
        self.assertEqual(calls[:2], ["read", ("show", True)])      # 9 isn't 5: read now
        calls.clear()
        target["eid"] = 5
        frame.cast = object()                                      # casting: drawn from this read
        A.App._cast_tick(app)
        self.assertEqual(calls[:2], ["cast", ("show", False)])
        self.assertEqual(calls[-1], ("after", A.REFRESH.get("cast_ms")))


if __name__ == "__main__":
    unittest.main()

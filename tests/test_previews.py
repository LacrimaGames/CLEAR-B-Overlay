"""The Overlays tab's previews (previews.py): each overlay drawn with made-up buffs."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import copy
import tkinter as tk
import types
import unittest

from imagine_overlay import app as A, previews as PV, theme as T


class Previews(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        T.setup(self.root)
        self.addCleanup(self.root.destroy)
        s = copy.deepcopy(A.CHARACTER_DEFAULTS)
        s.update(buff_watch_you=[101, 102, 103, 104, 105, 106, 107, 108], buff_watch_party=[201, 202],
                 buff_watch_target=[301, 302], buff_watch_partner=[], buffs_partner=False, party_enabled=True)
        self.s = s
        blank = tk.PhotoImage(master=self.root, width=1, height=1)
        learned = []
        self.app = types.SimpleNamespace(
            root=self.root, current="Hero", settings=copy.deepcopy(A.GLOBAL_DEFAULTS),
            char_settings=lambda n: s, status_table=lambda: {}, is_debuff=lambda sid: False,
            icon_for=lambda *a, **k: blank, skill_icon=lambda *a, **k: blank, item_icon=lambda *a, **k: None,
            durations=types.SimpleNamespace(full=lambda sid: 600, observe=lambda *a: learned.append(a),
                                            flush=lambda **k: None),
            save_settings=lambda: None)
        self.learned = learned
        self.pv = PV.Previews(self.app)
        self.addCleanup(lambda: self.pv.overlay and self.pv.overlay.close())
        self.canvas = T.ReusingCanvas(self.root, width=10, height=10)

    def texts(self):
        return [self.canvas.itemcget(i, "text") for i in self.canvas.find_all()
                if self.canvas.type(i) == "text" and self.canvas.itemcget(i, "state") != "hidden"]

    def test_every_overlay_draws(self):
        for kind in PV.KINDS:
            self.pv.draw(kind, self.canvas)
            self.assertGreater(int(self.canvas.cget("width")), 50, kind)
        self.assertEqual(self.learned, [])                 # made-up times teach the app nothing

    def test_an_overlay_that_is_off_says_so(self):
        self.s["target_enabled"] = False
        self.pv.draw("target", self.canvas)
        self.assertIn(PV.OFF["target"], self.texts())

    def test_no_character_no_preview(self):
        self.app.current = None
        self.pv.draw("list", self.canvas)
        self.assertIn("Pick a character on the left.", self.texts())

    def test_the_made_up_times_show_every_state(self):
        effects, left = PV.made_up_times(list(range(1, 9)), self.s)
        self.assertEqual(len(effects), 6)                  # two are off (a reminder, and not)
        self.assertEqual(sorted(set(range(1, 9)) - set(effects)), [PV.REMINDER_AT + 1, PV.NOT_REMINDER_AT + 1])
        self.assertIn(None, left.values())                 # one without a timer
        self.assertTrue(any(v is not None and v <= self.s["buff_critical_seconds"] for v in left.values()))

    def test_the_party_preview_follows_its_settings(self):
        self.s["party_beside"] = True
        self.pv.draw("party", self.canvas)
        self.assertTrue(self.canvas.find_withtag("mock"))  # the game's rows, as stand-ins
        self.s["party_focus_hp"] = True
        self.pv.draw("party", self.canvas)
        self.assertIn("3,226", self.texts())
        self.s["party_beside"] = False
        self.pv.draw("party", self.canvas)
        self.assertFalse(self.canvas.find_withtag("mock"))
        self.assertIn("Ally", self.texts())

    def test_examples_of_every_state_even_with_little_watched(self):
        self.s["buff_watch_party"] = []
        s = self.pv.settings_for("party")
        self.assertGreaterEqual(len(s["buff_watch_party"]), PV.EXAMPLES)
        self.assertIn(s["buff_watch_party"][PV.REMINDER_AT], s["buff_show_off"])          # off, a reminder
        self.assertNotIn(s["buff_watch_party"][PV.NOT_REMINDER_AT], s["buff_show_off"])   # off, not one
        self.assertEqual(self.s["buff_watch_party"], [])          # the real settings are untouched

    def test_the_examples_go_where_the_preview_shows_them(self):
        you = self.s["buff_watch_you"]
        self.assertEqual(self.pv.settings_for("bar")["buff_place"][str(you[0])], "bar")
        self.assertEqual(self.pv.settings_for("list")["buff_place"][str(you[0])], "list")
        self.assertNotIn(str(you[0]), self.s["buff_place"])

    def test_pointing_at_an_icon_shows_its_tooltip(self):
        shown = []
        self.pv.draw("target", self.canvas)
        self.pv.tooltip.show = lambda text: shown.append(text)
        hit = self.pv.overlay.target.hits[0]
        self.pv.hover("target", hit[0] + 3, hit[1] + 3)
        self.assertEqual(len(shown), 1)
        self.pv.hover("target", -50, -50)
        self.assertEqual(len(shown), 1)

    def test_names_on_the_target_and_party(self):
        self.s.update(target_names=True, party_names=True, party_beside=False)
        self.app.status_table = lambda: {301: types.SimpleNamespace(name="Some Debuff", description="")}
        self.pv.draw("target", self.canvas)
        self.assertIn("Some Debuff", self.texts())
        self.pv.draw("party", self.canvas)
        self.assertIn("Ally", self.texts())


if __name__ == "__main__":
    unittest.main()

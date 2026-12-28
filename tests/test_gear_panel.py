"""The gear sets bar's ⚙ panel, end to end: Create quick set, renaming, icons, Overwrite, Delete,
with the Gear Swapper page's own set functions (sets_of, save_worn, delete_set) behind it; the
game's reads and the settings file are faked."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import copy
import tkinter as tk
import types
import unittest

from imagine_overlay import app as A, equip as E, equip_page as EP, theme as T
from imagine_overlay.buffs import overlay as OV
from imagine_overlay.overlays import floating as FL, gear_sets as GS


class Game:
    """What is worn (gear slot -> instance) and the bag."""

    def __init__(self):
        self.outfit = 1

    def read(self, client):
        base = self.outfit * 100
        worn = {0: base + 1, 1: base + 2, 2: base + 3}
        bag = {i: E.Piece(i, 5000 + base + i, base + 1 + i) for i in range(3)}
        return worn, bag, None, []


class Panel(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        T.setup(self.root)
        self.addCleanup(self.root.destroy)
        for mod in (FL, OV):
            self.addCleanup(setattr, mod, "client_origin_and_size", mod.client_origin_and_size)
            mod.client_origin_and_size = lambda hwnd: (-4000, -4000, 1000, 800)
        self.settings = {"characters": {"Hero": copy.deepcopy(A.CHARACTER_DEFAULTS)}}
        self.saves = []
        self.game = Game()
        app = types.SimpleNamespace(root=self.root, current="Hero", settings={"dashboard_theme": "x"},
                                    char_settings=lambda name: self.settings["characters"][name],
                                    save_settings=lambda: self.saves.append(copy.deepcopy(self.sets())),
                                    clients={})
        page = EP.GearPage.__new__(EP.GearPage)
        page.app, page.worn, page.mems, page.picked = app, {}, {}, 0
        page.running, page.running_set = None, None
        page._read = self.game.read
        page.show_sets = page.load = page.show_set = lambda: None
        app.gear = page
        self.app, self.page = app, page
        self.client = types.SimpleNamespace(hwnd=0, name="Hero", label=lambda: "Hero")
        self.overlay = types.SimpleNamespace(
            app=app, client=self.client, unlocked=False, settings=lambda: self.settings["characters"]["Hero"],
            watch_focus=lambda w: None, panel=None, typing=None,
            panel_is=lambda kind: self.overlay.panel is not None and self.overlay.panel.kind == kind,
            close_panel=lambda kind: None, take_focus=lambda w: None, give_back_focus=lambda: None,
            panel_closed=lambda: setattr(self.overlay, "panel", None))
        self.overlay.toggle_panel = lambda kind, by: None
        self.bar = GS.GearSetsBar(self.overlay)
        self.overlay.gear_sets = self.bar
        self.open()

    def open(self):
        gear = tk.Frame(self.root)
        self.panel = OV.QuickPanel(self.overlay, "gear_sets", gear)
        self.overlay.panel = self.panel
        self.panel.top.geometry("+-3000+-3000")              # (shown, as in the game: off screen)
        self.panel.top.deiconify()
        self.root.update()

    def sets(self):
        return self.settings["characters"]["Hero"]["gear_sets"]

    def names(self):
        return [s["name"] for s in self.sets()]

    # ---- the panel's widgets
    def widgets(self, cls):
        out, todo = [], [self.panel.body]
        while todo:
            w = todo.pop(0)
            if isinstance(w, cls):
                out.append(w)
            todo += w.winfo_children()
        return out

    def button(self, text):
        return next(b for b in self.widgets(tk.ttk.Button) if b.cget("text").startswith(text))

    def field(self):
        return self.widgets(tk.ttk.Entry)[0]

    def type_name(self, text):
        f = self.field()
        f.focus_force()
        f.delete(0, "end")
        f.insert(0, text)
        self.root.update()

    def icon(self, key):
        symbol = E.ICONS[key][0]
        label = next(l for l in self.widgets(tk.Label) if l.cget("text") == symbol)
        for handler in label.bind("<Button-1>").split("\n"):
            pass
        label.event_generate("<Button-1>")
        self.root.update()

    def said(self):
        return getattr(self.panel, "said", None)

    # ---- the tests
    def test_create_three(self):
        for _ in range(3):
            self.button("Save as New Set").invoke()
        self.assertEqual(self.names(), ["Set 1", "Set 2", "Set 3"])
        self.assertEqual(self.bar.picked, 2)                       # the new one is picked
        self.assertEqual(self.field().get(), "Set 3")

    def make(self, n=3):
        for i in range(n):
            self.game.outfit = i + 1
            self.button("Save as New Set").invoke()

    def test_rename_with_enter(self):
        self.make()
        self.type_name("Boss")
        self.field().event_generate("<Return>")
        self.assertEqual(self.names(), ["Set 1", "Set 2", "Boss"])

    def test_rename_then_an_icon(self):
        self.make()
        self.type_name("Farming")
        self.icon("xp")
        self.assertEqual((self.sets()[2]["name"], self.sets()[2]["icon"]), ("Farming", "xp"))
        self.assertEqual(self.field().get(), "Farming")

    def test_rename_then_overwrite(self):
        self.make()
        self.type_name("Boss")
        self.game.outfit = 9
        self.button("Overwrite").invoke()
        s = self.sets()[2]
        self.assertEqual(s["name"], "Boss")
        self.assertEqual([p[2] for p in s["pieces"]], [901, 902, 903])
        self.assertIn("Boss was updated with your current gear", self.said()[0])

    def test_rename_then_create(self):
        self.make(2)
        self.type_name("Boss")
        self.button("Save as New Set").invoke()
        self.assertEqual(self.names(), ["Set 1", "Boss", "Set 3"])
        self.assertEqual(self.field().get(), "Set 3")

    def test_rename_then_pick_another_on_the_bar(self):
        self.make()
        self.type_name("Boss")
        self.bar.picked = 0                                         # (a click on the bar)
        self.panel.refresh()
        self.assertEqual(self.names(), ["Set 1", "Set 2", "Boss"])
        self.assertEqual(self.field().get(), "Set 1")

    def test_rename_then_close_the_panel(self):
        self.make()
        self.type_name("Boss")
        self.panel.close()
        self.assertEqual(self.names(), ["Set 1", "Set 2", "Boss"])

    def test_an_empty_name_is_ignored(self):
        self.make()
        self.type_name("   ")
        self.field().event_generate("<Return>")
        self.assertEqual(self.names(), ["Set 1", "Set 2", "Set 3"])

    def test_delete_asks_first_then_deletes(self):
        self.make()
        self.bar.picked = 1
        self.panel.build()
        self.button("Delete Set").invoke()
        self.assertEqual(len(self.sets()), 3)                       # (asks)
        self.button("Confirm Delete").invoke()
        self.assertEqual(self.names(), ["Set 1", "Set 3"])
        self.assertEqual(self.field().get(), "Set 1")
        self.assertEqual(self.said()[0], "Deleted Set 2.")

    def test_delete_the_first_and_the_last(self):
        self.make()
        self.bar.picked = 0
        self.panel.build()
        self.button("Delete Set").invoke()
        self.button("Confirm Delete").invoke()
        self.assertEqual(self.names(), ["Set 2", "Set 3"])
        self.bar.picked = 1
        self.panel.build()
        self.button("Delete Set").invoke()
        self.button("Confirm Delete").invoke()
        self.assertEqual(self.names(), ["Set 2"])
        self.button("Delete Set").invoke()
        self.button("Confirm Delete").invoke()
        self.assertEqual(self.names(), [])
        self.button("Save as New Set")                             # (still there)

    def test_delete_a_set_while_its_name_is_typed(self):
        self.make()
        self.type_name("Boss")
        self.button("Delete Set").invoke()
        self.button("Confirm Delete").invoke()
        self.assertEqual(self.names(), ["Set 1", "Set 2"])         # (no "Boss" left over elsewhere)

    def test_overwrite_after_a_delete_hits_the_picked_set(self):
        self.make()
        self.bar.picked = 0
        self.panel.build()
        self.button("Delete Set").invoke()
        self.button("Confirm Delete").invoke()
        self.bar.picked = 1
        self.panel.build()
        self.game.outfit = 7
        self.button("Overwrite").invoke()
        self.assertEqual(self.names(), ["Set 2", "Set 3"])
        self.assertEqual([p[2] for p in self.sets()[1]["pieces"]], [701, 702, 703])
        self.assertIn("Overwrite Set 3", self.button("Overwrite").cget("text"))

    def test_the_bar_shows_the_new_name(self):
        self.make()
        self.type_name("Boss")
        self.field().event_generate("<Return>")
        self.bar.show()
        self.root.update()
        texts = [self.bar.canvas.itemcget(i, "text") for i in self.bar.canvas.find_all()
                 if self.bar.canvas.type(i) == "text" and self.bar.canvas.itemcget(i, "state") != "hidden"]
        self.assertIn("Boss", texts)

    def test_at_most_sets(self):
        for _ in range(E.MOST_SETS):
            self.button("Save as New Set").invoke()
        self.button("Save as New Set").invoke()
        self.assertEqual(len(self.sets()), E.MOST_SETS)
        self.assertIn("You can save up to", self.said()[0])

    def test_no_two_sets_with_one_name(self):
        # (a set is told apart by its name while being put on: a twin would be cancelled instead)
        self.make()
        self.bar.picked = 0
        self.panel.build()
        self.button("Delete Set").invoke()
        self.button("Confirm Delete").invoke()
        self.button("Save as New Set").invoke()
        self.assertEqual(self.names(), ["Set 2", "Set 3", "Set 4"])
        self.type_name("Set 2")                                     # (renamed to another's name)
        self.field().event_generate("<Return>")
        self.assertEqual(self.names(), ["Set 2", "Set 3", "Set 2 (2)"])

    def test_picking_another_set_clears_the_last_result(self):
        self.make()
        self.assertIn("Saved", self.said()[0])
        self.bar.pressed("set:0")
        self.assertIsNone(self.said())

    def test_nothing_worn_says_so(self):
        self.game.read = lambda client: ({}, {}, None, [])
        self.page._read = self.game.read
        self.button("Save as New Set").invoke()
        self.assertEqual(self.sets(), [])
        self.assertIn("no gear equipped", self.said()[0])

    def test_every_change_is_saved(self):
        self.make()
        self.type_name("Boss")
        self.icon("luck")
        self.assertEqual((self.saves[-1][2]["name"], self.saves[-1][2]["icon"]), ("Boss", "luck"))


if __name__ == "__main__":
    unittest.main()

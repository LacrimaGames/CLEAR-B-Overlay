"""Auto mixing: its safety wrappers (safety.MixGame, MixInput), its recipes, and its tab."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import json
import os
import sys
import tempfile
import threading
import tkinter as tk
import unittest
from calm_game import setUpModule, tearDownModule  # noqa: F401  (no vendor open, the game in front)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)



def bundle_installed():
    try:
        __import__("imagine_overlay.bundle")
        return True
    except Exception:
        return False


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class MixingNeverDropsOrSells(unittest.TestCase):
    def setUp(self):
        from imagine_overlay import safety
        self.S = safety

    def test_mix_game_only_reads(self):
        S = self.S

        class Game:
            def __getattr__(self, name):
                return lambda *a, **k: name

        g = S.MixGame(Game())
        for name in ("force_discard", "force_ask_discard", "_wait_item_dropped", "use_item", "_double_click",
                     "_double_click_item", "_click", "_click_slot", "_click_entity", "close_window", "talk",
                     "choose", "begin_command", "take_chest_slot", "force_use", "_answer_menu",
                     "walk_to_point", "_input"):
            with self.assertRaises(S.Forbidden, msg=name):
                getattr(g, name)
        self.assertEqual(g.inventory_slots(), "inventory_slots")
        self.assertEqual(g.find_npc(), "find_npc")
        with self.assertRaises(S.Forbidden):
            g.anything = 1

    def test_the_vendor_talk_only_picks_buy(self):
        S = self.S
        talks = []

        class Game:
            def __init__(self, npc):
                self.npc = npc

            def find_npc(self, number):
                self.asked = number
                return self.npc

        real = S.routines.converse
        S.routines.converse = lambda game, entity, talk, again=None: talks.append((entity, talk.steps))
        try:
            game = Game({"entityID": 77})
            S.MixGame(game).talk_to_taurine_vendor()
            self.assertEqual(game.asked, S.TAURINE_VENDOR_NPC)
            self.assertEqual(talks, [(77, ((41015, 0), (42015, 40001)))])
            with self.assertRaises(S.Stop):              # no vendor nearby: no talk at all
                S.MixGame(Game(None)).talk_to_taurine_vendor()
            self.assertEqual(len(talks), 1)
        finally:
            S.routines.converse = real

    def _fixture(self):
        """A fake client: the mix window 100 (cells 101, 102), the inventory window 200 (cell 201),
        a vendor window 300 (entry 301), an amount window 400 (key 401), and a repair window 500."""
        S = self.S
        kids = {100: [101], 101: [102], 200: [201], 300: [301], 400: [401], 500: [501]}
        numbers = {7: 100, S.INVENTORY_WINDOW: 200, 56: 500}     # the mix window has some number
        classes = {100: S.MIX_CLASSES[S.MIX_WINDOW], 300: S.VENDOR_CLASS, 400: S.AMOUNT_CLASS}
        state = {"amount item": S.TAURINE, "hovered": None, "buy list": True,
                 "amount buttons": S.RESTOCK_BUTTONS}
        for name, fake in (("is_buy_list", lambda g, gui, w: state["buy list"] and w == 300),
                           ("captions_in", lambda g, gui, w: state["amount buttons"] if w == 400 else ())):
            self.addCleanup(setattr, S, name, getattr(S, name))
            setattr(S, name, fake)

        class Memory:
            def u32(self, at):
                return state["amount item"] if at == 400 + S.AMOUNT_ITEM_AT else 0

        class Reads:
            def children(self, o):
                return kids.get(o, [])

            def find_control(self, n):
                return numbers.get(n)

            def shown(self, o):
                return True

        class Gui:
            def describe(self, o):
                return f"control (class {classes.get(o, 0x1):#x})"

            def hovered(self):
                return state["hovered"]

            def geometry(self, o):
                return (o * 10, 0, 10, 10), None

        class Game:
            reads, m = Reads(), Memory()

        clicked = []

        class Inp:
            def click_control(self, c, what):
                clicked.append(c)

            def click_at(self, x, y, on_target, button="left", what="", hold_frames=0, again=None):
                clicked.append((x, y, on_target()))

            def __getattr__(self, name):
                return lambda *a, **k: name

        inp = S.MixInput(Game(), Inp(), gui=Gui())
        return inp, state, clicked, numbers

    def test_mix_clicks_only_inside_the_mixing_windows(self):
        S = self.S
        inp, state, clicked, numbers = self._fixture()
        shown, S.shown = S.shown, lambda g, n: numbers.get(n)
        try:
            inp.click_control(102, what="a mix cell", inside=S.MIX_WINDOW)
            inp.click_control(301, what="an entry", inside=("vendor", 300))
            inp.click_control(401, what="a key", inside=("amount", 400))
            with self.assertRaises(S.Forbidden):        # the inventory window
                inp.click_control(201, what="x", inside=S.INVENTORY_WINDOW)
            with self.assertRaises(S.Forbidden):        # an inventory cell, said to be in the mix window
                inp.click_control(201, what="x", inside=S.MIX_WINDOW)
            with self.assertRaises(S.Forbidden):        # the repair window: not mixing's
                inp.click_control(501, what="x", inside=56)
            with self.assertRaises(S.Forbidden):        # a window that isn't shown
                inp.click_control(102, what="x", inside=S.PC_MENU)
            with self.assertRaises(S.Forbidden):        # a window of another kind, called the vendor's
                inp.click_control(102, what="x", inside=("vendor", 100))
            with self.assertRaises(S.Forbidden):        # an unknown kind
                inp.click_control(301, what="x", inside=("trade", 300))
            with self.assertRaises(S.Forbidden):        # a control outside the window
                inp.click_control(401, what="x", inside=("vendor", 300))
            state["amount buttons"] = ("Use", "Close")   # an amount window of something else
            with self.assertRaises(S.Forbidden):
                inp.click_control(401, what="a key", inside=("amount", 400))
            state["amount buttons"] = S.RESTOCK_BUTTONS
            state["buy list"] = False                   # the vendor window isn't a Buy list (any more)
            with self.assertRaises(S.Forbidden):
                inp.click_control(301, what="an entry", inside=("vendor", 300))
            with self.assertRaises(S.Forbidden):        # nor the amount window opened from it
                inp.click_control(401, what="a key", inside=("amount", 400))
            state["buy list"] = True
            state["amount item"] = 152                  # the amount window shows another item
            with self.assertRaises(S.Forbidden):
                inp.click_control(401, what="Buy", inside=("amount", 400))
            for name in ("click_at", "click_ground", "click_ground_alt", "click_world", "click_paced",
                         "click_repeatedly", "click_burst", "hold_key", "press_key", "hover_control", "aim",
                         "_down_up", "_press_at", "_release", "_hold_over_window"):
                with self.assertRaises(S.Forbidden, msg=name):
                    getattr(inp, name)
            self.assertEqual(inp.bring_to_front(), "bring_to_front")
        finally:
            S.shown = shown
        self.assertEqual(clicked, [102, 301, 401])

    def test_a_point_click_only_lands_on_its_control(self):
        S = self.S
        inp, state, clicked, numbers = self._fixture()
        shown, S.shown = S.shown, lambda g, n: numbers.get(n)
        try:
            inp.click_point(1025, 5, 102, what="cell", inside=S.MIX_WINDOW)      # 102 is at x 1020-1029
            with self.assertRaises(S.Forbidden):                                 # off the control
                inp.click_point(1035, 5, 102, what="cell", inside=S.MIX_WINDOW)
            with self.assertRaises(S.Forbidden):                                 # inventory cell
                inp.click_point(2015, 5, 201, what="cell", inside=S.MIX_WINDOW)
        finally:
            S.shown = shown
        self.assertEqual(clicked, [(1025, 5, False)])       # only pressed once the game says it's hovered
        state["hovered"] = 102
        self.assertTrue(inp._over(102))

    def _inventory_fixture(self, widths=(35, 63, 49, 42, 63, 49), top_widths=(105, 77, 42, 56, 70)):
        """A fake inventory window 700: cells 710 (slot 0) and 711 (slot 1), its bottom row 720 with
        buttons 730... of these widths (Use, Collate, Split, Drop, Details, Close)."""
        S = self.S
        buttons = [730 + i for i in range(len(widths))]
        top = [750 + i for i in range(len(top_widths))]                 # Material Tank ... Item Mix
        kids = {700: [710, 711, 721, 720], 720: list(reversed(buttons)), 721: top}
        classes = {720: S.INVENTORY_ROW_CLASS, 721: S.INVENTORY_ROW_CLASS, 700: S.MIX_CLASSES[S.MIX_WINDOW],
                   **{b: S.INVENTORY_BUTTON_CLASS for b in buttons + top}}
        state = {"inventory": {0: (152, 40), 1: (799, 9)}, "greyed": set(), "close": buttons[-1]}

        class Reads:
            def children(self, o):
                return kids.get(o, [])

            def shown(self, o):
                return True

            def inventory_control(self):
                return 700

            def find_control(self, n):
                return 700 if n == 3 else None               # as if the mix window were the inventory

            def inventory_cells(self):
                return {0: 710, 1: 711, 2: 999}

            def inventory_close_button(self):
                return state["close"]

            def inventory(self):
                return state["inventory"]

        x = {**{b: 10 + 70 * i for i, b in enumerate(buttons)}, **{b: 10 + 110 * i for i, b in enumerate(top)}}
        width = {**dict(zip(buttons, widths)), **dict(zip(top, top_widths))}

        class Gui:
            def describe(self, o):
                return f"control (class {classes.get(o, 0x1):#x})" + (" (greyed out)" if o in state["greyed"] else "")

            def geometry(self, o):
                return (x.get(o, 0), 0, width.get(o, 37), 17), None

        class Game:
            reads, m = Reads(), None

        clicked = []

        class Inp:
            def click_control(self, c, what):
                clicked.append(c)

            def __getattr__(self, name):
                return lambda *a, **k: name

        inp = S.MixInput(Game(), Inp(), gui=Gui())
        inp.top = top
        return inp, state, clicked, buttons

    def test_in_the_inventory_only_select_and_split(self):
        S = self.S
        inp, state, clicked, buttons = self._inventory_fixture()
        split = buttons[S.SPLIT_AT]
        state["greyed"].add(split)                                      # nothing selected
        self.assertFalse(inp.split_ready())
        with self.assertRaises(S.Stop):
            inp.press_split()
        inp.select_stack(0, 152)
        state["greyed"].discard(split)                                  # now it is
        self.assertTrue(inp.split_ready())
        inp.press_split()
        with self.assertRaises(S.Forbidden):                            # (no feature closes it: not allowed)
            inp.close_inventory()
        self.assertEqual(clicked, [710, split])
        self.assertNotIn(buttons[S.DROP_AT], clicked)
        with self.assertRaises(S.Forbidden):        # selected already: clicking it again would use it
            inp.select_stack(0, 152)
        inp.select_stack(0, 152, other_selected=True)                   # the Split window showed another one
        self.assertEqual(clicked[-1], 710)
        state["greyed"].add(split)
        for slot, item in ((0, 799), (1, 152), (5, 152), (2, 152)):    # other items; empty slots
            with self.assertRaises(S.Forbidden, msg=(slot, item)):
                inp.select_stack(slot, item)
        state["inventory"][0] = (152, 1)                                # one: nothing to split
        with self.assertRaises(S.Forbidden):
            inp.select_stack(0, 152)
        shown, S.shown = S.shown, lambda g, n: 700 if n == S.INVENTORY_WINDOW else None
        try:
            with self.assertRaises(S.Forbidden):                        # the inventory's other clicks
                inp.click_control(710, what="x", inside=S.MIX_WINDOW)
        finally:
            S.shown = shown
        self.assertEqual(len(clicked), 3)                               # (select, Split, select again)

    def test_the_inventorys_item_mix_button(self):
        S = self.S
        inp, state, clicked, buttons = self._inventory_fixture()
        inp.press_item_mix()
        self.assertEqual(clicked, [inp.top[S.ITEM_MIX_AT]])
        for top_widths in ((105, 77, 42, 70, 56), (105, 77, 42, 56), (105, 77, 42, 56, 70, 70)):
            inp, state, clicked, buttons = self._inventory_fixture(top_widths=top_widths)
            with self.assertRaises(S.Forbidden, msg=top_widths):
                inp.press_item_mix()
            self.assertEqual(clicked, [])

    def test_no_inventory_button_unless_the_row_is_as_expected(self):
        S = self.S
        for widths in ((35, 63, 42, 49, 63, 49),       # Split and Drop swapped
                       (35, 63, 49, 42, 63),            # a button missing
                       (35, 63, 49, 42, 42, 63, 49)):   # one more
            inp, state, clicked, buttons = self._inventory_fixture(widths)
            with self.assertRaises(S.Forbidden, msg=widths):
                inp.press_split()
            self.assertEqual(clicked, [])
        inp, state, clicked, buttons = self._inventory_fixture((63, 63, 49, 42, 63, 49))
        inp.press_split()                               # the first button's text depends on the item
        self.assertEqual(clicked, [buttons[S.SPLIT_AT]])
        inp, state, clicked, buttons = self._inventory_fixture()
        state["close"] = 12345                          # the bundle's Close isn't the row's last button
        with self.assertRaises(S.Forbidden):
            inp.press_split()
        self.assertEqual(clicked, [])

    def test_the_mixing_windows_are_found_by_class_on_any_client(self):
        S = self.S
        for bar_at in (34, 35):                          # the numbers differ between clients
            controls = {bar_at: 1, bar_at + 1: 2, bar_at + 2: 3, 512: 4}
            classes = {1: S.MIX_CLASSES[S.MENU_BAR], 2: S.PC_MENU_CLASS, 3: S.PC_MENU_CLASS,
                       4: S.MIX_CLASSES[S.MIX_WINDOW]}

            class Reads:
                def find_control(self, n):
                    return controls.get(n)

            class Gui:
                def describe(self, o):
                    return f"{o:#x} (class {classes.get(o, 1):#x}) at (0, 0) 1x1"

            g, gui, numbers = type("G", (), {"reads": Reads()})(), Gui(), {}
            self.assertEqual(S.mix_control(g, gui, S.MENU_BAR, numbers), 1)
            self.assertEqual(S.mix_control(g, gui, S.PC_MENU, numbers), 2)        # right after the bar
            self.assertEqual(S.mix_control(g, gui, S.MIX_WINDOW, numbers), 4)
            self.assertIsNone(S.mix_control(g, gui, S.MIX_INVENTORY, numbers))   # not made yet
            classes[2] = 0x1                              # whatever follows the bar isn't a menu
            self.assertIsNone(S.mix_control(g, gui, S.PC_MENU, numbers))
            with self.assertRaises(S.Forbidden):
                S.mix_control(g, gui, "inventory", numbers)

    def test_windows_numbered_past_1000_are_found(self):
        S = self.S
        controls = {n: 100 + n for n in range(2019)}                # as on a client with many windows
        controls.update({35: 1, 36: 2, 1253: 3, 1255: 4})
        for n in range(1500, 1800):                                  # a short gap: still looked past
            controls.pop(n)
        classes = {1: S.MIX_CLASSES[S.MENU_BAR], 2: S.PC_MENU_CLASS, 3: S.MIX_CLASSES[S.MIX_WINDOW],
                   4: S.MIX_CLASSES[S.MIX_INVENTORY]}

        class Reads:
            def find_control(self, n):
                return controls.get(n)

        class Gui:
            def describe(self, o):
                return f"{o:#x} (class {classes.get(o, 1):#x}) at (0, 0) 1x1"

        g = type("G", (), {"reads": Reads()})()
        found = [n for n, _ in S.controls(g)]
        self.assertEqual((found[0], found[-1], len(found)), (0, 2018, 2019 - 300))
        numbers = {}
        self.assertEqual(S.mix_control(g, Gui(), S.MIX_WINDOW, numbers), 3)
        self.assertEqual(S.mix_control(g, Gui(), S.MIX_INVENTORY, numbers), 4)

    def test_mix_input_needs_mixings_game(self):
        S = self.S

        class Game:
            pass

        with self.assertRaises(S.Forbidden):
            S.mix_input(S.SafeGame(Game()))


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class Recipes(unittest.TestCase):
    def setUp(self):
        from imagine_overlay.mixer import core
        self.core = core
        self.saved = dict(core.RECIPES)
        self.folder = tempfile.mkdtemp()
        self.path = os.path.join(self.folder, "mixer_recipes.json")

    def tearDown(self):
        self.core.RECIPES.clear()
        self.core.RECIPES.update(self.saved)

    def test_needed_and_possible(self):
        C = self.core
        slots = {0: (C.SWIFTNESS, 30), 1: (C.TAURINE, 50), 2: (C.PRECIOUS_EGG, 4), 3: (5742, 2)}
        self.assertEqual(C.possible(slots, "Hustle Drink"), 2)          # 50 // 20
        self.assertEqual(C.possible(slots, "Hyper Gemstone"), 2)        # 6 eggs of any kind // 3
        self.assertEqual(C.missing(slots, "Hustle Drink"), {C.TAURINE: 4 * 20 - 50})
        self.assertEqual(C.missing(slots, "Hyper Gemstone", 2), {})
        self.assertEqual(C.missing(slots, "Hyper Gemstone", 3), {C.PRECIOUS_EGG: 3})
        self.assertEqual(C.missing(slots, "Hyper Gemstone", 5), {C.SWIFTNESS: 5, C.PRECIOUS_EGG: 9})
        orbs = {0: (C.RAPIDITY, 20), 5: (C.RAPIDITY, 9)}
        self.assertEqual(C.possible(orbs, "Orb of Swiftness"), 3)       # 29 // 8
        self.assertEqual(C.missing(orbs, "Orb of Swiftness"), {})

    def test_learned_recipes_are_kept(self):
        C = self.core
        C.save_recipe(self.path, "Thing", 1, 2, 3, 4, 5, write)
        C.save_recipe(self.path, "Thing", 1, 3, 3, 4, 5, write)        # replaces it
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(len(json.load(f)), 1)
        C.RECIPES.pop("Thing")
        self.assertEqual(C.load_recipes(self.path), ["Thing"])
        self.assertEqual(C.RECIPES["Thing"], (((1, 3), (3, 4)), 5))
        C.forget_recipe(self.path, "Thing", write)
        self.assertNotIn("Thing", C.RECIPES)
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(json.load(f), [])

    def test_built_in_recipes_cant_be_changed_or_forgotten(self):
        C = self.core
        write(self.path, json.dumps([{"name": "Hustle Drink", "a": 1, "na": 1, "b": 2, "nb": 1, "result": 3},
                                     {"name": "Zero", "a": 1, "na": 0, "b": 2, "nb": 1, "result": 3},
                                     {"name": "Broken"}, "nonsense"]))
        self.assertEqual(C.load_recipes(self.path), [])
        self.assertEqual(C.RECIPES["Hustle Drink"], C.BUILT_IN["Hustle Drink"])
        C.forget_recipe(self.path, "Hustle Drink", write)
        self.assertIn("Hustle Drink", C.RECIPES)

    def test_a_damaged_file_loads_nothing(self):
        C = self.core
        write(self.path, "{not json")
        self.assertEqual(C.load_recipes(self.path), [])
        self.assertEqual(C.load_recipes(os.path.join(self.folder, "none.json")), [])
        C.save_recipe(self.path, "New", 1, 1, 2, 1, 3, write)           # starts the file again
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual([r["name"] for r in json.load(f)], ["New"])

    def test_ingredient_slots(self):
        C = self.core
        inv = {}

        class Game:
            m = None

            def inventory_slots(self):
                return inv

        m = C.Mixer.__new__(C.Mixer)
        m.g = Game()
        m.recipe = C.BUILT_IN["Orb of Swiftness"]
        inv.update({3: (C.RAPIDITY, 4), 1: (C.RAPIDITY, 10)})
        self.assertEqual(m.ingredient_slots(), (1, 3))
        splits = []

        def split(slot, amount):                       # the game puts the new stack in the first free slot
            splits.append((slot, amount))
            item, n = inv[slot]
            inv[slot] = (item, n - amount)
            inv[min(set(range(50)) - set(inv))] = (item, amount)

        m.split = split
        inv[3] = (C.RAPIDITY, 3)                       # one stack too small: the big one is split evenly
        self.assertEqual(m.ingredient_slots(), (1, 0))
        self.assertEqual(splits, [(1, 4)])                     # 10: 1 mix (8) -> 6 and 4
        self.assertEqual((inv[1], inv[0]), ((C.RAPIDITY, 6), (C.RAPIDITY, 4)))
        inv.clear()
        splits.clear()
        inv[0] = (C.RAPIDITY, 1001)                    # one stack: it's split, both last 125 mixes
        self.assertEqual(m.ingredient_slots(), (0, 1))
        self.assertEqual(splits, [(0, 500)])
        self.assertEqual((inv[0][1], inv[1][1]), (501, 500))
        inv.clear()
        inv[0] = (C.RAPIDITY, 7)                       # too few for one mix: no split
        with self.assertRaises(C.Stop):
            m.ingredient_slots()
        self.assertEqual(splits, [(0, 500)])
        m.recipe = (((C.RAPIDITY, 1), (C.RAPIDITY, 5)), 1)     # a learned one, uneven
        inv[0] = (C.RAPIDITY, 13)
        m.ingredient_slots()
        self.assertEqual(splits[-1], (0, 10))                  # 2 mixes: 10 for slot 2, 3 stay
        m.recipe = C.BUILT_IN["Hustle Drink"]
        splits.clear()
        inv.clear()
        inv.update({0: (C.TAURINE, 19), 4: (C.SWIFTNESS, 7), 6: (C.TAURINE, 40)})
        self.assertEqual(m.ingredient_slots(), (4, 6))
        inv[6] = (C.TAURINE, 5)
        with self.assertRaises(C.Stop):
            m.ingredient_slots()
        self.assertEqual(splits, [])                           # two different items: never split

    def _split_fixture(self, selected):
        """A Mixer whose input and Split window are fakes; `selected`: the stack's count the Split
        window shows when it opens with what's selected (None: nothing is)."""
        C = self.core
        steps, inv = [], {0: (C.RAPIDITY, 40), 7: (C.RAPIDITY, 3)}
        state = {"selected": selected, "window": None}

        class Inp:
            def split_ready(self):
                return state["selected"] is not None

            def select_stack(self, slot, item, other_selected=False):
                steps.append(("select", slot, other_selected))
                state["selected"] = inv[slot][1]

            def press_split(self):
                steps.append(("split",))
                state["window"] = "win"

            def click_control(self, control, what, inside):
                steps.append(("click", what))
                if what == "split it":
                    inv[0] = (C.RAPIDITY, 20)
                    inv[1] = (C.RAPIDITY, 20)
                if what in ("split it", "Cancel"):
                    state["window"] = None


        class Reads:
            def inventory_control(self):
                return 1

        class Game:
            reads = Reads()

            def inventory_slots(self):
                return dict(inv)

        m = C.Mixer.__new__(C.Mixer)
        m.g, m.inp, m._numbers = Game(), Inp(), {}
        m.shown = lambda n: None
        m.visible = lambda o: o == 1 and steps[-1:] != [("close",)]
        m.window = lambda cls: state["window"]
        typed = []
        m.label_at = lambda win, dy: {C.SPLIT_COUNT_AT: str(state["selected"]),
                                      C.SPLIT_RANGE_AT: f"0-{state['selected'] - 1}",
                                      C.SPLIT_AMOUNT_AT: "".join(typed)}.get(dy, "")
        m.keypad = lambda win: {**{d: d for d in range(10)}, "clear": "clear"}
        m.kids = lambda win, cls: ["ok", "cancel"]
        m.pos = lambda o: (0 if o == "ok" else 100, 0)
        real_click = Inp.click_control

        def click(inp, control, what, inside):
            if isinstance(control, int):
                typed.append(str(control))
            elif control == "clear":
                typed.clear()
            real_click(inp, control, what, inside)

        Inp.click_control = click
        return m, steps

    def test_nothing_selected_selects_first(self):
        m, steps = self._split_fixture(None)
        m.split(0, 20)
        self.assertEqual(steps[:2], [("select", 0, False), ("split",)])
        self.assertIn(("click", "split it"), steps)

    def test_this_stack_selected_splits_without_clicking_it(self):
        m, steps = self._split_fixture(40)              # slot 1 (40) is selected already
        m.split(0, 20)
        self.assertNotIn("select", [s[0] for s in steps])
        self.assertEqual(steps[0], ("split",))
        self.assertIn(("click", "split it"), steps)

    def test_another_stack_selected_cancels_then_selects(self):
        m, steps = self._split_fixture(3)               # the 3 in slot 8 is selected
        m.split(0, 20)
        self.assertEqual(steps[:3], [("split",), ("click", "Cancel"), ("select", 0, True)])
        self.assertIn(("click", "split it"), steps)

    def test_the_wallet_counts_macca_notes(self):
        """Macca is loose macca plus macca notes: counted as Repair All does (routines.macca_held)."""
        C = self.core
        m = C.Mixer.__new__(C.Mixer)
        m.g = type("G", (), {"items": lambda self: ["the items"]})()
        seen = []
        real = C.routines.macca_held
        C.routines.macca_held = lambda items: seen.append(items) or 1234567
        try:
            self.assertEqual(m.wallet(), 1234567)
            self.assertEqual(seen, [["the items"]])
        finally:
            C.routines.macca_held = real

    def test_taurine_is_bought_in_rounds(self):
        """Up to 4000 per round, the next round once they run out, until the orbs run out."""
        C = self.core
        inv = {C.SWIFTNESS: 5650, C.TAURINE: 0}
        bought = []

        class Fake(C.Mixer):
            def __init__(self, g, notify=None):
                self.g, self.recipe = g, None

            def count(self, item):
                return inv.get(item, 0)

            def stacks(self, item=None):
                return [(0, inv[C.SWIFTNESS])]

            def buy_taurine(self, n):
                bought.append(n)
                inv[C.TAURINE] += n

            def mix_once(self, slots=None):
                if inv[C.SWIFTNESS] < 7 or inv[C.TAURINE] < 20:
                    raise C.Stop("not enough left")
                inv[C.SWIFTNESS] -= 7
                inv[C.TAURINE] -= 20

        real, C.Mixer = C.Mixer, Fake
        try:
            done, why = C.run(None, "Hustle Drink", 0, buy=True)
            self.assertEqual(done, 5650 // 7)                             # 807 mixes
            self.assertEqual(bought, [4000, 4000, 4000, 4000, 140])        # 16140 in rounds of 4000
            self.assertEqual((inv[C.SWIFTNESS], inv[C.TAURINE]), (5650 - 807 * 7, 0))
            inv.update({C.SWIFTNESS: 700, C.TAURINE: 0})
            bought.clear()
            self.assertEqual(C.run(None, "Hustle Drink", 30, buy=True)[0], 30)
            self.assertEqual(bought, [600])                                # just what 30 mixes need
        finally:
            C.Mixer = real

    def run_with(self, mix_once, recover=True):
        """run() on a fake Mixer whose mix_once is `mix_once(n)` (n: the call, from 1)."""
        C = self.core
        calls, recovered = [], []

        class Fake(C.Mixer):
            def __init__(self, g, notify=None):
                self.g, self.recipe = g, None

            def count(self, item):
                return 0

            def stacks(self, item=None):
                return [(0, 100)]

            def recover(self):
                recovered.append(1)
                return recover

            def mix_once(self, slots=None):
                calls.append(1)
                mix_once(len(calls))

        real, C.Mixer = C.Mixer, Fake
        try:
            with self.assertLogs("mixer", "INFO") as logs:
                result = C.run(None, "Orb of Swiftness", 5)
        finally:
            C.Mixer = real
        return result, len(calls), len(recovered), logs.output

    def test_running_out_is_the_normal_end(self):
        C = self.core

        def mix(n):
            if n == 3:
                raise C.RanOut("not enough Orb of Rapidity left (it takes 4 + 4)")
        (done, why), calls, recovered, logs = self.run_with(mix)
        self.assertEqual((done, why), (2, "not enough Orb of Rapidity left (it takes 4 + 4)"))
        self.assertEqual(recovered, 0)                                  # never retried
        self.assertFalse([line for line in logs if line.startswith("WARNING")])

    def test_a_timed_out_mix_is_tried_once_more(self):
        C = self.core

        def mix(n):
            if n in (2, 4):
                raise C.Stop("the game did not respond in time (waiting for the mix window's buttons)")
        (done, why), calls, recovered, logs = self.run_with(mix)
        self.assertEqual((done, why, calls, recovered), (5, "done", 7, 2))

    def test_two_timeouts_in_a_row_stop(self):
        C = self.core

        def mix(n):
            if n >= 2:
                raise C.Stop("the game did not respond in time (waiting for Mix to enable)")
        (done, why), calls, recovered, logs = self.run_with(mix)
        self.assertEqual((done, why, calls, recovered), (1, "the game did not respond in time (waiting for Mix to enable)", 3, 1))
        self.assertTrue([line for line in logs if line.startswith("WARNING")])

    def test_no_retry_unless_it_can_recover_or_it_timed_out(self):
        C = self.core

        def timeout(n):
            if n == 2:
                raise C.Stop("the game did not respond in time (waiting for the mix result)")
        (done, why), calls, recovered, _ = self.run_with(timeout, recover=False)
        self.assertEqual((done, calls, recovered), (1, 2, 1))    # a Split or vendor window is open

        def refused(n):
            if n == 2:
                raise C.S.Forbidden("the inventory's bottom row isn't as expected")
        (done, why), calls, recovered, _ = self.run_with(refused)
        self.assertEqual((done, calls, recovered), (1, 2, 0))

    def test_recover_closes_the_mix_window_only_with_nothing_else_open(self):
        C = self.core
        m = C.Mixer.__new__(C.Mixer)
        open_now, closed = set(), []
        m.window = lambda cls: cls in open_now
        m.shown = lambda kind: "mix window" if kind == C.MIX_WINDOW and "mix" in open_now else None
        m.close_mix = lambda win: closed.append(win) or open_now.discard("mix")
        real, C.time.sleep = C.time.sleep, lambda s: None
        try:
            open_now.update({"mix"})
            self.assertTrue(m.recover())
            self.assertEqual(closed, ["mix window"])
            for cls in (C.SPLIT_CLASS, C.VENDOR_CLASS, C.AMOUNT_CLASS):
                open_now.clear()
                open_now.update({"mix", cls})
                closed.clear()
                self.assertFalse(m.recover())
                self.assertEqual(closed, [])
        finally:
            C.time.sleep = real

    def test_only_hustle_drink_buys(self):
        """run() buys Taurine Drinks only for the built-in Hustle Drink, and stops between mixes."""
        C = self.core
        bought, mixed = [], []

        class Fake(C.Mixer):
            def __init__(self, g, notify=None):
                self.g, self.recipe = g, None

            def taurine_needed(self):
                return 30

            def count(self, item):
                return {C.SWIFTNESS: 7, C.TAURINE: 0}.get(item, 0)

            def stacks(self, item=None):
                return [(0, 100)]

            def buy_taurine(self, n):
                bought.append(n)
                raise C.Stop("bought")           # one round is enough to see it

            def mix_once(self, slots=None):
                mixed.append(1)

        real, C.Mixer = C.Mixer, Fake
        try:
            self.assertEqual(C.run(None, "Orb of Swiftness", 2, buy=True), (2, "done"))
            self.assertEqual(bought, [])
            C.RECIPES["Mine"] = C.BUILT_IN["Hustle Drink"][0], 999
            C.run(None, "Mine", 1, buy=True)
            self.assertEqual(bought, [])
            C.run(None, "Hustle Drink", 1, buy=False)
            self.assertEqual(bought, [])
            self.assertEqual(C.run(None, "Hustle Drink", 1, buy=True), (0, "bought"))
            self.assertEqual(bought, [20])                               # 1 mix: 20, not all 30
            stop = threading.Event()
            stop.set()
            mixed.clear()
            self.assertEqual(C.run(None, "Orb of Swiftness", 0, stop=stop), (0, "stopped by you"))
            self.assertEqual(mixed, [])
        finally:
            C.Mixer = real


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class MixingTab(unittest.TestCase):
    """The tab with a fake app: no game needed."""

    def setUp(self):
        from imagine_overlay import theme as T
        from imagine_overlay.mixer import core, page
        self.core, self.page = core, page
        self.saved = dict(core.RECIPES)
        self.folder = tempfile.mkdtemp()
        self.real_path, page.RECIPES_PATH = page.RECIPES_PATH, os.path.join(self.folder, "r.json")
        self.root = tk.Tk()
        self.root.withdraw()
        T.setup(self.root)
        inventory = self.inventory = {0: (core.RAPIDITY, 40), 1: (core.RAPIDITY, 40)}

        class Reads:
            def inventory(self):
                return inventory

        class Client:
            name, pid, hwnd, reads = "Hero", 1, None, Reads()

            def label(self):
                return "Hero"

        client = self.client = Client()
        saved = self.saved_settings = []

        class App:
            root, current, busy, tab = self.root, "Hero", None, "mixing"
            settings = {}

            def _client_of(self, name):
                return client if name == "Hero" else None

            def save_settings(self):
                saved.append(dict(self.settings))

            def _section(self, parent, title, subtitle=None):
                body = tk.Frame(parent)
                body.pack(fill="x")
                return body

        self.app = App()
        self.tab = page.MixerPage(self.app, self.root)

    def tearDown(self):
        for after in self.root.tk.call("after", "info"):
            self.root.tk.call("after", "cancel", after)
        self.page.RECIPES_PATH = self.real_path
        self.core.RECIPES.clear()
        self.core.RECIPES.update(self.saved)
        self.root.destroy()

    def test_it_shows_what_the_inventory_allows(self):
        from imagine_overlay import theme as T
        self.tab.show_needed()
        T.update_guards()                                    # (the app does this twice a second)
        self.assertEqual(self.tab.need.cget("text"), "You have enough ingredients for 10 mixes.")
        self.assertFalse(self.tab.start_button.instate(["disabled"]))
        self.app.current = "Someone else"                   # not logged in
        self.tab.show_needed()
        T.update_guards()
        self.assertTrue(self.tab.start_button.instate(["disabled"]))
        self.assertEqual(self.tab.why_not_start(), "Log in with this character first")

    def test_not_enough_for_one_mix_greys_start_out(self):
        self.tab.can = 0
        self.tab.v_recipe.set("Orb of Swiftness")
        self.assertIn("Not enough", self.tab.why_not_start())
        self.tab.v_recipe.set("Hustle Drink")                # (it buys what's missing)
        self.tab.v_buy.set(True)
        self.assertIsNone(self.tab.why_not_start())

    def test_the_buy_box_only_for_hustle_drink(self):
        self.tab.v_recipe.set("Hustle Drink")
        self.tab.recipe_changed()
        self.assertTrue(self.tab.buy_box.winfo_manager())
        self.tab.v_recipe.set("Orb of Swiftness")
        self.tab.recipe_changed()
        self.assertFalse(self.tab.buy_box.winfo_manager())
        self.assertEqual(self.app.settings["mix_recipe"], "Orb of Swiftness")

    def test_mixes_are_whole_numbers(self):
        for text, want in (("12", 12), ("1,000", 1000), ("-3", 0), ("x", 0), ("", 0)):
            self.tab.v_mixes.set(text)
            self.assertEqual(self.tab.mixes(), want, text)

    def test_nothing_starts_while_repair_all_runs(self):
        self.app.busy = self.client
        self.tab.start()
        self.assertFalse(self.tab.busy())

    def test_a_learned_recipe_is_added_and_can_be_forgotten(self):
        C = self.core
        self.tab.learned_recipe(dict(name="Hustle Drink", a=1, na=2, b=3, nb=4, result=5, made=1))
        self.assertEqual(self.tab.v_recipe.get(), "Hustle Drink (learned)")     # the built-in one stays
        self.assertEqual(C.RECIPES["Hustle Drink"], C.BUILT_IN["Hustle Drink"])
        self.assertEqual(str(self.tab.forget_button.cget("state")), "normal")
        self.tab.forget()
        self.assertNotIn("Hustle Drink (learned)", C.RECIPES)
        self.assertIn(self.tab.v_recipe.get(), C.BUILT_IN)
        self.assertEqual(str(self.tab.forget_button.cget("state")), "disabled")

    def test_the_learn_picture_two_items(self):
        C, plan_of = self.core, self.page.learn_plan
        inv = {0: (C.SWIFTNESS, 70), 1: (C.TAURINE, 200), 3: (C.MACCA, 5)}
        plan, lines = plan_of(inv, False, 7, 20)
        self.assertEqual(plan, {0: ("first", True), 1: ("second", True), 2: ("result", True)})
        self.assertTrue(all(ok for ok, _ in lines))
        plan, lines = plan_of({0: (C.SWIFTNESS, 3)}, False, 7, 20)          # too few; slot 2 empty
        self.assertEqual((plan[0], plan[1], plan[2]), (("first", False), ("second", False), ("result", True)))
        self.assertEqual([ok for ok, _ in lines], [False, False, True])
        full = {i: (C.MACCA, 1) for i in range(50)}
        plan, lines = plan_of(full, False, 1, 1)
        self.assertNotIn("result", [r for r, _ in plan.values()])
        self.assertFalse(lines[-1][0])                                      # no free slot: said so

    def test_the_learn_picture_same_item(self):
        C, plan_of = self.core, self.page.learn_plan
        inv = {0: (C.RAPIDITY, 400), 1: (C.MACCA, 5), 3: (C.MACCA, 1)}
        plan, lines = plan_of(inv, True, 4, 4)
        self.assertEqual(plan, {0: ("first", True), 2: ("split", True), 4: ("result", True)})
        plan, lines = plan_of({0: (C.RAPIDITY, 7)}, True, 4, 4)             # 7 < 4 + 4
        self.assertEqual(plan[0], ("first", False))
        plan, lines = plan_of({0: (C.RAPIDITY, 4), 6: (C.RAPIDITY, 9)}, True, 4, 4)   # another stack: no split
        self.assertEqual(plan, {0: ("first", True), 6: ("second", True), 1: ("result", True)})
        plan, lines = plan_of({}, True, 4, 4)
        self.assertEqual(plan[0], ("first", False))

    def test_the_learn_window_draws_the_inventory(self):
        core = self.core
        page = type("Page", (), {"app": self.app, "inventory": lambda s, c: {0: (core.RAPIDITY, 400)},
                                 "busy": lambda s: False})()
        w = self.page.LearnWindow(page, self.client)
        w.same.set(True)
        w.show_slots_now()
        self.assertIn("slot 1", w.steps.cget("text"))
        self.assertIn("Leave two free slots", w.steps.cget("text"))
        self.assertTrue(w.picture.find_all())
        self.assertEqual(len(w.slots.winfo_children()), 3)                   # slot 1, S, +
        w.destroy()

    def test_item_icons_from_the_games_table(self):
        import struct
        from imagine_overlay.buffs.icons import ITEM_ICON_TABLE, ICON_TABLE, Icons
        game = tempfile.mkdtemp()
        os.makedirs(os.path.join(game, "BinaryData", "Client"))
        os.makedirs(os.path.join(game, "Interface", "tga"))

        def table(path, records):
            with open(os.path.join(game, path), "wb") as f:
                f.write(struct.pack("<I", len(records)))
                for number, name in records:
                    f.write(struct.pack("<HH36s", number, 0, name.encode()))

        table(ICON_TABLE, [(1, "status_one")])
        table(ITEM_ICON_TABLE, [(152, "I06_0002a"), (152, "I99_9999a"), (389, "I23_0095a"), (7, "missing")])
        tga = struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, 2, 2, 32, 8) + bytes([0, 0, 255, 255] * 4)
        for name in ("icon_I06_0002a", "icon_I23_0095a"):
            with open(os.path.join(game, "Interface", "tga", name + ".tga"), "wb") as f:
                f.write(tga)
        icons = Icons(self.root)
        icons.load(game)
        self.assertEqual(sorted(icons.item_files), [152, 389])            # the first entry for 152 wins
        self.assertEqual(icons.item(152, 2).width(), 2)
        self.assertEqual(icons.item(389, 20).width(), 20)                  # scaled
        self.assertIsNone(icons.item(7))                                   # no image
        self.assertIsNone(icons.item(123479))                              # past the table's end

    def test_the_learn_window_shows_the_items_icons(self):
        drawn = []
        core = self.core
        self.app.item_icon = lambda item, size: drawn.append((item, size)) or tk.PhotoImage(width=size, height=size)
        page = type("Page", (), {"app": self.app, "busy": lambda s: False,
                                 "inventory": lambda s, c: {0: (core.SWIFTNESS, 70), 1: (core.TAURINE, 200)}})()
        w = self.page.LearnWindow(page, self.client)
        w.show_slots_now()
        self.assertIn(core.SWIFTNESS, [i for i, _ in drawn])
        self.assertIn(core.TAURINE, [i for i, _ in drawn])
        self.assertIn((core.SWIFTNESS, 20), drawn)                         # in front of "Slot 1: ..."
        w.destroy()

    def test_progress_and_done(self):
        self.tab.running = self.client
        self.tab.on_progress(1, 72, 1)                    # 80 orbs: 10 mixes
        self.assertIn("Mix 1 of 10", self.tab.status.cget("text"))
        self.tab.on_done(3, "not enough Orb of Rapidity left")
        self.assertFalse(self.tab.busy())
        self.assertIn("3 mixes", self.tab.status.cget("text"))

    def test_the_bar_counts_from_mix_0(self):
        self.tab.running = self.client
        self.tab.on_progress(0, 80, 0)                    # before the first mix: 80 orbs, 10 mixes
        self.assertIn("Mix 0 of 10", self.tab.status.cget("text"))
        self.tab.on_progress(1, 72, 1)
        self.assertIn("Mix 1 of 10", self.tab.status.cget("text"))

    def test_the_bar_shows_and_closes(self):
        self.tab.show_bar(self.client, "Test mix… Do not move the mouse.")
        self.assertIsNotNone(self.tab.bar)
        self.root.update()
        self.assertTrue(self.tab.bar.winfo_viewable())
        self.assertEqual(self.tab.bar.title_label.cget("text"), "Test mix… Do not move the mouse.")
        self.tab.close_bar()
        self.assertIsNone(self.tab.bar)

    def test_the_bar_is_as_tall_as_its_lines(self):
        self.tab.show_bar(self.client, "Orb of Swiftness: mix 1 of 10")
        bar = self.tab.bar
        self.root.update()
        self.assertGreaterEqual(bar.winfo_height(), bar.winfo_reqheight())
        last = bar.winfo_children()[-1]                    # "Escape stops it after this mix"
        self.assertLessEqual(last.winfo_y() + last.winfo_height(), bar.winfo_height())
        self.tab.close_bar()

    def test_the_overlays_hide_while_it_mixes(self):
        from types import SimpleNamespace
        from imagine_overlay.buffs.overlay import BuffOverlay
        other = SimpleNamespace()
        app = SimpleNamespace(mixer=self.tab)
        mine, theirs = SimpleNamespace(app=app, client=self.client), SimpleNamespace(app=app, client=other)
        self.assertFalse(BuffOverlay.mixing(mine))
        self.tab.running = self.client
        self.assertTrue(BuffOverlay.mixing(mine))
        self.assertFalse(BuffOverlay.mixing(theirs))          # another character's overlays stay
        self.assertFalse(BuffOverlay.mixing(SimpleNamespace(app=SimpleNamespace(), client=self.client)))


if __name__ == "__main__":
    unittest.main()

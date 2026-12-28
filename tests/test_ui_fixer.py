"""Tools, UI Fixer (ui_fixer.py, ui_fixer_page.py) and its safety wrappers (safety.FixerInput)."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from imagine_overlay import safety as S, ui_fixer as UF  # noqa: E402
from calm_game import setUpModule, tearDownModule  # noqa: F401  (no vendor open, the game in front)


class FakeFixer:
    """The depository as FixerInput sees it: ten boxes {name, rgb}, one open at a time."""

    def __init__(self, boxes, fail=None):
        self.boxes = [dict(b) for b in boxes]
        self.calls, self.open, self.settings, self.fail = [], None, None, fail or {}
        self.typed = None

    def row_names(self):
        return [b["name"] for b in self.boxes]

    def close_boxes(self):
        self.calls.append("close boxes")
        self.open = None
        return True

    def settings_window(self):
        return self.settings

    def open_box(self, name, index):
        assert self.boxes[index]["name"] == name
        self.calls.append(("open", index))
        self.open = index
        return f"box{index}"

    def open_settings(self, window):
        self.calls.append(("settings", window))
        self.settings = f"settings{self.open}"
        self.typed, self.rgb = self.boxes[self.open]["name"], list(self.boxes[self.open]["rgb"])
        return self.settings

    def read_settings(self, window):
        return self.typed, self.rgb

    def set_name(self, window, name):
        if self.fail.get(self.open) == "name":
            raise S.Stop("the name box lost the text cursor")
        if self.fail.get(self.open) == "forbidden":
            raise S.Forbidden("no")
        self.calls.append(("name", name))
        self.typed = name

    def set_color(self, window, rgb):
        self.calls.append(("color", tuple(rgb)))
        self.rgb = list(rgb)
        return self.rgb

    def press_settings_button(self, window, caption):
        self.calls.append(caption)
        if caption == "Save":
            self.boxes[self.open].update(name=self.typed, rgb=self.rgb)

    def close_settings(self, window):
        self.calls.append("close settings")
        self.settings = None
        return True

    def close_box_window(self, window):
        assert window == f"box{self.open}"
        self.calls.append("close box")
        self.open = None
        return True


def boxes(*names):
    return [{"name": n, "rgb": [10, 20, 30]} for n in names] + \
           [{"name": f"Box {i + 1}", "rgb": [0, 0, 0]} for i in range(len(names), 10)]


class Fix(unittest.TestCase):
    def test_only_what_differs_is_changed_and_saved(self):
        game = FakeFixer(boxes("Box", "Gems", "Mats"))
        rows = [{"name": "Gear", "color": None}, {"name": "Gems", "color": [10, 21, 30]},
                {"name": "Mats", "color": [200, 0, 0]}]
        report = UF.fix(game, rows)
        self.assertEqual(report, [(0, "name fixed"), (1, "already right"), (2, "color fixed")])
        self.assertEqual(game.boxes[0]["name"], "Gear")
        self.assertEqual(game.boxes[2]["rgb"], [200, 0, 0])
        self.assertNotIn(("name", "Gems"), game.calls)
        self.assertEqual(game.calls.count("Save"), 2)
        self.assertEqual(game.calls.count("close box"), 3)       # (box 2 too: opened, read, closed unsaved)
        self.assertNotIn(("open", 3), game.calls)                # (rows without a name: skipped)
        self.assertEqual(UF.summary(report), ("Fixed 2 boxes. 1 already correct.", False))

    def test_a_right_name_without_a_color_isnt_even_opened(self):
        game = FakeFixer(boxes("Gear"))
        self.assertEqual(UF.fix(game, [{"name": "Gear", "color": None}]), [(0, "already right")])
        self.assertNotIn(("open", 0), game.calls)

    def test_needs_the_list_open(self):
        game = FakeFixer(boxes())
        game.row_names = lambda: []
        with self.assertRaises(S.Stop):
            UF.fix(game, [{"name": "Gear", "color": None}])

    def test_a_failed_box_isnt_saved_and_the_next_goes_on(self):
        game = FakeFixer(boxes("A", "B"), fail={0: "name"})
        report = UF.fix(game, [{"name": "X", "color": None}, {"name": "Y", "color": None}])
        self.assertTrue(report[0][1].startswith("not fixed"))
        self.assertEqual(report[1], (1, "name fixed"))
        self.assertEqual(game.boxes[0]["name"], "A")
        self.assertEqual(game.calls.count("Save"), 1)
        self.assertTrue(UF.summary(report)[1])

    def test_a_forbidden_step_ends_the_run(self):
        game = FakeFixer(boxes("A", "B"), fail={0: "forbidden"})
        report = UF.fix(game, [{"name": "X", "color": None}, {"name": "Y", "color": None}])
        self.assertEqual(report[-1], (None, "no"))
        self.assertNotIn(("open", 1), game.calls)
        self.assertIn("close settings", game.calls)

    def test_the_list_closing_ends_the_run(self):
        game = FakeFixer(boxes("A", "B"))
        names = game.row_names()
        seen = iter([names, names, []])
        game.row_names = lambda: next(seen, [])
        report = UF.fix(game, [{"name": "X", "color": None}, {"name": "Y", "color": None}])
        self.assertEqual(report[-1], (None, "the Item Depository List closed"))
        self.assertNotIn(("open", 1), game.calls)

    def test_never_close_all(self):
        f = Guards.fixer(None)
        for call in (f.close_all, f.close_depository):
            with self.assertRaises(S.Forbidden):
                call()

    def test_stop(self):
        game = FakeFixer(boxes("A", "B"))
        report = UF.fix(game, [{"name": "X", "color": None}, {"name": "Y", "color": None}], stop=lambda: True)
        self.assertEqual(report, [(None, "stopped")])

    def test_an_open_settings_window_is_closed_first(self):
        game = FakeFixer(boxes("A"))
        game.settings = "old"
        UF.fix(game, [{"name": "X", "color": None}])
        self.assertEqual(game.calls[:2], ["close settings", "close boxes"])


class Rows(unittest.TestCase):
    def test_clean(self):
        rows = UF.clean([{"name": "  Gear ", "color": [1, 2, 3]}, {"name": "x" * 50, "color": [1, 2, 300]}, "junk"])
        self.assertEqual(len(rows), 10)
        self.assertEqual(rows[0], {"name": "Gear", "color": [1, 2, 3]})
        self.assertEqual((len(rows[1]["name"]), rows[1]["color"]), (S.NAME_MOST, None))
        self.assertEqual(rows[2], {"name": "", "color": None})
        self.assertEqual(UF.clean(None)[9], {"name": "", "color": None})

    def test_name_problem(self):
        self.assertIsNone(UF.name_problem("Gear / Spare Rings"))
        self.assertTrue(UF.name_problem("a\tb"))
        self.assertTrue(UF.name_problem("x" * (S.NAME_MOST + 1)))

    def test_read_from_the_game(self):
        names = [f"Box {i}" for i in range(10)]
        rows, note = UF.merge_read([], names, ("Box 3", [5, 6, 7]))
        self.assertEqual([r["name"] for r in rows], names)
        self.assertEqual(rows[3]["color"], [5, 6, 7])
        self.assertIn("box 4's color", note)
        rows, note = UF.merge_read(rows, ["Same"] * 10, ("Same", [1, 1, 1]))
        self.assertIn("matches 10 boxes", note)
        self.assertEqual(rows[3]["color"], [5, 6, 7])           # (kept)


class Guards(unittest.TestCase):
    """The UI Fixer never touches an item, never clicks Reset or Take Out, and types only into the
    name box while it has the text cursor."""

    def fixer(self):
        f = S.FixerInput.__new__(S.FixerInput)
        f.__dict__.update(_g=mock.Mock(), _gui=mock.Mock(), _inp=None, _allowed=frozenset(), _scan=(0.0, {}),
                          notify=None, stop=lambda: False, _hwnd=None, list_needed=True, _box_item=None)
        return f

    def test_no_items(self):
        f = self.fixer()
        for call in (lambda: f.swap_in(0, "A", 1, 2, 3), lambda: f.take_out(0, "A", 1, 3),
                     lambda: f.allow_items({1})):
            with self.assertRaises(S.Forbidden):
                call()

    def test_only_settings_save_and_close_are_clicked(self):
        f = self.fixer()
        f._parts = lambda window, cls, depth=3: []
        for caption, allowed in (("Reset", S.SETTINGS_BUTTONS), ("Take Out", (S.BOX_SETTINGS_BUTTON,)),
                                 ("Close All", S.SETTINGS_BUTTONS)):
            with self.assertRaises(S.Forbidden):
                f._button("w", caption, allowed)
        self.assertIsNone(f._button("w", "Save", S.SETTINGS_BUTTONS))
        self.assertNotIn("Reset", S.SETTINGS_BUTTONS)

    def test_keys_only_into_the_name_box_with_the_text_cursor(self):
        f = self.fixer()
        pressed = []
        with mock.patch.object(S, "_key", lambda vk, up: pressed.append(vk)), \
                mock.patch.object(S, "user_active", lambda: False), mock.patch.object(S.time, "sleep"):
            f._focused = lambda box: False
            with self.assertRaises(S.Stop):
                f._press("box", 0x41)
            f._focused = lambda box: True
            for vk in (0x0D, 0x1B, 0x09, 0x70, 0x2E, 0x11, 0x12):     # Enter, Escape, Tab, F1, Delete, Ctrl, Alt
                with self.assertRaises(S.Forbidden):
                    f._press("box", vk)
            self.assertEqual(pressed, [])
            f._press("box", 0x41, shift=True)
            self.assertEqual(pressed, [S.VK_SHIFT, 0x41, 0x41, S.VK_SHIFT])
            with self.assertRaises(S.Forbidden):
                f._type_letter("box", "\n")
        with mock.patch.object(S, "user_active", lambda: True):
            with self.assertRaises(S.Stop):
                f._press("box", 0x41)

    def test_ctrl_a_then_typing_and_letter_by_letter_where_it_didnt_take(self):
        f = self.fixer()
        keys, text = [], {"now": "Rental Item Depot 2"}
        f._name_box = lambda window: "box"
        f._click = lambda control: None
        f._focused = lambda box: True
        f._text = lambda control, at: text["now"]
        selected = {"all": True}

        def key(vk, up):
            keys.append((vk, up))
            if up:
                return
            if vk == S.VK_A and (S.VK_CONTROL, False) in keys[-3:] and selected["all"]:
                text["picked"] = True
            elif vk == S.VK_BACK:
                text["now"] = text["now"][:-1]
            elif vk not in (S.VK_CONTROL, S.VK_SHIFT, S.VK_END):
                ch = chr(vk) if keys[-2:-1] != [(S.VK_SHIFT, False)] else chr(vk).upper()
                if text.pop("picked", False):
                    text["now"] = ""
                text["now"] += ch.lower() if (S.VK_SHIFT, False) not in keys[-2:] else ch

        with mock.patch.object(S, "_key", key), mock.patch.object(S, "user_active", lambda: False), \
            mock.patch.object(S.time, "sleep"):
            f.set_name("w", "gear")
            self.assertEqual(text["now"], "gear")
            self.assertNotIn(S.VK_BACK, [vk for vk, _ in keys])          # (no letter-by-letter clearing)
            selected["all"], keys[:] = False, []
            text["now"] = "old"
            f.set_name("w", "mats")
            self.assertEqual(text["now"], "mats")
            self.assertIn(S.VK_BACK, [vk for vk, _ in keys])

    def test_a_settings_window_that_closed_itself(self):
        f = self.fixer()
        shown = iter([True, True, False])
        f._g.reads.shown = lambda w: next(shown, False)
        f._button = mock.Mock(return_value=None)
        with mock.patch.object(S.time, "sleep"):
            self.assertTrue(f.close_settings("w"))
        f._button.assert_not_called()                                      # (gone before Close was looked for)

    def test_no_name_to_type(self):
        f = self.fixer()
        for name in ("", "x" * (S.NAME_MOST + 1), "a\nb"):
            with self.assertRaises(S.Forbidden):
                f.set_name("w", name)

    def test_the_game_and_the_reader(self):
        class Game:
            m = None
            _input = None

            def __getattr__(self, name):
                return lambda *a, **k: name

        g = S.FixerGame(Game())
        for name in ("open_inventory", "_double_click_item", "force_discard", "use_item"):
            with self.assertRaises(S.Forbidden):
                getattr(g, name)
        self.assertEqual(g.begin_command(), "begin_command")
        with self.assertRaises(S.Forbidden):
            S.fixer_input(S.EquipGame(Game()))
        with mock.patch.object(S.I, "Gui", lambda m: mock.Mock()):
            reader = S.FixerReader(g)
        for call in (lambda: reader._click("c"), lambda: reader.open_box("A", 0), lambda: reader.set_name("w", "A"),
                     lambda: reader.set_color("w", [1, 2, 3]), lambda: reader.close_all(), lambda: reader.swap_in(),
                     lambda: reader._pinned_click(1), lambda: reader._select_all("b"),
                     lambda: reader.close_box_window("w"), lambda: reader.anything):
            with self.assertRaises(S.Forbidden):
                call()
        with self.assertRaises(S.Forbidden):
            S.FixerReader(S.ReadOnlyGame(Game()))


class Page(unittest.TestCase):
    def test_on_the_tools_tab(self):
        from imagine_overlay import app as A
        self.assertIn(("fixer", "UI Fixer"), A.App.TOOL_TABS)
        self.assertIn("ui_fixer_boxes", A.CHARACTER_DEFAULTS)

    def test_rows_saved_and_checked(self):
        import tkinter as tk
        import types
        from imagine_overlay import theme as T, ui_fixer_page as P
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        T.setup_styles(root) if hasattr(T, "setup_styles") else None
        chars, saved = {"Hero": {}}, []
        app = types.SimpleNamespace(current="Hero", clients={}, char_settings=lambda n: chars[n],
                                    save_settings=lambda: saved.append(1),
                                    _section=lambda parent, title, sub=None: tk.Frame(parent))
        page = P.UiFixerPage(app, root)
        page.v_names[0].set("Gear")
        for v, x in zip(page.v_rgb[0], ("255", "0", "16")):
            v.set(x)
        page.save()
        self.assertEqual(chars["Hero"]["ui_fixer_boxes"][0], {"name": "Gear", "color": [255, 0, 16]})
        self.assertEqual(page.swatches[0].cget("bg"), "#ff0010")
        page.v_rgb[1][0].set("300")
        self.assertTrue(page.rows()[1])
        page.fix()                                            # (no client: says so, starts nothing)
        self.assertIsNone(page.running)
        page.load()
        self.assertEqual(page.v_names[0].get(), "Gear")


if __name__ == "__main__":
    unittest.main()

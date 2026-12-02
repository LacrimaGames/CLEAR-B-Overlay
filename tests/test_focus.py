"""A clicked search box keeps the keyboard, the cursor on its panel or not, until a click elsewhere."""
import types
import unittest

from imagine_overlay.buffs import overlay as OV


def overlay(typing_shown=True):
    released = []
    panel = types.SimpleNamespace(winfo_viewable=lambda: typing_shown)
    o = types.SimpleNamespace(
        focused=("panel window", 1), typing=panel, panel=None, unlocked=False,
        client=types.SimpleNamespace(hwnd=5),
        top=types.SimpleNamespace(winfo_pointerxy=lambda: (0, 0)),
        pointer_over_us=lambda x, y: False, _release=lambda keep_focus=False: released.append(1))
    return o, released


class Typing(unittest.TestCase):
    def test_the_keyboard_stays_while_typing(self):
        o, released = overlay()
        OV.BuffOverlay.give_back_focus(o)                 # (the cursor has left the panel)
        self.assertEqual(released, [])
        self.assertIsNotNone(o.typing)

    def test_a_closed_panel_gives_it_back(self):
        o, released = overlay(typing_shown=False)
        OV.BuffOverlay.give_back_focus(o)
        self.assertEqual(released, [1])
        self.assertIsNone(o.typing)

    def test_a_click_elsewhere_ends_the_typing(self):
        o, released = overlay()
        OV.BuffOverlay.outside_click(o, 10, 10, 5)        # (a click into the game)
        self.assertIsNone(o.typing)
        self.assertEqual(released, [1])


if __name__ == "__main__":
    unittest.main()

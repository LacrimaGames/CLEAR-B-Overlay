"""A clicked search box keeps the keyboard, the cursor on its panel or not, until a click elsewhere."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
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


class AnotherProgram(unittest.TestCase):
    """Reported: the overlays stayed over Microsoft Edge (opened by Open on website, or switched
    to while typing in a search box): "focused" was never let go of."""

    def setUp(self):
        self.front = {"ours": False, "game": False}
        for name, f in (("app_in_front", lambda: self.front["ours"]),
                        ("in_front", lambda hwnd: self.front["game"]),
                        ("set_activatable", lambda w, on: None)):
            self.addCleanup(setattr, OV, name, getattr(OV, name))
            setattr(OV, name, f)

    def test_a_browser_in_front_lets_go_of_the_keyboard(self):
        o, released = overlay()
        o.client.label = lambda: "Hero"
        self.assertTrue(OV.BuffOverlay.focus_gone_elsewhere(o))
        self.assertIsNone(o.focused)
        self.assertIsNone(o.typing)
        self.assertEqual(released, [])                     # (the focus isn't taken back)

    def test_not_while_ours_or_the_game_is_in_front(self):
        for where in ("ours", "game"):
            o, _ = overlay()
            self.front.update(ours=where == "ours", game=where == "game")
            self.assertFalse(OV.BuffOverlay.focus_gone_elsewhere(o))
            self.assertIsNotNone(o.focused)

    def test_the_panels_dont_count_a_stale_focus(self):
        from imagine_overlay import tank as TK
        self.addCleanup(setattr, TK, "app_in_front", TK.app_in_front)
        self.addCleanup(setattr, TK, "wine_mode", TK.wine_mode)
        TK.wine_mode = lambda: False
        TK.app_in_front = lambda: False
        panel = types.SimpleNamespace(client=types.SimpleNamespace(buffs=types.SimpleNamespace(focused=("w", 1))),
                                      top=None)
        self.assertFalse(TK.GamePanel._ours_in_front(panel))
        TK.app_in_front = lambda: True
        self.assertTrue(TK.GamePanel._ours_in_front(panel))


if __name__ == "__main__":
    unittest.main()

"""Wine mode (winutil.WINE): what the app leaves alone when it runs through Wine (Linux)."""
import types
import unittest

from imagine_overlay import tank as TK, winutil as W
from imagine_overlay.buffs import overlay as O
from imagine_overlay.overlays import buttons as BT


class WineMode(unittest.TestCase):
    def setUp(self):
        self.addCleanup(W.WINE.update, mode=False)

    def styles(self, hover, unlocked=False, bar=False):
        """The click-through the overlay window gets, with the cursor on a button or not (`bar`:
        a bar of buttons, CLICKS_IN_WINE)."""
        applied = []
        real = BT.overlay_style
        BT.overlay_style = lambda top, click_through=False: applied.append(click_through)
        self.addCleanup(setattr, BT, "overlay_style", real)
        part = types.SimpleNamespace(click_through=None, hover=hover, top=None, CLICKS_IN_WINE=bar,
                                     owner=lambda: types.SimpleNamespace(unlocked=unlocked))
        BT.HasButtons.mouse_style(part)
        return applied

    def test_off_on_windows(self):
        self.assertFalse(W.wine_mode())
        self.assertEqual(self.styles(hover="gear"), [False])        # a button takes the click

    def test_the_overlays_always_let_clicks_through(self):
        W.WINE["mode"] = True
        self.assertEqual(self.styles(hover="gear"), [True])
        self.assertEqual(self.styles(hover="gear", unlocked=True), [False])   # unlocked: they take clicks

    def test_the_bars_take_clicks_on_their_buttons(self):
        from imagine_overlay.overlays.gear_sets import GearSetsBar
        from imagine_overlay.teleport.hotbar import GroupBar, Hotbar
        self.assertTrue(GearSetsBar.CLICKS_IN_WINE and Hotbar.CLICKS_IN_WINE and GroupBar.CLICKS_IN_WINE)
        self.assertFalse(BT.HasButtons.CLICKS_IN_WINE)
        W.WINE["mode"] = True
        self.assertEqual(self.styles(hover="set1", bar=True), [False])        # on a button: its click
        self.assertEqual(self.styles(hover=None, bar=True), [True])           # elsewhere: the game's

    def test_no_focus_moved(self):
        W.WINE["mode"] = True
        overlay = types.SimpleNamespace(focused=None, client=types.SimpleNamespace(hwnd=1))
        O.BuffOverlay.take_focus(overlay, "window")
        self.assertIsNone(overlay.focused)

    def test_our_windows_count_as_ours(self):
        panel = TK.GamePanel(types.SimpleNamespace(), types.SimpleNamespace(buffs=None))
        real = TK.app_in_front
        TK.app_in_front = lambda: True                   # (a click made one of ours active)
        self.addCleanup(setattr, TK, "app_in_front", real)
        self.assertFalse(panel._ours_in_front())          # Windows: only its own window, or the overlay's focus
        W.WINE["mode"] = True
        self.assertTrue(panel._ours_in_front())

    def test_wine_seen_or_not(self):
        self.assertIsNone(W.wine_version())                # (these tests run on Windows)
        self.assertIn("Windows", W.system_name())


if __name__ == "__main__":
    unittest.main()


class OnScreenAim(unittest.TestCase):
    """Wine mode: a control whose middle is off the screen is aimed at where it is on it."""

    def setUp(self):
        from imagine_overlay import safety as S
        self.S = S
        real = S._screens
        S._screens = lambda: [(0, 0, 1024, 768)]
        self.addCleanup(setattr, S, "_screens", real)
        # (game pixels = screen pixels here: the window at the screen's corner, not stretched)
        self.inp = types.SimpleNamespace(_to_screen=lambda px, py: (px, py))

    def aim(self, place):
        x, y, w, h = place
        middle = (x + w / 2, y + h / 2)
        return self.S.EquipInput._on_screen_target(self.inp, place, middle, middle)

    def test_a_row_at_the_bottom_edge(self):
        target, game_point = self.aim((800, 760, 100, 30))       # middle at y 775, the screen ends at 768
        self.assertEqual(target, (850, 764))
        self.assertEqual(game_point, (850, 764))

    def test_on_the_screen_unchanged(self):
        self.assertEqual(self.aim((100, 100, 50, 20)), ((125, 110), (125, 110)))

    def test_too_little_on_the_screen_unchanged(self):
        self.assertEqual(self.aim((800, 767, 100, 30)), ((850, 782), (850, 782)))   # 1 pixel on it


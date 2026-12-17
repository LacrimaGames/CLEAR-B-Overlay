"""A depository window moved by its title bar (safety.EquipInput._drag_window): the whole bar is
tried, middle first, never a spot inside an inventory window, at most TITLE_TRIES of them."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import types
import unittest
from unittest import mock

from imagine_overlay import safety as S

WINDOW, INVENTORY, CLOSE = 0x100, 0x200, 0x300
# a box's window at (0, 400), 370 wide, its × at the right of its title bar (scale 1)
RECTS = {WINDOW: (0, 400, 370, 327), CLOSE: (340, 404, 12, 12)}


def equip_input(inventory_rect):
    inp = S.EquipInput.__new__(S.EquipInput)
    rects = {**RECTS, INVENTORY: inventory_rect}
    inp._gui = types.SimpleNamespace(geometry=lambda c: (rects[c], None))
    inp._g = types.SimpleNamespace(reads=types.SimpleNamespace(
        children=lambda c: [CLOSE] if c == WINDOW else [], shown=lambda c: True))
    inp._inventories = lambda: [INVENTORY]
    return inp


class TitleSpots(unittest.TestCase):
    def test_the_whole_bar_middle_first(self):
        spots = equip_input((0, 0, 1, 1))._title_spots(WINDOW)
        xs = [x for x, _ in spots]
        left, right = S.TITLE_CLEAR_LEFT, 340 - 6
        self.assertAlmostEqual(min(xs), left)
        self.assertAlmostEqual(max(xs), right)
        self.assertLessEqual(max(b - a for a, b in zip(sorted(xs), sorted(xs)[1:])), S.SPOT_STEP)
        self.assertAlmostEqual(xs[0], (left + right) / 2, delta=S.SPOT_STEP)       # (the middle first)
        self.assertTrue(all(y == 400 + S.TITLE_BAR_AT_100 / 2 for _, y in spots))

    def drag(self, inventory_rect, on_title=lambda: True):
        inp = equip_input(inventory_rect)
        glided = []

        def glide(px, py):
            glided.append((px, py))
            return True
        inp._glide_point = glide
        inp._on_title = lambda window: on_title()
        moved = {"done": False}

        def geometry(c):
            if c == WINDOW and moved["done"]:
                return (0, 435, 370, 327), None
            return equip_input(inventory_rect)._gui.geometry(c)
        with mock.patch.object(S, "user_active", lambda: False), mock.patch.object(S, "_pin", lambda *a: None), \
                mock.patch.object(S, "_unpin", lambda: None), mock.patch.object(S, "_cursor", lambda: (0, 0)), \
                mock.patch.object(S, "_pause", lambda s: None), \
                mock.patch.object(S, "_left_button", lambda down: moved.update(done=moved["done"] or down)):
            inp._gui = types.SimpleNamespace(geometry=geometry)
            inp._drag_window(WINDOW, 0, 35)
        return glided

    def test_a_bar_partly_under_the_inventory_taken_by_its_free_part(self):
        # (the inventory covers the bar's left 250 pixels: before, the 5 fixed spots were all under it)
        glided = self.drag((0, 300, 250, 120))
        self.assertGreater(glided[0][0], 250)

    def test_a_bar_wholly_under_the_inventory_nothing_pressed(self):
        with self.assertRaisesRegex(S.Stop, "title bar is obscured"):
            self.drag((0, 300, 370, 120))

    def test_at_most_title_tries_places(self):
        glided = []
        with self.assertRaisesRegex(S.Stop, "title bar is obscured"):
            inp = equip_input((0, 0, 1, 1))
            inp._glide_point = lambda px, py: glided.append(px) or True
            inp._on_title = lambda window: False
            inp._drag_window(WINDOW, 0, 35)
        self.assertEqual(len(glided), S.TITLE_TRIES)


if __name__ == "__main__":
    unittest.main()

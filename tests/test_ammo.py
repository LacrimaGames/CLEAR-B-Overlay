"""The durability tracker and what goes in the Ammo slot; box names kept across restarts."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import unittest

from imagine_overlay import app, gear as GR


class Ammo(unittest.TestCase):
    def test_what_goes_in_the_ammo_slot_has_no_durability(self):
        self.assertTrue(GR.is_ammo(2750))          # an attack book
        self.assertTrue(GR.is_ammo(2707))          # bullets
        self.assertFalse(GR.is_ammo(2805))         # a sword

    def test_days_left(self):
        a = GR.Ammo(49, 2729, "Cursed Bullet (Buster)", 1_000_000)
        self.assertEqual(a.left_text(now=1_000_000 - 3.4 * 86400), "3 days left")
        self.assertEqual(a.left_text(now=1_000_000 - 86400), "1 day left")
        self.assertEqual(a.left_text(now=1_000_000 - 5 * 3600), "5 h left")
        self.assertEqual(a.left_text(now=1_000_001), "expired")


class Kept(unittest.TestCase):
    def test_the_depository_box_names_survive_a_restart(self):
        got = app._checked({"depository_boxes": ["Item Depository", "Farming", 3]}, app.CHARACTER_DEFAULTS)
        self.assertEqual(got["depository_boxes"], ["Item Depository", "Farming"])

    def test_saved_gear_sets_are_kept_as_they_are(self):
        sets = [{"name": "Farming", "icon": "xp", "pieces": [[5, 6919, 800, 0, 0]]}]
        got = app._checked({"gear_sets": sets + ["junk"]}, app.CHARACTER_DEFAULTS)
        self.assertEqual(got["gear_sets"], sets)


if __name__ == "__main__":
    unittest.main()

"""Own pictures for the teleport hotbar's places (teleport/own_pictures.py)."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import os
import shutil
import struct
import tempfile
import tkinter as tk
import unittest

from imagine_overlay.teleport import own_pictures as OWN, places as P


def dib(w, h, bits=32, color=(10, 20, 30), top_down=False):
    """A clipboard bitmap (BITMAPINFOHEADER and pixels) of one colour."""
    step = bits // 8
    stride = (w * bits + 31) // 32 * 4
    row = bytes([color[2], color[1], color[0]] + ([255] if bits == 32 else [])) * w
    row += b"\0" * (stride - len(row))
    header = struct.pack("<IiiHHIIiiII", 40, w, -h if top_down else h, 1, bits, 0, stride * h, 0, 0, 0, 0)
    return header + row * h


class OwnPictures(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        real = OWN.FOLDER
        OWN.FOLDER = self.folder
        self.addCleanup(setattr, OWN, "FOLDER", real)

    def test_a_clipboard_bitmap_becomes_a_picture(self):
        for bits, top_down in ((32, False), (24, False), (24, True)):
            image = OWN.from_dib(self.root, dib(30, 20, bits, top_down=top_down))
            self.assertEqual((image.width(), image.height()), (30, 20))
            self.assertEqual(tuple(image.get(5, 5)), (10, 20, 30))
        self.assertIsNone(OWN.from_dib(self.root, dib(4, 4, bits=8)))     # (a palette: not taken)
        self.assertIsNone(OWN.from_dib(self.root, b"short"))

    def test_saved_square_and_96_and_it_wins_over_the_apps_picture(self):
        place = ("Home III", "Home Point")
        self.assertEqual(P.icon_path(place) != OWN.path_of(place), True)
        wide = OWN.from_dib(self.root, dib(400, 250, 24))
        OWN.save(self.root, place, wide)
        saved = tk.PhotoImage(master=self.root, file=OWN.path_of(place))
        self.assertEqual((saved.width(), saved.height()), (OWN.SIZE, OWN.SIZE))
        self.assertEqual(P.icon_path(place), OWN.path_of(place))
        self.assertTrue(OWN.forget(place))
        self.assertFalse(OWN.forget(place))
        self.assertNotEqual(P.icon_path(place), OWN.path_of(place))

    def test_a_tiny_picture_is_made_bigger(self):
        place = ("Dungeons", "Celu Tower")
        OWN.save(self.root, place, OWN.from_dib(self.root, dib(10, 12, 24)))
        saved = tk.PhotoImage(master=self.root, file=OWN.path_of(place))
        self.assertEqual((saved.width(), saved.height()), (OWN.SIZE, OWN.SIZE))

    def test_every_place_has_its_own_file(self):
        a, b = OWN.path_of(("Shibuya Field", "Yagiya")), OWN.path_of(("Ueno Field", "Yagiya"))
        self.assertNotEqual(a, b)
        self.assertTrue(os.path.basename(a).endswith(".png"))


if __name__ == "__main__":
    unittest.main()

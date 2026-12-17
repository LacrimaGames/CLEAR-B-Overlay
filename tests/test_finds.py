"""Remembered finds (finds.py), the canvas item list and background flag lookups (bazaar.py)."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import os
import tempfile
import tkinter as tk
import types
import unittest

from imagine_overlay import bazaar as BZ, finds as F


class Finds(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "finds.json")

    def test_kept_for_the_running_game_only(self):
        me = os.getpid()                                   # (a process that surely runs)
        self.assertIsNone(F.get(me, "bazaar", self.path))
        F.put(me, "bazaar", [123, 456], self.path)
        F.put(me, "tank", 789, self.path)
        self.assertEqual(F.get(me, "bazaar", self.path), [123, 456])
        self.assertEqual(F.get(me, "tank", self.path), 789)
        self.assertIsNone(F.get(999999, "bazaar", self.path))          # no such process

    def test_an_older_process_with_the_same_pid_isnt_it(self):
        me = os.getpid()
        real = F.started
        F.put(me, "tank", 1, self.path)
        F.started = lambda pid: 12345                       # the same pid, started at another time
        self.addCleanup(setattr, F, "started", real)
        self.assertIsNone(F.get(me, "tank", self.path))

    def test_only_the_newest_kept(self):
        real = F.started
        F.started = lambda pid: 1
        self.addCleanup(setattr, F, "started", real)
        for pid in range(F.KEEP + 3):
            F.put(pid, "tank", pid, self.path)
        self.assertIsNone(F.get(0, "tank", self.path))
        self.assertEqual(F.get(F.KEEP + 2, "tank", self.path), F.KEEP + 2)


class Flags(unittest.TestCase):
    def test_looked_up_once_and_kept(self):
        calls = []
        flags = BZ.ItemFlags(mem=None)                      # (no pid: looked up right away)
        flags._read = lambda item, m=None: calls.append(item) or 3
        self.assertIs(flags.peek(5), BZ.MISSING)
        flags.fetch([5, 6])
        self.assertEqual((flags.peek(5), flags.peek(6), flags(5)), (3, 3, 3))
        self.assertEqual(calls, [5, 6])


class Lists(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("no display")
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.opened = []
        panel = types.SimpleNamespace(icon=lambda item, size=20: None, icon_ready=lambda item: True, _open=lambda i, n: self.opened.append(i),
                                      price_text=lambda item: ("≈ 3M", "#9b9bab"))
        self.list = BZ.ItemList(panel, self.root)
        self.list.pack()

    def texts(self):
        c = self.list.canvas
        return [c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text"]

    def test_rows_and_only_amounts_redrawn(self):
        rows = [("title", "In your bazaar"), ("item", 1, "White Shoes", 2), ("item", 2, "Repair Kit", 9)]
        self.list.show(rows)
        self.assertIn("White Shoes", self.texts())
        ids = self.list.canvas.find_all()
        self.list.show([rows[0], ("item", 1, "White Shoes", 3), rows[2]])
        self.assertEqual(self.list.canvas.find_all(), ids)          # the same items: only a number changed
        self.assertIn("3", self.texts())
        self.list.show(rows[:2])                                    # one gone: drawn again
        self.assertNotIn("Repair Kit", self.texts())

    def test_check_opens_the_item(self):
        self.list.show([("item", 27729, "Pursuit Idemu (Demon) DT", None)])
        check = next(i for i in self.list.links)
        self.list.canvas.find_withtag = lambda tag: (check,)
        self.list._click(None)
        self.assertEqual(self.opened, [27729])

    def test_long_names_shortened_and_scrolling(self):
        self.list.show([("item", i, "A very long item name that goes on and on and on " * 2, i) for i in range(40)])
        name = next(t for t in self.texts() if t.startswith("A very"))
        self.assertTrue(name.endswith("…"))
        self.assertTrue(self.list.scrolling)                         # 40 rows: it scrolls
        self.list.show([("item", 1, "One", 1)])
        self.assertFalse(self.list.scrolling)


if __name__ == "__main__":
    unittest.main()

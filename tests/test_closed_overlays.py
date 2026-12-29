"""An overlay closed from outside (Alt+F4 while the pointer is on its buttons): its window was gone
for good, and the character's overlays after it stopped updating until a restart (2026-12-28)."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import ctypes
import glob
import os
import re
import tkinter as tk
import types
import unittest

from test_arrange import Fixture
from imagine_overlay import app as A
from imagine_overlay.buffs import overlay as OV
from imagine_overlay.winutil import toplevel_hwnd

WM_CLOSE = 0x0010
PACKAGE = os.path.dirname(A.__file__)
# Borderless windows that aren't overlays over the game: a tooltip in the app (gone when the pointer
# leaves), and the tours' card (over the app's own window).
NOT_OVERLAYS = {"theme.py", "whatsnew.py"}


def ask_to_close(window):
    """What Alt+F4 sends."""
    ctypes.windll.user32.SendMessageW(ctypes.c_void_p(toplevel_hwnd(window)), WM_CLOSE, 0, 0)
    window.master.update()


class CantBeClosed(Fixture):
    def test_every_overlay_stays(self):
        self.ov.splash._build()
        self.ov.bar._hover()                                  # (makes its tooltip)
        windows = [w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel) and w.overrideredirect()]
        self.assertGreater(len(windows), 15)
        for w in windows:
            title = w.title()
            ask_to_close(w)
            self.assertTrue(w.winfo_exists(), title)

    def test_the_quick_settings_close_as_with_their_x(self):
        self.addCleanup(setattr, OV, "client_origin_and_size", OV.client_origin_and_size)
        OV.client_origin_and_size = lambda hwnd: (0, 0, 1000, 800)
        self.ov.toggle_panel("bar", types.SimpleNamespace(winfo_rootx=lambda: 50, winfo_rooty=lambda: 50))
        panel = self.ov.panel
        self.assertIsNotNone(panel)
        ask_to_close(panel.top)
        self.assertIsNone(self.ov.panel)                      # (not left behind, closed underneath us)
        self.assertFalse(panel.top.winfo_exists())

    def test_every_borderless_window_is_covered(self):
        for path in glob.glob(os.path.join(PACKAGE, "**", "*.py"), recursive=True):
            with open(path, encoding="utf-8") as f:
                text = f.read()
            name = os.path.basename(path)
            if name in NOT_OVERLAYS:
                continue
            borderless = len(re.findall(r"overrideredirect\(True\)", text))
            self.assertEqual(borderless, len(re.findall(r"^ +not_closable\(", text, re.M)), name)


class OneBroken(Fixture):
    def broken(self, name="quest_panel"):
        """That overlay as it was that day: shown, and its window gone."""
        part = getattr(self.ov, name)
        part.visible = True
        part.top.destroy()
        return part

    def test_hiding_goes_on_to_the_others(self):
        part = self.broken("target")
        after = self.ov.clock
        after.visible = True
        with self.assertLogs(level="ERROR") as logged:
            self.ov._hide()
        self.assertFalse(after.visible)
        self.assertFalse(part.visible)                        # (nothing left to hide: not tried again)
        self.assertEqual(len(logged.records), 1)
        with self.assertNoLogs(level="ERROR"):
            self.ov._hide()

    def test_showing_goes_on_to_the_others(self):
        shown = []
        names = ("target", "focus", "callouts", "recap", "bag", "supplies", "run", "party", "durability",
                 "gear_sets", "dungeon_guide", "quest_panel", "clock", "teleport_window")

        def fails():
            raise tk.TclError("bad window path name")
        for n in names:
            show = fails if n == "focus" else (lambda n=n: shown.append(n))
            setattr(self.ov, n, types.SimpleNamespace(show=show, hide=lambda: None))
        self.ov.bar.show_rows = lambda rows: shown.append("bar")
        self.ov._show_list, self.ov.booted = lambda s: fails(), True
        with self.assertLogs(level="ERROR"):
            self.ov._show_all(self.s)
        self.assertEqual(shown, ["bar"] + [n for n in names if n != "focus"])

    def test_the_same_error_is_logged_once_a_minute(self):
        def fails():
            raise tk.TclError("bad window path name")
        now = [1000.0]
        self.addCleanup(setattr, OV, "time", OV.time)
        OV.time = types.SimpleNamespace(monotonic=lambda: now[0])
        with self.assertLogs(level="ERROR") as logged:
            for _ in range(100):
                self.ov._each(self.ov.bar, fails)
            self.assertEqual(len(logged.records), 1)
            self.ov._each(self.ov.clock, fails)               # (another overlay: its own)
            self.assertEqual(len(logged.records), 2)
            now[0] += OV.FAILED_AGAIN
            self.ov._each(self.ov.bar, fails)
            self.assertEqual(len(logged.records), 3)

    def test_one_characters_cast_never_stops_the_others(self):
        looked = []

        def watch(app, c, turn):
            looked.append(c.name)
            if c.name == "A":
                raise tk.TclError("bad window path name")
        self.addCleanup(setattr, A, "watch_cast", A.watch_cast)
        A.watch_cast = watch
        clients = {i: types.SimpleNamespace(name=n, label=lambda n=n: n) for i, n in enumerate("AB")}
        app = types.SimpleNamespace(closing=False, settings={}, clients=clients, _cast_tick=None,
                                    root=types.SimpleNamespace(after=lambda *a: None))
        with self.assertLogs(level="ERROR"):
            A.App._cast_tick(app)
        self.assertEqual(looked, ["A", "B"])


if __name__ == "__main__":
    unittest.main()

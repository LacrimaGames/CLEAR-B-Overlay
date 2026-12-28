"""The teleport's skill hotbar page: reading the page the game shows, the guard that only lets its
▲ and ▼ be clicked, turning it to the Ariadne skill's page and back (fake game, no game needed)."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_teleport as TT                    # noqa: E402  (as a module: its tests aren't run twice)

bundle_installed = TT.bundle_installed


class FakeHotbar:
    """The skill hotbar: a slot, the page number "01".."10" and its ▲ ▼. `up_step`: what ▲ does
    to the page; `wraps`: 10 -> 1 and 1 -> 10; `turns`: whether the arrows do anything."""
    BAR, NUMBER, UP, DOWN, SLOT = 5000, 5001, 5002, 5003, 5004

    def __init__(self, S, page=1, up_step=1, wraps=True, turns=True):
        self.S, self.page, self.up_step, self.wraps, self.turns = S, page, up_step, wraps, turns
        self.clicks = []
        self.text = None                 # what the number shows instead of the page, if set
        self.ignore = 0                  # clicks to come that do nothing (the game still loading)

    def owns(self, o):
        return 5000 <= o < 6000

    def read(self, at, size):
        if at == self.NUMBER + self.S.HOTBAR_TEXT_AT:
            shown = self.text if self.text is not None else f"{self.page:02d}"
            return shown.encode("utf-16-le")[:size]
        raise OSError(f"unreadable {at:#x}")

    def u32(self, at):
        if at == self.NUMBER + self.S.HOTBAR_LENGTH_AT:
            return len(self.text if self.text is not None else f"{self.page:02d}")
        raise OSError(f"unreadable {at:#x}")

    def cls(self, o):
        S = self.S
        return {self.BAR: S.HOTBAR_CLASS, self.NUMBER: S.HOTBAR_NUMBER_CLASS, self.UP: S.HOTBAR_ARROW_CLASS,
                self.DOWN: S.HOTBAR_ARROW_CLASS, self.SLOT: 0x16EC0E0}.get(o, 1)

    def rect(self, o):
        return {self.BAR: (478, 880, 477, 81), self.NUMBER: (935, 926, 16, 7), self.UP: (933, 903, 19, 19),
                self.DOWN: (933, 937, 19, 19), self.SLOT: (891, 922, 37, 37)}.get(o, (0, 0, 0, 0))

    def children(self, o):
        return [self.SLOT, self.NUMBER, self.DOWN, self.UP] if o == self.BAR else []

    def click(self, o):
        self.clicks.append("▲" if o == self.UP else "▼")
        if self.ignore:
            self.ignore -= 1
            return
        if not self.turns:
            return
        page = self.page + (self.up_step if o == self.UP else -self.up_step)
        if self.wraps:
            page = (page - 1) % self.S.HOTBAR_PAGES + 1
        self.page = max(1, min(self.S.HOTBAR_PAGES, page))


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class ThePageNumber(unittest.TestCase):
    def setUp(self):
        from imagine_overlay import safety as S
        self.S, self.h = S, FakeHotbar(S)

    def page(self, text):
        self.h.text = text
        g = type("G", (), {"m": self.h})()
        return self.S.hotbar_page(g, self.h.NUMBER)

    def test_reads_01_to_10(self):
        self.assertEqual([self.page(f"{n:02d}") for n in range(1, 11)], list(range(1, 11)))

    def test_anything_else_is_unreadable(self):
        for text in ("00", "11", "99", "", "1a", "100", "--"):
            self.assertIsNone(self.page(text), text)


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class OnlyItsArrows(unittest.TestCase):
    """TeleportInput.click_hotbar_arrow: the shown hotbar's ▲ and ▼, nothing else."""

    def setUp(self):
        from imagine_overlay import safety as S
        self.S, h = S, FakeHotbar(S)
        self.h, self.hidden, self.clicked = h, set(), []
        self.inventory = None             # the inventory window's rect, while it is shown
        test = self

        class Reads:
            def children(self, o):
                return h.children(o)

            def shown(self, o):
                return o not in test.hidden

        class Game:
            m, reads = h, Reads()

        class Gui:
            def describe(self, o):
                return f"{o:#x} (class {h.cls(o):#x})"

            def geometry(self, o):
                return (test.inventory if o == 200 else h.rect(o)), None

        class Inp:
            def click_control(self, c, what):
                test.clicked.append(c)

        shown = S.shown
        S.shown = lambda g, n: 200 if n == S.INVENTORY_WINDOW and test.inventory else None
        self.addCleanup(lambda: setattr(S, "shown", shown))
        self.inp = S.TeleportInput(Game(), Inp(), Gui())

    def test_up_and_down(self):
        self.inp.click_hotbar_arrow(self.h.UP, self.h.BAR, what="▲")
        self.inp.click_hotbar_arrow(self.h.DOWN, self.h.BAR, what="▼")
        self.assertEqual(self.clicked, [self.h.UP, self.h.DOWN])

    def test_not_a_slot_or_the_number(self):
        for o in (self.h.SLOT, self.h.NUMBER, self.h.BAR, 999):
            with self.assertRaises(self.S.Forbidden, msg=o):
                self.inp.click_hotbar_arrow(o, self.h.BAR, what="x")
        self.assertEqual(self.clicked, [])

    def test_not_on_another_window(self):
        with self.assertRaises(self.S.Forbidden):
            self.inp.click_hotbar_arrow(self.h.UP, self.h.SLOT, what="x")
        self.assertEqual(self.clicked, [])

    def test_not_while_the_hotbar_is_hidden_or_unreadable(self):
        self.hidden.add(self.h.BAR)
        with self.assertRaises(self.S.Forbidden):
            self.inp.click_hotbar_arrow(self.h.UP, self.h.BAR, what="x")
        self.hidden.clear()
        self.h.text = "??"
        with self.assertRaises(self.S.Forbidden):
            self.inp.click_hotbar_arrow(self.h.UP, self.h.BAR, what="x")
        self.assertEqual(self.clicked, [])

    def test_not_under_the_inventory_window(self):
        self.inventory = (900, 850, 300, 400)              # over the arrows
        with self.assertRaises(self.S.Forbidden):
            self.inp.click_hotbar_arrow(self.h.UP, self.h.BAR, what="x")
        self.inventory = (1300, 300, 300, 400)             # elsewhere
        self.inp.click_hotbar_arrow(self.h.UP, self.h.BAR, what="▲")
        self.assertEqual(self.clicked, [self.h.UP])


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class TurningThePage(unittest.TestCase):
    """Teleporter.warp with the Ariadne skill's page: turned to it before the key, back after."""

    def setUp(self):
        from imagine_overlay import safety as S
        from imagine_overlay.teleport import core as C
        self.S, self.C = S, C
        self.w = TT.FakeWindow(C, S, TT.Warping.ENTRIES)
        self.used, self.keys, self.events = [], [], []
        for name, value in (("PAGE_TIMEOUT", 0.01), ("BACK_RETRY", 0.0)):
            old = getattr(C, name)
            setattr(C, name, value)
            self.addCleanup(setattr, C, name, old)
        sleep = C.time.sleep                  # (the real one: the fixture swaps it each time it's built)
        self.addCleanup(lambda: setattr(C.time, "sleep", sleep))

    def teleporter(self, h):
        t = TT.Warping.teleporter(self, {0: (5717, 1)})
        w, events = self.w, self.events
        for name in ("read", "u32", "rect", "cls", "children"):
            own, theirs = getattr(w, name), getattr(h, name)
            setattr(w, name, (lambda own, theirs: lambda o, *a: theirs(o, *a) if h.owns(o) else own(o, *a))(own, theirs))
        t.g.reads.find_control = lambda n: {7: w.WIN, 8: 4000, 9: h.BAR}.get(n)
        t.numbers["hotbar"] = 9

        def arrow(o, bar, what):
            assert bar == h.BAR and o in (h.UP, h.DOWN)
            h.click(o)
            events.append(("page", h.page))
        t.inp.click_hotbar_arrow = arrow
        press = t.inp.press_skill

        def pressed(key):
            events.append(("key", h.page))
            press(key)
        t.inp.press_skill = pressed
        return t

    def test_turned_to_the_page_and_back(self):
        for up_step in (1, -1):                       # whichever way ▲ goes
            with self.subTest(up_step=up_step):
                self.events.clear()
                h = FakeHotbar(self.S, page=7, up_step=up_step)
                t = self.teleporter(h)
                t.warp(("Home III", "Home Point"), skill_key="5", page=3)
                self.assertEqual(self.w.warped, ("Home Point", False))
                key_at = self.events.index(("key", 3))          # the key pressed on page 3
                self.assertEqual([e for e in self.events[:key_at] if e[0] == "page"][-1], ("page", 3))
                self.assertEqual(h.page, 7)                    # and back where it was
                self.assertLessEqual(len(h.clicks), 1 + 5 + 4)  # (the first shows which way ▲ goes)

    def test_it_learns_which_way_up_goes(self):
        h = FakeHotbar(self.S, page=5, up_step=-1)
        t = self.teleporter(h)
        t.warp(("Home III", "Home Point"), skill_key="5", page=8)
        self.assertEqual(t.numbers["up_step"], -1)
        h.clicks.clear()
        t.warp(("Home III", "Home Point"), skill_key="5", page=8)
        self.assertEqual(h.clicks, ["▼"] * 3 + ["▲"] * 3)     # straight there and back

    def test_at_the_end_of_a_bar_that_doesnt_wrap(self):
        h = FakeHotbar(self.S, page=1, up_step=-1, wraps=False)       # ▲ does nothing on page 1
        t = self.teleporter(h)
        t.warp(("Home III", "Home Point"), skill_key="5", page=4)
        self.assertIn(("key", 4), self.events)
        self.assertEqual(h.page, 1)

    def test_already_on_the_page(self):
        h = FakeHotbar(self.S, page=3)
        t = self.teleporter(h)
        t.warp(("Home III", "Home Point"), skill_key="5", page=3)
        self.assertEqual((h.clicks, self.keys), ([], ["5"]))

    def test_not_asked_for(self):
        h = FakeHotbar(self.S, page=7)
        t = self.teleporter(h)
        t.warp(("Home III", "Home Point"), skill_key="5", page=0)
        self.assertEqual((h.clicks, self.keys), ([], ["5"]))

    def test_never_with_a_thread_from_the_inventory(self):
        h = FakeHotbar(self.S, page=7)
        t = self.teleporter(h)
        t.warp(("Home III", "Home Point"), skill_key="", page=3)
        self.assertEqual((h.clicks, self.keys, self.used), ([], [], [0]))

    def test_turned_back_once_the_new_place_has_loaded(self):
        h = FakeHotbar(self.S, page=7)
        t = self.teleporter(h)
        confirm = t.inp.confirm_warp

        def yes(popup, place):
            confirm(popup, place)
            h.ignore = 3                          # loading: the first clicks back do nothing
        t.inp.confirm_warp = yes
        with self.assertNoLogs("teleport", "WARNING"):
            t.warp(("Home III", "Home Point"), skill_key="5", page=3)
        self.assertEqual(h.page, 7)

    def test_gives_up_turning_back_after_a_while(self):
        h = FakeHotbar(self.S, page=7)
        t = self.teleporter(h)
        confirm = t.inp.confirm_warp

        def yes(popup, place):
            confirm(popup, place)
            h.turns = False
        t.inp.confirm_warp = yes
        self.C.BACK_TIMEOUT, real = 0.05, self.C.BACK_TIMEOUT
        self.addCleanup(setattr, self.C, "BACK_TIMEOUT", real)
        with self.assertLogs("teleport", "WARNING") as logs:
            entries = t.warp(("Home III", "Home Point"), skill_key="5", page=3)
        self.assertTrue(entries)                  # the warp itself went through
        self.assertEqual(self.w.warped, ("Home Point", False))
        self.assertIn("couldn't turn the skill hotbar back to page 7", " ".join(logs.output))

    def test_arrows_that_dont_turn_stop_it_before_the_key(self):
        h = FakeHotbar(self.S, page=7, turns=False)
        t = self.teleporter(h)
        with self.assertRaises(self.C.Stop):
            t.warp(("Home III", "Home Point"), skill_key="5", page=3)
        self.assertEqual(self.keys, [])
        self.assertIsNone(self.w.warped)

    def test_an_unreadable_page_stops_it_before_the_key(self):
        h = FakeHotbar(self.S, page=7)
        h.text = "??"
        t = self.teleporter(h)
        t.g.reads.find_control = lambda n: {7: self.w.WIN, 8: 4000}.get(n)       # (and no hotbar elsewhere)
        with self.assertRaises(self.C.Stop) as e:
            t.warp(("Home III", "Home Point"), skill_key="5", page=3)
        self.assertIn("could not read the skill hotbar page", str(e.exception))
        self.assertEqual((h.clicks, self.keys), ([], []))

    def test_turned_back_when_the_warp_stops(self):
        h = FakeHotbar(self.S, page=7)
        t = self.teleporter(h)
        with self.assertRaises(self.C.Stop):
            t.warp(("Other Dungeons", "Dark Babel"), skill_key="5", page=3)      # not on the list
        self.assertIn(("key", 3), self.events)
        self.assertEqual(h.page, 7)


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class ClosedWindowsAreQuick(unittest.TestCase):
    """A closed destination list or warp question is answered from its remembered control: all
    the game's controls (about 0.4 s) are only searched again after RESCAN."""

    def setUp(self):
        from imagine_overlay import safety as S
        from imagine_overlay.teleport import core as C
        self.S, self.C = S, C
        self.w = TT.FakeWindow(C, S, TT.Warping.ENTRIES)
        self.used, self.keys, self.scans = [], [], 0
        sleep = C.time.sleep
        self.addCleanup(lambda: setattr(C.time, "sleep", sleep))
        controls = S.controls

        def counted(g):
            self.scans += 1
            return controls(g)
        S.controls = counted
        self.addCleanup(setattr, S, "controls", controls)

    def test_no_search_while_they_are_closed(self):
        t = TT.Warping.teleporter(self, {0: (5717, 1)})
        for _ in range(20):
            self.assertIsNone(t.window())
            self.assertIsNone(t.question())
        self.assertEqual(self.scans, 0)

    def test_a_whole_warp_without_a_search(self):
        t = TT.Warping.teleporter(self, {0: (5717, 1)})
        t.warp(("Ueno Field", "Kisaragi"), skill_key="5")
        self.assertEqual(self.w.warped, ("Kisaragi", False))
        self.assertEqual(self.scans, 0)

    def test_searched_again_after_a_while(self):
        t = TT.Warping.teleporter(self, {0: (5717, 1)})
        self.C.RESCAN, real = 0.0, self.C.RESCAN
        self.addCleanup(setattr, self.C, "RESCAN", real)
        t.window()
        t.question()
        self.assertEqual(self.scans, 2)

    def test_a_new_window_elsewhere_is_found_by_the_search(self):
        t = TT.Warping.teleporter(self, {0: (5717, 1)})
        t.numbers["list"] = 3                         # remembered: another control, not the list
        self.w.open = True
        t.g.reads.find_control = lambda n: {3: self.w.BAR, 7: self.w.WIN, 8: 4000}.get(n)
        self.assertEqual(t.window(), self.w.WIN)
        self.assertEqual((self.scans, t.numbers["list"]), (1, 7))


class Settings(unittest.TestCase):
    def test_the_page_is_1_to_10_or_none(self):
        from imagine_overlay import app as A
        for saved, kept in ((5, 5), (10, 10), (11, 0), (0, 0), (-2, 0), ("3", 0)):
            s = A._checked({"teleport_page": saved}, A.CHARACTER_DEFAULTS)
            self.assertEqual(s["teleport_page"], kept, saved)


if __name__ == "__main__":
    unittest.main()

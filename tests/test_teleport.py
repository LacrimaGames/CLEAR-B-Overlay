"""The teleporter: what it may do in the game, reading the destination list, scrolling to a
place and warping, with fake game windows (no game needed)."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import os
import struct
import sys
import unittest
from calm_game import setUpModule, tearDownModule  # noqa: F401  (no vendor open, the game in front)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def bundle_installed():
    try:
        __import__("imagine_overlay.bundle")
        return True
    except Exception:
        return False


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class TeleportingIsHeldIn(unittest.TestCase):
    def setUp(self):
        from imagine_overlay import safety
        self.S = safety

    def test_only_an_ariadnes_thread_is_used(self):
        S = self.S
        used = []

        class Reads:
            def inventory(self):
                return {0: (5717, 1), 1: (339, 3), 2: (27758, 1), 3: (43005, 1), 4: (263, 0)}

        class Game:
            reads = Reads()

            def _double_click_item(self, slot):
                used.append(slot)

            def __getattr__(self, name):
                return lambda *a, **k: name

        g = S.TeleportGame(Game())
        g._double_click_item(0)
        for slot in (1, 2, 3, 4, 9):           # a repair kit, the voucher, the Demon Dungeon one, none left, empty
            with self.assertRaises(S.Forbidden, msg=slot):
                g._double_click_item(slot)
        self.assertEqual(used, [0])
        self.assertEqual(g.open_inventory(), "open_inventory")
        for name in ("use_item", "_click_slot", "talk", "choose", "force_discard", "_double_click", "close_window"):
            with self.assertRaises(S.Forbidden, msg=name):
                getattr(g, name)

    def test_input_needs_teleportings_game_and_window(self):
        S = self.S
        with self.assertRaises(S.Forbidden):
            S.teleport_input(S.ReadOnlyGame(object()))
        kids = {100: [101], 101: [102], 200: [201]}
        classes = {100: S.WARP_CLASS, 102: S.WARP_ROW_CLASS, 300: 0x1734294}
        hidden = set()

        class Reads:
            def children(self, o):
                return kids.get(o, [])

            def shown(self, o):
                return o not in hidden

        class Game:
            reads = Reads()

        class Gui:
            def describe(self, o):
                return f"{o:#x} (class {classes.get(o, 1):#x})" + (" (hidden)" if o in hidden else "")

        clicked, keys = [], []

        class Inp:
            def click_control(self, c, what):
                clicked.append(c)

            def press_key(self, key):
                keys.append(key)

            def __getattr__(self, name):
                return lambda *a, **k: name

        shown, S.shown = S.shown, lambda g, n: 200 if n == S.INVENTORY_WINDOW else None
        try:
            inp = S.TeleportInput(Game(), Inp(), Gui())
            inp.click_control(102, what="a row", window=100)
            with self.assertRaises(S.Forbidden):        # an inventory cell
                inp.click_control(201, what="x", window=100)
            with self.assertRaises(S.Forbidden):        # another window (the mix window)
                inp.click_control(102, what="x", window=300)
            with self.assertRaises(S.Forbidden):        # outside the window
                inp.click_control(999, what="x", window=100)
            with self.assertRaises(S.Forbidden):        # a point that isn't on the scroll bar
                inp.click_point(1, 1, 102, what="x", window=100)
            hidden.add(100)
            with self.assertRaises(S.Forbidden):        # the window closed
                inp.click_control(102, what="x", window=100)
            inp.press_skill("5")
            inp.press_skill("f3")
            inp.press_skill("q")                         # a skill bar remapped to letters
            for key in ("escape", "enter", "delete", "alt", "space", "tab", "shift", "f13", "1+2"):
                with self.assertRaises(S.Forbidden, msg=key):
                    inp.press_skill(key)
            for name in ("click_at", "press_key", "hold_key", "click_ground", "_down_up", "click_world"):
                with self.assertRaises(S.Forbidden, msg=name):
                    getattr(inp, name)
        finally:
            S.shown = shown
        self.assertEqual(clicked, [102])
        self.assertEqual(keys, ["5", "f3", "q"])


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class TheWarpQuestion(unittest.TestCase):
    """Yes only in the game's warp question, and only when it names the place picked."""

    def setUp(self):
        from imagine_overlay import safety as S
        self.S = S
        self.text = "You are warping to [Shinjuku Babel] South-Side Terminal, using a(n) Ariadne's Thread.\n\nIs this okay?"
        self.popup_class = S.WARP_CONFIRM_CLASS
        self.clicked = []

    def inp(self):
        S, test = self.S, self
        memory = {0x60000: test.text.encode("utf-16-le") + bytes(0x300)}     # the question's text
        kids = {100: [101, 102, 103], 101: [], 102: [], 103: []}
        geometry = {101: (0, 0, 216, 96), 102: (0, 207, 124, 17), 103: (124, 207, 124, 17)}

        class Mem:
            def read(self, at, size):
                for base, data in memory.items():
                    if base <= at and at + size <= base + len(data):
                        return data[at - base:at - base + size]
                raise OSError("unreadable")

        class Reads:
            def children(self, o):
                return kids.get(o, [])

            def shown(self, o):
                return True

        class Game:
            m, reads = Mem(), Reads()

        memory[100] = bytes(0x10) + struct.pack("<I", 0x60000) + bytes(0x7EC)     # the popup points at it

        class Gui:
            def describe(self, o):
                cls = test.popup_class if o == 100 else S.CONFIRM_BUTTON_CLASS
                return f"{o:#x} (class {cls:#x})"

            def geometry(self, o):
                return geometry.get(o, (0, 0, 249, 225)), None

        class Inp:
            def click_control(self, c, what):
                test.clicked.append(c)

        return S.TeleportInput(Game(), Inp(), Gui())

    def test_yes_when_it_names_the_place(self):
        inp = self.inp()
        self.assertEqual(inp.warp_question(100), ("Shinjuku Babel", "South-Side Terminal"))
        inp.confirm_warp(100, ("Shinjuku Babel", "South-Side Terminal"))
        self.assertEqual(self.clicked, [102])                  # Yes, the left one

    def test_never_for_another_place_or_another_question(self):
        S, inp = self.S, self.inp()
        for place in (("Home III", "South-Side Terminal"), ("Shinjuku Babel", "North-Side Terminal")):
            with self.assertRaises(S.Forbidden):
                inp.confirm_warp(100, place)
        self.text = "Do you really want to discard this item?\n\nIs this okay?"
        inp = self.inp()
        self.assertIsNone(inp.warp_question(100))
        with self.assertRaises(S.Forbidden):
            inp.confirm_warp(100, ("Shinjuku Babel", "South-Side Terminal"))
        self.text = "You are warping to [Shinjuku Babel] South-Side Terminal, using a(n) Ariadne's Thread."
        self.popup_class = S.WARP_CLASS                     # the right words, in another kind of window
        with self.assertRaises(S.Forbidden):
            self.inp().confirm_warp(100, ("Shinjuku Babel", "South-Side Terminal"))
        self.assertEqual(self.clicked, [])

    def test_the_second_look_goes_straight_to_the_text(self):
        inp = self.inp()
        reads = []
        real = inp._g.m.read
        inp._g.m.read = lambda at, size: reads.append(at) or real(at, size)
        inp.warp_question(100)
        first = len(reads)
        reads.clear()
        self.assertEqual(inp.warp_question(100), ("Shinjuku Babel", "South-Side Terminal"))
        self.assertLessEqual(len(reads), 2)                     # its pointer, and the text
        self.assertGreater(first, len(reads))

    def test_wide_spaces_in_names_match(self):
        self.text = ("You are warping to [Other Dungeons] Home II\u3000Shibuya Metro Route Entrance, using a(n) "
                     "Ariadne's Thread.")
        self.inp().confirm_warp(100, ("Other Dungeons", "Home II\u3000Shibuya Metro Route Entrance"))
        self.assertEqual(self.clicked, [102])


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class TheWheel(unittest.TestCase):
    """The wheel turns only over a row of the shown destination list, once the pointer is there."""

    def setUp(self):
        from imagine_overlay import safety as S
        self.S = S
        self.turns, self.hovered, self.at_cursor, self.pointer = [], 102, None, (200, 300)
        self.placed = []
        self.real = S._wheel_turn
        S._wheel_turn = lambda down: self.turns.append(down)
        self.addCleanup(lambda: setattr(S, "_wheel_turn", self.real))

    def inp(self):
        S, test = self.S, self
        kids = {100: [101], 101: [102, 103], 103: [104, 105, 106]}       # (its scroll bar: up, thumb, down)
        classes = {100: S.WARP_CLASS, 102: S.WARP_ROW_CLASS, 103: S.WARP_SCROLL_CLASS}
        places = {100: (100, 100, 370, 542), 104: (454, 201, 16, 11), 105: (454, 212, 16, 99),
                  106: (454, 611, 16, 11)}

        class Reads:
            def children(self, o):
                return kids.get(o, [])

            def shown(self, o):
                return True

        class Game:
            reads = Reads()

        class Gui:
            def describe(self, o):
                return f"{o:#x} (class {classes.get(o, 1):#x})"

            def hovered(self):
                return test.hovered

            def window_at_cursor(self):
                return test.at_cursor

            def cursor(self):
                return test.pointer

            def geometry(self, o):
                return places.get(o, (0, 0, 1, 1)), None

        class Inp:
            def hover_control(self, c, what=None):
                test.placed.append(c)

        shown, S.shown = S.shown, lambda g, n: None
        self.addCleanup(lambda: setattr(S, "shown", shown))
        return S.TeleportInput(Game(), Inp(), Gui())

    def test_double_clicks_only_on_a_row(self):
        S = self.S
        clicked = []
        inp = self.inp()
        inp._inp.click_burst = lambda c, n, what: clicked.append((c, n))
        inp.double_click_place(102, what="a place", window=100)
        for control in (103, 999, 100):                       # the scroll bar, outside, the window itself
            with self.assertRaises(S.Forbidden, msg=control):
                inp.double_click_place(control, what="x", window=100)
        self.assertEqual(clicked, [(102, 2)])

    def test_quick_clicks_only_on_the_scroll_bars_arrows(self):
        S = self.S
        clicked = []
        inp = self.inp()
        inp._inp.click_burst = lambda c, n, what: clicked.append((c, n))
        inp.click_scroll_arrow(104, 2, what="scroll", window=100)
        inp.click_scroll_arrow(106, S.MOST_ARROW_CLICKS, what="scroll", window=100)
        for control in (105, 103, 102, 999, 100):            # the thumb, the bar, a row, outside, the window itself
            with self.assertRaises(S.Forbidden, msg=control):
                inp.click_scroll_arrow(control, 2, what="x", window=100)
        for times in (0, -1, S.MOST_ARROW_CLICKS + 1):
            with self.assertRaises(S.Forbidden, msg=times):
                inp.click_scroll_arrow(106, times, what="x", window=100)
        self.assertEqual(clicked, [(104, 2), (106, S.MOST_ARROW_CLICKS)])

    def test_turns_over_a_row(self):
        self.inp().wheel(102, 3, window=100)
        self.inp().wheel(102, -2, window=100)
        self.assertEqual(self.turns, [True, True, True, False, False])

    def test_the_pointer_is_put_there_even_when_it_is_over_the_list_already(self):
        # (after a click in the teleport window over the list, the game hasn't seen it come: it ignored
        # the wheel, and the list went row by row)
        turned_after = []
        self.S._wheel_turn = lambda down: turned_after.append(list(self.placed))
        self.inp().wheel(102, 2, window=100)
        self.assertEqual(turned_after, [[102], [102]])

    def test_never_elsewhere_or_too_many(self):
        S, inp = self.S, self.inp()
        for row, n in ((103, 1), (999, 1), (102, 0), (102, S.MOST_NOTCHES + 1)):
            with self.assertRaises(S.Forbidden, msg=(row, n)):
                inp.wheel(row, n, window=100)
        self.pointer = (5, 5)                                  # the pointer ended up elsewhere
        with self.assertRaises(S.Stop):
            inp.wheel(102, 2, window=100)
        self.assertEqual(self.turns, [])

    def test_a_client_that_reports_nothing_under_the_pointer(self):
        # right after the pointer moves, some clients report no window (or a screen-wide layer)
        self.hovered, self.at_cursor = 777, None
        self.inp().wheel(102, 2, window=100)
        self.assertEqual(self.turns, [True, True])

    def test_never_with_another_window_on_top(self):
        self.at_cursor = 555                                     # the pointer's spot is another window
        with self.assertRaises(self.S.Stop):
            self.inp().wheel(102, 2, window=100)
        self.assertEqual(self.turns, [])

    def test_a_moved_mouse_stops_the_turns(self):
        S, test = self.S, self
        S._wheel_turn = lambda down: (test.turns.append(down),
                                      setattr(test, "pointer", (5, 5) if len(test.turns) == 2 else test.pointer))
        with self.assertRaises(S.Stop):
            self.inp().wheel(102, 5, window=100)
        self.assertEqual(len(self.turns), 2)                    # not one more once it left the list


class Places(unittest.TestCase):
    def test_places_know_their_group(self):
        from imagine_overlay.teleport import places as P
        entries = [("Home III", True), ("Terminal", False), ("Arcadia", True), ("Terminal", False),
                   ("Home Point", False)]
        self.assertEqual(P.places(entries), [("Home III", "Terminal"), ("Arcadia", "Terminal"),
                                             ("Arcadia", "Home Point")])
        self.assertEqual(P.index_of(entries, ("Arcadia", "Terminal")), 3)
        self.assertIsNone(P.index_of(entries, ("Souhonzan", "Terminal")))
        self.assertEqual(P.from_key(P.key(("Home III", "Home Point"))), ("Home III", "Home Point"))
        self.assertIsNone(P.from_key("nothing"))
        self.assertEqual(P.label(("Other Dungeons", "Home II　Shibuya Metro Route Entrance")),
                         "Home II Shibuya Metro Route Entrance (Other Dungeons)")

    def test_every_picture_is_a_known_place_and_there(self):
        from imagine_overlay.teleport import places as P
        known = set(P.places(P.KNOWN))
        for place in P.ICON_FILES:
            self.assertIn(place, known)
            self.assertIsNotNone(P.icon_path(place), place)
        self.assertEqual(sum(1 for _, h in P.KNOWN if h), 17)
        self.assertIsNone(P.icon_path(("Home III", "Virtual Battle (not a place)")))


class FakeWindow:
    """A Choose Destination window: `entries` in memory, `shown` rows, its scroll bar."""
    WIN, BAR, UP, DOWN, THUMB, CANCEL, WARP = 1000, 2000, 2001, 2002, 2003, 3000, 3001

    def __init__(self, C, S, entries, shown=5):
        self.C, self.S, self.entries, self.shown = C, S, entries, shown
        self.top, self.open, self.clicks, self.warped = 0, True, [], None
        self.asking, self.asked = None, None      # the warp question: the place it names
        self.wheel_works = True
        self.wheeled, self.deaf = [], 0          # the rows it was turned over; how many times it does nothing
        self.asleep = False                       # it was open behind another window: no wheel until it's clicked
        self.quick_works = True
        self.double_asks = True                   # a double click picks the place and asks
        self.memory = {}
        head, nodes = 0x9000, [0xA000 + i * 0x200 for i in range(len(entries))]
        ring = [head] + nodes
        for i, at in enumerate(ring):
            nxt, prv = ring[(i + 1) % len(ring)], ring[i - 1]
            data = bytearray(0x150)
            struct.pack_into("<II", data, 0, nxt, prv)
            if at != head:
                name, heading = entries[i - 1]
                data[8:8 + len(name.encode("cp932"))] = name.encode("cp932")
                data[C.HEADING_AT] = 1 if heading else 0
            self.memory[at] = bytes(data)
        self.memory[self.WIN + C.LIST_AT] = struct.pack("<II", head, len(entries))

    # memory
    def read(self, at, size):
        for base, data in self.memory.items():
            if base <= at and at + size <= base + len(data):
                return data[at - base:at - base + size]
        raise OSError(f"unreadable {at:#x}")

    def u32(self, at):
        if at == self.BAR + self.C.SCROLL_POS_AT:
            return self.top
        return struct.unpack("<I", self.read(at, 4))[0]

    # the GUI
    def rows(self):
        return [10_000 + i for i in range(self.shown)]

    def rect(self, o):
        if 10_000 <= o < 11_000:
            return 0, 100 + 18 * (o - 10_000), 359, 17
        if 11_000 <= o < 12_000:               # a row's text: indented by heading or place
            i = o - 11_000
            heading = self.entries[self.top + i][1]
            return (11 if heading else 20), 100 + 18 * i, 300, 17
        return {self.BAR: (354, 101, 16, 421), self.UP: (354, 101, 16, 11), self.DOWN: (354, 511, 16, 11),
                self.THUMB: (354, 112 + round((511 - 112 - 99) * self.top / max(1, len(self.entries) - self.shown)),
                             16, 99), self.CANCEL: (281, 524, 42, 17),
                self.WARP: (336, 524, 28, 17), self.WIN: (0, 0, 370, 542)}[o]

    def cls(self, o):
        S = self.S
        if 10_000 <= o < 11_000:
            return S.WARP_ROW_CLASS
        if 11_000 <= o < 12_000:
            return self.C.TEXT_CLASS
        return {self.WIN: S.WARP_CLASS, self.BAR: S.WARP_SCROLL_CLASS, self.CANCEL: S.WARP_BUTTON_CLASS,
                self.WARP: S.WARP_BUTTON_CLASS}.get(o, 1)

    def children(self, o):
        if o == self.WIN:
            return self.rows() + [self.BAR, self.CANCEL, self.WARP]
        if o == self.BAR:
            return [self.UP, self.THUMB, self.DOWN]
        if 10_000 <= o < 11_000:
            return [o + 1000]
        return []

    def click(self, c):
        self.clicks.append(c)
        self.asleep = False
        most = len(self.entries) - self.shown
        if c == self.DOWN:
            self.top = min(most, self.top + 1)
        elif c == self.UP:
            self.top = max(0, self.top - 1)
        elif c == self.WARP:
            self.asking = self.picked_place
        elif 10_000 <= c < 11_000:
            i = self.top + c - 10_000
            self.picked = self.entries[i]
            group = next(n for n, h in reversed(self.entries[:i + 1]) if h)
            self.picked_place = (group, self.picked[0])

    def yes(self, place):
        self.asked = self.asking
        if self.asking != tuple(place):
            raise AssertionError("Yes on a question naming another place")
        self.warped, self.open, self.asking = self.picked, False, None

    def turn(self, notches):
        if self.wheel_works and not self.asleep:
            self.top = max(0, min(len(self.entries) - self.shown, self.top + 3 * notches))

    def page(self, y):
        thumb = self.rect(self.THUMB)[1]
        most = len(self.entries) - self.shown
        self.top = min(most, self.top + self.shown) if y > thumb else max(0, self.top - self.shown)


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class Warping(unittest.TestCase):
    ENTRIES = ([("Home III", True), ("Home Point", False), ("Terminal", False), ("Cathedral of Shadows", False),
                ("Arcadia", True), ("Home Point", False), ("Terminal", False)]
               + [(f"Place {i}", False) for i in range(20)]
               + [("Ueno Field", True), ("Yagiya", False), ("Kisaragi", False)])

    def setUp(self):
        from imagine_overlay import safety as S
        from imagine_overlay.teleport import core as C
        self.S, self.C = S, C
        self.w = FakeWindow(C, S, self.ENTRIES)
        self.used, self.keys = [], []

    def teleporter(self, slots=None, opens=True):
        C, S, w, test = self.C, self.S, self.w, self
        w.open = False

        class Reads:
            def shown(self, o):
                return w.open if o == w.WIN else (w.asking is not None) if o == 4000 else True

            def children(self, o):
                return w.children(o)

            def find_control(self, n):
                return {7: w.WIN, 8: 4000}.get(n)

            def inventory_control(self):
                return 50

        class Game:
            m, reads = w, Reads()

            def inventory_slots(self):
                return dict(slots or {})

            def open_inventory(self):
                pass

            def _double_click_item(self, slot):
                test.used.append(slot)
                w.open = opens

        class Gui:
            def describe(self, o):
                if o == 4000:
                    return f"{o:#x} (class {S.WARP_CONFIRM_CLASS:#x})" + ("" if w.asking else " (hidden)")
                return f"{o:#x} (class {w.cls(o):#x})" + ("" if w.open or o != w.WIN else " (hidden)")

            def geometry(self, o):
                return w.rect(o), None

        class Inp:
            def click_control(self, c, what, window):
                assert window == w.WIN
                w.click(c)

            def click_place(self, row, what, window):
                assert window == w.WIN and 10_000 <= row < 11_000
                w.click(row)

            def click_scroll_arrow(self, c, times, what, window):
                assert window == w.WIN and c in (w.UP, w.DOWN) and 1 < times <= S.MOST_ARROW_CLICKS
                w.clicks.append(("quick", c, times))
                for _ in range(times if w.quick_works else 0):
                    w.click(c)
                    w.clicks.pop()

            def click_point(self, x, y, c, what, window):
                assert c == w.BAR
                w.clicks.append("bar")
                w.page(y)

            def press_skill(self, key):
                test.keys.append(key)
                w.open = opens

            def double_click_place(self, row, what, window):
                assert window == w.WIN and 10_000 <= row < 11_000
                w.click(row)
                w.clicks.append("double")
                if w.double_asks:
                    w.asking = w.picked_place

            def wheel(self, row, notches, window):
                assert window == w.WIN and 10_000 <= row < 11_000
                w.clicks.append(("wheel", notches))
                w.wheeled.append(row)
                if len(w.wheeled) > w.deaf:
                    w.turn(notches)

            def warp_question(self, popup):
                return w.asking if popup == 4000 else None

            def confirm_warp(self, popup, place):
                assert popup == 4000
                w.yes(place)

        t = C.Teleporter.__new__(C.Teleporter)
        t.g, t.gui, t.notify, t.inp, t.numbers = Game(), Gui(), None, Inp(), {"list": 7, "question": 8}
        C.time.sleep, self._sleep = (lambda s: None), C.time.sleep
        self.addCleanup(lambda: setattr(C.time, "sleep", self._sleep))
        return t

    def test_reads_the_list_with_its_headings(self):
        t = self.teleporter({0: (5717, 1)})
        self.w.open = True
        self.assertEqual(t.entries(self.w.WIN), self.ENTRIES)

    def test_warps_with_a_thread_from_the_inventory(self):
        t = self.teleporter({3: (339, 2), 5: (5717, 1)})
        entries = t.warp(("Ueno Field", "Kisaragi"))
        self.assertEqual(self.used, [5])                       # the Thread, not the repair kit
        self.assertEqual(self.w.warped, ("Kisaragi", False))
        self.assertEqual(self.w.asked, ("Ueno Field", "Kisaragi"))     # Yes only on the question for it
        self.assertEqual(entries, self.ENTRIES)
        self.assertEqual(self.w.clicks[-1], "double")                 # no Warp button needed
        self.assertNotIn(self.w.WARP, self.w.clicks)

    def test_warp_button_if_the_double_click_only_picks(self):
        t = self.teleporter({0: (5717, 1)})
        self.w.double_asks = False
        self.C.ASK_TIMEOUT, real = 0.05, self.C.ASK_TIMEOUT
        try:
            t.warp(("Ueno Field", "Kisaragi"))
        finally:
            self.C.ASK_TIMEOUT = real
        self.assertEqual(self.w.clicks[-1], self.w.WARP)
        self.assertEqual(self.w.warped, ("Kisaragi", False))

    def test_the_right_terminal(self):
        t = self.teleporter({0: (5717, 1)})
        t.warp(("Arcadia", "Terminal"))
        self.assertEqual(self.w.warped, ("Terminal", False))
        self.assertEqual(self.w.top + self.w.clicks[-2] - 10_000, 6)     # entry 6: Arcadia's, not Home III's
        self.assertEqual(self.w.clicks[-1], "double")

    def test_with_the_skill_key(self):
        t = self.teleporter({})
        t.warp(("Home III", "Home Point"), skill_key="7")
        self.assertEqual((self.keys, self.used), (["7"], []))
        self.assertEqual(self.w.warped, ("Home Point", False))

    def test_no_thread_fails(self):
        t = self.teleporter({1: (339, 3)})
        with self.assertRaises(self.C.NoThread) as e:
            t.warp(("Home III", "Home Point"))
        self.assertIn("no Ariadne's Thread", str(e.exception))
        self.assertEqual(self.used, [])

    def test_an_expired_thread_fails(self):
        t = self.teleporter({0: (5717, 1)}, opens=False)
        self.C.OPEN_TIMEOUT, real = 0.05, self.C.OPEN_TIMEOUT
        try:
            with self.assertRaises(self.C.NoThread) as e:
                t.warp(("Home III", "Home Point"))
        finally:
            self.C.OPEN_TIMEOUT = real
        self.assertIn("expired", str(e.exception))

    def test_far_places_are_reached_with_the_wheel(self):
        t = self.teleporter({0: (5717, 1)})
        t.warp(("Ueno Field", "Kisaragi"))                       # entry 29 of 30, 5 rows shown
        self.assertEqual(self.w.warped, ("Kisaragi", False))
        turns = [c for c in self.w.clicks if isinstance(c, tuple)]
        self.assertEqual(len(turns), 1)                         # one burst of turns
        self.assertNotIn(self.w.DOWN, self.w.clicks)             # (the app opened the list: no click needed)
        t.warp(("Home III", "Terminal"))                         # and back up
        self.assertLess([c for c in self.w.clicks if isinstance(c, tuple)][-1][1], 0)

    def quickly(self):
        real = self.C.Teleporter.until
        self.C.Teleporter.until = self._quick_until
        self.addCleanup(lambda: setattr(self.C.Teleporter, "until", real))

    def test_a_list_the_player_opened_is_clicked_once_before_the_wheel(self):
        # (Ariadne clicked, a place picked in the teleport window: the game's list was open behind our
        # window and ignores the wheel until it is clicked; the list then went row by row, 2026-12-28)
        for place, start, arrow in ((("Ueno Field", "Kisaragi"), 0, self.w.DOWN),
                                    (("Home III", "Home Point"), 25, self.w.UP)):
            t = self.teleporter({})
            self.quickly()
            w = self.w
            w.open, w.asleep, w.top, w.clicks, w.wheeled = True, True, start, [], []
            t.warp(place)
            self.assertEqual(w.asked, place)
            self.assertEqual(w.clicks[0], arrow)
            self.assertEqual([c[0] for c in w.clicks if isinstance(c, tuple)], ["wheel"], place)
            self.assertEqual(w.clicks.count(arrow), 1)
            self.assertEqual((self.used, self.keys), ([], []))   # (the open list is used)

    def test_no_wheel_for_a_place_one_row_away(self):
        t = self.teleporter({})
        self.w.open = True
        t.warp(("Arcadia", "Home Point"))                        # entry 5, with 0 to 4 shown
        self.assertEqual(self.w.clicks[0], self.w.DOWN)
        self.assertEqual(self.w.wheeled, [])

    def test_quick_clicks_if_the_wheel_never_moves_the_list(self):
        t = self.teleporter({})
        self.quickly()
        self.w.open, self.w.wheel_works = True, False
        t.warp(("Ueno Field", "Kisaragi"))                       # 25 rows down
        self.assertEqual(self.w.warped, ("Kisaragi", False))
        quick = [c[2] for c in self.w.clicks if isinstance(c, tuple) and c[0] == "quick"]
        self.assertEqual(self.w.clicks.count(self.w.DOWN) + sum(quick), 25)      # never further than needed
        self.assertLessEqual(len(quick), 4)
        self.assertEqual(self.w.clicks.count(self.w.DOWN), 2)    # (one before each try of the wheel)

    def test_one_by_one_if_quick_clicks_do_nothing_either(self):
        t = self.teleporter({})
        self.quickly()
        self.w.open, self.w.wheel_works, self.w.quick_works = True, False, False
        t.warp(("Ueno Field", "Kisaragi"))
        self.assertEqual(self.w.warped, ("Kisaragi", False))
        self.assertEqual(sum(1 for c in self.w.clicks if isinstance(c, tuple) and c[0] == "quick"), 1)
        self.assertEqual(self.w.clicks.count(self.w.DOWN), 25)

    def test_no_quick_clicks_on_a_pc_without_double_clicks(self):
        t = self.teleporter({})
        self.quickly()
        self.w.open, self.w.wheel_works = True, False
        self.w.double_asks = False
        t.warp(("Ueno Field", "Kisaragi"), double=False)
        self.assertEqual(self.w.warped, ("Kisaragi", False))
        self.assertFalse([c for c in self.w.clicks if isinstance(c, tuple) and c[0] == "quick"])

    def test_a_second_try_of_the_wheel_is_over_another_row(self):
        t = self.teleporter({0: (5717, 1)})
        self.w.deaf = 1
        self.C.Teleporter.until, real = self._quick_until, self.C.Teleporter.until
        try:
            t.warp(("Ueno Field", "Kisaragi"))
        finally:
            self.C.Teleporter.until = real
        self.assertEqual(self.w.warped, ("Kisaragi", False))
        self.assertEqual(len(set(self.w.wheeled)), 2)
        self.assertEqual(self.w.clicks.count(self.w.DOWN), 1)     # (one click before it, not row by row)

    def test_rows_one_by_one_if_the_wheel_doesnt_move(self):
        t = self.teleporter({0: (5717, 1)})
        self.w.wheel_works = False
        self.C.Teleporter.until, real = self._quick_until, self.C.Teleporter.until
        try:
            t.warp(("Arcadia", "Terminal"))
        finally:
            self.C.Teleporter.until = real
        self.assertEqual(self.w.warped, ("Terminal", False))
        self.assertIn(self.w.DOWN, self.w.clicks)

    def _quick_until(self, cond, what, timeout=0.0):
        for _ in range(3):
            r = cond()
            if r:
                return r
        raise self.C.Stop(f"the game did not respond in time (waiting for {what})")

    def test_an_open_warp_question_is_left_to_the_player(self):
        t = self.teleporter({0: (5717, 1)})
        self.w.asking = ("Home III", "Terminal")                   # left open from before,
        self.w.open = True                                          # over the list
        with self.assertRaises(self.C.Stop) as e:
            t.warp(("Arcadia", "Terminal"))
        self.assertIn("Answer it first", str(e.exception))
        self.assertEqual((self.w.clicks, self.used, self.w.asked), ([], [], None))

    def test_a_place_this_character_doesnt_have(self):
        t = self.teleporter({0: (5717, 1)})
        with self.assertRaises(self.C.Stop) as e:
            t.warp(("Other Dungeons", "Dark Babel"))
        self.assertIn("is not in this character’s destination list", str(e.exception))
        self.assertNotIn(self.w.WARP, self.w.clicks)

    def test_rows_that_dont_match_the_list_stop_it(self):
        t = self.teleporter({0: (5717, 1)})
        self.w.entries = [(n, not h) for n, h in self.ENTRIES]     # the indents tell another story
        with self.assertRaises(self.C.Stop):
            t.warp(("Ueno Field", "Kisaragi"))
        self.assertEqual(self.w.clicks, [])


class Settings(unittest.TestCase):
    def test_teleport_settings_are_cleaned(self):
        from imagine_overlay import app as A
        s = A._checked({"teleport_places": ["Home III / Home Point", 5, "junk", "Home III / Home Point"],
                        "teleport_key": "escape", "teleport_list": [["Home III", True], ["x"], [1, False]],
                        "teleport_window_position": [10, "a"], "teleport_window_size": 500}, A.CHARACTER_DEFAULTS)
        self.assertEqual(s["teleport_places"], ["Home III / Home Point"])
        self.assertEqual(s["teleport_key"], "")
        self.assertEqual(s["teleport_list"], [["Home III", True]])
        self.assertEqual(s["teleport_window_position"], [])
        self.assertEqual(s["teleport_window_size"], 150)
        self.assertEqual(A._checked({"teleport_key": "f2"}, A.CHARACTER_DEFAULTS)["teleport_key"], "f2")

    def test_failed_sound_is_made(self):
        from imagine_overlay.buffs import sounds
        self.assertIn("failed", sounds.NOTES)


class UpdatePulse(unittest.TestCase):
    """A newer version makes Check now pulse; a quiet check opens no window; skipped ones don't pulse."""

    def setUp(self):
        import tkinter as tk
        from types import SimpleNamespace as NS
        from imagine_overlay import app as A, theme as T, updater as U
        self.A, self.U = A, U
        self.root = tk.Tk()
        self.root.withdraw()
        T.setup(self.root)
        self.addCleanup(self.root.destroy)
        from tkinter import ttk
        app = A.App.__new__(A.App)
        app.root, app.closing, app.dialog, app.pulse_at = self.root, False, None, None
        app.settings = {"skipped_version": "", "check_updates": False}
        app.check_button = ttk.Button(self.root, text="Check for Updates", style="Small.TButton")
        app.save_settings = lambda: None
        self.app, self.opened = app, []
        self.real = A.UpdateDialog
        A.UpdateDialog = lambda a, release: self.opened.append(release.version)
        self.addCleanup(lambda: setattr(A, "UpdateDialog", self.real))
        self.newer = U.Release("99.0.0", "", "https://example.invalid")

    def test_quiet_check_only_pulses(self):
        self.app._update_event("checked", self.newer, False, True)
        self.assertEqual(self.opened, [])
        self.assertIsNotNone(self.app.pulse_at)
        self.assertEqual(self.app.check_button.cget("text"), "Update Ready")
        self.app._pulse()
        self.app._update_event("checked", self.U.Release("0.0.1", "", "x"), False, True)      # nothing newer
        self.assertIsNone(self.app.pulse_at)
        self.assertEqual(self.app.check_button.cget("text"), "Check for Updates")

    def test_start_check_opens_the_window_and_pulses(self):
        self.app._update_event("checked", self.newer, False, False)
        self.assertEqual(self.opened, ["99.0.0"])
        self.assertIsNotNone(self.app.pulse_at)

    def test_a_skipped_version_doesnt_pulse(self):
        self.app.settings["skipped_version"] = "99.0.0"
        self.app._update_event("checked", self.newer, False, True)
        self.assertIsNone(self.app.pulse_at)
        self.app._update_event("checked", self.newer, True, False)     # asked by hand: shown anyway
        self.assertEqual(self.opened, ["99.0.0"])


class AnyKey(unittest.TestCase):
    """The Ariadne skill can sit on any key (the game lets players remap them all), but Enter,
    Escape, Tab and Shift, Ctrl, Alt or the Windows keys alone."""

    def test_which_keys(self):
        from imagine_overlay import safety as S
        from imagine_overlay.teleport import page as PG
        self.assertEqual(PG.key_of("equal", 187), "vk:187")
        self.assertEqual(PG.key_of("KP_1", 97), "vk:97")
        self.assertEqual(PG.key_of("q", 81), "q")                    # (named: the bundle presses it)
        for keysym, vk in (("Return", 13), ("Tab", 9), ("Shift_L", 16), ("Win_L", 91), ("BackSpace", 8)):
            self.assertIsNone(PG.key_of(keysym, vk), keysym)
        self.assertEqual([PG.key_label(k) for k in ("equal", "KP_1", "Prior", "F13")], ["=", "Num 1", "Page Up", "F13"])
        self.assertTrue(S.skill_key_ok("vk:187"))
        for bad in ("vk:13", "vk:27", "vk:1", "vk:x", "vk:999", "enter", "escape"):
            self.assertFalse(S.skill_key_ok(bad), bad)

    def test_a_key_by_its_code_is_pressed_here(self):
        import types
        from imagine_overlay import safety as S
        pressed = []
        real = S._press_vk
        S._press_vk = lambda vk: pressed.append(vk)
        self.addCleanup(setattr, S, "_press_vk", real)
        inp = S.TeleportInput.__new__(S.TeleportInput)
        inp._inp = types.SimpleNamespace(press_key=lambda key: pressed.append(key))
        inp.press_skill("vk:187")
        inp.press_skill("0")
        self.assertEqual(pressed, [187, "0"])
        with self.assertRaises(S.Forbidden):
            inp.press_skill("vk:13")


class NoDoubleClick(unittest.TestCase):
    def test_a_double_click_windows_didnt_take_switches_to_click_and_warp(self):
        import types
        from imagine_overlay.teleport import core, page as PG
        real = core.Teleporter.warp
        core.Teleporter.warp = lambda self, place, key="", double=True, page=0: (_ for _ in ()).throw(core.NoDoubleClick("x"))
        self.addCleanup(setattr, core.Teleporter, "warp", real)
        g = types.SimpleNamespace(m=None)
        real_gui = core.I.Gui
        core.I.Gui = lambda m: None
        self.addCleanup(setattr, core.I, "Gui", real_gui)
        self.assertEqual(core.run(g, ("Home III", "Terminal")), (False, core.NO_DOUBLE_CLICK))
        told = []
        tab = PG.TeleportPage.__new__(PG.TeleportPage)
        tab.app = types.SimpleNamespace(settings={}, save_settings=lambda: None)
        tab.tell = lambda client, text, failed=False: told.append(text)
        tab.running = object()
        try:
            tab.done(types.SimpleNamespace(name="Hero", label=lambda: "Hero"), ("Home III", "Terminal"),
                     (False, core.NO_DOUBLE_CLICK))
        except Exception:
            pass
        self.assertFalse(tab.app.settings["teleport_double_click"])


class Favourites(unittest.TestCase):
    """The Teleporter tab's list of favourites: its order is Ctrl+F1 to Ctrl+F12's."""

    def setUp(self):
        import tkinter as tk
        import types
        from imagine_overlay import theme as T
        from imagine_overlay.teleport import page as PG, places as P
        self.root = tk.Tk()
        self.root.withdraw()
        T.setup(self.root)
        self.addCleanup(self.root.destroy)
        self.a, self.b, self.c = [P.key(p) for p in P.places(P.KNOWN)][:3]
        self.s = {"teleport_places": [self.a, self.b, self.c], "teleport_list": []}
        self.saved = []
        tab = self.tab = PG.TeleportPage.__new__(PG.TeleportPage)
        tab.app = types.SimpleNamespace(current="Hero", char_settings=lambda n: self.s,
                                        save_settings=lambda: self.saved.append(1))
        tab.pictures = types.SimpleNamespace(get=lambda place, size: None)
        tab.chosen, tab.preview_soon = PG.ChosenList(self.root), lambda ms=0: None
        tab.fill_chosen(self.s)

    def rows(self):
        self.assertEqual(list(self.tab.chosen.get_children()), self.s["teleport_places"])
        return self.s["teleport_places"]

    def test_up_down_and_remove(self):
        self.tab.chosen.pick(self.a)
        self.tab.move(-1)                                       # (the first: stays)
        self.assertEqual((self.rows(), self.saved), ([self.a, self.b, self.c], []))
        self.tab.move(1)
        self.assertEqual(self.rows(), [self.b, self.a, self.c])
        self.assertEqual(self.tab.picked_key(), self.a)
        self.tab.remove()
        self.assertEqual(self.rows(), [self.b, self.c])
        self.assertEqual(self.tab.picked_key(), self.c)         # (the next one is picked)

    def test_dragging_orders_them(self):
        self.assertTrue(self.tab.drop_place(self.c, self.a))
        self.assertEqual(self.rows(), [self.c, self.a, self.b])
        self.assertTrue(self.tab.drop_place(self.c, ""))        # (below the last row)
        self.assertEqual(self.rows(), [self.a, self.b, self.c])
        self.assertFalse(self.tab.drop_place(self.a, self.a))
        self.assertEqual(len(self.saved), 2)

    def test_a_preview_asked_for_while_hidden_comes_once_it_shows(self):
        import types
        from unittest import mock
        tab, shows, soon = self.tab, [False], []
        tab.preview = types.SimpleNamespace(winfo_viewable=lambda: shows[0])
        tab.preview_width, tab.preview_job, tab.snip, tab.preview_soon = 700, None, None, lambda ms=0: soon.append(1)
        tab.q, tab.frame = __import__("queue").Queue(), mock.Mock()
        tab.draw_preview()                                      # (another tab is open)
        tab.poll()
        self.assertEqual(soon, [])
        shows[0] = True
        tab.poll()
        self.assertEqual(soon, [1])

    def test_the_old_bar_and_its_groups_leave_the_settings(self):
        from imagine_overlay import app as A
        s = A._checked({"teleport_places": [self.a, self.b], "teleport_show": "bar", "teleport_grouped": True,
                        "teleport_groups": [{"id": "g1"}], "teleport_group_of": {self.a: "g1"},
                        "teleport_icon": 48}, A.CHARACTER_DEFAULTS)
        self.assertEqual(s["teleport_places"], [self.a, self.b])           # (kept: the favourites)
        self.assertFalse([k for k in s if k.startswith(("teleport_group", "teleport_show", "teleport_icon"))])


class F10MenuMode(unittest.TestCase):
    """F10 is Windows' menu key: after pressing it, the game's menu mode is ended (else it swallows
    the next click: a warp with the skill on F10 stopped with "Windows took no input")."""

    def test_f10_ends_menu_mode_and_other_keys_dont_look(self):
        import types
        from imagine_overlay import safety as S, winutil
        pressed, looked = [], []
        real = winutil.leave_menu_mode
        winutil.leave_menu_mode = lambda: looked.append(1) or True
        self.addCleanup(setattr, winutil, "leave_menu_mode", real)
        inp = S.TeleportInput.__new__(S.TeleportInput)
        inp._inp = types.SimpleNamespace(press_key=lambda key: pressed.append(key))
        inp.press_skill("f10")
        inp.press_skill("4")
        self.assertEqual(pressed, ["f10", "4"])
        self.assertEqual(len(looked), 1)                 # only after F10, once it was found

    def test_leaving_menu_mode_only_when_in_it(self):
        from imagine_overlay import winutil
        real = winutil.user32
        posted = []

        class Fake:
            def GetForegroundWindow(self):
                return 42

            def GetWindowThreadProcessId(self, hwnd, pid):
                return 7

            def GetGUIThreadInfo(self, thread, info):
                info._obj.flags = self.flags
                return 1

            def PostMessageW(self, hwnd, msg, w, l):
                posted.append(msg)
                return 1
        fake = Fake()
        winutil.user32 = fake
        self.addCleanup(setattr, winutil, "user32", real)
        fake.flags = 0
        self.assertFalse(winutil.leave_menu_mode())
        fake.flags = winutil.GUI_INMENUMODE
        self.assertTrue(winutil.leave_menu_mode())
        self.assertEqual(posted, [winutil.WM_CANCELMODE])


class SetKey(unittest.TestCase):
    """The Ariadne skill's key is set by pressing it in the app."""

    def setUp(self):
        import tkinter as tk
        from types import SimpleNamespace as NS
        from imagine_overlay import theme as T
        from imagine_overlay.teleport import page as PG
        self.PG = PG
        self.root = tk.Tk()
        self.root.withdraw()
        T.setup(self.root)
        self.addCleanup(self.root.destroy)
        s = {"teleport_skill": True, "teleport_key": "", "teleport_enabled": True, "teleport_page": 0}
        tab = PG.TeleportPage.__new__(PG.TeleportPage)
        tab.app = NS(root=self.root, current="Hero", char_settings=lambda n: s, save_settings=lambda: None,
                     settings={})
        tab.listening, tab.loading = None, False
        tab.v_enabled, tab.v_skill, tab.v_key = tk.BooleanVar(value=True), tk.BooleanVar(value=True), tk.StringVar()
        tab.key_label, tab.status, tab.how = tk.Label(self.root), tk.Label(self.root), tk.Label(self.root)
        tab.key_button = tk.Button(self.root)
        from tkinter import ttk
        tab.v_page, tab.page_box = tk.StringVar(value=PG.NO_PAGE), ttk.Combobox(self.root)
        tab.depends = []
        tab.v_style, tab.v_size = tk.StringVar(value="groups"), tk.StringVar(value="100")
        tab.preview_soon = lambda ms=0: None
        self.tab, self.s = tab, s

    def press(self, keysym, state=0):
        from types import SimpleNamespace as NS
        return self.tab._pressed(NS(keysym=keysym, state=state))

    def test_the_key_names(self):
        k = self.PG.key_of
        self.assertEqual([k("4"), k("F2"), k("q"), k("Q"), k("F12")], ["4", "f2", "q", "q", "f12"])
        for keysym in ("Escape", "Return", "space", "Tab", "Delete", "Up", "minus", "KP_1", "F13"):
            self.assertIsNone(k(keysym), keysym)

    def test_pressing_a_key_sets_it(self):
        self.tab.listen()
        self.assertIsNotNone(self.tab.listening)
        self.press("Shift_L")                               # a modifier alone: still waiting
        self.assertIsNotNone(self.tab.listening)
        self.press("e")
        self.assertEqual(self.s["teleport_key"], "e")
        self.assertIsNone(self.tab.listening)               # stops listening
        self.assertEqual(self.tab.key_label.cget("text"), "E")

    def test_combinations_and_other_keys_are_refused(self):
        self.tab.listen()
        self.press("4", state=0x0004)                       # Ctrl+4
        self.press("4", state=0x0001)                       # Shift+4
        self.press("Return")
        self.assertEqual(self.s["teleport_key"], "")
        self.assertIsNotNone(self.tab.listening)            # still waiting for a usable key
        self.press("F5")
        self.assertEqual(self.s["teleport_key"], "f5")

    def test_f10_is_taken_and_tks_own_binding_comes_back(self):
        before = self.root.bind_all("<Key-F10>")
        self.tab.listen()
        self.press("F10", state=0x20000)                    # (Windows: a system key)
        self.assertEqual(self.s["teleport_key"], "f10")
        self.assertEqual(self.root.bind_all("<Key-F10>"), before)

    def test_any_other_key_by_its_code(self):
        from types import SimpleNamespace as NS
        self.tab.listen()
        self.tab._pressed(NS(keysym="equal", state=0, keycode=187))
        self.assertEqual((self.s["teleport_key"], self.s["teleport_key_name"]), ("vk:187", "="))
        self.assertEqual(self.tab.key_label.cget("text"), "=")

    def test_escape_cancels(self):
        self.s["teleport_key"] = "3"
        self.tab.v_key.set("3")
        self.tab.listen()
        self.press("Escape")
        self.assertIsNone(self.tab.listening)
        self.assertEqual(self.s["teleport_key"], "3")


if __name__ == "__main__":
    unittest.main()

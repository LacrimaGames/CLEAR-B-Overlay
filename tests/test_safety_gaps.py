"""The ground check's safety gaps (A1-A7): no bag double-click while a vendor's, a stall's, the
Bazaar Post's or the trade window is open; no click after a cancel or endless pauses; a drag lets
go only over a shown window (or where it pressed, at exit); keys and the app's own clicks only
with the game in front; quitting asks about every running tool."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import logging
import types
import unittest
from unittest import mock

from imagine_overlay import safety as S

VENDOR, POST, OTHER = 0x172498C, S.BAZAAR_POST_CLASS, 0x1234
TRADE_CONTROL, REPAIR_CONTROL = 9283, 9056


def fake_game(classes=(), trade=False, talking=False, hidden=(), repair_is=None, held=None):
    """A game whose controls 0.. have the classes `classes` (all shown but `hidden`), its trade
    window open if `trade`, talking to an NPC if `talking`; bag `held` {slot: (item, count)}."""
    controls = {n: 1000 + n for n in range(len(classes))}
    class_of = {1000 + n: cls for n, cls in enumerate(classes)}
    if repair_is is not None:
        controls[len(classes)] = REPAIR_CONTROL
        class_of[REPAIR_CONTROL] = repair_is
    clicked = []

    class Reads:
        def control(self, number):
            return {S.TRADE_WINDOW: TRADE_CONTROL if trade else None,
                    S.REPAIR_WINDOW: REPAIR_CONTROL if repair_is is not None else None}.get(number)

        def control_count(self):
            return len(controls)

        def find_control(self, n):
            return controls.get(n)

        def shown(self, c):
            return c not in hidden

        def inventory(self):
            return dict(held or {})

    class Memory:
        pid = None

        def u32(self, at):
            return class_of.get(at, 0)

    class Game:
        reads, m = Reads(), Memory()

        def in_conversation(self):
            return talking

        def _double_click_item(self, slot):
            clicked.append(slot)

    return Game(), clicked


def no_described_hidden():
    """describe() of a fake control: nothing hidden (the shown flag says it)."""
    return mock.patch.object(S, "describe", lambda gui, c: f"control {c}")


class HandoverWindows(unittest.TestCase):
    def setUp(self):
        p = no_described_hidden()
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(S.I, "Gui", lambda m: object()).start()

    def test_what_is_open_is_named(self):
        self.assertIsNone(S.handover_window(fake_game([OTHER, OTHER])[0]))
        self.assertEqual(S.handover_window(fake_game([OTHER, VENDOR])[0]), "A vendor's or a bazaar stall's window")
        self.assertEqual(S.handover_window(fake_game([POST])[0]), "The Bazaar Post")
        self.assertEqual(S.handover_window(fake_game([], trade=True)[0]), "The trade window")

    def test_a_closed_one_doesnt_count(self):
        self.assertIsNone(S.handover_window(fake_game([VENDOR], hidden={1000})[0]))

    def test_the_repair_window_can_be_left_out(self):
        g = fake_game([], repair_is=VENDOR)[0]
        self.assertIsNotNone(S.handover_window(g))
        self.assertIsNone(S.handover_window(g, skip_window=S.REPAIR_WINDOW))

    def test_every_bag_double_click_is_refused_while_one_is_open(self):
        cases = ((S.TankGame, 20), (S.EquipGame, 35000), (S.TeleportGame, 263), (S.SafeGame, 339))
        for cls, item in cases:
            for opened in ({"classes": [VENDOR]}, {"classes": [POST]}, {"trade": True}):
                game, clicked = fake_game(held={4: (item, 2)}, **opened)
                g = cls(game)
                if cls in (S.TankGame, S.EquipGame):
                    g.allow_items({item})
                with mock.patch.object(S, "hands_off", lambda *a, **k: False), \
                        self.assertRaises(S.Forbidden, msg=(cls.__name__, opened)) as caught:
                    g._double_click_item(4)
                self.assertIn(S.HANDOVER_TEXT, str(caught.exception))
                self.assertEqual(clicked, [], (cls.__name__, opened))
            game, clicked = fake_game(held={4: (item, 2)})                 # nothing open: used
            g = cls(game)
            if cls in (S.TankGame, S.EquipGame):
                g.allow_items({item})
            with mock.patch.object(S, "hands_off", lambda *a, **k: False), \
                    mock.patch.object(S, "_resync", lambda: None):
                g._double_click_item(4)
            self.assertEqual(clicked, [4], cls.__name__)

    def test_talking_to_an_npc_stops_all_but_the_repair_kits(self):
        for cls, item, refused in ((S.TankGame, 20, True), (S.EquipGame, 35000, True),
                                   (S.TeleportGame, 263, True), (S.SafeGame, 339, False)):
            game, clicked = fake_game(held={4: (item, 2)}, talking=True)
            g = cls(game)
            if cls in (S.TankGame, S.EquipGame):
                g.allow_items({item})
            with mock.patch.object(S, "hands_off", lambda *a, **k: False), \
                    mock.patch.object(S, "_resync", lambda: None):
                if refused:
                    with self.assertRaises(S.Forbidden, msg=cls.__name__):
                        g._double_click_item(4)
                else:
                    g._double_click_item(4)
            self.assertEqual(clicked, [] if refused else [4], cls.__name__)

    def test_the_popup_says_what_to_close(self):
        from imagine_overlay import problems as P
        e = P.explain("store", f"The Bazaar Post {S.HANDOVER_TEXT}")
        self.assertIn("The Bazaar Post was open", e.what)
        self.assertIn("Close that window", e.fix)


class PausesAndCancels(unittest.TestCase):
    def test_a_cancel_while_waiting_is_a_cancel_not_a_go_ahead(self):
        moves = iter([(1, 1), (2, 2)] * 100)
        with mock.patch.object(S, "user_active", lambda: True), \
                mock.patch.object(S, "_cursor", lambda: next(moves)), \
                mock.patch.object(S, "_buttons_down", lambda: False), \
                mock.patch.object(S.time, "sleep", lambda s: None):
            with self.assertRaises(S.Cancelled):
                S.hands_off(stop=lambda: True)

    def test_a_depository_click_after_three_pauses_is_not_sent(self):
        inp = S.EquipInput.__new__(S.EquipInput)
        clicks = []
        inp._in_any_inventory = lambda c: False
        inp._onto = lambda c: True
        inp.hands_off = lambda: True                       # (the player used the mouse every time)
        inp._in_inventory = lambda: False
        inp._still_on = lambda c: True
        inp._pinned_click = lambda times: clicks.append(times)
        with self.assertRaises(S.Stop) as caught:
            inp._click(5)
        self.assertEqual(str(caught.exception), S.KEPT_MOVING)
        self.assertEqual(clicks, [])

    def test_a_depository_click_needs_the_pointer_still_on_it(self):
        inp = S.EquipInput.__new__(S.EquipInput)
        clicks = []
        inp._in_any_inventory = lambda c: False
        inp._onto = lambda c: True
        inp.hands_off = lambda: False
        inp._in_inventory = lambda: False
        inp._still_on = lambda c: False                    # (moved off it just now)
        inp._pinned_click = lambda times: clicks.append(times)
        with self.assertRaises(S.Stop):
            inp._click(5)
        self.assertEqual(clicks, [])
        inp._still_on = lambda c: True
        inp._click(5)
        self.assertEqual(clicks, [1])


class LetGo(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)                  # (its warnings: expected here)
        self.addCleanup(logging.disable, logging.NOTSET)

    def inp(self, shown):
        inp = S.EquipInput.__new__(S.EquipInput)
        inp._g = types.SimpleNamespace(reads=types.SimpleNamespace(shown=lambda w: w in shown))
        inp._gui = types.SimpleNamespace(geometry=lambda c: ((0, 0, 10, 10), None))
        inp._over_window = lambda w: False                 # (the pointer is over neither)
        inp._pointer_on = lambda c, margin=4: False
        inp._to_screen = lambda x, y: (500 + x, 600 + y)
        return inp

    def test_over_neither_window_it_goes_back_onto_the_box_first(self):
        moved = []
        with mock.patch.object(S, "_back_to", lambda home: moved.append((home.x, home.y))), \
                mock.patch.object(S, "_unpin", lambda: None):
            self.assertEqual(self.inp({"box", "inventory"})._let_go_spot("box", "inventory", "cell", "slot"), "box")
            self.assertEqual(self.inp({"inventory"})._let_go_spot("box", "inventory", "cell", "slot"), "inventory")
            self.assertIsNone(self.inp(set())._let_go_spot("box", "inventory", "cell", "slot"))
        self.assertEqual(moved, [(505, 605), (505, 605)])

    def test_on_the_bag_cell_it_lets_go_there(self):
        inp = self.inp({"box", "inventory"})
        inp._over_window = lambda w: w == "inventory"
        inp._pointer_on = lambda c, margin=4: c == "slot"
        self.assertEqual(inp._let_go_spot("box", "inventory", "cell", "slot"), "inventory")

    def test_at_exit_a_held_drag_lets_go_where_it_pressed(self):
        done = []
        with mock.patch.dict(S._PUT, {"held": True, "home": S.W.POINT(7, 8)}), \
                mock.patch.object(S, "_back_to", lambda home: done.append(("back", home.x, home.y))), \
                mock.patch.object(S, "_unpin", lambda: done.append("unpin")), \
                mock.patch.object(S, "_left_button", lambda down: done.append(("button", down))):
            S.let_go_at_exit()
        self.assertIn(("back", 7, 8), done)
        self.assertLess(done.index(("back", 7, 8)), done.index(("button", False)))
        done.clear()
        with mock.patch.dict(S._PUT, {"held": False}), \
                mock.patch.object(S, "_unpin", lambda: done.append("unpin")), \
                mock.patch.object(S, "_left_button", lambda down: done.append(("button", down))):
            S.let_go_at_exit()
        self.assertNotIn(("button", False), done)                   # (nothing held: no click at all)


class GameInFront(unittest.TestCase):
    def test_no_own_click_or_key_without_the_game_in_front(self):
        inp = S.EquipInput.__new__(S.EquipInput)
        inp._in_front = lambda: False
        with mock.patch.object(S, "_left_button", lambda down: self.fail("clicked")):
            with self.assertRaises(S.Stop):
                inp._pinned_click(1)
        fixer = S.FixerInput.__new__(S.FixerInput)
        fixer._in_front = lambda: False
        with mock.patch.object(S, "_key", lambda vk, up: self.fail("typed")):
            with self.assertRaises(S.Stop):
                fixer._press(1, S.TYPING_VK and next(iter(S.TYPING_VK)))

    def test_no_skill_key_without_the_game_in_front(self):
        inp = S.TeleportInput.__new__(S.TeleportInput)
        inp._g = object()
        inp._inp = types.SimpleNamespace(press_key=lambda key: self.fail("pressed"))
        with mock.patch.object(S, "game_in_front", lambda g: False):
            with self.assertRaises(S.Stop):
                inp.press_skill("1")

    def test_the_popup_says_to_keep_the_game_in_front(self):
        from imagine_overlay import problems as P
        self.assertIn("not in front", P.explain("fixer", S.NOT_IN_FRONT).what)


class Quitting(unittest.TestCase):
    def test_any_running_tool_is_asked_about(self):
        from imagine_overlay import app as A
        app = A.App.__new__(A.App)
        app.root = None
        app.closing = False
        app.why_not_restart = lambda: "Store in Tank is running"
        asked = []
        with mock.patch.object(A.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or False):
            app.quit()
        self.assertTrue(asked and asked[0].startswith("Store in Tank is running. Exit anyway?"))
        self.assertFalse(app.closing)                       # (No: the app stays)


if __name__ == "__main__":
    unittest.main()

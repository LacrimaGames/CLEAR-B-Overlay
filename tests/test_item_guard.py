"""The item-loss guard (safety.py, item_guard.py): a discard question open in a game stops
everything the app does in the games, until it is gone and the player pressed OK."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import ctypes
import struct
import threading
import types
import unittest
from unittest import mock

from imagine_overlay import ready, safety as S

QUESTION = "Valuable Card has been selected for disposal. Are you sure you want to discard this?"
WARP = "You are warping to [Shinjuku] Babel, using an Ariadne's Thread. Is this okay?"


class FakeGame:
    """A client's memory with some controls: {number: address}, each with a class (its vtable),
    shown or not, children, and text boxes' texts."""

    def __init__(self):
        self.controls, self.words, self.kids, self.shown_ = {}, {}, {}, {}
        self.next = 0x1000

    def _new(self, cls):
        self.next += 0x1000
        self.words[self.next] = cls
        return self.next

    def add_question(self, number, text, shown=True):
        popup = self._new(S.QUESTION_CLASS)
        self.controls[number] = popup
        self.shown_[popup] = shown
        parts = []
        for t in (text, "Yes", "No"):
            part = self._new(S.QUESTION_PART_CLASS)
            holder, string = self.next + 0x100, self.next + 0x200
            self.words[part + S.QUESTION_TEXT_AT] = holder
            self.words[holder + 0x1C] = string
            self.words[string] = len(t)
            self.words[("text", string + 4)] = t.encode("utf-16-le")
            parts.append(part)
        self.kids[popup] = parts
        return popup

    def add_window(self, number):
        self.controls[number] = self._new(0x1234)

    # memory
    def u32(self, a):
        return self.words.get(a, 0)

    ptr = u32

    def read(self, a, n):
        return self.words[("text", a)][:n]

    # reads
    def control_count(self):
        return max(self.controls, default=0)

    def find_control(self, n):
        return self.controls.get(n)

    def shown(self, c):
        return self.shown_.get(c, False)

    def children(self, c):
        return self.kids.get(c, [])


def watch(game):
    return S.LossWatch(game, game, gui=object())


class Base(unittest.TestCase):
    def setUp(self):
        S._LOSS["listeners"] = []
        S._LOSS["acted"] = None
        S.release()
        patcher = mock.patch.object(S, "describe", lambda gui, c: f"{c:#x} (class ...)")
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        S._LOSS["listeners"] = []
        S._LOSS["acted"] = None
        S.release()


class Spotting(Base):
    def test_finds_the_open_discard_question(self):
        g = FakeGame()
        for n in range(1, 40):
            g.add_window(n)
        g.add_question(15, QUESTION)
        self.assertEqual(watch(g).question(), f"{QUESTION} Yes No")

    def test_a_hidden_one_or_another_question_is_not_it(self):
        g = FakeGame()
        g.add_question(15, QUESTION, shown=False)
        g.add_question(16, WARP)
        self.assertIsNone(watch(g).question())

    def test_a_popup_made_later_is_found(self):
        g = FakeGame()
        g.add_window(1)
        w = watch(g)
        self.assertIsNone(w.question())
        g.add_question(2, QUESTION)               # (the count of controls changed: looked through again)
        self.assertIsNotNone(w.question())

    def test_the_same_popup_shown_again_is_found_at_once(self):
        g = FakeGame()
        popup = g.add_question(5, QUESTION, shown=False)
        w = watch(g)
        self.assertIsNone(w.question())
        g.shown_[popup] = True
        self.assertIsNotNone(w.question())

    def test_a_failed_read_is_no_question_and_no_crash(self):
        broken = types.SimpleNamespace(control_count=lambda: 1 / 0)
        self.assertIsNone(S.LossWatch(broken, broken).question())

    def test_the_look_is_quick(self):
        import time
        g = FakeGame()
        for n in range(1, 200):
            g.add_window(n)
        w = watch(g)
        w.question()
        t = time.perf_counter()
        for _ in range(100):
            w.question()
        self.assertLess((time.perf_counter() - t) / 100, 0.002)


class Tripping(Base):
    def test_trip_stops_and_release_frees(self):
        heard = []
        S.on_trip(lambda pid, where, text: heard.append((pid, where, text)))
        self.assertFalse(S.items_at_risk())
        S._guard()
        S.trip(QUESTION, "Hero", 42)
        S.trip("again", "Other", 7)              # (once: the first one is kept)
        self.assertTrue(S.items_at_risk())
        self.assertEqual(S.loss_seen(), ("Hero", QUESTION))
        self.assertEqual(heard, [(42, "Hero", QUESTION)])
        with self.assertRaises(S.ItemsAtRisk) as e:
            S._guard()
        self.assertEqual(str(e.exception), S.LOSS_MESSAGE)
        self.assertIsInstance(e.exception, S.Forbidden)
        S.release()
        S._guard()
        self.assertIsNone(S.loss_seen())

    def test_the_message(self):
        self.assertEqual(S.LOSS_MESSAGE, "Discard confirmation window detected. To protect your items, "
                                         "every function has been stopped.")

    def test_check_trips_on_the_question(self):
        g = FakeGame()
        g.add_question(3, QUESTION)
        w = watch(g)
        w.where, w.pid = "Hero", 9
        with self.assertRaises(S.ItemsAtRisk):
            w.check()
        self.assertEqual(S.loss_seen()[0], "Hero")

    def test_ready_says_why(self):
        app = types.SimpleNamespace()
        self.assertIsNone(ready.busy(app))
        S.trip(QUESTION)
        self.assertIn("item-discard prompt", ready.busy(app))
        self.assertIn("item-discard prompt", ready.busy(app, "gear"))


class EveryActionStops(Base):
    """While it is tripped, nothing reaches the game: the bundle's Input, the Games' actions and
    the keys, wheel turns and presses sent by safety.py; a let-go always does."""

    def test_the_input_refuses_every_action(self):
        calls = []

        class Inp:
            def __getattr__(self, name):
                return lambda *a, **k: calls.append(name) or name

        gated = S._gate(types.SimpleNamespace(), Inp())
        self.assertEqual(gated.click_control(1, what="x"), "click_control")
        S.trip(QUESTION)
        for name in ("click_control", "click_burst", "click_at", "hover_control", "press_key",
                     "hold_key", "bring_to_front", "click_world"):
            with self.assertRaises(S.ItemsAtRisk, msg=name):
                getattr(gated, name)()
        self.assertEqual(gated.in_front(), "in_front")        # (a read)
        self.assertEqual(calls, ["click_control", "in_front"])

    def test_the_input_looks_before_each_action(self):
        g = FakeGame()
        calls = []
        inp = types.SimpleNamespace(click_control=lambda *a, **k: calls.append("click"))
        gated = S._Gated(inp, watch(g))
        gated.click_control(1)
        g.add_question(4, QUESTION)                # opened between two clicks
        with self.assertRaises(S.ItemsAtRisk):
            gated.click_control(1)
        self.assertEqual(calls, ["click"])
        self.assertTrue(S.items_at_risk())

    def test_every_input_wrapper_is_gated(self):
        g = types.SimpleNamespace(m=None, reads=None)
        inp = types.SimpleNamespace(click_control=lambda *a, **k: None)
        gui = object()
        for made in (S.SafeInput(g, inp), S.MixInput(g, inp, gui), S.TeleportInput(g, inp, gui),
                     S.EquipInput(g, inp, lambda b, s: None, gui), S.FixerInput(g, inp, lambda b, s: None, gui)):
            self.assertIsInstance(made._inp, S._Gated, type(made).__name__)

    def test_the_games_actions_refused(self):
        called = []

        class Game:
            m = reads = None

            def __getattr__(self, name):
                return lambda *a, **k: called.append(name) or name

        S.trip(QUESTION)
        for cls, names in ((S.SafeGame, ("open_inventory", "begin_command", "_double_click_item")),
                           (S.MixGame, ("open_inventory", "talk_to_taurine_vendor")),
                           (S.TeleportGame, ("open_inventory", "_double_click_item")),
                           (S.EquipGame, ("open_inventory", "begin_command", "_double_click_item")),
                           (S.TankGame, ("open_inventory", "_double_click_item")),
                           (S.FixerGame, ("begin_command", "_input"))):
            g = cls(Game())
            for name in names:
                with self.assertRaises(S.ItemsAtRisk, msg=f"{cls.__name__}.{name}"):
                    attr = getattr(g, name)
                    attr(1) if name.startswith("_double") else attr()
        self.assertEqual(called, [])
        self.assertEqual(S.ReadOnlyGame(Game()).character_effects(), "character_effects")   # reads go on

    def test_presses_refused_let_goes_never(self):
        sent = []
        with mock.patch.object(ctypes.windll.user32, "SendInput", lambda *a: sent.append(a) or 1), \
                mock.patch.object(S.time, "sleep", lambda s: None):
            S.trip(QUESTION)
            for press in (lambda: S._left_button(True), lambda: S._key(0x41, False), lambda: S._press_vk(0x41),
                          lambda: S._wheel_turn(True), lambda: S._unicode_key("x")):
                with self.assertRaises(S.ItemsAtRisk):
                    press()
            self.assertEqual(sent, [])
            S._left_button(False)                    # a held button is always let go
            S._key(0x11, True)                       # ... and a held key
            self.assertEqual(len(sent), 2)


class PointerAway(Base):
    def test_not_while_a_button_is_held(self):
        moved = []
        with mock.patch.object(ctypes.windll.user32, "SetCursorPos", lambda x, y: moved.append((x, y))), \
                mock.patch.object(S, "_buttons_down", lambda: [0x01]):
            self.assertFalse(S.pointer_away(0x1234, wait=0))
        S._PUT["held"] = True
        try:
            with mock.patch.object(ctypes.windll.user32, "SetCursorPos", lambda x, y: moved.append((x, y))), \
                    mock.patch.object(S, "_buttons_down", lambda: []):
                self.assertFalse(S.pointer_away(0x1234, wait=0))
        finally:
            S._PUT["held"] = False
        self.assertEqual(moved, [])

    def test_to_the_top_left_corner(self):
        moved = []

        def to_screen(hwnd, point):
            point._obj.x, point._obj.y = 100, 200
            return 1

        u = ctypes.windll.user32
        with mock.patch.object(u, "SetCursorPos", lambda x, y: moved.append((x, y))), \
                mock.patch.object(u, "ClientToScreen", to_screen), mock.patch.object(u, "IsIconic", lambda h: 0), \
                mock.patch.object(S, "_buttons_down", lambda: []):
            self.assertTrue(S.pointer_away(0x1234, wait=0))
        self.assertEqual(moved, [(100 + S.CORNER, 200 + S.CORNER)])

    def test_a_drag_lets_go_first(self):
        S._PUT["held"] = True
        moved = []

        def let_go():
            S._PUT["held"] = False

        timer = threading.Timer(0.1, let_go)
        u = ctypes.windll.user32
        with mock.patch.object(u, "SetCursorPos", lambda x, y: moved.append((x, y))), \
                mock.patch.object(u, "ClientToScreen", lambda h, p: 1), mock.patch.object(u, "IsIconic", lambda h: 0), \
                mock.patch.object(S, "_buttons_down", lambda: []):
            timer.start()
            try:
                self.assertTrue(S.pointer_away(0x1234, wait=2))
            finally:
                timer.cancel()
                S._PUT["held"] = False
        self.assertEqual(len(moved), 1)


class OnlyWhileTheAppActs(Base):
    """The background look trips only while a run is going or just after the app's own action: a
    question the player brings up by hand, with the app idle, is the player's own."""

    def guard(self, busy=None):
        from imagine_overlay import item_guard as IG
        g = FakeGame()
        g.add_question(15, QUESTION)
        client = types.SimpleNamespace(pid=1, label=lambda: "Hero")
        app = types.SimpleNamespace(clients={1: client}, busy=busy, mixer=None, teleports=None, gear=None,
                                    storing=None, ui_fixer=None)
        guard = IG.ItemGuard.__new__(IG.ItemGuard)
        guard.app, guard.watches = app, {1: (g, watch(g))}
        return guard

    def test_by_hand_with_the_app_idle_nothing_happens(self):
        self.guard().look()
        self.assertFalse(S.items_at_risk())

    def test_just_after_an_action_it_trips(self):
        S._guard()                                    # (an action of the app passed)
        self.assertTrue(S.acted_lately())
        self.guard().look()
        self.assertTrue(S.items_at_risk())

    def test_long_after_an_action_nothing_happens(self):
        S._guard()
        S._LOSS["acted"] -= S.LOSS_AFTER + 1
        self.assertFalse(S.acted_lately())
        self.guard().look()
        self.assertFalse(S.items_at_risk())

    def test_while_a_run_is_going_it_trips(self):
        self.guard(busy=types.SimpleNamespace(label=lambda: "Hero")).look()
        self.assertTrue(S.items_at_risk())

    def test_an_action_with_the_question_open_trips(self):
        g = FakeGame()
        g.add_question(15, QUESTION)
        with self.assertRaises(S.ItemsAtRisk):
            watch(g).check()                          # (by hand, but the app is about to act: it stops)
        self.assertTrue(S.items_at_risk())


class TrippedInARun(Base):
    """A run's own look trips the guard knowing only its process: the app names the character,
    and moves the pointer off that game window even with one of its own windows in front."""

    def test_named_and_the_pointer_moved_off_that_game(self):
        from imagine_overlay import item_guard as IG
        client = types.SimpleNamespace(pid=7, hwnd=0x1234, label=lambda: "Hero")
        guard = IG.ItemGuard.__new__(IG.ItemGuard)
        guard.app = types.SimpleNamespace(clients={7: client})
        moved = []

        class Now:                                    # (the pointer's thread, run at once)
            def __init__(self, target, args=(), **k):
                self.go = lambda: target(*args)

            def start(self):
                self.go()
        with mock.patch.object(IG.threading, "Thread", Now), \
            mock.patch.object(IG.ItemGuard, "_pointer_away", staticmethod(moved.append)), \
            mock.patch.object(IG.ctypes.windll.user32, "GetForegroundWindow", lambda: 0x9999):
            S.on_trip(guard._tripped)
            g = FakeGame()
            g.add_question(15, QUESTION)
            g.pid = 7
            with self.assertRaises(S.ItemsAtRisk):
                S.LossWatch(g, g, gui=object(), pid=7).check()
        self.assertEqual(moved, [0x1234])
        self.assertEqual(S.loss_seen()[0], "Hero")

    def test_every_run_ends_as_on_any_other_stop(self):
        from imagine_overlay.repair import bot as RB
        from imagine_overlay.mixer import core
        # (each run's own "except Stop" ends it and clears its running state: repair, kits, the
        # mixer, Store in Tank, the UI Fixer; the gear swap and warps end on any exception)
        self.assertTrue(issubclass(S.ItemsAtRisk, RB.Stop))
        self.assertTrue(issubclass(S.ItemsAtRisk, core.Stop))
        self.assertTrue(issubclass(S.ItemsAtRisk, S.Stop))
        S.trip(QUESTION, "Hero")
        app = types.SimpleNamespace(busy=None, mixer=None, teleports=None, gear=None, storing=None, ui_fixer=None)
        self.assertEqual(ready.busy(app), S.LOSS_STOPPED)               # (greyed out until OK)
        S.release()
        self.assertIsNone(ready.busy(app))                              # (and back after OK)


class StaysOverTheGame(unittest.TestCase):
    """The red window (and the app's other popups over the game) stays topmost while open: a click
    into the game, the question's No, doesn't hide it."""

    def test_topmost_again_after_bring_to_fronts_300_ms_and_kept(self):
        from imagine_overlay import winutil as WU
        later, kept = [], []

        class Top:
            exists = True
            topmost = None

            def winfo_exists(self):
                return self.exists

            def attributes(self, name, value):
                self.topmost = value

            def after(self, ms, fn):
                later.append((ms, fn))
        top = Top()

        def front(t):                                 # (as bring_to_front: topmost, off 300 ms later)
            t.attributes("-topmost", True)
            t.after(300, lambda: t.attributes("-topmost", False))
        with mock.patch.object(WU, "bring_to_front", front), mock.patch.object(WU, "keep_on_top", kept.append):
            WU.stay_on_top(top)
            for _ in range(4):                        # (Tk's timers, in their order)
                later.sort(key=lambda x: x[0])
                ms, fn = later.pop(0)
                later[:] = [(m - ms, f) for m, f in later]
                fn()
            self.assertTrue(top.topmost)
            self.assertGreaterEqual(len(kept), 2)
            top.exists = False                        # (closed: no more)
            pending, later[:] = [f for _, f in later], []
            self.assertTrue(pending)
            for fn in pending:
                fn()
        self.assertEqual(later, [])


class OkButton(Base):
    def test_ok_only_once_the_question_is_gone(self):
        from imagine_overlay import item_guard as IG
        guard = IG.ItemGuard.__new__(IG.ItemGuard)
        guard.app, guard.window, guard.note, guard.stopped, guard.watches = None, None, None, True, {}
        S.trip(QUESTION, "Hero")
        with mock.patch.object(IG.sounds, "play", lambda *a, **k: None):
            guard.question_open = lambda: "Hero"
            guard.ok()
            self.assertTrue(S.items_at_risk())
            guard.question_open = lambda: None
            guard.ok()
        self.assertFalse(S.items_at_risk())


class WindowAndAlarmOff(Base):
    """Settings, Item protection: the red window and the alarm can be turned off; the stop can't."""

    def guard(self, on):
        from imagine_overlay import item_guard as IG
        guard = IG.ItemGuard.__new__(IG.ItemGuard)
        stop = threading.Event()
        guard.app = types.SimpleNamespace(settings={IG.POPUP_SETTING: on}, mixer=types.SimpleNamespace(stop=stop),
                                          gear=None, ui_fixer=None, teleports=None, storing=None, clients={})
        guard.window, guard.note, guard.stopped, guard.watches, guard.checked_at = None, None, False, {}, -1e9
        guard.shown = []
        guard._show = lambda: guard.shown.append(1)
        return guard, stop

    def test_on_by_default(self):
        from imagine_overlay import app as A, item_guard as IG
        self.assertIs(A.GLOBAL_DEFAULTS[IG.POPUP_SETTING], True)
        self.assertTrue(IG.popup_on(types.SimpleNamespace(settings={})))
        self.assertFalse(IG.popup_on(types.SimpleNamespace(settings={IG.POPUP_SETTING: False})))

    def test_on_the_window_and_the_alarm(self):
        from imagine_overlay import item_guard as IG
        guard, stop = self.guard(True)
        played = []
        S.trip(QUESTION, "Hero")
        with mock.patch.object(IG.sounds, "play", lambda *a, **k: played.append(a[0])):
            guard.tick()
        self.assertTrue(stop.is_set())
        self.assertEqual((played, guard.shown), (["alarm"], [1]))
        self.assertTrue(S.items_at_risk())

    def test_off_everything_still_stops_without_window_or_alarm(self):
        from imagine_overlay import item_guard as IG
        guard, stop = self.guard(False)
        played = []
        guard.question_open = lambda: "Hero"
        S.trip(QUESTION, "Hero")
        with mock.patch.object(IG.sounds, "play", lambda *a, **k: played.append(a[0])):
            guard.tick()
        self.assertTrue(stop.is_set())                       # (the runs stopped all the same)
        self.assertEqual((played, guard.shown), ([], []))
        self.assertTrue(S.items_at_risk())                   # (the question is still open: still stopped)
        with self.assertRaises(S.ItemsAtRisk):
            S._guard()                                       # (no action of the app goes out)

    def test_off_it_lets_go_once_the_question_is_gone(self):
        guard, _ = self.guard(False)
        guard.question_open = lambda: "Hero"
        S.trip(QUESTION, "Hero")
        guard.tick()
        self.assertTrue(S.items_at_risk())
        guard.question_open = lambda: None
        guard.tick()                                         # (looked less than RELEASE_EVERY ago: not yet)
        self.assertTrue(S.items_at_risk())
        guard.checked_at = -1e9
        guard.tick()
        self.assertFalse(S.items_at_risk())

    def test_the_settings_card_and_the_tour(self):
        from imagine_overlay import whatsnew as WN
        steps = [s for s in WN.STEPS if "item_guard" in s[2]]
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0][1], ("settings",))
        self.assertIn("item_guard", WN.SPOTS)
        import inspect
        from imagine_overlay import app as A
        source = inspect.getsource(A.App)
        self.assertIn("self.guard_tick", source)
        self.assertIn("IG.WARNING, fg=T.RED", source)


if __name__ == "__main__":
    unittest.main()

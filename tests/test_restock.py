"""CLEAR-B Restock (restock/, safety.RestockGame and RestockInput): it only reads, and clicks only the
entry you clicked, the amount window's keys and its Confirm | Close while that window shows your item
over a vendor's Buy list; it never buys more than the bag takes."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from imagine_overlay import safety as S                     # noqa: E402
from imagine_overlay.restock import core as R               # noqa: E402

VENDOR, ENTRY, OTHER_ENTRY, AMOUNT, KEY, BUY, CANCEL, INVENTORY, CELL = 300, 301, 302, 400, 401, 420, 421, 200, 201
LIST_ROW = (310, 311, 312, 313, 314, 315)     # the Buy list's own buttons
ITEM = 106


def fixture():
    """A fake client: a Buy list 300 (entries 301, 302), an amount window 400 (key 401, buttons
    420 and 421), the inventory window 200 (cell 201)."""
    kids = {VENDOR: [ENTRY, OTHER_ENTRY, 330], 330: list(LIST_ROW), AMOUNT: [KEY, 440], 440: [BUY, CANCEL],
            INVENTORY: [CELL]}
    classes = {VENDOR: S.VENDOR_CLASS, AMOUNT: S.AMOUNT_CLASS, ENTRY: S.RESTOCK_ENTRY_CLASS,
               OTHER_ENTRY: S.RESTOCK_ENTRY_CLASS, KEY: S.RESTOCK_KEY_CLASS, BUY: S.RESTOCK_BUTTON_CLASS,
               CANCEL: S.RESTOCK_BUTTON_CLASS, CELL: S.RESTOCK_ENTRY_CLASS,
               **{b: S.RESTOCK_BUTTON_CLASS for b in LIST_ROW}}
    state = {"item": ITEM, "captions": {BUY: " Confirm ", CANCEL: "Close",
                                        **dict(zip(LIST_ROW, S.RESTOCK_LIST_BUTTONS))},
             "hidden": set(), "hovered": None, "inventory": False, "greyed": set()}

    class Memory:
        def u32(self, at):
            if at == AMOUNT + S.AMOUNT_ITEM_AT:
                return state["item"]
            if at >= 10_000:                                  # a caption's length
                return len(state["captions"][at - 10_000])
            return 0

        def ptr(self, at):
            for b in state["captions"]:
                if at == b + S.BUTTON_CAPTION_AT:
                    return 5_000 + b
                if at == 5_000 + b + 0x1C:
                    return 10_000 + b
            return 0

        def read(self, at, n):
            return state["captions"][at - 4 - 10_000].encode("utf-16-le")[:n]

    class Reads:
        def children(self, o):
            return kids.get(o, [])

        def shown(self, o):
            return o not in state["hidden"]

        def find_control(self, n):
            return INVENTORY if n == S.INVENTORY_WINDOW and state["inventory"] else None

    class Gui:
        def describe(self, o):
            return f"control (class {classes.get(o, 0x1):#x})" + (" (greyed out)" if o in state["greyed"] else "")

        def hovered(self):
            return state["hovered"]

        def geometry(self, o):
            return ({BUY: 10, CANCEL: 60}.get(o, o * 10), 0, 10, 10), None

    class Game:
        reads, m = Reads(), Memory()

    clicked = []

    class Inp:
        def click_control(self, c, what):
            clicked.append(c)

        def click_at(self, x, y, on_target, button="left", what="", hold_frames=0, again=None):
            clicked.append((x, y))

        def __getattr__(self, name):
            return lambda *a, **k: name

    return S.RestockInput(Game(), Inp(), ITEM, gui=Gui()), state, clicked


class OnlyReadsAndBuys(unittest.TestCase):
    def setUp(self):
        self.shown = S.shown
        S.shown = lambda g, n: None          # (the inventory window: closed unless a test opens it)
        self.addCleanup(setattr, S, "shown", self.shown)

    def test_the_game_only_reads(self):
        class Game:
            def __getattr__(self, name):
                return lambda *a, **k: name

        g = S.RestockGame(Game())
        for name in ("talk", "choose", "_answer_menu", "open_inventory", "_double_click_item", "_input",
                     "begin_command", "force_discard", "use_item", "close_window", "walk_to_point", "find_npc"):
            with self.assertRaises(S.Forbidden, msg=name):
                getattr(g, name)
        self.assertEqual(g.inventory_slots(), "inventory_slots")
        with self.assertRaises(S.Forbidden):
            S.restock_input(S.MixGame(Game()), ITEM)          # (only Restock's own Game)

    def test_keys_confirm_and_close_only_while_it_shows_the_item_over_the_buy_list(self):
        inp, state, clicked = fixture()
        with self.assertRaises(S.Forbidden):                  # no Buy list picked in yet
            inp.press_confirm(AMOUNT, "x")
        inp.remember(VENDOR, ENTRY)
        inp.tap_key(KEY, AMOUNT, "1")
        inp.press_confirm(AMOUNT, "Buy 1")
        inp.press_close(AMOUNT)
        self.assertEqual(clicked, [KEY, BUY, CANCEL])
        state["item"] = 152                                   # another item in the window
        for act in (lambda: inp.press_confirm(AMOUNT, "x"), lambda: inp.tap_key(KEY, AMOUNT, "1"),
                    lambda: inp.press_close(AMOUNT)):
            with self.assertRaises(S.Forbidden):
                act()
        state["item"] = ITEM
        for left in ("Sell", "Trade", "", "Confirm All", "Buy"):    # the window for anything else
            state["captions"][BUY] = left
            with self.assertRaises(S.Forbidden, msg=left):
                inp.press_confirm(AMOUNT, "x")
            with self.assertRaises(S.Forbidden, msg=left):
                inp.tap_key(KEY, AMOUNT, "1")
        state["captions"][BUY] = "Confirm"
        for i, other in ((0, "Sell"), (2, "Trade"), (5, "OK")):    # over a list that isn't a Buy list
            was = state["captions"][LIST_ROW[i]]
            state["captions"][LIST_ROW[i]] = other
            with self.assertRaises(S.Forbidden, msg=other):
                inp.press_confirm(AMOUNT, "x")
            state["captions"][LIST_ROW[i]] = was
        state["hidden"].add(VENDOR)                           # the Buy list closed
        with self.assertRaises(S.Forbidden):
            inp.press_confirm(AMOUNT, "x")
        state["hidden"].clear()
        state["hidden"].add(AMOUNT)
        with self.assertRaises(S.Forbidden):                  # a hidden window
            inp.press_confirm(AMOUNT, "x")
        state["hidden"].clear()
        with self.assertRaises(S.Forbidden):                  # not a key of the window
            inp.tap_key(ENTRY, AMOUNT, "1")
        with self.assertRaises(S.Forbidden):                  # not an amount window
            inp.press_confirm(VENDOR, "x")
        self.assertEqual(clicked, [KEY, BUY, CANCEL])

    def test_the_buy_lists_buy_button(self):
        inp, state, clicked = fixture()
        with self.assertRaises(S.Forbidden):                  # no Buy list picked in yet
            inp.press_list_buy()
        inp.remember(VENDOR, ENTRY)
        self.assertTrue(inp.press_list_buy())
        self.assertEqual(clicked, [LIST_ROW[0]])
        state["greyed"].add(LIST_ROW[0])                      # nothing selected: not pressed
        self.assertFalse(inp.press_list_buy())
        state["greyed"].clear()
        state["captions"][LIST_ROW[0]] = "Sell"                # (not a Buy list any more)
        with self.assertRaises(S.Forbidden):
            inp.press_list_buy()
        state["captions"][LIST_ROW[0]] = "Buy"
        state["hidden"].add(VENDOR)
        with self.assertRaises(S.Forbidden):
            inp.press_list_buy()
        self.assertEqual(clicked, [LIST_ROW[0]])

    def test_only_the_entry_clicked_in_its_list(self):
        inp, state, clicked = fixture()
        with self.assertRaises(S.Forbidden):                  # nothing remembered: no entry clicked
            inp.click_entry(3015, 5)
        with self.assertRaises(S.Forbidden):                  # not an entry
            inp.remember(VENDOR, KEY)
        with self.assertRaises(S.Forbidden):                  # not a Buy list
            inp.remember(AMOUNT, ENTRY)
        inp.remember(VENDOR, ENTRY)
        inp.click_entry(3015, 5)                              # ENTRY is at x 3010-3019
        with self.assertRaises(S.Forbidden):                  # off the entry
            inp.click_entry(3025, 5)
        state["hidden"].add(VENDOR)
        with self.assertRaises(S.Forbidden):                  # the list closed
            inp.click_entry(3015, 5)
        self.assertEqual(clicked, [(3015, 5)])

    def test_never_on_the_inventory_window(self):
        inp, state, clicked = fixture()
        inp.remember(VENDOR, ENTRY)
        S.shown = lambda g, n: INVENTORY if n == S.INVENTORY_WINDOW else None
        real = S._inside
        S._inside = lambda g, c, w: c in (INVENTORY, CELL, KEY)
        self.addCleanup(setattr, S, "_inside", real)
        with self.assertRaises(S.Forbidden):
            inp.tap_key(KEY, AMOUNT, "1")
        self.assertEqual(clicked, [])

    def test_no_keys_drags_or_other_clicks(self):
        inp, _, _ = fixture()
        for name in ("click_at", "click_ground", "click_world", "click_burst", "press_key", "hold_key",
                     "_down_up", "_press_at", "click_repeatedly", "click_paced", "drag", "type_text"):
            with self.assertRaises(S.Forbidden, msg=name):
                getattr(inp, name)
        with self.assertRaises(S.Forbidden):
            S.RestockInput(None, None, "Revival Beads")      # an item is a number


class HowManyFit(unittest.TestCase):
    def test_room(self):
        bag = {0: (1, 1), 1: (ITEM, 30), 2: (ITEM, 99)}
        self.assertEqual(R.room(bag, ITEM, 10, 2, 99, False), 5 * 99)             # 7 free, 2 kept
        self.assertEqual(R.room(bag, ITEM, 10, 2, 99, True), 5 * 99 + 69)         # and the 30 topped up
        self.assertEqual(R.room(bag, ITEM, 3, 0, 99, True), 69)
        self.assertEqual(R.room(bag, ITEM, 3, 1, 99, False), 0)
        self.assertEqual(R.largest(bag, ITEM), 99)
        self.assertEqual(R.largest({}, ITEM), 1)
        self.assertEqual(R.bag_of({0: (1, 1), 49: (2, 2), 55: (3, 3), "x": (4, 4)}, 50), {0: (1, 1), 49: (2, 2)})

    def test_topped_up(self):
        self.assertTrue(R.topped_up({1: (ITEM, 30)}, {1: (ITEM, 99), 2: (ITEM, 5)}, ITEM))
        self.assertFalse(R.topped_up({1: (ITEM, 30)}, {1: (ITEM, 30), 2: (ITEM, 69)}, ITEM))

    def test_most(self):
        self.assertEqual([R.most_of(t) for t in ("1～10000", "1~99", "1-4,000", "", "abc", "1～0")],
                         [10000, 99, 4000, None, None, None])

    def test_money(self):
        self.assertEqual([R.money(t) for t in ("1,500", "500", "", "abc", "1.5")], [1500, 500, None, None, None])


class Picking(unittest.TestCase):
    """watch_pick: an item only when you clicked an entry of a Buy list and nothing else since."""

    def setUp(self):
        self.state = {"vendor": VENDOR, "amount": None, "hovered": None, "buy list": True,
                      "captions": S.RESTOCK_BUTTONS}
        st = self.state
        for name, fake in (("is_buy_list", lambda g, gui, w: st["buy list"] and w == VENDOR),
                           ("captions_in", lambda g, gui, w: st["captions"]),
                           ("_is", lambda gui, o, cls: o in {S.RESTOCK_ENTRY_CLASS: (ENTRY, OTHER_ENTRY),
                                                             S.RESTOCK_BUTTON_CLASS: (999, KEY)}.get(cls, ())),
                           ("_within", lambda g, root, o: root == o or (root, o) in (
                               (VENDOR, ENTRY), (VENDOR, OTHER_ENTRY), (VENDOR, 303), (ENTRY, 303), (VENDOR, 304),
                               (AMOUNT, KEY)))):
            real = getattr(S, name)
            setattr(S, name, fake)
            self.addCleanup(setattr, S, name, real)
        r = R.Restocker.__new__(R.Restocker)
        r.g = types.SimpleNamespace(m=types.SimpleNamespace(u32=lambda at: ITEM))
        r.ui = types.SimpleNamespace(
            window=lambda cls: st["vendor"] if cls == S.VENDOR_CLASS else st["amount"],
            gui=types.SimpleNamespace(hovered=lambda: st["hovered"]),
            kids=lambda w, cls: [ENTRY, OTHER_ENTRY] if w == VENDOR else [],
            )
        r._label = lambda w, dy: {R.UNIT_AT: "1,335", R.RANGE_AT: "1～10000"}.get(dy, "")
        r.hovered = r.amount_seen = None
        self.r = r
        real_sleep = R.time.sleep
        R.time.sleep = lambda s: None
        self.addCleanup(setattr, R.time, "sleep", real_sleep)

    def step(self, hovered, amount=None, now=0.0):
        self.state["hovered"], self.state["amount"] = hovered, amount
        return self.r.watch_pick(now)

    def test_the_entry_clicked(self):
        self.assertIsNone(self.step(ENTRY))
        p = self.step(KEY, AMOUNT, 0.5)                      # (the pointer is on its keypad now)
        self.assertEqual((p.item, p.unit, p.entry, p.most), (ITEM, 1335, ENTRY, 10000))
        self.assertIsNone(self.step(KEY, AMOUNT, 0.6))       # (told once)

    def test_the_name_or_picture_inside_an_entry_counts_as_it(self):
        self.step(OTHER_ENTRY)
        self.step(303)                                      # the item's name, inside ENTRY
        self.assertEqual(self.step(KEY, AMOUNT, 0.5).entry, ENTRY)

    def test_the_layer_the_game_dims_the_list_with_doesnt_count(self):
        self.step(ENTRY)
        self.step(304)                                      # the dimming layer, a gap in the list
        self.step(5000)                                     # the game world
        self.assertEqual(self.step(KEY, AMOUNT, 0.5).entry, ENTRY)

    def test_something_else_clicked_last(self):
        self.step(ENTRY)
        self.step(999)                                      # a button, e.g. Send Present
        self.assertIsInstance(self.step(KEY, AMOUNT, 0.5), str)

    def test_too_long_ago(self):
        self.step(ENTRY, now=0.0)
        self.assertIsInstance(self.step(KEY, AMOUNT, R.PICK_WAIT + 1), str)

    def test_not_a_buy_list_or_not_confirm(self):
        self.state["buy list"] = False
        self.step(ENTRY)
        self.assertIn("Buy list", self.step(KEY, AMOUNT, 0.1))
        self.state["buy list"], self.state["captions"] = True, ("Sell", "Close")
        self.step(None)
        self.step(ENTRY, now=0.2)
        self.assertIn("not a purchase quantity window", self.step(KEY, AMOUNT, 0.3))


class OpeningTheAmountWindow(unittest.TestCase):
    def setup(self, greyed, greyed_for=None):
        """greyed_for: Buy greyed out only for that many looks (the flicker after a purchase)."""
        state = {"open": False, "greyed": greyed, "did": [], "looks": 0}
        r = R.Restocker.__new__(R.Restocker)
        r.amount_window = lambda: AMOUNT if state["open"] else None

        def ready(inp):
            state["looks"] += 1
            if greyed_for is not None and state["looks"] > greyed_for:
                state["greyed"] = False
            return not state["greyed"]
        r._buy_ready = ready
        for name, value in (("SELECT_WAIT", 0.3), ("BUY_WAIT", 0.05), ("POLL", 0.01)):
            real = getattr(R, name)
            setattr(R, name, value)
            self.addCleanup(setattr, R, name, real)
        r.ui = types.SimpleNamespace(rect=lambda o: (100, 200, 243, 153))

        class Inp:
            def press_list_buy(self):
                state["did"].append("Buy")
                if state["greyed"]:
                    return False
                state["open"] = True
                return True

            def click_entry(self, x, y):
                state["did"].append(("item", x, y))
                state["greyed"] = not state["greyed"]        # (a click on a selected item unselects it)
        return r, Inp(), state

    def test_buy_when_the_item_is_still_selected(self):
        r, inp, state = self.setup(greyed=False)
        self.assertEqual(r._open_amount(inp, R.Picked(ITEM, 5, VENDOR, ENTRY)), AMOUNT)
        self.assertEqual(state["did"], ["Buy"])

    def test_buy_pressed_again_when_the_game_ignored_it(self):
        r, inp, state = self.setup(greyed=False)
        presses = []

        def ignored_twice():
            presses.append(1)
            state["open"] = len(presses) >= 3
            return True
        inp.press_list_buy = ignored_twice
        self.assertEqual(r._open_amount(inp, R.Picked(ITEM, 5, VENDOR, ENTRY)), AMOUNT)
        self.assertEqual(len(presses), 3)
        presses.clear()
        state["open"] = False
        inp.press_list_buy = lambda: presses.append(1) or True       # never opens
        with self.assertRaises(S.Stop):
            r._open_amount(inp, R.Picked(ITEM, 5, VENDOR, ENTRY))
        self.assertEqual(len(presses), R.BUY_TRIES)

    def test_after_a_purchase_the_item_is_clicked_then_buy(self):
        r, inp, state = self.setup(greyed=True)
        self.assertEqual(r._open_amount(inp, R.Picked(ITEM, 5, VENDOR, ENTRY)), AMOUNT)
        self.assertEqual(state["did"], [("item", 221, 229), "Buy"])

    def test_never_clicked_while_buy_is_lit(self):
        r, inp, state = self.setup(greyed=False)                     # still selected
        self.assertEqual(r._open_amount(inp, R.Picked(ITEM, 5, VENDOR, ENTRY)), AMOUNT)
        self.assertEqual(state["did"], ["Buy"])                     # (a click would unselect it)

    def test_an_item_that_doesnt_get_selected_stops_it(self):
        r, inp, state = self.setup(greyed=True)
        inp.click_entry = lambda x, y: state["did"].append("item")  # (the game doesn't take it)
        with self.assertRaises(S.Stop):
            r._open_amount(inp, R.Picked(ITEM, 5, VENDOR, ENTRY))
        self.assertEqual(state["did"], ["item"])                    # once: never clicked again and again

    def test_a_greyed_out_buy_refused_by_the_game_is_tried_again(self):
        r, inp, state = self.setup(greyed=False)

        class NotClickable(Exception):
            pass
        tries = []

        def refused_once():
            tries.append(1)
            if len(tries) == 1:
                raise NotClickable("Buy is greyed out")
            state["open"] = True
            return True
        inp.press_list_buy = refused_once
        self.assertEqual(r._open_amount(inp, R.Picked(ITEM, 5, VENDOR, ENTRY)), AMOUNT)
        self.assertEqual(len(tries), 2)


class Game:
    """A simulated bag and wallet; the game stacks up to `stack`, filling stacks there first if
    `tops_up`, and refuses (raises) a buy that doesn't fit."""

    def __init__(self, bag, size, stack, macca, tops_up=True):
        self.bag, self.size, self.stack, self.macca, self.tops_up = dict(bag), size, stack, macca, tops_up
        self.buys = []

    def buy(self, item, n, unit):
        if n * unit > self.macca:
            raise AssertionError("bought without the Macca")
        left = n
        if self.tops_up:
            for s, (it, c) in sorted(self.bag.items()):
                if it == item and c < self.stack and left:
                    add = min(left, self.stack - c)
                    self.bag[s] = (it, c + add)
                    left -= add
        while left:
            free = [s for s in range(self.size) if s not in self.bag]
            if not free:
                raise AssertionError(f"bought {n}: more than the bag takes")
            add = min(left, self.stack)
            self.bag[free[0]] = (item, add)
            left -= add
        self.macca -= n * unit
        self.buys.append(n)


class Rounds(unittest.TestCase):
    def restocker(self, game, size):
        r = R.Restocker.__new__(R.Restocker)
        r.size, r.notify = size, None
        r.bag = lambda: dict(game.bag)
        r.wallet = lambda: game.macca
        r.amount_window = lambda: None
        gap, R.ROUND_GAP = R.ROUND_GAP, 0
        self.addCleanup(setattr, R, "ROUND_GAP", gap)
        r.buy_once = lambda inp, p, n: (lambda before: (game.buy(p.item, n, p.unit), (before, dict(game.bag), n))[1])(
            dict(game.bag))
        real = S.restock_input
        S.restock_input = lambda g, item, notify=None: types.SimpleNamespace(remember=lambda v, e: None)
        self.addCleanup(setattr, S, "restock_input", real)
        r.g = None
        return r

    def run_on(self, game, keep=1, unit=500):
        r = self.restocker(game, game.size)
        return r.run(R.Picked(ITEM, unit, VENDOR, ENTRY), keep)

    def test_fills_the_bag_but_the_slots_kept_never_more(self):
        for stack in (1, 5, 20, 99, 999, 4000, 9999):
            for tops_up in (True, False):
                game = Game({0: (1, 1), 1: (2, 1), 2: (ITEM, min(3, stack))}, 50, stack, 10 ** 12, tops_up)
                bought, why = self.run_on(game, keep=2)
                self.assertTrue(why.startswith("your inventory is full"), (stack, why))
                self.assertEqual(len(game.bag), 48, (stack, tops_up))                # 2 kept free
                most = 4 + -(-sum(game.buys) // S.RESTOCK_MOST)                     # learns in a few rounds
                self.assertLessEqual(len(game.buys), most, (stack, tops_up, game.buys))
                self.assertTrue(all(n <= S.RESTOCK_MOST for n in game.buys))

    def test_stops_when_the_macca_runs_short(self):
        game = Game({}, 50, 99, 10_000)
        bought, why = self.run_on(game, keep=0, unit=500)
        self.assertEqual((bought, game.macca), (20, 0))
        self.assertTrue(why.startswith("not enough Macca"))

    def test_a_full_bag_buys_nothing(self):
        game = Game({s: (1, 1) for s in range(49)}, 50, 99, 10 ** 9)
        self.assertEqual(self.run_on(game, keep=1)[0], 0)

    def test_stop_is_heard_between_rounds(self):
        game = Game({}, 50, 99, 10 ** 9)
        r = self.restocker(game, 50)
        calls = []
        bought, why = r.run(R.Picked(ITEM, 500, VENDOR, ENTRY), 0, stop=lambda: calls.append(1) or len(calls) > 1)
        self.assertEqual((len(game.buys), why), (1, "stopped by you"))

    def test_a_stop_in_a_round_ends_it_with_why(self):
        game = Game({}, 50, 99, 10 ** 9)
        r = self.restocker(game, 50)

        def refused(inp, p, n):
            raise S.Stop("the total shows 1, expected 500: not buying")
        r.buy_once = refused
        self.assertEqual(r.run(R.Picked(ITEM, 500, VENDOR, ENTRY), 0), (0, "the total shows 1, expected 500: not buying"))


class OneBuy(unittest.TestCase):
    """buy_once: every check before Buy, and after it."""

    def setUp(self):
        self.game = Game({}, 50, 99, 1_000_000)
        self.labels = {R.UNIT_AT: "500", R.AMOUNT_AT: "", R.TOTAL_AT: ""}
        self.pressed = []
        r = R.Restocker.__new__(R.Restocker)
        r.size, r.notify, r.g = 50, None, None
        r.bag = lambda: dict(self.game.bag)
        r.wallet = lambda: self.game.macca
        r.amount_window = lambda: AMOUNT
        r._label = lambda w, dy: self.labels[dy]
        r._keypad = lambda w: dict({d: f"k{d}" for d in range(10)}, clear="clear", max="max")
        self.max = 1000                                # what Max puts in
        self.r = r
        test = self

        class Inp:
            def amount_buttons(self, amount):
                return BUY, CANCEL

            def tap_key(self, key, amount, what):
                test.pressed.append(what)
                if what == "Max":
                    test.typed = str(test.max) if test.max else ""
                    test.labels[R.AMOUNT_AT] = test.typed
                    test.labels[R.TOTAL_AT] = f"{int(test.typed or 0) * test.price:,}"
                elif what == "Clear":
                    test.typed = ""
                else:
                    test.typed += what
                    test.labels[R.AMOUNT_AT] = test.typed
                    test.labels[R.TOTAL_AT] = f"{int(test.typed) * test.price:,}"

            def press_confirm(self, amount, what):
                test.pressed.append("Buy")
                test.game.buy(ITEM, int(test.typed), 500)

            def press_close(self, amount):
                test.pressed.append("Cancel")

        self.inp, self.price, self.typed = Inp(), 500, ""
        R.KEY_GAP, self.gap = 0, R.KEY_GAP
        self.addCleanup(setattr, R, "KEY_GAP", self.gap)

    def picked(self, unit=500):
        return R.Picked(ITEM, unit, VENDOR, ENTRY)

    def test_max_when_it_fits(self):
        self.max = 120
        self.assertEqual(self.r.buy_once(self.inp, self.picked(), 500)[2], 120)
        self.assertEqual(self.pressed, ["Max", "Buy"])
        self.assertEqual((R.count_of(self.game.bag, ITEM), self.game.macca), (120, 1_000_000 - 60_000))

    def test_typed_when_max_asks_for_more_than_fits(self):
        self.max = 1000
        self.assertEqual(self.r.buy_once(self.inp, self.picked(), 120)[2], 120)
        self.assertEqual(self.pressed, ["Max", "Clear", "1", "2", "0", "Buy"])
        self.assertEqual(R.count_of(self.game.bag, ITEM), 120)

    def test_typed_when_max_does_nothing(self):
        self.max = 0
        self.assertEqual(self.r.buy_once(self.inp, self.picked(), 30)[2], 30)
        self.assertEqual(self.pressed, ["Max", "Clear", "3", "0", "Buy"])

    def test_a_new_price_cancels(self):
        self.labels[R.UNIT_AT] = "600"
        with self.assertRaises(S.Stop):
            self.r.buy_once(self.inp, self.picked(), 10)
        self.assertEqual(self.pressed, ["Cancel"])

    def test_a_wrong_total_cancels(self):
        self.price = 700                               # the window's total isn't amount x price
        with self.assertRaises(S.Stop):
            self.r.buy_once(self.inp, self.picked(), 10)
        self.assertEqual(self.pressed[-1], "Cancel")
        self.assertNotIn("Buy", self.pressed)

    def test_too_little_macca_cancels(self):
        self.game.macca = 100
        with self.assertRaises(S.Stop):
            self.r.buy_once(self.inp, self.picked(), 10)
        self.assertNotIn("Buy", self.pressed)

    def test_more_macca_taken_than_the_total_stops(self):
        real = self.game.buy

        def dearer(item, n, unit):
            real(item, n, unit)
            self.game.macca -= 1
        self.game.buy = dearer
        with self.assertRaises(S.Stop):
            self.r.buy_once(self.inp, self.picked(), 10)


if __name__ == "__main__":
    unittest.main()

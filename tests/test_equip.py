"""Quick equip: reading the worn gear, the plan, and what its safety wrappers refuse."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import struct
import types
import unittest

from imagine_overlay import equip as E, safety as S
import calm_game
from imagine_overlay import equip as _E, safety as _S

# The fakes here never show some steps done, so the real timeouts would only be waited out:
# shorter ones for these tests (each still many of the fakes' answers long), put back after.
SHORT_WAITS = ((_E, "STEP_WAIT", 0.4), (_S, "HOVER_WAIT", 0.2))


def setUpModule():
    calm_game.setUpModule()
    global _kept
    _kept = [(module, name, getattr(module, name)) for module, name, _ in SHORT_WAITS]
    for module, name, value in SHORT_WAITS:
        setattr(module, name, value)


def tearDownModule():
    for module, name, value in _kept:
        setattr(module, name, value)
    calm_game.tearDownModule()

NAMES = {}


class FakeMemory:
    def __init__(self):
        self.bytes = {}

    def words(self, at, *words):
        for i, w in enumerate(words):
            for j, b in enumerate(struct.pack("<I", w)):
                self.bytes[at + 4 * i + j] = b

    def read(self, at, size):
        return bytes(self.bytes.get(at + i, 0) for i in range(size))


def worn_tree(slots):
    """A fake worn-gear list {gear slot: instance}; (memory, head)."""
    mem, head = FakeMemory(), 0x1000
    keys = sorted(slots)
    nodes = {k: 0x2000 + 0x40 * i for i, k in enumerate(keys)}

    def build(lo, hi, parent):
        if lo > hi:
            return head
        mid = (lo + hi) // 2
        n = nodes[keys[mid]]
        left, right = build(lo, mid - 1, n), build(mid + 1, hi, n)
        mem.words(n, left, parent, right)
        mem.words(n + E.KEY_AT, keys[mid], E.VALUE_TYPE, slots[keys[mid]])
        return n

    root = build(0, len(keys) - 1, head)
    mem.words(head, nodes[keys[0]], root, nodes[keys[-1]])
    return mem, head, nodes


class Worn(unittest.TestCase):
    def test_walked(self):
        mem, head, _ = worn_tree({0: 101, 3: 103, 6: 106, 13: 113})
        self.assertEqual(E.walk_worn(mem, head), {0: 101, 3: 103, 6: 106, 13: 113})

    def test_climbed_to_its_head(self):
        mem, head, nodes = worn_tree({0: 101, 3: 103, 6: 106, 13: 113})
        self.assertEqual(E.climb_to_head(mem, nodes[13]), head)

    def test_an_entry_made_later_holds_another_type(self):
        """Re-equipping makes an entry whose value's type isn't VALUE_TYPE: still worn gear."""
        mem, head, nodes = worn_tree({0: 101, 3: 103, 6: 106})
        mem.words(nodes[3] + E.TYPE_AT, 0x2EE17604)
        self.assertEqual(E.walk_worn(mem, head), {0: 101, 3: 103, 6: 106})

    def test_an_empty_slot(self):
        mem, head, _ = worn_tree({0: 0, 3: 103, 13: 0})                  # nothing on the head, no weapon
        self.assertEqual(E.walk_worn(mem, head), {3: 103})

    def test_not_a_worn_list(self):
        mem, head, nodes = worn_tree({0: 101, 3: 103})
        mem.words(nodes[3] + E.KEY_AT, 99)                  # no gear slot 99
        self.assertIsNone(E.walk_worn(mem, head))


def bag(*pieces):
    return {slot: E.Piece(slot, item, inst) for slot, item, inst in pieces}


class Plan(unittest.TestCase):
    def test_where_each_piece_is(self):
        worn = {3: 900, 0: 500}                                    # body: the Gusoku, head: the hat
        b = bag((46, 33000, 900), (32, 34000, 500), (10, 35000, 700))
        boxes = [[], [(42, 36000, 1)]]
        posted = [(2, 37000, 1)]
        pieces = [[0, 34000, 500],          # worn already
                  [9, 35000, 700],          # in the bag
                  [3, 36000, 800],          # in box 1: swapped with the worn Gusoku
                  [8, 37000, 600],          # in your bazaar
                  [6, 38000, 400]]          # nowhere
        p = E.plan(pieces, worn, b, boxes, posted)
        self.assertEqual([x.status for x in p], [E.WORN, E.BAG, E.BOX, E.POSTED, E.MISSING])
        self.assertEqual(p[1].bag_slot, 10)
        self.assertEqual((p[2].box, p[2].box_slot, p[2].bag_slot), (1, 42, 46))

    def test_nothing_worn_there_double_clicked_out(self):
        p = E.plan([[5, 36000, 800]], {}, bag((10, 35000, 700)), [[(3, 36000, 1)]])
        self.assertEqual((p[0].status, p[0].box_slot, p[0].bag_slot), (E.BOX, 3, None))

    def test_the_same_item_when_the_exact_piece_is_gone(self):
        p = E.plan([[9, 35000, 111]], {}, bag((10, 35000, 222)))
        self.assertEqual((p[0].status, p[0].instance), (E.BAG, 222))

    def test_a_box_piece_without_room(self):
        full = {s: E.Piece(s, 1, 10_000 + s) for s in range(E.BAG_SLOTS)}
        p = E.plan([[6, 38000, 1]], {}, full, [[(0, 38000, 1)]])
        self.assertEqual((p[0].status, p[0].note), (E.MISSING, "no free slot in your bag"))

    def test_saved_from_what_is_worn(self):
        worn_bag = {46: E.Piece(46, 33000, 900, tarot=697, soul=106), 32: E.Piece(32, 34000, 500, soul=12)}
        s = E.set_from_worn("Boss", {3: 900, 0: 500}, worn_bag)
        self.assertEqual(s, {"name": "Boss", "icon": "sword",
                             "pieces": [[0, 34000, 500, 0, 12], [3, 33000, 900, 697, 106]]})
        self.assertEqual(E.clean_sets([s, {"bad": 1}, {"name": "x", "pieces": [[99, 1, 1]]}]),
                         [s, {"name": "x", "icon": "sword", "pieces": []}])
        old = {"name": "Old", "pieces": [[3, 33000, 900]]}              # (saved before tarots were read)
        self.assertEqual(E.clean_sets([old]), [{"name": "Old", "icon": "sword", "pieces": [[3, 33000, 900, 0, 0]]}])

    def test_the_same_tarot_and_soul_stone_first(self):
        """The exact piece is gone: of two copies, the one with its tarot and soul stone."""
        b = {10: E.Piece(10, 33000, 1, tarot=1, soul=2), 11: E.Piece(11, 33000, 2, tarot=697, soul=106)}
        p = E.plan([[3, 33000, 999, 697, 106]], {}, b)
        self.assertEqual((p[0].bag_slot, p[0].note), (11, ""))
        p = E.plan([[3, 33000, 999, 5, 5]], {}, b)                       # none like it: any, said
        self.assertEqual((p[0].status, p[0].note), (E.BAG, "a different tarot or soul stone"))
        boxes = [[(4, 33000, 1, 5, 5)]]                                  # ... unless the box has it
        p = E.plan([[3, 33000, 999, 5, 5]], {}, b, boxes)
        self.assertEqual((p[0].status, p[0].box_slot, p[0].note), (E.BOX, 4, ""))


class Run(unittest.TestCase):
    def test_the_order(self):
        """Depository opened by the player, pieces out of their boxes, the depository closed,
        the conversation over, the inventory opened, then the pieces put on."""
        steps, bag_, worn_ = [], {40: E.Piece(40, 9, 500)}, {3: 500}
        state = {"open": False, "talking": True, "polls": 0}

        class G:
            def allow_items(self, items): pass
            def in_conversation(self):
                return state["talking"]
            def _double_click_item(self, slot):
                steps.append(("on", slot))
                worn_[{40: 3, 0: 5}[slot]] = bag_[slot].instance

        class Inp:
            def allow_items(self, items): pass
            def list_names(self): return ["A", "B"]
            def depository_open(self):
                state["polls"] += 1
                if state["polls"] == 3 and not steps:
                    state["open"] = True                 # the player opens it
                return state["open"]
            def swap_in(self, box, name, box_slot, bag_slot, item):
                steps.append(("swap", bag_slot))
                bag_[bag_slot] = E.Piece(bag_slot, item, 1000)
            def take_out(self, box, name, box_slot, item):
                steps.append(("take", box_slot))
                bag_[0] = E.Piece(0, item, 1001)
            def prepare(self, names, indices=None):
                steps.append(("prepare", tuple(names)))
                return True
            def close_depository(self):
                steps.append(("close",))
                state["open"], state["talking"] = False, False
                return True

        planned = [E.Planned(3, 36000, 1, E.BOX, bag_slot=40, box=1, box_slot=4),
                   E.Planned(5, 36001, 2, E.BOX, bag_slot=None, box=0, box_slot=5)]
        report = E.run(G(), Inp(), planned, lambda: worn_, lambda: dict(bag_), ["A", "B"],
                       open_inventory=lambda: steps.append(("inventory",)))
        self.assertEqual(steps, [("prepare", ("B", "A")), ("swap", 40), ("take", 5), ("close",), ("inventory",),
                                 ("on", 40), ("on", 0)])
        self.assertEqual([why for _, why in report], [None, None])


class PlayersMouse(unittest.TestCase):
    """Quick equip pauses while the player uses the mouse, and goes on once it is still."""

    def fake(self, cursor_seq, buttons_seq=()):
        state = {"i": 0, "j": 0}

        def cursor():
            at = cursor_seq[min(state["i"], len(cursor_seq) - 1)]
            state["i"] += 1
            return at

        def buttons():
            down = buttons_seq[state["j"]] if state["j"] < len(buttons_seq) else []
            state["j"] += 1
            return down
        for name, f in (("_cursor", cursor), ("_buttons_down", buttons)):
            self.addCleanup(setattr, S, name, getattr(S, name))
            setattr(S, name, f)
        self.addCleanup(S._PUT.update, dict(S._PUT))

    def test_not_using_it_no_pause(self):
        self.fake([(100, 100)])
        S._PUT.update(at=(100, 100), held=False)
        self.assertFalse(S.user_active())
        self.assertFalse(S.hands_off(still=0.1, most=2))

    def test_moved_pauses_until_still_then_goes_on_from_there(self):
        said = []
        self.fake([(140, 100)] * 2 + [(150, 120)] * 3 + [(160, 130)] * 200)
        S._PUT.update(at=(100, 100), held=False)
        self.assertTrue(S.user_active())
        self.assertTrue(S.hands_off(said.append, still=0.2, most=5))
        self.assertEqual(S._PUT["at"], (160, 130))             # (from where the player left it)
        self.assertIn("Paused", said[0])
        self.assertEqual(said[-1], "Going on…")

    def test_a_button_the_player_holds_pauses_too(self):
        self.fake([(100, 100)], [[0x01], [0x01], [0x01]])
        S._PUT.update(at=(100, 100), held=False)
        self.assertTrue(S.user_active())
        self.fake([(100, 100)], [[0x01]])
        S._PUT.update(at=(100, 100), held=True)                 # (quick equip's own press)
        self.assertFalse(S.user_active())

    def test_cancelling_ends_the_pause(self):
        self.fake([(100, 100), (300, 300)] * 500)
        S._PUT.update(at=(0, 0), held=False)
        stopped = {"n": 0}

        def stop():
            stopped["n"] += 1
            return stopped["n"] > 3
        with self.assertRaises(S.Cancelled):                    # (cancelled: nothing more is clicked)
            S.hands_off(stop=stop, still=5, most=30)
        self.assertGreater(stopped["n"], 3)

    def test_too_long_stops(self):
        self.fake([(100, 100), (300, 300)] * 500)
        S._PUT.update(at=(0, 0), held=False)
        with self.assertRaises(S.Stop):
            S.hands_off(still=5, most=0.2)


class ReadsAndRefusals(unittest.TestCase):
    def test_one_stop_class(self):
        # (safety's refusals must reach run's per-piece handling, not end the whole run)
        self.assertIs(E.Stop, S.Stop)
        self.assertTrue(issubclass(S.Forbidden, E.Stop))

    def test_a_read_met_mid_change_is_tried_again(self):
        tries = []

        def flaky():
            tries.append(1)
            if len(tries) < 3:
                raise RuntimeError("no two reads in a row agreed in 5")
            return {1: "ok"}
        self.assertEqual(E._fresh(flaky, seconds=2), {1: "ok"})
        with self.assertRaises(E.Stop):
            E._fresh(lambda: 1 / 0, seconds=0.2)

    def run_with(self, swap_error=None, flaky_bag=0, double_click_error=0):
        worn_, bag_ = {3: 500, 4: 600}, {40: E.Piece(40, 9, 500), 41: E.Piece(41, 8, 600)}
        state = {"bag_fails": flaky_bag, "dc_fails": double_click_error, "swaps": [], "clicks": 0}

        class G:
            def allow_items(self, items): pass
            def in_conversation(self): return False
            def _double_click_item(self, slot):
                state["clicks"] += 1
                if state["dc_fails"]:
                    state["dc_fails"] -= 1
                    raise RuntimeError("no two reads in a row agreed in 5")
                worn_[{40: 3, 41: 4}[slot]] = bag_[slot].instance

        class Inp:
            def allow_items(self, items): pass
            def list_names(self): return ["A", "B"]
            def depository_open(self): return bool(state.get("open", True))
            def prepare(self, names, indices=None): return True
            def swap_in(self, box, name, box_slot, bag_slot, item):
                state["swaps"].append(bag_slot)
                error = swap_error() if callable(swap_error) else swap_error
                if error:
                    raise error
                bag_[bag_slot] = E.Piece(bag_slot, item, 1000 + bag_slot)
            def close_depository(self):
                state["open"] = False
                return True

        def bag_read():
            if state["bag_fails"]:
                state["bag_fails"] -= 1
                raise RuntimeError("no two reads in a row agreed in 5")
            return dict(bag_)
        planned = [E.Planned(3, 36000, 1, E.BOX, bag_slot=40, box=0, box_slot=4),
                   E.Planned(4, 36001, 2, E.BOX, bag_slot=41, box=1, box_slot=5)]
        report = E.run(G(), Inp(), planned, lambda: worn_, bag_read, ["A", "B"])
        return [why for _, why in report], state, worn_

    def test_a_drag_called_off_by_the_player_is_tried_again(self):
        moved = {"n": 1}
        whys, state, worn_ = self.run_with(swap_error=lambda: (
            moved.__setitem__("n", moved["n"] - 1) or S.UserMoved("you moved the mouse")) if moved["n"] > 0 else None)
        self.assertEqual(whys, [None, None])
        self.assertEqual(state["swaps"], [40, 40, 41])          # the first piece twice

    def test_unsettled_reads_dont_end_the_run(self):
        whys, state, worn_ = self.run_with(flaky_bag=2, double_click_error=1)
        self.assertEqual(whys, [None, None])
        self.assertEqual(worn_, {3: 1040, 4: 1041})

    def test_a_refused_swap_is_that_pieces_and_a_forbidden_one_halts_the_box_steps(self):
        whys, state, _ = self.run_with(swap_error=S.Stop("the pointer didn't get onto the bag slot"))
        self.assertEqual(len(state["swaps"]), 2)                # (a plain Stop: the next piece is tried)
        self.assertTrue(all(whys))
        whys, state, _ = self.run_with(swap_error=S.Forbidden("the pointer is over the inventory window"))
        self.assertEqual(state["swaps"], [40])                  # (Forbidden: nothing more taken out)
        self.assertIn("not taken out", whys[1])


class Kept(unittest.TestCase):
    def test_sets_and_box_names_survive_a_restart(self):
        from imagine_overlay import app
        saved = {"gear_sets": [{"name": "Farming", "pieces": [[5, 6919, 800, 0, 0]]}, "junk"],
                 "depository_boxes": ["Item Depository", "Farming", 3]}
        got = app._checked(saved, app.CHARACTER_DEFAULTS)
        self.assertEqual(got["gear_sets"], [{"name": "Farming", "icon": "sword", "pieces": [[5, 6919, 800, 0, 0]]}])
        self.assertEqual(got["depository_boxes"], ["Item Depository", "Farming"])

    def test_a_sets_icon_is_kept_and_an_unknown_one_becomes_the_sword(self):
        sets = E.clean_sets([{"name": "XP", "icon": "xp", "pieces": []}, {"name": "Odd", "icon": "nope", "pieces": []}])
        self.assertEqual([s["icon"] for s in sets], ["xp", "sword"])
        for key, (symbol, family, what) in E.ICONS.items():
            self.assertTrue(symbol and family and what, key)
        self.assertTrue({"sword", "demon", "xp", "digitalize"} <= set(E.ICONS))

    def test_the_bar_hotkeys_have_no_key_at_first(self):
        from imagine_overlay import hotkeys as H
        self.assertEqual([a for a in H.NAMES if a.startswith("gearset")], [f"gearset{i}" for i in range(1, 9)])
        self.assertFalse(any(a.startswith("gearset") for a in H.defaults()))


class SetsBar(unittest.TestCase):
    """The gear sets bar over the game, and its ⚙ panel."""

    def setUp(self):
        import tkinter as tk
        from imagine_overlay import app as A
        from imagine_overlay.overlays import floating as FL
        self.root = tk.Tk()
        self.root.withdraw()
        real = FL.client_origin_and_size
        FL.client_origin_and_size = lambda hwnd: (-4000, -4000, 1000, 800)     # off screen
        self.addCleanup(setattr, FL, "client_origin_and_size", real)
        self.addCleanup(self.root.destroy)
        self.s = dict(A.CHARACTER_DEFAULTS)
        self.sets = [{"name": "Farming", "icon": "xp", "pieces": [[5, 6919, 800, 0, 0]]},
                     {"name": "Boss", "icon": "sword", "pieces": []}]
        self.equipped, self.saved = [], []
        page = types.SimpleNamespace(sets_of=lambda name: self.sets, running=None, running_set=None,
                                     equip=lambda client, s, notify=None: self.equipped.append(s["name"]),
                                     save_worn=lambda client, name=None, icon="sword", index=None:
                                     self.saved.append(index) or "Saved Set 3: 1 pieces.",
                                     delete_set=lambda name, i: self.sets.pop(i) and "Deleted.",
                                     show_sets=lambda: None)
        self.app = types.SimpleNamespace(root=self.root, gear=page, save_settings=lambda: None)
        self.panel_open = {"on": False}
        self.overlay = types.SimpleNamespace(
            app=self.app, client=types.SimpleNamespace(hwnd=0, name="Hero"), unlocked=False,
            settings=lambda: self.s, watch_focus=lambda w: None,
            panel_is=lambda kind: self.panel_open["on"], close_panel=lambda kind: None,
            toggle_panel=lambda kind, by: None, take_focus=lambda w: None, give_back_focus=lambda: None)

    def bar(self):
        from imagine_overlay.overlays.gear_sets import GearSetsBar
        b = GearSetsBar(self.overlay)
        self.overlay.gear_sets = b
        return b

    def test_one_icon_per_set_and_a_click_puts_it_on(self):
        b = self.bar()
        b.show()
        self.root.update()
        self.assertTrue(b.visible)
        self.assertEqual(set(b.zones), {"gear", "set:0", "set:1"})
        texts = [b.canvas.itemcget(i, "text") for i in b.canvas.find_all() if b.canvas.type(i) == "text"]
        self.assertIn("XP", texts)
        self.assertIn("⚔", texts)
        self.assertIn("Farming", texts)
        b.pressed("set:1")
        self.assertEqual(self.equipped, ["Boss"])

    def test_with_its_panel_open_a_click_picks_the_set_instead(self):
        b = self.bar()
        self.panel_open["on"] = True
        self.overlay.panel = types.SimpleNamespace(build=lambda: None)
        b.pressed("set:1")
        self.assertEqual((b.picked, self.equipped), (1, []))

    def test_no_sets_no_bar(self):
        self.sets.clear()
        b = self.bar()
        b.show()
        self.assertFalse(b.visible)

    def test_a_name_being_typed_survives_picking_an_icon(self):
        from tkinter import ttk
        from imagine_overlay.buffs import overlay as OV
        b = self.bar()
        b.picked = 0
        panel = OV.QuickPanel(self.overlay, "gear_sets", None)
        self.addCleanup(panel.top.destroy)
        field = next(w for w in panel.body.winfo_children() if isinstance(w, ttk.Entry))
        field.delete(0, "end")
        field.insert(0, "Farming XP")                       # typed, not yet Enter
        panel._set_icon(self.sets[0], "digitalize")
        self.assertEqual((self.sets[0]["name"], self.sets[0]["icon"]), ("Farming XP", "digitalize"))

    def test_its_panel_creates_overwrites_and_deletes_in_two_clicks(self):
        from tkinter import ttk
        from imagine_overlay.buffs import overlay as OV
        b = self.bar()
        b.picked = 0
        panel = OV.QuickPanel(self.overlay, "gear_sets", None)
        self.addCleanup(panel.top.destroy)
        buttons = {w.cget("text"): w for w in panel.body.winfo_children() + [
            k for f in panel.body.winfo_children() for k in f.winfo_children()] if isinstance(w, ttk.Button)}
        self.assertTrue({"Create quick set", "Overwrite Farming", "Delete set"} <= set(buttons))
        buttons["Create quick set"].invoke()
        buttons = {w.cget("text"): w for w in panel.body.winfo_children() + [
            k for f in panel.body.winfo_children() for k in f.winfo_children()] if isinstance(w, ttk.Button)}
        buttons["Overwrite Farming"].invoke()
        self.assertEqual(self.saved, [None, 0])
        buttons = {w.cget("text"): w for w in panel.body.winfo_children() + [
            k for f in panel.body.winfo_children() for k in f.winfo_children()] if isinstance(w, ttk.Button)}
        buttons["Delete set"].invoke()
        self.assertEqual(len(self.sets), 2)                 # the first click only asks
        panel.delete_button.invoke()
        self.assertEqual([s["name"] for s in self.sets], ["Boss"])


class Ammo(unittest.TestCase):
    def test_what_goes_in_the_ammo_slot_has_no_durability(self):
        from imagine_overlay import gear as GR
        self.assertTrue(GR.is_ammo(2750))          # an attack book
        self.assertTrue(GR.is_ammo(2707))          # bullets
        self.assertFalse(GR.is_ammo(2805))         # a sword

    def test_days_left(self):
        from imagine_overlay import gear as GR
        a = GR.Ammo(49, 2729, "Cursed Bullet (Buster)", 1_000_000)
        self.assertEqual(a.left_text(now=1_000_000 - 3.4 * 86400), "3 days left")
        self.assertEqual(a.left_text(now=1_000_000 - 86400), "1 day left")
        self.assertEqual(a.left_text(now=1_000_000 - 5 * 3600), "5 h left")
        self.assertEqual(a.left_text(now=1_000_001), "expired")


class Names(unittest.TestCase):
    def test_the_full_name(self):
        from imagine_overlay import enchants
        table = {"697": ["Dying Saint's", "of the Dying Saint"], "106": ["Deathstalker's", "of Deathstalkers"],
                 "145": ["Refuge's", "Refuge", 1]}
        self.assertEqual(enchants.full_name("White Shoes + 1", 697, 106, table),
                         "Dying Saint's White Shoes + 1 of Deathstalkers")
        self.assertEqual(enchants.full_name("DBOR-BLACK+", 0, 145, table), "Refuge DBOR-BLACK+")   # its word first
        self.assertEqual(enchants.full_name("Halo Disk", 0, 0, table), "Halo Disk")
        self.assertEqual(enchants.full_name("Halo Disk", 999, 0, table), "Halo Disk")             # not known yet


class Bag(unittest.TestCase):
    def test_a_slot_not_fully_read_is_still_taken(self):
        mem = types.SimpleNamespace(read=lambda a, n: bytes(n))
        reads = types.SimpleNamespace(inventory=lambda: {3: (101, 5), 7: (202, 1)})     # (no records read)
        bag = E.read_bag(reads, mem)
        self.assertEqual(sorted(bag), [3, 7])
        p = E.plan([[6, 38000, 1]], {}, bag, [[(0, 38000, 1)]])
        self.assertNotIn(p[0].bag_slot, (3, 7))                     # never onto an occupied slot


class Wrappers(unittest.TestCase):
    """What quick equip's Game and mouse refuse."""

    def game(self, held):
        inner = types.SimpleNamespace(reads=types.SimpleNamespace(inventory=lambda: held),
                                      _double_click_item=lambda slot: ("equipped", slot))
        return S.EquipGame(inner)

    def test_only_pieces_of_the_set_are_double_clicked(self):
        g = self.game({10: (35000, 1), 11: (339, 5)})
        g.allow_items({35000})
        self.assertEqual(g._double_click_item(10), ("equipped", 10))
        with self.assertRaises(S.Forbidden):
            g._double_click_item(11)                      # a repair kit: not a piece of the set
        with self.assertRaises(S.Forbidden):
            g._double_click_item(12)                      # nothing there

    def test_no_other_game_action(self):
        g = self.game({})
        for name in ("force_discard", "_click_slot", "choose", "close_window"):
            with self.assertRaises(S.Forbidden):
                getattr(g, name)

    def mouse(self, box_item=36000, inside_inventory=False, hover_ok=(True, True)):
        """An EquipInput over a fake game: box window 'Farming' (cells 0..49), the inventory."""
        presses = []
        cells = [1000 + i for i in range(S.BOX_CELLS)]
        inv_cells = {s: 2000 + s for s in range(50)}
        inventory, box_window, holder = 3000, 4000, 4500
        kids = {box_window: [holder], holder: cells, inventory: list(inv_cells.values())}
        if inside_inventory:
            kids[inventory] = kids[inventory] + [cells[42]]
        reads = types.SimpleNamespace(children=lambda c: kids.get(c, []), inventory_cells=lambda: inv_cells,
                                      inventory_control=lambda: inventory, shown=lambda c: True)
        g = types.SimpleNamespace(reads=reads, m=None)
        hovers = list(hover_ok)
        state = {"over": None}

        class Gui:
            def geometry(self, c):
                i = cells.index(c) if c in cells else 0
                return (i % 10 * 37, i // 10 * 37, 37, 37), None

            def hovered(self):
                return state["over"]

            def window_at_cursor(self):
                return box_window if state["over"] in cells else inventory

            def cursor(self):
                return (-100, -100)

        class Inp:
            def hover_control(self, control, what=""):
                ok = hovers.pop(0) if hovers else True
                state["over"] = control if ok else None

        m = S.EquipInput(g, Inp(), lambda box, slot: box_item, gui=Gui())
        m.box_window = lambda name: box_window
        m._cells = lambda w: cells
        m._slot_of = lambda c: c % 1000                       # (cells 1000+i, 8000+i: slot i)
        m._in_inventory = lambda: state["over"] not in cells
        def glide(control):                                   # (never the real pointer in a test)
            m._inp.hover_control(control, what="")
            return m._hovering(control)
        m._glide = glide
        m._pointer_on = lambda control, margin=4: state["over"] == control
        m._over_window = lambda w: (w == box_window) == (state["over"] in cells)   # (the let-go's window)
        real = S._left_button
        S._left_button = lambda down: presses.append(down)
        self.addCleanup(setattr, S, "_left_button", real)
        # (never the real pointer: no pinning, the player never using the mouse unless a test says)
        self.player = {"active": False}
        for name, fake in (("_pin", lambda x, y: None), ("_unpin", lambda: None),
                           ("_cursor", lambda: (100, 100)),
                           ("user_active", lambda: self.player["active"]),
                           ("hands_off", lambda notify=None, stop=None: False)):
            self.addCleanup(setattr, S, name, getattr(S, name))
            setattr(S, name, fake)
        S_is = S._is
        S._is = lambda gui, obj, cls: True
        self.addCleanup(setattr, S, "_is", S_is)
        return m, presses

    def test_a_swap_presses_on_the_box_and_lets_go_on_the_bag(self):
        m, presses = self.mouse()
        m.allow_items({36000})
        m.swap_in(1, "Farming", 42, 46, 36000)
        self.assertEqual(presses, [True, False])

    def test_never_a_piece_not_of_the_set(self):
        m, presses = self.mouse()
        m.allow_items({99})
        with self.assertRaises(S.Forbidden):
            m.swap_in(1, "Farming", 42, 46, 36000)
        self.assertEqual(presses, [])

    def test_the_box_slot_must_hold_it(self):
        m, presses = self.mouse(box_item=12345)
        m.allow_items({36000})
        with self.assertRaises(S.Stop):
            m.swap_in(1, "Farming", 42, 46, 36000)
        self.assertEqual(presses, [])

    def test_never_a_press_inside_the_inventory(self):
        m, presses = self.mouse(inside_inventory=True)       # the "box cell" is in the inventory window
        m.allow_items({36000})
        with self.assertRaises(S.Forbidden):
            m.swap_in(1, "Farming", 42, 46, 36000)
        self.assertEqual(presses, [])

    def test_no_press_when_the_pointer_isnt_on_the_box_cell(self):
        m, presses = self.mouse(hover_ok=(False,))
        m.allow_items({36000})
        with self.assertRaises(S.Stop):
            m.swap_in(1, "Farming", 42, 46, 36000)
        self.assertEqual(presses, [])

    def test_let_go_back_on_the_box_when_the_bag_slot_isnt_reached(self):
        m, presses = self.mouse(hover_ok=(True, False, True))
        m.allow_items({36000})
        with self.assertRaises(S.Stop):
            m.swap_in(1, "Farming", 42, 46, 36000)
        self.assertEqual(presses, [True, False])              # pressed, and let go (back on the box)

    def test_a_failed_read_during_the_drag_goes_back_to_the_box_before_letting_go(self):
        # (a read of the game failing mid-drag: never let go wherever the pointer is on the way)
        m, presses = self.mouse()
        m.allow_items({36000})
        backs = []
        real = S._back_to
        S._back_to = lambda home: backs.append(len(presses))
        self.addCleanup(setattr, S, "_back_to", real)

        works = m._glide

        def broken(control):
            if presses:                                      # (only once the button is down)
                raise RuntimeError("no two reads in a row agreed in 5")
            return works(control)
        m._glide = broken
        with self.assertRaises(RuntimeError):
            m.swap_in(1, "Farming", 42, 46, 36000)
        self.assertEqual(backs, [1])                          # back on the box while still pressed
        self.assertEqual(presses, [True, False])              # then let go

    def test_taking_out_double_clicks_the_box_cell(self):
        m, presses = self.mouse()
        m.allow_items({36000})
        m.take_out(1, "Farming", 42, 36000)
        self.assertEqual(presses, [True, False, True, False])

    def test_taking_out_never_a_piece_not_of_the_set_nor_in_the_inventory(self):
        m, presses = self.mouse()
        m.allow_items({99})
        with self.assertRaises(S.Forbidden):
            m.take_out(1, "Farming", 42, 36000)
        m, presses = self.mouse(inside_inventory=True)
        m.allow_items({36000})
        with self.assertRaises(S.Forbidden):
            m.take_out(1, "Farming", 42, 36000)
        m, presses = self.mouse(hover_ok=(False,))
        m.allow_items({36000})
        with self.assertRaises(S.Stop):
            m.take_out(1, "Farming", 42, 36000)
        self.assertEqual(presses, [])

    def test_the_depository_lists_close_button_is_its_rightmost_small_one(self):
        m, _ = self.mouse()
        window, small_left, small_right, cell = 5000, 5001, 5002, 5003
        boxes = {window: (1462, 284, 312, 493), small_left: (1744, 286, 12, 12),
                 small_right: (1759, 286, 12, 12), cell: (1465, 287, 37, 37)}
        m._gui.geometry = lambda c: (boxes[c], None)
        m._g.reads.children = lambda c: [small_left, small_right, cell] if c == window else []
        m._shown_windows = lambda cls: [window]
        self.assertEqual(m._close_button(), small_right)

    def test_the_depositorys_own_inventory_window_is_the_bag(self):
        m, _ = self.mouse()
        own, box = 7000, 4000
        bag_cells = [8000 + i for i in range(S.BOX_CELLS)]
        m._g.reads.inventory_control = lambda: 0              # (the usual one: gone meanwhile)
        m._g.reads.children = lambda c: bag_cells if c == own else []
        m._shown_windows = lambda cls: [own, box]
        m._titles = lambda w: ["Inventory"] if w == own else ["Farming"]
        m._cells = lambda w: bag_cells if w == own else []
        self.assertEqual(m._bag(), (own, dict(enumerate(bag_cells))))
        self.assertTrue(m._in_any_inventory(8005))             # never a press there
        self.assertTrue(m.depository_open())                   # the box, not the inventory

    def test_the_player_moving_the_mouse_mid_drag_sends_the_piece_back_to_its_box(self):
        m, presses = self.mouse()
        m.allow_items({36000})
        backs = []
        real = S._back_to
        S._back_to = lambda home: backs.append((home.x, home.y, list(presses)))
        self.addCleanup(setattr, S, "_back_to", real)
        works = m._glide

        def glide(control):
            if presses:                                      # (the button down: the player moves)
                self.player["active"] = True
                raise S.UserMoved("you moved the mouse during the drag")
            return works(control)
        m._glide = glide
        with self.assertRaises(S.UserMoved):
            m.swap_in(1, "Farming", 42, 46, 36000)
        self.assertEqual(backs, [(100, 100, [True])])         # back on the box cell, still pressed
        self.assertEqual(presses, [True, False])              # then let go there

    def test_a_let_go_on_the_bag_is_checked_again_once_pinned(self):
        # (the player moved it off the bag cell just before the let-go: back to the box instead)
        m, presses = self.mouse()
        m.allow_items({36000})
        backs = []
        real = S._back_to
        S._back_to = lambda home: backs.append(1)
        self.addCleanup(setattr, S, "_back_to", real)
        checks = {"n": 0}
        real_on = m._pointer_on

        def pointer_on(control, margin=4):
            checks["n"] += 1
            return real_on(control, margin) and control != 2046   # (off the bag cell once pinned)
        m._pointer_on = pointer_on
        with self.assertRaises(S.Stop):
            m.swap_in(1, "Farming", 42, 46, 36000)
        self.assertEqual(presses, [True, False])

    def test_a_cell_that_shows_another_slot_is_never_pressed(self):
        # (the cells are picked by place; each must also say it shows that slot: a wrong one would
        # take out another item)
        m, presses = self.mouse()
        m.allow_items({36000})
        m._slot_of = lambda c: {1042: 43, 1043: 42}.get(c, c % 1000)     # two cells swapped
        with self.assertRaises(S.Stop):
            m.swap_in(1, "Farming", 42, 46, 36000)
        with self.assertRaises(S.Stop):
            m.take_out(1, "Farming", 42, 36000)
        self.assertEqual(presses, [])

    def test_the_depository_inventory_cells_must_say_their_slots(self):
        m, _ = self.mouse()
        own = 7000
        bag_cells = [8000 + i for i in range(S.BOX_CELLS)]
        m._g.reads.inventory_control = lambda: 0
        m._shown_windows = lambda cls: [own]
        m._titles = lambda w: ["Inventory"]
        m._cells = lambda w: bag_cells
        m._slot_of = lambda c: 7 if c == 8006 else c % 1000
        self.assertEqual(m._bag(), (None, {}))                 # (no bag: nothing let go onto it)

    def test_the_depository_windows_are_looked_for_once_then_kept(self):
        m, _ = self.mouse()
        looks = []
        real_controls, real_describe = S.controls, S.describe

        def controls(g):
            looks.append(1)
            return iter([(1, 501), (2, 502)])
        S.controls = controls
        S.describe = lambda gui, c: {501: f"(class {S.BOX_LIST_CLASS:#x})",
                                     502: f"(class {S.BOX_WINDOW_CLASS:#x})"}.get(c, "")
        self.addCleanup(setattr, S, "controls", real_controls)
        self.addCleanup(setattr, S, "describe", real_describe)
        self.assertEqual(m._shown_windows(S.BOX_LIST_CLASS), [501])
        self.assertEqual(m._shown_windows(S.BOX_WINDOW_CLASS), [502])
        self.assertEqual(len(looks), 1)                        # one look for both
        m._shown_windows(S.BOX_LIST_CLASS, fresh=True)
        self.assertEqual(len(looks), 2)

    def test_the_quick_move_finds_the_game_window_itself(self):
        from imagine_overlay import winutil
        m, _ = self.mouse()
        m._g.m = types.SimpleNamespace(pid=1)
        real = winutil.game_window
        winutil.game_window = lambda pid: 0                      # (no game window: no move, no error)
        self.addCleanup(setattr, winutil, "game_window", real)
        m._gui.geometry = lambda c: ((625, 396, 37, 37), None)
        self.assertFalse(S.EquipInput._glide(m, 1))

    def test_a_stretched_game_window_is_scaled_to_the_screen(self):
        # (a 1280x960 game in a 1270x883 client area at screen (371, 133): the moves must land
        # where the game draws, not 1:1, which was up to 70 pixels too high at the bottom)
        m, _ = self.mouse()
        m._client = lambda: (371, 133, 1270, 883)
        m._gui.size = lambda: (1280, 960)
        x, y = S.EquipInput._to_screen(m, 640, 543)
        self.assertAlmostEqual(x, 371 + 635, places=3)
        self.assertAlmostEqual(y, 133 + 543 * 883 / 960, places=3)
        self.assertEqual(S.EquipInput._client_size(m), (371, 133, 1280, 960))   # (placing: game pixels)
        m._gui.size = lambda: (0, 0)                             # (unknown: the window's own size)
        self.assertEqual(S.EquipInput._to_screen(m, 100, 100), (471, 233))

    def test_let_go_only_with_the_games_pointer_inside_the_bag_cell(self):
        m, _ = self.mouse()
        where = {"at": (640, 410)}
        m._gui.geometry = lambda c: ((625, 396, 37, 37), None)     # (a bag cell)
        m._gui.cursor = lambda: where["at"]
        self.assertTrue(S.EquipInput._pointer_on(m, 1))
        for outside in ((626, 410), (661, 410), (640, 397), (700, 410)):   # on its edge, or off it
            where["at"] = outside
            self.assertFalse(S.EquipInput._pointer_on(m, 1))

    def test_only_the_button_captioned_open(self):
        m, _ = self.mouse()
        window, extend, open_, close_all = 6000, 6001, 6002, 6003
        captions = {extend: "Extend", open_: "Open", close_all: "Close All"}
        m._g.reads.children = lambda c: [extend, close_all, open_] if c == window else []
        m._caption = lambda b: captions.get(b, "")
        self.assertEqual(m._open_button(window), open_)
        captions[open_] = "Opened"
        self.assertIsNone(m._open_button(window))

    def test_not_an_inventory_window_by_name(self):
        m, _ = self.mouse()
        m.box_window = S.EquipInput.box_window.__get__(m)
        with self.assertRaises(S.Forbidden):
            m.box_window("Inventory")


if __name__ == "__main__":
    unittest.main()


class SameSets(unittest.TestCase):
    def test_the_sets_are_the_same_dicts_every_time(self):
        from imagine_overlay import equip_page as EP
        s = {"gear_sets": [{"name": "Boss", "icon": "sword", "pieces": []}]}
        page = EP.GearPage.__new__(EP.GearPage)
        page.app = types.SimpleNamespace(char_settings=lambda n: s)
        first = page.sets_of("Hero")[0]
        first["icon"] = "xp"                         # (the gear sets bar's ⚙ picks an icon)
        self.assertIs(page.sets_of("Hero")[0], first)
        self.assertEqual(s["gear_sets"][0]["icon"], "xp")
        s["gear_sets"] = [{"name": "New", "pieces": []}]   # (settings loaded again: checked again)
        self.assertEqual(page.sets_of("Hero")[0]["icon"], "sword")


class OneBoxAtATime(unittest.TestCase):
    def test_when_the_boxes_dont_all_fit(self):
        steps, bag_ = [], {}
        state = {"open": True}

        class G:
            def allow_items(self, items): pass
            def in_conversation(self): return False
            def _double_click_item(self, slot): steps.append(("on", slot))

        class Inp:
            def allow_items(self, items): pass
            def list_names(self): return ["A", "B"]
            def depository_open(self): return state["open"]
            def prepare(self, names, indices=None): steps.append(("prepare",)); return False     # no room
            def focus_box(self, name, index=None): steps.append(("focus", name))
            def close_box(self, name): steps.append(("close box", name))
            def close_depository(self):
                state["open"] = False
                return True
            def take_out(self, box, name, box_slot, item):
                steps.append(("take", name))
                bag_[len(bag_)] = E.Piece(len(bag_), item, 1000 + len(bag_))
        planned = [E.Planned(3, 36000, 1, E.BOX, bag_slot=None, box=0, box_slot=4),
                   E.Planned(4, 36001, 2, E.BOX, bag_slot=None, box=1, box_slot=5),
                   E.Planned(5, 36002, 3, E.BOX, bag_slot=None, box=0, box_slot=6)]
        E.run(G(), Inp(), planned, lambda: {}, lambda: dict(bag_), ["A", "B"], stop=lambda: False)
        self.assertEqual(steps[:7], [("prepare",), ("focus", "A"), ("take", "A"), ("take", "A"), ("close box", "A"),
                                     ("focus", "B"), ("take", "B")])


class Cancelling(unittest.TestCase):
    def test_a_cancel_stops_before_the_next_step(self):
        steps, bag_, worn_ = [], {}, {}
        cancelled = {"now": False}

        class G:
            def allow_items(self, items): pass
            def in_conversation(self): return False
            def _double_click_item(self, slot):
                steps.append(("on", slot))
                cancelled["now"] = True                    # (the player clicks the set again)

        class Inp:
            def allow_items(self, items): pass
            def depository_open(self): return False
        planned = [E.Planned(3, 36000, 1, E.BAG, bag_slot=0), E.Planned(4, 36001, 2, E.BAG, bag_slot=1)]
        bag_.update({0: E.Piece(0, 36000, 1), 1: E.Piece(1, 36001, 2)})
        report = E.run(G(), Inp(), planned, lambda: worn_, lambda: dict(bag_), [], stop=lambda: cancelled["now"])
        self.assertEqual(steps, [("on", 0)])               # the second never started
        self.assertEqual([why for _, why in report], ["cancelled", "cancelled"])


class BarDuringARun(unittest.TestCase):
    def test_other_sets_wait_and_the_same_one_cancels(self):
        from imagine_overlay.overlays.gear_sets import GearSetsBar
        client = types.SimpleNamespace(name="Hero")
        page = types.SimpleNamespace(running=client, running_set="Boss", cancelled=[], equipped=[],
                                     sets_of=lambda n: [{"name": "Farming", "icon": "xp", "pieces": []},
                                                        {"name": "Boss", "icon": "sword", "pieces": []}])
        page.cancel = lambda: page.cancelled.append(1)
        page.equip = lambda c, s, notify=None: page.equipped.append(s["name"])
        bar = GearSetsBar.__new__(GearSetsBar)
        bar.app = types.SimpleNamespace(gear=page)
        bar.overlay = types.SimpleNamespace(client=client)
        bar.said, bar.visible = None, False
        bar.equip(0)                                       # another set: nothing
        self.assertEqual((page.cancelled, page.equipped), ([], []))
        bar.equip(1)                                       # the same set: cancels
        self.assertEqual(page.cancelled, [1])
        page.running = None
        bar.equip(0)                                       # done: sets work again
        self.assertEqual(page.equipped, ["Farming"])


class Arranging(unittest.TestCase):
    def test_the_nearest_free_spot(self):
        inventory = (400, 200, 370, 327)
        self.assertEqual(S._free_spot((300, 300, 370, 327), [inventory], 1280, 960), (300, 528))   # just below
        self.assertIsNone(S._free_spot((0, 0, 370, 327), [(0, 0, 1280, 960)], 1280, 960))         # no room

    def mouse(self, rects, inventory=10, listed=20):
        moved = []
        g = types.SimpleNamespace(m=types.SimpleNamespace(pid=1),
                                  reads=types.SimpleNamespace(shown=lambda c: True, children=lambda c: []))
        m = S.EquipInput(g, None, None, gui=types.SimpleNamespace(geometry=lambda c: (rects[c], None)))
        m._client_size = lambda: (0, 0, 1280, 960)
        m._inventories = lambda: [inventory]
        m._shown_windows = lambda cls: [listed] if cls == S.BOX_LIST_CLASS else [inventory] + \
            [w for w in rects if w not in (inventory, listed)]
        m._drag_window = lambda w, dx, dy: moved.append((w, dx, dy))
        return m, moved

    def test_a_box_over_the_inventory_is_moved_clear(self):
        m, moved = self.mouse({10: (473, 244, 370, 327), 20: (885, 366, 312, 493), 30: (186, 381, 370, 327)})
        m.arrange(30)
        self.assertEqual(len(moved), 1)
        w, dx, dy = moved[0]
        x, y = 186 + dx, 381 + dy
        for other in ((473, 244, 370, 327), (885, 366, 312, 493)):
            self.assertFalse(S._overlap((x, y, 370, 327), other))

    def test_nothing_moves_when_nothing_overlaps(self):
        m, moved = self.mouse({10: (473, 244, 370, 327), 20: (885, 366, 312, 493), 30: (0, 600, 370, 327)})
        m.arrange(30)
        self.assertEqual(moved, [])

    def test_the_inventory_is_never_taken_by_its_title(self):
        m, _ = self.mouse({10: (473, 244, 370, 327), 20: (885, 366, 312, 493)})
        del m._drag_window
        with self.assertRaises(S.Forbidden):
            S.EquipInput._drag_window(m, 10, 0, 300)

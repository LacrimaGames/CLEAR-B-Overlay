"""Less work in each update (2026-12-29): the list of the game's parts walked once for the look-ups of a moment,
a gear set checked once for each read of your gear, and the Target Marker's turn between the parts of an update.
None of it may change what is shown, and the automations' own readers stay as they are."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import ast
import copy
import ctypes
import glob
import os
import random
import types
import unittest
from unittest import mock

from imagine_overlay import addresses as AD, app as A, depot_memory as DM, equip as E, equip_page as EP
from imagine_overlay import plugins as PG, refresh as R
from imagine_overlay.buffs import overlay as OV
from imagine_overlay.overlays import floating as FL, marker as M
from imagine_overlay.winutil import toplevel_hwnd
from imagine_overlay.world import Unit
from test_arrange import Fixture
from test_target_marker import AREA, CAMERA, camera

HERE = os.path.dirname(os.path.abspath(__file__))
PACKAGE = os.path.join(os.path.dirname(HERE), "imagine_overlay")


class Reader:
    """Like the bundle's Reads, as far as finding the parts goes: every look-up walks the list."""

    def __init__(self, parts):
        self.parts, self.walks, self.fails = parts, 0, False      # [(address, number, state)]

    def _subsystem_walk(self):
        self.walks += 1
        if self.fails:
            raise ValueError("no two reads agreed")
        return list(self.parts)

    def subsystems(self, ending=True):
        return {n: at for at, n, state in self._subsystem_walk() if ending or state != 3}

    def subsystem(self, number, ending=True):
        return self.subsystems(ending).get(number)


class OneWalk(unittest.TestCase):
    PARTS = [(0x1000, 256, 2), (0x3000, 53, 2), (0x4000, 24, 2), (0x5000, 70, 3)]

    def setUp(self):
        self.now = 100.0
        patch = mock.patch.object(AD.time, "monotonic", lambda: self.now)
        patch.start()
        self.addCleanup(patch.stop)
        self.words = {at: at + 7 for at, _, _ in self.PARTS}
        self.reads = AD.keep(Reader(list(self.PARTS)), types.SimpleNamespace(u32=self.words.__getitem__))

    def test_the_lookups_of_a_moment_share_it(self):
        r = self.reads
        self.assertEqual((r.subsystem(53), r.subsystem(24), r.subsystem(999)), (0x3000, 0x4000, None))
        self.assertEqual(r.subsystems(ending=False), {256: 0x1000, 53: 0x3000, 24: 0x4000})
        self.assertEqual(r.subsystems(), {256: 0x1000, 53: 0x3000, 24: 0x4000, 70: 0x5000})
        self.assertEqual(r.walks, 1)

    def test_not_for_longer(self):
        r = self.reads
        r.subsystem(53)
        r.parts = [p for p in r.parts if p[1] != 53]               # (the conversation is over)
        self.now += AD.SHARE_FOR + 0.001
        self.assertIsNone(r.subsystem(53))
        self.assertEqual(r.walks, 2)
        r.parts.append((0x9000, 53, 2))                             # (and another one begins)
        self.now += AD.SHARE_FOR + 0.001
        self.assertEqual(r.subsystem(53), 0x9000)

    def test_shorter_than_the_quickest_look_for_a_conversation(self):
        self.assertLess(AD.SHARE_FOR * 3, min(s["talk_every"] for s in R.SPEEDS.values()))

    def test_a_clock_set_back_walks_again(self):
        self.reads.subsystem(53)
        self.now -= 50
        self.reads.subsystem(53)
        self.assertEqual(self.reads.walks, 2)

    def test_a_walk_that_fails_is_not_kept(self):
        r = self.reads
        r.fails = True
        for _ in range(2):
            self.assertRaises(ValueError, r.subsystem, 53)
        r.fails = False
        self.assertEqual(r.subsystem(53), 0x3000)
        self.assertEqual(r.walks, 3)

    def test_its_list_cannot_be_changed_by_who_gets_it(self):
        self.reads._subsystem_walk().clear()
        self.assertEqual(self.reads.subsystem(53), 0x3000)

    def test_every_reader_has_its_own(self):
        other = AD.keep(Reader([(0x7000, 53, 2)]), types.SimpleNamespace(u32=lambda a: 1))
        self.assertEqual((self.reads.subsystem(53), other.subsystem(53)), (0x3000, 0x7000))

    def test_a_reader_without_that_walk_stays_as_it_is(self):
        plain = types.SimpleNamespace(subsystem=lambda n: 0x1000)
        AD.keep(plain, types.SimpleNamespace(u32=lambda a: 1))
        self.assertEqual(plain.subsystem(53), 0x1000)
        self.assertFalse(hasattr(plain, "_subsystem_walk"))

    def test_the_lasting_parts_are_still_checked(self):
        r = self.reads
        self.assertEqual(r.subsystem(256), 0x1000)
        self.words[0x1000] = 0                                      # (something else there now)
        self.words[0x8000] = 1
        r.parts = [(0x8000, 256, 2)]
        self.now += AD.SHARE_FOR + 0.001
        self.assertEqual(r.subsystem(256), 0x8000)

    def test_a_lasting_part_replaced_a_moment_ago(self):
        """It is kept for seconds, so it never comes from the shared list: that may still have the old one."""
        r = self.reads
        self.assertEqual(r.subsystem(256), 0x1000)
        r.subsystem(53)                                             # (the list is walked, and shared)
        self.words[0x1000], self.words[0x8000] = 0, 1               # (a warp: the part is made anew)
        r.parts = [(0x8000, 256, 2)] + r.parts[1:]
        self.assertEqual(r.subsystem(256), 0x8000)
        self.now += AD.KEEP_FOR - 0.5
        self.assertEqual(r.subsystem(256), 0x8000)

    def test_the_first_look_for_a_lasting_part_walks_anew_too(self):
        r = self.reads
        r.subsystem(53)
        r.parts = [(0x8000, 256, 2)]
        self.words[0x8000] = 1
        self.assertEqual(r.subsystem(256), 0x8000)


class OnlyForShowing(unittest.TestCase):
    """What clicks, drags or checks in the game reads everything anew: none of it gets a reader that keeps
    addresses. (A new place that uses them has to be added here on purpose.)"""

    def test_who_uses_them(self):
        users = {}
        for path in glob.glob(os.path.join(PACKAGE, "**", "*.py"), recursive=True):
            name = os.path.relpath(path, PACKAGE).replace(os.sep, "/")
            tree = ast.parse(open(path, encoding="utf-8").read())
            names = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    names |= {a.asname or a.name for a in node.names if a.name == "addresses"}
                    self.assertFalse((node.module or "").split(".")[-1] == "addresses", name)
            calls = sum(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and
                        isinstance(n.func.value, ast.Name) and n.func.value.id in names for n in ast.walk(tree))
            if names or calls:
                users[name] = calls
        self.assertEqual(users, {"app.py": 2, "digitalize.py": 1, "elements.py": 1, "hover_prices.py": 1})

    def test_the_gear_swapper_reads_with_its_own_plain_reader(self):
        made = []

        class Plain:
            def __init__(self, mem):
                made.append(self)

            def subsystem(self, n):
                return None
        page = EP.GearPage.__new__(EP.GearPage)
        page.mems, page.worn = {}, {}
        client = types.SimpleNamespace(pid=1, name=None, prices=None)
        page.app = None
        from imagine_overlay.bundle import memory as M, reads as RD
        with mock.patch.object(M, "Memory", lambda pid: types.SimpleNamespace()), \
                mock.patch.object(RD, "Reads", Plain), mock.patch.object(E, "read_bag", lambda reads, mem: {}), \
                mock.patch.object(E, "Worn", lambda c: types.SimpleNamespace(read=lambda *a: {})):
            page._read(client)
        self.assertEqual(vars(made[0]), {})                         # (nothing of it replaced)


def page_with(data, app=None):
    page = EP.GearPage.__new__(EP.GearPage)
    page.app = app or types.SimpleNamespace(busy=None, mixer=None, teleports=None, gear=None)
    page.running = None
    page.worn = {}
    page.data = data
    page.state_of = lambda client: page.data
    return page


class GearSetsOnce(unittest.TestCase):
    client = types.SimpleNamespace(name="Hero", pid=1)

    def setUp(self):
        patch = mock.patch.object(EP.R, "busy", lambda app, own=None: None)
        patch.start()
        self.addCleanup(patch.stop)

    def bag(self, *items):
        return {i: E.Piece(i, item, 100 + i) for i, item in enumerate(items)}

    def sets(self):
        return {"name": "Boss", "pieces": [[0, 5001, 100, 0, 0], [1, 5002, 0, 0, 0]]}

    def test_worked_out_once_for_each_read(self):
        page, s = page_with(({}, self.bag(5001), [[(3, 5002, 1, 0, 0)]] + [[]] * 9, [])), self.sets()
        with mock.patch.object(E, "plan", wraps=E.plan) as plan:
            for _ in range(30):
                self.assertIsNone(page.why_not_equip(self.client, s, bar=True))
            self.assertEqual(plan.call_count, 1)
            page.data = tuple(copy.deepcopy(page.data))             # (read again)
            page.why_not_equip(self.client, s, bar=True)
            self.assertEqual(plan.call_count, 2)

    def test_changes_show_at_once(self):
        worn, bag = {}, self.bag(5001, 5002)
        page, s = page_with((worn, bag, None, [])), self.sets()
        s["pieces"][1][2] = 101
        self.assertIsNone(page.why_not_equip(self.client, s))
        worn.update({0: 100, 1: 101})                                # (put on: the very same dict)
        self.assertEqual(page.why_not_equip(self.client, s), "Already equipped")
        s["pieces"].append([2, 7777, 0, 0, 0])                       # (the set itself changed)
        self.assertNotEqual(page.why_not_equip(self.client, s), "Already equipped")

    def test_two_clients_and_sets_alike(self):
        other = types.SimpleNamespace(name="Partner", pid=2)
        page, s = page_with(None), self.sets()
        here, there = ({}, self.bag(5001, 5002), None, []), ({}, {}, [[(0, 1, 1, 0, 0)]], [])
        page.state_of = lambda client: here if client is self.client else there
        with mock.patch.object(E, "plan", wraps=E.plan) as plan:
            for _ in range(5):
                page.why_not_equip(self.client, s)
                page.why_not_equip(other, s)
            self.assertEqual(plan.call_count, 2)                     # (each keeps its own)
        for _ in range(3):
            self.assertIsNone(page.why_not_equip(self.client, s))
            self.assertIn("None of the items", page.why_not_equip(other, dict(s, name="Same pieces")))

    def test_what_may_change_any_moment_is_asked_each_time(self):
        page, s = page_with(({}, self.bag(5001), [[(3, 5002, 1, 0, 0)]], [])), self.sets()
        self.assertIsNone(page.why_not_equip(self.client, s))
        page.running = object()
        self.assertIn("being equipped", page.why_not_equip(self.client, s))
        page.running = None
        with mock.patch.object(EP.R, "busy", lambda app, own=None: "Wait"):
            self.assertEqual(page.why_not_equip(self.client, s), "Wait")
        page.finding_depository = lambda client: True
        self.assertEqual(page.why_not_equip(self.client, s), EP.FINDING_DEPOSITORY)

    def test_equipping_plans_anew(self):
        """A swap is never planned from what the buttons were worked out with."""
        page, s = page_with(({}, self.bag(5001, 5002), None, [])), self.sets()
        page.why_not_equip(self.client, s)
        page._read = lambda client: ({0: 100, 1: 101}, self.bag(5001, 5002), None, [])      # (worn since)
        page.app.current, page.planned, page.report = "Someone else", None, None
        said = []
        page.worn = {1: types.SimpleNamespace(none_found=lambda: False)}
        with mock.patch.object(E, "plan", wraps=E.plan) as plan:
            page.equip(self.client, dict(s, pieces=[[0, 5001, 100, 0, 0], [1, 5002, 101, 0, 0]]),
                       lambda text, failed=False: said.append(text))
        self.assertEqual(plan.call_count, 1)
        self.assertEqual(said, ["Boss is already equipped"])

    def test_the_same_answers_as_from_scratch(self):
        """Thousands of random changes: one page all along against a new one for each question."""
        rnd = random.Random(1229)
        items = list(range(1, 13))
        piece = lambda slot: E.Piece(slot, rnd.choice(items), rnd.randint(1, 30), 1, rnd.choice((0, 0, 5)),
                                     rnd.choice((0, 0, 9)), rnd.random() < 0.15)
        cell = lambda slot: (slot, rnd.choice(items), 1, rnd.choice((0, 0, 5)), rnd.choice((0, 0, 9)))

        def read():
            bag = {s: piece(s) for s in rnd.sample(range(50), rnd.randint(0, 14))}
            worn = rnd.choice((None, {}, {g: p.instance for g, p in enumerate(bag.values()) if rnd.random() < 0.4}))
            boxes = rnd.choice((None, [[] for _ in range(10)],
                                [[cell(s) for s in range(rnd.randint(0, 5))] for _ in range(10)]))
            return worn, bag, boxes, [(0, rnd.choice(items), 1)] if rnd.random() < 0.3 else []

        def a_set():
            return {"name": "S", "pieces": [[g, rnd.choice(items), rnd.randint(0, 30), rnd.choice((0, 5)),
                                             rnd.choice((0, 9))] for g in range(rnd.randint(0, 6))]}
        page, sets, finding, none_found = page_with(read()), [a_set() for _ in range(5)], [False], [False]
        answers = set()

        def prepared(p):
            p.finding_depository = lambda client: finding[0]
            p.worn = {1: types.SimpleNamespace(none_found=lambda: none_found[0])}
            return p
        prepared(page)
        for _ in range(4000):
            what = rnd.random()
            if what < 0.25:
                page.data = read()
            elif what < 0.35:
                sets[rnd.randrange(5)] = a_set()
            elif what < 0.45 and page.data[0] is not None:
                page.data[0][rnd.randrange(6)] = rnd.randint(1, 30)          # (changed in place)
            elif what < 0.5:
                finding[0] = not finding[0]
            elif what < 0.55:
                none_found[0] = not none_found[0]
            elif what < 0.6 and sets[0]["pieces"]:
                sets[0]["pieces"][0][2] = rnd.randint(0, 30)
            s, bar = rnd.choice(sets), rnd.random() < 0.5
            fresh = prepared(page_with(copy.deepcopy(page.data)))
            now, before = page.why_not_equip(self.client, s, bar=bar), fresh.why_not_equip(self.client, s, bar=bar)
            self.assertEqual(now, before)
            answers.add(now)
        self.assertGreaterEqual(len(answers), 6)                    # (every kind of answer came up)


class SetupLookedAtOnce(unittest.TestCase):
    client = types.SimpleNamespace(name="Hero", pid=1)
    SEEN = {"at": 1.0, "items": [[0, 5, 1, 0, 0]]}

    def page(self, saved):
        settings = {"Hero": {"depository_seen": saved}, "Partner": {}}
        page = EP.GearPage.__new__(EP.GearPage)
        page.app = types.SimpleNamespace(char_settings=settings.__getitem__)
        return page, settings

    def test_once_for_each_time_it_is_saved(self):
        page, settings = self.page([self.SEEN] * 10)
        with mock.patch.object(DM, "clean", wraps=DM.clean) as clean:
            self.assertEqual([page.needs_setup(self.client) for _ in range(20)], [False] * 20)
            self.assertEqual(clean.call_count, 1)
            settings["Hero"]["depository_seen"] = [self.SEEN] * 9 + [None]
            self.assertTrue(page.needs_setup(self.client))
            settings["Hero"]["depository_seen"] = [self.SEEN] * 10
            self.assertFalse(page.needs_setup(self.client))

    def test_a_box_changed_in_the_same_list(self):
        saved = [self.SEEN] * 9 + [None]
        page, _ = self.page(saved)
        self.assertTrue(page.needs_setup(self.client))
        saved[9] = self.SEEN
        self.assertFalse(page.needs_setup(self.client))
        saved.pop()
        self.assertTrue(page.needs_setup(self.client))

    def test_each_character_on_its_own_and_nothing_saved(self):
        page, settings = self.page([self.SEEN] * 10)
        partner = types.SimpleNamespace(name="Partner", pid=2)
        for _ in range(2):
            self.assertFalse(page.needs_setup(self.client))
            self.assertTrue(page.needs_setup(partner))
        for broken in (None, "x", 5, {}, [1, 2], [{"at": "x"}] * 10):
            settings["Hero"]["depository_seen"] = broken
            self.assertTrue(page.needs_setup(self.client), broken)


class MarkersTurn(unittest.TestCase):
    def app(self, follows=True, on=True):
        self.moves = []

        def follow():
            self.moves.append(self.now)
            return follows
        app = A.App.__new__(A.App)
        app.closing = False
        app.settings = {} if on else {PG.CHOSEN: True, PG.ON: ["clock"], PG.KNOWN: list(PG.LATER)}
        app.clients = {1: types.SimpleNamespace(buffs=types.SimpleNamespace(marker=types.SimpleNamespace(follow=follow)))}
        app.root = types.SimpleNamespace(after=lambda ms, f: None)
        return app

    def setUp(self):
        self.now = 50.0
        patch = mock.patch.object(A.time, "monotonic", lambda: self.now)
        patch.start()
        self.addCleanup(patch.stop)

    def test_only_when_due(self):
        app = self.app()
        app.marker_turn()                                           # (nothing followed yet)
        self.assertEqual(self.moves, [])
        app._marker_tick()
        app.marker_turn()                                           # (just moved)
        self.assertEqual(self.moves, [50.0])
        self.now += R.get("marker_ms") / 1000 + 0.001
        app.marker_turn()
        app.marker_turn()
        self.assertEqual(len(self.moves), 2)

    def test_not_without_a_target_nor_while_closing_nor_with_it_off(self):
        for app, closing in ((self.app(follows=False), False), (self.app(), True), (self.app(on=False), False)):
            app._marker_tick()
            before = len(self.moves)
            app.closing = closing
            self.now += 1
            app.marker_turn()
            self.assertEqual(len(self.moves), before)

    def test_a_failure_stops_neither_the_update_nor_the_loop(self):
        app = self.app()
        app._marker_tick()
        app.clients[1].buffs.marker.follow = lambda: 1 / 0
        self.now += 1
        with self.assertLogs("overlay.app", "ERROR"):
            app.marker_turn()                                       # (returns)
        with self.assertNoLogs("overlay.app", "ERROR"):
            self.now += 1
            app.marker_turn()                                       # (not again and again)

    def test_a_long_update_gives_it_turns(self):
        """Every overlay's drawing taking 10 ms: the marker moves in between, not only at the end."""
        app = self.app()
        app._marker_tick()
        overlay = OV.BuffOverlay.__new__(OV.BuffOverlay)
        overlay.app, overlay.panel, overlay.drag, overlay.booted = app, None, None, True
        overlay.client = types.SimpleNamespace(label=lambda: "Hero")

        def takes():
            self.now += 0.010
        overlay._show_list = lambda s: takes()
        overlay.bar_rows = []
        overlay.bar = types.SimpleNamespace(hide=takes, show_rows=lambda rows: takes())
        shown = []
        names = ("target", "focus", "party", "gear_sets", "clock", "marker", "enemies_left", "room_map")
        for name in names:
            setattr(overlay, name, types.SimpleNamespace(hide=takes, show=lambda n=name: shown.append(n) or takes()))
        overlay._show_all({})
        self.assertEqual(shown, list(names))                        # (each once, in the same order as before)
        gaps = [b - a for a, b in zip(self.moves, self.moves[1:])]
        self.assertGreaterEqual(len(self.moves), 5)
        self.assertLessEqual(max(gaps), 0.021)

    def test_an_app_without_it(self):
        """(the previews' and tests' stand-ins for the app)"""
        overlay = OV.BuffOverlay.__new__(OV.BuffOverlay)
        overlay.app, overlay.panel, overlay.drag, overlay.booted = types.SimpleNamespace(settings={}), None, None, True
        overlay._show_list = lambda s: None
        overlay.bar_rows, overlay.bar = [], types.SimpleNamespace(show_rows=lambda rows: None)
        overlay._show_all({})


class NothingElseChanges(Fixture):
    """Every overlay of a character, for real: drawn with the marker moving in between, and without."""

    def setUp(self):
        super().setUp()
        for module in (FL, OV, M):
            real = module.client_origin_and_size
            module.client_origin_and_size = lambda hwnd: AREA
            self.addCleanup(setattr, module, "client_origin_and_size", real)
        self.now = 1000.0
        patch = mock.patch("time.monotonic", lambda: self.now)
        patch.start()
        self.addCleanup(patch.stop)
        self.s["gear_sets"] = [{"name": "Boss", "icon": "sword", "pieces": [[0, 5001, 100, 0, 0]]}]
        self.app.gear = page_with(({}, {0: E.Piece(0, 5001, 100)}, None, []), self.app)
        self.app.gear.sets_of = lambda name: self.s["gear_sets"]
        self.app.gear.running_set = None
        for name in ("logged_in", "busy"):                          # (else no set is ever looked at)
            patch = mock.patch.object(EP.R, name, lambda *a, **k: None)
            patch.start()
            self.addCleanup(patch.stop)
        self.app.affinities = types.SimpleNamespace(of=lambda client, kind: None)
        self.app.teleports = types.SimpleNamespace(why_not=lambda c: None, going=lambda c: None, poll=lambda: None)
        nothing = lambda *a, **k: None
        self.client.mem = types.SimpleNamespace(read=lambda at, n: bytes(n))
        self.client.gui = types.SimpleNamespace(geometry=lambda c: ((0, 0, 10, 10), 1), describe=lambda c: "")
        self.client.reads = types.SimpleNamespace(
            inventory=lambda: {i: (900 + i, 1) for i in range(47)}, inventory_control=nothing, inventory_cells=nothing,
            find_control=nothing, control=nothing, shown=nothing, me=lambda: 1, zone=lambda: 0, target=lambda: 5)
        self.unit = Unit(5, "Oni", hp=620, max_hp=1000, demon_type=1)
        self.ov.me, self.ov.booted = 1, True
        self.ov.party.members = [Unit(7, "Friend", hp=300, max_hp=900), Unit(8, "Other", hp=0, max_hp=900)]
        self.ov.target.unit = self.unit
        marker = self.ov.marker
        marker.bodies.seen[1] = [(200.0, 70.0)] * M.BODY_LOOKS
        self.place, self.camera = (0.0, 0.0, 0.0), CAMERA
        marker.eye.place = lambda eid, now: (0.0, -300.0, 0.0) if eid == 1 else self.place
        marker.eye.matrix = lambda now: self.camera
        self.moves = 0

    def others(self):
        return [p for p in (self.ov, *self.ov.floating) if p is not self.ov.marker]

    def look(self):
        """All that can be seen of the other overlays: which show, where, how large, and what is drawn."""
        self.root.update()
        out = {}
        for part in self.others():
            c = part.canvas
            drawn = [(c.type(i), c.coords(i), {k: c.itemcget(i, k) for k in c.itemconfigure(i)}) for i in c.find_all()
                     if c.itemcget(i, "state") != "hidden"]
            out[type(part).__name__] = (bool(part.visible), part.top.winfo_viewable(), part.top.geometry(), drawn,
                                        dict(getattr(part, "zones", {})))
        return out

    def turn(self):
        self.moves += 1
        self.place = (self.place[0] + 3.0, self.place[1], 0.0)      # (it walks on all the while)
        self.ov.marker.follow(self.now)

    def shown_both_ways(self):
        looks = []
        for turns in (False, True):
            self.app.__dict__.pop("marker_turn", None)
            if turns:
                self.app.marker_turn = self.turn
            with self.assertNoLogs(level="ERROR"):
                self.ov._hide()
                for _ in range(3):
                    self.ov._show_all(self.s)
            looks.append(self.look())
        self.assertGreater(self.moves, 30)
        without, with_turns = looks
        self.assertEqual(without.keys(), with_turns.keys())
        for name in without:
            self.assertEqual(without[name], with_turns[name], name)
        return with_turns

    def test_while_you_play(self):
        seen = self.shown_both_ways()
        self.assertTrue(seen["TargetFrame"][0])
        self.assertTrue(seen["GearSetsBar"][0])
        self.assertTrue(self.app.gear.plans_shown)                  # (its sets were looked at)
        self.assertGreaterEqual({n for n, v in seen.items() if v[0]},
                                {"BuffOverlay", "TargetFrame", "PartyFrames", "GearSetsBar", "BagBadge"})
        self.assertTrue(self.ov.marker.visible)

    def test_in_every_style_and_out_of_view(self):
        for style in M.STYLES:
            for self.camera in (CAMERA, camera(0, 700, 300, 0.35)):
                self.s["marker_style"], self.moves = style, 0
                self.shown_both_ways()

    def test_unlocked_while_the_data_is_missing_or_without_the_marker(self):
        self.ov.unlocked = True
        seen = self.shown_both_ways()
        self.assertGreaterEqual(sum(v[0] for v in seen.values()), 14)
        self.assertFalse(self.ov.marker.visible)                    # (never in the way of dragging)
        self.ov.unlocked, self.moves = False, 0
        self.ov.booted, self.ov.boot_reads = False, set()
        self.shown_both_ways()
        self.ov.booted, self.moves = True, 0
        self.s["marker_enabled"] = False
        self.shown_both_ways()
        self.assertFalse(self.ov.marker.visible)

    def test_it_never_comes_over_another_overlay(self):
        """All of them appearing at once (a switch to the game), the marker in the middle of it."""
        self.app.marker_turn = self.turn
        order = []
        for _ in range(4):
            self.ov._hide()
            self.root.update()
            self.ov._show_all(self.s)
            self.root.update()
            u, h, order = ctypes.windll.user32, None, []
            u.GetTopWindow.restype = u.GetWindow.restype = ctypes.c_void_p
            h = u.GetWindow(ctypes.c_void_p(toplevel_hwnd(self.ov.marker.bits["head"].top)), 0)    # GW_HWNDFIRST
            while h:
                order.append(h)
                h = u.GetWindow(ctypes.c_void_p(h), 2)                                             # GW_HWNDNEXT
            marks = [order.index(toplevel_hwnd(bit.top)) for bit in self.ov.marker.bits.values() if bit.shown]
            rest = [order.index(toplevel_hwnd(p.top)) for p in self.others() if p.visible]
            self.assertTrue(marks and rest)
            self.assertGreater(min(marks), max(rest))

    def test_hiding_wins(self):
        self.app.marker_turn = self.turn
        self.ov._show_all(self.s)
        self.ov._hide()
        self.turn()
        self.assertFalse(self.ov.marker.visible)
        self.assertFalse(any(bit.shown for bit in self.ov.marker.bits.values()))


if __name__ == "__main__":
    unittest.main()

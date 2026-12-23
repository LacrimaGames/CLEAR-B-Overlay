"""The death recap (death_recap.py), the bag space badge (overlays/bag_badge.py) and the distance
to the target (overlays/frames.py)."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import types
import unittest
from unittest import mock

from imagine_overlay import death_recap as DR, enemy_casts as EC
from imagine_overlay.overlays import bag_badge as BB, frames as F

SOL = EC.Skill(901, "Sol Niger", "Almighty", 400)
ICE = EC.Skill(902, "Mabufudyne", "Ice", 200)


def recorder(me=7):
    r = DR.Recorder()
    r.me = me
    return r


class Recap(unittest.TestCase):
    def test_hits_are_put_down_to_what_landed(self):
        r = recorder()
        r.note(0.0, 9000, 9000)
        r.landed.append((1.0, 50, "Belphegor", ICE, 111))
        r.note(1.2, 7000, 9000)
        r.note(1.4, 6500, 9000)                     # (the same skill's second hit: one line)
        r.note(3.0, 6000, 9000)                     # nothing landed just before: not seen
        r.landed.append((4.0, 60, "Abaddon", SOL, 222))
        recap = r.note(4.3, 0, 9000)
        self.assertIsNotNone(recap)
        lines = recap.lines
        self.assertEqual([(l.who, l.what, l.amount) for l in lines],
                         [("Belphegor", "Mabufudyne", 2500), ("", "", 500), ("Abaddon", "Sol Niger", 6000)])
        self.assertEqual(lines[0].element, "Ice")
        self.assertEqual(recap.title(), "You died to Sol Niger")
        self.assertEqual(recap.killer, ("Abaddon", "Sol Niger"))
        self.assertEqual(lines[-1].hp, 0)

    def test_heals_and_revive(self):
        r = recorder()
        r.note(0.0, 5000, 9000)
        r.note(0.5, 6000, 9000)
        r.note(0.9, 7000, 9000)                     # (heals close together: one line)
        self.assertEqual([(l.kind, l.amount) for l in r.lines], [("heal", 2000)])
        recap = r.note(2.0, 0, 9000)
        self.assertEqual(recap.title(), "You died")
        self.assertIs(r.recap, recap)
        r.note(3.0, 0, 9000)
        self.assertIs(r.recap, recap)               # (still dead: it stays)
        r.note(9.0, 4500, 9000)                     # revived
        self.assertIsNone(r.recap)

    def test_only_the_last_seconds(self):
        r = recorder()
        r.note(0.0, 9000, 9000)
        r.note(1.0, 8000, 9000)                     # (over five seconds before: left out)
        r.note(5.5, 7000, 9000)
        recap = r.note(6.5, 0, 9000)
        self.assertEqual([l.amount for l in recap.lines], [1000, 7000])

    def test_a_look_notes_skills_landing_on_you(self):
        actions = {100: (DR.EC.LANDING, 901, 5, 7), 200: (DR.EC.LANDING, 902, 6, 99), 300: (2, 903, 7, 7)}
        enemies = [{"entityID": 10, "type": 1}, {"entityID": 20, "type": 2}, {"entityID": 30, "type": 3}]
        records = {10: 100, 20: 200, 30: 300, 7: 700}
        hp = {"now": 9000}

        class Mem:
            def read(self, at, n):
                import struct
                return struct.pack("<ii", 9000, hp["now"])

        reads = types.SimpleNamespace(me=lambda: 7, enemies=lambda: enemies, entity_records=lambda e: [records[e]],
                                      position=lambda e: {"x": 0.0, "y": 64.0 if e == 10 else 0.0, "z": 10.0})
        client = types.SimpleNamespace(reads=reads, mem=Mem(), name="Hero",
                                       demon_name=lambda t: {1: "Abaddon", 2: "Belphegor", 3: "Mot"}[t])
        book = types.SimpleNamespace(get=lambda n: {901: SOL, 902: ICE}.get(n))
        with mock.patch.object(DR.EC, "read_action", lambda m, rec: actions[rec]):
            r = DR.Recorder()
            self.assertIsNone(r.look(client, book, now=0.0))
            self.assertEqual([(who, s.name) for _, _, who, s, _ in r.landed], [("Abaddon", "Sol Niger")])
            r.look(client, book, now=0.2)            # (the same landing: once)
            self.assertEqual(len(r.landed), 1)
            hp["now"] = 0
            recap = r.look(client, book, now=0.4)
        self.assertEqual(recap.title(), "You died to Sol Niger")
        self.assertAlmostEqual(recap.distance, 64.0)

    def test_flies_are_ignored(self):
        self.assertIn("Fly", DR.IGNORED)


class Bag(unittest.TestCase):
    def test_states(self):
        self.assertEqual(BB.bag_state(41, 50, 5), ("ok", 9))
        self.assertEqual(BB.bag_state(45, 50, 5), ("low", 5))
        self.assertEqual(BB.bag_state(50, 50, 5), ("full", 0))
        self.assertEqual(BB.bag_state(52, 50, 5), ("full", 0))
        self.assertEqual(BB.bag_state(49, 50, 0), ("ok", 1))


class Distance(unittest.TestCase):
    def test_on_the_ground(self):
        self.assertEqual(F.ground_distance({"x": 0, "y": 0, "z": 10}, {"x": 3, "y": 4, "z": 410}), 5.0)
        self.assertIsNone(F.ground_distance(None, {"x": 0, "y": 0, "z": 0}))

    def test_its_colour(self):
        def frame(d, far):
            return types.SimpleNamespace(distance=lambda: d, settings=lambda: {"target_range": far})
        self.assertEqual(F.TargetFrame.distance_text(frame(38.4, 0)), ("↔ 38", F.COLORS["head"]))
        self.assertEqual(F.TargetFrame.distance_text(frame(38, 40))[1], F.COLORS["ready"])
        self.assertEqual(F.TargetFrame.distance_text(frame(164, 40))[1], F.COLORS["blink"])
        self.assertIsNone(F.TargetFrame.distance_text(frame(None, 40)))


if __name__ == "__main__":
    unittest.main()


class StallPrices(unittest.TestCase):
    def setUp(self):
        from imagine_overlay import hover_prices as HP, prices as PR
        self.HP, self.PR = HP, PR

    def prices(self, median=None, cheapest=None):
        PR = self.PR
        sales = PR.Sales(10, 0, 3, median) if median is not None else None
        listings = (PR.Listing(cheapest, 1, False, "", "", "Home III", 41),) if cheapest is not None else ()
        return PR.ItemPrices(sales, listings)

    def test_reading_a_price(self):
        self.assertEqual(self.HP.parse_price("4,000,000"), 4000000)
        self.assertEqual(self.HP.parse_price("950"), 950)
        self.assertIsNone(self.HP.parse_price("Cannot Use"))
        self.assertIsNone(self.HP.parse_price(""))

    def test_the_tags(self):
        c = self.HP.compare
        self.assertEqual(c(4000000, self.prices(1000000, 1000000)), ("4× median", "bad"))
        self.assertEqual(c(19000000, self.prices(15000000)), ("+27%", "bad"))
        self.assertEqual(c(50000000, self.prices(48500000)), ("≈ median", "even"))
        self.assertEqual(c(800, self.prices(1000)), ("−20%", "good"))
        self.assertEqual(c(50000000, self.prices(None, 500000)), ("100× cheapest", "bad"))
        self.assertEqual(c(150, self.prices(None, 150)), ("no data", "none"))     # (the only one: its own)
        self.assertEqual(c(150, self.prices(None, 150), owner="Someone"), ("≈ cheapest", "even"))
        self.assertEqual(c(70, None), ("no data", "none"))
        self.assertEqual(c(None, self.prices(5)), ("no data", "none"))
        self.assertEqual(c(70, self.prices()), ("no data", "none"))

    def test_this_stall_is_left_out(self):
        PR, HP = self.PR, self.HP
        mine = PR.Listing(4000000, 1, False, "Rare things", "Owner", "Home III", 41)
        theirs = PR.Listing(1000000, 1, False, "", "Other", "Home III", 7)
        only = PR.ItemPrices(None, (mine,))
        self.assertEqual(HP.compare(4000000, only, "Owner"), ("no data", "none"))
        self.assertEqual(HP.compare(4000000, only, "owner"), ("no data", "none"))     # (any case)
        both = PR.ItemPrices(None, (theirs, mine))
        self.assertEqual(HP.compare(4000000, both, "Owner"), ("4× cheapest", "bad"))
        self.assertEqual(HP.others(both, "Owner"), [theirs])
        self.assertEqual(HP.others(both, None, 4000000), [theirs])        # (owner not read: its price)
        self.assertIs(HP.cheapest_of(HP.others(both, "Owner")), theirs)
        self.assertIsNone(HP.cheapest_of(HP.others(only, "Owner")))

    def test_the_stall_told_by_its_listings(self):
        import types
        PR, HP = self.PR, self.HP

        def at(cost, by, stall, zone=50101):
            return PR.Listing(cost, 1, False, "", by, "Shinjuku Babel", stall, None, False, zone)
        etoile = PR.ItemPrices(PR.Sales(16, 0, 0, 7500000), (at(10000000, "Owner", 21004), at(10000000, "Owner", 21004)))
        other = PR.ItemPrices(None, (at(500, "Someone", 7), at(600, "Owner", 21004), at(500, "Else", 9)))
        items = {4240: etoile, 77: other}
        market = types.SimpleNamespace(item=items.get)
        shown = [HP.Listing((0, 0, 243, 59), "Etoile", 4240, 10000000)]
        here = HP.stall_shown(shown, market)
        self.assertEqual(here, (50101, 21004))
        self.assertEqual(HP.others(etoile, None, 10000000, here), [])         # (both its own: none elsewhere)
        self.assertIsNone(HP.cheapest_of(HP.others(etoile, None, 10000000, here)))
        # one listing at 500 in two stalls: a tie, told apart by a second listing
        self.assertIsNone(HP.stall_shown([HP.Listing((0, 0, 1, 1), "x", 77, 500)], market))
        self.assertEqual(HP.stall_shown([HP.Listing((0, 0, 1, 1), "x", 77, 600), shown[0]], market), (50101, 21004))
        # neither the owner nor the stall known: every listing at its own price left out
        self.assertEqual(HP.others(etoile, None, 10000000), [])

    def test_best_price_only_when_cheaper_elsewhere(self):
        PR, HP = self.PR, self.HP
        best = PR.Listing(500000, 1, False, "", "Someone", "Shinjuku Babel", 20203)
        self.assertFalse(HP.cheaper_elsewhere(best, 500000))       # (the same price: this stall's is as good)
        self.assertFalse(HP.cheaper_elsewhere(best, 400000))
        self.assertTrue(HP.cheaper_elsewhere(best, 600000))
        self.assertTrue(HP.cheaper_elsewhere(best, None))           # (its price not read: it may be)
        self.assertFalse(HP.cheaper_elsewhere(None, 600000))

    def test_the_interface_scale(self):
        import types
        from unittest import mock
        HP = self.HP
        client = types.SimpleNamespace(hwnd=1, gui=types.SimpleNamespace(size=lambda: (1920, 1080)))
        with mock.patch.object(HP, "client_origin_and_size", lambda h: (0, 23, 1920, 1057)):
            ox, oy, sx, sy = HP.scale_of(client)
            self.assertEqual((ox, oy, sx), (0, 23, 1.0))
            self.assertAlmostEqual(sy, 1057 / 1080)
            x, y, w, h = HP.on_screen(client, (100, 1080, 37, 37))
            self.assertEqual((x, w), (100, 37))
            self.assertAlmostEqual(y, 23 + 1057)

    def test_the_7_day_median_before_the_cheapest(self):
        PR, HP = self.PR, self.HP
        mine = PR.Listing(4000000, 1, False, "", "Owner", "Home III", 41)
        ip = PR.ItemPrices(PR.Sales(3, 0, 2), (mine,), (1000000.0, 3000000.0))
        self.assertEqual(HP.compare(4000000, ip, "Owner"), ("2× 7d median", "bad"))
        self.assertEqual(HP.compare(2000000, ip, "Owner"), ("≈ 7d median", "even"))
        one = PR.ItemPrices(PR.Sales(3, 0, 1), (mine,), (1000000.0,))
        self.assertEqual(HP.compare(4000000, one, "Owner"), ("no data", "none"))       # (one sale: no median)

    def test_the_depository_inventory_and_a_named_box(self):
        import types
        HP = self.HP
        # windows 1 (the usual inventory, hidden), 2 (the depository's Inventory), 3 (box "Gear"),
        # 4 (a box named twice: can't be told); cells: control -> slot
        titles = {1: ["Inventory"], 2: ["Inventory"], 3: ["Gear"], 4: ["Item Depository"]}
        cells = {2: {21: 0, 22: 5}, 3: {31: 2}, 4: {41: 0}}
        rects = {1: (0, 0, 400, 500), 2: (500, 0, 400, 500), 3: (0, 0, 400, 500), 4: (0, 0, 400, 500)}
        depot = types.SimpleNamespace(numbers=[1, 2, 3, 4], window=lambda: 2, _shown=lambda w: w != 1,
                                      _texts=lambda w, d: [(0, t) for t in titles[w]],
                                      _is=lambda c, cls: cls == HP.BOX_CELL_CLASS)
        reads = types.SimpleNamespace(
            find_control=lambda n: n, inventory_control=lambda: 1, inventory=lambda: {0: (339, 3), 5: (63, 1)},
            children=lambda w: [("row", w)] if isinstance(w, int) else list(cells.get(w[1], {})))
        mem = types.SimpleNamespace(u32=lambda a: next(s for c in cells.values() for k, s in c.items()
                                                          if a == k + HP.CELL_SLOT_AT))
        gui = types.SimpleNamespace(geometry=lambda c: ((rects.get(c, (c, c, 37, 37))), None))
        post = types.SimpleNamespace(boxes=lambda full=False, si=False: [[(2, 999, 7, 232, 860, 48038, -1)], [(0, 1, 1, 0, 0, -1, -1)]])
        client = types.SimpleNamespace(reads=reads, mem=mem, gui=gui, prices=types.SimpleNamespace(post=post))
        p = HP.Pointed.__new__(HP.Pointed)
        p.client, p.depot, p.box_names = client, depot, lambda: ["Gear", "Item Depository", "Item Depository"]
        p.box_list = types.SimpleNamespace(window=lambda: None)
        out = []
        p._depository(out)
        self.assertEqual(sorted((item, count, window) for _, item, count, window, _ in out),
                         [(63, 1, (500, 0, 400, 500)), (339, 3, (500, 0, 400, 500)), (999, 7, (0, 0, 400, 500))])
        self.assertEqual([si for _, item, _, _, si in out if item == 999], [(48038, -1, 232, 860)])   # (a box piece's SI, tarot, soul stone)

    def test_only_unique_names(self):
        names = self.HP.unique_names({"1": "Soma", "2": "Grid Suit", "3": "Soma", "4": "Soma", "5": "Nirvana"})
        self.assertEqual(names, {"Grid Suit": 2, "Nirvana": 5})

    def test_what_the_pointer_is_on(self):
        HP = self.HP
        p = HP.Pointed.__new__(HP.Pointed)
        p.cells = [((10, 10, 37, 37), 339, 3, (0, 0, 400, 300)), ((50, 10, 37, 37), 63, 1, (0, 0, 400, 300))]
        self.assertEqual(p.at((60, 20)), HP.Spot((50, 10, 37, 37), 63, 1, (0, 0, 400, 300)))
        self.assertIsNone(p.at((48, 20)))
        self.assertIsNone(p.at(None))

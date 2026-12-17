"""What the round of testing in 1.21.0 turned up: the run log and a character switch, the party
down ping after a loading screen, prices typed with a decimal comma, settings kept and cleaned, a
malformed price file, the shared bag read, the wishlist left silent, the XP shown."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from imagine_overlay import app as A, party_down as PD, prices as PR, runs as RU, wishlist as WL, world, zones as Z
from imagine_overlay.world import Unit


class RunsAndCharacters(unittest.TestCase):
    def setUp(self):
        real = world.BAG_SHARED
        world.BAG_SHARED = 0
        self.addCleanup(setattr, world, "BAG_SHARED", real)
        real_xp = RU.world.xp
        RU.world.xp = lambda c: None
        self.addCleanup(setattr, RU.world, "xp", real_xp)

    def tracker(self):
        state = {"zone": Z.DUNGEON_FROM * 10000 + 101, "held": {0: (1, 1)}}
        client = types.SimpleNamespace(name="Main", pid=1, label=lambda: "x", reads=types.SimpleNamespace(
            zone=lambda: state["zone"], inventory=lambda: state["held"]))
        added = []
        app = types.SimpleNamespace(runs=types.SimpleNamespace(add=added.append), market=None, zone_names=None)
        ov = types.SimpleNamespace(client=client, settings=lambda: {"run_log": True, "run_summary": False},
                                   app=app, dungeon_guide=None, me=500)
        r = RU.RunOverlay.__new__(RU.RunOverlay)
        r.overlay, r.app, r.run, r.read_at = ov, app, None, -1e9
        return r, state, client, ov, added

    def step(self, r):
        r.read_at = -1e9
        r.tick()

    def test_another_character_ends_the_run_and_its_bag_isnt_loot(self):
        r, state, client, ov, added = self.tracker()
        self.step(r)
        r.run.started -= 300
        state["held"] = {0: (1, 1), 1: (2, 3)}
        self.step(r)
        client.name, ov.me = "Alt", 900                  # logged out, the alt logged in on this client
        state["held"] = {k: (5000 + k, 50) for k in range(40)}
        self.step(r)
        self.assertEqual([(a["who"], a["items"]) for a in added], [("Main", {"2": 3})])
        self.assertEqual((r.run.who, r.run.items), ("Alt", {}))      # (still in a dungeon: the alt's own run)

    def test_re_entering_counts_nothing_for_that_read(self):
        r, state, client, ov, added = self.tracker()
        self.step(r)
        ov.me = 501                                      # back in the game (same character)
        state["held"] = {0: (1, 1), 1: (7, 2)}
        self.step(r)
        self.assertEqual(r.run.items, {})
        state["held"] = {0: (1, 1), 1: (7, 5)}
        self.step(r)
        self.assertEqual(r.run.items, {7: 3})

    def test_old_runs_lose_their_magnetite(self):
        path = os.path.join(tempfile.mkdtemp(), "runs.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump([{"who": "Hero", "items": {str(RU.MAGNETITE): 22947, "49014": 40}}], f)
        self.assertEqual(RU.Log(path).runs[0]["items"], {"49014": 40})

    def test_xp_text(self):
        self.assertEqual([RU.xp_text(v) for v in (0, 0.0004, 0.00001, 0.032)], ["—", "+0.04 %", "+0.01 %", "+3.2 %"])
        self.assertIsNone(RU.levels((255, 0, 0)))       # (nothing to gain: no division by 0)


class PartyDownAfterALoadingScreen(unittest.TestCase):
    def setUp(self):
        real = PD.sounds.play
        PD.sounds.play = lambda *a, **k: None
        self.addCleanup(setattr, PD.sounds, "play", real)
        client = types.SimpleNamespace(label=lambda: "x", reads=types.SimpleNamespace(zone=lambda: 10101))
        self.ov = types.SimpleNamespace(settings=lambda: {}, client=client,
                                        callouts=types.SimpleNamespace(add=lambda a: None), sounds_allowed=lambda: False)

    def test_still_down_after_an_empty_read_or_out_of_reach_isnt_told_again(self):
        d = PD.PartyDown(self.ov)
        d.feed([], now=0)                                               # (the start settles)
        dead = Unit(7, "Healer", 0, 1000, record=0x700)
        t = PD.SETTLE + 1
        self.assertEqual(len(d.feed([dead], now=t) + d.feed([dead], now=t + PD.CONFIRM)), 1)
        self.assertEqual(d.feed([], now=t + 2), [])                     # a loading screen: nobody read
        self.assertEqual(d.feed([dead], now=t + 3), [])
        self.assertEqual(d.feed([Unit(7, "Healer", None, None)], now=t + 4), [])  # HP not known
        self.assertEqual(d.feed([Unit(7, "Healer", 0, 1000)], now=t + 5), [])     # out of reach
        self.assertEqual(d.feed([dead], now=t + 6), [])
        d.feed([Unit(7, "Healer", 500, 1000, record=0x700)], now=t + 7)  # revived
        self.assertEqual(len(d.feed([dead], now=t + 8) + d.feed([dead], now=t + 8 + PD.CONFIRM)), 1)  # told again


class WishlistPrices(unittest.TestCase):
    def test_a_decimal_comma(self):
        self.assertEqual([WL.parse_price(t) for t in ("1,5m", "1,25m", "2,5k", "1,500,000")],
                         [1_500_000, 1_250_000, 2_500, 1_500_000])

    def test_a_listing_for_0_without_a_price_sorts(self):
        L = lambda each: PR.Listing(each, 1, False, "", "", "Z", 1)
        self.assertEqual(len(WL.grouped([({"item": 1, "at_most": None}, L(0))])), 1)

    def test_silent_means_the_site_isnt_asked(self):
        a = types.SimpleNamespace(settings={WL.LIST: [{"item": 1, "name": "x", "at_most": None}],
                                            WL.POPUP: False, WL.SOUND: False}, market=None)
        w = WL.Wishlist(a)
        w.in_game = lambda: self.fail("looked for a client")
        w.tick()
        self.assertIsNone(a.market)


class SettingsKeptAndCleaned(unittest.TestCase):
    def load(self, saved):
        path = os.path.join(tempfile.mkdtemp(), "settings.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(saved, f)
        with mock.patch.object(A, "SETTINGS_PATH", path):
            return A.load_settings()

    def test_store_in_tank_unticked_survive_a_restart(self):
        s = self.load({"characters": {"Hero": {"tank_store_off": [702, "703", "x", 702]}}})
        self.assertEqual(s["characters"]["Hero"]["tank_store_off"], [702, 703])

    def test_broken_list_entries_are_dropped(self):
        s = self.load({"wishlist": [None, "x", {"item": "abc"}, {"item": 5, "name": "Ok", "at_most": "0"},
                                    {"item": "6", "at_most": 900, "fresh": True}],
                       "characters": {"Hero": {"supplies": [None, {"item": "339", "want": "10"}, {"want": 5}]}}})
        self.assertEqual(s["wishlist"], [{"item": 5, "name": "Ok", "at_most": None},
                                         {"item": 6, "name": "", "at_most": 900, "fresh": True}])
        self.assertEqual(s["characters"]["Hero"]["supplies"], [{"item": 339, "name": "", "want": 10}])


class MalformedPrices(unittest.TestCase):
    def test_usable(self):
        self.assertTrue(PR.usable({"items": {}, "zones": {"1": {}}}))
        self.assertTrue(PR.usable({"items": {}}))
        for bad in (None, [], {"items": []}, {"items": {}, "zones": "x"}, {"items": {}, "zones": {"1": None}}):
            self.assertFalse(PR.usable(bad), bad)

    def test_never_kept_nor_its_etag(self):
        path = os.path.join(tempfile.mkdtemp(), "bazaar_prices.json")
        m = PR.Market(path=path, fetch=lambda etag: ({"items": {}, "zones": "broken"}, "etag-1"))
        m._check(sales=False)
        self.assertIsNone(m.data)
        self.assertIsNone(m.etag)
        self.assertIsNotNone(m.error)


class SharedBagRead(unittest.TestCase):
    def test_one_read_serves_all_within_a_second(self):
        n = []
        client = types.SimpleNamespace(reads=types.SimpleNamespace(inventory=lambda: n.append(1) or {0: (1, 1)}))
        world.bag(client, now=100.0)
        world.bag(client, now=100.5)
        self.assertEqual(len(n), 1)
        world.bag(client, now=101.2)
        self.assertEqual(len(n), 2)
        client.reads = types.SimpleNamespace(inventory=lambda: n.append(1) or {})    # (a new reader: read anew)
        world.bag(client, now=101.3)
        self.assertEqual(len(n), 3)


if __name__ == "__main__":
    unittest.main()

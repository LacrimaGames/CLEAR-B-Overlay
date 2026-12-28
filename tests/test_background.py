"""Features that are switched off, or not used, don't read the game in the background."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import types
import unittest
from unittest import mock

from imagine_overlay import app as A, digitalize as DG, party_down as PD, runs as RU, zones as Z
from imagine_overlay.buffs import overlay as OV


class PriceSwitchesKept(unittest.TestCase):
    """Bazaar Checker's two price ticks were left out of the settings kept at restart."""

    def test_both_are_settings(self):
        for key in ("stall_prices", "hover_prices"):
            self.assertIs(A.GLOBAL_DEFAULTS[key], True)

    def test_off_stays_off(self):
        kept = A._checked({"stall_prices": False, "hover_prices": False}, A.GLOBAL_DEFAULTS)
        self.assertEqual((kept["stall_prices"], kept["hover_prices"]), (False, False))


class RunLogOutsideARun(unittest.TestCase):
    def tracker(self, zone):
        read = []
        client = types.SimpleNamespace(name="Hero", pid=1, label=lambda: "Hero", reads=types.SimpleNamespace(
            zone=lambda: zone, inventory=lambda: read.append("bag") or {0: (1, 1)}))
        app = types.SimpleNamespace(runs=None, market=None, zone_names=None)
        ov = types.SimpleNamespace(client=client, settings=lambda: {"run_log": True}, app=app, dungeon_guide=None)
        r = RU.RunOverlay.__new__(RU.RunOverlay)
        r.overlay, r.app, r.run, r.read_at = ov, app, None, -1e9
        return r, read

    def test_only_the_zone_outside_the_dungeons(self):
        r, read = self.tracker(10101)
        with mock.patch.object(RU.world, "bag", side_effect=lambda c: read.append("bag") or {0: (1, 1)}), \
                mock.patch.object(RU.world, "xp", side_effect=lambda c: read.append("xp")):
            r.tick()
        self.assertEqual(read, [])
        self.assertIsNone(r.run)

    def test_the_bag_in_a_dungeon(self):
        r, read = self.tracker(Z.DUNGEON_FROM * 10000 + 101)
        with mock.patch.object(RU.world, "bag", side_effect=lambda c: read.append("bag") or {0: (1, 1)}), \
                mock.patch.object(RU.world, "xp", side_effect=lambda c: None):
            r.tick()
        self.assertEqual(read, ["bag"])
        self.assertIsNotNone(r.run)


class PartyDownWithoutFrames(unittest.TestCase):
    def watch(self, **switches):
        s = {"down_pulse": True, "down_banner": True, "down_sound": True}
        s.update(switches)
        ov = types.SimpleNamespace(settings=lambda: s, party=types.SimpleNamespace(enabled=lambda: False),
                                   client=types.SimpleNamespace(label=lambda: "Hero"))
        d = PD.PartyDown(ov)
        d.feed = lambda members: self.fed.append(members)
        self.fed = []
        return d

    def test_the_pulse_alone_reads_nothing(self):
        with mock.patch("imagine_overlay.world.party", return_value=[]):
            self.watch(down_banner=False, down_sound=False).tick()
        self.assertEqual(self.fed, [])

    def test_the_banner_does(self):
        with mock.patch("imagine_overlay.world.party", return_value=[]):
            self.watch(down_sound=False).tick()
        self.assertEqual(self.fed, [[]])


class DigitalizeSearch(unittest.TestCase):
    def test_not_looked_for_until_a_demon_is_pointed_at(self):
        started = []
        gui = types.SimpleNamespace(hovered=lambda: None)
        client = types.SimpleNamespace(pid=7, mem=None, hwnd=1, label=lambda: "Hero", gui=gui)
        overlay = types.SimpleNamespace(app=types.SimpleNamespace(settings={"digi_info": True}, root=None),
                                        client=client)
        box = DG.DigiInfo(overlay)
        box.levels = types.SimpleNamespace(start=lambda: started.append(1), get=lambda now=None: started.append(1))
        box.hide = lambda: None
        box.tick()
        self.assertEqual(started, [])


class DepositoryOnReentry(unittest.TestCase):
    def used(self, app=None, char=None):
        g = {"bazaar_price_check": False, "depository_price_check": False, "hover_prices": False,
             "lookup_point_own": False}
        g.update(app or {})
        o = types.SimpleNamespace(app=types.SimpleNamespace(settings=g), settings=lambda: char or {})
        return OV.BuffOverlay.depository_used(o)

    def test_nothing_uses_it(self):
        self.assertFalse(self.used())

    def test_each_user(self):
        for key in ("bazaar_price_check", "depository_price_check", "hover_prices", "lookup_point_own"):
            self.assertTrue(self.used({key: True}), key)
        self.assertTrue(self.used(char={"gear_sets": [{"name": "Boss"}]}))

    def test_not_looked_for_when_unused(self):
        looked = []
        post = types.SimpleNamespace(check_reentry=lambda: looked.append("reentry"),
                                     look_again=lambda: looked.append("look"), found_yours=lambda: False)
        o = types.SimpleNamespace(boot_reads={"buffs", "target", "party", "gear"}, reentered=True,
                                  client=types.SimpleNamespace(_table={1: "x"}, prices=types.SimpleNamespace(post=post),
                                                               label=lambda: "Hero"),
                                  durability=types.SimpleNamespace(enabled=lambda: False, waiting=False),
                                  depository_used=lambda: False)
        self.assertEqual(OV.BuffOverlay._boot_missing(o), "")
        self.assertEqual(looked, [])


class WhileAllOverlaysAreHidden(unittest.TestCase):
    def app(self, hidden, callout_sounds=True):
        looked = []
        client = types.SimpleNamespace(name="Hero", buffs=object(), game=object(), label=lambda: "Hero")
        a = types.SimpleNamespace(closing=False, clients={1: client}, allowed=lambda n: True,
                                  settings={"overlays_on": not hidden, "callouts_on": True,
                                            "callout_sounds": callout_sounds, "callouts": [{"on": True}]},
                                  char_settings=lambda n: {"recap_enabled": True},
                                  root=types.SimpleNamespace(after=lambda ms, f: None),
                                  casts=types.SimpleNamespace(book=types.SimpleNamespace(load=lambda d: None),
                                                              learned=None),
                                  icons=None,
                                  callouts=types.SimpleNamespace(look=lambda *a, **k: looked.append("callouts") or [],
                                                                 names_ready=lambda c: True, cost=0))
        a.overlays_hidden = lambda: A.App.overlays_hidden(a)
        a._seen_lately_open = lambda: False
        client.death_recorder = types.SimpleNamespace(recap=None, look=lambda c, b, now: looked.append("recap"))
        return a, looked

    def test_no_recap_reads(self):
        a, looked = self.app(hidden=True)
        A.App._recap_look(a, 0.0)
        self.assertEqual(looked, [])
        a, looked = self.app(hidden=False)
        A.App._recap_look(a, 0.0)
        self.assertEqual(looked, ["recap"])

    def test_the_recap_goes_by_its_own_plugin(self):
        from imagine_overlay import plugins as PG
        for on, reads in ((["alerts"], []), (["recap"], ["recap"])):
            a, looked = self.app(hidden=False)
            a.settings.update({PG.CHOSEN: True, PG.ON: on, PG.KNOWN: list(PG.LATER)})
            A.App._recap_look(a, 0.0)
            self.assertEqual(looked, reads, on)

    def test_both_in_one_tick(self):
        a, looked = self.app(hidden=False)
        again = []
        a.root.after = lambda ms, f: again.append(ms)
        a._enemies_tick = None
        a._callouts_look, a._recap_look = (lambda now: A.App._callouts_look(a, now)), (lambda now: A.App._recap_look(a, now))
        A.App._enemies_tick(a)
        self.assertEqual(looked, ["callouts", "recap"])
        self.assertEqual(again, [A.ENEMIES_MS])

    def test_callouts_only_for_their_sounds(self):
        a, looked = self.app(hidden=True, callout_sounds=False)
        A.App._callouts_look(a, 0.0)
        self.assertEqual(looked, [])
        a, looked = self.app(hidden=True, callout_sounds=True)
        A.App._callouts_look(a, 0.0)
        self.assertEqual(looked, ["callouts"])


if __name__ == "__main__":
    unittest.main()

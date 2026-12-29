"""Features that are switched off, or not used, don't read the game in the background."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import types
import unittest
from unittest import mock

from imagine_overlay import app as A, digitalize as DG, party_down as PD, runs as RU, world, zones as Z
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


class PartyDownNeedsThePartyOverlay(unittest.TestCase):
    """The party frames alone feed it: with "Enable the Party Overlay" off, no death is announced."""

    def deaths(self, enabled):
        """[(banner titles), (sounds)] after a party member died, with the Party Overlay on or off."""
        from imagine_overlay.overlays import frames as FR
        s = {"down_pulse": True, "down_banner": True, "down_sound": True, "party_enabled": enabled, "party_beside": False}
        titles, played, reads = [], [], []
        reads_zone = types.SimpleNamespace(zone=lambda: 10101)
        ov = types.SimpleNamespace(settings=lambda: s, sounds_allowed=lambda: True,
                                   client=types.SimpleNamespace(label=lambda: "Hero", reads=reads_zone),
                                   callouts=types.SimpleNamespace(add=lambda a: titles.append(a.title)))
        ov.party_down = PD.PartyDown(ov)
        frame = FR.PartyFrames.__new__(FR.PartyFrames)
        frame.overlay, frame.members, frame.rows, frame.settings = ov, [], [], lambda: s
        dead = world.Unit(2, "Friend", hp=0, max_hp=100, record=0x200)
        clock = [100.0]
        with mock.patch.object(world, "party", side_effect=lambda c: reads.append(1) or [dead]), \
                mock.patch.object(PD.time, "monotonic", lambda: clock[0]), \
                mock.patch.object(PD.sounds, "play", lambda kind, *a, **k: played.append(kind)):
            for _ in range(12):
                frame.read()
                clock[0] += 1.0
        return titles, played, len(reads)

    def test_off_announces_nothing_and_reads_nothing(self):
        self.assertEqual(self.deaths(False), ([], [], 0))

    def test_on_announces_once(self):
        titles, played, reads = self.deaths(True)
        self.assertEqual((titles, played), (["Friend is down"], ["down"]))
        self.assertEqual(reads, 12)

    def test_nothing_else_reads_the_party_for_it(self):
        self.assertFalse(hasattr(PD.PartyDown, "tick"))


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
        a._rooms_look = lambda now: looked.append("rooms")
        A.App._enemies_tick(a)
        self.assertEqual(looked, ["callouts", "recap", "rooms"])
        self.assertEqual(again, [A.ENEMIES_MS])

    def test_no_room_is_read_while_the_overlays_are_hidden(self):
        for hidden in (True, False):
            a, _ = self.app(hidden=hidden)
            with mock.patch.object(A.ROOMS, "here") as here:
                a.callouts.names_ready = lambda client: True
                A.App._rooms_look(a, 0.0)
            self.assertEqual(here.called, not hidden)

    def test_callouts_only_for_their_sounds(self):
        a, looked = self.app(hidden=True, callout_sounds=False)
        A.App._callouts_look(a, 0.0)
        self.assertEqual(looked, [])
        a, looked = self.app(hidden=True, callout_sounds=True)
        A.App._callouts_look(a, 0.0)
        self.assertEqual(looked, ["callouts"])


if __name__ == "__main__":
    unittest.main()

"""Party member down, supplies running low, the run log and the Fusion Helper."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import os
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from imagine_overlay import fusion as FU, i18n as L, party_down as PD, runs as RU, supplies as SU, zones as Z
from imagine_overlay.world import Unit


class Banner:
    def __init__(self):
        self.alerts = []

    def add(self, alert):
        self.alerts.append(alert)


def overlay(settings=None, zone=10101):
    s = {"down_pulse": True, "down_banner": True, "down_sound": True, "down_demons": False,
         "down_dungeon_only": False}
    s.update(settings or {})
    client = types.SimpleNamespace(label=lambda: "Hero", name="Hero",
                                   reads=types.SimpleNamespace(zone=lambda: zone))
    return types.SimpleNamespace(settings=lambda: s, client=client, callouts=Banner(), sounds_allowed=lambda: True,
                                 party=types.SimpleNamespace(enabled=lambda: True))


def settled(d, now=0.0):
    """`d` past the start's settling (its zone read once, SETTLE seconds ago)."""
    d.feed([], now=now - PD.SETTLE - 1)
    return d


def dies(d, members, now=100.0):
    """Feed `members` (one of them at 0 HP) for CONFIRM seconds: [(unit)] newly down."""
    return d.feed(members, now=now) + d.feed(members, now=now + PD.CONFIRM)


class PartyDown(unittest.TestCase):
    def setUp(self):
        self.played = []
        real = PD.sounds.play
        PD.sounds.play = lambda kind, *a, **k: self.played.append(kind)
        self.addCleanup(setattr, PD.sounds, "play", real)

    def members(self, hp=100, demon_hp=50):
        demon = Unit(11, "Pixie", hp=demon_hp, max_hp=50, record=0x110)
        return [Unit(1, "Ally", hp=300, max_hp=300, record=0x100),
                Unit(2, "Friend", hp=hp, max_hp=100, demon=demon, record=0x200)]

    def test_down_is_hp_0_with_a_maximum(self):
        self.assertTrue(PD.is_down(Unit(1, "a", hp=0, max_hp=10, record=1)))
        self.assertFalse(PD.is_down(Unit(1, "a", hp=0, max_hp=0, record=1)))    # (offline: nothing known)
        self.assertFalse(PD.is_down(Unit(1, "a", hp=None, max_hp=10, record=1)))
        self.assertFalse(PD.is_down(Unit(1, "a", hp=5, max_hp=10, record=1)))
        # the party list's numbers alone (loading, in another zone, out of reach): not known
        self.assertFalse(PD.is_down(Unit(1, "a", hp=0, max_hp=10)))

    def test_told_once_per_death(self):
        ov = overlay()
        d = settled(PD.PartyDown(ov))
        self.assertEqual(d.feed(self.members(), now=10), [])
        self.assertEqual(d.feed(self.members(hp=0), now=11), [])         # 0 HP just now: not yet
        self.assertEqual([u.name for u in d.feed(self.members(hp=0), now=11 + PD.CONFIRM)], ["Friend"])
        self.assertEqual(d.feed(self.members(hp=0), now=13), [])         # still down: not again
        self.assertEqual((len(ov.callouts.alerts), self.played), (1, ["down"]))
        self.assertTrue(ov.callouts.alerts[0].rule["always"])            # (shows with the callouts off)
        self.assertEqual(ov.callouts.alerts[0].title, "Friend is down")
        self.assertTrue(d.pulsing(self.members()[1]))
        d.feed(self.members(hp=40), now=14)                              # revived
        self.assertFalse(d.pulsing(self.members()[1]))
        dies(d, self.members(hp=0), now=15)                              # died again: told again
        self.assertEqual(len(ov.callouts.alerts), 2)

    def test_the_banner_in_the_other_languages(self):
        """As it is drawn (in capitals), with a name the app doesn't know: once it was English in every language."""
        from imagine_overlay.overlays.callout_banner import CalloutBanner
        self.addCleanup(L.use, "en")
        for lang, known, unknown in (("en", "KAEDE IS DOWN", "A PARTY MEMBER IS DOWN"),
                                     ("es", "KAEDE HA CAÍDO", "UN MIEMBRO DEL GRUPO HA CAÍDO"),
                                     ("pt", "KAEDE ESTÁ ABATIDO", "UM MEMBRO DO GRUPO ESTÁ ABATIDO")):
            L.use(lang)
            for name, text in (("Kaede", known), (None, unknown)):
                ov = overlay()
                dies(settled(PD.PartyDown(ov)), [Unit(2, name, hp=0, max_hp=100, record=0x200)])
                self.assertEqual(L.tr(CalloutBanner._title(None, ov.callouts.alerts[0])), text)

    def test_a_blip_of_0_isnt_a_death(self):
        d = settled(PD.PartyDown(overlay()))
        self.assertEqual(d.feed(self.members(hp=0), now=10), [])
        self.assertEqual(d.feed(self.members(hp=80), now=10.5), [])      # (a read as they loaded)
        self.assertEqual(d.feed(self.members(hp=0), now=11), [])         # 0 again: counted anew
        self.assertFalse(d.pulsing(self.members()[1]))

    def test_the_party_lists_numbers_alone_arent_a_death(self):
        d = settled(PD.PartyDown(overlay()))
        far = [Unit(2, "Friend", hp=0, max_hp=100)]                      # (no record: loading, elsewhere)
        self.assertEqual(dies(d, far) + dies(d, far, now=200), [])

    def test_nobody_told_about_while_the_zone_settles(self):
        zone = {"now": 10101}
        ov = overlay()
        ov.client.reads.zone = lambda: zone["now"]
        d = settled(PD.PartyDown(ov), now=10)
        zone["now"] = Z.DUNGEON_FROM * 10000 + 101                       # into a dungeon
        self.assertEqual(dies(d, self.members(hp=0), now=10), [])        # (still loading in)
        self.assertEqual(d.feed(self.members(hp=0), now=12), [])
        self.assertFalse(d.pulsing(self.members()[1]))
        # still down once it has settled: told then
        self.assertEqual([u.name for u in d.feed(self.members(hp=0), now=10 + PD.SETTLE)], ["Friend"])

    def test_a_loading_screen_settles_too(self):
        zone = {"now": 10101}
        ov = overlay()
        ov.client.reads.zone = lambda: zone["now"]
        d = settled(PD.PartyDown(ov), now=10)
        zone["now"] = None                                               # (zone not read: loading)
        self.assertEqual(dies(d, self.members(hp=0), now=10), [])
        zone["now"] = 10101                                              # back in the same zone
        self.assertEqual(d.feed(self.members(hp=0), now=12), [])
        self.assertEqual(len(d.feed(self.members(hp=0), now=12 + PD.SETTLE)), 1)

    def test_demons_only_when_asked(self):
        d = settled(PD.PartyDown(overlay()))
        self.assertEqual(dies(d, self.members(demon_hp=0)), [])
        d = settled(PD.PartyDown(overlay({"down_demons": True})))
        self.assertEqual([u.name for u in dies(d, self.members(demon_hp=0))], ["Pixie"])

    def test_only_in_a_dungeon(self):
        d = settled(PD.PartyDown(overlay({"down_dungeon_only": True}, zone=10101)))
        self.assertEqual(dies(d, self.members(hp=0)), [])
        d = settled(PD.PartyDown(overlay({"down_dungeon_only": True}, zone=Z.DUNGEON_FROM * 10000 + 101)))
        self.assertEqual(len(dies(d, self.members(hp=0))), 1)

    def test_switched_off(self):
        ov = overlay({"down_banner": False, "down_sound": False, "down_pulse": False})
        d = settled(PD.PartyDown(ov))
        dies(d, self.members(hp=0))
        self.assertEqual((ov.callouts.alerts, self.played, d.pulsing(self.members()[1])), ([], [], False))

    def test_the_banner_shows_its_own_with_the_callouts_off(self):
        from imagine_overlay.overlays.callout_banner import CalloutBanner
        b = CalloutBanner.__new__(CalloutBanner)
        b.app = types.SimpleNamespace(settings={"callouts_on": False})
        b.alerts = []
        self.assertFalse(b.enabled())
        b.alerts = [types.SimpleNamespace(rule={"always": True})]
        self.assertTrue(b.enabled())


def fresh_bag_reads(test):
    """Every read of the bag made anew (these tests change the bag between reads at once)."""
    from imagine_overlay import world
    real = world.BAG_SHARED
    world.BAG_SHARED = 0
    test.addCleanup(setattr, world, "BAG_SHARED", real)


class Supplies(unittest.TestCase):
    def setUp(self):
        fresh_bag_reads(self)

    def test_counted_over_the_stacks(self):
        self.assertEqual(SU.counts({0: (339, 3), 4: (339, 2), 7: (106, 1)}), {339: 5, 106: 1})

    def test_short(self):
        supplies = [{"item": 339, "name": "Repair Kit", "want": 10}, {"item": 106, "name": "Revival Beads", "want": 1},
                    {"item": 62, "name": "Soma Drop", "want": 0}]
        self.assertEqual([(e["item"], n) for e, n in SU.short_of(supplies, {339: 3, 106: 1})], [(339, 3)])

    def badge(self, held, zone):
        s = {"supplies": [{"item": 339, "name": "Repair Kit", "want": 10}], "supplies_badge": True,
             "supplies_banner": True, "supplies_sound": True}
        b = SU.SupplyBadge.__new__(SU.SupplyBadge)
        state = {"held": held, "zone": zone}
        client = types.SimpleNamespace(label=lambda: "Hero", reads=types.SimpleNamespace(
            inventory=lambda: state["held"], zone=lambda: state["zone"]))
        b.overlay = types.SimpleNamespace(client=client, callouts=Banner(), sounds_allowed=lambda: True,
                                          settings=lambda: s)
        b.app = types.SimpleNamespace()
        b.have, b.read_at, b.short, b.zone_area = None, -1e9, [], None
        return b, state

    def test_a_chime_when_one_gets_low_and_a_banner_going_in(self):
        played = []
        real = SU.sounds.play
        SU.sounds.play = lambda kind, *a, **k: played.append(kind)
        self.addCleanup(setattr, SU.sounds, "play", real)
        b, state = self.badge({0: (339, 12)}, 10101)
        b.read()
        self.assertEqual((b.short, played), ([], []))
        state["held"] = {0: (339, 4)}
        b.read_at = -1e9
        b.read()
        self.assertEqual(([n for _, n in b.short], played), ([4], ["low"]))
        state["zone"] = Z.DUNGEON_FROM * 10000 + 101                     # into a dungeon, short
        b.read_at = -1e9
        b.read()
        self.assertEqual([a.title for a in b.overlay.callouts.alerts], ["Low on supplies"])
        b.read_at = -1e9
        b.read()                                                        # still inside: no second banner
        self.assertEqual(len(b.overlay.callouts.alerts), 1)


class Market:
    def ready(self):
        return True

    def item(self, item):
        return types.SimpleNamespace(usual=lambda: ({1: 1000, 2: 50}.get(item), "median"))


class Runs(unittest.TestCase):
    def setUp(self):
        fresh_bag_reads(self)

    def test_what_came_in_counts(self):
        run = RU.Run("Hero", "Abaddon", {1: 2, RU.MACCA: 100, 5: 3}, (97, 10, 100), now=0)
        run.feed({1: 5, RU.MACCA: 600, RU.MACCA_NOTE: 1, 5: 1}, (97, 30, 100))       # a potion used: not loot
        run.feed({1: 5, 2: 4, RU.MACCA: 600, RU.MACCA_NOTE: 1, 5: 2}, (97, 40, 100))
        self.assertEqual(run.items, {1: 3, 2: 4, 5: 1})
        self.assertEqual(run.macca, 500 + RU.NOTE_WORTH)
        self.assertAlmostEqual(run.xp, 0.30)
        rec = run.record(Market(), now=600)
        self.assertEqual((rec["loot"], rec["seconds"], rec["items"]["2"]), (3 * 1000 + 4 * 50, 600, 4))

    def test_xp_over_a_level_up(self):
        run = RU.Run("Hero", "x", {}, (96, 90, 100), now=0)
        run.feed({}, (97, 20, 400))
        self.assertAlmostEqual(run.xp, 0.15)            # 10 % of 96 left, then 5 % of 97

    def test_a_short_empty_run_isnt_kept(self):
        run = RU.Run("Hero", "x", {}, None, now=time.time())
        self.assertFalse(run.worth_keeping())
        run.items = {1: 1}
        self.assertTrue(run.worth_keeping())

    def test_the_log_keeps_the_newest(self):
        path = os.path.join(tempfile.mkdtemp(), "runs.json")
        log = RU.Log(path)
        for i in range(RU.KEEP + 5):
            log.add({"who": "Hero" if i % 2 else "Alt", "where": str(i)})
        self.assertEqual(len(log.runs), RU.KEEP)
        self.assertEqual(log.runs[0]["where"], str(RU.KEEP + 4))
        self.assertEqual(len(RU.Log(path).runs), RU.KEEP)               # (kept on disk)
        self.assertTrue(all(r["who"] == "Hero" for r in log.of("Hero")))

    def tracker(self):
        state = {"zone": 10101, "held": {0: (1, 1)}}
        client = types.SimpleNamespace(name="Hero", pid=1, label=lambda: "Hero", reads=types.SimpleNamespace(
            zone=lambda: state["zone"], inventory=lambda: state["held"]))
        added = []
        app = types.SimpleNamespace(runs=types.SimpleNamespace(add=added.append), market=Market(), zone_names=None)
        ov = types.SimpleNamespace(client=client, settings=lambda: {"run_log": True, "run_summary": False},
                                   app=app, dungeon_guide=None)
        r = RU.RunOverlay.__new__(RU.RunOverlay)
        r.overlay, r.app, r.run, r.read_at = ov, app, None, -1e9
        real = RU.world.xp
        RU.world.xp = lambda c: (97, 1, 100)
        self.addCleanup(setattr, RU.world, "xp", real)
        return r, state, added

    def step(self, r):
        r.read_at = -1e9
        r.tick()

    def test_a_run_from_going_in_to_being_out_for_a_while(self):
        r, state, added = self.tracker()
        self.step(r)
        self.assertIsNone(r.run)                        # (not in a dungeon)
        state["zone"] = Z.DUNGEON_FROM * 10000 + 101
        self.step(r)
        self.assertIsNotNone(r.run)
        r.run.started -= 300                            # (5 minutes in)
        state["held"] = {0: (1, 1), 1: (2, 3)}
        self.step(r)
        state["zone"] = 10101                           # out (a death, say): still the same run
        self.step(r)
        self.assertIsNotNone(r.run)
        r.run.out_since -= RU.RUN_GAP
        self.step(r)
        self.assertIsNone(r.run)
        self.assertEqual([(a["items"], a["loot"]) for a in added], [({"2": 3}, 150)])

    def boss_runs(self, times, gap=12, inside=38):
        """The tracker after `times` entries of `inside` seconds, `gap` seconds apart (it is out at the end)."""
        r, state, added = self.tracker()
        clock = types.SimpleNamespace(now=1000.0)
        fake = types.SimpleNamespace(time=lambda: clock.now, monotonic=lambda: clock.now)
        patch = mock.patch.object(RU, "time", fake)
        patch.start()
        self.addCleanup(patch.stop)
        r.read_at = -1e9
        for _ in range(times):
            for state["zone"], seconds in ((Z.DUNGEON_FROM * 10000 + 101, inside), (10101, gap)):
                until = clock.now + seconds
                while clock.now < until:
                    r.tick()
                    clock.now += 1
        return r, state, added, clock

    def test_a_boss_fought_over_and_over_says_how_often_and_how_long(self):
        r, state, added, clock = self.boss_runs(20)
        self.assertEqual((r.run.entries, round(r.run.each())), (20, 38))
        clock.now += RU.RUN_GAP
        r.tick()
        self.assertIsNone(r.run)
        self.assertEqual([(a["entries"], a["each"]) for a in added], [(20, 38)])       # (still one run)
        self.assertEqual(RU.entries_text(added[0]["entries"], added[0]["each"]), "20 entries, 38 s each")

    def test_the_entry_that_is_going_on_isnt_in_the_average(self):
        r, state, added, clock = self.boss_runs(2)
        state["zone"] = Z.DUNGEON_FROM * 10000 + 101
        clock.now += 2
        r.tick()
        clock.now += 4
        self.assertEqual((r.run.entries, round(r.run.each())), (3, 38))
        record = r.finish()                             # (Finish Run Now, in the dungeon)
        self.assertEqual((record["entries"], record["each"]), (3, 38))

    def test_a_run_with_one_entry_says_nothing_of_it(self):
        r, state, added, clock = self.boss_runs(1)
        clock.now += RU.RUN_GAP
        r.tick()
        self.assertNotIn("entries", added[0])
        self.assertEqual([RU.entries_text(*a) for a in ((None, None), (1, 38), (2, None))], ["", "", ""])

    def test_how_long_an_entry_took(self):
        self.assertEqual([RU.entries_text(3, s) for s in (38, 59.6, 226, 3900)],
                         ["3 entries, 38 s each", "3 entries, 1 min each", "3 entries, 3 min 46 s each",
                          "3 entries, 1 h 5 min each"])

    def test_in_the_other_languages(self):
        self.addCleanup(L.use, "en")
        for lang, text in (("es", "20 entradas, 38 s cada una"), ("pt", "20 entradas, 38 s cada uma")):
            L.use(lang)
            self.assertEqual(L.tr("20 entries, 38 s each"), text)

    def test_started_by_hand(self):
        r, state, added = self.tracker()
        self.assertTrue(r.start())
        self.assertEqual(r.run.where, RU.FARMING)
        r.run.started -= 120
        self.step(r)                                    # (outside the dungeons: a hand-started run goes on)
        self.assertIsNotNone(r.run)
        r.finish()
        self.assertEqual(len(added), 1)

    def test_clock(self):
        self.assertEqual((RU.clock(65), RU.clock(3725)), ("1:05", "1:02:05"))


class Fusion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.eng = FU.engine()

    def demon(self, name):
        return next(d for d in self.eng.demons if d.name == name and not d.mitama_fused)

    def test_the_data_is_there(self):
        self.assertIsNotNone(self.eng)
        self.assertGreater(len(self.eng.demons), 1000)
        self.assertGreater(len(self.eng.pool), 100)

    def test_two_of_a_race_make_an_elemental(self):
        race = next(r for r in self.eng.ranges if self.eng.map_race(r, r) and len(self.eng.ranges[r]) > 1)
        a, b = [d for d in self.eng.pool if d.race == race][:2]
        result, how = self.eng.fuse(a, b)
        self.assertEqual(how, "elemental")
        self.assertEqual(result.race, FU.ELEMENTAL)

    def test_two_elementals_make_a_mitama(self):
        e = [self.eng.by_id[i] for i in self.eng.data["elementals"]]
        result, how = self.eng.fuse(e[0], e[1])
        self.assertEqual((how, result.race), ("mitama", FU.MITAMA))
        self.assertEqual(self.eng.fuse(e[0], e[0])[0], None)            # (two of the same: nothing)

    def test_every_recipe_makes_its_demon(self):
        target = self.demon("Cerberus")
        rec = self.eng.recipes(target)
        self.assertTrue(rec["two"])
        for a, b in rec["two"][:30]:
            self.assertEqual(self.eng.fuse(a, b, plugins=False)[0].id, target.id)

    def test_a_special_fusion(self):
        sp = next(s for s in self.eng.specials if not s["plugin"] and len(s["src"]) == 2 and not any(v for _, v in s["src"]))
        a, b = (self.eng.by_id[i] for i, _ in sp["src"])
        result, how = self.eng.fuse(a, b)
        self.assertEqual((result.id, how), (sp["result"], "special"))

    def test_a_mitama_fused_demon_cant_be_fused(self):
        m = next(d for d in self.eng.demons if d.mitama_fused)
        self.assertEqual(self.eng.fuse(m, self.eng.pool[0]), (None, ""))

    def test_your_pairs_at_their_levels(self):
        target = self.demon("Cerberus")
        a, b = self.eng.recipes(target)["two"][0]
        owned = [(a, a.lvl), (b, b.lvl), (self.eng.pool[5], 1)]
        mine = self.eng.yours(owned, target)
        self.assertTrue(any({x.id, y.id} == {a.id, b.id} for x, _, y, _, _, _ in mine))

    def test_search(self):
        found = self.eng.search("cerb")
        self.assertEqual(found[0].name, "Cerberus")
        self.assertEqual(len({d.name for d in found}), len(found))      # (one per name)
        self.assertEqual(self.eng.search(""), [])

    def test_your_comp(self):
        target = self.demon("Cerberus")
        client = types.SimpleNamespace(reads=types.SimpleNamespace(comp=lambda: {
            0: {"type": target.id, "level": 60}, 1: {"type": 999999, "level": 3}}))
        self.assertEqual([(d.id, lv) for d, lv in FU.owned_demons(client, self.eng)], [(target.id, 60)])


class Hotkeys(unittest.TestCase):
    def test_new_actions_are_offered(self):
        from imagine_overlay import hotkeys as HK
        keys, offered = HK.offer_new({}, list(HK.OFFERED_BEFORE))
        self.assertEqual((keys["run"][2], keys["fusion"][2]), ("Ctrl+R", "Ctrl+J"))


if __name__ == "__main__":
    unittest.main()

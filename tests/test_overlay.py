"""Tests for CLEAR-B Overlay. Run from the project folder:

    py -3.14 -m unittest discover -s tests -v

The bundle tests need IMAGINATION installed (they are skipped otherwise); none of the tests
need the game running.
"""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import importlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import tkinter as tk
import types
import unittest
from unittest import mock
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from imagine_overlay import storage, updater                       # noqa: E402
from imagine_overlay.buffs import bar as BAR, icons as IC, presets as P, sounds, status as B   # noqa: E402
from calm_game import setUpModule, tearDownModule  # noqa: F401  (no vendor open, the game in front)


def bundle_installed():
    try:
        importlib.import_module("imagine_overlay.bundle")
        return True
    except Exception:
        return False


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class BundleLoading(unittest.TestCase):
    def run_with(self, catalog, pyd_bytes):
        fake = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(fake, "resources", "bundles"))
            with open(os.path.join(fake, "resources", "bots.json"), "w") as f:
                json.dump(catalog, f)
            if pyd_bytes is not None:
                with open(os.path.join(fake, "resources", "bundles", "0" * 64 + ".pyd"), "wb") as f:
                    f.write(pyd_bytes)
            code = f"import sys; sys.path.insert(0, r'{ROOT}'); import imagine_overlay.bundle"
            return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                                  env=dict(os.environ, IMAGINATION_USER_DIRECTORY=fake))
        finally:
            shutil.rmtree(fake)

    def test_real_bundle_loads(self):
        from imagine_overlay import bundle
        self.assertEqual(bundle.bundle.API_VERSION, 1)

    def test_tampered_bundle_refused(self):
        p = self.run_with({"bundle": "0" * 64}, b"not the real bundle")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("does not match", p.stderr)

    def test_catalog_with_a_path_refused(self):
        p = self.run_with({"bundle": "..\\..\\evil"}, None)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("does not reference a valid bundle", p.stderr)


@unittest.skipUnless(bundle_installed(), "the app needs IMAGINATION's bundle")
class Settings(unittest.TestCase):
    def setUp(self):
        from imagine_overlay import app
        self.app = app
        self.dir = tempfile.mkdtemp()
        self.old = app.SETTINGS_PATH
        app.SETTINGS_PATH = os.path.join(self.dir, "settings.json")

    def tearDown(self):
        self.app.SETTINGS_PATH = self.old
        shutil.rmtree(self.dir)

    def test_numbers(self):
        cases = {"500k": 500000, "1.5m": 1500000, "1,234": 1234, "inf": 7, "nan": 7, "-5": 7,
                 "abc": 7, "1e400": 7, "99999999999999": 7}
        for text, expected in cases.items():
            self.assertEqual(self.app.number(text, 7), expected, text)

    def test_sizes_are_kept_in_range(self):
        from imagine_overlay import app as A
        self.assertEqual((A._clean("list_width", 100000), A._clean("bar_icon", 1), A._clean("party_text", 9)),
                         (600, 16, 9))

    def test_bad_values_fall_back(self):
        with open(self.app.SETTINGS_PATH, "w") as f:
            json.dump({"verbose_log": "x", "characters": {"A": {
                "buff_watch_you": [1, "x", -3, 1, 2], "sound_low": 5, "buff_position": [1, 2, 3],
                "max_macca": True}}}, f)
        s = self.app.load_settings()
        a = s["characters"]["A"]
        self.assertFalse(s["verbose_log"])
        self.assertEqual(a["buff_watch_you"], [1, 2])
        self.assertEqual((a["sound_low"], a["buff_position"], a["max_macca"]), ("", [], 500000))

    def test_broken_file_gives_defaults(self):
        with open(self.app.SETTINGS_PATH, "w") as f:
            f.write("{broken")
        self.assertEqual(self.app.load_settings()["characters"], {})


class Storage(unittest.TestCase):
    def test_atomic_write(self):
        d = tempfile.mkdtemp()
        try:
            target = os.path.join(d, "x.json")
            storage.atomic_write(target, "one")
            storage.atomic_write(target, "two")
            with open(target) as f:
                self.assertEqual(f.read(), "two")
            self.assertFalse(os.path.exists(target + ".tmp"))
        finally:
            shutil.rmtree(d)


class Sounds(unittest.TestCase):
    def test_only_local_wavs(self):
        self.assertTrue(sounds.check(r"\\server\share\a.wav"))
        self.assertIsNone(sounds.check(sounds.path("low")))
        self.assertIsNotNone(sounds.check(os.path.join(ROOT, "run.pyw")))


class Icons(unittest.TestCase):
    def test_damaged_and_oversized_files_are_skipped(self):
        root = tk.Tk()
        root.withdraw()
        d = tempfile.mkdtemp()
        try:
            bad, huge = os.path.join(d, "bad.tga"), os.path.join(d, "huge.tga")
            header = lambda w, h: bytes([0, 0, 2]) + bytes(9) + struct.pack("<HHBB", w, h, 32, 8)
            with open(bad, "wb") as f:
                f.write(header(17, 17) + b"\x01\x02")
            with open(huge, "wb") as f:
                f.write(header(60000, 60000))
            ic = IC.Icons(root)
            ic.files = {1: bad, 2: huge}
            self.assertIs(ic.get(1), ic.blank)
            self.assertIs(ic.get(2), ic.blank)
        finally:
            root.destroy()
            shutil.rmtree(d)


class Tracker(unittest.TestCase):
    def setUp(self):
        self.old = B.DURATIONS_PATH
        B.DURATIONS_PATH = os.path.join(tempfile.mkdtemp(), "durations.json")
        self.d = B.Durations()
        self.t = B.Tracker(self.d)
        self.table = {i: B.Status(i, f"S{i}", "", 0, 1) for i in (160, 600, 114)}

    def tearDown(self):
        B.DURATIONS_PATH = self.old

    def up(self, fx, left, watch=(160, 600)):
        return self.t.update(fx, left, list(watch), self.table, 300, 60)

    def test_learning_and_states(self):
        self.up({160: 1}, {160: 1800.0})
        self.assertNotIn(160, self.d.learned)                       # first read: maybe part way
        self.up({160: 1, 600: 1}, {160: 1799.5, 600: 43200.0})
        self.assertEqual(self.d.learned.get(600), 43200.0)          # put on: full length
        rows, _ = self.up({160: 1, 600: 1}, {160: 3600.0, 600: 43199.5})
        self.assertEqual(self.d.learned.get(160), 3600.0)           # refreshed
        rows, _ = self.up({160: 1, 600: 1}, {160: 1800.0, 600: 43000.0})
        self.assertAlmostEqual(next(r for r in rows if r.sid == 160).fraction, 0.5)
        rows, alerts = self.up({160: 1, 600: 1}, {160: 45.0, 600: 42999.0})
        self.assertEqual([k for k, _ in alerts], ["low"])
        rows, alerts = self.up({600: 1}, {600: 42998.0})
        self.assertEqual([k for k, _ in alerts], ["ended"])
        self.assertEqual(rows[0].state, "missing")

    def test_loading_screen_gap(self):
        self.up({160: 1, 600: 1}, {160: 1800.0, 600: 900.0})
        self.up({160: 1, 600: 1}, {160: 1799.5, 600: 899.5})
        for _ in range(B.EMPTY_READS_TO_BELIEVE - 1):
            rows, alerts = self.up({}, {})
            self.assertEqual(alerts, [])
        self.assertTrue(all(r.state != "missing" for r in rows))
        self.up({160: 1, 600: 1}, {160: 1797.0, 600: 897.0})
        self.assertNotIn(160, self.d.learned)

    def test_ticked_back_on_doesnt_alert(self):
        self.up({160: 1, 600: 1}, {160: 3599.0, 600: 1199.0})
        self.up({160: 1, 600: 1}, {160: 3598.5, 600: 1198.5}, watch=(160,))
        self.up({160: 1}, {160: 3598.0}, watch=(160,))
        _, alerts = self.up({160: 1}, {160: 3597.5}, watch=(160, 600))
        self.assertEqual(alerts, [])

    def test_time_text(self):
        self.assertEqual([B.time_text(s) for s in (48, 2003, 41640, 272278)],
                         ["0:48", "33:23", "11h 34m", "3d 3h"])


class Bundles(unittest.TestCase):
    def setUp(self):
        self.old = B.DURATIONS_PATH
        B.DURATIONS_PATH = os.path.join(tempfile.mkdtemp(), "durations.json")
        self.d = B.Durations()
        self.t = B.Tracker(self.d)
        self.table = B.add_bundles({i: B.Status(i, f"S{i}", "", 0, 1) for i in (71, 72, 73, 74, 81, 7012, 7013)})

    def tearDown(self):
        B.DURATIONS_PATH = self.old

    def up(self, left, watch):
        return {r.sid: r for r in self.t.update(dict.fromkeys(left, 1), left, watch, self.table, 300, 60)[0]}

    def test_all_kajas(self):
        rows = self.up({71: 900.0, 72: 800.0, 73: 700.0}, [P.KAJAS])
        self.assertEqual(rows[P.KAJAS].state, "missing")                  # Rakukaja is off
        rows = self.up({71: 899.0, 72: 799.0, 73: 699.0, 84: 30.0, 81: 950.0}, [P.KAJAS])
        self.assertEqual((rows[P.KAJAS].state, rows[P.KAJAS].left), ("critical", 30.0))  # -kajaon counts
        self.assertEqual(self.table[P.KAJAS].name, "Kajas (all 4)")

    def test_any_momentum_and_learned_bar(self):
        self.up({7013: 100.0}, [P.MOMENTUM])
        self.up({}, [P.MOMENTUM])
        rows = self.up({7012: 120.0}, [P.MOMENTUM])                       # put on: learned
        self.assertEqual(rows[P.MOMENTUM].state, "warn")             # under 5 minutes
        self.assertEqual(self.d.full(P.MOMENTUM), 120.0)
        rows = self.up({7012: 60.5}, [P.MOMENTUM])
        self.assertAlmostEqual(rows[P.MOMENTUM].fraction, 60.5 / 120)

    def test_cache_keeps_only_real_statuses(self):
        old = B.TABLE_CACHE
        B.TABLE_CACHE = os.path.join(tempfile.mkdtemp(), "table.json")
        try:
            B.save_table_cache(self.table)
            with open(B.TABLE_CACHE, encoding="utf-8") as f:
                self.assertTrue(all(row[0] < P.BUNDLE_BASE for row in json.load(f)))
            self.assertIn(P.KAJAS, B.load_table_cache())
        finally:
            B.TABLE_CACHE = old


class Classes(unittest.TestCase):
    def fresh(self):
        return {"buff_watch_you": [999], "buff_watch_partner": [], "buff_watch_party": [],
                "buff_watch_target": [], "buff_hidden_you": [],
                "buff_hidden_partner": [], "buffs_partner": False, "classes": [], "classes_demon": []}

    def test_conditions_and_demon(self):
        w = P.preset_watch(["magic_bullet"], [])
        self.assertNotIn(P.MOMENTUM, w["you"])
        w = P.preset_watch(["magic_bullet", "essence_of_magic"], [])
        self.assertEqual(w["you"].count(P.MOMENTUM), 1)
        self.assertIn(P.ARCANE_BURN, w["target"])
        self.assertIn(7245, w["target"])                               # enemy-only: Lifebreak
        w = P.preset_watch(["enhancement"], ["enhancement"])
        self.assertEqual(w["you"], w["partner"])
        self.assertEqual(P.preset_watch(["enhancement"], [])["partner"], [])

    def test_swapping_classes_keeps_hand_picked(self):
        s = self.fresh()
        P.apply_classes(s, ["sharpshooter", "sanguine_contract"], [])
        self.assertEqual(s["buff_watch_you"], [999, 7064])
        self.assertTrue(s["buffs_partner"] and 7027 in s["buff_watch_partner"])
        self.assertTrue(s["classes_asked"])
        P.apply_classes(s, ["berserker"], [])
        self.assertEqual(s["buff_watch_you"], [999, 7032, 7030, 7031, 7059, 7236])
        self.assertEqual(s["buff_watch_partner"], [])
        P.apply_classes(s, ["support_bullet", "ashes_and_dust"], [])
        self.assertIn(7042, s["buff_watch_party"])                     # Grit: party only
        self.assertIn(P.ASSAULT, s["buff_watch_you"])                  # self and party
        self.assertTrue(s["party_enabled"])
        P.apply_classes(s, ["berserker"], [])
        self.assertFalse(s["party_enabled"])                           # no support class
        P.apply_classes(s, [], [])
        self.assertEqual((s["buff_watch_party"], s["buff_watch_target"]), ([], []))

    def test_a_class_with_no_buffs(self):
        other = P.BY_KEY["other"]
        self.assertEqual(other.name, "Synther / SIer / Crafter / Other")
        self.assertEqual((other.you, other.partner, other.party, other.target), ((), (), (), ()))
        s = {"classes": ["vanguard"], "classes_demon": [], "party_enabled": False, "party_debuffs": False,
             "buff_watch_you": [7122, 7121, 999], "buff_watch_partner": [], "buff_watch_party": [],
             "buff_watch_target": []}
        P.apply_classes(s, ["vanguard"], [])
        P.apply_classes(s, ["other"], [])               # from a fighting class to this one
        self.assertEqual(s["classes"], ["other"])
        self.assertEqual(s["buff_watch_you"], [999])     # the class's buffs go, the hand-picked one stays
        self.assertFalse(s["party_enabled"])

    def test_every_preset_buff_exists(self):
        real = os.path.join(getattr(quiet, "REAL_DATA_DIR", ""), "status_table.json")
        with mock.patch.object(B, "TABLE_CACHE", real):      # (the game's table the app cached: read only)
            table = B.load_table_cache()
        if not table:
            self.skipTest("no status table cached on this computer")
        for c in P.CLASSES:
            for entry in c.you + c.partner + c.party + c.target:
                sid = entry[0] if isinstance(entry, tuple) else entry
                self.assertIn(sid, table, f"{c.name}: {sid}")


class RotationBar(unittest.TestCase):
    def test_which_buffs_go_on_the_bar(self):
        s = {"bar_enabled": True, "bar_max_seconds": 60, "buff_place": {"7": "list", "8": "bar"}}
        row = lambda sid, full: B.Row(sid, "x", None, full, "missing")
        self.assertTrue(BAR.on_bar(row(1, 30.0), s))
        self.assertFalse(BAR.on_bar(row(1, 1800.0), s))
        self.assertFalse(BAR.on_bar(row(1, None), s))          # not learned yet: the list
        self.assertFalse(BAR.on_bar(row(7, 30.0), s))          # by hand
        self.assertTrue(BAR.on_bar(row(8, 1800.0), s))
        self.assertTrue(BAR.on_bar(row(7064, None), s))         # a rotation buff: Hollow Point
        s["buff_place"]["7064"] = "list"
        self.assertFalse(BAR.on_bar(row(7064, None), s))
        s["bar_enabled"] = False
        self.assertFalse(BAR.on_bar(row(8, 30.0), s))

    def test_inactive_modes(self):
        from imagine_overlay.overlays.floating import shows_off
        s = {"off_you": "all", "off_bar": "none", "off_party": "chosen", "buff_show_off": [7]}
        self.assertEqual([shows_off(s, k, 7) for k in ("you", "bar", "party")], [True, False, True])
        self.assertFalse(shows_off(s, "party", 8))

    def test_seconds_text(self):
        self.assertEqual([BAR.seconds_text(v) for v in (2.34, 14.9, 75)], ["2.3", "14", "1:15"])


class Others(unittest.TestCase):
    def test_watched_states(self):
        from imagine_overlay.overlays.floating import watched_states
        states = watched_states({7013: 1, 7113: 1}, {7013: 12.0}, [P.MOMENTUM, 7113, 7024])
        self.assertEqual(states, [(P.MOMENTUM, 12.0, True), (7113, None, True), (7024, None, False)])

    def test_party_entry(self):
        from imagine_overlay import world

        class Mem:          # one party entry at 0x1000, its list at the party subsystem + 0x9C
            def __init__(self):
                rec = bytearray(world.MEMBER_SIZE)
                struct.pack_into("<I", rec, 0, 1001)
                rec[8:12] = b"Ally"
                struct.pack_into("<II", rec, 0x18, 4, 15)
                struct.pack_into("<4H", rec, 0x22, 300, 565, 100, 224)
                struct.pack_into("<II", rec, 0x38, 400002, 10084)
                struct.pack_into("<2H", rec, 0x40, 7651, 7651)
                self.data = {0x1000: bytes(rec), 0x500 + world.PARTY_LIST_AT: struct.pack("<II", 0x1000, 0x1050)}

            def read(self, at, size):
                for base, raw in self.data.items():
                    if base <= at and at + size <= base + len(raw):
                        return raw[at - base:at - base + size]
                raise OSError("unreadable")

        class Reads:
            def subsystem(self, n):
                return 0x500

            def entity_records(self, eid):
                raise KeyError(eid)            # far away: no entity record

        class Client:
            mem, reads = Mem(), Reads()

            def demon_name(self, t):
                return "Samael"

        [m] = world.party(Client())
        self.assertEqual((m.name, m.hp, m.max_hp, m.mp, m.max_mp, m.effects), ("Ally", 300, 565, 100, 224, None))
        self.assertEqual((m.demon.name, m.demon.hp), ("Samael", 7651))


class TargetDefaults(unittest.TestCase):
    def test_ailments_in_game_order(self):
        table = B.add_bundles({1: B.Status(1, "Stone", "", 0, 400), 5: B.Status(5, "Panic", "", 0, 403),
                               3: B.Status(3, "Sleep", "", 0, 401), 71: B.Status(71, "Tarukaja", "", 0, 210)})
        self.assertEqual(B.ailments(table), [1, 3, 5])

    def test_enemy_only_group(self):
        self.assertEqual(B.Status(281, "Makarakarn (Lucifuge)", "Enemy only.", 0, 0).group, "Enemy only")
        self.assertEqual(B.Status(7100, "Close-Range Guard Crushed", "", 0, 434).group, "Enemy only")
        self.assertEqual(B.Status(3, "Sleep", "Unable to move", 0, 401).group, "Ailments and debuffs")


class Rename(unittest.TestCase):
    def test_old_data_moves_to_the_new_folder(self):
        old_dirs = (storage.OLD_DATA_DIR, storage.DATA_DIR)
        base = tempfile.mkdtemp()
        storage.OLD_DATA_DIR, storage.DATA_DIR = os.path.join(base, "old"), os.path.join(base, "new")
        try:
            os.makedirs(os.path.join(storage.OLD_DATA_DIR, "sounds"))
            for name in ("settings.json", "durations.json"):
                open(os.path.join(storage.OLD_DATA_DIR, name), "w").write(name)
            os.makedirs(os.path.join(storage.DATA_DIR, "sounds"))      # e.g. chimes made already
            storage.move_old_data()
            self.assertEqual(open(os.path.join(storage.DATA_DIR, "settings.json")).read(), "settings.json")
            self.assertTrue(os.path.exists(os.path.join(storage.DATA_DIR, "durations.json")))
            open(os.path.join(storage.OLD_DATA_DIR, "settings.json"), "w").write("later")
            storage.move_old_data()                                     # once only
            self.assertEqual(open(os.path.join(storage.DATA_DIR, "settings.json")).read(), "settings.json")
        finally:
            storage.OLD_DATA_DIR, storage.DATA_DIR = old_dirs


class TrayIcon(unittest.TestCase):
    def test_tray_icon_appears_and_goes(self):
        from imagine_overlay.tray import Tray
        tray = Tray("CLEAR-B Overlay test")
        try:
            self.assertTrue(tray.hwnd)
            self.wait(lambda: tray.shown, 20)    # Windows took the icon (the logo's .ico), at the latest on a retry
            self.assertTrue(tray.shown)
        finally:
            tray.remove()
        self.assertFalse(tray.shown)

    @staticmethod
    def wait(true, seconds):
        until = time.monotonic() + seconds
        while not true() and time.monotonic() < until:
            time.sleep(0.01)

    def with_windows_saying(self, answer, then):
        """A tray icon while Windows answers `answer(message, how many before)`; `then(tray, messages)`."""
        from imagine_overlay import tray as T
        asked = []

        def notify(message, _data):
            asked.append(message)
            return answer(message, len(asked) - 1)
        with mock.patch.object(T, "shell32", types.SimpleNamespace(Shell_NotifyIconW=notify)), \
                mock.patch.object(T, "AGAIN_MS", 10), mock.patch.object(T, "AGAIN_MOST", 4):
            tray = T.Tray("CLEAR-B Overlay test")
            try:
                then(tray, asked)
            finally:
                tray.remove()
        return asked

    def test_tray_icon_is_tried_again_while_windows_is_busy(self):
        def then(tray, asked):
            self.wait(lambda: tray.shown, 5)
            self.assertTrue(tray.shown)
            time.sleep(0.1)
            self.assertEqual(asked, [0, 1, 0, 1, 0, 1, 0])       # (add, or is it there already?) and no more after it
        self.assertEqual(self.with_windows_saying(lambda message, n: n >= 6, then)[-1], 2)       # (removed at the end)

    def test_tray_icon_gives_up_after_a_while(self):
        def then(tray, asked):
            self.wait(lambda: len(asked) >= 10, 5)
            time.sleep(0.15)
            self.assertEqual((len(asked), tray.shown), (10, False))      # (the first try and 4 more)
        self.with_windows_saying(lambda message, n: False, then)

    def test_tray_icon_that_is_there_already_counts(self):
        def then(tray, asked):
            self.assertEqual((asked, tray.shown), ([0, 1], True))
        self.with_windows_saying(lambda message, n: message == 1, then)


class RepairKits(unittest.TestCase):
    def test_which_kit_comes_next(self):
        from imagine_overlay.repair import kits as K

        class Reads:
            def __init__(self, held):
                self.held = held

            def inventory(self):
                return self.held

        class G:
            def __init__(self, held):
                self.reads = Reads(held)

        both = G({3: (5595, 4), 7: (339, 14), 9: (338, 1)})
        self.assertEqual(K.next_kit(both, K.kit_order(False)), (7, 339))       # Repair Kits first
        hyper_only = G({3: (5595, 4), 9: (338, 1)})
        self.assertIsNone(K.next_kit(hyper_only, K.kit_order(False)))          # Hyper not allowed
        self.assertEqual(K.next_kit(hyper_only, K.kit_order(True)), (9, 338))
        self.assertEqual(K.kit_counts(both), {5595: 4, 339: 14, 338: 1})
        tools = G({2: (337, 3), 5: (5592, 2), 9: (338, 1)})          # plain Repair Tools count as kits
        self.assertEqual(K.next_kit(tools, K.kit_order(False)), (5, 5592))   # (the Non-Trade ones first)
        self.assertEqual(K.next_kit(G({2: (337, 3)}), K.kit_order(False)), (2, 337))
        self.assertEqual(K.kits_held(tools, False), 5)
        from imagine_overlay import safety
        self.assertTrue({337, 5592} <= safety.USABLE_ITEMS)


class Updater(unittest.TestCase):
    def test_versions(self):
        k = updater.version_key
        self.assertGreater(k("0.10.0"), k("0.7.0"))
        self.assertGreater(k("1.0.0"), k("1.0.0-beta.2"))
        self.assertGreater(k("1.0.0-beta.2"), k("1.0.0-beta.1"))
        self.assertEqual(k("v1.2.3"), k("1.2.3"))
        self.assertIsNone(k("latest"))
        self.assertTrue(updater.is_newer(updater.Release("99.0.0", "", "")))
        self.assertFalse(updater.is_newer(None))

    def test_only_github_over_https(self):
        for url in ("http://github.com/x", "https://example.com/x"):
            with self.assertRaises(updater.UpdateError):
                updater._open(url)

    def test_zip_slip_refused(self):
        d = tempfile.mkdtemp()
        try:
            z = os.path.join(d, "evil.zip")
            with zipfile.ZipFile(z, "w") as f:
                f.writestr("../outside.txt", "x")
            with self.assertRaises(updater.UpdateError):
                updater._extract(z, os.path.join(d, "new"))
            self.assertFalse(os.path.exists(os.path.join(d, "outside.txt")))
        finally:
            shutil.rmtree(d)

    def test_redirects_are_checked(self):
        h = updater._CheckedRedirects()
        req = updater.urllib.request.Request("https://github.com/x")
        with self.assertRaises(updater.UpdateError):
            h.redirect_request(req, None, 302, "Found", {}, "https://evil.example.com/update.zip")
        with self.assertRaises(updater.UpdateError):
            h.redirect_request(req, None, 302, "Found", {}, "http://objects.githubusercontent.com/x")
        self.assertIsNotNone(h.redirect_request(req, None, 302, "Found", {},
                                                "https://objects.githubusercontent.com/x"))

    def test_unpack_size_limit(self):
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "big.zip")
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("a.bin", b"\0" * 2_000_000)
        old, updater.MOST_UNPACKED = updater.MOST_UNPACKED, 1_000_000
        try:
            with self.assertRaises(updater.UpdateError):
                updater._extract(path, os.path.join(folder, "out"))
        finally:
            updater.MOST_UNPACKED = old

    def test_no_checksum_no_download(self):
        release = updater.Release("9.9.9", "", "", asset_url="https://github.com/x.zip")
        with self.assertRaises(updater.UpdateError):
            updater.download(release)


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class NeverDropOrSell(unittest.TestCase):
    """The program must never drag an item out of the inventory (drop it) or sell an item."""

    def setUp(self):
        from imagine_overlay import safety
        self.S = safety

    def test_game_actions_refused(self):
        S = self.S

        class Game:
            def __getattr__(self, name):
                return lambda *a, **k: name

        read_only, safe = S.ReadOnlyGame(Game()), S.SafeGame(Game())
        never = ("force_discard", "force_ask_discard", "_wait_item_dropped", "use_item", "_double_click",
                 "_click", "_click_slot", "_click_entity", "close_window", "talk", "choose",
                 "take_chest_slot", "collect", "summon_from_item", "force_item", "force_use")
        for name in never:
            for g in (read_only, safe):
                with self.assertRaises(S.Forbidden, msg=name):
                    getattr(g, name)
        for name in ("open_inventory", "_double_click_item", "begin_command", "_input"):
            with self.assertRaises(S.Forbidden, msg=name):
                getattr(read_only, name)
        self.assertEqual(read_only.character_effects(), "character_effects")
        self.assertEqual(safe.open_inventory(), "open_inventory")

    def test_only_repair_kits_are_used(self):
        S = self.S
        used = []

        class Reads:
            def inventory(self):
                return {1: (339, 3), 2: (1234, 1), 3: (5595, 1)}

        class Game:
            reads = Reads()

            def _double_click_item(self, slot):
                used.append(slot)

        g = S.SafeGame(Game())
        g._double_click_item(1)
        g._double_click_item(3)
        for slot in (2, 9):                       # another item; an empty slot
            with self.assertRaises(S.Forbidden):
                g._double_click_item(slot)
        self.assertEqual(used, [1, 3])

    def test_clicks_only_inside_repair_windows(self):
        S = self.S
        windows = {S.REPAIR_WINDOW: 100, S.INVENTORY_WINDOW: 200}
        kids = {100: [101], 101: [102], 200: [201]}

        class Reads:
            def children(self, o):
                return kids.get(o, [])

        class Game:
            reads = Reads()

        clicked = []

        class Inp:
            def click_control(self, c, what):
                clicked.append(c)

            def click_burst(self, c, n, what):
                clicked.append((c, n))

            def __getattr__(self, name):
                return lambda *a, **k: name

        shown, S.shown = S.shown, lambda g, n: windows.get(n)
        try:
            inp = S.SafeInput(Game(), Inp())
            inp.click_control(102, what="a repair cell", inside=S.REPAIR_WINDOW)
            inp.click_burst(102, 2, what="a double click", inside=S.REPAIR_WINDOW)
            with self.assertRaises(S.Forbidden):        # an inventory cell
                inp.click_control(201, what="x", inside=S.REPAIR_WINDOW)
            with self.assertRaises(S.Forbidden):        # the inventory window itself
                inp.click_control(201, what="x", inside=S.INVENTORY_WINDOW)
            with self.assertRaises(S.Forbidden):        # a window that isn't shown
                inp.click_control(102, what="x", inside=S.KIT_WINDOW)
            with self.assertRaises(S.Forbidden):
                inp.click_burst(102, 3, what="x", inside=S.REPAIR_WINDOW)
            for name in ("click_at", "click_ground", "click_ground_alt", "click_world", "click_paced",
                         "click_repeatedly", "hold_key", "press_key", "hover_control", "aim",
                         "_down_up", "_press_at", "_release", "_mouse"):
                with self.assertRaises(S.Forbidden, msg=name):
                    getattr(inp, name)
            self.assertEqual(inp.bring_to_front(), "bring_to_front")
        finally:
            S.shown = shown
        self.assertEqual(clicked, [102, (102, 2)])

    def test_the_code_names_no_drop_or_sell(self):
        """Only safety.py may even name these; every Game and Input is handed out wrapped."""
        import re
        never = re.compile(r"discard|item_dropped|\bsell|\bshop\b|click_at\b|click_ground|click_world|"
                           r"hold_key|press_key|_down_up|_press_at|click_repeatedly|click_paced")
        package = os.path.join(ROOT, "imagine_overlay")
        for folder, _, files in os.walk(package):
            for name in files:
                if not name.endswith(".py") or name == "safety.py":
                    continue
                path = os.path.join(folder, name)
                with open(path, encoding="utf-8") as f:
                    code = f.read()
                if name == "prices.py" and folder == package:
                    # The bazaar site's price file names its listings' "shop" and "seller" (the
                    # owner approved this, 2026-12-02): this module may say those two words, as
                    # quoted field names only, and must never touch the game.
                    self.assertIsNone(re.search(r"bundle|safety|Game\(|Input\(|\.reads\b|Memory\(|Gui\(", code), path)
                    code = code.replace('"shop"', '""').replace('"seller"', '""')
                self.assertIsNone(never.search(code), path)
                self.assertEqual(len(re.findall(r"G\.Game\(", code)),
                                 len(re.findall(r"S\.(?:SafeGame|ReadOnlyGame|MixGame|TeleportGame|EquipGame|TankGame|FixerGame|RestockGame)\(G\.Game\(", code)), path)
                self.assertEqual(len(re.findall(r"I\.Input\(", code)),
                                 len(re.findall(r"SafeInput\(g, g\._input or I\.Input\(", code)), path)


class SameNameBuffs(unittest.TestCase):
    def tearDown(self):
        B.merge_same_names({})               # leave no merged bundles to other tests

    def test_one_entry_per_name(self):
        table = B.add_bundles({
            5: B.Status(5, "Panic", "Confused.", 0, 403), 844: B.Status(844, "Panic", "Confused.", 0, 403),
            4: B.Status(4, "Charm", "Charmed.", 0, 402), 41: B.Status(41, "Charm", "Charmed, longer.", 0, 402),
            411: B.Status(411, "Ironclad", "", 0, 0), 423: B.Status(423, "Ironclad", "", 0, 0),
            3: B.Status(3, "Sleep", "", 0, 401)})
        panic, charm = P.MERGE_BASE + 5, P.MERGE_BASE + 4
        self.assertEqual(P.BUNDLES[panic].members, {5, 844})
        self.assertEqual((table[panic].name, table[panic].description), ("Panic", "Confused."))
        self.assertIn("2 versions", table[charm].description)
        self.assertEqual(table[panic].group, B.AILMENTS)
        self.assertNotIn(P.MERGE_BASE + 411, table)      # Ironclad (any version) covers it already
        self.assertNotIn(3, P.MERGED)
        self.assertEqual((P.canonical(844), P.canonical(3)), (panic, 3))
        s = {"buff_watch_target": [5, 844, 3], "buff_show_off": [41], "buff_place": {"844": "bar", "3": "list"}}
        self.assertTrue(P.merge_settings(s))
        self.assertEqual(s, {"buff_watch_target": [panic, 3], "buff_show_off": [charm],
                             "buff_place": {str(panic): "bar", "3": "list"}})
        self.assertFalse(P.merge_settings(s))

    def test_rotation_and_enemy_only_carry_over(self):
        table = B.add_bundles({7044: B.Status(7044, "High Noon", "", 0, 260),
                               7240: B.Status(7240, "High Noon", "", 0, 260),
                               7100: B.Status(7100, "Close-Range Guard Crushed", "", 0, 434),
                               9100: B.Status(9100, "Close-Range Guard Crushed", "", 0, 434)})
        self.assertTrue(P.in_rotation(P.MERGE_BASE + 7044))
        self.assertEqual(table[P.MERGE_BASE + 7100].group, B.ENEMY_ONLY)


class Debuffs(unittest.TestCase):
    def test_what_counts_as_a_debuff(self):
        d = lambda name, sort=0, desc="": B.is_debuff(B.Status(1, name, desc, 0, sort))
        self.assertTrue(d("Stone", 400))
        self.assertTrue(d("Arcane Burn", desc="Enemy only."))
        self.assertTrue(d("Attack Down"))
        self.assertTrue(d("Damage Taken Up"))
        self.assertFalse(d("Damage Taken Down"))
        self.assertFalse(d("Attack Up"))
        self.assertFalse(d("Cooldown Reset"))
        self.assertFalse(B.is_debuff(None))


class ShortBuffsAreSilent(unittest.TestCase):
    def test_a_minute_or_less_plays_no_sound(self):
        from imagine_overlay.buffs.overlay import silent
        s = {"bar_enabled": True, "bar_max_seconds": 30, "buff_place": {}}
        row = lambda full, sid=1: B.Row(sid, "x", 10.0, full, "critical")
        self.assertTrue(silent(row(45), s))          # past the bar's 30 s, still under a minute
        self.assertTrue(silent(row(20), s))          # on the bar
        self.assertFalse(silent(row(300), s))
        self.assertFalse(silent(row(None), s))
        self.assertTrue(silent(row(None, P.MOMENTUM), s))   # a rotation buff


class DebugReport(unittest.TestCase):
    def test_user_name_taken_out(self):
        from imagine_overlay import debug
        text = debug.scrub(r"C:\Users\SomeOne\AppData\Local\CLEAR-B Overlay\overlay.log and C:/Users/x y/z")
        self.assertNotIn("SomeOne", text)
        self.assertIn(r"C:\Users\<user>\AppData", text)

    def test_report_without_the_app(self):
        from imagine_overlay import debug
        folder = tempfile.mkdtemp()
        try:
            path = debug.save_report(error="Boom: a test", folder=folder)
            with zipfile.ZipFile(path) as z:
                self.assertIn("report.txt", z.namelist())
                self.assertIn("Boom: a test", z.read("report.txt").decode("utf-8"))
                self.assertNotIn("problem.txt", z.namelist())
        finally:
            shutil.rmtree(folder)

    def test_the_description_goes_in(self):
        from imagine_overlay import debug
        folder = tempfile.mkdtemp()
        try:
            path = debug.save_report(folder=folder, character="Hero",
                                     description=r"Buffs vanish. Log at C:\Users\SomeOne\x")
            with zipfile.ZipFile(path) as z:
                problem = z.read("problem.txt").decode("utf-8")
                report = z.read("report.txt").decode("utf-8")
            self.assertIn("Character: Character 1", problem)   # names are replaced (it may be posted publicly)
            self.assertIn("Buffs vanish.", problem)
            self.assertNotIn("SomeOne", problem)          # the Windows user name is taken out here too
            self.assertIn("About the character: Character 1", report)
            self.assertNotIn("Hero", problem + report)
        finally:
            shutil.rmtree(folder)


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class UnreadableStatusTable(unittest.TestCase):
    def test_saved_copy_stands_in_until_the_table_is_found(self):
        import time
        from imagine_overlay import app as A
        saved = {7006: B.Status(7006, "Accursed Ranger", "", 0, 0)}
        found_table = {7006: B.Status(7006, "Accursed Ranger", "", 0, 0), 101: B.Status(101, "Tetrakarn", "", 0, 0)}
        remembered = []

        class App:
            table = saved

            def remember_table(self, t):
                remembered.append(t)

        c = A.Client.__new__(A.Client)
        c.app, c.mem, c.name, c.pid = App(), None, "Someone", 1
        c._table, c._table_retry, c.table_error = None, 0.0, None
        c._table_search, c._table_found = False, None
        reads, searches = [], []

        def read(m, where=None):
            reads.append(where)
            if where is None:
                raise RuntimeError("the client's status table is not where expected")
            return found_table

        real = B.read_status_table, B.find_status_table, A.M.Memory
        B.read_status_table = read
        B.find_status_table = lambda pid, m: searches.append(pid) or (0x2101C020, 1779)
        A.M.Memory = lambda pid: None
        try:
            self.assertIs(c.status_table(), saved)          # not in the usual place: the saved copy
            self.assertIn("not where expected", c.table_error)
            for _ in range(100):                            # the search runs in the background
                if c._table_found:
                    break
                time.sleep(0.01)
            self.assertEqual(searches, [1])
            self.assertIs(c.status_table(), found_table)    # then the table where it was found
            self.assertEqual(reads, [None, (0x2101C020, 1779)])
            self.assertEqual(remembered, [found_table])     # and saved, for other clients
        finally:
            B.read_status_table, B.find_status_table, A.M.Memory = real

    def test_records_are_checked(self):
        import struct
        rec = lambda sid, name: struct.pack("<I", sid) + name.encode().ljust(36, bytes(1)) + bytes(B.RECORD_SIZE - 40)
        self.assertTrue(B.looks_like_records(rec(1, "Stone") + rec(3, "Sleep") + rec(4, "Bind"), 3))
        self.assertFalse(B.looks_like_records(rec(3, "Sleep") + rec(1, "Stone") + rec(4, "Bind"), 3))   # IDs rise
        self.assertFalse(B.looks_like_records(rec(1, "") + rec(3, "Sleep") + rec(4, "Bind"), 3))        # named
        self.assertFalse(B.looks_like_records(rec(1, "Stone"), 3))                                       # all there


class EnemyAffinities(unittest.TestCase):
    def test_record_slots_and_codes(self):
        from imagine_overlay import affinities as AF
        record = bytearray(1152)
        # Jack Frost, as the game's affinity table shows it
        resist = [10, 0, 0, 0, -30, -50, -100, 90, 0, 0, 0, 75, 90] + [0] * 10
        codes = [0] * 23
        codes[7] = 1002                                   # reflects Ice, 100%
        struct.pack_into("<23h", record, AF.RESIST_AT, *resist)
        struct.pack_into("<23h", record, AF.SPECIAL_AT, *codes)
        found = {a.name: a for a in AF.parse(bytes(record))}
        self.assertEqual((found["Fire"].damage, found["Spread"].damage, found["Slash"].damage), (200, 150, 90))
        self.assertEqual((found["Ice"].kind, found["Ice"].strength), (AF.REFLECT, 100))
        turned, weak = AF.summary(list(found.values()))
        self.assertEqual([a.name for a in turned], ["Ice"])
        self.assertEqual([a.name for a in weak], ["Fire", "Spread"])
        codes[10] = 251                                   # nulls Force, 25%
        struct.pack_into("<23h", record, AF.SPECIAL_AT, *codes)
        force = {a.name: a for a in AF.parse(bytes(record))}["Force"]
        self.assertEqual((force.kind, force.strength), (AF.NULL, 25))


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class Defaults(unittest.TestCase):
    def test_every_size_and_overlay_key_has_a_default(self):
        from imagine_overlay import app as A
        for key in list(A.SIZE_LIMITS) + list(A.NEW_CHARACTER_KEYS):
            self.assertIn(key, A.CHARACTER_DEFAULTS, key)


class Dashboard(unittest.TestCase):
    def test_the_picture_cut_out_of_the_information_window(self):
        import struct, zlib
        from imagine_overlay import portrait as PT
        W, H = 600, 700
        data = bytearray(W * H * 4)                       # all black (the backdrop), BGRA
        rect = (100, 50) + PT.INFO_SIZE
        vx, vy = rect[0] + PT.VIEW[0], rect[1] + PT.VIEW[1]
        def paint(x, y, w, h, bgr):
            for yy in range(y, y + h):
                for xx in range(x, x + w):
                    data[(yy * W + xx) * 4:(yy * W + xx) * 4 + 3] = bytes(bgr)
        paint(vx + 60, vy + 40, 60, 200, (200, 180, 160))     # the figure
        paint(vx + 80, vy + 100, 20, 20, (5, 5, 5))          # a black shirt inside it
        tx, ty = rect[0] + PT.VA_TAB[0], rect[1] + PT.VA_TAB[1]
        paint(tx, ty, PT.VA_TAB[2], PT.VA_TAB[3], (40, 120, 230))   # the tab drawn orange (BGR)
        shot = (W, H, bytes(data))
        self.assertTrue(PT.va_picked(shot, rect))
        paint(tx, ty, PT.VA_TAB[2], PT.VA_TAB[3], (180, 90, 30))    # blue: the other tab is picked
        self.assertFalse(PT.va_picked(shot := (W, H, bytes(data)), rect))
        image = PT.cut_out(shot, rect)
        w, h = struct.unpack(">II", image[16:24])
        self.assertEqual((w, h), PT.VIEW[2:])
        raw = zlib.decompress(image[image.index(b"IDAT") + 4:image.index(b"IEND") - 8])
        alpha = lambda x, y: raw[y * (w * 4 + 1) + 1 + x * 4 + 3]
        self.assertEqual(alpha(5, 5), 0)                  # backdrop: see-through
        self.assertEqual(alpha(70, 50), 255)              # the figure
        self.assertEqual(alpha(90, 110), 255)             # its black shirt stays


    def demon_shot(self, rect, at=(60, 40), tab=(40, 120, 230)):
        """A game window copy (BGRA, black) with a demon's Information window at `rect`: its
        Status tab drawn (orange: picked) and a 30x80 figure at `at` in its view."""
        from imagine_overlay import portrait as PT
        W, H = 700, 800
        data = bytearray(W * H * 4)
        def paint(x, y, w, h, bgr):
            for yy in range(y, y + h):
                for xx in range(x, x + w):
                    data[(yy * W + xx) * 4:(yy * W + xx) * 4 + 3] = bytes(bgr)
        paint(rect[0] + PT.STATUS_TAB[0], rect[1] + PT.STATUS_TAB[1], PT.STATUS_TAB[2], PT.STATUS_TAB[3], tab)
        vx, vy = rect[0] + PT.DEMON_VIEW[0], rect[1] + PT.DEMON_VIEW[1]
        paint(vx + at[0], vy + at[1], 30, 80, (90, 60, 200))
        return W, H, bytes(data)

    def test_the_demon_recorded_in_frames(self):
        import struct
        from imagine_overlay import portrait as PT
        rect = (100, 50) + PT.INFO_SIZE
        shots = [self.demon_shot(rect, at=(60 + k, 40)) for k in range(3)]        # (it moves)
        self.assertTrue(PT.status_picked(shots[0], rect))
        self.assertFalse(PT.status_picked(self.demon_shot(rect, tab=(180, 90, 30)), rect))   # (another tab)
        views = PT.record(0, rect, frames=3, fps=100, grab=lambda h, it=iter(shots): next(it), sleep=lambda s: None)
        self.assertEqual([v[:2] for v in views], [PT.DEMON_VIEW[2:]] * 3)
        image, fw, fh = PT.strip(views)
        self.assertEqual((fw, fh), (30 + 2 + 2 * PT.MARGIN, 80 + 2 * PT.MARGIN))   # (where it was in all of them)
        self.assertEqual(struct.unpack(">II", image[16:24]), (fw * 3, fh))
        self.assertIsNone(PT.record(0, rect, frames=3, grab=lambda h: self.demon_shot(rect, tab=(180, 90, 30)),
                                    sleep=lambda s: None))
        self.assertIsNone(PT.record(0, rect, frames=3, grab=lambda h: None, sleep=lambda s: None))
        blank = (PT.DEMON_VIEW[2], PT.DEMON_VIEW[3], bytes(PT.DEMON_VIEW[2] * PT.DEMON_VIEW[3] * 4))
        self.assertIsNone(PT.strip([blank]))                                          # (nothing in it)

    def test_the_loop_without_a_jump(self):
        from imagine_overlay import portrait as PT
        def view(level):
            return 8, 8, bytes([level, level, level, 255]) * 64
        views = [view(32 * (k % 8)) for k in range(35)]                      # (its movement: 8 frames)
        self.assertEqual(PT.best_loop(views, fps=10, min_loop=0.5), (0, 8))
        self.assertEqual(PT.best_loop(views, fps=10, min_loop=1.5), (0, 16))  # (at least 15: two rounds)
        self.assertEqual(PT.best_loop(views[:4], fps=10, min_loop=0.5), (0, 4))   # (too few: all of them)

    def test_the_demon_window_found_by_its_class(self):
        import types
        from unittest import mock
        from imagine_overlay import portrait as PT
        windows = {9: f"0x9 (class {PT.DEMON_CLASS:#x}) at (518, 273) 370x522",
                   5: "0x5 (class 0x1111) at (0, 0) 370x522"}
        client = types.SimpleNamespace(
            reads=types.SimpleNamespace(find_control=lambda n: n if n in windows else 0, shown=lambda c: True),
            gui=types.SimpleNamespace(describe=lambda c: windows[c]))
        cache = {}
        with mock.patch("imagine_overlay.safety.controls", return_value=[(5, 5), (9, 9)]):
            self.assertEqual(PT.demon_window_rect(client, cache), (518, 273, 370, 522))
        self.assertEqual(cache["number"], 9)
        self.assertEqual(PT.demon_window_rect(client, cache), (518, 273, 370, 522))          # (by its number now)
        windows[9] += " (hidden)"
        self.assertIsNone(PT.demon_window_rect(client, cache))

    def test_record_demon_only_once_asked(self):
        import types, time
        from unittest import mock
        from imagine_overlay import portrait as PT
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        saved = []
        rec = PT.DemonRecorder(saved.append)
        client = types.SimpleNamespace(pid=3, name="Hero", hwnd=0)
        rect = (100, 50) + PT.INFO_SIZE
        views = [(4, 4, bytes(64))] * 2
        with mock.patch.object(PT, "FOLDER", folder), \
                mock.patch.object(PT, "demon_window_rect", return_value=rect), \
                mock.patch.object(PT, "record", return_value=views), \
                mock.patch.object(PT, "strip", return_value=(b"PNG", 4, 4)):
            rec.look(client)
            self.assertNotIn(3, rec.busy)                                     # (not asked: nothing)
            rec.want(client)
            rec.look(client)
            self.assertNotIn(3, rec.busy)                                     # (open a moment first)
            rec.since[3] -= PT.SETTLE + 1
            rec.look(client, about=lambda: {"name": "Proud Lord Beelzebub", "level": 95, "family": "Tyrant"})
            for _ in range(100):
                if rec.done:
                    break
                time.sleep(0.01)
            rec.look(client)
        self.assertEqual(saved, ["Hero"])
        self.assertNotIn(3, rec.wanted_by)                                    # (once)
        with mock.patch.object(PT, "FOLDER", folder):
            meta = PT.demon_meta("Hero")
        self.assertEqual((meta["name"], meta["level"], meta["family"], meta["frames"], meta["fps"]),
                         ("Proud Lord Beelzebub", 95, "Tyrant", 2, PT.FPS))

    def test_the_demon_loops_on_the_banner(self):
        import types
        from imagine_overlay import dashboard as DB, portrait as PT
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        frames = 3
        rgba = bytearray(10 * frames * 400 * 4)
        for i in range(0, len(rgba), 4):
            rgba[i:i + 4] = bytes((0x80, 0x40, 0xC0, 0xFF))
        path = os.path.join(folder, "Hero.demon.png")
        with open(path, "wb") as f:
            f.write(PT.png(10 * frames, 400, bytes(rgba)))
        from imagine_overlay import layouts as LY
        board = DB.Dashboard.__new__(DB.Dashboard)
        board.canvas, board.frame = tk.Canvas(root), types.SimpleNamespace(winfo_ismapped=lambda: True)
        board.demon, board.demon_item, board.demon_i, board.demon_job = None, None, 0, None
        with open(path, "rb") as f:
            got = LY.prepare(LY.of("beside"), None, f.read(), frames, "#000000", "#000000")["demon"]
        images = [board._image(p) for p in got["frames"]]
        self.assertEqual(len(images), frames)
        self.assertEqual((images[0].width(), images[0].height()), (4, 134))   # (400 high: a third)
        board.demon = ("key", images, 12)
        board.demon_item = board.canvas.create_image(0, 0, image=images[0])
        board.demon_t0 = __import__("time").monotonic() - 0.1                               # (a tenth of a second in)
        board._view = lambda: "front"                                         # (the Dashboard in front)
        board._step()
        self.assertEqual(board.demon_i, 1)
        self.assertIsNotNone(board.demon_job)                                 # (next frame booked)
        board.canvas.after_cancel(board.demon_job)

    def test_the_level_and_the_settings(self):
        import types
        from imagine_overlay import app as A, world
        from imagine_overlay.dashboard import DEFAULT_THEME, THEMES
        rec = bytearray(0x100); rec[world.LEVEL_AT] = 96
        client = types.SimpleNamespace(reads=types.SimpleNamespace(me=lambda: 7, entity_records=lambda e: (0x1000, 0)),
                                       mem=types.SimpleNamespace(read=lambda a, n: bytes(rec[a - 0x1000:a - 0x1000 + n])))
        self.assertEqual(world.level(client), 96)
        self.assertEqual(A._checked({"level": 0}, A.CHARACTER_DEFAULTS)["level"], 0)   # not seen yet: kept quietly
        self.assertIn(A.GLOBAL_DEFAULTS["dashboard_theme"], THEMES)
        self.assertIn(DEFAULT_THEME, THEMES)

    def test_every_themes_banner_is_drawn(self):
        import tkinter as tk
        from imagine_overlay import dashboard as DB
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        board = DB.Dashboard.__new__(DB.Dashboard)
        for name in ("Club Horai", "Church of the Messiah", "Gaian Temple", "Protopia"):
            self.assertIn(name, DB.theme_names())
        self.assertEqual(len(set(DB.theme_names())), len(DB.THEMES))
        for key, theme in DB.THEMES.items():
            self.assertEqual(DB.theme_key(theme.name), key)
            c = tk.Canvas(root, width=800, height=DB.BANNER_H)
            board._decorate(c, theme, 800)
            self.assertGreater(len(c.find_all()), 1, key)                  # (its own decorations)
            for item in c.find_all():                                    # every colour a real one
                for option in ("fill", "outline"):
                    try:
                        color = c.itemcget(item, option)
                    except tk.TclError:
                        continue
                    if color:
                        c.winfo_rgb(color)
            c.destroy()


class NothingHangsOrStaysOn(unittest.TestCase):
    def test_a_stuck_picture_copy_is_given_up(self):
        import time, types
        from imagine_overlay import portrait as PT
        w = PT.Watcher(lambda name: None)
        client = types.SimpleNamespace(pid=1, name="Hero", hwnd=0,
                                       reads=types.SimpleNamespace(control=lambda i: 0, shown=lambda c: False),
                                       gui=None)
        w.busy[1] = time.monotonic() - PT.Watcher.STUCK - 1
        w.look(client)
        self.assertNotIn(1, w.busy)


    def test_the_debug_log_stops_by_itself(self):
        import time, types
        from imagine_overlay import debug_wizard as DW
        root = tk.Tk()
        root.withdraw()
        try:
            calls = []
            app = types.SimpleNamespace(root=root, current="Hero", _names=lambda: (["Hero"], {"Hero"}),
                                        debug_logging=lambda on, about=None: calls.append(on), debug_window=None)
            w = DW.DebugWizard(app)
            w.start()
            w.started -= DW.MOST_MINUTES * 60 + 1      # left running
            w._tick()
            self.assertEqual(calls, [True, False])
            self.assertTrue(hasattr(w, "description"))  # on to describing it
            w.close()
            self.assertEqual(calls, [True, False])      # off once, not twice
            w2 = DW.DebugWizard(app)
            w2.start()
            w2.close()                                  # closed while logging: off
            self.assertEqual(calls[-1], False)
        finally:
            root.destroy()

    def test_the_class_picker_cant_be_skipped_without_a_class(self):
        import types
        from imagine_overlay.buffs import classes as C
        root = tk.Tk()
        root.withdraw()
        try:
            s = {"classes": [], "classes_demon": []}
            saved = []
            app = types.SimpleNamespace(root=root, char_settings=lambda n: s, status_table=lambda: {},
                                        save_settings=lambda: saved.append(1))
            shown = []
            real = C.messagebox.showinfo
            C.messagebox.showinfo = lambda *a, **k: shown.append(a)
            try:
                p = C.ClassPicker(app, "Hero")
                p.skip()                                # the window's X
                self.assertTrue(p.top.winfo_exists())
                p.apply()                               # nothing ticked
                self.assertTrue(p.top.winfo_exists())
            finally:
                C.messagebox.showinfo = real
            self.assertEqual(len(shown), 2)
        finally:
            root.destroy()


class WithoutImagination(unittest.TestCase):
    def test_no_imagination_means_a_clear_message_not_a_start(self):
        d = tempfile.mkdtemp()
        try:
            env = dict(os.environ, IMAGINATION_USER_DIRECTORY=d)       # an IMAGINATION never started
            code = "import imagine_overlay.bundle"
            r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True,
                               timeout=60)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("Launch IMAGINATION once", r.stderr)
            with open(os.path.join(ROOT, "run.pyw"), encoding="utf-8") as f:
                start = f.read()
            self.assertIn("github.com/tcadamson/IMAGINATION", start)     # the message says where to get it
        finally:
            shutil.rmtree(d)


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class MouseMovedWhileRepairing(unittest.TestCase):
    def test_a_click_given_up_on_reads_plainly(self):
        from imagine_overlay.bundle import input_ as I
        from imagine_overlay.repair import bot as RB
        for error, short in ((I.NotHovered("x"), "Stopped: the mouse moved"), (I.InFront("x", 1), "Stopped: the mouse moved"),
                             (I.Gone("x"), "Stopped: window closed"), (I.Loading("x"), "Stopped: loading screen"),
                             (I.CantClick("x"), "Stopped: click not taken")):
            self.assertEqual(RB.why_stopped(error)[0], short, type(error).__name__)
            self.assertLessEqual(len(short), 25)        # fits under the Repair All button
        self.assertIn("No unintended click was made", RB.why_stopped(I.NotHovered("x"))[1])
        self.assertIsNone(RB.why_stopped(ValueError("x")))


class ScrollBars(unittest.TestCase):
    def test_a_page_drops_its_scrollbar_when_its_content_shrank_while_away(self):
        from imagine_overlay import theme as T
        root = tk.Tk()
        root.geometry("400x300")
        try:
            page, inner = T.scrolled(root)
            page.pack(fill="both", expand=True)
            box = tk.Frame(inner, height=900, width=100)
            box.pack()
            for _ in range(20):
                root.update()
            bar = [w for w in page.winfo_children() if w.winfo_class() == "TScrollbar"][0]
            self.assertTrue(bar.winfo_ismapped())              # tall: it scrolls
            box.configure(height=100)                          # another character: short
            page.pack_forget()                                 # the tab is laid out again
            page.pack(fill="both", expand=True)
            for _ in range(20):
                root.update()
            self.assertFalse(bar.winfo_ismapped())
        finally:
            root.destroy()


def types_thread(target, args):
    import types
    return types.SimpleNamespace(start=lambda: target(*args))


class GearDurability(unittest.TestCase):
    def test_thresholds_by_maximum(self):
        import struct
        from imagine_overlay import app as A, gear as GR
        s = dict(A.CHARACTER_DEFAULTS)
        # low maximum (up to 15): 6; medium (20), upper medium (30), high (50): 8
        self.assertEqual([GR.warn_at(m, s) for m in (10, 15, 20, 30, 50)], [6, 6, 8, 8, 8])
        gear = [GR.Gear(40, 1, "Ring", 5.9, 15), GR.Gear(41, 2, "Top", 21.9, 30), GR.Gear(42, 3, "Gun", 7.5, 50),
                GR.Gear(43, 4, "Pants", 8.0, 20)]
        self.assertEqual([g.name for g in GR.low(gear, s)], ["Gun", "Ring", "Pants"])     # worst share first
        self.assertEqual(GR.overall(gear), round(100 * (5.9 + 21.9 + 7.5 + 8.0) / 115))
        self.assertEqual((gear[1].shown, gear[0].shown), (21, 5))                         # as the game shows it

    def test_reading_records_and_names(self):
        import struct
        from imagine_overlay import gear as GR
        record = struct.pack("<IIIIIII", 37, 0, 37, 2805, 1504481, 0, 0x01010001) + struct.pack("<HHI", 1, 28890, 30)
        data = bytes(8) + record + bytes(40)
        self.assertEqual(GR.parse(record), (28.89, 30))
        self.assertIsNone(GR.parse(struct.pack("<IIIIIII", 1, 0, 1, 800, 5, 0, 6182) + bytes(8)))   # a stack: none
        def entry(number, name, second=None):
            field = lambda text: text.encode("cp932").ljust(36, bytes(1))
            return bytes(16) + struct.pack("<I", number) + field(name) + field(name if second is None else second)
        names = (entry(2805, "Kogarasu Maru") + entry(9, "A32_0323a")
                 + entry(2295, "Close-Range Up", "Close-Range is increased.")     # a skill with an item's number
                 + entry(25511, "Crystal Gate", "Crystal Gate ♂"))                  # an item for men
        self.assertEqual(GR.find_names(names, [2805, 9, 2295, 25511]),
                         {2805: "Kogarasu Maru", 25511: "Crystal Gate"})        # no icon file, no skill


class QuickPanels(unittest.TestCase):


    def test_the_durability_arrow_opens_every_piece_worst_first(self):
        import types
        from imagine_overlay import app as A, gear as GR
        from imagine_overlay.buffs import overlay as OV
        from imagine_overlay.overlays.gear_frame import WARN
        root = tk.Tk()
        root.withdraw()
        try:
            s = dict(A.CHARACTER_DEFAULTS)
            items = [GR.Gear(40, 1, "Ring", 5.9, 15), GR.Gear(41, 2, "Top", 21.9, 30), GR.Gear(42, 3, "Gun", 48.0, 50)]
            app = types.SimpleNamespace(root=root)
            overlay = types.SimpleNamespace(app=app, client=types.SimpleNamespace(hwnd=0), unlocked=False,
                                            settings=lambda: s, durability=types.SimpleNamespace(items=items),
                                            watch_focus=lambda w: None)
            panel = OV.QuickPanel(overlay, "gear_list", None)
            grid = panel.body.winfo_children()[1]
            labels = [w for w in grid.winfo_children() if isinstance(w, tk.Label)]
            self.assertEqual([w.cget("text") for w in labels],
                             ["Ring", "5 / 15", "Top", "21 / 30", "Gun", "48 / 50"])     # worst share first
            self.assertEqual(labels[0].cget("fg"), WARN)                                 # the ring warns (40%)
            self.assertNotEqual(labels[2].cget("fg"), WARN)
            panel.top.destroy()
        finally:
            root.destroy()


class OneWindowPerOverlay(unittest.TestCase):
    def test_the_durability_overlay_draws_its_buttons_in_its_own_window(self):
        import types
        from imagine_overlay import app as A, gear as GR
        from imagine_overlay.overlays import floating as FL, gear_frame as GF
        root = tk.Tk()
        root.withdraw()
        real = FL.client_origin_and_size
        FL.client_origin_and_size = lambda hwnd: (-4000, -4000, 1000, 800)     # off screen
        try:
            s = dict(A.CHARACTER_DEFAULTS)
            opened = []
            app = types.SimpleNamespace(root=root)
            overlay = types.SimpleNamespace(
                app=app, client=types.SimpleNamespace(hwnd=0), unlocked=False, settings=lambda: s,
                watch_focus=lambda w: None, panel_is=lambda kind: False, close_panel=lambda kind: None,
                toggle_panel=lambda kind, by: opened.append((kind, by.winfo_rootx() - f.top.winfo_rootx())),
                take_focus=lambda w: None, give_back_focus=lambda: None)
            f = GF.GearFrame(overlay)
            f.items = [GR.Gear(40, 1, "Ring", 5.9, 15)]
            f.waiting = False
            f.show()
            root.update()
            self.assertTrue(f.visible)
            self.assertEqual(f.windows(), [f.top])                 # no windows for the buttons
            self.assertEqual(set(f.zones), {"gear", "arrow"})
            texts = [f.canvas.itemcget(i, "text") for i in f.canvas.find_all()
                     if f.canvas.type(i) == "text" and f.canvas.itemcget(i, "state") != "hidden"]
            self.assertIn("⚙", texts)
            self.assertIn("+", texts)                               # (– while its list is open)
            self.assertTrue(f.click_through)                        # locked: the mouse goes through
            x0, y0, x1, y1 = f.zones["arrow"]
            f.press(types.SimpleNamespace(x=x0 + 3, y=y0 + 3))
            self.assertEqual(opened, [("gear_list", x0)])           # its panel, by the +
            f.hide()
            self.assertFalse(f.visible)
            f.close()
        finally:
            FL.client_origin_and_size = real
            root.destroy()

    def test_the_buff_list_draws_its_gear_in_its_header(self):
        import types
        from imagine_overlay import app as A
        from imagine_overlay import theme as T
        from imagine_overlay.buffs import overlay as OV
        root = tk.Tk()
        root.withdraw()
        try:
            s = dict(A.CHARACTER_DEFAULTS)
            o = OV.BuffOverlay.__new__(OV.BuffOverlay)       # just the list: no reading, no other overlays
            o.app = types.SimpleNamespace(root=root)
            o.client = types.SimpleNamespace(label=lambda: "Hero", hwnd=0)
            o.fonts, o.fitted, o.sections, o.panel, o.floating, o.unlocked = {}, {}, [], None, (), False
            o.visible = True
            o.init_buttons()
            o.switches, o.hits = [], []
            o.settings = lambda: s
            o.top = tk.Toplevel(root)
            o.canvas = T.ReusingCanvas(o.top, width=200, height=20)
            o.canvas.pack()
            o.draw()
            x0, y0, x1, y1 = o.zones["gear"]
            self.assertEqual(x1, s["list_width"] - 3)          # in the header, on the right
            opened = []
            o.toggle_panel = lambda kind, by: opened.append(kind)
            o.press(types.SimpleNamespace(x=x0 + 2, y=y0 + 2))
            self.assertEqual(opened, ["list"])
        finally:
            root.destroy()


@unittest.skipUnless(bundle_installed(), "IMAGINATION's bundle isn't installed")
class SlowPCs(unittest.TestCase):
    def test_updates_slow_down_when_they_take_long(self):
        from imagine_overlay import app as A
        self.assertEqual(A.next_poll(0.010), A.REFRESH.get("poll_ms"))       # a quick update: the usual pace
        self.assertEqual(A.next_poll(0.120), 240)             # a slow one: twice its time
        self.assertEqual(A.next_poll(2.0), A.POLL_MOST_MS)    # never slower than this


class ReusingCanvas(unittest.TestCase):
    """Overlays redraw many times a second; Tk keeps memory of every item it deletes."""

    def setUp(self):
        from imagine_overlay import theme as T
        self.root = tk.Tk()
        self.root.withdraw()
        self.c = T.ReusingCanvas(self.root)

    def tearDown(self):
        self.root.destroy()

    def draw(self, items):
        c = self.c
        c.delete("all")
        made = [c.create_rectangle(*xy, **kw) if kind == "rect" else c.create_text(*xy, **kw)
                for kind, xy, kw in items]
        c.finish()
        return made

    def test_items_are_reused_and_leftovers_hidden(self):
        c = self.c
        first = self.draw([("rect", (0, 0, 5, 5), {"fill": "red"}), ("text", (1, 1), {"text": "a"}),
                           ("text", (2, 2), {"text": "b"})])
        second = self.draw([("rect", (3, 3, 9, 9), {"fill": "blue"}), ("text", (4, 4), {"text": "c"})])
        self.assertEqual(second, first[:2])                       # the same items, changed
        self.assertEqual(c.coords(first[0]), [3.0, 3.0, 9.0, 9.0])
        self.assertEqual(c.itemcget(first[1], "text"), "c")
        self.assertEqual(c.itemcget(first[2], "state"), "hidden")  # not needed now: hidden, kept
        third = self.draw([("rect", (0, 0, 1, 1), {"fill": "red"}), ("text", (0, 0), {"text": "x"}),
                           ("text", (0, 0), {"text": "y"})])
        self.assertEqual(third, first)                            # brought back
        self.assertEqual(c.itemcget(first[2], "state"), "normal")
        self.assertEqual(len(c.find_all()), 3)                    # nothing made anew

    def test_an_option_dropped_to_none_makes_a_new_item(self):
        c = self.c
        [dashed] = self.draw([("rect", (0, 0, 5, 5), {"dash": (4, 3)})])
        [plain] = self.draw([("rect", (0, 0, 5, 5), {"dash": None})])
        self.assertNotEqual(plain, dashed)
        self.assertEqual(c.itemcget(plain, "dash"), "")

    def test_a_blinking_line_makes_nothing_anew(self):
        """Tk never gives back a deleted item's memory: a line that blinks, above others of the same and
        of other kinds, must not have the rest made anew."""
        c = self.c

        def rows(off):
            out = [("rect", (0, 0, 90, 90), {"outline": "red"})]
            for n in range(4):
                if not (n == 1 and off):
                    out.append(("rect", (0, n, 9, n + 5), {"fill": "blue", "outline": ""}))
                out.append(("text", (5, n), {"text": f"Buff {n}", "anchor": "w"}))
                if not (n == 1 and off):
                    out.append(("text", (50, n), {"text": "4s", "anchor": "e"}))
            return out
        self.draw(rows(False))
        made = max(c.find_all())
        for i in range(20):
            drawn = self.draw(rows(i % 2 == 1))
            shown = [j for j in c.find_all() if c.itemcget(j, "state") != "hidden"]
            self.assertEqual(shown, drawn)                        # (only this drawing's, in its order)
            self.assertEqual([c.type(j) for j in shown],
                             ["rectangle" if k == "rect" else k for k, _, _ in rows(i % 2 == 1)])
        self.assertEqual(max(c.find_all()), made)

    def test_moving_parts_by_their_tag(self):
        """The previews: what is drawn with "dyn" or "cursor" goes and comes back without a new item."""
        c = self.c
        still = c.create_rectangle(0, 0, 50, 50, tags="static")
        for i in range(10):
            c.delete("dyn")
            self.assertFalse(c.find_withtag("dyn"))
            a = c.create_text(i, 1, text=str(i), tags="dyn")
            b = c.create_rectangle(0, 0, i + 1, 5, fill="red", tags=("dyn",))
            self.assertEqual(c.find_withtag("dyn"), (a, b))
            self.assertEqual(c.find_all()[-2:], (a, b))           # (on top, in the order drawn)
            self.assertEqual(c.itemcget(a, "text"), str(i))
        self.assertEqual(len(c.find_all()), 3)
        c.delete(still)                                           # (anything else is deleted as ever)
        self.assertEqual(len(c.find_all()), 2)

    def test_stacking_follows_the_drawing_order(self):
        c = self.c
        a, b = self.draw([("rect", (0, 0, 5, 5), {}), ("text", (1, 1), {"text": "t"})])
        x, y, z = self.draw([("text", (0, 0), {"text": "first"}), ("rect", (0, 0, 5, 5), {}),
                             ("text", (1, 1), {"text": "on top"})])
        self.assertEqual([i for i in c.find_all() if c.itemcget(i, "state") != "hidden"], [x, y, z])


if __name__ == "__main__":
    unittest.main()


class FeedbackAndIssues(unittest.TestCase):
    def test_the_github_mark_is_drawn(self):
        from imagine_overlay import github_mark as G
        c = G.coverage(16)
        self.assertEqual((len(c), len(c[0])), (16, 16))
        self.assertGreater(c[8][0], 0.9)          # the ring, left
        self.assertLess(c[8][8], 0.1)             # the Octocat's face: cut out
        self.assertLess(c[0][0], 0.1)             # outside the circle
        root = tk.Tk()
        root.withdraw()
        try:
            img = G.image(root, 16, "#ffffff", "#3355aa")
            self.assertEqual((img.width(), img.height()), (16, 16))
            self.assertTrue(img.transparency_get(0, 0))
        finally:
            root.destroy()

    def test_the_suggestion_link(self):
        import urllib.parse
        from imagine_overlay import feedback as F, __version__
        url = F.suggestion_url()
        self.assertTrue(url.startswith("https://github.com/LacrimaGames/CLEAR-B-Overlay/issues/new?"))
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.assertEqual(q["title"], ["Suggestion: "])
        self.assertIn(__version__, q["body"][0])

    def test_the_window_opens_github_or_discord_and_closes(self):
        import types
        from imagine_overlay import feedback as F
        root = tk.Tk()
        root.withdraw()
        try:
            app = types.SimpleNamespace(root=root, feedback_window=None)
            opened = []
            w = F.FeedbackWindow(app, opened=opened.append)
            w.github()
            self.assertEqual(opened, [F.suggestion_url()])
            self.assertFalse(w.top.winfo_exists())               # closed after
            w = F.FeedbackWindow(app, opened=opened.append)
            w.discord()
            self.assertEqual(opened[-1], F.discord_url())       # the profile, nothing else: no popup
            self.assertFalse(w.top.winfo_exists())
            w = F.FeedbackWindow(app, opened=opened.append)
            w.close()                                            # Cancel / the X
            self.assertFalse(w.top.winfo_exists())
            self.assertEqual(len(opened), 2)                     # nothing opened by cancelling
        finally:
            root.destroy()


class FoundIssuesButton(unittest.TestCase):
    def test_it_opens_settings_scrolled_to_the_section(self):
        import types
        from imagine_overlay import app as A, theme as T
        root = tk.Tk()
        root.geometry("400x200+-3000+-3000")
        try:
            page, content = T.scrolled(root)
            page.pack(fill="both", expand=True)
            for i in range(8):                                   # sections above it
                tk.Frame(content, height=120, bg="#000000").pack(fill="x")
            card = T.card(content, fill="x")
            tk.Label(card, text="Problems, suggestions, feedback").pack()
            root.update()
            shown = []
            app = types.SimpleNamespace(root=root, settings_page=page, feedback_card=card, _show_tab=shown.append)
            A.App._show_feedback_section(app)
            self.assertEqual(shown, ["settings"])
            canvas = next(w for w in page.winfo_children() if isinstance(w, tk.Canvas))
            self.assertGreater(canvas.yview()[0], 0.5)            # scrolled down to it
            self.assertEqual(card.cget("highlightbackground"), T.BORDER)    # no blinking
        finally:
            root.destroy()

class OverlayThemes(unittest.TestCase):
    def setUp(self):
        from imagine_overlay.overlays import look
        self.addCleanup(look.apply, None)

    def test_every_theme_changes_the_frame_and_keeps_the_warnings(self):
        from imagine_overlay import dashboard as DB
        from imagine_overlay.overlays import floating as F, look
        from imagine_overlay.buffs import overlay as L
        meaning_f = {k: v for k, v in F.COLORS.items() if k not in look.FLOATING_KEYS}
        meaning_l = {k: v for k, v in L.COLORS.items() if k not in look.LIST_KEYS}
        for key, theme in DB.THEMES.items():
            look.apply(theme)
            self.assertEqual((F.COLORS["bg"], F.COLORS["head"], L.COLORS["bg"], L.COLORS["name"]),
                             (theme.panel, theme.accent, theme.panel, theme.text), key)
            self.assertEqual(F.HEAD["family"], theme.head_font)
            self.assertEqual({k: v for k, v in F.COLORS.items() if k not in look.FLOATING_KEYS}, meaning_f)
            self.assertEqual({k: v for k, v in L.COLORS.items() if k not in look.LIST_KEYS}, meaning_l)
            self.assertNotEqual(F.COLORS["bg"].lower(), F.KEY.lower())     # never the see-through colour

    def test_off_brings_the_overlays_own_look_back(self):
        from imagine_overlay import dashboard as DB
        from imagine_overlay.overlays import floating as F, look
        from imagine_overlay.buffs import overlay as L
        before = (dict(F.COLORS), dict(L.COLORS), F.HEAD["family"])
        look.apply(DB.THEMES["casino"])
        self.assertNotEqual(F.COLORS["bg"], before[0]["bg"])
        look.apply(None)
        self.assertEqual((dict(F.COLORS), dict(L.COLORS), F.HEAD["family"]), before)

    def test_the_app_follows_the_setting(self):
        import types
        from imagine_overlay import app as A, dashboard as DB
        from imagine_overlay.overlays import floating as F, look
        app = types.SimpleNamespace(settings={"dashboard_theme": "tokyo", "overlays_themed": False})
        A.App.apply_overlay_look(app)
        self.assertEqual(F.COLORS["bg"], look.DEFAULT_FLOATING["bg"])
        app.settings["overlays_themed"] = True
        A.App.apply_overlay_look(app)
        self.assertEqual(F.COLORS["bg"], DB.THEMES["tokyo"].panel)

    def test_a_themed_overlay_draws(self):
        import types
        from imagine_overlay import app as A, dashboard as DB, gear as GR
        from imagine_overlay.overlays import floating as F, gear_frame as GF, look
        root = tk.Tk()
        root.withdraw()
        real = F.client_origin_and_size
        F.client_origin_and_size = lambda hwnd: (-4000, -4000, 1000, 800)
        try:
            look.apply(DB.THEMES["casino"])
            s = dict(A.CHARACTER_DEFAULTS)
            overlay = types.SimpleNamespace(
                app=types.SimpleNamespace(root=root), client=types.SimpleNamespace(hwnd=0), unlocked=True,
                settings=lambda: s, watch_focus=lambda w: None, panel_is=lambda kind: False,
                close_panel=lambda kind: None, toggle_panel=lambda *a: None, take_focus=lambda w: None,
                give_back_focus=lambda: None)
            f = GF.GearFrame(overlay)
            f.items, f.waiting = [GR.Gear(40, 1, "Ring", 12.0, 15)], False
            f.show()
            fills = {f.canvas.itemcget(i, "fill") for i in f.canvas.find_all() if f.canvas.type(i) == "rectangle"}
            self.assertIn(DB.THEMES["casino"].panel, fills)       # the line's background, in the theme
            f.close()
        finally:
            F.client_origin_and_size = real
            root.destroy()


class DiscordContact(unittest.TestCase):
    def test_the_app_link_when_installed_else_the_web(self):
        from imagine_overlay import feedback as F
        self.assertEqual(F.discord_url(installed=True), f"discord://-/users/{F.DISCORD_ID}")
        self.assertEqual(F.discord_url(installed=False), f"https://discord.com/users/{F.DISCORD_ID}")
        self.assertTrue(F.DISCORD_ID.isdigit())

    def test_an_app_link_that_doesnt_open_falls_back_to_the_web(self):
        import types
        import tkinter.messagebox as MB
        from imagine_overlay import feedback as F
        root = tk.Tk()
        root.withdraw()
        real_installed, real_info = F.discord_installed, MB.showinfo
        F.discord_installed = lambda: True
        MB.showinfo = lambda *a, **k: self.fail("no popup after opening Discord")
        try:
            tried = []
            w = F.FeedbackWindow(types.SimpleNamespace(root=root, feedback_window=None),
                                 opened=lambda url: (tried.append(url), False)[1])
            w.discord()
            self.assertEqual(tried, [F.discord_url(True), F.discord_url(False)])
        finally:
            F.discord_installed, MB.showinfo = real_installed, real_info
            root.destroy()

    def test_overlay_themes_are_on_for_new_and_updating_users(self):
        from imagine_overlay import app as A
        self.assertTrue(A.GLOBAL_DEFAULTS["overlays_themed"])


class OpenAnIssue(unittest.TestCase):
    def test_the_problem_link(self):
        import urllib.parse
        from imagine_overlay import feedback as F, __version__
        url = F.problem_url()
        self.assertTrue(url.startswith("https://github.com/LacrimaGames/CLEAR-B-Overlay/issues/new?"))
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.assertEqual(q["title"], ["Problem: "])
        self.assertIn(__version__, q["body"][0])
        self.assertIn("Create debug report", q["body"][0])


class BuffsJustOn(unittest.TestCase):
    def draw(self, rows, split=True):
        import types
        from imagine_overlay import app as A
        from imagine_overlay import theme as T
        from imagine_overlay.buffs import overlay as OV
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        s = dict(A.CHARACTER_DEFAULTS, list_split_on=split)
        o = OV.BuffOverlay.__new__(OV.BuffOverlay)
        o.app = types.SimpleNamespace(root=root, icon_for=lambda sid, size: "", is_debuff=lambda sid: False)
        o.client = types.SimpleNamespace(label=lambda: "Hero", hwnd=0)
        o.fonts, o.fitted, o.panel, o.floating, o.unlocked, o.visible = {}, {}, None, (), False, True
        o.init_buttons()
        o.switches, o.hits = [], []
        o.settings = lambda: s
        o.top = tk.Toplevel(root)
        o.canvas = T.ReusingCanvas(o.top, width=200, height=20)
        o.sections = [("you", "Hero", rows)]
        o.draw()
        lines = [i for i in o.canvas.find_all() if o.canvas.type(i) == "line"
                 and o.canvas.itemcget(i, "state") != "hidden"]
        return o, lines

    def rows(self):
        from imagine_overlay.buffs.status import Row
        return [Row(1, "Doping", 200.0, 600.0, "ok"), Row(2, "Halloween Blessing", 1300.0, 1800.0, "ok"),
                Row(3, "Affinity Release", None, None, "untimed")]

    def heads(self, o):
        return [o.canvas.itemcget(i, "text") for i in o.canvas.find_all() if o.canvas.type(i) == "text"
                and o.canvas.itemcget(i, "state") != "hidden" and o.canvas.itemcget(i, "text") == "TOGGLE BUFFS"]

    def test_toggle_buffs_get_their_heading_under_a_line(self):
        o, lines = self.draw(self.rows())
        self.assertEqual(len(lines), 1)
        self.assertEqual(self.heads(o), ["TOGGLE BUFFS"])
        row_h = o._dims()[2]
        from imagine_overlay.buffs import overlay as OV
        y = o.canvas.coords(lines[0])[1]
        self.assertEqual(y, OV.HEAD_H + OV.PAD + 2 * row_h + 1)          # after the two timed buffs
        self.assertEqual(o._height(), OV.HEAD_H + 2 * OV.PAD + 3 * row_h + OV.SPLIT_GAP)

    def test_always_on_the_old_setting_is_ignored(self):
        o, lines = self.draw(self.rows(), split=False)
        self.assertEqual(self.heads(o), ["TOGGLE BUFFS"])

    def test_only_toggle_buffs_a_heading_but_no_line_and_none_without_them(self):
        from imagine_overlay.buffs.status import Row
        o, lines = self.draw([Row(3, "A", None, None, "untimed")])
        self.assertEqual((lines, self.heads(o)), ([], ["TOGGLE BUFFS"]))
        o, lines = self.draw([Row(1, "B", 20.0, 60.0, "ok")])
        self.assertEqual((lines, self.heads(o)), ([], []))


class SwitchStrip(unittest.TestCase):
    def test_switches_draw_as_icons_with_tooltips(self):
        import types
        from imagine_overlay import app as A
        from imagine_overlay import theme as T
        from imagine_overlay.buffs import overlay as OV
        from imagine_overlay.buffs.status import Row
        root = tk.Tk()
        root.withdraw()
        try:
            s = dict(A.CHARACTER_DEFAULTS)
            o = OV.BuffOverlay.__new__(OV.BuffOverlay)
            blank = tk.PhotoImage(master=root, width=17, height=17)
            o.app = types.SimpleNamespace(root=root, icon_for=lambda sid, size: blank, is_debuff=lambda sid: False,
                                          skill_icon=lambda number, size: blank)
            o.client = types.SimpleNamespace(label=lambda: "Hero", hwnd=0)
            o.fonts, o.fitted, o.panel, o.floating, o.unlocked, o.visible = {}, {}, None, (), False, True
            o.init_buttons()
            o.hits = []
            o.settings = lambda: s
            o.top = tk.Toplevel(root)
            o.canvas = T.ReusingCanvas(o.top, width=200, height=20)
            o.sections = [("you", "Hero", [Row(1, "Doping", 200.0, 600.0, "ok")])]
            o.switches = [(5500 + i, f"Switch {i}", "Does things.", 15000 + i) for i in range(25)]
            o.draw()
            skills = [h for h in o.hits if isinstance(h[4], tuple)]
            self.assertEqual(len(skills), 25)
            self.assertEqual(skills[0][4], ("skill", "Switch 0", "Does things."))
            icon, per_line, lines = o._switch_layout()
            self.assertEqual(lines, -(-25 // per_line))           # wraps onto more lines
            row_h = o._dims()[2]
            self.assertEqual(o._height(), OV.HEAD_H + 2 * OV.PAD + row_h + OV.SPLIT_GAP
                             + lines * (icon + OV.SWITCH_GAP))
            self.assertTrue(any(h[4] == 1 for h in o.hits))       # the buff row has its tooltip too
            o.switches = []
            o.draw()
            self.assertEqual([h for h in o.hits if isinstance(h[4], tuple)], [])
        finally:
            root.destroy()


class DraggingWatchedBuffs(unittest.TestCase):
    def panel(self, kind):
        import types
        from imagine_overlay import app as A
        from imagine_overlay.buffs import overlay as OV
        root = tk.Tk()
        root.geometry("+-3000+-3000")
        self.addCleanup(root.destroy)
        s = dict(A.CHARACTER_DEFAULTS, buff_watch_you=[101, 102, 103], buff_watch_partner=[201, 202],
                 buff_watch_party=[301, 302, 303], buffs_partner=True)
        saved = []
        blank = tk.PhotoImage(master=root, width=17, height=17)
        table = {n: types.SimpleNamespace(name=f"Buff {n}") for n in (101, 102, 103, 201, 202, 301, 302, 303)}
        app = types.SimpleNamespace(root=root, status_table=lambda: table, icon_for=lambda sid, *a, **k: blank,
                                    save_settings=lambda: saved.append(1), settings_changed=lambda: None)
        overlay = types.SimpleNamespace(app=app, client=types.SimpleNamespace(hwnd=0), unlocked=False,
                                        settings=lambda: s, watch_focus=lambda w: None)
        p = OV.QuickPanel(overlay, kind, None)
        p.top.deiconify()
        p.top.geometry("+-3000+-3000")
        root.update()
        return p, s, saved

    def rows_of(self, p, title):
        """The (handle, item) of each row under `title`."""
        p.top.update()                                             # laid out, as on screen
        for grid in p.body.winfo_children():
            labels = [w for w in grid.winfo_children() if isinstance(w, tk.Label) and w.cget("text") == title]
            if labels:
                out = []
                for r in range(1, 20):
                    h, item = grid.grid_slaves(row=r, column=0), grid.grid_slaves(row=r, column=1)
                    if not h:
                        break
                    out.append((h[0], item[0]))
                return out
        return []

    def drag(self, p, rows, index, to_row):
        """Drag row `index` by its handle and drop it just above row `to_row` (or below the last)."""
        handle = rows[index][0]
        handle.event_generate("<ButtonPress-1>", x=2, y=2)
        target = rows[to_row][1] if to_row < len(rows) else rows[-1][1]
        y = target.winfo_rooty() + (1 if to_row < len(rows) else target.winfo_height() + 2)
        p._drag_move(y)
        p._drag_end(y)

    def test_my_buffs_can_be_reordered(self):
        p, s, saved = self.panel("list")
        rows = self.rows_of(p, "MY BUFFS")
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(h.cget("text") == "≡" for h, _ in rows))
        self.drag(p, rows, 2, 0)                                   # the last to the top
        self.assertEqual(s["buff_watch_you"], [103, 101, 102])
        self.assertEqual(s["buff_watch_partner"], [201, 202])     # the partner's own order untouched
        self.assertEqual(saved, [1])
        rows = self.rows_of(p, "PARTNER'S BUFFS")                  # the panel was rebuilt in the new order
        self.drag(p, rows, 0, 2)                                   # the first below the last
        self.assertEqual(s["buff_watch_partner"], [202, 201])

    def test_party_buffs_can_be_reordered(self):
        p, s, saved = self.panel("party")
        rows = self.rows_of(p, "PARTY BUFFS")
        self.assertEqual([item.cget("text") for _, item in rows], [" Buff 301", " Buff 302", " Buff 303"])
        self.drag(p, rows, 0, 2)
        self.assertEqual(s["buff_watch_party"], [302, 301, 303])

    def test_a_drop_where_it_was_changes_nothing(self):
        p, s, saved = self.panel("list")
        rows = self.rows_of(p, "MY BUFFS")
        self.drag(p, rows, 1, 1)
        self.assertEqual(s["buff_watch_you"], [101, 102, 103])
        self.assertEqual(saved, [])


class ColourBlindMode(unittest.TestCase):
    def setUp(self):
        from imagine_overlay.overlays import look
        self.addCleanup(look.apply, None)

    def test_tags_tell_look_alikes_apart(self):
        from imagine_overlay.overlays.floating import tags_of, tag_of
        self.assertEqual((tag_of("Tetrakarn"), tag_of("Ability Boost"), tag_of("Assault (any version)")),
                         ("Te", "AB", "As"))
        names = ["Tetrakarn", "Makarakarn", "Makakaja", "Demon Smile-Strength", "Demon Smile-Speed",
                 "Demon Smile-Support", "Demon Smile-Magic", "Gracious HP Regen", "Gracious MP Regen"]
        t = tags_of(names)
        self.assertEqual(len(set(t.values())), len(names))                 # all apart
        self.assertTrue(all(1 <= len(v) <= 3 for v in t.values()))
        self.assertEqual((t["Tetrakarn"], t["Demon Smile-Strength"], t["Demon Smile-Speed"]), ("Te", "St", "Sp"))
        self.assertEqual(tags_of(["Same", "Same"]), {"Same": "Sa"})        # one name, one tag
        self.assertEqual(sorted(tags_of(["Ab Cd (1)", "Ab Cd (2)"]).values()), ["Cd1", "Cd2"])   # same but brackets

    def test_the_meaning_colours_change_and_come_back(self):
        from imagine_overlay import dashboard as DB
        from imagine_overlay.overlays import floating as F, look
        from imagine_overlay.buffs import overlay as L
        before = (dict(F.COLORS), dict(L.COLORS))
        look.apply(None, colorblind=True)
        self.assertTrue(F.BADGES["on"])
        self.assertEqual(F.COLORS["glow"], look.COLORBLIND_FLOATING["glow"])
        self.assertEqual(L.COLORS["critical"], look.COLORBLIND_LIST["critical"])
        self.assertEqual(F.COLORS["bg"], before[0]["bg"])                   # the frame stays the overlay's own
        look.apply(DB.THEMES["casino"], colorblind=True)                     # with a theme: both
        self.assertEqual(F.COLORS["bg"], DB.THEMES["casino"].panel)
        self.assertEqual(F.COLORS["hp_low"], look.COLORBLIND_FLOATING["hp_low"])
        look.apply(None)
        self.assertFalse(F.BADGES["on"])
        self.assertEqual((dict(F.COLORS), dict(L.COLORS)), before)

    def test_no_meaning_is_told_by_red_against_green(self):
        from imagine_overlay.overlays import look
        def hue(c):
            import colorsys
            r, g, b = (int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))
            return colorsys.rgb_to_hsv(r, g, b)[0] * 360
        pairs = [("hp", "hp_low"), ("ok", "glow"), ("weak", "reflect")]
        for a, b in pairs:
            ha, hb = hue(look.COLORBLIND_FLOATING[a]), hue(look.COLORBLIND_FLOATING[b])
            reds_and_greens = [h for h in (ha, hb) if h < 20 or h > 340 or 90 < h < 160]
            self.assertLess(len(reds_and_greens), 2, (a, b))             # never a red and a green

    def test_icons_get_their_tags_drawn(self):
        import types
        from imagine_overlay import app as A
        from imagine_overlay.overlays import floating as F, frames as FR, look
        root = tk.Tk()
        root.withdraw()
        real = F.client_origin_and_size
        F.client_origin_and_size = lambda hwnd: (-4000, -4000, 1000, 800)
        try:
            look.apply(None, colorblind=True)
            s = dict(A.CHARACTER_DEFAULTS, buff_watch_party=[101, 102], off_party="all", party_debuffs=False)
            blank = tk.PhotoImage(master=root, width=17, height=17)
            table = {101: types.SimpleNamespace(name="Tetrakarn"), 102: types.SimpleNamespace(name="Makarakarn")}
            app = types.SimpleNamespace(root=root, status_table=lambda: table, icon_for=lambda *a, **k: blank,
                                        is_debuff=lambda sid: False)
            overlay = types.SimpleNamespace(app=app, client=types.SimpleNamespace(hwnd=0), unlocked=False,
                                            settings=lambda: s, watch_focus=lambda w: None,
                                            panel_is=lambda k: False, close_panel=lambda k: None,
                                            take_focus=lambda w: None, give_back_focus=lambda: None)
            f = F.Floating(overlay)
            f.position_key = "gear_position"
            f.size = lambda: (200, 60)
            f.has_content = lambda: True
            def paint(c, w, h):
                f.icon(c, 101, 10, 10, 24, 30.0, True, f.font(8))
                f.icon(c, 102, 40, 10, 24, None, False, f.font(8))
            f.paint = paint
            f.show()
            texts = {f.canvas.itemcget(i, "text") for i in f.canvas.find_all()
                     if f.canvas.type(i) == "text" and f.canvas.itemcget(i, "state") != "hidden"}
            self.assertIn("Te", texts)
            self.assertIn("Ma", texts)
            look.apply(None)
            f.show()
            texts = {f.canvas.itemcget(i, "text") for i in f.canvas.find_all()
                     if f.canvas.type(i) == "text" and f.canvas.itemcget(i, "state") != "hidden"}
            self.assertNotIn("Te", texts)                                     # off: no tags
            f.close()
        finally:
            F.client_origin_and_size = real
            root.destroy()

    def test_the_setting(self):
        import types
        from imagine_overlay import app as A
        from imagine_overlay.overlays import floating as F
        self.assertFalse(A.GLOBAL_DEFAULTS["colorblind"])
        app = types.SimpleNamespace(settings={"dashboard_theme": "tokyo", "overlays_themed": False, "colorblind": True})
        A.App.apply_overlay_look(app)
        self.assertTrue(F.BADGES["on"])

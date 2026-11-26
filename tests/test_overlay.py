"""Tests for IMAGINE Overlay. Run from the project folder:

    py -3.14 -m unittest discover -s tests -v

The bundle tests need IMAGINATION installed (they are skipped otherwise); none of the tests
need the game running.
"""
import importlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import tkinter as tk
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from imagine_overlay import storage, updater                       # noqa: E402
from imagine_overlay.buffs import icons as IC, sounds, status as B   # noqa: E402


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
        self.assertIn("names no valid bundle", p.stderr)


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
        return self.t.update(fx, left, list(watch), self.table, {}, 300, 60)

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

    def test_no_checksum_no_download(self):
        release = updater.Release("9.9.9", "", "", asset_url="https://github.com/x.zip")
        with self.assertRaises(updater.UpdateError):
            updater.download(release)


if __name__ == "__main__":
    unittest.main()

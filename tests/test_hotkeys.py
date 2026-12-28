"""The app's own hotkeys (hotkeys.py) and what they do (app.py)."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import types
import unittest

from imagine_overlay import app as A, hotkeys as HK


class Combinations(unittest.TestCase):
    def test_the_ones_given_at_first(self):
        keys = HK.defaults()
        self.assertEqual(keys["overlays"], [HK.MOD_CONTROL, 0x48, "Ctrl+H"])   # (Shift+ took capitals from chat)
        self.assertEqual(keys["mute"][2], "Ctrl+M")
        self.assertEqual(keys["teleport1"][1:], [0x70, "Ctrl+F1"])
        self.assertEqual(keys["teleport12"][1:], [0x7B, "Ctrl+F12"])
        self.assertNotIn("window", keys)                       # none until one is set
        self.assertFalse(A.GLOBAL_DEFAULTS["hotkeys_on"])       # off at first

    def test_a_pressed_combination(self):
        self.assertEqual(HK.combination(0x0001, 0x48, "H"), [HK.MOD_SHIFT, 0x48, "Shift+H"])
        self.assertEqual(HK.combination(0x0004 | 0x20000, 0x31, "1"), [HK.MOD_CONTROL | HK.MOD_ALT, 0x31, "Ctrl+Alt+1"])
        self.assertEqual(HK.combination(0, 0x74, "F5"), [0, 0x74, "F5"])     # an F key alone is fine
        self.assertIsNone(HK.combination(0, 0x48, "H"))                      # a letter alone: no

    def test_saved_ones_are_checked(self):
        self.assertEqual(HK.clean({"mute": [6, 77, "Ctrl+Shift+M"], "nope": [4, 1, "x"], "overlays": "bad"}),
                         {"mute": [6, 77, "Ctrl+Shift+M"]})

    def test_the_old_shift_keys_given_at_first_become_ctrl(self):
        saved = {"overlays": [HK.MOD_SHIFT, 0x48, "Shift+H"],        # the old default: moved
                 "teleport3": [HK.MOD_SHIFT, 0x72, "Shift+F3"],
                 "mute": [HK.MOD_SHIFT, 0x4E, "Shift+N"]}            # one the user set: kept
        self.assertEqual(HK.clean(saved), {"overlays": [HK.MOD_CONTROL, 0x48, "Ctrl+H"],
                                           "teleport3": [HK.MOD_CONTROL, 0x72, "Ctrl+F3"],
                                           "mute": [HK.MOD_SHIFT, 0x4E, "Shift+N"]})
        self.assertEqual(HK.clean("bad"), HK.defaults())

    def test_windows_registers_and_lets_go(self):
        hk = HK.Hotkeys()
        self.addCleanup(hk.stop)
        rare = {"window": [HK.MOD_CONTROL | HK.MOD_ALT | HK.MOD_SHIFT, 0x87, "Ctrl+Alt+Shift+F24"]}
        self.assertEqual(hk.apply(rare), [])
        self.assertIsNotNone(hk.thread)
        hk.stop()
        self.assertIsNone(hk.thread)
        again = HK.Hotkeys()                                  # free again once let go
        self.addCleanup(again.stop)
        self.assertEqual(again.apply(rare), [])


class OnlyWhileTheGameIsInFront(unittest.TestCase):
    def test_registered_with_a_game_window_in_front_only(self):
        applied = []
        front = {"on": False}
        app = types.SimpleNamespace(
            settings={"hotkeys_on": True, "hotkeys": HK.defaults()}, hotkey_listening=None,
            game_in_front=lambda: front["on"], hotkeys_live=None, hotkeys_refused=[],
            hotkeys=types.SimpleNamespace(apply=lambda keys: applied.append(bool(keys)) or []))
        A.App._apply_hotkeys(app)
        front["on"] = True
        A.App._apply_hotkeys(app)
        app.settings["hotkeys_on"] = False
        A.App._apply_hotkeys(app)
        self.assertEqual(applied, [False, True, False])     # none, all, none


class Actions(unittest.TestCase):
    def app(self):
        done = []
        s = {"party_focus_hp": False, "teleport_places": ["Home III / Terminal"]}
        client = types.SimpleNamespace(name="Hero", buffs=types.SimpleNamespace(
            unlocked=False, set_unlocked=lambda on: done.append(("unlock", on))))
        app = types.SimpleNamespace(
            settings={"overlays_on": True, "muted": False}, current=None,
            _client_in_front=lambda: client, char_settings=lambda n: s, save_settings=lambda: None,
            _set_overlays=lambda on: done.append(("overlays", on)),
            _set_muted=lambda on: done.append(("mute", on)), toggle_window=lambda: done.append("window"),
            start_kits=lambda c, from_list=False: done.append(("kits", from_list)),
            teleports=types.SimpleNamespace(go=lambda c, place: done.append(("go", place))))
        return app, done, s

    def test_each_hotkey(self):
        app, done, s = self.app()
        for action in ("overlays", "mute", "window", "unlock", "kits", "hp_focus", "teleport1"):
            A.App._hotkey(app, action)
        self.assertEqual(done, [("overlays", False), ("mute", True), "window", ("unlock", True), ("kits", True),
                                ("go", ("Home III", "Terminal"))])
        self.assertTrue(s["party_focus_hp"])

    def test_a_favourite_that_isnt_there_fails_with_a_sound(self):
        from imagine_overlay.buffs import sounds
        played = []
        real = sounds.play
        sounds.play = lambda kind, custom="": played.append(kind)
        self.addCleanup(setattr, sounds, "play", real)
        app, done, s = self.app()
        A.App._hotkey(app, "teleport5")
        self.assertEqual((done, played), ([], ["failed"]))

    def test_mute_silences_every_sound(self):
        from imagine_overlay.buffs import sounds
        calls = []
        real = sounds.winsound.PlaySound
        sounds.winsound.PlaySound = lambda *a: calls.append(a)
        self.addCleanup(setattr, sounds.winsound, "PlaySound", real)
        self.addCleanup(sounds.MUTED.update, on=False)
        sounds.MUTED["on"] = True
        sounds.play("low")
        sounds.play_windows("SystemAsterisk")
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()

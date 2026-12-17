"""Skill cooldowns on the rotation bar (cooldowns.py, buffs/bar.py)."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import copy
import os
import shutil
import struct
import tempfile
import threading
import tkinter as tk
import types
import unittest

from imagine_overlay import app as A, cooldowns as CD, theme as T
from imagine_overlay.buffs import bar as BAR


def fake_client(ready, clock, items=(), passive=(), emotes=()):
    """A client whose skill table has the skills in `ready` ({skill: ready at, game clock}); those
    in `items` are items' skills, in `passive` passive ones, in `emotes` without an effect."""
    from imagine_overlay.switches import DATA
    entries = [(0x1000 + 0x100 * i, n) for i, n in enumerate(ready)]
    memory = {at + CD.READY_AT: struct.pack("<f", ready[n]) for at, n in entries}
    memory.update({at + CD.KIND_AT: struct.pack("<I", (CD.ITEM_KIND << 16 | 1) if n in items else
                                                0 if n in passive else 1) for at, n in entries})
    memory.update({at + DATA: struct.pack("<I", 0x90000 + at) for at, n in entries})
    memory.update({0x90000 + at + CD.EFFECT_AT: struct.pack("<I", 0 if n in emotes else 0x5000)
                   for at, n in entries})
    switches = types.SimpleNamespace(entries=entries, lock=threading.Lock(), on=lambda: [],
                                     skill=lambda n: (f"Skill name {n}", "About it.", 7))
    return types.SimpleNamespace(switches=switches, mem=types.SimpleNamespace(read=lambda at, size: memory[at]),
                                 reads=types.SimpleNamespace(_clock_now=lambda: clock))


class Reading(unittest.TestCase):
    def test_time_left_from_the_games_ready_moment(self):
        client = fake_client({10: 1100.0, 11: 0.0, 12: 950.0}, clock=1000.0)
        self.assertEqual(CD.left_of(client, [10, 11, 12, 99]), {10: 100.0, 11: 0.0, 12: 0.0})
        self.assertEqual(sorted(CD.used(client)), [10, 12])     # 0: never used since login

    def test_own_skills_are_the_table_without_items(self):
        client = fake_client({10: 0.0, 11: 0.0, 12: 0.0}, clock=5.0, items=(11,))
        self.assertEqual(sorted(CD.own(client)), [10, 12])

    def test_active_skills_without_passives_emotes_and_items(self):
        client = fake_client({10: 0.0, 11: 0.0, 12: 0.0, 13: 0.0}, clock=5.0, items=(11,), passive=(12,),
                             emotes=(13,))
        self.assertEqual(CD.active(client), [10])

    def test_learned_full_cooldowns_are_kept(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        path = os.path.join(d, "cooldowns.json")
        learned = CD.Learned(path)
        learned.observe(10, 99.1)
        learned.observe(10, 97.0)                    # a later look: less left, not the full time
        learned.names[10] = ["Gambler's Ruin", 16449]
        learned.save(force=True)
        again = CD.Learned(path)
        self.assertEqual(again.full, {10: 99.1})
        self.assertEqual(again.names, {10: ["Gambler's Ruin", 16449]})

    def test_the_sweep_stays_in_the_icon(self):
        for share in (0.0, 0.25, 0.6, 1.0):
            points = BAR.sweep(10, 20, 30, share)
            xs, ys = points[0::2], points[1::2]
            self.assertTrue(all(10 - 0.01 <= x <= 40.01 for x in xs) and all(20 - 0.01 <= y <= 50.01 for y in ys))


class SkillRow(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        T.setup(self.root)
        self.addCleanup(self.root.destroy)
        self.s = copy.deepcopy(A.CHARACTER_DEFAULTS)
        self.s["cooldown_skills"] = [10, 11]
        blank = tk.PhotoImage(master=self.root, width=1, height=1)
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        self.learned = CD.Learned(os.path.join(d, "cd.json"))
        app = types.SimpleNamespace(root=self.root, is_debuff=lambda sid: False, status_table=lambda: {},
                                    icon_for=lambda *a, **k: blank, skill_icon=lambda *a, **k: blank,
                                    cooldowns=self.learned, casts=None)
        client = fake_client({10: 1042.0, 11: 0.0}, clock=1000.0)
        overlay = types.SimpleNamespace(app=app, client=client, settings=lambda: self.s, unlocked=False,
                                        watch_focus=lambda w: None, panel_is=lambda k: False)
        self.bar = BAR.RotationBar(overlay)
        self.addCleanup(self.bar.close)

    def test_tracked_skills_with_their_time_left(self):
        items = self.bar.cooldowns()
        self.assertEqual([(n, round(left)) for n, _, _, left, _, _ in items], [(10, 42), (11, 0)])
        self.assertEqual(self.learned.full, {10: 42.0})          # learned from the first look
        self.bar.skill_items = items
        self.assertTrue(self.bar.has_content())
        c = T.ReusingCanvas(self.root)
        self.bar.render(c)
        texts = [c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text"]
        self.assertIn("42", texts)
        self.assertIn("ready", texts)
        kinds = [h[4][0] for h in self.bar.hits if isinstance(h[4], tuple)]
        self.assertEqual(kinds, ["cooldown", "cooldown"])        # tooltips for both

    def test_off_or_none_tracked_no_row(self):
        self.s["cooldown_enabled"] = False
        self.assertEqual(self.bar.cooldowns(), [])
        self.s.update(cooldown_enabled=True, cooldown_skills=[])
        self.assertEqual(self.bar.cooldowns(), [])

    def test_the_tooltip_says_when_its_ready(self):
        from imagine_overlay.overlays import tooltip
        app = types.SimpleNamespace(status_table=lambda: {})
        self.assertEqual(tooltip.describe(app, ("cooldown", "Gambler's Ruin", "x"), 42.0)[2], "ready in 42")
        self.assertEqual(tooltip.describe(app, ("cooldown", "Gambler's Ruin", "x"), None)[2], "ready")


class BuffCountdown(unittest.TestCase):
    def test_the_last_five_seconds(self):
        from imagine_overlay.buffs import sounds
        self.assertEqual([sounds.countdown(x) for x in (5.0, 4.0, 3.0, 1.5, 0.3)],
                         [(1, 1000), (2, 500), (3, 333), (4, 250), (5, 200)])
        self.assertIsNone(sounds.countdown(5.4))
        self.assertIsNone(sounds.countdown(0.0))

    def test_a_buff_with_its_own_sound_counts_down_once_per_second(self):
        from imagine_overlay.buffs import overlay as OV, sounds
        from imagine_overlay.buffs.status import Row
        played, later = [], []
        real = sounds.play
        sounds.play = lambda kind, path="": played.append(path)
        self.addCleanup(setattr, sounds, "play", real)
        o = OV.BuffOverlay.__new__(OV.BuffOverlay)
        o.top = types.SimpleNamespace(after=lambda ms, f: (later.append(ms), f()))
        o.app = types.SimpleNamespace(settings={}, overlays_hidden=lambda: False)
        o.read_at = __import__("time").monotonic()
        o.rows = {"you": [Row(7, "Tarukaja", 3.0, 60.0, "critical"), Row(8, "Other", 3.0, 60.0, "critical")]}
        s = {"buff_sounds": {"7": "x.wav"}}
        o.count_down(s)
        o.count_down(s)                                   # the same second: not again
        self.assertEqual(played, ["x.wav"] * 3)           # 3 left: three plays
        self.assertEqual(later, [0, 333, 666])


class Switches(unittest.TestCase):
    def test_greying_out_and_back(self):
        from tkinter import ttk
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        frame = tk.Frame(root)
        check, box = ttk.Checkbutton(frame), ttk.Combobox(frame, state="readonly")
        label = T.label(frame, "Width", fg=T.TEXT)
        T.set_enabled([frame], False)
        self.assertTrue(check.instate(["disabled"]))
        self.assertEqual(str(box.cget("state")), "disabled")
        self.assertEqual(label.cget("fg"), T.FAINT)
        T.set_enabled([frame], True)
        self.assertFalse(check.instate(["disabled"]))
        self.assertEqual(str(box.cget("state")), "readonly")
        self.assertEqual(label.cget("fg"), T.TEXT)

    def test_overlays_hidden_when_switched_off(self):
        app = types.SimpleNamespace(settings={"overlays_on": True})
        self.assertFalse(A.App.overlays_hidden(app))
        app.settings["overlays_on"] = False
        self.assertTrue(A.App.overlays_hidden(app))

    def test_sounds_while_hidden_follow_their_setting(self):
        from imagine_overlay.buffs import overlay as OV
        o = OV.BuffOverlay.__new__(OV.BuffOverlay)
        o.app = types.SimpleNamespace(settings={"sounds_when_hidden": False}, overlays_hidden=lambda: True)
        self.assertFalse(o.sounds_allowed())
        o.app.settings["sounds_when_hidden"] = True
        self.assertTrue(o.sounds_allowed())
        o.app = types.SimpleNamespace(settings={"sounds_when_hidden": False}, overlays_hidden=lambda: False)
        self.assertTrue(o.sounds_allowed())

    def test_windows_sounds_instead_of_the_chimes(self):
        from imagine_overlay.buffs import sounds
        played = []
        real = sounds.winsound.PlaySound
        sounds.winsound.PlaySound = lambda what, flags: played.append((what, bool(flags & sounds.winsound.SND_ALIAS)))
        self.addCleanup(setattr, sounds.winsound, "PlaySound", real)
        self.addCleanup(sounds.WINDOWS.update, on=False)
        sounds.WINDOWS["on"] = True
        sounds.play("low")
        sounds.WINDOWS["on"] = False
        sounds.play("low")
        self.assertEqual(played[0], ("SystemAsterisk", True))
        sounds.WINDOWS.update(on=True, low="Notification.Reminder")
        self.addCleanup(sounds.WINDOWS.update, low="SystemAsterisk")
        sounds.play("low")
        self.assertEqual(played[-1], ("Notification.Reminder", True))     # the one picked
        self.assertTrue(all(isinstance(n, str) and e for n, e in sounds.windows_sounds()))
        self.assertFalse(played[1][1])                     # the app's own chime, a file


if __name__ == "__main__":
    unittest.main()

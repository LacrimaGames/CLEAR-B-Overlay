"""Enemy casts: names from the game's skill file, telling casts apart, learning their time to
land and what they do to you (no game needed)."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import os
import struct
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from imagine_overlay import enemy_casts as E  # noqa: E402

GAME = os.environ.get("IMAGINE_GAME_DIR", "")       # the game's folder, for the test of its skill file


class Names(unittest.TestCase):
    def test_spell_families_get_english_and_element(self):
        s = E.describe(275, "アイスブレス（人修羅）", "\n\nModifier: 405 | Stiffness: 1500")
        self.assertEqual((s.name, s.element, s.modifier), ("Ice Breath", "Ice", 405))
        s = E.describe(1128, "メギドラオン（サタン）", "Modifier: 9999")
        self.assertEqual((s.name, s.element), ("Megidolaon", "Almighty"))

    def test_others_keep_their_name_and_no_element_is_guessed(self):
        s = E.describe(272, "乱入剣（人修羅）", "Modifier: 405")
        self.assertEqual((s.name, s.element, s.modifier), ("乱入剣", None, 405))
        s = E.describe(1385, "ソニックブーム(ノックバックを無効▼)", "")
        self.assertEqual((s.name, s.modifier), ("Sonic Boom", None))

    def test_player_skills_say_their_element(self):
        s = E.describe(5001, "Agi", "Launches a burst of fire at an enemy and inflicts fire-based damage")
        self.assertEqual((s.name, s.element), ("Agi", "Fire"))

    @unittest.skipUnless(GAME and os.path.isfile(os.path.join(GAME, E.SKILL_FILE)), "set IMAGINE_GAME_DIR to the game")
    def test_the_games_skill_file(self):
        raw = E.read_skill_file(os.path.join(GAME, E.SKILL_FILE))
        self.assertGreater(len(raw), 7000)
        self.assertEqual(E.describe(275, *raw[275]).name, "Ice Breath")
        self.assertEqual(raw[5001][0], "Agi")


def action(phase, skill, clock, aim):
    return phase, skill, clock, aim


class Tracking(unittest.TestCase):
    ME = 1000

    def setUp(self):
        d = tempfile.mkdtemp()
        self.learned = E.Learned(os.path.join(d, "casts.json"))
        book = E.SkillBook(os.path.join(d, "names.json"))
        book.skills = {275: E.describe(275, "アイスブレス（人修羅）", "Modifier: 405"),
                       274: E.describe(274, "冥界破（人修羅）", "Modifier: 495")}
        self.watch = E.Watch(book, self.learned)

    def feed(self, steps):
        """steps: [(time, action, my HP)] -> the Casts shown."""
        return [self.watch.update(t, a, self.ME, hp, "Hero") for t, a, hp in steps]

    def states(self, steps):
        """steps -> [(skill name, landing, at me) or None] as each step showed it."""
        out = []
        for t, a, hp in steps:
            c = self.watch.update(t, a, self.ME, hp, "Hero")
            out.append((c.skill.name, c.landing, c.at_me, id(c)) if c else None)
        return out

    def test_a_cast_from_start_to_landing(self):
        shown = self.states([(0.0, action(0, 0, 0, -1), None),
                             (1.0, action(1, 275, 5000, self.ME), 9000),
                             (1.6, action(2, 275, 5000, self.ME), 9000),
                             (2.3, action(5, 275, 6336, self.ME), 9000),
                             (3.6, action(0, 275, 6336, self.ME), 7400)])
        self.assertIsNone(shown[0])
        self.assertEqual(shown[1][:3], ("Ice Breath", False, True))
        self.assertEqual(shown[2][3], shown[1][3])                  # the same cast all along
        self.assertEqual(shown[3][:2], ("Ice Breath", True))
        self.assertIsNone(shown[4])
        self.assertEqual(round(self.learned.cast_ms[275]), 1336)    # from the game's own clock

    def test_what_it_did_to_you_is_learned(self):
        self.feed([(1.0, action(1, 275, 5000, self.ME), 9000),
                   (2.3, action(5, 275, 6300, self.ME), 9000),
                   (2.6, action(5, 275, 6300, self.ME), 7600),          # the hit
                   (3.0, action(0, 275, 6300, self.ME), 7650),          # a regen tick
                   (4.0, action(0, 0, 0, -1), 7700)])
        self.assertEqual(self.learned.damage_of("Hero", 275), 1400)
        cast = self.feed([(10.0, action(1, 275, 9000, self.ME), 7700)])[0]
        self.assertEqual((cast.damage, round(cast.expected, 1)), (1400, 1.3))     # shown on the next one
        self.assertAlmostEqual(cast.progress(10.65), 0.5, places=1)

    def test_aimed_at_someone_else_teaches_no_damage(self):
        self.feed([(1.0, action(1, 274, 100, 2222), 9000),
                   (2.0, action(5, 274, 1500, 2222), 9000),
                   (2.5, action(5, 274, 1500, 2222), 5000),
                   (4.0, action(0, 0, 0, -1), 5000)])
        self.assertIsNone(self.learned.damage_of("Hero", 274))
        self.assertEqual(round(self.learned.cast_ms[274]), 1400)

    def test_the_same_skill_twice_is_two_casts(self):
        shown = self.states([(1.0, action(1, 275, 100, self.ME), None),
                             (2.0, action(5, 275, 1400, self.ME), None),
                             (3.0, action(1, 275, 3000, self.ME), None)])
        self.assertNotEqual(shown[2][3], shown[0][3])
        self.assertFalse(shown[2][1])

    def test_first_seen_landing_teaches_no_time(self):
        shown = self.feed([(1.0, action(5, 275, 1400, self.ME), None)])
        self.assertTrue(shown[0].landing)
        self.assertNotIn(275, self.learned.cast_ms)

    def test_unknown_time_shows_no_fill_yet(self):
        cast = self.feed([(1.0, action(1, 274, 100, self.ME), None)])[0]
        self.assertIsNone(cast.progress(1.5))

    def test_kept_between_starts(self):
        self.learned.saw_cast(275, 1336)
        self.learned.saw_damage("Hero", 275, 1400)
        self.learned.save(force=True)
        again = E.Learned(self.learned.path)
        self.assertEqual((round(again.cast_ms[275]), again.damage_of("Hero", 275)), (1336, 1400))

    def test_a_deleted_character_is_forgotten(self):
        self.learned.saw_damage("Hero", 275, 1400)
        self.learned.saw_damage("Other", 275, 900)
        self.learned.forget("Hero")
        again = E.Learned(self.learned.path)
        self.assertEqual((again.damage_of("Hero", 275), again.damage_of("Other", 275)), (None, 900))

    def test_the_action_is_read_from_the_record(self):
        record = bytearray(0x400)
        struct.pack_into("<I", record, E.ACTION_AT, 0x170002)
        struct.pack_into("<I", record, E.SKILL_AT, 275)
        struct.pack_into("<I", record, E.CLOCK_AT, 1234567)
        struct.pack_into("<i", record, E.AIM_AT, 4242)

        class Mem:
            def read(self, at, size):
                return bytes(record[at:at + size])

        self.assertEqual(E.read_action(Mem(), 0), (2, 275, 1234567, 4242))


if __name__ == "__main__":
    unittest.main()

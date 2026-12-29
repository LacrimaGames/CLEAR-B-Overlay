"""Skill Colours (elements.py, overlays/skill_range.py): how the target reacts to each skill, on the game's skill
bar, on the Rotation Bar and in the rows at the Target Marker."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import copy
import math
import struct
import tkinter as tk
import types
import unittest
from unittest import mock

import test_skill_range as TS
from imagine_overlay import app as A, elements as EL, i18n as L, plugins as PG, previews as PV, reach as R
from imagine_overlay import theme as T, whatsnew as WN
from imagine_overlay.buffs import overlay as OV
from imagine_overlay.buffs.bar import RotationBar
from imagine_overlay.overlays import marker as M, skill_range as SR
from imagine_overlay.world import Unit
from test_skill_range import AGI, ARM_SNIPE, BITE, BOOGIE, GUARD, HEAL, ONI, ROAR, SPREAD

DESPERADO, CURTAIN, TALK, FAR_BUFF = 160744, 160743, 60, 61
GUN, SWORD, ROUNDS, HAT = 2059, 2805, 2729, 11
# {affinity slot: (resistance, special affinity)} of the target: handgun resisted, fire weak, ice reflected ...
SLOTS = {0: (0, 0), 3: (50, 0), 6: (-50, 0), 7: (0, 1002), 8: (0, 1001), 9: (0, 1003), 10: (40, 251), 17: (75, 0)}


class Base(TS.Base):
    def setUp(self):
        super().setUp()
        m = self.memory
        elements = {BOOGIE: EL.WEAPON, AGI: EL.FIRE, ARM_SNIPE: EL.WEAPON, GUARD: EL.ALMIGHTY, HEAL: 15, TS.RUSH: 2, TS.SCOPE: 16}
        for i, (n, what) in enumerate(TS.SKILLS.items()):
            m.pieces[0x20000 + 0x100 * i][R.ELEMENT_AT] = elements[n]
        more = {DESPERADO: (80, 0, 4, EL.WEAPON), CURTAIN: (50, 6, 4, EL.ALMIGHTY), TALK: (20, 6, 8, EL.ALMIGHTY),
                FAR_BUFF: (30, 0, 11, 16)}
        for i, (n, (range_, who, action, element)) in enumerate(more.items()):
            entry, at = 0x40000 + 0x100 * i, 0x48000 + 0x100 * i
            m.pieces[entry] = struct.pack("<9I", 0, 0, 0, n, n, at, 0, 0, 0)
            m.pieces[at] = TS.record(n, range_, who, action)
            m.pieces[at][R.ELEMENT_AT] = element
            self.overlay.client.switches.entries.append((entry, n))
        m.pieces[0x50000] = TS.devil(12, SLOTS)
        self.effects = {}
        self.overlay.client.game = types.SimpleNamespace(character_effects=lambda: {"effects": self.effects})
        self.worn = [GUN]
        self.reach = R.SkillReach(self.overlay)
        self.colours = EL.Reactions(self.overlay, self.reach)
        self.dress(self.colours.weapon)

    def dress(self, weapon):
        """What you have equipped, and the item table's elements."""
        items = {GUN: (5, 0x0D), SWORD: (2, 0x0D), ROUNDS: (0, 0x0E), ROUNDS + 1: (EL.ICE, 0x0E), HAT: (0, 3)}
        weapon.item = items.get
        weapon._bag = lambda: {i: types.SimpleNamespace(item=n, worn=True) for i, n in enumerate(self.worn)} | {
            99: types.SimpleNamespace(item=SWORD, worn=False)}

    def of(self, *skills, after=5.0):
        self.now += after
        return self.colours.of(skills, self.now)


class HowItReacts(unittest.TestCase):
    def test_each_kind(self):
        for numbers, kind in (((0, 0), None), ((50, 0), "resist"), ((-50, 0), "weak"), ((0, 1001), "null"), ((0, 1002), "reflect"),
                              ((0, 1003), "absorb"), ((-50, 1002), "reflect"), ((100, 0), "null"), ((9, 0), None), ((-9, 0), None),
                              ((10, 0), "resist"), ((-10, 0), "weak"), ((-999, 0), "weak"), ((0, 100), None)):
            self.assertEqual(EL.reaction(*numbers), kind, numbers)

    def test_one_that_seldom_happens_doesnt_count(self):
        self.assertEqual([EL.reaction(40, s * 10 + 1) for s in (25, 49, 50, 77)], ["resist", "resist", "null", "null"])
        self.assertEqual([EL.reaction(-50, s * 10 + 2) for s in (30, 75)], ["weak", "reflect"])

    def test_the_colours_shared_and_picked(self):
        app = types.SimpleNamespace(settings={})
        self.assertEqual({k: SR.colour_of(app, k) for k in EL.KINDS}, {**SR.COLOURS, "absorb": SR.COLOURS["null"]})
        app.settings["color_null"] = "#123456"
        self.assertEqual((SR.colour_of(app, "null"), SR.colour_of(app, "absorb"), SR.colour_of(app, "weak")),
                         ("#123456", "#123456", SR.COLOURS["weak"]))


class WhatAGunHits(Base):
    """The element of a weapon-based skill."""

    def test_the_weapon_then_its_ammunition_then_an_effect(self):
        self.assertEqual(self.of(BOOGIE), {BOOGIE: "resist"})    # (handgun)
        self.worn = [HAT, ROUNDS, GUN]                           # (ammunition with no element of its own)
        self.assertEqual(self.of(BOOGIE), {BOOGIE: "resist"})
        self.worn = [ROUNDS + 1, GUN]
        self.assertEqual(self.of(BOOGIE), {BOOGIE: "reflect"})   # (ice)
        self.effects = {"7060": 1, "160": 1}                     # (Flame Bullet)
        self.assertEqual(self.of(BOOGIE, AGI), {BOOGIE: "weak", AGI: "weak"})
        self.effects = {}
        self.assertEqual(self.of(BOOGIE), {BOOGIE: "reflect"})
        self.worn = [SWORD]
        self.assertEqual(self.of(BOOGIE), {})                    # (slash: normal damage)

    def test_every_effect_that_changes_it(self):
        named = {7037: "ice", 7040: "electric", 7041: "force", 7060: "fire", 573: "electric", 577: "almighty", 4005: "fire"}
        slots = {"ice": 7, "electric": 8, "force": 10, "fire": 6, "almighty": 9}
        for effect, name in named.items():
            self.effects = {str(effect): 1}
            self.now += 5
            self.assertEqual(self.colours.weapon.element(self.now) - EL.SLOT_OF, slots[name], effect)

    def test_nothing_equipped_no_colour(self):
        self.worn = []
        self.assertEqual(self.of(BOOGIE), {})

    def test_it_looks_seldom(self):
        looks = []
        self.colours.weapon._bag = lambda: looks.append(1) or {}
        for _ in range(8):
            self.of(BOOGIE, after=0.1)
        self.assertEqual(len(looks), 1)
        self.of(AGI, after=9.0)                                  # (nothing weapon-based asked for: no look)
        self.assertEqual(len(looks), 1)

    def test_an_item_in_the_games_table(self):
        weapon, m = EL.Weapon(self.overlay.client), self.memory
        from imagine_overlay.bundle import reads as RD
        m.pieces[RD.ITEM_DATA] = struct.pack("<I", 0x600000)
        m.pieces[0x600000 + RD.ITEM_MAP] = struct.pack("<I", 0x601000)
        data = bytearray(0x40)
        struct.pack_into("<I", data, 0, GUN)
        data[EL.ITEM_ELEMENT], data[EL.ITEM_KIND] = 5, EL.WEAPON_KIND
        m.pieces.update({0x601000: struct.pack("<5I", 0, 0x602000, 0, 0, 0), 0x604000: data,
                         0x602000: struct.pack("<5I", 0x603000, 0x601000, 0x601000, 3000, 0x604000),
                         0x603000: struct.pack("<5I", 0x601000, 0x602000, 0x601000, GUN, 0x604000)})
        self.assertEqual((weapon.item(GUN), weapon.item(3000), weapon.item(5)), ((5, 0x0D), (0, 0), (0, 0)))
        m.pieces.clear()
        self.assertEqual(weapon.item(GUN), (5, 0x0D))            # (kept)


class WhichSkills(Base):
    def test_attacks_only(self):
        self.assertEqual(self.of(AGI, CURTAIN, DESPERADO, GUARD, HEAL, TALK, TS.SCOPE, FAR_BUFF, 99999),
                         {AGI: "weak", CURTAIN: "absorb", DESPERADO: "resist"})

    def test_only_with_an_enemy_as_the_target(self):
        self.unit = None
        self.assertEqual(self.of(AGI), {})
        self.unit = Unit(5, "Oni", hp=1, max_hp=1, demon_type=99)            # (a type the game's table lacks)
        self.assertEqual(self.of(AGI), {})

    def test_a_target_is_read_once(self):
        self.of(AGI)
        reads = self.memory.reads
        self.of(AGI, after=0.1)
        self.assertEqual(self.memory.reads, reads)

    def test_your_demons(self):
        self.summon()
        for skill, element in ((BITE, EL.MIND), (ROAR, 16), (SPREAD, EL.ELECTRIC)):
            for at, raw in self.memory.pieces.items():
                if 0x314000 <= at < 0x315000 and struct.unpack_from("<I", raw)[0] == skill:
                    raw[R.ELEMENT_AT] = element
        self.assertEqual(self.colours.of_demon(200.0), {2: "resist", 7: "null"})
        for at, raw in self.memory.pieces.items():
            if 0x314000 <= at < 0x315000:
                raw[R.ELEMENT_AT] = EL.WEAPON
        self.reach.demon_skills.known.clear()
        self.assertEqual(self.colours.of_demon(202.0), {})       # (what your demon attacks with isn't known)

    def test_what_belongs_in_the_rows_at_the_target(self):
        rows = [n for n in (AGI, CURTAIN, DESPERADO, GUARD, HEAL, TALK, TS.SCOPE, FAR_BUFF)
                if self.reach.look_at_table(500.0) or EL.at_enemies(self.reach.reach(n))]
        self.assertEqual(rows, [AGI, CURTAIN, DESPERADO])
        self.assertTrue(EL.at_enemies(R.Reach(30, 6, 3, 16)))    # (Dekaja: no colour, but its range counts)
        self.assertFalse(EL.at_enemies(None))


def drawn(c):
    """[(kind, text or outline)] that canvas `c` shows."""
    return [i for i in c.find_all() if c.itemcget(i, "state") != "hidden"]


def words(c):
    return [c.itemcget(i, "text") for i in drawn(c) if c.type(i) == "text" and c.itemcget(i, "fill") != "#000000"]


class OnTheBar(Base):
    def setUp(self):
        super().setUp()
        for part, name in ((SR, "client_origin_and_size"),):
            real = getattr(part, name)
            setattr(part, name, lambda hwnd: TS.AREA)
            self.addCleanup(setattr, part, name, real)
        self.marks = SR.SkillRange(self.overlay)
        self.addCleanup(self.marks.close)
        self.dress(self.marks.colours.weapon)
        self.marks.bar.window = lambda: TS.BAR
        self.marks.bar.rect = lambda bar: (200, 900, 477, 81)

    def show(self):
        self.marks.reach.looked = self.marks.colours.weapon.worn_at = self.marks.colours.weapon.effects_at = -math.inf
        self.marks.show()
        self.root.update()
        return self.marks.visible

    def plugins(self, *on):
        self.app.settings.update({PG.CHOSEN: True, PG.ON: list(on), PG.KNOWN: list(PG.LATER)})

    def test_the_colour_with_the_distance_above_it(self):
        self.assertTrue(self.show())
        self.assertEqual((self.marks.far, self.marks.kinds), ({8: 30, 23: 380}, {8: "resist", 11: "resist"}))
        self.assertEqual(words(self.marks.canvas), ["30", "resist", "resist", "380", "too far"])

    def test_each_plugin_on_its_own(self):
        self.plugins("colours")
        self.assertTrue(self.show())
        self.assertEqual((self.marks.far, self.marks.kinds), ({}, {8: "resist", 11: "resist"}))
        self.assertEqual(self.marks.on_the_row([BOOGIE]), {})
        self.plugins("range")
        self.assertTrue(self.show())
        self.assertEqual((self.marks.far, self.marks.kinds), ({8: 30, 23: 380}, {}))
        self.assertIsNone(self.marks.colours_on_the_row([BOOGIE]))
        self.plugins("combat", "marker")
        self.assertFalse(self.show())

    def test_each_switch(self):
        self.summon()
        for at, raw in self.memory.pieces.items():
            if 0x314000 <= at < 0x315000:
                raw[R.ELEMENT_AT] = EL.FIRE
        self.plugins("colours")
        self.show()
        self.assertEqual(self.marks.kinds, {2: "weak", 3: "weak", 7: "weak", 8: "resist", 11: "resist"})
        self.s["colours_hotbar"] = False
        self.show()
        self.assertEqual(self.marks.kinds, {2: "weak", 3: "weak", 7: "weak"})
        self.s["colours_demon"] = False
        self.assertFalse(self.show())
        self.s["colours_hotbar"] = True
        self.show()
        self.assertEqual(self.marks.kinds, {8: "resist", 11: "resist"})

    def test_a_new_style_or_colour_is_drawn_at_once(self):
        self.show()
        with mock.patch.object(SR, "draw_skill", wraps=SR.draw_skill) as draw:
            self.show()
            self.assertEqual(draw.call_count, 0)
            self.s["colours_style"] = "icon"
            self.show()
            self.assertEqual(draw.call_count, 3)
            self.app.settings["color_resist"] = "#abcdef"
            self.show()
            self.assertEqual(draw.call_count, 6)
        c = self.marks.canvas
        self.assertIn("#abcdef", [c.itemcget(i, "outline") for i in drawn(c) if c.type(i) == "rectangle"])

    def test_the_colours_failing_leaves_the_distances(self):
        self.marks.colours.of = mock.Mock(side_effect=OSError("gone"))
        self.assertTrue(self.show())
        self.assertEqual((self.marks.far, self.marks.kinds), ({8: 30, 23: 380}, {}))


class HowItLooks(TS.Base):
    def canvas(self):
        c = T.ReusingCanvas(self.root)
        c.delete("all")
        return c

    def setUp(self):
        super().setUp()
        self.marks = SR.SkillRange(self.overlay)
        self.addCleanup(self.marks.close)

    def test_everything_stays_in_its_slot(self):
        """Every style, kind, size and language, with and without a distance."""
        for lang in ("en", "es", "pt"):
            L.use(lang)
            for style in SR.STYLES:
                for size in (20, 34, 37, 48, 74):
                    for kind in EL.KINDS:
                        for missing in (None, 1230):
                            c = self.canvas()
                            SR.draw_skill(c, 100, 100, size, self.marks.font, missing, kind, style, "#57d48b")
                            c.finish()
                            for i in drawn(c):
                                x0, y0, x1, y1 = c.bbox(i)
                                slack = 3 + (6 if c.type(i) == "text" and c.itemcget(i, "text").isdigit() else 0)   # (a small slot)
                                self.assertTrue(100 - slack <= x0 and 100 - 3 <= y0 and x1 <= 100 + size + slack and
                                                y1 <= 100 + size + 3, (lang, style, size, kind, missing, c.type(i), c.bbox(i)))
                            c.destroy()

    def test_the_word_and_the_distance(self):
        for style, said in (("frame", ["130", "weak"]), ("sign", ["130"]), ("icon", ["130", "weak"])):
            c = self.canvas()
            SR.draw_skill(c, 0, 0, R.SLOT, self.marks.font, 130, "weak", style, "#57d48b")
            c.finish()
            self.assertEqual(words(c), said, style)

    def test_the_word_is_translated(self):
        for lang in ("es", "pt"):
            L.use(lang)
            for kind in EL.KINDS:
                self.assertNotEqual(L.tr(kind), kind, (lang, kind))
                self.assertIsNotNone(SR._word_font(self.marks.font, R.SLOT, kind, R.SLOT - 7), (lang, kind))

    def test_without_a_kind_it_is_the_plain_mark(self):
        c = self.canvas()
        SR.draw_skill(c, 0, 0, R.SLOT, self.marks.font)
        c.finish()
        self.assertEqual(drawn(c), [])
        with mock.patch.object(SR, "draw_mark") as mark:
            SR.draw_skill(c, 0, 0, R.SLOT, self.marks.font, 50)
        self.assertEqual(mark.call_args.args[1:5], (0, 0, R.SLOT, 50))


class OnTheRow(Base):
    def setUp(self):
        super().setUp()
        self.s["cooldown_skills"] = [BOOGIE, ARM_SNIPE, TS.RUSH]
        for entry, _ in self.overlay.client.switches.entries:
            self.memory.pieces[entry] = self.memory.pieces[entry] + struct.pack("<2f", 0.0, 0.0)
        self.overlay.skill_range = SR.SkillRange(self.overlay)
        self.addCleanup(self.overlay.skill_range.close)
        self.dress(self.overlay.skill_range.colours.weapon)
        self.bar = RotationBar(self.overlay)
        self.addCleanup(self.bar.close)

    def frames(self, left=0.0):
        """The colour of the frame around each skill, in their order; what the row says is in self.said."""
        self.overlay.skill_range.reach.looked = -math.inf
        with mock.patch("imagine_overlay.buffs.bar.CD.left_of", lambda client, skills: {n: left for n in skills}), \
                mock.patch("imagine_overlay.overlays.floating.client_origin_and_size", lambda hwnd: TS.AREA):
            self.bar.show()
        c = self.bar.canvas
        self.said = words(c)
        icon, xs = self.s["bar_icon"], {}
        for i in drawn(c):
            if c.type(i) == "rectangle":
                x0, _, x1, _ = c.coords(i)
                if round(x1 - x0) == icon + 1:                   # (the one around the icon)
                    xs[x0] = c.itemcget(i, "outline")
        return [color for _, color in sorted(xs.items())]

    def test_the_frame_is_the_colour(self):
        self.places[5] = (0.0, 100.0, 0.0)                       # (all in reach)
        self.assertEqual(self.frames(), [SR.COLOURS["resist"], SR.COLOURS["resist"], SR.COLORS["off"]])
        self.assertEqual((self.said.count("resist"), self.said.count("ready")), (2, 3))
        self.unit = None                                         # (no target: as without Skill Colours)
        self.assertEqual(self.frames(), [SR.COLORS["ready"]] * 3)
        self.assertEqual(self.said.count("resist"), 0)

    def test_with_the_distance(self):
        self.assertEqual(self.frames(), [SR.COLOURS["resist"], SR.COLOURS["resist"], SR.FRAME])
        self.assertEqual((self.said.count("30"), self.said.count("380"), self.said.count("resist"), self.said.count("too far")), (1, 1, 2, 1))
        self.assertEqual(self.frames(left=12.0), [SR.FRAME, SR.COLOURS["resist"], SR.FRAME])        # (cooling: no cover)
        self.assertEqual((self.said.count("30"), self.said.count("resist")), (0, 2))

    def test_the_countdown_isnt_covered(self):
        """While a skill cools down, its seconds are beside the word, and drawn over the colour."""
        for icon in (24, 32, 34, 48, 64):
            for style in SR.STYLES:
                self.s["bar_icon"], self.s["colours_style"] = icon, style
                self.frames(left=12.0)
                c, shown = self.bar.canvas, drawn(self.bar.canvas)
                seconds = [i for i in shown if c.type(i) == "text" and c.itemcget(i, "text") == "12"
                           and c.itemcget(i, "fill") == SR.COLORS["text"]]
                self.assertEqual(len(seconds), 3, (icon, style))
                for i in seconds:
                    x0, y0, x1, y1 = c.bbox(i)
                    leading = (y1 - y0) * 0.2                    # (a text's box is taller than its digits)
                    for other in shown[shown.index(i) + 1:]:     # (what is drawn over it)
                        if c.type(other) == "rectangle" and c.itemcget(other, "fill"):
                            a0, b0, a1, b1 = c.coords(other)
                            self.assertTrue(a1 <= x0 or a0 >= x1 or b1 <= y0 or b0 >= y1, (icon, style))
                    for word in shown:
                        if c.type(word) == "text" and c.itemcget(word, "text") == "resist":
                            a0, b0, a1, b1 = c.bbox(word)
                            self.assertTrue(a1 <= x0 or a0 >= x1 or b0 + 2 >= y1 - leading, (icon, style, (y0, y1), (b0, b1)))

    def test_turned_off(self):
        self.places[5] = (0.0, 100.0, 0.0)
        self.s["colours_bar"] = False
        self.assertEqual(self.frames(), [SR.COLORS["ready"]] * 3)


class AtTheTarget(Base):
    """The rows of skills under the target (marker.py): (how much closer you have to be, how it reacts)."""
    YOURS = [(30, "resist"), (None, "resist"), (380, None)]      # (those on the skill bar for enemies: no guard)
    DEMONS = [(None, None), (180, None), (None, None)]

    def setUp(self):
        super().setUp()
        self.marks = self.overlay.skill_range = SR.SkillRange(self.overlay)
        self.addCleanup(self.marks.close)
        self.dress(self.marks.colours.weapon)
        self.marks.bar.window = lambda: TS.BAR

    def rows(self, after=5.0):
        self.now += after
        return [[(s.far, s.kind) for s in row] for row in self.marks.at_the_target(self.now)]

    def plugins(self, *on):
        self.app.settings.update({PG.CHOSEN: True, PG.ON: list(on), PG.KNOWN: list(PG.LATER)})

    def test_your_skills_and_your_demons(self):
        self.assertEqual(self.rows(), [self.YOURS])              # (no demon summoned)
        self.summon()
        self.assertEqual(self.rows(), [self.YOURS, self.DEMONS])
        self.assertEqual([s.icon for s in self.marks.at_the_target(self.now)[1]], [10090, 15206, 16501])

    def test_only_yours_or_only_your_demons(self):
        self.s["marker_skills_of"] = "demon"
        self.assertEqual(self.rows(), [])                        # (none summoned)
        self.summon()
        self.assertEqual(self.rows(), [self.DEMONS])
        self.s["marker_skills_of"] = "player"
        self.assertEqual(self.rows(), [self.YOURS])

    def test_from_the_skill_bar_whatever_the_rotation_bar_has(self):
        """The skills tracked on the Rotation Bar don't matter here: most players track none, and only the
        demon's row showed for them."""
        for tracked in ([], [GUARD], [AGI]):
            self.s["cooldown_skills"] = tracked
            self.assertEqual(self.rows(), [self.YOURS], tracked)
        self.marks.bar.window = lambda: 0                        # (the skill bar closed: the last ones stay)
        self.assertEqual(self.rows(), [self.YOURS])

    def test_with_each_plugin(self):
        far, kinds = [(m, None) for m, _ in self.YOURS], [(None, k) for _, k in self.YOURS]
        self.plugins("marker", "range")
        self.assertEqual(self.rows(), [far])
        self.plugins("marker", "colours")
        self.assertEqual(self.rows(), [kinds])
        self.s["colours_marker"] = False                         # (nothing to say about them)
        self.assertEqual(self.rows(), [])
        self.plugins("marker", "range", "colours")
        self.assertEqual(self.rows(), [far])
        self.plugins("marker")
        self.assertEqual(self.rows(), [])

    def test_turned_off_or_without_a_target(self):
        self.s["marker_skills"] = False
        self.assertEqual(self.rows(), [])
        self.s["marker_skills"], self.unit = True, None
        self.assertEqual(self.rows(), [])

    def test_at_most_eight(self):
        with mock.patch.object(SR, "AT_THE_TARGET", 2):
            self.assertEqual(self.rows(), [self.YOURS[:2]])


class UnderTheTarget(unittest.TestCase):
    def setUp(self):
        from test_target_marker import Base as Marker
        case = self.case = Marker("setUp")
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.marker, self.s = case.marker, case.s
        blank = tk.PhotoImage(master=case.root, width=1, height=1)
        case.app.skill_icon = lambda number, size=17: blank
        self.rows = ((SR.Shown(1, 130, "resist"), SR.Shown(2, None, "weak"), SR.Shown(3, 40, None)), (SR.Shown(4, None, None),))
        self.asked = []
        case.overlay.skill_range = types.SimpleNamespace(at_the_target=lambda now: self.asked.append(now) or self.rows)

    def bit(self):
        return self.marker.bits["skills"]

    def test_under_its_feet_in_every_style(self):
        for style in M.STYLES:
            self.s["marker_style"] = style
            self.assertTrue(self.case.follow())
            self.assertIn("skills", self.case.shown())
            c = self.bit().canvas
            self.assertEqual(words(c), ["130", "resist", "weak", "40", "too far"])
            top = self.bit().at[1]
            for name, bit in self.marker.bits.items():
                if bit.shown and name != "skills" and name != "head":
                    self.assertGreaterEqual(top + 12, bit.at[1] + bit.size[1], (style, name))   # (beneath: the pad)
            self.assertGreater(top, self.marker.bits["head"].at[1])

    def test_it_follows_without_asking_or_drawing_every_time(self):
        self.case.follow()
        at, asked = self.bit().at, len(self.asked)
        with mock.patch.object(M, "draw_skills", wraps=M.draw_skills) as draw:
            for i in range(5):
                self.case.places[5] = (10.0 * i, 0.0, 0.0)
                self.case.follow(0.015)
            self.assertEqual((draw.call_count, len(self.asked)), (0, asked))
            self.assertNotEqual(self.bit().at, at)
            self.rows = self.rows[:1]
            self.case.follow(M.SAYS_EVERY)
            self.assertEqual(draw.call_count, 1)

    def test_none_without_rows_out_of_view_or_without_a_target(self):
        self.case.follow()
        self.rows = ()
        self.case.follow()
        self.assertNotIn("skills", self.case.shown())
        self.rows = ((SR.Shown(1, 130, None),),)
        self.case.follow()
        self.assertIn("skills", self.case.shown())
        self.case.places[5] = (-4000.0, 200.0, 0.0)
        self.case.follow()
        self.case.follow()
        self.assertEqual(self.case.shown(), {"head"})
        self.case.places[5] = (0.0, 0.0, 0.0)
        self.case.follow()
        self.case.overlay.target.unit = None
        self.case.follow()
        self.assertEqual(self.case.shown(), set())

    def test_never_out_of_the_game_window(self):
        from test_target_marker import AREA
        lowest = 0
        for size in (60, 100, 200):
            self.s["marker_skills_size"] = size
            for x in range(-420, 421, 140):
                for y in (*range(-420, 0, 30), 0, 800):
                    self.case.places[5] = (float(x), float(y), 0.0)
                    self.case.follow(0.016)
                    bit = self.marker.bits.get("skills")
                    if bit is not None and bit.shown:
                        (left, top), (w, h) = bit.at, bit.size
                        self.assertTrue(AREA[0] <= left and AREA[1] <= top and left + w <= AREA[0] + AREA[2]
                                        and top + h <= AREA[1] + AREA[3], (size, x, y))
                        self.assertEqual((w, h), M.skills_size(self.rows, size / 100), (size, x, y))        # (whole)
                        lowest = max(lowest, top + h)
        self.assertGreaterEqual(lowest, AREA[1] + AREA[3] - M.MARGIN)           # (it did get to the edge)

    def test_its_size(self):
        self.case.follow()
        w, h = self.bit().size
        self.s["marker_skills_size"] = 200
        self.case.follow()
        self.assertGreater(self.bit().size[0], 1.8 * w)
        self.assertEqual(M.skills_size(self.rows, 1.0), (3 * M.SKILL + 2 * M.SKILL_GAP, 2 * M.SKILL + M.SKILL_GAP))

    def test_the_mouse_goes_through_it(self):
        import ctypes
        self.case.follow()
        style = ctypes.windll.user32.GetWindowLongW(ctypes.c_void_p(TS.toplevel_hwnd(self.bit().top)), -20)
        self.assertTrue(style & 0x20)


class InTheApp(unittest.TestCase):
    def test_its_settings_and_its_place(self):
        d = A.CHARACTER_DEFAULTS
        self.assertTrue(all(d[k] for k in ("colours_hotbar", "colours_demon", "colours_bar", "colours_marker", "marker_skills")))
        self.assertEqual((d["colours_style"], tuple(A.CHOICES["colours_style"])), ("frame", SR.STYLES))
        self.assertEqual({k: A.GLOBAL_DEFAULTS[f"color_{k}"] for k in SR.COLOURS}, dict.fromkeys(SR.COLOURS, ""))
        own = PG.BY_KEY["colours"]
        self.assertEqual((own.kinds, own.overlay_tabs, PG.LATER["colours"]), (("skill_colours",), ("skill_colours",), "combat"))
        self.assertEqual((OV.OF_ANOTHER["colours_bar"], PG.used("colours", {"characters": {"Hero": {}}})), ("colours", "new"))
        title, _, options = dict(zip(A.App.PREVIEW_TABS, A.App.OVERLAY_CARDS))["skill_colours"]
        self.assertEqual((title, [k for k, kind, _ in options if kind == "color"]), ("Skill Colours", list(SR.COLOURS)))
        self.assertIn(("skill_colours", "Skill Colours"), A.App.OVERLAY_TABS)
        self.assertIn(("skill_colours",), [s[2] for s in WN.STEPS if s[0] == "1.23.0"])
        self.assertIn(("skill_colours",), [s[1] for s in PG.GUIDES["colours"]])
        self.assertIn("skill_colours", WN.SPOTS)
        self.assertEqual(A._clean("marker_skills_size", 5000), 200)
        self.assertEqual((A._clean("colours_style", "none"), d["marker_skills_of"]), ("frame", "both"))
        self.assertEqual(list(A.CHOICES["marker_skills_of"].values()),
                         ["Player skill effectiveness", "Demon skill effectiveness", "Both"])

    def test_options_of_two_plugins_only_with_both(self):
        settings = {**A.load_settings(), PG.CHOSEN: True, PG.ON: list(PG.KEYS), PG.KNOWN: list(PG.LATER)}
        with mock.patch.object(A, "load_settings", lambda: settings), mock.patch.object(A.App, "scan", lambda self: None):
            app = A.App(show=False)
        self.addCleanup(app.root.destroy)
        for on, there in ((PG.KEYS, True), (("marker", "range"), True), (("marker", "colours"), True), (("marker",), False)):
            app.settings.update({PG.CHOSEN: True, PG.ON: list(on), PG.KNOWN: list(PG.LATER)})
            app.ov_ticks, app.ov_vars, frame = {}, {}, tk.Frame(app.root)
            title, text, options = dict(zip(A.App.PREVIEW_TABS, A.App.OVERLAY_CARDS))["marker"]
            app._option_card(frame, title, text, options)
            self.assertEqual("marker_skills" in app.ov_ticks, there, on)
            self.assertEqual("marker_skills_of" in app.ov_vars, there, on)
            self.assertIn("marker_offscreen", app.ov_ticks)
            said = [w.cget("text") for w in T.descendants(frame)] if hasattr(T, "descendants") else []
            self.assertTrue(not said or ("Skills under your target" in said) == there)
        for on, there in ((("colours", "marker"), True), (("colours",), False)):
            app.settings[PG.ON] = list(on)
            app.ov_ticks, app.ov_vars = {}, {}
            app._option_card(tk.Frame(app.root), *dict(zip(A.App.PREVIEW_TABS, A.App.OVERLAY_CARDS))["skill_colours"])
            self.assertEqual("colours_marker" in app.ov_ticks, there, on)


class TheListBoxes(unittest.TestCase):
    def test_each_shows_its_longest_option_in_full(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        self.addCleanup(L.use, L.current())
        font = T.Font(font=T.FONT)
        for lang in ("en", "es", "pt"):
            L.use(lang)
            for key, values in A.CHOICES.items():
                room = A.App._wide(values) * font.measure("0")
                for text in values.values():
                    self.assertLessEqual(font.measure(L.tr(text)), room, (lang, key, text))


class ThePreviews(TS.ThePreview):
    def draw(self, stage=1, kind="skill_colours"):
        self.pv.started = PV.time.monotonic() - PV.STAY * stage - 1
        self.pv.draw(kind, self.c)
        return words(self.c)

    def test_only_the_selected_style(self):
        for style in SR.STYLES:
            self.s["colours_style"] = style
            with mock.patch.object(SR, "draw_skill", wraps=SR.draw_skill) as draw:
                self.draw()
            self.assertEqual({c.args[7] if len(c.args) > 7 else c.kwargs.get("style") for c in draw.call_args_list}, {style})

    def test_each_part_while_it_is_turned_on(self):
        said = self.draw()
        self.assertTrue({"weak", "resist", "null", "absorb", "reflect"} <= set(said))
        self.assertIn("The game’s skill bar, with Skill Range", said)
        self.assertIn("130", said)
        self.pv.app.settings.update({PG.CHOSEN: True, PG.ON: ["colours", "combat"], PG.KNOWN: list(PG.LATER)})
        said = self.draw()
        self.assertTrue("The game’s skill bar" in said and "130" not in said)
        self.s["colours_hotbar"] = self.s["colours_demon"] = self.s["colours_bar"] = False
        said = self.draw()
        self.assertIn("Skills on the game’s skill bar are not coloured.", said)
        self.assertIn("Skills on the Rotation Bar are not coloured.", said)
        self.assertFalse(self.pv._overlay().bar.kinds or self.pv._overlay().bar.skill_items)

    test_more_skills_are_too_far_as_the_target_moves_away = None

    def test_it_fits_beside_the_settings(self):
        for lang in ("en", "es", "pt"):
            L.use(lang)
            for on in (True, False):
                self.s["colours_hotbar"] = self.s["colours_demon"] = self.s["colours_bar"] = on
                self.draw(2)
                self.assertLessEqual(self.c.bbox("all")[2], 390, (lang, on))

    def test_the_rows_at_the_sample_target(self):
        said = self.draw(kind="marker")
        self.assertTrue({"130", "resist", "240", "too far", "weak"} <= set(said))
        self.s["marker_skills_of"] = "demon"
        said = self.draw(kind="marker")
        self.assertTrue("240" in said and "130" not in said)
        self.s["marker_skills_of"] = "player"
        said = self.draw(kind="marker")
        self.assertTrue("130" in said and "240" not in said)
        self.pv.app.settings.update({PG.CHOSEN: True, PG.ON: ["marker", "colours"], PG.KNOWN: list(PG.LATER)})
        said = self.draw(kind="marker")
        self.assertTrue("resist" in said and "130" not in said)
        self.pv.app.settings[PG.ON] = ["marker"]
        self.assertNotIn("resist", self.draw(kind="marker"))
        self.pv.app.settings[PG.ON] = ["marker", "range"]
        self.s["marker_skills"] = False
        self.assertNotIn("130", self.draw(kind="marker"))

    def test_the_rows_fit_at_every_size(self):
        for size in (60, 100, 200):
            self.s["marker_skills_size"] = size
            self.draw(kind="marker")
            x0, y0, x1, y1 = self.c.bbox("all")
            self.assertTrue(x1 <= int(self.c["width"]) + 2 and y1 <= int(self.c["height"]) + 2, (size, x1, y1))


if __name__ == "__main__":
    unittest.main()

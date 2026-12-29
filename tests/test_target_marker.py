"""The Target Marker (overlays/marker.py): where a demon is on the screen, how large it is, which targets
get a marker, its three looks, the arrow to a target out of view, and that the mouse always goes through
it. A made-up camera and made-up memory; no window is shown."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import ctypes
import ctypes.wintypes as W
import math
import os
import struct
import tkinter as tk
import types
import unittest
from unittest import mock

from imagine_overlay import app as A, plugins as PG, previews as PV, refresh as R, theme as T, whatsnew as WN
from imagine_overlay.buffs import overlay as OV
from imagine_overlay.overlays import clock as CL, marker as M
from imagine_overlay.storage import asset
from imagine_overlay.winutil import WS_EX_NOACTIVATE, WS_EX_TRANSPARENT, keep_on_top, move_window, toplevel_hwnd
from imagine_overlay.world import Unit

AREA = (100, 50, 640, 400)               # the game window's inside on the screen


def camera(x, y, z, pitch, f=1.9, w=AREA[2], h=AREA[3]):
    """The 16 numbers of a camera at (x, y, z) that looks along +y, `pitch` down."""
    c, s = math.cos(pitch), math.sin(pitch)
    ahead, up, right, a = (0, c, -s), (0, s, c), (1, 0, 0), w / h
    far = lambda v: -(v[0] * x + v[1] * y + v[2] * z)
    return [*(v * f / a for v in right), far(right) * f / a, *(v * f for v in up), far(up) * f,
            *ahead, far(ahead), *ahead, far(ahead)]


CAMERA = camera(0, -700, 300, 0.35)


class OnTheScreen(unittest.TestCase):
    def setUp(self):
        self.view = M.View(CAMERA, 640, 400)

    def test_ahead_is_the_middle_and_right_is_right(self):
        at = self.view.point(0, -700 + 1000, 300 - 1000 * math.tan(0.35))
        self.assertAlmostEqual(at[0], 320, 3)
        self.assertAlmostEqual(at[1], 200, 3)
        self.assertGreater(self.view.point(50, 0, 0)[0], 320)
        self.assertLess(self.view.point(0, 0, 200)[1], self.view.point(0, 0, 0)[1])      # (up is up)

    def test_behind_the_camera_is_nowhere(self):
        self.assertIsNone(self.view.point(0, -1500, 0))
        self.assertIsNone(self.view.ring(0, -1500, 0, 50))
        self.assertEqual(self.view.across(0, -1500, 0), 0.0)

    def test_a_ring_on_the_ground_is_flat_and_as_wide_as_the_demon(self):
        x, y, rx, ry = self.view.ring(0, 0, 0, 60)
        left, right = self.view.point(-60, 0, 0), self.view.point(60, 0, 0)
        self.assertAlmostEqual(2 * rx, right[0] - left[0], 2)
        self.assertAlmostEqual(x, 320, 3)
        self.assertLess(ry, rx)
        self.assertGreater(ry, 0)

    def test_the_way_to_what_is_out_of_view(self):
        self.assertLess(self.view.toward(-3000, 0, 0)[0], 0)
        self.assertGreater(self.view.toward(3000, 0, 0)[0], 0)
        dx, dy = self.view.toward(10, -3000, 0)             # (behind you: down, never up)
        self.assertGreater(dy, abs(dx))

    def test_the_arrow_sits_at_the_edge_it_points_to(self):
        size = lambda side: M.edge_size(side, 1.0)
        for direction, side in (((-1, 0), "left"), ((1, 0.1), "right"), ((0.1, 1), "down"), ((0, -1), "up"), ((0, 0), "down")):
            got, x, y = M.edge_spot(*direction, 640, 400, size)
            w, h = size(got)
            self.assertEqual(got, side, direction)
            self.assertTrue(M.MARGIN <= x <= 640 - w - M.MARGIN and M.MARGIN <= y <= 400 - h - M.MARGIN, (side, x, y))
        self.assertEqual(M.edge_spot(-1, 0, 640, 400, size)[1], M.MARGIN)


class HowLarge(unittest.TestCase):
    def test_a_body_from_its_points(self):
        points = [(0, 0, 10), (20, 0, 100), (-20, 0, 210), (0, 20, 50), (0, -20, 60)]
        height, half = M.Bodies.measure(points, 0)
        self.assertEqual(height, 210)
        self.assertTrue(25 <= half <= 60, half)
        self.assertEqual(M.Bodies.measure([(x, y, z + 500) for x, y, z in points], 500)[0], 210)     # (on a hill)
        self.assertIsNone(M.Bodies.measure([(0, 0, 5)], 0))
        self.assertIsNone(M.Bodies.measure([(0, 0, -5), (1, 0, -9)], 0))

    def test_the_middle_of_a_few_looks_counts(self):
        """One that attacks is taller, one lying down flatter: neither makes the marker jump."""
        bodies, tops = M.Bodies(), iter((210, 400, 205, 30, 215, 208, 212))
        reads = types.SimpleNamespace(hit_spheres=lambda eid: {"spheres": [("a", (0, 0, 1)), ("b", (30, 0, next(tops)))]})
        self.assertEqual(bodies.of(7), M.BODY)
        now = 0.0
        for _ in range(M.BODY_LOOKS):
            self.assertTrue(bodies.wants(7, now))
            bodies.look(reads, 1, 7, 0, now)
            self.assertFalse(bodies.wants(7, now + M.BODY_EVERY / 2))
            now += M.BODY_EVERY + 0.01
        self.assertEqual(bodies.of(7)[0], 210)
        self.assertFalse(bodies.wants(7, now + 100))         # (known well enough: no more of these reads)
        self.assertTrue(bodies.wants(8, now))

    def test_a_demon_without_a_body_keeps_the_usual_size(self):
        bodies = M.Bodies()
        for got in (None, {}, {"spheres": []}):
            bodies.look(types.SimpleNamespace(hit_spheres=lambda eid, g=got: g), 1, 7, 0, 0.0)
        self.assertEqual(bodies.of(7), M.BODY)


class Memory:
    """Made-up memory: the camera at 0x1000, the target's number at 0x2000 + PLAYER_TARGET, objects."""

    def __init__(self):
        self.objects, self.target, self.camera, self.reads = {}, -1, CAMERA, 0

    def read(self, at, n):
        from imagine_overlay import bundle as B
        self.reads += 1
        if at == 0x1000 + B.reads.WORLD_TO_SCREEN:
            return struct.pack("<16f", *self.camera)
        if at == 0x2000 + B.reads.PLAYER_TARGET:
            return struct.pack("<i", self.target)
        for eid, (base, place) in self.objects.items():
            if at == base + M.ID_AT:
                return struct.pack("<I", eid) + bytes(M.PLACE_AT - M.ID_AT - 4) + struct.pack("<3f", *place)
        raise OSError(at)


class TheReads(unittest.TestCase):
    def setUp(self):
        from imagine_overlay import bundle as B
        self.memory, self.asked = Memory(), []
        self.memory.objects = {5: (0x5000, (1.0, 2.0, 3.0))}

        def entity(manager, eid):
            self.asked.append(eid)
            return self.memory.objects.get(eid, (None,))[0]
        reads = types.SimpleNamespace(camera=lambda: {"camera": 0x1000}, _entity=entity,
                                      subsystem=lambda n: {B.reads.PLAYER: 0x2000, B.reads.ENTITY_MANAGER: 0x3000}[n])
        self.eye = M.Eye(types.SimpleNamespace(reads=reads, mem=self.memory))

    def test_the_camera_the_target_and_a_place(self):
        self.memory.target = 5
        self.assertAlmostEqual(self.eye.matrix(1.0)[0], CAMERA[0], 5)
        self.assertEqual(self.eye.target(1.0), 5)
        self.assertEqual(self.eye.place(5, 1.0), (1.0, 2.0, 3.0))

    def test_an_object_is_looked_for_once(self):
        for i in range(50):
            self.eye.place(5, i / 60)
        self.assertEqual(self.asked, [5])

    def test_another_ones_object_is_never_taken_for_it(self):
        self.eye.place(5, 1.0)
        self.memory.objects = {6: (0x5000, (9.0, 9.0, 9.0))}        # (5 is gone, 6 was put in its place)
        self.assertIsNone(self.eye.place(5, 1.1))
        self.assertEqual(self.eye.place(6, 1.2), (9.0, 9.0, 9.0))

    def test_one_out_of_reach_isnt_looked_for_with_every_picture(self):
        for i in range(60):
            self.assertIsNone(self.eye.place(99, 10 + i / 60))
        self.assertLess(len(self.asked), 12)

    def test_numbers_that_make_no_sense_show_nothing(self):
        self.memory.camera = [math.nan] * 16
        self.assertIsNone(self.eye.matrix(1.0))
        self.memory.objects = {5: (0x5000, (math.inf, 0.0, 0.0))}
        self.assertIsNone(self.eye.place(5, 1.0))


def window_rect(top):
    """(x, y, w, h) of a Tk toplevel, as Windows has it."""
    r = W.RECT()
    ctypes.windll.user32.GetWindowRect(W.HWND(toplevel_hwnd(top)), ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        T.setup(self.root)
        self.addCleanup(self.root.destroy)
        self.s = dict(A.CHARACTER_DEFAULTS)
        self.unit = Unit(5, "Oni", hp=620, max_hp=1000, demon_type=1)
        self.frame_on = True
        self.app = types.SimpleNamespace(root=self.root, settings={})
        client = types.SimpleNamespace(hwnd=1, name="Hero", label=lambda: "Hero", mem=None, reads=None)
        self.overlay = types.SimpleNamespace(
            app=self.app, client=client, settings=lambda: self.s, unlocked=False, watch_focus=lambda w: None,
            panel_is=lambda kind: False, close_panel=lambda kind: None, me=1,
            target=types.SimpleNamespace(enabled=lambda: self.frame_on, unit=self.unit))
        real = M.client_origin_and_size
        M.client_origin_and_size = lambda hwnd: AREA
        self.addCleanup(setattr, M, "client_origin_and_size", real)
        self.marker = M.TargetMarker(self.overlay)
        self.addCleanup(self.marker.close)
        self.marker.bodies.seen[1] = [(200.0, 70.0)] * M.BODY_LOOKS
        self.places = {1: (0.0, -300.0, 0.0), 5: (0.0, 0.0, 0.0)}
        self.marker.eye.place = lambda eid, now: self.places.get(eid)
        self.marker.eye.matrix = lambda now: CAMERA
        self.now = 100.0
        self.marker.show()

    def follow(self, after=1.0):
        self.now += after
        got = self.marker.follow(self.now)
        self.root.update()
        return got

    def shown(self):
        return {name for name, bit in self.marker.bits.items() if bit.shown}

    def texts(self, name="head"):
        c = self.marker.bits[name].canvas
        return [c.itemcget(i, "text") for i in c.find_all()
                if c.type(i) == "text" and c.itemcget(i, "state") != "hidden"]


class WhoGetsOne(Base):
    def test_an_enemy_that_lives(self):
        self.assertTrue(self.follow())
        self.assertTrue(self.marker.visible)
        self.assertEqual(self.texts(), ["Oni", "62%"])

    def test_not_a_player_nor_nobody_nor_a_dead_one(self):
        self.follow()
        for unit in (None, Unit(5, "Hero", hp=100, max_hp=100), Unit(5, "Oni", hp=0, max_hp=1000, demon_type=1)):
            self.overlay.target.unit = unit
            self.assertFalse(self.follow(), unit)
            self.assertEqual(self.shown(), set())
            self.assertFalse(self.marker.visible)

    def test_not_out_of_the_clients_reach(self):
        del self.places[5]
        self.assertFalse(self.follow())

    def test_nothing_while_hidden_off_unlocked_or_without_its_plugin(self):
        self.follow()
        self.marker.hide()                       # (the game isn't in front, a conversation: BuffOverlay._hide)
        self.assertEqual(self.shown(), set())
        self.assertFalse(self.follow())
        self.marker.show()
        self.assertTrue(self.follow())
        self.overlay.unlocked = True
        self.marker.show()
        self.assertFalse(self.follow())
        self.overlay.unlocked, self.s["marker_enabled"] = False, False
        self.marker.show()
        self.assertFalse(self.follow())
        self.s["marker_enabled"] = True
        self.app.settings.update({PG.CHOSEN: True, PG.ON: ["clock"], PG.KNOWN: list(PG.LATER)})
        self.marker.show()
        self.assertFalse(self.follow())

    def test_with_the_target_frame_off_it_finds_the_target_itself(self):
        self.frame_on, self.overlay.target.unit = False, None
        self.marker.eye.target = lambda now: 5
        with mock.patch.object(M.world, "target", return_value=self.unit) as asked:
            self.assertTrue(self.follow())
            self.assertTrue(self.follow(0.016))
            self.assertEqual(asked.call_count, 1)            # (its name isn't read with every picture)
            self.marker.eye.target = lambda now: -1
            asked.return_value = None
            self.assertFalse(self.follow(M.TARGET_EVERY))

    def test_without_combat_overlays_too(self):
        """(nothing reads the target for the target frame then: it finds it itself)"""
        self.overlay.target.unit = None
        self.app.settings.update({PG.CHOSEN: True, PG.ON: ["marker"], PG.KNOWN: list(PG.LATER)})
        self.marker.eye.target = lambda now: 5
        with mock.patch.object(M.world, "target", return_value=self.unit):
            self.marker.show()
            self.assertTrue(self.follow())
        self.assertEqual(self.texts(), ["Oni", "62%"])

    def test_a_failing_read_only_hides_it(self):
        self.follow()

        def fails(now):
            raise OSError("a loading screen")
        self.marker.eye.matrix = fails
        self.assertFalse(self.follow())
        self.assertEqual(self.shown(), set())


class WhereAndHow(Base):
    def middle(self, name):
        bit = self.marker.bits[name]
        return bit.at[0] - AREA[0] + bit.size[0] / 2, bit.at[1] - AREA[1] + bit.size[1] / 2

    def test_the_parts_of_each_style(self):
        for style, parts in (("ring", {"head", "ring"}), ("corners", {"head", *(f"corner{i}" for i in range(4))}),
                             ("plate", {"head"}), ("ring", {"head", "ring"})):
            self.s["marker_style"] = style
            self.assertTrue(self.follow())
            self.assertEqual(self.shown(), parts, style)

    def test_the_ring_at_its_feet_the_rest_over_its_head(self):
        view = M.View(CAMERA, AREA[2], AREA[3])
        self.follow()
        x, y, _, _ = view.ring(0, 0, 0, 70)
        for got, want in zip(self.middle("ring"), (x, y)):
            self.assertAlmostEqual(got, want, delta=1.5)
        head, top = self.marker.bits["head"], view.point(0, 0, 200)
        self.assertAlmostEqual(self.middle("head")[0], top[0], delta=1.5)
        self.assertAlmostEqual(head.at[1] + head.size[1] - AREA[1], top[1] - M.GAP, delta=1.5)

    def test_the_corners_are_around_all_of_it(self):
        self.s["marker_style"] = "corners"
        self.follow()
        view = M.View(CAMERA, AREA[2], AREA[3])
        size, pad, _ = M.corner_size(1.0)                    # (a corner's point is `pad` from its window's edge)
        first, last = (self.marker.bits[f"corner{i}"].at for i in (0, 3))
        left, top = first[0] - AREA[0] + pad, first[1] - AREA[1] + pad
        right, low = last[0] - AREA[0] + size - pad, last[1] - AREA[1] + size - pad
        self.assertLess(left, view.point(-60, 0, 100)[0])
        self.assertGreater(right, view.point(60, 0, 100)[0])
        self.assertLess(top, view.point(0, 0, 200)[1])
        self.assertGreater(low, view.point(0, 0, 0)[1])

    def test_it_moves_with_the_demon_without_being_drawn_again(self):
        self.follow()
        at = self.marker.bits["head"].at
        with mock.patch.object(M, "draw_head", side_effect=AssertionError("drawn again")):
            self.places[5] = (40.0, 0.0, 0.0)
            self.assertTrue(self.follow(0.016))
        self.assertGreater(self.marker.bits["head"].at[0], at[0])

    def test_windows_has_every_part_where_it_belongs(self):
        """(What the marker means is one thing: Windows refused every move for a while, and all of them
        stayed where they first showed.)"""
        for style in M.STYLES:
            self.s["marker_style"], self.places[5] = style, (0.0, 0.0, 0.0)
            self.follow()
            first = {name: window_rect(self.marker.bits[name].top) for name in self.shown()}
            for x, y in ((40.0, 0.0), (-50.0, 60.0), (10.0, 120.0)):
                self.places[5] = (x, y, 0.0)
                self.follow(0.016)
                for name in self.shown():
                    bit = self.marker.bits[name]
                    self.assertEqual(window_rect(bit.top), (*bit.at, *bit.size), f"{style}: {name}")
                    self.assertNotEqual(window_rect(bit.top)[:2], first[name][:2], f"{style}: {name}")

    def test_the_plate_says_it_in_numbers(self):
        self.s["marker_style"] = "plate"
        self.follow()
        texts = self.texts()
        for text in ("Oni", "62%", "620 / 1,000", "↔ 300"):
            self.assertIn(text, texts)

    def test_the_distance_follows_the_target_frames_range(self):
        for most, color in ((0, None), (200, M.COLORS["blink"]), (400, M.COLORS["ready"])):
            self.s["target_range"], self.marker.says = most, None
            self.follow()
            self.assertEqual(self.marker.says[2].far_color, color, most)

    def test_the_hp_is_the_freshest_there_is(self):
        self.unit.record = 0x7000
        hp = [310]
        self.overlay.client.mem = types.SimpleNamespace(read=lambda at, n: struct.pack("<ii", 1000, hp[0]))
        self.follow()
        self.assertEqual(self.texts(), ["Oni", "31%"])
        hp[0] = 0                                # (dead before the target frame knows)
        self.assertFalse(self.follow())

    def test_size_and_colour(self):
        self.follow()
        w, h = self.marker.bits["head"].size
        self.s["marker_size"], self.app.settings["color_marker"] = 200, "#ff9d2e"
        self.follow()
        head = self.marker.bits["head"]
        self.assertGreater(head.size[0], 1.6 * w)
        self.assertGreater(head.size[1], 1.6 * h)
        colors = {head.canvas.itemcget(i, "outline") for i in head.canvas.find_all() if head.canvas.type(i) == "rectangle"}
        self.assertIn("#ff9d2e", colors)

    def test_nothing_reaches_out_of_the_game_window(self):
        """Next to it is another program, or the other screen."""
        for style in M.STYLES:
            for size in (60, 100, 200):
                self.s["marker_style"], self.s["marker_size"] = style, size
                for x in range(-420, 421, 60):
                    for y in (-420, -200, 0, 800):
                        self.places[5] = (float(x), float(y), 0.0)
                        self.follow(0.016)
                        for name, bit in self.marker.bits.items():
                            if bit.shown:
                                (l, t), (w, h) = bit.at, bit.size
                                self.assertTrue(AREA[0] <= l and AREA[1] <= t and l + w <= AREA[0] + AREA[2] and
                                                t + h <= AREA[1] + AREA[3], (style, size, x, y, name, bit.at, bit.size))


class OutOfView(Base):
    def test_not_for_a_moment_out_of_view(self):
        self.places[5] = (-4000.0, 200.0, 0.0)
        self.assertTrue(self.follow())
        self.assertEqual(self.shown(), set())
        self.assertTrue(self.follow(M.EDGE_WAIT * 0.8))
        self.places[5] = (0.0, 0.0, 0.0)                      # (back in view: the wait starts again)
        self.follow(0.1)
        self.places[5] = (-4000.0, 200.0, 0.0)
        self.follow(0.1)
        self.follow(M.EDGE_WAIT * 0.8)
        self.assertEqual(self.shown(), set())
        self.follow(M.EDGE_WAIT * 0.3)
        self.assertEqual(self.shown(), {"head"})

    def test_an_arrow_at_the_edge(self):
        M.EDGE_WAIT, wait = 0.0, M.EDGE_WAIT
        self.addCleanup(setattr, M, "EDGE_WAIT", wait)
        self.places[5] = (-4000.0, 200.0, 0.0)
        self.assertTrue(self.follow())
        self.assertEqual(self.shown(), {"head"})
        self.assertEqual(self.marker.bits["head"].at[0], AREA[0] + M.MARGIN)
        self.assertEqual(self.marker.bits["head"].drawn[1], "left")
        self.places[5] = (0.0, -3000.0, 0.0)                  # (behind you)
        self.assertTrue(self.follow())
        self.assertEqual(self.marker.bits["head"].drawn[1], "down")
        self.places[5] = (0.0, 0.0, 0.0)
        self.assertTrue(self.follow())
        self.assertEqual(self.shown(), {"head", "ring"})

    def test_turned_off(self):
        self.s["marker_offscreen"] = False
        self.places[5] = (-4000.0, 200.0, 0.0)
        self.assertFalse(self.follow())
        self.assertEqual(self.shown(), set())

    def test_no_flicker_at_the_edge(self):
        inside = (M.BACK_IN / 2, 200.0)
        self.marker.out = False
        self.assertFalse(self.marker.out_of_view(inside, AREA))
        self.marker.out = True
        self.assertTrue(self.marker.out_of_view(inside, AREA))
        self.assertFalse(self.marker.out_of_view((M.BACK_IN + 1.0, 200.0), AREA))


class NeverInTheWay(Base):
    def test_the_mouse_goes_through_every_part(self):
        """Reads each window's style from Windows itself: a click must always reach the game."""
        get = ctypes.windll.user32.GetWindowLongW
        for style in M.STYLES:
            self.s["marker_style"] = style
            self.follow()
        self.places[5] = (-4000.0, 200.0, 0.0)
        self.follow()
        self.assertEqual(len(self.marker.bits), 6)
        for name, bit in self.marker.bits.items():
            style = get(toplevel_hwnd(bit.top), -20)
            self.assertTrue(style & WS_EX_TRANSPARENT and style & WS_EX_NOACTIVATE, name)

    def test_it_shows_under_the_other_overlays(self):
        """(Windows' own order of the windows, from the top: a name plate never covers the buff list.)"""
        user32 = ctypes.windll.user32
        list_ = tk.Toplevel(self.root)
        list_.overrideredirect(True)
        list_.attributes("-topmost", True)
        list_.geometry("200x200+300+100")
        self.root.update()
        self.overlay.floating = (types.SimpleNamespace(top=list_, visible=True), self.marker)
        self.follow()
        order, h = [], user32.GetWindow(toplevel_hwnd(list_), 0)         # (GW_HWNDFIRST)
        while h:
            order.append(h)
            h = user32.GetWindow(h, 2)
        for name in ("head", "ring"):
            hwnd = toplevel_hwnd(self.marker.bits[name].top)
            self.assertGreater(order.index(hwnd), order.index(toplevel_hwnd(list_)), name)
            self.assertTrue(user32.GetWindowLongW(hwnd, -20) & 0x8, name)       # (and still over the game)

    def test_it_has_no_button_and_cant_be_dragged(self):
        self.follow()
        self.assertEqual(self.marker.zones, {})
        self.assertIsNone(self.marker.zone_at(320, 200))
        self.assertTrue(self.marker.beside())                 # (Arrange overlays leaves it out)

    def test_close_takes_every_window_along(self):
        self.s["marker_style"] = "corners"
        self.follow()
        tops = [bit.top for bit in self.marker.bits.values()]
        marker = M.TargetMarker(self.overlay)
        marker.close()
        self.assertEqual(sum(t.winfo_exists() for t in tops), 5)


class TheLoop(unittest.TestCase):
    def run_once(self, *markers, on=True):
        waits = []
        clients = {i: types.SimpleNamespace(buffs=m and types.SimpleNamespace(marker=m)) for i, m in enumerate(markers)}
        settings = {} if on else {PG.CHOSEN: True, PG.ON: ["clock"], PG.KNOWN: list(PG.LATER)}
        app = types.SimpleNamespace(closing=False, clients=clients, settings=settings, _marker_tick=None,
                                    root=types.SimpleNamespace(after=lambda ms, f: waits.append(ms)))
        app._follow_targets = lambda: A.App._follow_targets(app)
        A.App._marker_tick(app)
        return waits

    def test_quick_only_while_there_is_a_target(self):
        following = lambda yes: types.SimpleNamespace(follow=lambda: yes)
        self.assertEqual(self.run_once(following(False)), [A.MARKER_IDLE_MS])
        self.assertEqual(self.run_once(following(False), None, following(True)), [R.get("marker_ms")])
        self.assertEqual(self.run_once(), [A.MARKER_IDLE_MS])

    def test_not_with_its_plugin_off(self):
        def follow():
            raise AssertionError("looked at")
        self.assertEqual(self.run_once(types.SimpleNamespace(follow=follow), on=False), [A.MARKER_IDLE_MS])

    def test_it_goes_on_after_a_failure(self):
        def follow():
            raise tk.TclError("a window is gone")
        with self.assertLogs("overlay.app", "ERROR"):
            self.assertEqual(self.run_once(types.SimpleNamespace(follow=follow)), [A.MARKER_IDLE_MS])


class InTheApp(unittest.TestCase):
    def test_its_settings(self):
        d = A.CHARACTER_DEFAULTS
        self.assertEqual((d["marker_style"], tuple(A.CHOICES["marker_style"])), (M.STYLES[0], M.STYLES))
        self.assertEqual(A._clean("marker_size", 5000), 200)
        self.assertEqual(A._clean("marker_size", 5), 60)
        self.assertEqual(A._clean("marker_style", "halo"), "ring")
        self.assertIn("color_marker", A.GLOBAL_DEFAULTS)
        self.assertIn("marker_enabled", [key for key, _ in OV.SWITCHES["target"]])      # (the target frame's ⚙)

    def test_its_place_in_the_app(self):
        self.assertEqual((PG.BY_KEY["marker"].kinds, PG.BY_KEY["marker"].overlay_tabs), (("marker",), ("marker",)))
        self.assertNotIn("marker", PG.BY_KEY["combat"].kinds + PG.BY_KEY["combat"].overlay_tabs)
        self.assertEqual(len(A.App.PREVIEW_TABS), len(A.App.OVERLAY_CARDS))
        self.assertEqual(dict(zip(A.App.PREVIEW_TABS, A.App.OVERLAY_CARDS))["marker"][0], "Target Marker")
        self.assertIn("marker", [spot for v, _, spots, *_ in WN.STEPS if v == "1.23.0" for spot in spots])
        self.assertIn("marker", WN.SPOTS)

    def test_the_previews_pictures_are_in_the_built_program_too(self):
        for name in ("crowd", "away"):
            self.assertTrue(os.path.exists(asset(f"marker/{name}.png")), name)
        with open(os.path.join(os.path.dirname(__file__), "..", "tools", "build_exe.py"), encoding="utf-8") as f:
            self.assertIn("assets/marker", f.read())


class MovingAWindow(unittest.TestCase):
    """winutil's two commands, asked of Windows itself."""

    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.one, self.two = self.window(50), self.window(60)

    def window(self, x):
        top = tk.Toplevel(self.root)
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        top.geometry(f"80x40+{x}+50")
        self.root.update()
        return top

    def above(self, one, two):
        user32, h = ctypes.windll.user32, toplevel_hwnd(one)
        for _ in range(500):
            h = user32.GetWindow(W.HWND(h), 2)
            if not h:
                return False
            if h == toplevel_hwnd(two):
                return True
        return False

    def test_it_moves_at_once_and_keeps_its_order_when_asked(self):
        self.assertTrue(self.above(self.two, self.one))
        move_window(self.one, 200, 120, on_top=False)
        self.assertEqual(window_rect(self.one), (200, 120, 80, 40))
        self.assertTrue(self.above(self.two, self.one))
        move_window(self.one, 210, 130)
        self.assertEqual(window_rect(self.one), (210, 130, 80, 40))
        self.assertTrue(self.above(self.one, self.two))

    def test_back_on_top_without_moving(self):
        keep_on_top(self.one)
        self.assertTrue(self.above(self.one, self.two))
        self.assertEqual(window_rect(self.one), (50, 50, 80, 40))


class ThePreview(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        T.setup(self.root)
        self.addCleanup(self.root.destroy)
        self.s = dict(A.CHARACTER_DEFAULTS)
        blank = tk.PhotoImage(master=self.root, width=1, height=1)
        self.previews = PV.Previews(types.SimpleNamespace(root=self.root, settings={}, current="Hero",
                                                          skill_icon=lambda number, size=17: blank))
        self.s["marker_skills"] = False                       # (test_skill_colours.py)
        fonts = {}

        def font(size, bold=False):
            return fonts.setdefault((size, bold), T.Font(family="Segoe UI", size=size, weight="bold" if bold else "normal"))
        self.previews._overlay = lambda: types.SimpleNamespace(bar=types.SimpleNamespace(font=font))
        self.previews.settings_for = lambda kind: self.s
        self.canvas = T.ReusingCanvas(self.root)

    def drawn(self, kind):
        """(the texts, how many pictures) preview `kind` shows."""
        c = self.canvas
        self.previews.draw(kind, c)
        here = [i for i in c.find_all() if c.itemcget(i, "state") != "hidden"]
        return [c.itemcget(i, "text") for i in here if c.type(i) == "text"], sum(c.type(i) == "image" for i in here)

    def test_only_the_selected_style_shows(self):
        self.s["marker_offscreen"] = False
        for style in M.STYLES:
            self.s["marker_style"] = style
            with mock.patch.object(self.previews, "_marked", wraps=self.previews._marked) as marked:
                texts, pictures = self.drawn("marker")
            self.assertEqual(([c.args[1] for c in marked.call_args_list], pictures, texts.count("Oni")), ([style], 1, 1))
        for style in CL.STYLES:
            self.s["clock_style"] = style
            with mock.patch.object(PV.CL, "draw", wraps=CL.draw) as draw:
                self.drawn("clock")
            self.assertEqual([c.args[1] for c in draw.call_args_list], [style])

    def test_the_arrow_shows_while_it_is_turned_on(self):
        self.assertIn("Target out of view", self.drawn("marker")[0])
        self.s["marker_offscreen"] = False
        self.assertNotIn("Target out of view", self.drawn("marker")[0])

    def test_turned_off_it_says_so(self):
        self.s["marker_enabled"] = self.s["clock_enabled"] = False
        self.assertIn("The Target Marker is turned off.", self.drawn("marker")[0])
        self.assertIn("The Game Clock is turned off.", self.drawn("clock")[0])

    def test_every_clock_fits(self):
        for style in CL.STYLES:
            for size in (8, 9, 14):
                self.s["clock_style"], self.s["clock_text"] = style, size
                self.drawn("clock")
                x0, y0, x1, y1 = self.canvas.bbox("all")
                self.assertGreaterEqual(min(x0, y0), -2, (style, size))
                self.assertLessEqual(x1, int(self.canvas["width"]) + 2, (style, size))
                self.assertLessEqual(y1, int(self.canvas["height"]) + 2, (style, size))

    def test_every_size_fits(self):
        for size in (60, 100, 200):
            self.s["marker_size"] = size
            self.previews.draw("marker", self.canvas)
            x0, y0, x1, y1 = self.canvas.bbox("all")
            self.assertLessEqual(x1, int(self.canvas["width"]) + 2, size)


if __name__ == "__main__":
    unittest.main()

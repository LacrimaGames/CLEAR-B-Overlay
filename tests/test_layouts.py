"""The dashboard's Demon layouts (layouts.py, art.py, dashboard.py) and the posed picture
(portrait.Watcher, picture_button.py). No window is shown: Tk roots stay withdrawn."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import os
import shutil
import struct
import sys
import tempfile
import time
import tkinter as tk
import types
import unittest
import zlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from imagine_overlay import art, layouts as LY  # noqa: E402
from imagine_overlay.buffs.icons import png  # noqa: E402


def solid(w, h, rgba):
    return w, h, bytes(rgba) * (w * h)


def figure(w, h, frames=1):
    """A strip of `frames` frames w x h: see-through, with a solid block in the middle of each."""
    out = bytearray(w * frames * h * 4)
    for i in range(frames):
        for y in range(h // 4, 3 * h // 4):
            for x in range(w // 4, 3 * w // 4):
                o = (y * w * frames + i * w + x) * 4
                out[o:o + 4] = bytes((200, 100, 50, 255))
    return w * frames, h, bytes(out)


class Art(unittest.TestCase):
    def test_a_png_read_back(self):
        image = figure(6, 5, 2)
        self.assertEqual(art.read_png(png(*image)), image)

    def test_a_png_with_filtered_rows(self):
        w, h = 3, 2
        rows = [bytes((10, 20, 30, 255, 11, 21, 31, 255, 12, 22, 32, 255)),
                bytes((40, 50, 60, 255, 41, 51, 61, 255, 42, 52, 62, 255))]
        sub = bytearray(rows[0])                         # filter 1 (Sub) on the first row
        for i in range(len(sub) - 1, 3, -1):
            sub[i] = (sub[i] - sub[i - 4]) & 255
        up = bytes((a - b) & 255 for a, b in zip(rows[1], rows[0]))   # filter 2 (Up) on the second
        raw = b"\x01" + bytes(sub) + b"\x02" + up
        chunk = lambda tag, body: struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))
        data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
        self.assertEqual(art.read_png(data), (w, h, rows[0] + rows[1]))

    def test_scaled_turned_and_cut(self):
        w, h = 4, 2
        px = lambda v: bytes((v, 0, 0, 255))
        rgba = b"".join(px(10 * y + x) for y in range(h) for x in range(w))   # 2 frames of 2 x 2
        out, fw, fh = art.scale_strip((w, h, rgba), 2, 2.0)
        self.assertEqual((out[0], out[1], fw, fh), (8, 4, 4, 4))
        first_row = [out[2][i * 4] for i in range(8)]
        self.assertEqual(first_row, [0, 0, 1, 1, 2, 2, 3, 3])                 # each frame on its own
        out, fw, fh = art.scale_strip((w, h, rgba), 2, 1.0, mirror=True)
        self.assertEqual([out[2][i * 4] for i in range(4)], [1, 0, 3, 2])     # turned within its frame
        out, fw, fh = art.scale_strip((w, h, rgba), 2, 2.0, rows=(2, 10))
        self.assertEqual((out[1], fh), (2, 2))                                # rows above left out
        self.assertEqual(out[2][0], 10)

    def test_colours_changed(self):
        image = solid(2, 2, (200, 100, 50, 200))
        self.assertEqual(art.darker(image, 0.5)[2][:4], bytes((100, 50, 25, 200)))
        self.assertEqual(art.tinted(image, (0, 0, 250), 0.5)[2][:4], bytes((100, 50, 150, 200)))
        self.assertEqual(art.faded(image, 0.5)[2][:4], bytes((200, 100, 50, 100)))

    def test_a_glow_round_the_figure(self):
        strip = figure(40, 60, 3)
        halo, pad = art.glow(strip, 3, (255, 0, 0), 8, 1.0)
        w, h, rgba = halo
        self.assertEqual((w, h), (20 + 2 * pad // 2, 30 + 2 * pad // 2))
        alpha = lambda x, y: rgba[(y * w + x) * 4 + 3]
        self.assertGreater(alpha(w // 2, h // 2), 100)                        # behind the figure
        self.assertEqual(alpha(0, 0), 0)                                      # far from it
        self.assertEqual(rgba[:3], bytes((255, 0, 0)))

    def test_a_smooth_scale(self):
        w, h, rgba = art.smooth(solid(10, 10, (9, 8, 7, 255)), 5, 7)
        self.assertEqual((w, h), (5, 7))
        self.assertEqual(rgba[:4], bytes((9, 8, 7, 255)))


class Layouts(unittest.TestCase):
    def setUp(self):
        self.picture = png(*figure(180, 382))
        self.strip = png(*figure(40, 297, 3))

    def test_names_and_keys(self):
        from imagine_overlay import app as A
        self.assertEqual(LY.names()[0], "Beside you")
        self.assertEqual(LY.key_of("Spirit"), "spirit")
        self.assertEqual(LY.key_of("nothing"), LY.DEFAULT_LAYOUT)
        self.assertIn(A.GLOBAL_DEFAULTS["dashboard_layout"], LY.LAYOUTS)
        self.assertEqual(LY.of("gone").key, "beside")

    def test_each_layout_made(self):
        for key, lay in LY.LAYOUTS.items():
            got = LY.prepare(lay, self.picture, self.strip, 3, "#ff0000", "#00ff00")
            demon = got["demon"]
            self.assertEqual(len(demon["frames"]), 3, key)
            for frame in demon["frames"]:
                self.assertEqual(art.read_png(frame)[:2], (demon["w"], demon["h"]), key)
            if key == "beside":
                self.assertEqual((demon["w"], demon["h"]), (20, 149))        # halved, as Tk did
                self.assertEqual((got["player"], demon["glow"]), (None, None))
                continue
            self.assertLessEqual(demon["w"], lay.demon_w, key)
            self.assertEqual(demon["glow"] is not None, bool(lay.glow), key)
            if lay.player == "small":
                self.assertEqual(art.read_png(got["player"])[:2], (round(180 * LY.SMALL), round(246 * LY.SMALL)))
            elif lay.player == "close":
                self.assertEqual(art.read_png(got["player"])[1], LY.BANNER_H - 2)
            else:
                self.assertIsNone(got["player"])
        spirit = LY.prepare(LY.of("spirit"), None, self.strip, 3, "#ff0000", "#00ff00")["demon"]
        self.assertEqual(spirit["h"], LY.BANNER_H)                          # cut to the banner
        back = LY.demon_images(LY.of("back"), figure(40, 297, 3), 3, "#000000", "#000000")
        self.assertEqual(back["glow"], None)

    def test_where_things_go(self):
        for key, lay in LY.LAYOUTS.items():
            spot = LY.place(lay, 940, 26, 180, 246, 100, 200)
            dx, dy = spot["demon"]
            if key != "right":
                self.assertGreaterEqual(spot["text"], dx + 100 - 30, key)    # the text right of the demon
            self.assertGreaterEqual(spot["text"], spot["player"][0] + 180, key)
        self.assertEqual(LY.place(LY.of("right"), 940, 26, 180, 246, 100, 200)["demon"][0], 940 - 107 - 50)
        self.assertEqual(LY.place(LY.of("spirit"), 940, 26, 180, 246, 100, 250)["demon"][1], 0)
        self.assertIsNone(LY.place(LY.of("guardian"), 940, 26, 180, 246, 0, 0)["demon"])


class DashboardLayout(unittest.TestCase):
    def test_the_layout_made_in_the_background_then_drawn(self):
        from imagine_overlay import dashboard as DB
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        picture, strip = os.path.join(folder, "Hero.png"), os.path.join(folder, "Hero.demon.png")
        with open(picture, "wb") as f:
            f.write(png(*figure(180, 382)))
        with open(strip, "wb") as f:
            f.write(png(*figure(40, 297, 3)))
        settings = {"dashboard_theme": "gaian", "dashboard_layout": "guardian"}
        app = types.SimpleNamespace(settings=settings, current="Hero", ask_portrait=lambda: None,
                                    ask_demon=lambda: None, open_classes=lambda n: None)
        board = DB.Dashboard.__new__(DB.Dashboard)
        board.app, board.width, board.key = app, 940, None
        board.canvas = tk.Canvas(root)
        board.frame = types.SimpleNamespace(winfo_ismapped=lambda: True)
        board.images, board.buttons, board.picture = [], {}, None
        board.demon, board.demon_item, board.demon_i, board.demon_job = None, None, 0, None
        board.layout_tk, board.preparing, board.prep_done, board.prep_job = {}, set(), {}, None
        board.loading, board.load_job = None, None
        board.prep_lock = __import__("threading").Lock()
        board.refresh = lambda force=False: board._draw(data)
        data = {"name": "Hero", "level": 90, "classes": [], "bar": [], "long": [], "picture": (picture, 1.0),
                "table": 0, "waiting": False, "missed": False, "demon_waiting": False, "demon_missed": False,
                "demon": (strip, 2.0, {"frames": 3, "w": 40, "h": 297, "fps": 30})}

        def settle():
            """The threads' work in, and the frames turned into Tk images (as the app's after()s do)."""
            for _ in range(300):
                with board.prep_lock:
                    waiting = board.preparing - set(board.prep_done)
                if not waiting and board.loading is None and not board.prep_done:
                    break
                if not waiting:
                    if board.prep_job:
                        board.canvas.after_cancel(board.prep_job)
                    board._prep_poll()
                    while board.loading is not None:
                        if board.load_job:
                            board.canvas.after_cancel(board.load_job)
                        board._load_step()
                time.sleep(0.02)
            if board.prep_job:
                board.canvas.after_cancel(board.prep_job)
                board.prep_job = None

        board._draw(data)
        self.assertEqual(len(board.preparing), 2)               # the layout, and "Beside you" meanwhile
        self.assertIsNone(board.demon_item)                     # (nothing to show yet)
        with board.prep_lock:                                   # "Beside you" first, as if it came first
            pass
        settle()
        self.assertEqual(board.preparing, set())
        key = board._layout_key(LY.of("guardian"), DB.THEMES["gaian"], data)
        ready = board.layout_tk[key]
        beside = board.layout_tk[board._layout_key(LY.of("beside"), DB.THEMES["gaian"], data)]
        self.assertEqual((beside["frames"][0].width(), beside["frames"][0].height()), (20, 149))   # (halved)
        beside_x = 26 + 180 - 12
        self.assertIsNotNone(ready["glow"])
        self.assertEqual(len(ready["frames"]), 3)
        items = board.canvas.find_all()
        images = [i for i in items if board.canvas.type(i) == "image"]
        demon = images.index(board.demon_item)
        player = next(k for k, i in enumerate(images)
                      if board.canvas.itemcget(i, "image") == str(ready["player"]))
        self.assertLess(demon, player)                           # the guardian stands behind
        self.assertNotEqual(board.canvas.coords(board.demon_item)[0], beside_x)
        self.assertEqual(board.demon[1], ready["frames"])        # the layout's frames loop
        if board.demon_job:
            board.canvas.after_cancel(board.demon_job)


class DemonFrames(unittest.TestCase):
    """The demon on the Dashboard's banner: all its frames while the Dashboard has the focus, fewer
    while another window has it (a second monitor), none while it can't be seen (minimized, or
    the game in front of it); at its speed either way (2026-12-06: the loop kept drawing at 30
    frames a second behind the game, about half the app's CPU)."""

    class Canvas:
        def __init__(self):
            self.after_calls, self.shown = [], []

        def after(self, ms, fn):
            self.after_calls.append(ms)
            return "job"

        def itemconfigure(self, item, image):
            self.shown.append(image)

        def winfo_toplevel(self):
            return None

    def board(self, view, fps=30, frames=30):
        from imagine_overlay import dashboard as DB
        b = DB.Dashboard.__new__(DB.Dashboard)
        b.canvas = self.Canvas()
        b.frame = types.SimpleNamespace(winfo_ismapped=lambda: True)
        b.demon, b.demon_item, b.demon_i, b.demon_job = ("k", list(range(frames)), fps), 1, 0, None
        b.demon_t0, b.view, b.view_at = time.monotonic(), "front", 0.0
        b._view = lambda: view
        return b

    def test_in_front_every_frame(self):
        b = self.board("front")
        b._step()
        self.assertEqual(b.canvas.after_calls, [int(1000 / 30)])

    def test_behind_another_focused_window_fewer_frames_at_the_same_speed(self):
        from imagine_overlay import dashboard as DB
        b = self.board("back")
        b.demon_t0 = time.monotonic() - 0.5                  # half a second into the loop
        b._step()
        self.assertEqual(b.canvas.after_calls, [int(1000 / DB.BACK_FPS)])
        self.assertIn(b.canvas.shown[-1], (15, 16))           # (the frame the clock is at, not the next one)

    def test_unseen_draws_nothing_and_looks_again_later(self):
        from imagine_overlay import dashboard as DB
        b = self.board("hidden")
        b.demon_t0 = time.monotonic() - 0.5
        b._step()
        self.assertEqual(b.canvas.shown, [])
        self.assertEqual(b.canvas.after_calls, [DB.HIDDEN_WAIT])

    def test_what_can_be_seen(self):
        from imagine_overlay import dashboard as DB, winutil as WU
        b = self.board("front")
        del b._view
        b._demon_area = lambda: (100, 100, 200, 200)
        state = {"shown": True, "front": False, "above": []}
        fakes = {"toplevel_hwnd": lambda top: 5, "on_screen": lambda h: state["shown"],
                 "in_front": lambda h: state["front"], "windows_above": lambda h, pid: state["above"]}
        for name, fake in fakes.items():
            real = getattr(WU, name)
            setattr(WU, name, fake)
            self.addCleanup(setattr, WU, name, real)

        def look():
            b.view_at = 0.0
            return b._view()
        self.assertEqual(look(), "back")                                      # seen, not focused
        state["above"] = [(0, 0, 250, 250)]                                   # half covered: still seen
        self.assertEqual(look(), "back")
        state["above"] = [(0, 0, 1920, 1080)]                                 # the game over all of it
        self.assertEqual(look(), "hidden")
        state["front"] = True
        self.assertEqual(look(), "front")
        state["shown"] = False                                                # minimized
        self.assertEqual(look(), "hidden")
        state["shown"], state["front"], state["above"] = True, False, []
        b.view_at = time.monotonic()                                          # (looked just now: not again)
        self.assertEqual(b._view(), "hidden")


class Client:
    pid, name, hwnd = 5, "Hero", 1


class PosedPicture(unittest.TestCase):
    def setUp(self):
        from imagine_overlay import portrait as PT
        self.PT = PT
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.saved = []
        self.watcher = PT.Watcher(self.saved.append)
        self.copies = []
        self.patches = {"window_rect": lambda c: (0, 0, 370, 522), "SETTLE": 0.0,
                        "path_of": lambda n: os.path.join(self.folder, n + ".png")}
        self.old = {k: getattr(PT, k) for k in ("window_rect", "SETTLE", "path_of")}
        for k in ("window_rect", "SETTLE", "path_of"):
            setattr(PT, k, self.patches[k])
        self.addCleanup(lambda: [setattr(PT, k, v) for k, v in self.old.items()])
        self.watcher._copy = lambda client, rect: (self.copies.append(rect), self.watcher.busy.__setitem__(client.pid, time.monotonic()))

    def test_the_first_picture_by_itself(self):
        self.watcher.look(Client)
        self.assertEqual(len(self.copies), 1)

    def test_none_by_itself_once_there_is_one(self):
        open(os.path.join(self.folder, "Hero.png"), "wb").close()
        self.watcher.look(Client)
        self.assertEqual(self.copies, [])

    def test_asked_for_only_by_the_button(self):
        self.watcher.wanted(Client)
        self.watcher.look(Client)
        self.assertEqual(self.copies, [])                         # waits for the button, even with none
        self.assertTrue(self.watcher.asked(Client.pid))
        self.assertTrue(self.watcher.take(Client))
        self.assertEqual(len(self.copies), 1)
        self.assertFalse(self.watcher.take(Client))               # one copy at a time
        self.watcher.done.append((Client.pid, "Hero", "path", None))
        self.watcher.collect()
        self.assertEqual(self.saved, ["Hero"])
        self.assertFalse(self.watcher.asked(Client.pid))          # taken: the button goes

    def test_why_none_was_taken(self):
        self.watcher.wanted(Client)
        self.watcher.take(Client)
        self.watcher.done.append((Client.pid, "Hero", None, "Pick the VA Costume tab first"))
        self.watcher.collect()
        self.assertEqual(self.watcher.note(Client.pid), "Pick the VA Costume tab first")
        self.assertTrue(self.watcher.asked(Client.pid))           # still waiting for a picture
        from imagine_overlay import picture_button as PB
        self.assertEqual(PB.label(self.watcher, Client.pid), "Pick the VA Costume tab first")
        self.watcher.notes[Client.pid] = (time.monotonic() - 60, "old")
        self.assertEqual(PB.label(self.watcher, Client.pid), PB.LABEL)
        self.watcher.busy[Client.pid] = time.monotonic()
        self.assertEqual(PB.label(self.watcher, Client.pid), PB.TAKING)
        self.watcher.unwanted(Client)
        self.assertFalse(self.watcher.asked(Client.pid))

    def test_no_window_no_picture(self):
        self.PT.window_rect = lambda c: None
        self.watcher.wanted(Client)
        self.assertFalse(self.watcher.take(Client))


class TheButton(unittest.TestCase):
    def test_under_the_window_or_above_it(self):
        from imagine_overlay import picture_button as PB
        from imagine_overlay.store_button import GAP, HEIGHT
        self.assertEqual(PB.spot((100, 50, 370, 522), 768), (100, 50 + 522 + GAP))
        self.assertEqual(PB.spot((100, 240, 370, 522), 768), (100, 240 - GAP - HEIGHT))

    def test_hidden_unless_asked(self):
        from imagine_overlay import picture_button as PB, portrait as PT
        button = PB.PictureButton.__new__(PB.PictureButton)
        hidden = []
        button.hide = lambda: hidden.append(True)
        button.client = Client
        button.app = types.SimpleNamespace(portraits=PT.Watcher(lambda n: None))
        button.tick()
        self.assertEqual(hidden, [True])


if __name__ == "__main__":
    unittest.main()

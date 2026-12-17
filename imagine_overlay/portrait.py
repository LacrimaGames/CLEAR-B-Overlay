"""The character's picture for the dashboard, taken from the game's Information window.

When the player opens the Information window (Status) with its "VA Costume" tab picked, the
3D view of the character in it is copied, with its near-black backdrop made see-through, and
kept as portraits/<character>.png. Nothing is clicked or typed: the window is read from memory
(where it is, whether it is shown), and its picture is copied from the game window with
PrintWindow, which works even when the game is behind other windows. A character's first picture
is taken by itself, a moment after the window opens; after that only when the player asks: the
dashboard's "Refresh picture" puts a "Take picture" button under the window
(picture_button.py), so the character can be turned (posed) first, and pressing it takes it.

The Information window is GUI control 369 (370x522); the character's view is the 180x382 area
185, 112 inside it, with a RESET button at its bottom left (left out). A picked tab is drawn
orange, the other blue; "VA Costume" is the right one of the two tabs at 373 down.

The demon's recording (the dashboard's Record demon): a demon's Information window (the Demon
List's View Information, or right-clicking a demon there) is another control of the same size
(DEMON_CLASS; its number differs from client to client: looked for by its class), with the
demon's view at DEMON_VIEW while its Status tab (STATUS_TAB) is picked. Once asked, and the
window has shown that tab for a moment, its view is copied FRAMES times, FPS a second (only the
copying is timed; cutting the backdrop out comes after). The demon's idle movement repeats (every
3.33 s for one measured): the two frames most alike, at least MIN_LOOP seconds apart, are found
(best_loop) and the frames from one to just before the other kept, so the loop runs on without
a jump. Those are cut to what they show, and kept as one strip (portraits/<character>.demon.png, the frames side by side) with what it is
(.demon.json: frames, size, speed, and the summoned demon's name, level and family when one is
summoned). The dashboard plays it in a loop.
"""
import json
import types
import ctypes
import ctypes.wintypes as W
import logging
import os
import re
import threading
import time

from .buffs.icons import png
from .storage import DATA_DIR

log = logging.getLogger("portrait")
FOLDER = os.path.join(DATA_DIR, "portraits")
INFO_WINDOW, INFO_SIZE = 369, (370, 522)
VIEW = (185, 112, 180, 382)           # the character's view, inside the window
RESET = (4, 356, 50, 22)              # its RESET button, inside the view (left out)
VA_TAB = (85, 375, 80, 10)            # the middle of the "VA Costume" tab, inside the window
SETTLE = 1.5                          # seconds the view is shown before it is taken (the model loads)
GEOMETRY = re.compile(r"at \((-?\d+), (-?\d+)\) (\d+)x(\d+)")


def path_of(name):
    return os.path.join(FOLDER, f"{re.sub(r'[^A-Za-z0-9_-]+', '_', name)}.png")


def window_rect(client):
    """(x, y, w, h) of the Information window in the game window, or None when it isn't shown."""
    reads = client.reads
    try:
        control = reads.control(INFO_WINDOW)
        if not control or reads.shown(control) is not True:
            return None
        text = str(client.gui.describe(control))
    except Exception:
        return None
    m = GEOMETRY.search(text)
    if "(hidden)" in text or not m:
        return None
    x, y, w, h = map(int, m.groups())
    return (x, y, w, h) if (w, h) == INFO_SIZE else None


# ------------------------------------------------------------ copying the game window

class _BIH(ctypes.Structure):
    _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG), ("biPlanes", W.WORD),
                ("biBitCount", W.WORD), ("biCompression", W.DWORD), ("biSizeImage", W.DWORD),
                ("biXPelsPerMeter", W.LONG), ("biYPelsPerMeter", W.LONG), ("biClrUsed", W.DWORD),
                ("biClrImportant", W.DWORD)]


def _api():
    u32, g32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    u32.GetDC.restype = ctypes.c_void_p
    u32.GetDC.argtypes = [ctypes.c_void_p]
    u32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    u32.PrintWindow.argtypes = [ctypes.c_void_p, ctypes.c_void_p, W.UINT]
    u32.GetClientRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(W.RECT)]
    g32.CreateCompatibleDC.restype = ctypes.c_void_p
    g32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
    g32.CreateCompatibleBitmap.restype = ctypes.c_void_p
    g32.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
    g32.SelectObject.restype = ctypes.c_void_p
    g32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    g32.GetDIBits.argtypes = [ctypes.c_void_p, ctypes.c_void_p, W.UINT, W.UINT, ctypes.c_void_p,
                              ctypes.c_void_p, W.UINT]
    g32.DeleteObject.argtypes = [ctypes.c_void_p]
    g32.DeleteDC.argtypes = [ctypes.c_void_p]
    return u32, g32


def grab(hwnd):
    """(width, height, BGRA bytes) of the game window's inside, or None."""
    u32, g32 = _api()
    rc = W.RECT()
    if not u32.GetClientRect(hwnd, ctypes.byref(rc)) or rc.right <= 0 or rc.bottom <= 0:
        return None
    w, h = rc.right, rc.bottom
    hdc = u32.GetDC(hwnd)
    if not hdc:
        return None
    mem = g32.CreateCompatibleDC(hdc)
    bmp = g32.CreateCompatibleBitmap(hdc, w, h)
    old = None
    try:
        old = g32.SelectObject(mem, bmp)
        if not u32.PrintWindow(hwnd, mem, 1 | 2):     # its inside only; also what DirectX draws
            return None
        bih = _BIH(ctypes.sizeof(_BIH), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        buf = ctypes.create_string_buffer(w * h * 4)
        if not g32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bih), 0):
            return None
        return w, h, buf.raw
    finally:
        if old:
            g32.SelectObject(mem, old)          # (a bitmap still selected into a DC isn't freed)
        g32.DeleteObject(bmp)
        g32.DeleteDC(mem)
        u32.ReleaseDC(hwnd, hdc)


def _average(shot, x, y, w, h):
    sw, sh, data = shot
    r = g = b = n = 0
    for yy in range(max(0, y), min(sh, y + h)):
        row = yy * sw * 4
        for xx in range(max(0, x), min(sw, x + w)):
            i = row + xx * 4
            b += data[i]; g += data[i + 1]; r += data[i + 2]; n += 1
    return (r / n, g / n, b / n) if n else (0, 0, 0)


def va_picked(shot, rect):
    """Whether the window's "VA Costume" tab is the picked one (drawn orange, not blue)."""
    x, y = rect[0] + VA_TAB[0], rect[1] + VA_TAB[1]
    r, g, b = _average(shot, x, y, VA_TAB[2], VA_TAB[3])
    return r > b + 30


DARK, EDGE = 12, 28                   # backdrop brightness; up to EDGE: the figure's soft rim


def cut_out(shot, rect):
    """The character's view as a PNG (bytes): its dark backdrop (the dark pixels reaching the
    view's edges) see-through, dark clothes and hair inside the figure kept."""
    return png(VIEW[2], VIEW[3], cut_rgba(shot, rect[0] + VIEW[0], rect[1] + VIEW[1], VIEW[2], VIEW[3], RESET))


def cut_rgba(shot, vx, vy, vw, vh, reset=RESET):
    """The view at vx, vy (vw x vh) of `shot` as RGBA bytes, its backdrop see-through (cut_out);
    `reset`: the RESET button's place inside the view (left out)."""
    sw, sh, data = shot
    RESET = reset
    rgb = [None] * (vw * vh)
    light = bytearray(vw * vh)
    for y in range(vh):
        sy = vy + y
        for x in range(vw):
            sx = vx + x
            if not (0 <= sx < sw and 0 <= sy < sh) or (
                    RESET[0] <= x < RESET[0] + RESET[2] and RESET[1] <= y < RESET[1] + RESET[3]):
                rgb[y * vw + x] = (0, 0, 0)
                continue
            i = (sy * sw + sx) * 4
            px = (data[i + 2], data[i + 1], data[i])
            rgb[y * vw + x] = px
            light[y * vw + x] = max(px)
    # the backdrop: dark pixels connected to the edges
    back = bytearray(vw * vh)
    todo = [i for i in range(vw * vh) if (i < vw or i >= vw * (vh - 1) or i % vw in (0, vw - 1))
            and light[i] < EDGE]
    for i in todo:
        back[i] = 1
    while todo:
        i = todo.pop()
        x = i % vw
        for j in ((i - 1) if x else -1, (i + 1) if x < vw - 1 else -1, i - vw, i + vw):
            if 0 <= j < vw * vh and not back[j] and light[j] < EDGE:
                back[j] = 1
                todo.append(j)
    out = bytearray(vw * vh * 4)
    for i, (r, g, b) in enumerate(rgb):
        if back[i]:
            a = 0 if light[i] < DARK else (light[i] - DARK) * 255 // (EDGE - DARK)   # soft rim
        else:
            a = 255
        out[i * 4:i * 4 + 4] = bytes((r, g, b, a))
    return bytes(out)


def save(name, image):
    os.makedirs(FOLDER, exist_ok=True)
    path = path_of(name)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(image)
    os.replace(tmp, path)
    return path


class Watcher:
    """Per client: takes the character's first picture once the Information window has shown the
    VA Costume tab for a moment; later ones only when asked (wanted()) and the Take picture button
    is pressed (take()). The copying runs in a thread; collect() (from look() and the button) hands
    its results to `on_saved` on the Tk thread."""

    RETRY = 2.0                           # seconds between tries while the other tab is picked
    STUCK = 20.0                          # a copy taking longer than this is given up on
    NOTE_FOR = 4.0                        # seconds a pressed button's "why not" shows

    def __init__(self, on_saved):
        self.on_saved = on_saved          # called with the character's name
        self.state = {}                   # pid -> {"since", "tried", "taken", "asked"}
        self.busy = {}                    # pid -> when its copy started
        self.done = []                    # (pid, name, saved, why) from the threads
        self.notes = {}                   # pid -> (when, why a pressed button took none)
        self.lock = threading.Lock()

    def _st(self, pid):
        return self.state.setdefault(pid, {"since": None, "tried": 0.0, "taken": False, "asked": False})

    def wanted(self, client):
        """Refresh picture: a new one, taken when the Take picture button is pressed."""
        self._st(client.pid)["asked"] = True
        self.notes.pop(client.pid, None)

    def unwanted(self, client):
        """Refresh picture given up on (its wait ran out): the button goes."""
        self._st(client.pid)["asked"] = False

    def asked(self, pid):
        return self._st(pid)["asked"]

    def note(self, pid):
        """Why the last press took no picture, for a few seconds after it; else None."""
        when, why = self.notes.get(pid, (0.0, None))
        return why if time.monotonic() - when < self.NOTE_FOR else None

    def collect(self):
        """The threads' results: a saved picture ends the wait (on_saved)."""
        with self.lock:
            done, self.done = self.done, []
        for pid, name, saved, why in done:
            self.busy.pop(pid, None)
            st = self._st(pid)
            if saved:
                st["taken"], st["asked"] = True, False
                self.notes.pop(pid, None)
                self.on_saved(name)
            elif why and st["asked"]:
                self.notes[pid] = (time.monotonic(), why)

    def take(self, client):
        """The Take picture button: the window's view copied now. False if it can't be (no window,
        a copy already under way)."""
        self.collect()
        if client.pid in self.busy or not client.name:
            return False
        rect = window_rect(client)
        if rect is None:
            return False
        self.notes.pop(client.pid, None)
        self._copy(client, rect)
        return True

    def look(self, client):
        """Called about once a second per client, on the Tk thread."""
        self.collect()
        st = self._st(client.pid)
        started = self.busy.get(client.pid)
        if started is not None and time.monotonic() - started > self.STUCK:
            log.warning("%s: copying the game window got no answer; trying again later", client.name)
            self.busy.pop(client.pid, None)          # its thread may still end; its result is then dropped
        rect = window_rect(client)
        if rect is None:
            st["since"], st["taken"] = None, False       # closed: the next opening may take one
            return
        now = time.monotonic()
        if st["since"] is None:
            st["since"] = now
        if (st["taken"] or st["asked"] or now - st["since"] < SETTLE or now - st["tried"] < self.RETRY
                or client.pid in self.busy or not client.name):
            return
        if os.path.exists(path_of(client.name)):      # it has one: new ones only when asked (posed)
            return
        st["tried"] = now
        self._copy(client, rect)

    def _copy(self, client, rect):
        self.busy[client.pid] = time.monotonic()
        pid, name, hwnd = client.pid, client.name, client.hwnd

        def work():
            saved = why = None
            try:
                shot = grab(hwnd)
                if not shot:
                    why = "Could not capture the game window. Try again."
                elif not va_picked(shot, rect):
                    why = "Select the VA Costume tab first."
                else:
                    saved = save(name, cut_out(shot, rect))
                    log.info("%s: picture taken from the Information window", name)
            except Exception as e:
                log.debug("%s: picture failed: %s", name, e)
                why = "No picture was captured. Try again."
            with self.lock:
                self.done.append((pid, name, saved, why))
        threading.Thread(target=work, daemon=True, name="portrait").start()


# ------------------------------------------------------------ the demon's recording

DEMON_CLASS, DEMON_NUMBER = 0x17153EC, 131     # a demon's Information window (number: where first seen)
DEMON_VIEW = (185, 126, 180, 364)              # the demon's view, inside the window (not its frame)
DEMON_RESET = (4, 342, 54, 26)                 # its RESET button, inside the view (left out)
STATUS_TAB = (10, 57, 60, 8)                   # the middle of the "Status" tab, inside the window
FPS, SECONDS = 30, 8                           # copies taken a second (one takes about 20 ms), and for how long
FRAMES = FPS * SECONDS
MIN_LOOP = 1.5                                 # seconds a loop lasts at least
SAMPLE = 4                                     # best_loop compares every SAMPLE-th pixel of every SAMPLE-th row
SHORTER = 1.25                                 # a loop up to this much less alike, but shorter, is taken instead
MARGIN = 2                                     # pixels kept around what the frames show
SEARCH_EVERY = 3.0                             # seconds between looks for the window by its class
CLASS_OF = re.compile(r"class (0x[0-9a-fA-F]+)")


def demon_paths(name):
    """(the strip, what it is) of character `name`'s demon recording."""
    base = path_of(name)[:-len(".png")]
    return base + ".demon.png", base + ".demon.json"


def demon_meta(name):
    """What the recording of `name`'s demon is ({"frames", "w", "h", "fps", "name", "level",
    "family", "recorded"}), or None without one."""
    try:
        with open(demon_paths(name)[1], encoding="utf-8") as f:
            meta = json.load(f)
        if all(type(meta.get(k)) is int and meta[k] > 0 for k in ("frames", "w", "h", "fps")):
            return meta
    except (OSError, ValueError, AttributeError):
        pass
    return None


def status_picked(shot, rect):
    """Whether a demon's Information window shows its Status tab (drawn orange, not blue)."""
    r, g, b = _average(shot, rect[0] + STATUS_TAB[0], rect[1] + STATUS_TAB[1], STATUS_TAB[2], STATUS_TAB[3])
    return r > b + 30


def demon_window_rect(client, cache):
    """(x, y, w, h) of a demon's Information window in the game window while it is shown, else
    None. `cache`: {"number", "search_at"}, where it was found (looked for by its class every
    SEARCH_EVERY seconds while it isn't known)."""
    reads, gui = client.reads, client.gui

    def rect_of(control):
        """(rect or None, whether `control` is that window at all)."""
        text = str(gui.describe(control))
        found, cls = GEOMETRY.search(text), CLASS_OF.search(text)
        if not found or not cls or int(cls.group(1), 16) != DEMON_CLASS:
            return None, False
        x, y, w, h = map(int, found.groups())
        if "(hidden)" in text or (w, h) != INFO_SIZE or reads.shown(control) is not True:
            return None, True
        return (x, y, w, h), True

    try:
        control = reads.find_control(cache.get("number", DEMON_NUMBER))
        if control:
            rect, ours = rect_of(control)
            if ours:
                return rect
    except Exception:
        pass
    now = time.monotonic()
    if now < cache.get("search_at", 0.0):
        return None
    cache["search_at"] = now + SEARCH_EVERY
    from . import safety as S
    for n, control in S.controls(types.SimpleNamespace(reads=reads)):
        try:
            rect, ours = rect_of(control)
        except Exception:
            continue
        if ours:
            cache["number"] = n
            return rect
    return None


def view_of(shot, rect):
    """The demon's view of a game window copy, as a copy of its own (w, h, BGRA): cut out of the
    whole at once (the slow part, the backdrop, is left for later)."""
    sw, sh, data = shot
    vx, vy, vw, vh = rect[0] + DEMON_VIEW[0], rect[1] + DEMON_VIEW[1], DEMON_VIEW[2], DEMON_VIEW[3]
    out = bytearray(vw * vh * 4)
    for y in range(vh):
        sy = vy + y
        if 0 <= sy < sh and 0 <= vx and vx + vw <= sw:
            out[y * vw * 4:(y + 1) * vw * 4] = data[(sy * sw + vx) * 4:(sy * sw + vx + vw) * 4]
    return vw, vh, bytes(out)


def strip(views):
    """The frames (views: (w, h, BGRA)) with their backdrops see-through, cut to the box that
    holds the demon in every one of them (plus MARGIN), side by side: (PNG bytes, frame width,
    frame height), or None if no frame shows anything."""
    frames = [cut_rgba(v, 0, 0, v[0], v[1], DEMON_RESET) for v in views]
    vw, vh = views[0][0], views[0][1]
    x0, y0, x1, y1 = vw, vh, -1, -1
    for rgba in frames:
        for y in range(vh):
            row = rgba[y * vw * 4 + 3:(y + 1) * vw * 4:4]
            if any(row):
                y0, y1 = min(y0, y), max(y1, y)
                first = next(i for i, a in enumerate(row) if a)
                last = vw - 1 - next(i for i, a in enumerate(reversed(row)) if a)
                x0, x1 = min(x0, first), max(x1, last)
    if x1 < 0:
        return None
    x0, y0, x1, y1 = max(0, x0 - MARGIN), max(0, y0 - MARGIN), min(vw - 1, x1 + MARGIN), min(vh - 1, y1 + MARGIN)
    fw, fh, n = x1 - x0 + 1, y1 - y0 + 1, len(frames)
    out = bytearray(fw * n * fh * 4)
    for k, rgba in enumerate(frames):
        for y in range(fh):
            src = ((y0 + y) * vw + x0) * 4
            dst = (y * fw * n + k * fw) * 4
            out[dst:dst + fw * 4] = rgba[src:src + fw * 4]
    return png(fw * n, fh, bytes(out)), fw, fh


def _signature(view):
    """A frame's brightness, coarsely (every SAMPLE-th pixel, 3 levels of 8), as one number whose
    bits differ from another frame's about as much as the frames do (best_loop)."""
    w, h, data = view
    value = 0
    for y in range(0, h, SAMPLE):
        row = data[y * w * 4:(y + 1) * w * 4]
        for x in range(0, w, SAMPLE):
            level = max(row[x * 4:x * 4 + 3]) >> 5          # 0..7
            value = (value << 7) | ((1 << level) - 1)       # (as that many ones: nearer levels share bits)
    return value


def best_loop(views, fps=FPS, min_loop=MIN_LOOP):
    """(first, end): views[first:end] loop with the least jump: views[end] is the frame most like
    views[first], at least `min_loop` seconds later (a shorter loop is taken if it is nearly as
    good: SHORTER). All of them if there are too few."""
    shortest = max(2, int(round(min_loop * fps)))
    n = len(views)
    if n <= shortest:
        return 0, n
    marks = [_signature(v) for v in views]
    found = []
    for i in range(n - shortest):
        for j in range(i + shortest, n):
            found.append(((marks[i] ^ marks[j]).bit_count(), j - i, i, j))
    least = min(f[0] for f in found)
    _, _, first, end = min((f for f in found if f[0] <= least * SHORTER + 1), key=lambda f: (f[1], f[0]))
    return first, end


def record(hwnd, rect, frames=FRAMES, fps=FPS, grab=grab, sleep=time.sleep):
    """FRAMES copies of the demon's view, FPS a second: [(w, h, BGRA)], or None if the game
    window can't be copied or the Status tab isn't the one shown (at the start, or the end:
    the window was closed meanwhile)."""
    views = []
    for i in range(frames):
        started = time.monotonic()
        shot = grab(hwnd)
        if shot is None or (i in (0, frames - 1) and not status_picked(shot, rect)):
            return None
        views.append(view_of(shot, rect))
        sleep(max(0.0, 1 / fps - (time.monotonic() - started)))
    return views


def save_demon(name, image, meta):
    os.makedirs(FOLDER, exist_ok=True)
    picture, about = demon_paths(name)
    for path, data in ((picture, image), (about, json.dumps(meta).encode("utf-8"))):
        with open(path + ".tmp", "wb") as f:
            f.write(data)
        os.replace(path + ".tmp", path)


class DemonRecorder:
    """Per client: once asked (wanted), records the demon's view when its Information window has
    shown the Status tab for a moment (SETTLE). The recording runs in a thread; look() hands its
    results to `on_saved(name)` on the Tk thread."""

    STUCK = 60.0                          # a recording taking longer than this is given up on
    RETRY = 2.0                           # seconds between tries while another tab is shown

    def __init__(self, on_saved):
        self.on_saved = on_saved
        self.wanted_by = {}               # pid -> the character asked for
        self.windows = {}                 # pid -> demon_window_rect's cache
        self.since = {}                   # pid -> when the window was first seen open
        self.tried = {}                   # pid -> when a recording last started
        self.busy = {}                    # pid -> when its recording started
        self.done = []                    # (pid, name, saved) from the threads
        self.lock = threading.Lock()

    def want(self, client):
        self.wanted_by[client.pid] = client.name
        self.since.pop(client.pid, None)

    def drop(self, pid):
        self.wanted_by.pop(pid, None)

    def look(self, client, about=lambda: {}):
        """Called about once a second per client, on the Tk thread. `about`: the summoned
        demon's {"name", "level", "family"} (asked only when a recording starts)."""
        with self.lock:
            done, self.done = self.done, []
        for pid, name, saved in done:
            self.busy.pop(pid, None)
            if saved and self.wanted_by.get(pid) == name:
                self.wanted_by.pop(pid, None)
            if saved:
                self.on_saved(name)
        pid = client.pid
        started = self.busy.get(pid)
        if started is not None and time.monotonic() - started > self.STUCK:
            log.warning("%s: recording the demon got no answer; trying again later", client.name)
            self.busy.pop(pid, None)
        if pid not in self.wanted_by or pid in self.busy or self.wanted_by[pid] != client.name:
            return
        rect = demon_window_rect(client, self.windows.setdefault(pid, {}))
        now = time.monotonic()
        if rect is None:
            self.since.pop(pid, None)
            return
        since = self.since.setdefault(pid, now)
        if now - since < SETTLE or now - self.tried.get(pid, 0.0) < self.RETRY:
            return
        self.tried[pid] = now
        self.busy[pid] = now
        name, hwnd = client.name, client.hwnd
        try:
            meta = dict(about() or {})
        except Exception:
            meta = {}

        def work():
            saved = False
            try:
                views = record(hwnd, rect)
                if views:
                    first, end = best_loop(views)
                    views = views[first:end]
                made = strip(views) if views else None
                if made:
                    image, fw, fh = made
                    meta.update({"frames": len(views), "w": fw, "h": fh, "fps": FPS, "recorded": time.time()})
                    save_demon(name, image, meta)
                    saved = True
                    log.info("%s: demon recorded (%s frames, %sx%s)", name, len(views), fw, fh)
            except Exception as e:
                log.debug("%s: demon recording failed: %s", name, e)
            with self.lock:
                self.done.append((pid, name, saved))
        threading.Thread(target=work, daemon=True, name="demon recording").start()

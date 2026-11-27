"""The character's picture for the dashboard, taken from the game's Information window.

When the player opens the Information window (Status) with its "VA Costume" tab picked, the
3D view of the character in it is copied, with its near-black backdrop made see-through, and
kept as portraits/<character>.png. Nothing is clicked or typed: the window is read from memory
(where it is, whether it is shown), and its picture is copied from the game window with
PrintWindow, which works even when the game is behind other windows. The dashboard's "Refresh
picture" only asks the player to open the window; a new picture is taken whenever they do.

The Information window is GUI control 369 (370x522); the character's view is the 180x382 area
185, 112 inside it, with a RESET button at its bottom left (left out). A picked tab is drawn
orange, the other blue; "VA Costume" is the right one of the two tabs at 373 down.
"""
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
    try:
        g32.SelectObject(mem, bmp)
        if not u32.PrintWindow(hwnd, mem, 1 | 2):     # its inside only; also what DirectX draws
            return None
        bih = _BIH(ctypes.sizeof(_BIH), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        buf = ctypes.create_string_buffer(w * h * 4)
        if not g32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bih), 0):
            return None
        return w, h, buf.raw
    finally:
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
    sw, sh, data = shot
    vx, vy, vw, vh = rect[0] + VIEW[0], rect[1] + VIEW[1], VIEW[2], VIEW[3]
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
    return png(vw, vh, bytes(out))


def save(name, image):
    os.makedirs(FOLDER, exist_ok=True)
    path = path_of(name)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(image)
    os.replace(tmp, path)
    return path


class Watcher:
    """Per client: takes a new picture once the Information window has shown the VA Costume
    tab for a moment, once per opening (or again when asked). The copying runs in a thread;
    look() hands its results to `on_saved` on the Tk thread."""

    RETRY = 2.0                           # seconds between tries while the other tab is picked
    STUCK = 20.0                          # a copy taking longer than this is given up on

    def __init__(self, on_saved):
        self.on_saved = on_saved          # called with the character's name
        self.state = {}                   # pid -> {"since", "tried", "taken"}
        self.busy = {}                    # pid -> when its copy started
        self.done = []                    # (pid, name, saved) from the threads
        self.lock = threading.Lock()

    def _st(self, pid):
        return self.state.setdefault(pid, {"since": None, "tried": 0.0, "taken": False})

    def wanted(self, client):
        """Take a picture the next time (even in a window already open)."""
        self._st(client.pid)["taken"] = False

    def look(self, client):
        """Called about once a second per client, on the Tk thread."""
        with self.lock:
            done, self.done = self.done, []
        for pid, name, saved in done:
            self.busy.pop(pid, None)
            if saved:
                self._st(pid)["taken"] = True
                self.on_saved(name)
        st = self._st(client.pid)
        started = self.busy.get(client.pid)
        if started is not None and time.monotonic() - started > self.STUCK:
            log.warning("%s: copying the game window got no answer; trying again later", client.name)
            self.busy.pop(client.pid, None)          # its thread may still end; its result is then dropped
        rect = window_rect(client)
        if rect is None:
            st["since"], st["taken"] = None, False       # closed: the next opening takes one
            return
        now = time.monotonic()
        if st["since"] is None:
            st["since"] = now
        if (st["taken"] or now - st["since"] < SETTLE or now - st["tried"] < self.RETRY
                or client.pid in self.busy or not client.name):
            return
        st["tried"] = now
        self.busy[client.pid] = now
        pid, name, hwnd = client.pid, client.name, client.hwnd

        def work():
            saved = None
            try:
                shot = grab(hwnd)
                if shot and va_picked(shot, rect):
                    saved = save(name, cut_out(shot, rect))
                    log.info("%s: picture taken from the Information window", name)
            except Exception as e:
                log.debug("%s: picture failed: %s", name, e)
            with self.lock:
                self.done.append((pid, name, saved))
        threading.Thread(target=work, daemon=True, name="portrait").start()

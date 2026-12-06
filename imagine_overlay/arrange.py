"""Arrange overlays: move a character's overlays on a picture of its game window, in a window
of the app's own, instead of dragging them over the game (Overlays, General, Mouse).

Made for Linux through Wine: there a fullscreen game minimizes as soon as something else is
clicked, an overlay being dragged included, and some Linux desktops then keep the overlays
under the game. Here nothing is clicked over the game.

The window lies exactly where the game window's inside is, at its size, so what is arranged
here is where the overlays show (and no scrollbars). Behind the overlays is a picture of the
game, to place them next to its own windows (asked for 2026-12-03, "right now I'm doing it
blindly"): on Windows taken at once; through Wine (where the app can't ask the game for one)
Retake takes it from the screen a few seconds later, once the game was clicked to the front;
and Use a screenshot... takes a screenshot file (a desktop's or gamescope's, which other
programs can't see into), kept for next time. Each overlay is drawn by its own code (as
unlocked: its name and a dashed edge), at its real size, where it is now; while this is open
the real ones are hidden (buffs/overlay.py).

Save keeps the places the way dragging does (from an edge, or from a point of the game
window), so they follow the game window when it moves or changes size.
"""
import base64
import ctypes
import ctypes.wintypes as W
import logging
import os
import time
import tkinter as tk
from tkinter import filedialog, ttk

from . import theme as T
from .overlays import placing as PL
from .overlays.floating import COLORS
from .winutil import client_origin_and_size, on_screen, wine_mode

log = logging.getLogger(__name__)

FALLBACK_SIZE = (1280, 960)    # the game's own size, when its window hasn't been seen shown yet
BACKDROP = "#1d2630"           # the stand-in for the game, without a picture
GRID = 80                      # its guide lines, every so many pixels
DARK = 12                      # a picture with no brighter channel than this is black (not used)
LIST = "list"
RETAKE_DELAY = 5               # seconds to click the game to the front before a picture is taken
MOST_ZOOM = 6                  # scaling a screenshot: at most this zoom, then shrink (Tk scales by whole numbers)
MOST_PIXELS = 40_000_000       # ... and never through a bigger picture than this
PICTURE_KEY = "arrange_picture"    # the character's setting: the screenshot file chosen


def game_rect(overlay):
    """((x, y, width, height) of the game window's inside on the screen, known): now if it is
    shown, else as last seen shown, else the game's own size in the middle of the screen."""
    hwnd = overlay.client.hwnd
    if hwnd and on_screen(hwnd):
        game = client_origin_and_size(hwnd)
        if PL.usable(game):
            return tuple(game), True
    if getattr(overlay, "game_rect", None):
        return tuple(overlay.game_rect), True
    sw, sh = _screen()
    w, h = FALLBACK_SIZE
    return (max(0, (sw - w) // 2), max(0, (sh - h) // 2), w, h), False


def _screen():
    try:
        u = ctypes.windll.user32
        return u.GetSystemMetrics(0), u.GetSystemMetrics(1)
    except Exception:
        return 1920, 1080


# ------------------------------------------------------------ pictures

def _photo(w, h, bgra):
    """A PhotoImage from BGRA rows, or None if it is black (nothing could be seen)."""
    if max(bgra[::997] or b"\0") <= DARK:
        return None
    from .buffs.icons import png
    rgba = bytearray(len(bgra))
    rgba[0::4], rgba[1::4], rgba[2::4] = bgra[2::4], bgra[1::4], bgra[0::4]
    rgba[3::4] = bytes([255]) * (len(bgra) // 4)
    return tk.PhotoImage(data=base64.b64encode(png(w, h, bytes(rgba))))


def window_picture(hwnd, size):
    """The game window's inside, asked from the game (Windows); None through Wine, where the
    game is asked by a message it may not answer, or if it isn't shown or comes out black."""
    if wine_mode() or not hwnd or not on_screen(hwnd):
        return None
    from . import portrait as PT
    try:
        got = PT.grab(hwnd)
    except Exception as e:
        log.debug("no picture of the game: %s", e)
        return None
    if not got or tuple(got[:2]) != tuple(size):
        return None
    return _photo(*got)


def screen_picture(rect):
    """What the screen shows at `rect` (x, y, w, h), or None (black: a desktop or gamescope
    that doesn't let other programs see the game)."""
    x, y, w, h = rect
    u32, g32 = ctypes.windll.user32, ctypes.windll.gdi32
    for f in (g32.CreateCompatibleDC, g32.CreateCompatibleBitmap, g32.SelectObject, u32.GetDC):
        f.restype = W.HANDLE
    g32.CreateCompatibleDC.argtypes = [W.HANDLE]
    g32.CreateCompatibleBitmap.argtypes = [W.HANDLE, ctypes.c_int, ctypes.c_int]
    g32.SelectObject.argtypes = [W.HANDLE, W.HANDLE]
    g32.BitBlt.argtypes = [W.HANDLE, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.HANDLE,
                           ctypes.c_int, ctypes.c_int, W.DWORD]
    g32.GetDIBits.argtypes = [W.HANDLE, W.HANDLE, W.UINT, W.UINT, ctypes.c_void_p, ctypes.c_void_p, W.UINT]
    g32.DeleteObject.argtypes = g32.DeleteDC.argtypes = [W.HANDLE]
    u32.GetDC.argtypes = [W.HWND]
    u32.ReleaseDC.argtypes = [W.HWND, W.HANDLE]
    screen = u32.GetDC(None)
    if not screen:
        return None
    mem = g32.CreateCompatibleDC(screen)
    bmp = g32.CreateCompatibleBitmap(screen, w, h)
    try:
        g32.SelectObject(mem, bmp)
        if not g32.BitBlt(mem, 0, 0, w, h, screen, x, y, 0x00CC0020 | 0x40000000):   # SRCCOPY | CAPTUREBLT
            return None
        from .portrait import _BIH
        bih = _BIH(ctypes.sizeof(_BIH), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        buf = ctypes.create_string_buffer(w * h * 4)
        if not g32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bih), 0):
            return None
        return _photo(w, h, buf.raw)
    finally:
        g32.DeleteObject(bmp)
        g32.DeleteDC(mem)
        u32.ReleaseDC(None, screen)


def _ratio(want, have):
    """(zoom, shrink): whole numbers with have * zoom / shrink as near `want` as can be."""
    best = (1, max(1, round(have / want)))
    for zoom in range(1, MOST_ZOOM + 1):
        shrink = max(1, round(have * zoom / want))
        if abs(have * zoom / shrink - want) < abs(have * best[0] / best[1] - want):
            best = (zoom, shrink)
    return best


def fit(photo, w, h):
    """`photo` made (about) w × h: a screenshot of another size (the whole screen, a bigger
    gamescope window) is stretched over the game window."""
    pw, ph = photo.width(), photo.height()
    if (pw, ph) == (w, h):
        return photo
    (zx, sx), (zy, sy) = _ratio(w, pw), _ratio(h, ph)
    while pw * zx * ph * zy > MOST_PIXELS and (zx > 1 or zy > 1):
        zx, zy = max(1, zx - 1), max(1, zy - 1)
        sx, sy = max(1, round(pw * zx / w)), max(1, round(ph * zy / h))
    big = photo
    if (zx, zy) != (1, 1):
        big = tk.PhotoImage(master=photo.tk, width=pw * zx, height=ph * zy)
        big.tk.call(big, "copy", photo, "-zoom", zx, zy)
    out = tk.PhotoImage(master=photo.tk)
    out.tk.call(out, "copy", big, "-subsample", sx, sy)
    return out


def file_picture(path, size, master):
    """The screenshot at `path` (PNG or GIF), fitted to `size`; raises tk.TclError if unreadable."""
    return fit(tk.PhotoImage(master=master, file=path), *size)


# ------------------------------------------------------------ the overlays

class Piece:
    """One overlay on the stand-in: its key ("list", or a floating overlay's position key), its
    canvas there, and its size."""

    def __init__(self, key, name, part, canvas, w, h):
        self.key, self.name, self.part, self.canvas, self.w, self.h = key, name, part, canvas, w, h
        self.item = None           # its window item on the stand-in
        self.x = self.y = 0        # its place on the game window


def pieces_of(overlay):
    """[(key, name, part)]: the overlays of `overlay` that can be moved (enabled, and not tied to
    the game's own windows)."""
    s = overlay.settings()
    out = [(LIST, "Buff list", overlay)] if s.get("list_enabled", True) else []
    for part in overlay.floating:
        if not part.enabled():
            continue
        if getattr(part, "beside", lambda: False)():
            continue               # (the party beside the game's party list goes where that list is)
        out.append((part.position_key, part.title.split(": ")[-1].capitalize(), part))
    return out


def draw_piece(overlay, key, part, canvas):
    """Draw an overlay into `canvas` the way it looks unlocked: its size (w, h)."""
    was = overlay.unlocked
    overlay.unlocked = True        # (drawn as for dragging; nothing else sees it meanwhile)
    try:
        if key == LIST:
            overlay.draw(canvas)
            return overlay._dims()[0], overlay._height()
        return part.render(canvas)
    finally:
        overlay.unlocked = was


def place_of(overlay, key, part, w, h, size):
    """Where the overlay is on a game window of `size` now: (x, y) on it."""
    cw, ch = size
    if key == LIST:
        return PL.list_xy(overlay._offset(), cw)
    return PL.anchored_xy(part.anchor, part._offset(), w, h, cw, ch)


def offset_of(key, part, x, y, w, h, size):
    """The [dx, dy] to save for the overlay at (x, y) on a game window of `size`."""
    cw, ch = size
    if key == LIST:
        return PL.list_offset(x, y, w, cw)
    return PL.anchored_offset(part.anchor, x, y, w, h, cw, ch)


def default_of(overlay, key, part, w, h, size):
    """Where the overlay goes by default: (x, y) on a game window of `size`."""
    cw, ch = size
    if key == LIST:
        return PL.list_xy(overlay.default_offset(), cw)
    return PL.anchored_xy(part.anchor, part.default, w, h, cw, ch)


# ------------------------------------------------------------ the window

class Arranger:
    """The window, over the game window. `overlay`: the character's BuffOverlay."""

    def __init__(self, app, overlay):
        self.app, self.overlay = app, overlay
        self.rect, self.known = game_rect(overlay)
        self.size = tuple(self.rect[2:])
        self.pieces, self.moving, self.bar_moving = [], None, None
        self.picture = None
        self.retaking = None           # the time a Retake takes its picture
        name = overlay.client.name
        x, y, w, h = self.rect
        self.top = tk.Toplevel(app.root, bg=BACKDROP)
        self.top.withdraw()                        # (shown once built: _show)
        self.top.title(f"Arrange overlays: {name}")
        self.top.overrideredirect(True)            # (no frame: the inside lies on the game's inside)
        self.top.geometry(f"{w}x{h}+{x}+{y}")
        try:
            self.top.attributes("-topmost", True)
        except tk.TclError:
            pass
        self.canvas = tk.Canvas(self.top, width=w, height=h, bg=BACKDROP, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self._draw_grid()
        self._fill()
        self._build_bar(name)
        self._first_picture()
        self.top.bind("<Escape>", lambda e: self.close())
        self._show()

    def _show(self):
        self.top.deiconify()
        self.top.lift()
        self.top.focus_force()                     # (Escape closes it)

    # ------------------------------------------------------------ the backdrop

    def _draw_grid(self):
        cw, ch = self.size
        c, line = self.canvas, T.mix(BACKDROP, "#ffffff", 0.05)
        for x in range(GRID, cw, GRID):
            c.create_line(x, 0, x, ch, fill=line, tags="grid")
        for y in range(GRID, ch, GRID):
            c.create_line(0, y, cw, y, fill=line, tags="grid")
        mid = T.mix(BACKDROP, "#ffffff", 0.12)
        c.create_line(cw // 2, 0, cw // 2, ch, fill=mid, dash=(6, 4), tags="grid")
        c.create_line(0, ch // 2, cw, ch // 2, fill=mid, dash=(6, 4), tags="grid")
        c.create_text(cw // 2, ch - 16, text=f"Game window  ·  {cw} × {ch}", tags="grid",
                      fill=T.mix(BACKDROP, "#ffffff", 0.35), font=T.FONT_SMALL)

    def set_picture(self, photo):
        """`photo` (the game window's size) behind the overlays; None: the grid again."""
        self.picture = photo
        self.canvas.delete("picture")
        if photo is None:
            self.canvas.itemconfigure("grid", state="normal")
            return
        self.canvas.itemconfigure("grid", state="hidden")
        self.canvas.create_image(0, 0, image=photo, anchor="nw", tags="picture")
        self.canvas.tag_lower("picture")
        self.overlay.picture = (self.size, photo)         # (kept for the next time, this run)

    def _first_picture(self):
        kept = getattr(self.overlay, "picture", None)
        if kept and tuple(kept[0]) == self.size:
            self.set_picture(kept[1])
            self.say("The picture of the game from before. Retake takes a new one.")
            return
        photo = window_picture(self.overlay.client.hwnd, self.size)
        path = self.overlay.settings().get(PICTURE_KEY) or ""
        if photo is None and path and os.path.isfile(path):
            try:
                photo = file_picture(path, self.size, self.top)
            except tk.TclError as e:
                log.debug("arrange: can't read the screenshot: %s", e)
        if photo is not None:
            self.set_picture(photo)
            self.say("Drag the overlays where you want them, then Save. Nothing here touches the game.")
        elif not self.known:
            self.say("The game window hasn't been seen yet: this is the game's usual size. Retake or "
                     "Use a screenshot… puts a picture of the game behind the overlays.")
        else:
            self.say(f"No picture of the game yet: Retake takes one (click the game to the front within "
                     f"{RETAKE_DELAY} seconds), or Use a screenshot… takes one you made.")

    # ------------------------------------------------------------ the toolbar

    def _build_bar(self, name):
        bar = tk.Frame(self.canvas, bg=T.BG, highlightthickness=1,
                       highlightbackground=T.mix(T.BG, "#ffffff", 0.2), padx=8, pady=6)
        row = tk.Frame(bar, bg=T.BG)
        row.pack(fill="x")
        grip = T.label(row, "⠿", bg=T.BG, fg=T.FAINT, font=T.FONT_HEAD, cursor="fleur")
        grip.pack(side="left", padx=(0, 6))
        title = T.label(row, f"Arrange {name}'s overlays", bg=T.BG, font=T.FONT_HEAD, cursor="fleur")
        title.pack(side="left", padx=(0, 12))
        for text, command, style in (("Retake", self.retake, "Small.TButton"),
                                     ("Use a screenshot…", self.use_screenshot, "Small.TButton"),
                                     ("Usual places", self.usual_places, "Small.TButton"),
                                     ("Save", self.save, "Accent.TButton"),
                                     ("Cancel", self.close, "Small.TButton")):
            ttk.Button(row, text=text, style=style, command=command).pack(side="left", padx=(0, 6))
        self.note = T.label(bar, "", bg=T.BG, fg=T.MUTED, font=T.FONT_SMALL, anchor="w", justify="left")
        self.note.pack(fill="x", pady=(4, 0))
        for w in (bar, grip, title):
            w.bind("<ButtonPress-1>", self._bar_grab)
            w.bind("<B1-Motion>", self._bar_move)
        self.bar = bar
        self.bar_item = self.canvas.create_window(self.size[0] // 2, 8, window=bar, anchor="n")
        self.canvas.update_idletasks()
        self.note.configure(wraplength=max(200, bar.winfo_reqwidth() - 20))

    def say(self, text):
        self.note.configure(text=text)

    def _bar_grab(self, e):
        x, y = self.canvas.coords(self.bar_item)
        self.bar_moving = (e.x_root - x, e.y_root - y)

    def _bar_move(self, e):
        if not self.bar_moving:
            return
        gx, gy = self.bar_moving
        w, h = self.bar.winfo_width(), self.bar.winfo_height()
        cw, ch = self.size
        x = max(w // 2, min(cw - w // 2, e.x_root - gx))
        y = max(0, min(ch - h, e.y_root - gy))
        self.canvas.coords(self.bar_item, x, y)

    # ------------------------------------------------------------ the overlays

    def _fill(self):
        for key, name, part in pieces_of(self.overlay):
            c = T.ReusingCanvas(self.canvas, bd=0, highlightthickness=0, bg=COLORS["bg"], width=10, height=10,
                                cursor="fleur")
            try:
                w, h = draw_piece(self.overlay, key, part, c)
            except Exception as e:           # (something it shows isn't there yet: its name instead)
                log.debug("arrange: can't draw %s: %s", name, e)
                c.delete("all")
                w, h = 180, 40
                c.configure(width=w, height=h)
                c.create_rectangle(1, 1, w - 2, h - 2, outline=COLORS["unlocked"], dash=(4, 3))
                c.create_text(w // 2, h // 2, text=name, fill=COLORS["text"], font=T.FONT_BOLD)
                c.finish()
            piece = Piece(key, name, part, c, w, h)
            piece.x, piece.y = place_of(self.overlay, key, part, w, h, self.size)
            self._clamp(piece)
            piece.item = self.canvas.create_window(piece.x, piece.y, window=c, anchor="nw")
            c.bind("<ButtonPress-1>", lambda e, p=piece: self._grab(p, e))
            c.bind("<B1-Motion>", lambda e, p=piece: self._move(p, e))
            c.bind("<ButtonRelease-1>", lambda e: setattr(self, "moving", None))
            self.pieces.append(piece)

    def _clamp(self, piece):
        """Kept on the game window, whole (as far as it fits)."""
        cw, ch = self.size
        piece.x = max(0, min(cw - piece.w, piece.x))
        piece.y = max(0, min(ch - piece.h, piece.y))

    def _grab(self, piece, e):
        self.moving = (piece, e.x_root - piece.x, e.y_root - piece.y)
        piece.canvas.tk.call("raise", piece.canvas._w)     # (Canvas.lift raises items, not the canvas)
        self.bar.tk.call("raise", self.bar._w)             # (the toolbar stays on top)

    def _move(self, piece, e):
        if not self.moving or self.moving[0] is not piece:
            return
        _, gx, gy = self.moving
        piece.x, piece.y = e.x_root - gx, e.y_root - gy
        self._clamp(piece)
        self.canvas.coords(piece.item, piece.x, piece.y)

    # ------------------------------------------------------------ the buttons

    def retake(self):
        """A new picture of the game: asked from the game on Windows; through Wine this window
        steps aside for RETAKE_DELAY seconds (click the game to the front) and the screen is
        pictured where the game window is."""
        photo = window_picture(self.overlay.client.hwnd, self.size)
        if photo is not None:
            self.set_picture(photo)
            self.say("New picture of the game taken.")
            return
        self.retaking = time.monotonic() + RETAKE_DELAY
        self.top.withdraw()
        self.top.after(250, self._retake_wait)

    def _retake_wait(self):
        if self.retaking is None or not self.top.winfo_exists():
            return
        if time.monotonic() < self.retaking:
            self.top.after(250, self._retake_wait)
            return
        self.retaking = None
        hwnd = self.overlay.client.hwnd
        rect = self.rect
        if hwnd and on_screen(hwnd):
            game = client_origin_and_size(hwnd)
            if PL.usable(game) and tuple(game[2:]) == self.size:
                rect = tuple(game)
        try:
            photo = screen_picture(rect)
        except Exception as e:
            log.debug("arrange: no screen picture: %s", e)
            photo = None
        self._show()
        if photo is None:
            self.say("No picture could be taken: this desktop (or gamescope) doesn't let other programs "
                     "see the game. Take a screenshot in the game yourself (PNG), then Use a screenshot….")
            return
        self.set_picture(photo)
        self.say("New picture of the game taken. If it shows something else, Retake and click the game "
                 "within the seconds given, or Use a screenshot….")

    def use_screenshot(self):
        """A screenshot file (PNG or GIF) of the game, stretched over the game window's size,
        and kept as the character's picture for next time."""
        self._topmost(False)                   # (the file window must be seen)
        try:
            path = filedialog.askopenfilename(parent=self.top, title="A screenshot of the game",
                                              filetypes=[("Pictures (PNG, GIF)", "*.png *.gif")])
        finally:
            self._topmost(True)
        if path:
            self.use_file(path)

    def use_file(self, path):
        try:
            photo = file_picture(path, self.size, self.top)
        except tk.TclError as e:
            log.info("arrange: can't read the screenshot: %s", e)
            self.say("That file can't be read: use a PNG (or GIF) screenshot.")
            return False
        self.set_picture(photo)
        self.overlay.settings()[PICTURE_KEY] = path
        self.app.save_settings()
        self.say("Your screenshot is behind the overlays now (and next time too).")
        return True

    def _topmost(self, on):
        try:
            self.top.attributes("-topmost", on)
        except tk.TclError:
            pass

    def usual_places(self):
        for piece in self.pieces:
            piece.x, piece.y = default_of(self.overlay, piece.key, piece.part, piece.w, piece.h, self.size)
            self._clamp(piece)
            self.canvas.coords(piece.item, piece.x, piece.y)

    def offsets(self):
        """{settings key: [dx, dy]} for where the overlays are now."""
        return {("buff_position" if p.key == LIST else p.key):
                offset_of(p.key, p.part, p.x, p.y, p.w, p.h, self.size) for p in self.pieces}

    def save(self):
        s = self.overlay.settings()
        for p in self.pieces:                    # (a teleport group keeps its place in its group)
            if p.key != LIST and hasattr(p.part, "keep_position"):
                p.part.keep_position(offset_of(p.key, p.part, p.x, p.y, p.w, p.h, self.size))
        s.update({k: v for k, v in self.offsets().items() if k in s})
        self.app.save_settings()
        log.info("%s: overlays arranged (%s)", self.overlay.client.label(), ", ".join(p.name for p in self.pieces))
        self.close()

    def close(self):
        self.app.arranger = None
        self.retaking = None
        try:
            self.top.destroy()
        except tk.TclError:
            pass

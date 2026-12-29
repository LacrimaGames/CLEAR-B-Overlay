"""Arrange overlays: move a character's overlays on a stand-in for its game window, in a window
of the app's own, instead of dragging them over the game (Overlays, General, Mouse).

Made for Linux through Wine: there a fullscreen game minimizes as soon as something else is
clicked, an overlay being dragged included, and some Linux desktops then keep the overlays
under the game. Here nothing is clicked over the game. Each overlay is drawn by its own code
(as unlocked: its name and a dashed edge), at its real size, where it is now; the stand-in
has the game window's size, so what is arranged here is where the overlays show in the game.
On Windows, with the game window shown, a picture of it is behind them.

Save keeps the places the way dragging does (from an edge, or from a point of the game
window), so they follow the game window when it moves or changes size.
"""
import logging
import tkinter as tk
from tkinter import ttk

from . import i18n as L, theme as T
from .overlays import placing as PL
from . import plugins as PG
from .overlays.floating import COLORS
from .winutil import client_origin_and_size, on_screen, wine_mode

log = logging.getLogger(__name__)

FALLBACK_SIZE = (1280, 960)    # the game's own size, when its window hasn't been seen shown yet
BACKDROP = "#1d2630"           # the stand-in for the game, without a picture
GRID = 80                      # its guide lines, every so many pixels
ROOM = (60, 200)               # (width, height) left free on the screen around the window
DARK = 12                      # a picture with no brighter channel than this is black (not drawn)
LIST = "list"


def game_size(overlay):
    """((width, height) of the game window's inside, known): now if it is shown, else as last
    seen shown, else the game's own size."""
    hwnd = overlay.client.hwnd
    if hwnd and on_screen(hwnd):
        game = client_origin_and_size(hwnd)
        if PL.usable(game):
            return tuple(game[2:]), True
    if overlay.game_size:
        return tuple(overlay.game_size), True
    return FALLBACK_SIZE, False


def picture(hwnd, size):
    """A PhotoImage of the game window's inside, if it is shown and has the size `size`; None
    through Wine (there the picture is asked from the game itself, which can keep the app
    waiting) or if it comes out black (a fullscreen game)."""
    if wine_mode() or not hwnd or not on_screen(hwnd):
        return None
    from . import portrait as PT
    from .buffs.icons import png
    try:
        got = PT.grab(hwnd)
    except Exception as e:
        log.debug("no picture of the game: %s", e)
        return None
    if not got or tuple(got[:2]) != tuple(size):
        return None
    w, h, data = got
    if max(data[::997] or b"\0") <= DARK:
        return None
    rgba = bytearray(len(data))
    rgba[0::4], rgba[1::4], rgba[2::4] = data[2::4], data[1::4], data[0::4]
    rgba[3::4] = bytes([255]) * (len(data) // 4)
    import base64
    return tk.PhotoImage(data=base64.b64encode(png(w, h, bytes(rgba))))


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
    from .buffs.overlay import TITLES            # (here: it imports the overlays, and one of them this)
    s = overlay.settings()
    app = getattr(overlay, "app", None)
    out = [(LIST, "Buff List", overlay)] if s.get("list_enabled", True) and PG.on(app, "combat") else []
    for part in overlay.floating:
        if not part.enabled() or not PG.kind_on(app, getattr(part, "kind", "")):
            continue               # (its plugin off: plugins.py)
        if getattr(part, "beside", lambda: False)():
            continue               # (the party beside the game's party list goes where that list is)
        name = TITLES.get(part.kind) or part.title.split(": ")[-1].capitalize()
        out.append((part.position_key, name, part))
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
    return part.placed(part._offset(), w, h, cw, ch)


def offset_of(key, part, x, y, w, h, size):
    """The [dx, dy] to save for the overlay at (x, y) on a game window of `size`."""
    cw, ch = size
    if key == LIST:
        return PL.list_offset(x, y, w, cw)
    return part.offset_at(x, y, w, h, cw, ch)


def default_of(overlay, key, part, w, h, size):
    """Where the overlay goes by default: (x, y) on a game window of `size`."""
    cw, ch = size
    if key == LIST:
        return PL.list_xy(overlay.default_offset(), cw)
    return part.placed(part.default, w, h, cw, ch)


class Arranger:
    """The window. `overlay`: the character's BuffOverlay."""

    def __init__(self, app, overlay):
        self.app, self.overlay = app, overlay
        self.size, self.known = game_size(overlay)
        self.pieces, self.moving = [], None
        name = overlay.client.name
        self.top = tk.Toplevel(app.root, bg=T.BG)
        self.top.title(f"Arrange overlays: {name}")
        T.dark_title_bar(self.top)
        frame = tk.Frame(self.top, bg=T.BG, padx=12, pady=10)
        frame.pack(fill="both", expand=True)
        head = tk.Frame(frame, bg=T.BG)
        head.pack(fill="x")
        T.label(head, f"Arrange {name}'s overlays", bg=T.BG, font=T.FONT_HEAD).pack(side="left")
        ttk.Button(head, text="Cancel", style="Small.TButton", command=self.close).pack(side="right")
        ttk.Button(head, text="Save", style="Accent.TButton", command=self.save).pack(side="right", padx=(0, 6))
        ttk.Button(head, text="Reset Positions", style="Small.TButton",
                   command=self.usual_places).pack(side="right", padx=(0, 6))
        cw, ch = self.size
        about = (f"Drag the overlays into position on the game window ({cw} × {ch}), then select Save."
                 if self.known else
                 (f"The game window has not been detected yet. The preview uses the game’s default size ({cw} × "
                  f"{ch})."))
        T.paragraph(frame, L.tr(about) + " " + L.tr("The overlays will appear in-game at the positions shown here. "
                                                    "This preview does not interact with the game."),
                    bg=T.BG, fg=T.MUTED).pack(fill="x", pady=(2, 8))
        self._build_stand_in(frame)
        self._fill()
        self.top.bind("<Escape>", lambda e: self.close())
        self.top.protocol("WM_DELETE_WINDOW", self.close)
        self.top.lift()
        self.top.focus_force()

    # ------------------------------------------------------------ the stand-in

    def _build_stand_in(self, parent):
        cw, ch = self.size
        sw, sh = self.top.winfo_screenwidth() - ROOM[0], self.top.winfo_screenheight() - ROOM[1]
        box = tk.Frame(parent, bg=T.BG)
        box.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(box, width=min(cw, sw), height=min(ch, sh), bg=BACKDROP,
                                highlightthickness=0, scrollregion=(0, 0, cw, ch))
        if cw > sw:
            bar = ttk.Scrollbar(box, orient="horizontal", command=self.canvas.xview)
            bar.pack(side="bottom", fill="x")
            self.canvas.configure(xscrollcommand=bar.set)
        if ch > sh:
            bar = ttk.Scrollbar(box, orient="vertical", command=self.canvas.yview)
            bar.pack(side="right", fill="y")
            self.canvas.configure(yscrollcommand=bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.picture = picture(self.overlay.client.hwnd, self.size)
        if self.picture is not None:
            self.canvas.create_image(0, 0, image=self.picture, anchor="nw")
        else:
            for x in range(GRID, cw, GRID):
                self.canvas.create_line(x, 0, x, ch, fill=T.mix(BACKDROP, "#ffffff", 0.05))
            for y in range(GRID, ch, GRID):
                self.canvas.create_line(0, y, cw, y, fill=T.mix(BACKDROP, "#ffffff", 0.05))
            self.canvas.create_line(cw // 2, 0, cw // 2, ch, fill=T.mix(BACKDROP, "#ffffff", 0.12), dash=(6, 4))
            self.canvas.create_line(0, ch // 2, cw, ch // 2, fill=T.mix(BACKDROP, "#ffffff", 0.12), dash=(6, 4))
            self.canvas.create_text(cw // 2, ch - 16, text=f"Game window  ·  {cw} × {ch}",
                                    fill=T.mix(BACKDROP, "#ffffff", 0.35), font=T.FONT_SMALL)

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

    def _move(self, piece, e):
        if not self.moving or self.moving[0] is not piece:
            return
        _, gx, gy = self.moving
        piece.x, piece.y = e.x_root - gx, e.y_root - gy
        self._clamp(piece)
        self.canvas.coords(piece.item, piece.x, piece.y)

    # ------------------------------------------------------------ the buttons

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
        for p in self.pieces:
            if p.key != LIST and hasattr(p.part, "keep_position"):
                p.part.keep_position(offset_of(p.key, p.part, p.x, p.y, p.w, p.h, self.size))
        s.update({k: v for k, v in self.offsets().items() if k in s})
        self.app.save_settings()
        log.info("%s: overlays arranged (%s)", self.overlay.client.label(), ", ".join(p.name for p in self.pieces))
        self.close()

    def close(self):
        self.app.arranger = None
        try:
            self.top.destroy()
        except tk.TclError:
            pass

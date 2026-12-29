"""What the rotation bar, the target frame and the party frames have in common.

Each is a window of its own over the game, placed relative to a point of the game window (its
"anchor": bottom centre for the bar, top centre for the target, left for the party) and
dragged to where the user wants it while the overlays are unlocked. Each has a header with its
name and, inside it on the right, a small gear that opens its quick settings (sizes, on/off),
like the buff list.

Like the list, they let the mouse through to the game while locked, and take clicks (for
dragging) while unlocked. The gear is drawn in the window itself: the window takes clicks, and
the focus, while the cursor is on it (buttons.py).
"""
import logging
import time
import tkinter as tk

from .. import plugins as PG
from .. import theme as T
from ..winutil import client_origin_and_size, move_window, not_closable
from ..buffs.presets import BUNDLES, pick
from . import placing as PL
from .buttons import HasButtons

log = logging.getLogger(__name__)

KEY = "#010203"           # the colour Windows makes see-through
GEAR = 18
HEAD_H = 20               # the header strip: the overlay's name, and its gear
BLINK_EVERY = 0.25
COLORS = {"bg": "#0b1118", "border": "#2a3a48", "head": "#7f93a3", "text": "#f2f6f8", "faint": "#5d7080",
          "low": "#e39b2d", "blink": "#ff4b3e", "ready": "#5fd08a",
          "shadow": "#000000", "ok": "#5fb0e0", "glow": "#ff4b3e", "off": "#3a4550", "unlocked": "#5fb0e0",
          "hp": "#2a8a4c", "hp_low": "#b8352c", "mp": "#3f7fd0", "bar_bg": "#1a222a", "mine": "#c9a0ff",
          "debuff": "#c0392b", "reflect": "#ff5a4e", "weak": "#5fd08a",
          "reflect_bg": "#b8261d", "drain_bg": "#7a2fb0",
          # the Dungeon Guide's affinities: weak (above), resists, null, reflects and absorbs
          "resist": "#e8d44d", "null": "#f0a040", "absorb": "#ff7066"}
HEAD = {"family": "Segoe UI"}     # the headings' font family (look.py: a Dashboard theme's, or this)
BADGES = {"on": False}            # colour-blind mode (look.py): a letter tag on every icon


def _words(name):
    """A name's words, without what's in brackets ("(any version)")."""
    return [w for w in name.split("(")[0].replace("-", " ").replace(":", " ").replace("/", " ").split()
            if w[:1].isalnum()]


def tag_of(name):
    """Two letters for an icon: the first two of a one-word name ("Tetrakarn": "Te"), else the
    first letters of its first two words ("Ability Boost": "AB")."""
    words = _words(name)
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:2]
    return words[0][0].upper() + words[1][0].upper()


def tags_of(names):
    """{name: tag} for icons shown together: tag_of(), and where two would share a tag, the
    first letters of the word where their names differ ("Demon Smile-Strength", "-Speed": "St",
    "Sp"); still the same, one letter more of that same word ("Makarakarn", "Demon Smile-Magic":
    "Mak", "Mag")."""
    names = list(dict.fromkeys(names))
    tags = {n: tag_of(n) for n in names}
    source = {n: (_words(n)[0] if len(_words(n)) == 1 else None) for n in names}   # the word a tag is from
    for length in (2, 3):
        groups = {}
        for n in names:
            groups.setdefault(tags[n], []).append(n)
        for tag, same in groups.items():
            if len(same) < 2:
                continue
            split = [_words(n) for n in same]
            at = next((i for i in range(max(map(len, split)))
                       if len({ws[i] if i < len(ws) else "" for ws in split}) > 1), None)
            for n, ws in zip(same, split):
                if length == 2 or source[n] is None:
                    source[n] = ws[at] if at is not None and at < len(ws) else (ws[-1] if ws else n)
                tags[n] = source[n][:length].capitalize()
    groups = {}
    for n in names:
        groups.setdefault(tags[n], []).append(n)
    for tag, same in groups.items():        # still the same ("Makarakarn", "Makakaja"): the first two
        if len(same) < 2:                   # letters and the first one where their words differ
            continue
        words = [source[n] or n for n in same]
        at = next((i for i in range(2, max(map(len, words)))
                   if len({w[i:i + 1].lower() for w in words}) > 1), None)
        for i, (n, w) in enumerate(zip(same, words)):
            tags[n] = (w[:2] + w[at:at + 1]).capitalize() if at is not None else f"{w[:2].capitalize()}{i + 1}"
    seen = {}
    for n in names:                         # and numbers for whatever is left the same
        seen.setdefault(tags[n], []).append(n)
    for tag, same in seen.items():
        if len(same) > 1:
            for i, n in enumerate(same):
                tags[n] = f"{tag[:2]}{i + 1}"
    return tags


def draw_tag(c, x, y, size, text):
    """A small letter tag in an icon's upper left corner, readable on any icon."""
    h = max(9, size // 2)
    font = ("Segoe UI", max(6, min(9, size // 3)), "bold")
    w = max(h, 4 + len(text) * max(5, size // 4))
    c.create_rectangle(x, y, x + w, y + h, fill="#000000", outline="")
    c.create_text(x + w / 2, y + h / 2, text=text, fill="#ffffff", font=font)


def seconds_text(left):
    if left < 10:
        return f"{left:.1f}"
    if left < 60:
        return str(int(left))
    s = int(left)
    if s < 3600:
        return f"{s // 60}:{s % 60:02d}"
    return f"{s // 3600}h" if s < 86400 else f"{s // 86400}d"


def shows_off(settings, section, sid):
    """Whether a watched buff that is off still shows in `section` ("you", "partner", "bar",
    "party", "target"): always, never, or only the ones chosen in the picker ("If off")."""
    mode = settings[f"off_{section}"]
    return mode == "all" or (mode == "chosen" and sid in settings["buff_show_off"])


def watched_states(effects, left, watch):
    """[(status ID, seconds left or None, on)] for the IDs in `watch`, bundles included."""
    current = {sid: left.get(sid) for sid in effects}
    out = []
    for sid in watch:
        on = pick(BUNDLES[sid], current) if sid in BUNDLES else (sid if sid in current else None)
        out.append((sid, current.get(on) if on is not None else None, on is not None))
    return out



def warn_colors(short=False):
    """(blinking, running low) colours: a short effect's (Rotation bar tab) or a long one's."""
    if short:
        return COLORS.get("short_blink", COLORS["blink"]), COLORS.get("short_low", COLORS["low"])
    return COLORS["blink"], COLORS["low"]

class Floating(HasButtons):
    header = True              # False: no header strip; the gear sits at the right of the first line
    first_line = HEAD_H        # without a header: the first line's height (for the gear)
    title = "CLEAR-B Overlay"
    position_key = ""          # the settings key of [dx, dy]
    anchor = (0.5, 0.5)        # (x, y) of the game window, and of this window, as fractions
    default = (0, 0)
    kind = ""                  # its quick settings

    def __init__(self, overlay):
        self.overlay, self.app = overlay, overlay.app
        self.visible, self.drag = False, None
        self.init_buttons()
        self.dragged_to = None         # (x, y) the window was last dragged to
        self.fonts = {}
        self.hits = []             # [(x0, y0, x1, y1, status ID, seconds left)]: icons with a tooltip
        self.tagged = []           # [(x, y, size, name)]: icons to tag in colour-blind mode
        self.tooltip = None        # tooltip.Tooltip, made when first needed
        self.top = tk.Toplevel(self.app.root)
        self.top.title(self.title)
        self.top.overrideredirect(True)
        not_closable(self.top)
        self.top.attributes("-topmost", True)
        self.top.configure(bg=KEY)
        self.top.attributes("-transparentcolor", KEY)
        self.canvas = T.ReusingCanvas(self.top, bd=0, highlightthickness=0, bg=KEY, width=10, height=10)
        self.canvas.pack()
        self.canvas.bind("<ButtonPress-1>", lambda e: self.press(e) or self._drag_start(e))
        self.canvas.bind("<B1-Motion>", self._drag_move)
        self.canvas.bind("<ButtonRelease-1>", self._drag_end)
        overlay.watch_focus(self.canvas)    # reachable while unlocked, or on its ⚙
        self.top.update_idletasks()
        self.top.withdraw()

    # ------------------------------------------------------------ for the kinds to fill in

    def enabled(self):
        return True

    def has_content(self):
        return False

    def size(self):
        return 100, 40

    def paint(self, c, w, h):
        pass

    # ------------------------------------------------------------ helpers

    def settings(self):
        return self.overlay.settings()

    def font(self, size, bold=False, family="Segoe UI"):
        key = (size, bold, family)
        if key not in self.fonts:
            self.fonts[key] = T.Font(family=family, size=size, weight="bold" if bold else "normal")
        return self.fonts[key]

    def head_font(self, size=8):
        """A heading's font: the theme's family (look.py)."""
        return self.font(size, True, HEAD["family"])

    def text(self, c, x, y, text, color, font, anchor="center"):
        """Text with a dark edge, readable on anything."""
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (1, 1)):
            c.create_text(x + dx, y + dy, text=text, fill=COLORS["shadow"], font=font, anchor=anchor)
        c.create_text(x, y, text=text, fill=color, font=font, anchor=anchor)

    def fit(self, text, font, width):
        """`text`, shortened with "…" to fit `width` pixels."""
        if font.measure(text) <= width:
            return text
        while text and font.measure(text + "…") > width:
            text = text[:-1]
        return text.rstrip() + "…"

    def blink_off(self):
        return int(time.monotonic() / BLINK_EVERY) % 2 == 1

    def status_name(self, sid):
        status = self.app.status_table().get(sid)
        if status is not None and status.name:
            return status.name
        return BUNDLES[sid].name if sid in BUNDLES else f"Status {sid}"

    def is_short(self, sid, full=None):
        """Whether effect `sid` is a short one: a debuff, or one whose full duration (`full`, else
        what's known of it) is up to the rotation bar's limit. Short ones warn and blink by their
        own settings (Rotation bar tab), long ones by the Buff list tab's."""
        if self.app.is_debuff(sid):
            return True
        if full is None:
            durations = getattr(self.app, "durations", None)
            try:
                full = durations.full(sid) if durations is not None else None
            except Exception:
                full = None
        return full is not None and full <= self.settings().get("bar_max_seconds", 60)

    def limits(self, sid=None, full=None):
        """(red and blinking at or below, orange at or below, short), in seconds, for effect `sid`:
        a short one's settings (is_short) or a long one's."""
        s = self.settings()
        if sid is not None and self.is_short(sid, full):
            return s.get("short_critical_seconds", 3), s.get("short_warn_seconds", 10), True
        return s.get("buff_critical_seconds", 60), s.get("buff_warn_minutes", 5) * 60, False

    def name_row(self, c, sid, x, y, w, size, left, on, font, glow_below=None, warn_at=None, short=False):
        """An effect as a line, `w` wide: its icon, its name, and its time left on the right."""
        self.icon(c, sid, x, y, size, left, on, font, glow_below, label=False, warn_at=warn_at, short=short)
        glow = on and glow_below is not None and left is not None and left <= glow_below
        low = on and not glow and warn_at is not None and left is not None and left <= warn_at
        when = ("on" if left is None else seconds_text(left)) if on else "off"
        color = COLORS["text"] if on else COLORS["faint"]
        blink, warn = warn_colors(short)
        mid = y + size / 2
        if not (glow and self.blink_off()):
            self.text(c, x + w, mid, when, blink if glow else warn if low else color, font, anchor="e")
        room = w - size - 12 - font.measure(when)
        self.text(c, x + size + 6, mid, self.fit(self.status_name(sid), font, room), color, font, anchor="w")
        self.hits.append((x, y, x + w, y + size, sid, left if on else None))

    def icon(self, c, sid, x, y, size, left, on, font, glow_below=None, label=True, warn_at=None, short=False):
        """A status icon with its seconds left under it (greyed when off; `label`: the seconds):
        red and blinking at `glow_below` seconds or less, orange at `warn_at` or less (in the
        short effects' colours with `short`)."""
        glow = on and glow_below is not None and left is not None and left <= glow_below
        low = on and not glow and warn_at is not None and left is not None and left <= warn_at
        blink, warn = warn_colors(short)
        frame = COLORS["off"] if not on else blink if glow else warn if low else \
            COLORS["debuff"] if self.app.is_debuff(sid) else COLORS["ok"]
        if not (glow and self.blink_off()):
            c.create_rectangle(x - 1, y - 1, x + size, y + size, outline=frame, width=2 if size >= 24 else 1)
        c.create_image(x, y, image=self.app.icon_for(sid, size, grey=not on), anchor="nw")
        if BADGES["on"]:                  # tagged once the whole overlay is drawn (tags_of)
            status = self.app.status_table().get(sid)
            self.tagged.append((x, y, size, status.name if status and status.name else f"Status {sid}"))
        self.hits.append((x - 2, y - 2, x + size + 2, y + size + 2, sid, left if on else None))   # (tooltip)
        if on and label:
            when = "on" if left is None else seconds_text(left)
            self.text(c, x + size / 2, y + size + 5 + font.metrics("linespace") / 2, when,
                      blink if glow else warn if low else COLORS["text"], font)

    def hp_bar(self, c, x, y, w, h, fraction, color=None):
        c.create_rectangle(x, y, x + w, y + h, fill=COLORS["bar_bg"], outline="")
        if fraction is not None:
            color = color or (COLORS["hp_low"] if fraction <= 0.3 else COLORS["hp"])
            c.create_rectangle(x, y, x + w * fraction, y + h, fill=color, outline="")

    # ------------------------------------------------------------ placing

    def saved_position(self):
        """Its kept [dx, dy]."""
        return self.settings()[self.position_key]

    def keep_position(self, offset):
        self.settings()[self.position_key] = offset

    def _offset(self):
        saved = self.saved_position() if hasattr(self, "saved_position") else self.settings()[self.position_key]
        return PL.sane(saved) or self.default

    def placed(self, offset, w, h, cw, ch):
        """(x, y) on a `cw` x `ch` game window of this overlay, `w` x `h` large, kept at `offset`."""
        return PL.anchored_xy(self.anchor, offset, w, h, cw, ch)

    def offset_at(self, x, y, w, h, cw, ch):
        """The [dx, dy] to keep for this overlay at (x, y) on a `cw` x `ch` game window."""
        return PL.anchored_offset(self.anchor, x, y, w, h, cw, ch)

    below = 0                  # pixels drawn below its usual size for now (it grows downward, keeping its place)

    def _xy(self, w, h):
        ox, oy, cw, ch = client_origin_and_size(self.overlay.client.hwnd)
        x, y = self.placed(self._offset(), w, h - getattr(self, "below", 0), cw, ch)
        return ox + x, oy + y

    @staticmethod
    def put(window, x, y, w=None, h=None, on_top=True):
        """Move `window` to screen (x, y) now. Tk's own geometry only moves it once the app is
        idle, which, while a window is dragged over the game, can be seconds away. Tk is told
        too, so it keeps the place."""
        window.geometry((f"{w}x{h}" if w else "") + f"+{int(x)}+{int(y)}")
        move_window(window, x, y, on_top)

    def _drag_start(self, e):
        if self.overlay.unlocked:
            self.drag = (e.x_root - self.top.winfo_x(), e.y_root - self.top.winfo_y())
            self.dragged_to = (self.top.winfo_x(), self.top.winfo_y())

    def _drag_move(self, e):
        # (where it was dragged to is kept: winfo_x/winfo_y report the old place until Windows
        # has moved the window)
        if self.drag:
            x, y = e.x_root - self.drag[0], e.y_root - self.drag[1]
            self.dragged_to = (x, y)
            self.put(self.top, x, y, on_top=False)

    def _drag_end(self, e):
        if not self.drag:
            return
        self.drag = None
        game = client_origin_and_size(self.overlay.client.hwnd)
        if not PL.usable(game):          # (the game minimized meanwhile: where it is now means nothing)
            log.info("%s: the game window is minimized: the new place isn't kept", self.title)
            return
        ox, oy, cw, ch = game
        x, y = self.dragged_to
        offset = self.offset_at(
            x - ox, y - oy, self.top.winfo_width(), self.top.winfo_height() - getattr(self, "below", 0), cw, ch)
        if hasattr(self, "keep_position"):
            self.keep_position(offset)
        else:
            self.settings()[self.position_key] = offset
        self.app.save_settings()

    # ------------------------------------------------------------ its buttons (buttons.py)

    def owner(self):
        return self.overlay

    def redraw(self):
        if self.visible:
            self.show()

    def pressed(self, name):
        if name == "gear":
            self.overlay.toggle_panel(self.kind, self.spot("gear"))

    def paint_buttons(self, c, w):
        """The ⚙, inside the header on the right (without a header: at the right of the first line)."""
        line = HEAD_H if self.header else self.first_line
        x, y = w - GEAR - 3, (line - GEAR) // 2 + 1
        self.zones["gear"] = (x, y, x + GEAR, y + GEAR)
        c.create_rectangle(x, y, x + GEAR - 1, y + GEAR - 1, fill=COLORS["bg"], outline="")
        c.create_text(x + GEAR // 2, y + GEAR // 2, text="⚙", font=("Segoe UI Symbol", 11),
                      fill=T.ACCENT_HI if self.button_colors("gear", self.kind) else COLORS["head"])

    # ------------------------------------------------------------ every tick

    def show(self):
        unlocked = self.overlay.unlocked
        if not PG.kind_on(self.app, self.kind) or not self.enabled() or not (unlocked or self.has_content()):
            self.hide()                 # (its plugin off: plugins.py)
            return
        w, h = self.render(self.canvas)
        if not self.drag:
            x, y = self._xy(w, h)
            self.put(self.top, x, y, w, h, on_top=False)
        else:
            # being dragged: where it was dragged to, not winfo_x/winfo_y, which still report the
            # old place until Windows has moved it (the buttons would jump back there)
            x, y = self.dragged_to
            self.top.geometry(f"{w}x{h}")
        if not self.visible:
            self.top.deiconify()
            self.visible, self.click_through = True, None
        self.mouse_style()
        self._hover()

    def render(self, c):
        """Draw this overlay into canvas `c` (its own, or a preview's on the Overlays tab): its
        size (w, h)."""
        unlocked = self.overlay.unlocked
        w, body_h = self.size()
        h = body_h + (HEAD_H if self.header else 0)
        c.delete("all")
        c.configure(width=w, height=h)
        self.hits, self.tagged = [], []
        if unlocked:
            c.create_rectangle(1, 1, w - 2, body_h - 2, outline=COLORS["unlocked"], dash=(4, 3), fill=COLORS["bg"])
        self.paint(c, w, body_h)
        if self.tagged:                  # colour-blind mode: letters apart from each other on this overlay
            tags = tags_of([name for *_, name in self.tagged])
            for x, y, size, name in self.tagged:
                draw_tag(c, x, y, size, tags[name])
        if unlocked and not self.has_content():
            self.text(c, w // 2, body_h // 2, self.title.split(": ")[-1], COLORS["text"], self.font(9, True))
        if self.header:
            c.move("all", 0, HEAD_H)               # the body goes under the header
            self.hits = [(x0, y0 + HEAD_H, x1, y1 + HEAD_H, *rest) for x0, y0, x1, y1, *rest in self.hits]
            c.create_rectangle(0, 0, w - 1, HEAD_H, fill=COLORS["bg"],
                               outline=COLORS["unlocked"] if unlocked else COLORS["border"])
            self.paint_head(c, w, unlocked)
        self.zones = {}
        self.paint_buttons(c, w)
        c.finish()
        return w, h

    def head_name(self):
        return self.title.split(": ")[-1].upper()

    def paint_head(self, c, w, unlocked, left=6):
        """The header's name (from `left`), cut to fit before the ⚙."""
        name = self.head_name() + ("  ·  drag" if unlocked else "")
        c.create_text(left, HEAD_H // 2 + 1, text=self.fit(name, self.head_font(), w - GEAR - 8 - left), anchor="w",
                      fill=COLORS["head"], font=self.head_font())

    # ------------------------------------------------------------ tooltips

    # Locked, the window lets the mouse through, so it never hears of the cursor: where the
    # cursor is gets looked up every tick instead.

    def note(self):
        """(title, text, small line) to show in full by the cursor, over the usual tooltips: a
        message too long for the header, say. None: nothing."""
        return None

    def pointer_on_me(self):
        try:
            x, y = self.top.winfo_pointerxy()
            return 0 <= x - self.top.winfo_rootx() < self.top.winfo_width() and \
                0 <= y - self.top.winfo_rooty() < self.top.winfo_height()
        except tk.TclError:
            return False

    def header_line(self, c, w, text, color):
        """The header's text instead of its name, cut to fit; what was cut short is kept
        (header_cut) for note() to show in full."""
        room = w - GEAR - 14
        self.header_cut = text if self.head_font().measure(text) > room else None
        c.create_rectangle(1, 1, w - GEAR - 6, HEAD_H - 1, fill=COLORS["bg"], outline="")
        c.create_text(6, HEAD_H // 2 + 1, text=self.fit(text, self.head_font(), room), anchor="w",
                      fill=color, font=self.head_font())

    def _hover(self):
        if self.tooltip is None:
            from .tooltip import Tooltip
            self.tooltip = Tooltip(self.app, self.title)
        note = self.note()
        if note:
            self.tooltip.show(note)
            return
        self.tooltip.follow(self.top, self.hits)

    def _hide_tip(self):
        if self.tooltip is not None:
            self.tooltip.hide()

    def hide(self):
        self._hide_tip()
        self.lose_hover()
        if self.visible:
            self.top.withdraw()
            self.visible = False
            self.overlay.close_panel(self.kind)

    def windows(self):
        return [self.top] if self.visible else []

    def close(self):
        if self.tooltip is not None:
            self.tooltip.close()
        self.top.destroy()

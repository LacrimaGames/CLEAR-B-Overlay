"""The buff overlay: one client's watched buffs, drawn over its game window.

A compact list under a header with the character's name: one line per watched buff, with its
name, its time left, and a bar behind the line that empties as the buff runs out (once its full
duration is known). A buff turns orange when it runs low, red and blinking near the end, and
shows as "missing" when it isn't active at all. A chime plays when a watched buff runs low or
ends (sounds.py).

The overlay shows while the game window is in front. The mouse goes through it to the game,
except while it is unlocked for dragging. Its gear and quick settings (and the overlays while
unlocked) take clicks: the game reads the mouse directly whenever it is the active window, so
while the cursor is on one of those, it becomes the active window, and the game gets the focus
back when the cursor leaves.
The gear button in its header opens a quick panel: unlock dragging, the partner's buffs, sizes,
and tick watched buffs on and off. Short buffs go to the rotation bar (bar.py) instead of the
list; the target and party frames (frames.py) come with it. Each has its own gear.
"""
import logging
import os
import math
import time
import tkinter as tk
from tkinter import ttk

from . import status as B
from . import sounds
from .bar import RotationBar, in_list, on_bar
from .presets import BUNDLES, in_rotation
from ..overlays.floating import BADGES, HEAD, draw_tag, shows_off, tags_of
from ..overlays.frames import PartyFrames, TargetFrame
from ..overlays.focus import FocusFrame
from ..overlays.marker import TargetMarker
from ..overlays.skill_range import SkillRange
from ..overlays.callout_banner import CalloutBanner
from ..overlays.enemies_left import RoomArrow, RoomCount, RoomMap
from ..overlays.recap import RecapFrame
from ..overlays.bag_badge import BagBadge
from ..party_down import PartyDown
from ..supplies import SupplyBadge
from ..runs import RunOverlay
from ..overlays.gear_frame import GearFrame
from ..teleport.window import TeleportWindow
from ..overlays.clock import ClockOverlay
from ..guides.popup import GuidePopup
from ..quest_panel import QuestPanel
from ..digitalize import DigiInfo
from ..overlays.gear_sets import GearSetsBar
from .. import plugins as PG
from .. import ready as READY
from .. import refresh as REFRESH
from .. import equip as E
from ..overlays import placing as PL, splash as SPLASH
from ..overlays.splash import Splash
from ..overlays.buttons import HasButtons, inside
from .. import popups
from .. import theme as T
from .. import gear as GR
from ..overlays.gear_frame import WARN
from ..winutil import (client_origin_and_size, covered, force_foreground, in_front, move_window, on_screen,
                       app_in_front, keep_on_top, mouse_button_down, not_closable, wine_mode,
                       overlay_style, set_activatable, toplevel_hwnd, user32)

READ_EVERY = 0.5         # seconds between reads of the game's effects (Normal; refresh.py sets it)
SAME_POLL = 0.04         # seconds: two clients starting their reads closer than this read a poll apart
BOOT_MOST = 45.0         # seconds the overlays wait at most for their first reads (then show anyway)
HAND_BACK_EVERY, HAND_BACK_LOOKS = 15, 130     # ms between looks whether the mouse button is up, and how many
FAILED_AGAIN = 60.0      # seconds until the same error of an overlay is logged again
ON_TOP_EVERY = 1.0       # Wine mode: seconds between putting the overlays back on top
BLINK_EVERY = 0.5
HEAD_H, PAD = 20, 4
GEAR = 18
ALPHA = 0.9
DEBUFF = "#c0392b"       # the frame round a debuff's icon
SILENT_UP_TO = 60        # seconds: buffs lasting this long or less never play a sound


TRADE_WINDOW = 283       # the trade window's control (its item panel is 284)


def trading(client):
    """Whether the client's trade window is open."""
    reads = client.reads
    control = reads.control(TRADE_WINDOW)
    return bool(control) and reads.shown(control) is True and "(hidden)" not in str(client.gui.describe(control))


def silent(row, settings):
    """No sound for a short buff: one on the rotation bar, a rotation buff, or one lasting a
    minute or less (wherever it shows)."""
    return on_bar(row, settings) or in_rotation(row.sid) or (row.full is not None and row.full <= SILENT_UP_TO)
DEFAULT_TOP = 190        # the list's default place: this far down, by the right edge
SPLIT_GAP = 16      # the TOGGLE BUFFS heading above the buffs that are just on (no timer)
SWITCH_GAP = 4      # between the switch skills' icons
COLORS = {
    "bg": "#0b1118", "border": "#2a3a48", "head": "#7f93a3", "name": "#e4edf2",
    "ok": "#2f8fc4", "warn": "#e39b2d", "critical": "#e2473c", "untimed": "#4a7a5a",
    "missing_bg": "#2a1215", "missing": "#ff6b5e", "unknown": "#5d7080",
}

log = logging.getLogger("buffs.overlay")


def dim(color, factor=0.35):
    """`color` darkened, for the bar behind a line's text."""
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    bg = [int(COLORS["bg"][i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(c * factor + d * (1 - factor)) for c, d in zip((r, g, b), bg))


def move(items, index, at):
    """Move items[index] to just before what is at `at` now (len(items): to the end), in place.
    Returns whether the order changed."""
    if not 0 <= index < len(items) or not 0 <= at <= len(items) or at in (index, index + 1):
        return False
    item = items.pop(index)
    items.insert(at - 1 if at > index else at, item)
    return True


def shown_watch(settings, who):
    """The buffs a character watches for `who`, without the ones ticked off in the quick panel."""
    hidden = settings[f"buff_hidden_{who}"]
    return [sid for sid in settings[f"buff_watch_{who}"] if sid not in hidden]


# With "Show the overlays on every client": a game window not in front shows its overlays
# only while less than this share of it is covered by other windows.
COVERED_HIDES = 0.25


def arrange(s, label, keyed_rows):
    """(the buff list's sections [(key, title, [Row])], the rotation bar's [(key, [Row])]) from
    each target's ("you", "partner") rows, as settings `s` want them."""
    sections, bar = [], []
    for key, rows in keyed_rows:
        watch = shown_watch(s, key)
        listed = [r for r in rows if in_list(r, s) and (r.state != "missing" or shows_off(s, key, r.sid))]
        if listed or key == "you":
            sections.append((key, "Partner" if key == "partner" else label, listed))
        # the bar keeps the watch order: icons that move about can't be found at a glance
        barred = [r for r in rows if on_bar(r, s) and (r.state != "missing" or shows_off(s, "bar", r.sid))]
        bar.append((key, sorted(barred, key=lambda r: watch.index(r.sid) if r.sid in watch else 0)))
    return sections, bar



def short_levels(s):
    """(orange at, red at, up to which full duration) for short buffs: settings `s`'s."""
    return s.get("short_warn_seconds", 10), s.get("short_critical_seconds", 3), s.get("bar_max_seconds", 60)

class BuffOverlay(HasButtons):
    def __init__(self, app, client):
        self.app, self.client = app, client
        self.trackers = {"you": B.Tracker(app.durations), "partner": B.Tracker(app.durations)}
        self.tracked_name = client.name     # whose buffs the trackers have seen
        # At start the overlays wait (a loading message over the game instead) until their first
        # reads have worked, so they don't show half filled in (_boot_ready)
        self.splash = Splash(app, client)
        # while unlocked: a banner at the top of the game window says so (and how to lock again)
        self.unlocked_banner = Splash(app, client, text=SPLASH.UNLOCKED_TEXT, sub=SPLASH.UNLOCKED_SUB,
                                      dots=False, at_top=True)
        self.booted = False
        self.boot_at = None                 # when the character was first known
        self.boot_reads = set()             # what has been read once: "buffs", "target", "party", "gear"
        # Re-entering the game (the character's entity number changes; a zone change keeps it):
        # the loading message again, as at start, and the depository found again too
        self.me = None                      # the character's entity number, last read
        self.reentered = False              # loading again after re-entering the game
        self.fonts = {}
        self.fitted = {}                    # (name, width, font) -> the name, shortened to fit
        self.sections = []          # [(key, title, [Row])] from the last read
        self.rows = {}              # {"you" | "partner": [Row]} from the last read
        self.bar_rows = []          # [(who, [Row])] for the rotation bar
        self.read_at = 0.0              # when your buffs were last read (the countdown sounds count from it)
        self.cycle_at = 0.0             # when the last round of reads began
        self.to_read = []               # what's left of this round: one a poll ("buffs", then the frames)
        self.talk_at = 0.0              # when the conversation check last looked
        self.switches = []          # [(skill number, name, description, icon number)] that are on
        self.hits = []              # [(x0, y0, x1, y1, what, seconds left)] for the tooltip
        self.tooltip = None         # overlays/tooltip.Tooltip, made when first needed
        self.effects = None         # ({status: stacks}, {status: seconds left}, when) of yours, last read
        self.visible = False
        self.drag = None
        self.talking = False           # talking to an NPC (dialogue, store) or trading: the overlays hide
        self.logged_decisions = None   # what Debug logging last said the overlay shows
        self.panel = None
        self.floating = ()          # its floating overlays
        self.extras = []            # panels on the game's windows (tank search, price check): .top, .visible
        self.unlocked = False       # dragging allowed, for this client's overlays only
        self.game_size = None       # (width, height) of the game window's inside, last seen shown
        self.focused = None         # (window, hwnd) made the active window while the cursor is on it
        self.typing = None          # a panel whose search box was clicked: it keeps the keyboard, the
                                    # cursor on it or not, until a click elsewhere (or Escape)
        self.init_buttons()         # the list's ⚙, drawn in its header (buttons.py)

        self.top = tk.Toplevel(app.root)
        self.top.title("CLEAR-B Overlay: buffs")
        self.top.overrideredirect(True)
        not_closable(self.top)
        self.top.attributes("-topmost", True)
        self.top.attributes("-alpha", ALPHA)
        self.canvas = T.ReusingCanvas(self.top, bd=0, highlightthickness=0, bg=COLORS["bg"], width=200, height=HEAD_H)
        self.canvas.pack()
        self.canvas.bind("<ButtonPress-1>", lambda e: self.press(e) or self._drag_start(e))
        self.canvas.bind("<B1-Motion>", self._drag_move)
        self.canvas.bind("<ButtonRelease-1>", self._drag_end)
        self.watch_focus(self.canvas)   # reachable while unlocked, or on its ⚙ (locked, the mouse goes through)
        self.top.update_idletasks()
        self.top.withdraw()

        self.bar = RotationBar(self)
        self.target = TargetFrame(self)
        self.marker = TargetMarker(self)         # on the target itself, in the game (overlays/marker.py)
        self.skill_range = SkillRange(self)      # the skills too far from it, on the game's skill bar
        self.focus = FocusFrame(self)            # the focus target (Ctrl+T; overlays/focus.py)
        self.callouts = CalloutBanner(self)      # the callouts' banner (callouts.py)
        self.recap = RecapFrame(self)            # the death recap (death_recap.py)
        self.enemies_left = RoomCount(self)      # the enemies left in the room (rooms.py) ...
        self.room_map = RoomMap(self)            # ... a small map of it
        self.room_arrow = RoomArrow(self)        # ... and an arrow to the nearest one
        self.bag = BagBadge(self)                # the bag space badge (overlays/bag_badge.py)
        self.supplies = SupplyBadge(self)        # supplies running low (supplies.py)
        self.run = RunOverlay(self)              # the run's loot, Macca and XP (runs.py)
        self.party = PartyFrames(self)
        self.party_down = PartyDown(self)        # a party member died: pulse, banner, ping (the party frames feed it)
        self.durability = GearFrame(self)
        self.teleport_window = TeleportWindow(self)    # every place, with the game's list open
        self.clock = ClockOverlay(self)                # the time and the Moon on the game's compass
        self.gear_sets = GearSetsBar(self)
        self.dungeon_guide = GuidePopup(self)
        self.quest_panel = QuestPanel(self)
        self.digi_info = DigiInfo(self)          # the box on the game's Digitalize window (digitalize.py)
        self.floating = (self.bar, self.target, self.focus, self.callouts, self.party, self.durability,
                         self.gear_sets, self.dungeon_guide, self.quest_panel, self.recap, self.bag, self.supplies,
                         self.run, self.teleport_window, self.clock, self.marker, self.enemies_left, self.room_map,
                         self.room_arrow, self.skill_range)

    def settings(self):
        return self.app.char_settings(self.client.name)

    # ------------------------------------------------------------ sizes

    def font(self, size, bold=False):
        key = (size, bold)
        if key not in self.fonts:
            self.fonts[key] = T.Font(family="Segoe UI", size=size, weight="bold" if bold else "normal")
        return self.fonts[key]

    def _dims(self):
        """(width, icon size, row height, font, bold font, time column width) from the settings."""
        s = self.settings()
        font, bold = self.font(s["list_text"]), self.font(s["list_text"], True)
        icon = s["list_icon"]
        row_h = max(icon + 3, font.metrics("linespace") + 5)
        return s["list_width"], icon, row_h, font, bold, bold.measure("11h 34m") + 4

    # ------------------------------------------------------------ reading

    def read(self):
        """Read the client's and its partner's effects, and turn them into lines."""
        client = self.client
        if client.name != self.tracked_name:      # a re-login as someone else: start afresh
            self.trackers = {"you": B.Tracker(self.app.durations), "partner": B.Tracker(self.app.durations)}
            self.tracked_name = client.name
        s = self.settings()                      # this character's own settings
        table = client.status_table()
        # durations are facts about the game, the same for every character
        warn, critical = s["buff_warn_minutes"] * 60, s["buff_critical_seconds"]
        targets = []
        fx = client.game.character_effects()        # your own buffs: always (the list's switch is enough)
        self.effects = (fx.get("effects", {}), fx.get("effectsLeft", {}), time.monotonic())   # (digitalize.py)
        targets.append(("you", fx.get("effects", {}), fx.get("effectsLeft", {})))
        if s["buffs_partner"] and shown_watch(s, "partner"):    # no empty PARTNER section
            partner = self._partner()
            if partner is not None:
                targets.append(("partner", partner.get("effects", {}), partner.get("effectsLeft", {})))
        alerts, self.rows = [], {}
        for key, effects, left in targets:
            watch = shown_watch(s, key)
            rows, new = self.trackers[key].update(effects, left, watch, table, warn, critical, short_levels(s))
            self.rows[key] = rows       # for the app window's "Watched buffs" card
            alerts += [(kind, r) for kind, r in new if not silent(r, s)]   # short buffs come and go
        self.sections, self.bar_rows = arrange(s, client.label(), [(key, self.rows[key]) for key, *_ in targets])
        self.switches = []
        if s.get("list_switches", True) and getattr(client, "switches", None):
            sw = client.switches
            self.switches = [(n,) + sw.skill(n) for n in sw.on()]     # (number, name, about, icon)
        if self.app.settings.get("verbose_log"):
            self._log_decisions(targets, s)
        self.app.durations.flush()
        if alerts and s["buff_sound"] and self.sounds_allowed():
            kind = "ended" if any(k == "ended" for k, _ in alerts) else "low"
            sounds.play(kind, s[f"sound_{kind}"])
        for kind, row in alerts:
            log.info("%s: %s %s", client.label(), row.name, "is running low" if kind == "low" else "ended")


    def _log_decisions(self, targets, s):
        """Log what each watched buff does on the overlay, and the effects on you and your
        partner that aren't watched, whenever any of it changes."""
        now = []
        for key, effects, _ in targets:
            rows = self.rows.get(key, [])
            for r in rows:
                if r.state == "missing" and not shows_off(s, "bar" if on_bar(r, s) else key, r.sid):
                    where = "hidden (off)"
                else:
                    where = "rotation bar" if on_bar(r, s) else "buff list"
                now.append((key, r.sid, r.name, r.state, where))
            watched = set(shown_watch(s, key))
            covered = {m for w in watched for m in (BUNDLES[w].members if w in BUNDLES else (w,))}
            for sid in sorted(int(k) for k in effects):
                if sid not in covered:
                    now.append((key, sid, self.app.status_table().get(sid).name
                                if self.app.status_table().get(sid) else f"Status {sid}", "on", "not watched"))
        if now != self.logged_decisions:
            self.logged_decisions = now
            log.debug("%s: buffs now: %s", self.client.label(),
                      "; ".join(f"{k} {sid} {name}: {state}, {where}" for k, sid, name, state, where in now)
                      or "none")

    def _partner(self):
        """The summoned partner's data, or None when no partner is out."""
        try:
            if not self.client.game.partner:
                return None
            return self.client.game.partner_data()
        except Exception:
            return None

    # ------------------------------------------------------------ drawing

    def _split_at(self, rows):
        """Where the TOGGLE BUFFS heading goes in `rows`: before the first buff that is just on
        (they come last); None if there is none."""
        return next((i for i, r in enumerate(rows) if r.state == "untimed"), None)

    def _height(self):
        row_h = self._dims()[2]
        h = HEAD_H + PAD
        for key, _, rows in self.sections:
            if key == "partner":
                h += HEAD_H - 4
            h += len(rows) * row_h + (SPLIT_GAP if self._split_at(rows) is not None else 0)
            if key == "you":
                h += self._switch_height(rows)
        return h + PAD

    def _switch_layout(self):
        """(icon size, icons per line, lines) of the switch skills' strip."""
        width, icon = self._dims()[:2]
        per_line = max(1, (width - 2 * PAD + SWITCH_GAP) // (icon + SWITCH_GAP))
        return icon, per_line, -(-len(self.switches) // per_line)

    def _switch_height(self, rows_above):
        if not self.switches:
            return 0
        icon, per_line, lines = self._switch_layout()
        return (SPLIT_GAP if rows_above else 2) + lines * (icon + SWITCH_GAP)

    def _draw_switches(self, c, y, rows_above):
        """The switch skills that are on, as their icons (name and description in the tooltip)."""
        width = self._dims()[0]
        icon, per_line, lines = self._switch_layout()
        if rows_above:
            c.create_line(PAD + 4, y + SPLIT_GAP // 2, width - PAD - 4, y + SPLIT_GAP // 2, fill=COLORS["border"])
            y += SPLIT_GAP
        else:
            y += 2
        tags = tags_of([name for _, name, _, _ in self.switches]) if BADGES["on"] else {}
        for i, (number, name, about, icon_number) in enumerate(self.switches):
            x = PAD + (i % per_line) * (icon + SWITCH_GAP)
            iy = y + (i // per_line) * (icon + SWITCH_GAP)
            c.create_rectangle(x - 1, iy - 1, x + icon, iy + icon, outline=COLORS["untimed"])
            c.create_image(x, iy, image=self.app.skill_icon(icon_number, icon), anchor="nw")
            if BADGES["on"]:
                draw_tag(c, x, iy, icon, tags[name])
            self.hits.append((x - 2, iy - 2, x + icon + 2, iy + icon + 2, ("skill", name, about), None))
        return y + lines * (icon + SWITCH_GAP)

    def _follow_pointer_tip(self):
        """The tooltip of the buff or switch under the cursor (overlays/tooltip.py)."""
        if self.tooltip is None:
            from ..overlays.tooltip import Tooltip
            self.tooltip = Tooltip(self.app, "CLEAR-B Overlay: buffs")
        self.tooltip.follow(self.top, self.hits if self.visible else [])

    def draw(self, c=None):
        """Draw the list into its own canvas, or `c` (a preview's on the Overlays tab)."""
        c = c or self.canvas
        c.delete("all")
        width, _, row_h, *_ = self._dims()
        h = self._height()
        c.configure(width=width, height=h)
        if c.cget("bg") != COLORS["bg"]:           # the look changed (overlays/look.py)
            c.configure(bg=COLORS["bg"])
        unlocked = self.unlocked
        head = (HEAD["family"], 8, "bold")
        c.create_rectangle(0, 0, width - 1, h - 1, outline="#5fb0e0" if unlocked else COLORS["border"],
                           dash=(4, 3) if unlocked else None)
        title = self.client.label().upper() + ("   ·   drag to move" if unlocked else "")
        c.create_text(PAD + 4, HEAD_H // 2 + 1, text=title, anchor="w", fill=COLORS["head"], font=head)
        blink_off = int(time.monotonic() / BLINK_EVERY) % 2 == 1
        self.hits = []
        y = HEAD_H + PAD
        for key, title, rows in self.sections:
            if key == "partner":
                c.create_text(PAD + 4, y + (HEAD_H - 4) // 2, text="PARTNER", anchor="w",
                              fill=COLORS["head"], font=head)
                y += HEAD_H - 4
            split = self._split_at(rows)
            for i, row in enumerate(rows):
                if i == split:                     # the buffs that are just on, under their heading
                    if i:
                        c.create_line(PAD + 4, y + 1, width - PAD - 4, y + 1, fill=COLORS["border"])
                    c.create_text(PAD + 4, y + SPLIT_GAP // 2 + 1, text="TOGGLE BUFFS", anchor="w",
                                  fill=COLORS["head"], font=head)
                    y += SPLIT_GAP
                self._draw_row(c, row, y, blink_off)
                self.hits.append((PAD, y, width - PAD, y + row_h, row.sid,
                                  row.left if row.state not in ("missing", "untimed") else None))
                y += row_h
            if key == "you" and self.switches:
                y = self._draw_switches(c, y, bool(rows))
        x, y = width - GEAR - 3, (HEAD_H - GEAR) // 2 + 1        # the ⚙, in the header on the right
        self.zones = {"gear": (x, y, x + GEAR, y + GEAR)}
        c.create_rectangle(x, y, x + GEAR - 1, y + GEAR - 1, fill=COLORS["bg"], outline="")
        c.create_text(x + GEAR // 2, y + GEAR // 2, text="⚙", font=("Segoe UI Symbol", 11),
                      fill=T.ACCENT_HI if self.button_colors("gear", "list") else COLORS["head"])
        c.finish()

    def _fit(self, text, width, font):
        """`text`, shortened with "…" to fit `width` pixels, so it never runs under the time."""
        key = (text, width, str(font))
        if key not in self.fitted:
            fitted = text
            while fitted and font.measure(fitted + ("…" if fitted != text else "")) > width:
                fitted = fitted[:-1]
            self.fitted[key] = fitted if fitted == text else fitted.rstrip() + "…"
        return self.fitted[key]

    @staticmethod
    def _debuff_frame(c, x, mid, size):
        c.create_rectangle(x - 1, mid - size // 2 - 1, x + size, mid + size - size // 2, outline=DEBUFF, width=1)

    def _stack_count(self, c, x, mid, size, stacks):
        """A buff's stack count, small, on its icon's lower right corner (as on the party frames)."""
        font = self.font(max(6, self.settings()["list_text"] - 2), True)
        bx, by = x + size - 1, mid + size // 2
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (1, 1)):
            c.create_text(bx + dx, by + dy, text=str(stacks), fill="#000000", font=font, anchor="se")
        c.create_text(bx, by, text=str(stacks), fill=COLORS["name"], font=font, anchor="se")

    def _draw_row(self, c, row, y, blink_off):
        width, icon_size, row_h, font, bold, time_w = self._dims()
        x0, x1 = PAD, width - PAD
        icon = self.app.icon_for(row.sid, icon_size)
        text_x = x0 + icon_size + 6
        name = self._fit(row.name, x1 - 6 - time_w - text_x, font)
        mid = y + row_h // 2
        debuff = self.app.is_debuff(row.sid)
        if row.state == "missing":
            c.create_rectangle(x0, y + 1, x1, y + row_h - 1, fill=COLORS["missing_bg"], outline="")
            c.create_image(x0 + 3, mid, image=icon, anchor="w")
            if debuff:
                self._debuff_frame(c, x0 + 3, mid, icon_size)
            c.create_text(text_x, mid, text=name, anchor="w", fill=COLORS["name"], font=font)
            if not blink_off:
                c.create_text(x1 - 6, mid, text="missing", anchor="e", fill=COLORS["missing"], font=bold)
            return
        color = COLORS[row.state]
        _, _, short_up_to = short_levels(self.settings())
        if row.state in ("warn", "critical") and (debuff or (row.full is not None and row.full <= short_up_to)):
            color = COLORS.get(f"short_{row.state}", color)        # (a short one: its own colours)
        frac = row.fraction
        if frac is not None and not (row.state == "critical" and blink_off):
            c.create_rectangle(x0, y + 1, x0 + (x1 - x0) * frac, y + row_h - 1, fill=dim(color), outline="")
            c.create_rectangle(x0, y + row_h - 3, x0 + (x1 - x0) * frac, y + row_h - 1, fill=color, outline="")
        elif frac is None:          # full duration not learned yet: a thin grey line
            c.create_rectangle(x0, y + row_h - 2, x1, y + row_h - 1, fill=COLORS["unknown"], outline="")
        c.create_image(x0 + 3, mid, image=icon, anchor="w")
        if debuff:
            self._debuff_frame(c, x0 + 3, mid, icon_size)
        if row.stacks > 1:
            self._stack_count(c, x0 + 3, mid, icon_size, row.stacks)
        c.create_text(text_x, mid, text=name, anchor="w", fill=COLORS["name"], font=font)
        if row.state == "untimed":
            right, right_color = "on", COLORS["head"]
        else:
            right, right_color = B.time_text(row.left), (color if row.state != "ok" else COLORS["name"])
        if not (row.state == "critical" and blink_off):
            c.create_text(x1 - 6, mid, text=right, anchor="e", fill=right_color,
                          font=bold if row.state in ("warn", "critical") else font)

    # ------------------------------------------------------------ the list's ⚙ (buttons.py)

    def owner(self):
        return self

    def redraw(self):
        if self.visible:
            self.draw()

    def pressed(self, name):
        if name == "gear":
            self.toggle_panel("list", self.spot("gear"))

    def follow_pointer(self, x, y):
        """Every 30 ms (App.watch_clicks): the cursor is at screen (x, y). An overlay takes
        clicks while it is on one of its buttons."""
        for part in (self,) + tuple(self.floating):
            try:
                part.pointer_at(x, y)
            except Exception as e:          # (closed meanwhile)
                log.debug("%s: pointer check failed: %s", self.client.label(), e)

    # ------------------------------------------------------------ placing

    def default_offset(self):
        return -self._dims()[0] - 16, DEFAULT_TOP

    def _offset(self):
        return PL.sane(self.settings()["buff_position"]) or self.default_offset()

    def _place(self):
        ox, oy, cw, ch = client_origin_and_size(self.client.hwnd)
        dx, dy = PL.list_xy(self._offset(), cw)     # a negative x is from the right edge
        x, y = ox + dx, oy + dy
        self.top.geometry(f"{self._dims()[0]}x{self._height()}+{x}+{y}")
        self._place_extras(x, y)

    def _place_extras(self, x, y):
        if self.panel_is("list") and "gear" in self.zones:
            self.panel.place_by(self.spot("gear"))

    def _drag_start(self, e):
        if self.unlocked:
            self.drag = (e.x_root - self.top.winfo_x(), e.y_root - self.top.winfo_y())

    def _drag_move(self, e):
        if self.drag:
            x, y = e.x_root - self.drag[0], e.y_root - self.drag[1]
            self.top.geometry(f"+{x}+{y}")
            self._place_extras(x, y)

    def _drag_end(self, e):
        if not self.drag:
            return
        self.drag = None
        game = client_origin_and_size(self.client.hwnd)
        if not PL.usable(game):          # (the game minimized meanwhile: where it is now means nothing)
            log.info("%s: the game window is minimized: the buff list's new place isn't kept", self.client.label())
            return
        ox, oy, cw, ch = game
        self.settings()["buff_position"] = PL.list_offset(self.top.winfo_x() - ox, self.top.winfo_y() - oy,
                                                          self._dims()[0], cw)
        self.app.save_settings()

    # ------------------------------------------------------------ the quick panels

    def panel_is(self, kind):
        return self.panel is not None and self.panel.kind == kind

    def toggle_panel(self, kind, gear):
        """Open the quick settings of `kind` ("list", "bar", "target", "party") by its gear, or
        close them if they are open."""
        was = self.panel.kind if self.panel else None
        if self.panel:
            self.panel.close()
        if was != kind:
            self.panel = QuickPanel(self, kind, gear)
            self.panel.place_by(gear)
        self._redraw_gears()

    def close_panel(self, kind):
        if self.panel_is(kind):
            self.panel.close()

    def panel_closed(self):
        self.panel = None
        self._redraw_gears()
        self.top.after(150, self.give_back_focus)

    def _redraw_gears(self):
        for f in (self,) + tuple(self.floating):
            self._each(f, f.redraw)

    # ------------------------------------------------------------ the mouse

    def set_unlocked(self, on):
        """Let this client's overlays be dragged (or not). Unlocking closes the quick settings,
        so they don't cover what is being moved."""
        self.unlocked = bool(on)
        if on and self.panel:
            self.panel.close()
        self.app.unlock_changed(self)

    def clickable_windows(self):
        """This client's windows that can take clicks: the overlays (on their buttons, or
        anywhere while unlocked) and the quick settings."""
        windows = [self.top] if self.visible else []
        windows += [f.top for f in self.floating if f.visible]
        if self.panel and self.panel.shown:
            windows.append(self.panel.top)
        windows += [e.top for e in self.extras if e.visible and e.top is not None]
        return windows

    def pointer_over_us(self, x, y):
        """Whether the cursor at screen (x, y) is where we take clicks: a button, the quick
        settings, or (unlocked) an overlay."""
        if self.panel and self.panel.shown and inside(self.panel.top, x, y):
            return True
        if any(e.visible and e.top is not None and inside(e.top, x, y) for e in self.extras):
            return True
        for part in (self,) + tuple(self.floating):
            if part.visible and (part.zone_at(x, y) or (self.unlocked and inside(part.top, x, y))):
                return True
        return False

    def outside_click(self, x, y, on_game):
        """A click that isn't on this client's clickable windows: the quick settings close, and
        a click into this client's game (`on_game`) while unlocked locks the overlays again."""
        if self.pointer_over_us(x, y):
            return
        if self.typing is not None:           # (typing in a search box: done, the game gets the keyboard)
            self.typing = None
            self._release()
        if self.panel:
            self.panel.close()
        if self.unlocked and on_game == self.client.hwnd:
            self.set_unlocked(False)

    # The game reads the mouse directly while it is the active window, so it would see a click
    # on a gear or quick panel too. While the cursor is on one, that window is made the active
    # window instead; when the cursor leaves, the game gets its focus back.

    def watch_focus(self, widget):
        widget.bind("<Enter>", lambda e: self.take_focus(widget.winfo_toplevel()), add="+")
        widget.bind("<Leave>", lambda e: self.top.after(150, self.give_back_focus), add="+")

    def take_focus(self, window):
        if wine_mode():
            return                       # (Wine mode: a click makes a window active, nothing else)
        if self.focused and self.focused[0] is window:
            return
        if self.typing is not None and window is not self.typing:
            return                       # (typing in a search box: it keeps the keyboard; the game
                                         # isn't active either, so it doesn't see clicks meanwhile)
        if not (in_front(self.client.hwnd) or self.focused):
            return
        hwnd = toplevel_hwnd(window)
        set_activatable(window, True)
        if force_foreground(hwnd):
            self._release(keep_focus=True)
            self.focused = (window, hwnd)
        else:
            set_activatable(window, False)

    def _release(self, keep_focus=False):
        """Make the focused window un-activatable again; hand the focus back to the game if it
        is still ours (not if the user went on to the buff picker, say)."""
        if not self.focused:
            return
        window, hwnd = self.focused
        self.focused = None
        try:
            set_activatable(window, False)
        except tk.TclError:          # it was closed meanwhile
            pass
        if keep_focus or not self.client.hwnd:
            return
        ours = {hwnd, 0}            # 0: the focused window was closed (a quick panel's ×)
        for w in [self.top] + self.clickable_windows():
            try:
                ours.add(toplevel_hwnd(w))
            except tk.TclError:
                pass
        if user32.GetForegroundWindow() in ours:
            force_foreground(self.client.hwnd)

    def focus_gone_elsewhere(self):
        """When the player went on to another program (a browser, Discord) while one of the
        overlay's windows had the keyboard (a panel, a search box being typed in): that window
        lets go of it, quietly (the focus isn't taken back), so the overlays hide as they do
        whenever the game isn't in front. True if it did."""
        if not self.focused or app_in_front() or in_front(self.client.hwnd):
            return False
        window, _ = self.focused
        self.focused, self.typing = None, None
        try:
            set_activatable(window, False)
        except tk.TclError:
            pass
        log.info("%s: another program is in front: the overlays let go of the keyboard", self.client.label())
        return True

    def mixing(self):
        """Whether Auto mixing runs on this client: its overlays hide meanwhile (only the mixing's
        progress bar shows, and nothing covers what it clicks)."""
        mixer = getattr(self.app, "mixer", None)
        teleports = getattr(self.app, "teleports", None)      # a warp under way: the same
        return (mixer is not None and mixer.running is self.client) or \
            (teleports is not None and teleports.going(self.client) is not None)

    def game_shown(self):
        """Whether this client's overlays show: while its game window is in front, or, with
        "Show the overlays on every client" (for two monitors), while any of the game clients is
        in front and this one's window isn't minimized."""
        hwnd = self.client.hwnd
        if in_front(hwnd):
            return True
        if not (self.app.settings.get("overlays_all_clients") and on_screen(hwnd) and self.app.game_in_front()):
            return False
        try:                       # not while other windows (Discord, the other game) cover it
            return covered(hwnd, os.getpid()) < COVERED_HIDES
        except Exception as e:
            log.debug("%s: can't tell what covers the game window: %s", self.client.label(), e)
            return True

    def give_back_focus(self):
        if not self.focused:
            return
        if self.typing is not None:           # (a search box was clicked: it keeps the keyboard)
            try:
                if self.typing.winfo_viewable():
                    return
            except tk.TclError:               # (closed meanwhile)
                pass
            self.typing = None
        x, y = self.top.winfo_pointerxy()
        if not self.pointer_over_us(x, y):
            self._release()

    def hand_back(self, looks=HAND_BACK_LOOKS):
        """The game in front again, now: a click on one of our windows started something in the game (a
        warp) and that window is gone. The pointer may well stay where it is, and then no Leave says so.
        Not before the mouse button is up: the game reads the mouse itself while it is in front, and
        would take the rest of that click for its own."""
        if wine_mode():
            return                       # (Wine mode: the app never moves the focus)
        if mouse_button_down():
            if looks > 0:
                self.top.after(HAND_BACK_EVERY, lambda: self.hand_back(looks - 1))
            return                       # (held longer: tick() does it)
        self._release()
        if app_in_front() and self.client.hwnd:      # (Windows went on to another window of ours)
            force_foreground(self.client.hwnd)

    # ------------------------------------------------------------ every tick

    def tick(self):
        client = self.client
        unlocked = self.unlocked
        if not client.hwnd or not client.name or self.mixing():
            self._hide()
            if self.focused and not mouse_button_down():
                self.give_back_focus()   # (the window the pointer was on is hidden: what runs needs the game in front)
            return
        s = self.settings()
        app = self.app
        self.read_game()
        if PG.on(app, "runlog"):
            try:
                self.run.tick()          # (a run is kept track of with the overlays shown or not)
            except Exception as e:
                log.debug("%s: run tracking failed: %s", client.label(), e)
        turn = getattr(app, "marker_turn", lambda: None)
        turn()
        self.look_for_talk()
        turn()
        if PG.on(app, "guide") or PG.on(app, "quests"):
            self.look_for_dungeon()
            turn()
        if PG.on(app, "combat"):
            self.count_down(s)
        if self.app.overlays_hidden():   # all overlays off (General tab, the tray icon's menu)
            self._hide()
            self.splash.hide()
            return
        if not self.booted:
            if self.boot_at is None:
                self.boot_at = time.monotonic()
            waited = time.monotonic() - self.boot_at
            missing = self._boot_missing()
            first = not self.boot_reads                    # (nothing read yet: nothing to show)
            if not missing or waited >= BOOT_MOST:
                self.booted, self.reentered = True, False
                self.splash.hide()
                self.splash.still_loading(())
                log.info("%s: overlays ready after %.1f s%s", client.label(), waited,
                         "" if waited < BOOT_MOST else f" (still missing: {missing})")
            else:
                # each overlay shows as soon as it has its data (_not_ready); a note names what is left
                self.splash.still_loading(() if first else missing.split(", "))
                # (right after CLEAR-B starts its own window is in front: the message shows then too)
                if (self.game_shown() or (app_in_front() and on_screen(client.hwnd))) and not self.talking:
                    self.splash.show()
                else:
                    self.splash.hide()
                if first:
                    self._hide()
                    return
        self.focus_gone_elsewhere()      # (another program in front: not "focused" any more)
        if self.focused:
            self.give_back_focus()       # in case a Leave event was missed
        # (a minimized game window - a fullscreen game minimizes when the app's window is
        # clicked, through Wine - has nothing to put overlays on: none show, even with the
        # app in front, so its window gets clicks without overlays appearing meanwhile)
        game_up = on_screen(client.hwnd)
        if game_up:
            game = client_origin_and_size(client.hwnd)
            if PL.usable(game):
                self.game_size = game[2:]        # (for Arrange overlays while it is minimized)
        ours = wine_mode() and app_in_front() and game_up     # (Wine mode: one of our windows clicked active)
        # (unlocked: shown for dragging, but only with the game or one of ours in front, never
        # over a browser the player went on to)
        unlocked_shown = unlocked and (self.game_shown() or (app_in_front() and game_up))
        if not (self.game_shown() or unlocked_shown or self.focused or ours) or (self.talking and not unlocked):
            self._hide()
            return
        # ("Preview active. Move overlays to ...")
        self._each(self.unlocked_banner, self.unlocked_banner.show if unlocked_shown else self.unlocked_banner.hide)
        self._show_all(s)

    def _show_list(self, s):
        if s["list_enabled"] and PG.on(self.app, "combat"):
            if not self.drag:
                self._place()
            self.draw()
            self._follow_pointer_tip()
            if not self.visible:
                self.top.deiconify()
                self.visible, self.click_through = True, None
            self.mouse_style()
        else:
            self._hide_list()

    def _not_ready(self):
        """The overlays that wait for their data still, while the app starts or the character comes back
        into the game: {"list", "bar", ...}. The others show already."""
        if getattr(self, "booted", True):
            return frozenset()
        waiting = {kind for kind in ("target", "party") if kind not in self.boot_reads}
        named = getattr(self.client, "_table", None) or getattr(self.app, "table", None)     # (or a saved copy)
        if "buffs" not in self.boot_reads or not named:
            waiting |= {"list", "bar"}
        if "gear" not in self.boot_reads or self.durability.waiting:
            waiting.add("durability")
        return waiting

    def _show_all(self, s):
        """Every overlay as it is now, each on its own (_each); the Target Marker moves on in between."""
        waiting, turn = self._not_ready(), getattr(self.app, "marker_turn", lambda: None)
        self._each(self, self._hide_list if "list" in waiting else lambda: self._show_list(s))
        self._each(self.bar, self.bar.hide if "bar" in waiting else lambda: self.bar.show_rows(self.bar_rows))
        turn()
        for name in ("target", "focus", "callouts", "recap", "bag", "supplies", "run", "party", "durability",
                     "gear_sets", "dungeon_guide", "quest_panel", "clock", "teleport_window", "marker",
                     "enemies_left", "room_map", "room_arrow", "skill_range"):
            part = getattr(self, name, None)
            if part is not None:
                self._each(part, part.hide if name in waiting else part.show)
                turn()
        if getattr(self, "digi_info", None) is not None and PG.on(self.app, "digitalize"):
            self._each(self.digi_info, self.digi_info.tick)
        if self.panel:
            self._each(self.panel, self.panel.refresh)
        if wine_mode() and not self.drag and time.monotonic() - getattr(self, "on_top_at", 0) >= ON_TOP_EVERY:
            self.on_top_at = time.monotonic()      # (Wine: a dragged or clicked window can drop behind the game)
            for window in self.clickable_windows():
                try:
                    keep_on_top(window)
                except Exception as e:
                    log.debug("%s: can't keep an overlay on top: %s", self.client.label(), e)

    def sounds_allowed(self):
        """Sounds play, unless all overlays are hidden and "Play sounds even while all overlays are
        hidden" is off (General tab)."""
        app = self.app
        hidden = getattr(app, "overlays_hidden", lambda: False)()
        return not hidden or app.settings.get("sounds_when_hidden", True)

    def count_down(self, s):
        """Buffs with a sound of their own (Buffs tab: ♪) count down their last 5 seconds with it:
        once at 5 left, twice at 4, ... five times at 1 (sounds.countdown)."""
        chosen = s.get("buff_sounds") or {}
        if not chosen or not self.sounds_allowed():
            return
        counted = self.__dict__.setdefault("counted", {})
        since = time.monotonic() - self.read_at
        for who, rows in self.rows.items():
            for row in rows:
                key = (who, row.sid)                 # (the same buff on you and your partner: each its own)
                if str(row.sid) not in chosen or row.state in ("missing", "untimed") or row.left is None:
                    counted.pop(key, None)
                    continue
                left = row.left - since
                if left > sounds.COUNTDOWN_FROM + 1:
                    counted.pop(key, None)           # (refreshed: count down again next time)
                    continue
                beat = sounds.countdown(left)
                second = math.ceil(left)
                if beat is None or counted.get(key) == second:
                    continue
                counted[key] = second
                plays, gap = beat
                path = chosen[str(row.sid)]
                for i in range(plays):
                    self.top.after(i * gap, lambda p=path: sounds.play("low", p))

    def _hide_list(self):
        self.lose_hover()
        if self.tooltip is not None:
            self.tooltip.hide()
        if self.visible:
            self.top.withdraw()
            self.close_panel("list")
            self.visible = False

    def _boot_missing(self):
        """What the app still loads after the start, or after re-entering the game (empty: ready):
        LOADING's keys, ", " between them."""
        missing = [k for k in ("buffs", "target", "party", "gear") if k not in self.boot_reads]
        # the client's own status table: a saved copy stands in at first, until it is found
        # (a few seconds), and names and icons can differ until then
        if getattr(self.client, "_table", None) is None and PG.on(getattr(self, "app", None), "combat"):
            missing.append("the status table")
        # (the switch skills aren't waited for: their search can take 10-20 s the first time; they
        # join the buff list once found)
        d = self.durability
        if d.enabled() and d.waiting and PG.on(getattr(self, "app", None), "gear"):
            missing.append("the gear's names")
        # after re-entering the game: your depository found again (the Gear Swapper's boxes)
        post = getattr(getattr(self.client, "prices", None), "post", None)
        if getattr(self, "reentered", False) and post is not None and self.depository_used():
            try:
                post.check_reentry()
                post.look_again()             # (looks only while yours isn't found)
                if not post.found_yours():
                    missing.append("your depository")
            except Exception as e:
                log.debug("%s: depository check failed: %s", self.client.label(), e)
        return ", ".join(missing)

    def depository_used(self):
        """Whether a feature that is on reads your bazaar and depository (bazaar.BazaarPost): the
        Bazaar and Depository price checks, the prices and slots on hover in your own
        boxes, the Gear Swapper's sets. If none is, they aren't looked for on re-entering the game
        (a search reads all of its memory); each still looks for them itself when it's used."""
        g = getattr(self.app, "settings", {}) or {}
        if PG.on(self.app, "bazaar") and \
                any(g.get(k, True) for k in ("bazaar_price_check", "depository_price_check", "hover_prices")):
            return True
        if PG.on(self.app, "lookup") and g.get("lookup_point_own", False):
            return True
        return PG.on(self.app, "gear") and bool(self.settings().get("gear_sets"))

    def look_for_talk(self):
        """Every refresh.talk_every seconds, on its own (not with the round of reads): talking to
        an NPC (dialogue, store window) or trading? The game hides its HUD then, and so do we."""
        now = time.monotonic()
        if now - self.talk_at < REFRESH.get("talk_every"):
            return
        self.talk_at = now
        client = self.client
        try:
            self.talking = bool(client.game.in_conversation()) or trading(client)
        except Exception as e:
            log.debug("%s: conversation read failed: %s", client.label(), e)

    def look_for_dungeon(self):
        """Which room your character is in, for the Dungeon Guide (guides/popup.py; every half second),
        and your quests, for the quest tracker (quest_panel.py; every few seconds)."""
        app = getattr(self, "app", None)
        for part, plugin in ((getattr(self, "dungeon_guide", None), "guide"),
                             (getattr(self, "quest_panel", None), "quests")):
            if part is None or not PG.on(app, plugin):
                continue
            try:
                part.look()
            except Exception as e:
                log.debug("%s: %s look failed: %s", self.client.label(), part.kind, e)

    def read_game(self):
        """A round of reads every refresh.read_every seconds: your buffs, then the target, party and
        durability frames, one a poll, so no single update holds up the others (the cast bar's
        loop runs in between). Two clients don't begin their rounds in the same poll."""
        client, now = self.client, time.monotonic()
        if not self.to_read and now - self.cycle_at >= REFRESH.get("read_every"):
            last = getattr(self.app, "reads_begun", None)
            if last is not None and 0 <= now - last[1] < SAME_POLL and last[0] is not self:
                return                            # (another client began this poll: next poll)
            try:
                self.app.reads_begun = (self, now)
            except AttributeError:
                pass
            self.cycle_at = now
            combat, gear = PG.on(self.app, "combat"), PG.on(self.app, "gear")
            parts = (("buffs", combat), (self.target, combat), (getattr(self, "focus", None), combat),
                     (self.party, combat), (self.durability, gear))
            self.to_read = [p for p, on in parts if p is not None and on]
            if not combat:
                self.check_reentry()     # (else with the buffs' read)
            for p, on in parts:          # (a plugin that's off: nothing read, nothing waited for)
                if p is not None and not on:
                    self.boot_reads.add(p if p == "buffs" else p.kind)
        if not self.to_read:
            return
        part = self.to_read.pop(0)
        if part == "buffs":
            self.read_at = now
            self.check_reentry()
            try:
                self.read()
                self.boot_reads.add("buffs")
            except Exception as e:      # memory moving under us, a loading screen, ...
                log.debug("%s: buff read failed: %s", client.label(), e)
            return
        try:
            part.read()
        except Exception as e:
            log.debug("%s: %s read failed: %s", client.label(), part.kind, e)
        finally:              # (read once, with or without something to show: no party, say)
            self.boot_reads.add(part.kind)

    def check_reentry(self):
        """Back in the game after re-entering it (the character's entity number changed): the
        overlays load again behind the loading message, as at start."""
        try:
            me = self.client.reads.me()
        except Exception:
            me = None
        if me is None:
            return                            # (logged out, a loading screen: wait)
        if self.me is not None and me != self.me:
            log.info("%s: back in the game: loading the overlays again", self.client.label())
            self.booted, self.boot_at, self.boot_reads, self.reentered = False, None, set(), True
        self.me = me

    def _boot_ready(self):
        return not self._boot_missing()

    def _hide(self):
        self._each(self.unlocked_banner, self.unlocked_banner.hide)
        if getattr(self, "digi_info", None) is not None:
            self._each(self.digi_info, self.digi_info.hide)
        for f in self.floating:
            self._each(f, f.hide)
        self._each(self, self._hide_list)
        if self.panel:
            self._each(self.panel, self.panel.close)

    def _each(self, part, update):
        """One overlay's update: its failing never stops the others'. The same error is logged once
        in FAILED_AGAIN seconds; an overlay whose window is gone isn't taken for shown any more."""
        try:
            update()
        except Exception as e:
            failed, key, now = self.__dict__.setdefault("failed", {}), (type(part).__name__, str(e)), time.monotonic()
            if now - failed.get(key, -FAILED_AGAIN) >= FAILED_AGAIN:
                failed[key] = now
                log.exception("%s: %s: update failed", self.client.label(), type(part).__name__)
            try:
                if getattr(part, "visible", False) and not part.top.winfo_exists():
                    part.visible = False
            except Exception:
                pass

    def close(self):
        self.splash.close()
        if getattr(self, "digi_info", None) is not None:
            self.digi_info.close()
        self.unlocked_banner.close()
        self.app.durations.flush(force=True)
        if self.panel:
            self.panel.close()
        for f in self.floating:
            f.close()
        self.top.destroy()


# What each quick panel offers: (settings key, label, lowest, highest, step) per size.
SIZES = {
    "list": [("list_width", "Width", 160, 600, 10), ("list_icon", "Icons", 12, 48, 1),
             ("list_text", "Text", 7, 20, 1)],
    "bar": [("bar_icon", "Icons", 16, 96, 2), ("bar_text", "Text", 7, 24, 1),
            ("bar_max_seconds", "Rotation buffs: up to (s)", 5, 600, 5)],
    "target": [("target_width", "Width", 160, 700, 10), ("target_icon", "Icons", 12, 64, 2),
               ("target_text", "Text", 7, 24, 1)],
    "marker": [("marker_size", "Size (%)", 60, 200, 10), ("marker_skills_size", "Skill size (%)", 60, 200, 10)],
    "focus": [("focus_width", "Width", 160, 700, 10), ("focus_icon", "Icons", 12, 64, 2),
              ("focus_text", "Text", 7, 24, 1)],
    "callouts": [("callout_text", "Text", 10, 32, 1)],
    "party": [("party_width", "Width", 120, 500, 10), ("party_icon", "Icons", 12, 48, 2),
              ("party_text", "Text", 7, 20, 1)],
    "gear": [("gear_width", "Width", 180, 500, 10), ("gear_text", "Text", 7, 18, 1)],
    "teleport_window": [("teleport_window_size", "Size (%)", 60, 150, 5)],
    "clock": [("clock_text", "Text", 7, 20, 1)],
    "gear_sets": [("gear_sets_icon", "Icons", 24, 96, 4)],
    "quests": [("quest_width", "Width", 220, 600, 10), ("quest_text", "Text", 7, 14, 1)],
    "guide": [("guide_large_width", "Large guide width", 640, 1400, 20),
              ("guide_small_width", "Small guide width", 200, 500, 10),
              ("guide_width", "Text guide width", 240, 700, 10), ("guide_text", "Text", 7, 14, 1)],
    "recap": [("recap_width", "Width", 300, 700, 10), ("recap_text", "Text", 7, 16, 1)],
    "enemies_left": [("enemies_left_text", "Text", 7, 20, 1),
                     ("room_arrow_from", "Show arrow at or below (enemies)", 1, 20, 1)],
    "room_map": [("room_map_width", "Width", 160, 500, 10)],
    "bag": [("bag_text", "Text", 7, 20, 1), ("bag_warn", "Turn orange at free slots", 0, 30, 1)],
    "supplies": [("supplies_text", "Text", 7, 20, 1)],
    "run": [("run_width", "Width", 220, 500, 10), ("run_text", "Text", 7, 16, 1),
            ("run_gap", "Seconds remaining before expiration", 10, 900, 10)],
    "lookup": [("lookup_width", "Width", 320, 700, 10), ("lookup_text", "Text", 7, 16, 1),
               ("lookup_rows", "Results shown", 3, 20, 1)],
}
SWITCHES = {
    "list": [("buffs_partner", "Show my partner’s buffs"),
             ("list_switches", "Show toggle buffs")],
    "bar": [("bar_enabled", "Enable the Rotation Bar"),
            ("range_bar", "Mark tracked skills that are too far from your target"),
            ("colours_bar", "Colour tracked skills by how your target reacts to them")],
    "target": [("target_enabled", "Enable the Target Overlay"), ("target_names", "Show buff and debuff names"),
               ("target_debuffs", "Show debuffs"),
               ("target_affinities", "Show Reflect, Drain, and Weakness effects"),
               ("target_casts", "Show enemy cast bars"),
               ("target_distance", "Show your distance to the target"),
               ("marker_enabled", "Show the Target Marker")],
    "marker": [("marker_enabled", "Enable the Target Marker"),
               ("marker_offscreen", "Show an arrow when your target is out of view")],
    "focus": [("focus_enabled", "Enable the Focus Target")],
    "callouts": [("callouts_on", "Callouts: play a sound and show this banner")],
    "party": [("party_enabled", "Enable the Party Overlay"),
              ("party_demons", "Show party members’ demons"),
              ("party_debuffs", "Highlight debuffs on party members"),
              ("party_beside", "Merge the SMT party window into the overlay"),
              ("party_focus_hp", "Enable HP Focus")],
    "gear": [],          # (switched on and off on the Repair tab only: hidden, its ⚙ is out of reach)
    "teleport_window": [("teleport_enabled", "Enable the teleport window")],
    "clock": [("clock_enabled", "Enable the clock on the compass")],
    "gear_sets": [("gear_sets_enabled", "Show the gear sets bar")],
    "quests": [("quest_tracker", "Show the Quest Tracker")],
    "guide": [("dungeon_guide", "Automatically show the Dungeon Guide when entering a dungeon")],
    "recap": [("recap_enabled", "Show the Death Recap when your character dies")],
    "enemies_left": [("enemies_left_enabled", "Show how many enemies are left"),
                     ("room_map_enabled", "Show a small map of the room"),
                     ("room_arrow_enabled", "Show an arrow to the nearest enemy")],
    "room_map": [("room_map_enabled", "Show a small map of the room")],
    "bag": [("bag_enabled", "Show available inventory space"), ("bag_sound", "Play a chime when inventory "
                                                                             "space is low")],
    "supplies": [("supplies_badge", "Show an in-game badge when a supply item is running low"),
                 ("supplies_sound", "Play a chime when a supply item is running low")],
    "run": [("run_overlay", "Show the Run Log overlay while a run is active"), ("run_summary", "Show a summary when a run ends")],
    "lookup": [("lookup_panel", "Show Item Lookup in-game (Ctrl+I)"),
               ("lookup_point", "Show item details on hover (stalls and Analyze)"),
               ("lookup_point_own", "Also show item details in your inventory, boxes, and Material Tank")],
}
# The overlays that show buffs or effects you watch: only their panels have Choose buffs.
BUFF_KINDS = ("list", "bar", "target", "party", "focus")
# Switches that are for every character (the app's settings, not the character's).
GLOBAL_SWITCHES = {"dungeon_guide", "callouts_on", "lookup_panel", "lookup_point", "lookup_point_own"}
OFF_FIRST = {"lookup_point_own"}       # switches that are off until turned on
OF_ANOTHER = {"marker_enabled": "marker", "range_bar": "range",    # switches of another plugin: only there while it is on
              "colours_bar": "colours"}
TITLES = {"list": "Buff List", "bar": "Rotation Bar", "target": "Target Frame", "party": "Party Frames",
          "focus": "Focus Target", "marker": "Target Marker", "callouts": "Callouts",
          "gear": "Equipment Durability", "gear_list": "Equipment Durability",
          "teleport_window": "Teleport Window", "clock": "Game Clock",
          "gear_sets": "Gear Sets", "quests": "Quest Tracker",
          "guide": "Dungeon Guide", "recap": "Death Recap", "bag": "Bag Space",
          "enemies_left": "Enemy Tracker", "room_map": "Room Map",
          "supplies": "Supplies", "run": "Run", "lookup": "Item Lookup"}
HINTS = {
    "bar": ("Short-duration buffs are added here automatically. Use Where in Choose Buffs to add or remove other "
            "buffs."),
    "target": "Effects selected under Target in Choose Buffs appear first and are highlighted.",
    "focus": "Press Ctrl+T (configured on the Hotkeys tab) to set your current target as the Focus Target. "
             "Press it again or select × to clear it. The frame uses the style of the Target Frame. Effects "
             "selected under Target in Choose Buffs appear first.",
    "callouts": ("Applies to all characters. Configure tracked casts, enemies, and alert sounds under Tools → "
                 "Callouts."),
    "party": "Displays the party buffs you track. Select them under Party in Choose Buffs.",
    "gear": "Configure durability warnings under Tools → Repair.",
    "teleport_window": "Opens with the game's destination list. Choose your favourites and set the Ariadne "
                       "skill's key under Tools → Teleporter.",
    "clock": "Choose a style under Overlays → Game Clock.",
    "quests": "Manage hidden quests and re-enable the tracker under Tools → Quest Tracker.",
    "guide": "In the header, select the four arrows for the large guide, the small screen for the small guide, "
             "or – for the header only. Applies to all characters. Manage your own guides and hidden dungeons "
             "under Tools → Dungeon Guide.",
    "recap": ("Shows damage taken during the last 5 seconds. The recap disappears when you are revived or when "
              "you select ×."),
    "enemies_left": "See all settings and a preview under Overlays → Enemy Tracker.",
    "room_map": "Red dots are enemies that are still alive, orange dots are optional enemies, and the white "
                "arrow is you. The Room Map is hidden while the small Dungeon Guide is open because both show "
                "the same map.",
    "bag": "Inventory capacity is read while the inventory window is open.",
    "supplies": "Choose tracked items and target quantities under Overlays → Bag and Supplies.",
    "run": "View recorded runs and their drops under Tools → Run Log.",
    "lookup": "Press Ctrl+I (configured on the Hotkeys tab) to show or hide Item Lookup. Search by name, ID, or "
              "stat line. S1 lists set bonuses, S2 lists stats, and S3 lists effects. Open Tools → Item Lookup "
              "to browse all items.",
    "gear_sets": "While this window is open, select a set on the bar to edit it here. Manage gear sets and item "
                 "locations under Tools → Gear Swapper.",
}


class QuickPanel:
    """Quick settings of one overlay part, by its gear: unlock to drag, on/off switches, sizes,
    and for the list the watched buffs to tick on and off (a ticked-off buff stays watched)."""

    def __init__(self, overlay, kind, gear):
        self.overlay, self.app, self.kind, self.gear = overlay, overlay.app, kind, gear
        self.top = tk.Toplevel(self.app.root, bg=T.CARD, highlightthickness=1, highlightbackground=T.BORDER)
        self.top.title("CLEAR-B Overlay: quick settings")
        self.top.withdraw()          # shown by the first place_by(), already in position
        self.top.overrideredirect(True)
        not_closable(self.top, self.close)
        self.top.attributes("-topmost", True)
        self.shown = False
        try:
            game_height = client_origin_and_size(overlay.client.hwnd)[3]
        except Exception:
            game_height = 700
        area, inner = T.scrolled(self.top, bg=T.CARD, max_height=max(240, game_height - 80))
        area.pack(fill="both", expand=True)
        self.body = tk.Frame(inner, bg=T.CARD, padx=12, pady=10)
        self.body.pack(fill="both", expand=True)
        self.v_unlock = tk.BooleanVar()
        self.shape = None
        self.build()
        popups.dress(self.top, self.app)
        self.top.update_idletasks()
        overlay.watch_focus(self.top)    # keeps the game from seeing clicks on the panel

    def build(self):
        s = self.overlay.settings()
        self._keep_typed_name()                  # (a set's name being typed: kept, not lost)
        self.keep_name = None
        for w in self.body.winfo_children():
            w.destroy()
        head = tk.Frame(self.body, bg=T.CARD)
        head.pack(fill="x")
        T.label(head, TITLES[self.kind], font=T.FONT_HEAD).pack(side="left")
        close = T.label(head, "×", fg=T.MUTED, font=("Segoe UI", 12), cursor="hand2")
        close.pack(side="right", padx=(12, 0))
        close.bind("<Button-1>", lambda e: self.close())
        if self.kind == "gear_list":
            self._gear_list(s)
            self.shape = self._shape(s)
            return
        self.v_unlock.set(self.overlay.unlocked)
        ttk.Checkbutton(self.body, text="Unlock to drag (select the game to lock)", style="Card.TCheckbutton",
                        variable=self.v_unlock, command=self._unlock).pack(anchor="w", pady=(8, 2))
        for key, text in SWITCHES[self.kind]:
            if key in OF_ANOTHER and not PG.on(self.app, OF_ANOTHER[key]):
                continue
            var = tk.BooleanVar(value=bool((self.app.settings if key in GLOBAL_SWITCHES else s).get(key, key not in OFF_FIRST)))
            ttk.Checkbutton(self.body, text=text, style="Card.TCheckbutton", variable=var,
                            command=lambda k=key, v=var: self._switch(k, v)).pack(anchor="w", pady=2)
        grid = tk.Frame(self.body, bg=T.CARD)
        grid.pack(fill="x", pady=(8, 0))
        for i, (key, text, lo, hi, step) in enumerate(SIZES[self.kind]):
            T.label(grid, text).grid(row=i, column=0, sticky="w", pady=2)
            var = tk.StringVar(value=str(s[key]))
            ttk.Spinbox(grid, from_=lo, to=hi, increment=step, width=5, textvariable=var, state="readonly",
                        command=lambda k=key, v=var: self._size(k, v)).grid(row=i, column=1, sticky="e",
                                                                             padx=(12, 0), pady=2)
        grid.columnconfigure(0, weight=1)
        if self.kind == "teleport_window":
            self._styles(s, "teleport_style", "Style")
        if self.kind == "guide":
            self._styles(self.app.settings, "guide_open_as", "Open the guide as")
        if self.kind in HINTS:
            T.label(self.body, HINTS[self.kind], fg=T.FAINT, font=T.FONT_SMALL, wraplength=220,
                    justify="left").pack(anchor="w", pady=(8, 0))
        if self.kind == "gear_sets":
            self._gear_sets()
        if self.kind == "list":
            self._watched(s)
        if self.kind == "party":
            self._watched(s, (("party", "PARTY BUFFS"),))
        if self.kind in BUFF_KINDS:
            b = ttk.Button(self.body, text="Choose Buffs…", style="Ghost.TButton", command=self._picker)
            b.pack(fill="x", pady=(10, 0))
        self.shape = self._shape(s)

    def _styles(self, s, key, title):
        """The looks to pick from (app.CHOICES), each a click; `s`: the settings `key` is in."""
        from ..app import CHOICES
        var = self.v_style = tk.StringVar(value=s.get(key) or next(iter(CHOICES[key])))

        def pick():
            (self.app.settings if s is self.app.settings else self.overlay.settings())[key] = var.get()
            self.app.save_settings()
            self.app.settings_changed()
        T.label(self.body, title, fg=T.MUTED).pack(anchor="w", pady=(8, 0))
        for value, text in CHOICES[key].items():
            ttk.Radiobutton(self.body, text=text, value=value, variable=var, style="Card.TRadiobutton",
                            command=pick).pack(anchor="w", pady=1)

    def _gear_sets(self):
        """Create quick set, and the picked set's name, icon, Overwrite and Delete."""
        bar, page = self.overlay.gear_sets, getattr(self.app, "gear", None)
        client = self.overlay.client
        if page is None or not client.name:
            return
        sets = page.sets_of(client.name)
        create = ttk.Button(self.body, text="Save as New Set", style="Accent.TButton", command=self._create_set)
        create.pack(fill="x", pady=(10, 0))
        why_not_save = lambda: page.why_not_save(client) if hasattr(page, "why_not_save") else None
        T.guard(create, why_not_save)
        T.label(self.body, "Saves your current gear as a new set.", fg=T.FAINT, font=T.FONT_SMALL).pack(
            anchor="w", pady=(2, 0))
        if not sets:
            return
        bar.picked = min(bar.picked, len(sets) - 1)
        chosen = sets[bar.picked]
        T.label(self.body, "SELECTED SET", fg=T.FAINT, font=T.FONT_LABEL).pack(anchor="w", pady=(12, 2))
        var = tk.StringVar(value=chosen["name"])
        field = ttk.Entry(self.body, textvariable=var, width=24)
        field.pack(fill="x")
        # (clicked: it keeps the keyboard, the cursor on the panel or not, as the search boxes do)
        field.bind("<Button-1>", lambda e: setattr(self.overlay, "typing", self.top), add="+")

        def keep(_=None):
            try:
                name = var.get().strip()[:40]
            except tk.TclError:              # (the panel is gone)
                return
            if chosen not in sets:           # (deleted meanwhile)
                return
            if name and name != chosen["name"]:
                chosen["name"] = E.unique_name(name, sets, skip=chosen)
                self.app.save_settings()
                page.show_sets()
                bar.redraw()
        self.keep_name = keep                # (a name being typed is kept before the panel is rebuilt)
        field.bind("<Return>", keep)
        field.bind("<KP_Enter>", keep)
        field.bind("<FocusOut>", keep)
        icons = tk.Frame(self.body, bg=T.CARD)
        icons.pack(fill="x", pady=(8, 0))
        for i, (key, (symbol, family, _)) in enumerate(E.ICONS.items()):
            on = chosen.get("icon") == key
            b = T.label(icons, symbol, font=(family, 13 if len(symbol) == 1 or not symbol.isascii() else 9, "bold"),
                        fg=T.ACCENT_HI if on else T.TEXT, bg=T.CARD_HI if on else T.CARD, width=3, cursor="hand2",
                        padx=2, pady=2)
            b.grid(row=i // 4, column=i % 4, padx=2, pady=2, sticky="ew")
            b.bind("<Button-1>", lambda e, k=key: self._set_icon(chosen, k))
        row = tk.Frame(self.body, bg=T.CARD)
        row.pack(fill="x", pady=(10, 0))
        overwrite = ttk.Button(row, text=f"Overwrite {chosen['name'][:16]}", style="Ghost.TButton",
                               command=lambda: self._overwrite(bar.picked))
        overwrite.pack(side="left", fill="x", expand=True)
        T.guard(overwrite, why_not_save)
        self.delete_button = ttk.Button(row, text="Delete Set", style="Ghost.TButton",
                                        command=lambda: self._delete(bar.picked))
        self.delete_button.pack(side="left", padx=(6, 0))
        self.delete_armed = False
        said = getattr(self, "said", None)            # the last action's result, here too
        if said:
            T.label(self.body, said[0], fg=T.RED if said[1] else T.GREEN, font=T.FONT_SMALL, wraplength=220,
                    justify="left").pack(anchor="w", pady=(6, 0))

    def _create_set(self):
        self._keep_typed_name()
        bar, page = self.overlay.gear_sets, self.app.gear
        before = len(page.sets_of(self.overlay.client.name))
        said = page.save_worn(self.overlay.client)
        sets = page.sets_of(self.overlay.client.name)
        if len(sets) > before:
            bar.picked = len(sets) - 1
            if len(sets) > E.MOST_ON_BAR:
                said += f" (the bar shows the first {E.MOST_ON_BAR})"
        bar.say(said, len(sets) <= before)
        self.said = (said, len(sets) <= before)
        self.build()

    def _keep_typed_name(self):
        keep = getattr(self, "keep_name", None)
        if keep is not None:
            keep()

    def _set_icon(self, chosen, key):
        self._keep_typed_name()
        chosen["icon"] = key
        self.app.save_settings()
        self.overlay.gear_sets.redraw()
        self.build()

    def _overwrite(self, index):
        self._keep_typed_name()
        bar = self.overlay.gear_sets
        said = self.app.gear.save_worn(self.overlay.client, index=index)
        bar.say(said, "was updated with" not in said)
        self.said = (said, "was updated with" not in said)
        self.build()

    def _delete(self, index):
        """Two clicks: the first asks."""
        if not self.delete_armed:
            self.delete_armed = True
            self.delete_button.configure(text="Confirm Delete")
            return
        bar = self.overlay.gear_sets
        said = self.app.gear.delete_set(self.overlay.client.name, index)
        bar.say(said)
        self.said = (said, False)
        bar.picked = max(0, index - 1)
        self.build()

    def _watched(self, s, groups=(("you", "MY BUFFS"), ("partner", "PARTNER'S BUFFS"))):
        """The watched buffs, in their order, which the overlays follow: drag a row by its ≡ to
        move it. For you and your partner each can be ticked off; Remind for all."""
        table = self.app.status_table()
        for who, title in groups:
            watch = s[f"buff_watch_{who}"]
            if who == "partner" and not s["buffs_partner"]:
                continue
            grid = tk.Frame(self.body, bg=T.CARD)
            grid.pack(fill="x", pady=(10, 0))
            grid.columnconfigure(1, weight=1)
            T.label(grid, title, fg=T.FAINT, font=T.FONT_LABEL).grid(row=0, column=0, columnspan=2, sticky="w",
                                                                     pady=(0, 2))
            if not watch:
                T.label(grid, "No buffs selected", fg=T.MUTED).grid(row=1, column=0, columnspan=2, sticky="w")
                continue
            T.label(grid, "REMIND", fg=T.FAINT, font=T.FONT_LABEL).grid(row=0, column=2, padx=(12, 0))
            rows = []
            for row, sid in enumerate(watch, start=1):
                status = table.get(sid)
                name = " " + (status.name if status else f"Status {sid}")
                handle = T.label(grid, "≡", fg=T.FAINT, font=("Segoe UI", 11), cursor="fleur")
                handle.grid(row=row, column=0, sticky="w", padx=(0, 4))
                if f"buff_hidden_{who}" in s:
                    var = tk.BooleanVar(value=sid not in s[f"buff_hidden_{who}"])
                    item = ttk.Checkbutton(grid, text=name, image=self.app.icon_for(sid), compound="left",
                                           style="Card.TCheckbutton", variable=var,
                                           command=lambda w=who, i=sid, v=var: self._show(w, i, v))
                else:
                    item = T.label(grid, name, image=self.app.icon_for(sid), compound="left")
                item.grid(row=row, column=1, sticky="w", pady=1)
                remind = tk.BooleanVar(value=sid in s["buff_show_off"])
                ttk.Checkbutton(grid, style="Card.TCheckbutton", variable=remind,
                                command=lambda i=sid, v=remind: self._remind(i, v)).grid(
                    row=row, column=2, padx=(12, 0))
                rows.append(item)
            for i, row in enumerate(rows):
                handle = grid.grid_slaves(row=i + 1, column=0)[0]
                handle.bind("<ButtonPress-1>", lambda e, w=who, n=i, g=grid, r=rows: self._drag_start(w, n, g, r))
                handle.bind("<B1-Motion>", lambda e: self._drag_move(e.y_root))
                handle.bind("<ButtonRelease-1>", lambda e: self._drag_end(e.y_root))
        T.label(self.body, "Drag a buff using its ≡ handle to change its display order on the overlays. Remind "
                           "keeps the buff visible in a dimmed state while inactive, even when an overlay is set "
                           "to “Only reminders.”",
                fg=T.FAINT, font=T.FONT_SMALL, wraplength=220, justify="left").pack(anchor="w", pady=(6, 0))

    # ------------------------------------------------------------ dragging a watched buff

    def _drag_start(self, who, index, grid, rows):
        self.dragging = (who, index, grid, rows)
        self.drop_line = tk.Frame(grid, bg=T.ACCENT_HI, height=2)

    def _drop_index(self, y_root):
        """Where a buff dropped at screen height `y_root` goes: before the first row whose middle
        is below it (or last)."""
        who, index, grid, rows = self.dragging
        for i, row in enumerate(rows):
            if y_root < row.winfo_rooty() + row.winfo_height() / 2:
                return i
        return len(rows)

    def _drag_move(self, y_root):
        if not getattr(self, "dragging", None):
            return
        who, index, grid, rows = self.dragging
        at = self._drop_index(y_root)
        y = rows[at].winfo_y() - 1 if at < len(rows) else rows[-1].winfo_y() + rows[-1].winfo_height()
        self.drop_line.place(x=0, y=y, relwidth=1)

    def _drag_end(self, y_root):
        if not getattr(self, "dragging", None):
            return
        who, index, grid, rows = self.dragging
        at = self._drop_index(y_root)
        self.dragging = None
        self.drop_line.destroy()
        watch = self.overlay.settings()[f"buff_watch_{who}"]
        if move(watch, index, at):
            self.app.save_settings()
            self.app.settings_changed()
            self.build()

    def _gear_list(self, s):
        """Every item with a durability, worst first; red at or below its warning."""
        items = self.overlay.durability.items
        low = {id(g) for g in GR.low(items, s)}
        grid = tk.Frame(self.body, bg=T.CARD)
        grid.pack(fill="x", pady=(8, 0))
        grid.columnconfigure(0, weight=1)
        if not items:
            T.label(grid, "Reading...", fg=T.MUTED).grid(row=0, column=0, sticky="w")
        for row, g in enumerate(sorted(items, key=lambda g: g.fraction)):
            color = WARN if id(g) in low else T.TEXT
            T.label(grid, g.name, fg=color).grid(row=row, column=0, sticky="w", pady=1)
            T.label(grid, f"{g.shown} / {g.most}", fg=color).grid(row=row, column=1, sticky="e", padx=(16, 0))
        ammo = getattr(self.overlay.durability, "ammo", [])
        if ammo:                       # what expires (cursed bullets...), apart, below a line
            row = len(items)
            tk.Frame(grid, bg=T.BORDER, height=1).grid(row=row, column=0, columnspan=2, sticky="ew", pady=(6, 5))
            for i, a in enumerate(ammo, row + 1):
                T.label(grid, a.name, fg=T.TEXT).grid(row=i, column=0, sticky="w", pady=1)
                T.label(grid, a.left_text(), fg=T.MUTED).grid(row=i, column=1, sticky="e", padx=(16, 0))
        kits = ttk.Button(self.body, text="Restore durability with Repair Kits", style="Ghost.TButton",
                          command=self._use_kits)
        kits.pack(fill="x", pady=(10, 0))
        overlay = self.overlay
        T.guard(kits, lambda: READY.kits(self.app, overlay.client, overlay.settings(),
                                         getattr(overlay.durability, "items", None)))
        T.label(self.body, "Opens your inventory and uses Repair Kits on items that have lost durability. "
                           "Configure which kits to use and the quantity under Tools → Repair. Keep the mouse "
                           "still while the process runs. Configure durability warning thresholds in the same "
                           "section.", fg=T.FAINT, font=T.FONT_SMALL, wraplength=220,
                justify="left").pack(anchor="w", pady=(8, 0))

    def _use_kits(self):
        """Restore durability with Repair kits: the list closes (it mustn't cover the inventory),
        and the kits run starts; the durability line says how it goes."""
        overlay = self.overlay
        self.close()
        overlay.give_back_focus()
        overlay.app.start_kits(overlay.client, from_list=True)

    def _shape(self, s):
        """What the panel lists; it is rebuilt when this changes (e.g. after the picker)."""
        if self.kind == "gear_sets":
            page = getattr(self.app, "gear", None)
            sets = page.sets_of(self.overlay.client.name) if page is not None and self.overlay.client.name else []
            return tuple((x["name"], x.get("icon"), len(x["pieces"])) for x in sets) + (self.overlay.gear_sets.picked,)
        if self.kind == "gear_list":
            d = self.overlay.durability
            return tuple((g.slot, g.name, g.shown, g.most) for g in d.items) + \
                tuple((a.slot, a.name, a.left_text()) for a in getattr(d, "ammo", []))
        if self.kind == "party":
            return tuple(s["buff_watch_party"])
        if self.kind != "list":
            return None
        return (s["buffs_partner"], tuple(s["buff_watch_you"]), tuple(s["buff_watch_partner"]))

    def refresh(self):
        s = self.overlay.settings()
        if self._shape(s) != self.shape:
            self.build()
        self.v_unlock.set(self.overlay.unlocked)

    def place_by(self, gear):
        """Next to `gear`: below it, or above it in the lower half of the game window."""
        self.top.update_idletasks()
        w, h = self.top.winfo_reqwidth(), self.top.winfo_reqheight()
        gx, gy = gear.winfo_rootx(), gear.winfo_rooty()
        ox, oy, cw, ch = client_origin_and_size(self.overlay.client.hwnd)
        x = max(ox, min(gx if self.kind == "gear_list" else gx + GEAR - w, ox + cw - w))   # the + is on the left
        y = gy - h - 4 if gy > oy + ch / 2 else gy + GEAR + 4
        if not self.shown:
            self.top.geometry(f"+{x}+{y}")
            self.top.deiconify()
            overlay_style(self.top)  # clickable, but never takes focus from the game
            self.shown = True
        move_window(self.top, x, y)

    def _unlock(self):
        self.overlay.set_unlocked(bool(self.v_unlock.get()))

    def _switch(self, key, var):
        (self.app.settings if key in GLOBAL_SWITCHES else self.overlay.settings())[key] = bool(var.get())
        self.app.save_settings()
        self.app.settings_changed()

    def _size(self, key, var):
        try:
            value = int(float(var.get()))
        except ValueError:
            return
        if value > 0:
            self.overlay.settings()[key] = value
            self.app.save_settings()
            self.app.settings_changed()

    def _show(self, who, sid, var):
        hidden = self.overlay.settings()[f"buff_hidden_{who}"]
        if var.get() and sid in hidden:
            hidden.remove(sid)
        elif not var.get() and sid not in hidden:
            hidden.append(sid)
        self.app.save_settings()
        self.app.settings_changed()

    def _remind(self, sid, var):
        chosen = self.overlay.settings()["buff_show_off"]
        if var.get() and sid not in chosen:
            chosen.append(sid)
        elif not var.get() and sid in chosen:
            chosen.remove(sid)
        self.app.save_settings()
        self.app.settings_changed()

    def _picker(self):
        self.overlay._release(keep_focus=True)      # the picker takes the focus from here
        self.close()
        self.app.open_picker(self.overlay.client.name)

    def close(self):
        self._keep_typed_name()                  # (a name being typed: saved, as Enter would)
        self.top.destroy()
        self.overlay.panel_closed()

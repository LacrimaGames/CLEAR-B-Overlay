"""The buff overlay: one client's watched buffs, drawn over its game window.

A compact list under a header with the character's name: one line per watched buff, with its
name, its time left, and a bar behind the line that empties as the buff runs out (once its full
duration is known). A buff turns orange when it runs low, red and blinking near the end, and
shows as "missing" when it isn't active at all. A chime plays when a watched buff runs low or
ends (sounds.py).

The overlay shows while the game window is in front. It takes mouse clicks so none reach the
game through it (a click there would move the character), and never takes the game's focus.
The gear button in its header opens a quick panel to unlock dragging, show or hide the
partner's buffs, and tick watched buffs on and off.
"""
import logging
import time
import tkinter as tk
from tkinter import font as tkfont, ttk

from . import status as B
from . import sounds
from .. import theme as T
from ..winutil import (client_origin_and_size, force_foreground, in_front, move_window, overlay_style,
                       set_activatable, toplevel_hwnd, user32)

READ_EVERY = 0.5         # seconds between reads of the game's effects
BLINK_EVERY = 0.5
WIDTH, ROW_H, HEAD_H, SUB_H, PAD = 260, 20, 20, 16, 4
ICON_W = 17              # the game's status icons are 17x17
TIME_W = 58              # room kept on the right for "11h 34m", "missing", ...
GEAR = 18
FONT = ("Segoe UI", 9)
FONT_BOLD = ("Segoe UI", 9, "bold")
FONT_HEAD = ("Segoe UI", 8, "bold")
ALPHA = 0.9
DEFAULT_OFFSET = (-WIDTH - 16, 190)     # from the client area's top right corner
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


def shown_watch(settings, who):
    """The buffs a character watches for `who`, without the ones ticked off in the quick panel."""
    hidden = settings[f"buff_hidden_{who}"]
    return [sid for sid in settings[f"buff_watch_{who}"] if sid not in hidden]


class BuffOverlay:
    def __init__(self, app, client):
        self.app, self.client = app, client
        self.trackers = {"you": B.Tracker(app.durations), "partner": B.Tracker(app.durations)}
        self.tracked_name = client.name     # whose buffs the trackers have seen
        self.font = tkfont.Font(font=FONT)  # for measuring buff names
        self.fitted = {}                    # (name, width) -> the name, shortened to fit
        self.sections = []          # [(key, title, [Row])] from the last read
        self.rows = {}              # {"you" | "partner": [Row]} from the last read
        self.read_at = 0.0
        self.visible = False
        self.drag = None
        self.panel = None

        self.top = tk.Toplevel(app.root)
        self.top.title("IMAGINE Overlay: buffs")
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.attributes("-alpha", ALPHA)
        self.canvas = tk.Canvas(self.top, bd=0, highlightthickness=0, bg=COLORS["bg"], width=WIDTH, height=HEAD_H)
        self.canvas.pack()
        self.canvas.bind("<ButtonPress-1>", self._drag_start)
        self.canvas.bind("<B1-Motion>", self._drag_move)
        self.canvas.bind("<ButtonRelease-1>", self._drag_end)
        self.focus_taken = False    # the overlay is the active window (the cursor is on it)
        self.watch_focus(self.canvas)
        self.top.update_idletasks()
        self.top.withdraw()

        # The gear is a small window of its own on top of the list's header.
        self.gear = tk.Toplevel(app.root)
        self.gear.title("IMAGINE Overlay: buff settings")
        self.gear.overrideredirect(True)
        self.gear.attributes("-topmost", True)
        self.gear_canvas = tk.Canvas(self.gear, bd=0, highlightthickness=0, bg=COLORS["bg"],
                                     width=GEAR, height=GEAR, cursor="hand2")
        self.gear_canvas.pack()
        self.gear_canvas.bind("<Enter>", lambda e: self._draw_gear(True))
        self.gear_canvas.bind("<Leave>", lambda e: self._draw_gear(False))
        self.gear_canvas.bind("<Button-1>", lambda e: self.toggle_panel())
        self.watch_focus(self.gear_canvas)
        self._draw_gear(False)
        self.gear.update_idletasks()
        self.gear.withdraw()

    def settings(self):
        return self.app.char_settings(self.client.name)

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
        overrides = {int(k): v for k, v in self.app.settings["buff_durations"].items()}
        warn, critical = s["buff_warn_minutes"] * 60, s["buff_critical_seconds"]
        targets = []
        if s["buffs_you"]:
            fx = client.game.character_effects()
            targets.append(("you", fx.get("effects", {}), fx.get("effectsLeft", {})))
        if s["buffs_partner"] and shown_watch(s, "partner"):    # no empty PARTNER section
            partner = self._partner()
            if partner is not None:
                targets.append(("partner", partner.get("effects", {}), partner.get("effectsLeft", {})))
        sections, alerts, self.rows = [], [], {}
        for key, effects, left in targets:
            rows, new = self.trackers[key].update(effects, left, shown_watch(s, key), table, overrides,
                                                  warn, critical)
            sections.append((key, "Partner" if key == "partner" else client.label(), rows))
            self.rows[key] = rows       # for the app window's "Watched buffs" card
            alerts += new
        self.sections = sections
        self.app.durations.flush()
        if alerts and s["buff_sound"]:
            kind = "ended" if any(k == "ended" for k, _ in alerts) else "low"
            sounds.play(kind, s[f"sound_{kind}"])
        for kind, row in alerts:
            log.info("%s: %s %s", client.label(), row.name, "is running low" if kind == "low" else "ended")

    def _partner(self):
        """The summoned partner's data, or None when no partner is out."""
        try:
            if not self.client.game.partner:
                return None
            return self.client.game.partner_data()
        except Exception:
            return None

    # ------------------------------------------------------------ drawing

    def _height(self):
        h = HEAD_H + PAD
        for key, _, rows in self.sections:
            if key == "partner":
                h += SUB_H
            h += len(rows) * ROW_H
        return h + PAD

    def draw(self):
        c = self.canvas
        c.delete("all")
        h = self._height()
        c.configure(height=h)
        unlocked = self.app.buffs_unlocked
        c.create_rectangle(0, 0, WIDTH - 1, h - 1, outline="#5fb0e0" if unlocked else COLORS["border"],
                           dash=(4, 3) if unlocked else None)
        title = self.client.label().upper() + ("   ·   drag to move" if unlocked else "")
        c.create_text(PAD + 4, HEAD_H // 2 + 1, text=title, anchor="w", fill=COLORS["head"], font=FONT_HEAD)
        blink_off = int(time.monotonic() / BLINK_EVERY) % 2 == 1
        y = HEAD_H + PAD
        for key, title, rows in self.sections:
            if key == "partner":
                c.create_text(PAD + 4, y + SUB_H // 2, text="PARTNER", anchor="w", fill=COLORS["head"], font=FONT_HEAD)
                y += SUB_H
            for row in rows:
                self._draw_row(c, row, y, blink_off)
                y += ROW_H

    def _fit(self, text, width):
        """`text`, shortened with "…" to fit `width` pixels, so it never runs under the time."""
        key = (text, width)
        if key not in self.fitted:
            font = self.font
            fitted = text
            while fitted and font.measure(fitted + ("…" if fitted != text else "")) > width:
                fitted = fitted[:-1]
            self.fitted[key] = fitted if fitted == text else fitted.rstrip() + "…"
        return self.fitted[key]

    def _draw_row(self, c, row, y, blink_off):
        x0, x1 = PAD, WIDTH - PAD
        icon = self.app.icon_for(row.sid)
        text_x = x0 + ICON_W + 6
        name = self._fit(row.name, x1 - 6 - TIME_W - text_x)
        if row.state == "missing":
            c.create_rectangle(x0, y + 1, x1, y + ROW_H - 1, fill=COLORS["missing_bg"], outline="")
            c.create_image(x0 + 3, y + ROW_H // 2, image=icon, anchor="w")
            c.create_text(text_x, y + ROW_H // 2, text=name, anchor="w", fill=COLORS["name"], font=FONT)
            if not blink_off:
                c.create_text(x1 - 6, y + ROW_H // 2, text="missing", anchor="e",
                              fill=COLORS["missing"], font=FONT_BOLD)
            return
        color = COLORS[row.state]
        frac = row.fraction
        if frac is not None and not (row.state == "critical" and blink_off):
            c.create_rectangle(x0, y + 1, x0 + (x1 - x0) * frac, y + ROW_H - 1, fill=dim(color), outline="")
            c.create_rectangle(x0, y + ROW_H - 3, x0 + (x1 - x0) * frac, y + ROW_H - 1, fill=color, outline="")
        elif frac is None:          # full duration not learned yet: a thin grey line
            c.create_rectangle(x0, y + ROW_H - 2, x1, y + ROW_H - 1, fill=COLORS["unknown"], outline="")
        c.create_image(x0 + 3, y + ROW_H // 2, image=icon, anchor="w")
        c.create_text(text_x, y + ROW_H // 2, text=name, anchor="w", fill=COLORS["name"], font=FONT)
        if row.state == "untimed":
            right, right_color = "on", COLORS["head"]
        else:
            right, right_color = B.time_text(row.left), (color if row.state != "ok" else COLORS["name"])
        if not (row.state == "critical" and blink_off):
            c.create_text(x1 - 6, y + ROW_H // 2, text=right, anchor="e", fill=right_color,
                          font=FONT_BOLD if row.state in ("warn", "critical") else FONT)

    def _draw_gear(self, hover):
        c = self.gear_canvas
        c.delete("all")
        on = hover or self.panel is not None
        c.create_text(GEAR // 2, GEAR // 2, text="⚙", fill=T.ACCENT_HI if on else COLORS["head"],
                      font=("Segoe UI Symbol", 11))

    # ------------------------------------------------------------ placing

    def _offset(self):
        position = self.settings()["buff_position"]
        return tuple(position) if position else DEFAULT_OFFSET

    def _place(self):
        ox, oy, cw, ch = client_origin_and_size(self.client.hwnd)
        dx, dy = self._offset()
        x, y = ox + (cw + dx if dx < 0 else dx), oy + dy     # a negative x is from the right edge
        self.top.geometry(f"{WIDTH}x{self._height()}+{x}+{y}")
        self._place_extras(x, y)

    def _place_extras(self, x, y):
        self.gear.geometry(f"{GEAR}x{GEAR}+{x + WIDTH - GEAR - 3}+{y + (HEAD_H - GEAR) // 2 + 1}")
        self.gear.lift()
        if self.panel:
            self.panel.place(x, y + self._height() + 4)

    def _drag_start(self, e):
        if self.app.buffs_unlocked:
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
        ox, oy, cw, ch = client_origin_and_size(self.client.hwnd)
        dx, dy = self.top.winfo_x() - ox, self.top.winfo_y() - oy
        if dx + WIDTH / 2 > cw / 2:              # right half: keep it to the right edge
            dx = dx - cw
        self.settings()["buff_position"] = [dx, dy]
        self.app.save_settings()

    # ------------------------------------------------------------ the quick panel

    def toggle_panel(self):
        if self.panel:
            self.panel.close()
        else:
            self.panel = QuickPanel(self)
            self._place()
        self._draw_gear(False)

    def panel_closed(self):
        self.panel = None
        self._draw_gear(False)

    # ------------------------------------------------------------ keeping clicks from the game

    # The game reads the mouse directly while it is the active window, so it sees a click
    # wherever the cursor is, even on top of the overlay. While the cursor is on the overlay
    # (its list, gear or quick panel), the overlay is the active window instead; when the cursor
    # leaves, the game gets its focus back.

    def watch_focus(self, widget):
        widget.bind("<Enter>", lambda e: self.take_focus(), add="+")
        widget.bind("<Leave>", lambda e: self.top.after(150, self.give_back_focus), add="+")

    def _windows(self):
        return [self.top, self.gear] + ([self.panel.top] if self.panel and self.panel.shown else [])

    def _pointer_over_us(self):
        x, y = self.top.winfo_pointerxy()
        for w in self._windows():
            try:
                left, top = w.winfo_rootx(), w.winfo_rooty()
                if w.winfo_viewable() and left <= x < left + w.winfo_width() and top <= y < top + w.winfo_height():
                    return True
            except tk.TclError:
                pass
        return False

    def take_focus(self):
        if self.focus_taken or not in_front(self.client.hwnd):
            return
        set_activatable(self.top, True)
        if force_foreground(toplevel_hwnd(self.top)):
            self.focus_taken = True
        else:
            set_activatable(self.top, False)

    def give_back_focus(self):
        if not self.focus_taken or self._pointer_over_us():
            return
        self.focus_taken = False
        set_activatable(self.top, False)
        # Only if the focus is still ours: not if the user went on to the buff picker, say.
        if user32.GetForegroundWindow() in {toplevel_hwnd(w) for w in self._windows()}:
            force_foreground(self.client.hwnd)

    # ------------------------------------------------------------ every tick

    def tick(self):
        client = self.client
        unlocked = self.app.buffs_unlocked
        if not client.hwnd or not client.name:
            self._hide()
            return
        s = self.settings()
        if time.monotonic() - self.read_at >= READ_EVERY:
            self.read_at = time.monotonic()
            try:
                self.read()
            except Exception as e:      # memory moving under us, a loading screen, ...
                log.debug("%s: buff read failed: %s", client.label(), e)
        enabled = s["buffs_you"] or s["buffs_partner"]
        if self.focus_taken:
            self.give_back_focus()       # in case a Leave event was missed
        if not ((enabled and (in_front(client.hwnd) or self.focus_taken)) or unlocked):
            self._hide()
            return
        if not self.drag:
            self._place()
        self.draw()
        if not self.visible:
            self.top.deiconify()
            overlay_style(self.top)   # takes clicks (they mustn't reach the game: a click moves you)
            self.gear.deiconify()
            overlay_style(self.gear)
            self.visible = True
        if self.panel:
            self.panel.refresh()

    def _hide(self):
        if self.visible:
            self.top.withdraw()
            self.gear.withdraw()
            if self.panel:
                self.panel.close()
            self.visible = False

    def close(self):
        self.app.durations.flush(force=True)
        if self.panel:
            self.panel.close()
        self.gear.destroy()
        self.top.destroy()


class QuickPanel:
    """Quick settings under the overlay: unlock to drag, the partner's buffs, and the watched
    buffs to tick on and off (a ticked-off buff stays watched, just not shown)."""

    def __init__(self, overlay):
        self.overlay, self.app = overlay, overlay.app
        self.top = tk.Toplevel(self.app.root, bg=T.CARD, highlightthickness=1, highlightbackground=T.BORDER)
        self.top.title("IMAGINE Overlay: quick settings")
        self.top.withdraw()          # shown by the first place(), already in position
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.shown = False
        self.body = tk.Frame(self.top, bg=T.CARD, padx=12, pady=10)
        self.body.pack(fill="both", expand=True)
        self.v_unlock = tk.BooleanVar()
        self.v_partner = tk.BooleanVar()
        self.checks = {}             # (who, sid) -> BooleanVar
        self.shape = None
        self.build()
        self.top.update_idletasks()
        overlay.watch_focus(self.top)    # the panel keeps clicks from the game too

    def build(self):
        s = self.overlay.settings()
        for w in self.body.winfo_children():
            w.destroy()
        head = tk.Frame(self.body, bg=T.CARD)
        head.pack(fill="x")
        T.label(head, "Quick settings", font=T.FONT_HEAD).pack(side="left")
        close = T.label(head, "×", fg=T.MUTED, font=("Segoe UI", 12), cursor="hand2")
        close.pack(side="right")
        close.bind("<Button-1>", lambda e: self.close())
        self.v_unlock.set(self.app.buffs_unlocked)
        self.v_partner.set(s["buffs_partner"])
        ttk.Checkbutton(self.body, text="Unlock to drag", style="Card.TCheckbutton", variable=self.v_unlock,
                        command=self._unlock).pack(anchor="w", pady=(8, 2))
        ttk.Checkbutton(self.body, text="Show my partner's buffs", style="Card.TCheckbutton",
                        variable=self.v_partner, command=self._partner).pack(anchor="w", pady=2)
        table = self.app.status_table()
        self.checks = {}
        for who, title in (("you", "MY BUFFS"), ("partner", "PARTNER'S BUFFS")):
            watch = s[f"buff_watch_{who}"]
            if who == "partner" and not s["buffs_partner"]:
                continue
            T.label(self.body, title, fg=T.FAINT, font=T.FONT_LABEL).pack(anchor="w", pady=(10, 2))
            if not watch:
                T.label(self.body, "None chosen", fg=T.MUTED).pack(anchor="w")
            for sid in watch:
                var = tk.BooleanVar(value=sid not in s[f"buff_hidden_{who}"])
                status = table.get(sid)
                ttk.Checkbutton(self.body, text=" " + (status.name if status else f"Status {sid}"),
                                image=self.app.icon_for(sid), compound="left",
                                style="Card.TCheckbutton", variable=var,
                                command=lambda w=who, i=sid, v=var: self._show(w, i, v)).pack(anchor="w", pady=1)
                self.checks[(who, sid)] = var
        b = ttk.Button(self.body, text="Choose buffs...", style="Ghost.TButton", command=self._picker)
        b.pack(fill="x", pady=(10, 0))
        self.shape = self._shape(s)

    def _shape(self, s):
        """What the panel lists; it is rebuilt when this changes (e.g. after the picker)."""
        return (s["buffs_partner"], tuple(s["buff_watch_you"]), tuple(s["buff_watch_partner"]))

    def refresh(self):
        s = self.overlay.settings()
        if self._shape(s) != self.shape:
            self.build()
        self.v_unlock.set(self.app.buffs_unlocked)

    def place(self, x, y):
        x = x + WIDTH - self.top.winfo_reqwidth()
        if not self.shown:
            self.top.geometry(f"+{x}+{y}")
            self.top.deiconify()
            overlay_style(self.top)  # clickable, but never takes focus from the game
            self.shown = True
        move_window(self.top, x, y)

    def _unlock(self):
        self.app.set_unlocked(bool(self.v_unlock.get()))

    def _partner(self):
        self.overlay.settings()["buffs_partner"] = bool(self.v_partner.get())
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

    def _picker(self):
        self.app.open_picker(self.overlay.client.name)

    def close(self):
        self.top.destroy()
        self.overlay.panel_closed()

"""The buff overlay: one client's watched buffs, drawn over its game window.

A compact list, one line per watched buff: its name, its time left, and a bar behind the line
that empties as the buff runs out (once its full duration is known). A buff turns orange when
it runs low, red and blinking near the end, and shows as "missing" when it isn't active at
all. Optionally a sound plays when a watched buff runs low or ends.

The overlay shows while the game window is in front. It is click-through, so it never gets in
the way of the game; unlock it in the app to drag it somewhere else, per character.
"""
import logging
import time
import tkinter as tk
import winsound

import buffs as B
from winutil import client_origin_and_size, in_front, overlay_style

READ_EVERY = 0.5         # seconds between reads of the game's effects
BLINK_EVERY = 0.5
WIDTH, ROW_H, HEAD_H, PAD = 250, 20, 16, 4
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
SOUNDS = {"low": "SystemExclamation", "ended": "SystemHand"}

log = logging.getLogger("buffs.overlay")


def dim(color, factor=0.35):
    """`color` darkened, for the bar behind a line's text."""
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    bg = [int(COLORS["bg"][i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(c * factor + d * (1 - factor)) for c, d in zip((r, g, b), bg))


class BuffOverlay:
    def __init__(self, app, client):
        self.app, self.client = app, client
        self.trackers = {"you": B.Tracker(app.durations), "partner": B.Tracker(app.durations)}
        self.sections = []          # [(title, [Row])] from the last read
        self.rows = {}              # {"you" | "partner": [Row]} from the last read
        self.read_at = 0.0
        self.visible = False
        self.unlocked = None        # click-through state the window has now
        self.drag = None

        self.top = tk.Toplevel(app.root)
        self.top.title("IMAGINE Overlay: buffs")
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.attributes("-alpha", ALPHA)
        self.canvas = tk.Canvas(self.top, bd=0, highlightthickness=0, bg=COLORS["bg"], width=WIDTH, height=ROW_H)
        self.canvas.pack()
        self.canvas.bind("<ButtonPress-1>", self._drag_start)
        self.canvas.bind("<B1-Motion>", self._drag_move)
        self.canvas.bind("<ButtonRelease-1>", self._drag_end)
        self.top.update_idletasks()
        self.top.withdraw()

    # ------------------------------------------------------------ reading

    def read(self):
        """Read the client's and its partner's effects, and turn them into lines."""
        client = self.client
        s = self.app.char_settings(client.name)          # this character's own settings
        table = client.status_table()
        # durations are facts about the game, the same for every character
        overrides = {int(k): v for k, v in self.app.settings["buff_durations"].items()}
        warn, critical = s["buff_warn_minutes"] * 60, s["buff_critical_seconds"]
        sections, alerts = [], []
        targets = []
        if s["buffs_you"] and s["buff_watch_you"]:
            fx = client.game.character_effects()
            targets.append(("you", client.label(), fx.get("effects", {}), fx.get("effectsLeft", {}),
                            s["buff_watch_you"]))
        if s["buffs_partner"] and s["buff_watch_partner"]:
            partner = self._partner()
            if partner is not None:
                targets.append(("partner", "Partner", partner.get("effects", {}), partner.get("effectsLeft", {}),
                                s["buff_watch_partner"]))
        self.rows = {}
        for key, title, effects, left, watch in targets:
            rows, new = self.trackers[key].update(effects, left, watch, table, overrides, warn, critical)
            sections.append((title, rows))
            self.rows[key] = rows       # for the app window's "Watched buffs" card
            alerts += new
        self.sections = sections
        self.app.durations.flush()
        if alerts and s["buff_sound"]:
            kind = "ended" if any(k == "ended" for k, _ in alerts) else "low"
            winsound.PlaySound(SOUNDS[kind], winsound.SND_ALIAS | winsound.SND_ASYNC)
        for kind, row in alerts:
            log.info("%s: %s %s", self.client.label(), row.name, "is running low" if kind == "low" else "ended")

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
        rows = sum(len(r) for _, r in self.sections)
        heads = len(self.sections) if len(self.sections) > 1 else 0
        return max(rows * ROW_H + heads * HEAD_H, ROW_H) + 2 * PAD

    def draw(self):
        c = self.canvas
        c.delete("all")
        h = self._height()
        c.configure(height=h)
        unlocked = self.app.buffs_unlocked
        c.create_rectangle(0, 0, WIDTH - 1, h - 1, outline="#5fb0e0" if unlocked else COLORS["border"],
                           dash=(4, 3) if unlocked else None)
        blink_off = int(time.monotonic() / BLINK_EVERY) % 2 == 1
        y = PAD
        if not any(rows for _, rows in self.sections):
            c.create_text(WIDTH // 2, h // 2, text="Buff overlay: drag to move" if unlocked else "",
                          fill=COLORS["head"], font=FONT)
        for title, rows in self.sections:
            if len(self.sections) > 1:
                c.create_text(PAD + 2, y + HEAD_H // 2, text=title.upper(), anchor="w",
                              fill=COLORS["head"], font=FONT_HEAD)
                y += HEAD_H
            for row in rows:
                self._draw_row(c, row, y, blink_off)
                y += ROW_H

    def _draw_row(self, c, row, y, blink_off):
        x0, x1 = PAD, WIDTH - PAD
        if row.state == "missing":
            c.create_rectangle(x0, y + 1, x1, y + ROW_H - 1, fill=COLORS["missing_bg"], outline="")
            c.create_text(x0 + 6, y + ROW_H // 2, text=row.name, anchor="w", fill=COLORS["name"], font=FONT)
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
        c.create_text(x0 + 6, y + ROW_H // 2, text=row.name, anchor="w", fill=COLORS["name"], font=FONT)
        if row.state == "untimed":
            right, right_color = "on", COLORS["head"]
        else:
            right, right_color = B.time_text(row.left), (color if row.state != "ok" else COLORS["name"])
        if not (row.state == "critical" and blink_off):
            c.create_text(x1 - 6, y + ROW_H // 2, text=right, anchor="e", fill=right_color,
                          font=FONT_BOLD if row.state in ("warn", "critical") else FONT)

    # ------------------------------------------------------------ placing

    def _offset(self):
        position = self.app.char_settings(self.client.name)["buff_position"]
        return tuple(position) if position else DEFAULT_OFFSET

    def _place(self):
        ox, oy, cw, ch = client_origin_and_size(self.client.hwnd)
        dx, dy = self._offset()
        x = ox + (cw + dx if dx < 0 else dx)     # a negative x is measured from the right edge
        self.top.geometry(f"{WIDTH}x{self._height()}+{x}+{oy + dy}")

    def _drag_start(self, e):
        if self.app.buffs_unlocked:
            self.drag = (e.x_root - self.top.winfo_x(), e.y_root - self.top.winfo_y())

    def _drag_move(self, e):
        if self.drag:
            self.top.geometry(f"+{e.x_root - self.drag[0]}+{e.y_root - self.drag[1]}")

    def _drag_end(self, e):
        if not self.drag:
            return
        self.drag = None
        ox, oy, cw, ch = client_origin_and_size(self.client.hwnd)
        dx, dy = self.top.winfo_x() - ox, self.top.winfo_y() - oy
        if dx + WIDTH / 2 > cw / 2:              # right half: keep it to the right edge
            dx = dx - cw
        self.app.char_settings(self.client.name)["buff_position"] = [dx, dy]
        self.app.save_settings()

    # ------------------------------------------------------------ every tick

    def tick(self):
        client = self.client
        unlocked = self.app.buffs_unlocked
        if not client.hwnd or not client.name:
            self._hide()
            return
        if time.monotonic() - self.read_at >= READ_EVERY:
            self.read_at = time.monotonic()
            try:
                self.read()
            except Exception as e:      # memory moving under us, a loading screen, ...
                log.debug("%s: buff read failed: %s", client.label(), e)
        has_rows = any(rows for _, rows in self.sections)
        if not ((has_rows and in_front(client.hwnd)) or (unlocked and client.hwnd)):
            self._hide()
            return
        if self.unlocked != unlocked:
            overlay_style(self.top, click_through=not unlocked)
            self.unlocked = unlocked
        if not self.drag:
            self._place()
        self.draw()
        if not self.visible:
            self.top.deiconify()
            overlay_style(self.top, click_through=not unlocked)
            self.visible = True

    def _hide(self):
        if self.visible:
            self.top.withdraw()
            self.visible = False

    def close(self):
        self.app.durations.flush(force=True)
        self.top.destroy()

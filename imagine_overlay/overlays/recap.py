"""The death recap over the game (death_recap.py): when your character dies, what hit it in its
last seconds, one line each: how long before the death, who and which skill (and its element),
the damage, and your HP after it; heals in green. Under them, how far you were from what killed
you. It shows until you are revived, for a minute at most, or until its × is clicked."""
from .floating import COLORS, GEAR, HEAD_H, Floating

PAD = 8


class RecapFrame(Floating):
    title = "CLEAR-B Overlay: death recap"
    position_key = "recap_position"
    anchor = (0.5, 0.0)          # top centre, under the target frame
    default = (0, 200)
    kind = "recap"
    header = True

    def enabled(self):
        return bool(self.settings().get("recap_enabled", True))

    def recap(self):
        recorder = getattr(self.overlay.client, "death_recorder", None)
        return getattr(recorder, "recap", None)

    def has_content(self):
        return self.recap() is not None

    def _fonts(self):
        size = self.settings().get("recap_text", 9)
        return self.font(size), self.font(size, True), self.font(max(7, size - 1))

    def head_name(self):
        r = self.recap()
        return r.title().upper() if r is not None else "DEATH RECAP"

    def _row_h(self):
        normal, _, _ = self._fonts()
        return normal.metrics("linespace") + 3

    def _footer(self, r):
        if r is None:
            return ""
        who, _ = r.killer
        if r.distance is not None and who:
            return f"You were {r.distance:.0f} from {who}"
        return ""

    def size(self):
        w = self.settings().get("recap_width", 420)
        r = self.recap()
        if r is None:
            return w, 40
        rows = 1 + len(r.lines) + (1 if self._footer(r) else 0)
        return w, PAD + rows * self._row_h() + PAD

    def paint(self, c, w, h):
        r = self.recap()
        c.create_rectangle(0, 0, w - 1, h - 1, fill=COLORS["bg"], outline=COLORS["blink"])
        if r is None:
            return
        normal, bold, small = self._fonts()
        rh = self._row_h()
        dmg_x, hp_x, what_x = w - PAD - 70, w - PAD, PAD + 50
        y = PAD + rh / 2
        for text, x, anchor in (("time", PAD, "w"), ("what hit you", what_x, "w"), ("damage", dmg_x, "e"),
                                ("HP left", hp_x, "e")):
            c.create_text(x, y, text=text, anchor=anchor, fill=COLORS["head"], font=small)
        for line in r.lines:
            y += rh
            ago = r.at - line.at
            c.create_text(PAD, y, text=f"−{ago:.1f}s", anchor="w", fill=COLORS["faint"], font=small)
            if line.kind == "heal":
                what, amount, color = "Healed", f"+{line.amount:,}", COLORS["ready"]
            else:
                what = f"{line.who} · {line.what}" if line.who and line.what else line.who or line.what or \
                    "Damage (source not seen)"
                amount, color = f"{line.amount:,}", COLORS["blink"]
            room = dmg_x - what_x - normal.measure("0,000,000") - 8
            label = self.fit(what, normal, room)
            c.create_text(what_x, y, text=label, anchor="w", fill=COLORS["text"], font=normal)
            if line.element and line.kind == "hit":
                ex = what_x + normal.measure(label) + 6
                if ex + small.measure(line.element) < dmg_x - normal.measure(amount) - 6:
                    c.create_text(ex, y, text=line.element, anchor="w", fill=COLORS["head"], font=small)
            c.create_text(dmg_x, y, text=amount, anchor="e", fill=color, font=bold)
            c.create_text(hp_x, y, text=f"{max(0, line.hp):,}", anchor="e", fill=COLORS["text"], font=normal)
        footer = self._footer(r)
        if footer:
            y += rh
            c.create_text(PAD, y, text=footer, anchor="w", fill=COLORS["head"], font=small)

    def paint_buttons(self, c, w):
        """The ⚙, and an × left of it that closes the recap."""
        Floating.paint_buttons(self, c, w)
        if self.recap() is None:
            return
        x, y = w - 2 * GEAR - 8, (HEAD_H - GEAR) // 2 + 1
        self.zones["close"] = (x, y, x + GEAR, y + GEAR)
        c.create_rectangle(x, y, x + GEAR - 1, y + GEAR - 1, fill=COLORS["bg"], outline="")
        c.create_text(x + GEAR // 2, y + GEAR // 2, text="×", font=("Segoe UI", 11, "bold"),
                      fill=COLORS["glow"] if getattr(self, "hover", None) == "close" else COLORS["head"])

    def pressed(self, name):
        if name == "close":
            recorder = getattr(self.overlay.client, "death_recorder", None)
            if recorder is not None:
                recorder.recap = None
            self.hide()
            return
        super().pressed(name)

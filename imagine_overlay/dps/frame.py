"""The DPS meter overlay: the current (or last) fight's DPS, its parts, a DPS curve, the targets
hit, and the best DPS on the main target. Off until switched on (Overlays tab or its gear).

Fights end on their timers (meter.py), on a zone change, when the targeted enemy dies, or from
the quick settings ("End fight"). The quick settings also list the last fights; one can be shown
until the next fight starts.
"""
import logging
import time

from ..buffs import world
from ..buffs.floating import COLORS, Floating
from .log import DamageLog
from .meter import DEMON, HITS, Meter, Parser, short

log = logging.getLogger("dps.frame")
PAD = 8
PART_COLORS = {HITS: "#5fb0e0", "Technical Attack": "#e2473c", "Pursuit": "#e39b2d", DEMON: "#3fbf6a"}
PART_ORDER = [HITS, "Technical Attack", "Pursuit"]     # left to right in the bar


def your_parts(f):
    """The parts of your own damage (not the demon's), in the bar's order."""
    mine = [p for p in f.parts if p != DEMON]
    return sorted(mine, key=lambda p: (PART_ORDER.index(p) if p in PART_ORDER else len(PART_ORDER), p))


class DpsFrame(Floating):
    title = "IMAGINE Overlay: DPS meter"
    position_key = "dps_position"
    anchor = (1.0, 0.5)        # right middle
    default = (-16, 120)
    kind = "dps"

    def __init__(self, overlay):
        super().__init__(overlay)
        self.meter = Meter(self.settings)
        self.log = None
        self.parser = None
        self.viewing = None        # an older fight picked in the quick settings
        self.zone = None
        self.killed = None         # the target whose death ended a fight already
        self.ended_at = None       # when the last fight ended (for hiding after fights)

    def enabled(self):
        return self.settings()["dps_enabled"]

    # ------------------------------------------------------------ reading

    def read(self):
        if not self.enabled():
            return
        client = self.overlay.client
        if self.log is None or self.parser is None or self.parser.me != client.name:
            self.log, self.parser = DamageLog(client), Parser(client.name)
            self.meter.reset()
        now = time.monotonic()
        hits = [h for line in self.log.new_lines() for h in self.parser.hits(line)]
        if hits:
            if self.meter.current is None:
                self.viewing = None          # a new fight shows itself
            self.meter.add(hits, now)
        if self.meter.tick(now):
            self._ended(now)
        s = self.settings()
        if s["dps_end_on_zone"]:
            try:
                zone = client.reads.zone()
            except Exception:
                zone = self.zone
            if self.zone is not None and zone != self.zone and self.meter.current:
                self.meter.end()
                self._ended(now)
            self.zone = zone
        if s["dps_end_on_kill"] and self.meter.current:
            unit = world.target(client)
            if unit and unit.hp == 0 and unit.max_hp and unit.eid != self.killed:
                self.killed = unit.eid
                self.meter.end()
                self._ended(now)

    def _ended(self, now):
        self.ended_at = now
        self.app.save_settings()             # a new best DPS may have been noted

    def end_fight(self):
        if self.meter.end():
            self._ended(time.monotonic())

    def reset(self):
        self.meter.reset()
        self.viewing = None

    # ------------------------------------------------------------ what to show

    def fight(self):
        return self.viewing or self.meter.current or (self.meter.history[0] if self.meter.history else None)

    def has_content(self):
        s = self.settings()
        if self.meter.current or self.viewing:
            return True
        if s["dps_hide_after_fight"] and self.ended_at is not None:
            return time.monotonic() - self.ended_at < s["dps_hide_after"]
        return True                          # the last fight, or "waiting for damage"

    def _dims(self):
        s = self.settings()
        t = s["dps_text"]
        return s["dps_width"], self.font(t + 5, True), self.font(t), self.font(t, True), self.font(max(6, t - 1))

    def _lines(self, f):
        """What will be drawn, top to bottom: (kind, data)."""
        out = [("head", None), ("sub", None)]
        if f is None:
            out.append(("wait", None))
            return out
        parts = your_parts(f)
        if parts:
            out.append(("stack", parts))
            out += [("legend", part) for part in parts]
        if DEMON in f.parts:
            out.append(("legend", DEMON))
        out.append(("curve", None))
        for target, amount in sorted(f.targets.items(), key=lambda kv: -kv[1])[:3]:
            out.append(("target", (target, amount)))
        out.append(("foot", None))
        return out

    def size(self):
        width, big, normal, bold, small = self._dims()
        lines = self._lines(self.fight())
        line = normal.metrics("linespace")
        heights = {"head": big.metrics("linespace") + 2, "sub": small.metrics("linespace") + 4,
                   "wait": line * 2 + 4, "stack": line + 8, "legend": small.metrics("linespace") + 2,
                   "curve": line * 2 + 10,
                   "target": small.metrics("linespace") + 2, "foot": small.metrics("linespace") + 6}
        return width, PAD * 2 + sum(heights[k] for k, _ in lines)

    def paint(self, c, w, h):
        width, big, normal, bold, small = self._dims()
        c.create_rectangle(0, 0, w - 1, h - 1, fill=COLORS["bg"], outline=COLORS["border"])
        f = self.fight()
        now = time.monotonic()
        live = f is not None and f is self.meter.current
        y = PAD
        line = normal.metrics("linespace")
        for kind, data in self._lines(f):
            if kind == "head":
                lh = big.metrics("linespace")
                dps = short(f.dps(now if live else None)) if f else "–"
                c.create_text(PAD, y + lh / 2, text=f"{dps} DPS", anchor="w", fill=COLORS["text"], font=big)
                if f:
                    secs = int(f.duration(now if live else None))
                    state = "" if live else ("  shown" if f is self.viewing else "  last fight")
                    c.create_text(w - PAD, y + lh / 2, text=f"{secs // 60}:{secs % 60:02d}{state}", anchor="e",
                                  fill=COLORS["ok"] if live else COLORS["head"], font=bold)
                y += lh + 2
            elif kind == "sub":
                lh = small.metrics("linespace")
                if f:
                    big_hit, part = f.biggest
                    text = f"Total {short(f.total)}  ·  {f.hits} hits  ·  Max {short(big_hit)} ({part})"
                    c.create_text(PAD, y + lh / 2, text=self.fit(text, small, w - 2 * PAD), anchor="w",
                                  fill=COLORS["head"], font=small)
                y += lh + 4
            elif kind == "wait":
                c.create_text(PAD, y, text="Waiting for damage.\nTurn on Show Damage Log in the chat.",
                              anchor="nw", fill=COLORS["faint"], font=small, justify="left")
                y += line * 2 + 4
            elif kind == "stack":
                # one bar for your damage, split by part in its colour
                mine = sum(f.parts[p] for p in data) or 1
                x, full = PAD, w - 2 * PAD
                c.create_rectangle(PAD, y + 2, w - PAD, y + line + 4, fill=COLORS["bar_bg"], outline="")
                for i, part in enumerate(data):
                    seg = full * f.parts[part] / mine
                    x1 = w - PAD if i == len(data) - 1 else x + seg
                    c.create_rectangle(x, y + 2, x1, y + line + 4, fill=PART_COLORS.get(part, COLORS["ok"]),
                                       outline="")
                    x = x1
                self.text(c, PAD + 4, y + line / 2 + 3, f"You  {short(mine)}", COLORS["text"], bold, anchor="w")
                y += line + 8
            elif kind == "legend":
                part = data
                amount = f.parts[part]
                lh = small.metrics("linespace")
                share = amount / f.total if f.total else 0
                c.create_rectangle(PAD, y + lh / 2 - 4, PAD + 8, y + lh / 2 + 4,
                                   fill=PART_COLORS.get(part, COLORS["ok"]), outline="")
                c.create_text(PAD + 14, y + lh / 2, text=part, anchor="w", fill=COLORS["text"], font=small)
                c.create_text(w - PAD, y + lh / 2, text=f"{short(amount)}  {share * 100:.0f}%", anchor="e",
                              fill=COLORS["head"], font=small)
                y += lh + 2
            elif kind == "curve":
                self._curve(c, f, PAD, y + 4, w - 2 * PAD, line * 2, small)
                y += line * 2 + 10
            elif kind == "target":
                target, amount = data
                lh = small.metrics("linespace")
                c.create_text(PAD, y + lh / 2, text=self.fit(target, small, w * 0.6), anchor="w",
                              fill=COLORS["text"], font=small)
                c.create_text(w - PAD, y + lh / 2, text=short(amount), anchor="e", fill=COLORS["head"], font=small)
                y += lh + 2
            elif kind == "foot":
                lh = small.metrics("linespace")
                best = self.settings()["dps_best"].get(f.top_target())
                text = (f"Best on {f.top_target()}: {short(best)}  ·  " if best else "") + \
                    f"Session {short(self.meter.session_dps(now))} DPS"
                c.create_text(PAD, y + 4 + lh / 2, text=self.fit(text, small, w - 2 * PAD), anchor="w",
                              fill=COLORS["faint"], font=small)
                y += lh + 6

    def _curve(self, c, f, x, y, w, h, font):
        points = f.curve()
        c.create_rectangle(x, y, x + w, y + h, fill=COLORS["bar_bg"], outline="")
        if len(points) < 2:
            return
        top = max(points) or 1
        step = w / (len(points) - 1)
        coords = []
        for i, v in enumerate(points):
            coords += [x + i * step, y + h - 2 - (h - 4) * v / top]
        c.create_line(*coords, fill=COLORS["ok"], width=2, smooth=True)
        c.create_text(x + w - 3, y + 2, text=f"peak {short(top)}/s", anchor="ne", fill=COLORS["faint"], font=font)

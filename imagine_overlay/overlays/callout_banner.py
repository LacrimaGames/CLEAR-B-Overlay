"""The callouts' banner over the game (callouts.py): each callout showing as a big coloured box,
its title in big letters, who casts it and the note under it, and for a cast a bar that runs out
with the seconds until it lands, and how far you are from the caster ("IN RANGE" in red within
the callout's range, "safe" in green outside it). A "too close" callout is a slimmer box that
stays while you are close, with your distance. Top centre of the game at first; dragged like the
other overlays while they are unlocked. It takes no clicks."""
import time

from .. import callouts as CO
from .floating import COLORS, Floating

PAD = 10
GAP = 6
MOST_SHOWN = 3


class CalloutBanner(Floating):
    title = "CLEAR-B Overlay: callouts"
    position_key = "callout_position"
    anchor = (0.5, 0.0)          # top centre
    default = (0, 170)
    kind = "callouts"
    header = False

    def __init__(self, overlay):
        super().__init__(overlay)
        self.alerts = []          # [callouts.Alert], the newest first

    def enabled(self):
        """The callouts' switch; banners of other features ("always": a party member down, low
        supplies) show whatever it says."""
        return bool(self.app.settings.get("callouts_on", True)) or any(a.rule.get("always") for a in self.alerts)

    def add(self, alert):
        self.alerts = [alert] + [a for a in self.alerts if a.key != alert.key]

    def current(self, now=None):
        now = time.monotonic() if now is None else now
        self.alerts = [a for a in self.alerts if a.until > now]
        return self.alerts[:MOST_SHOWN]

    def has_content(self):
        return bool(self.current())

    def _pid(self):
        return getattr(self.overlay.client, "pid", None)

    def _fonts(self):
        size = self.settings().get("callout_text", 16)
        return self.font(size, True), self.font(max(8, size * 9 // 16)), self.font(max(8, size * 9 // 16), True)

    def _box_h(self, alert, big, small):
        if alert.kind == "near":
            return PAD // 2 + max(small.metrics("linespace"), 18) + 6 + PAD // 2
        h = PAD + big.metrics("linespace") + 2 + small.metrics("linespace") + PAD
        if alert.expected is not None:
            h += 8
        return h

    def size(self):
        big, small, bold = self._fonts()
        shown = self.current()
        if not shown:
            return 360, 50
        widths = []
        for a in shown:
            far = a.distance_text(self._pid())
            far_w = bold.measure(far[0]) + 16 if far else 0
            if a.kind == "near":
                widths.append(bold.measure(self._title(a)) + far_w + 2 * PAD + 20)
            else:
                widths.append(max(big.measure(self._title(a)) + 70, small.measure(a.line) + far_w) + 2 * PAD + 8)
        return min(max(360, max(widths)), 900), sum(self._box_h(a, big, small) for a in shown) + GAP * (len(shown) - 1)

    def _title(self, alert):
        return alert.title.upper()

    def paint(self, c, w, h):
        big, small, bold = self._fonts()
        now = time.monotonic()
        y = 0
        for a in self.current(now):
            fill, edge, text = CO.COLORS.get(a.rule.get("color"), CO.COLORS["red"])
            bh = self._box_h(a, big, small)
            c.create_rectangle(0, y, w - 1, y + bh - 1, fill=fill, outline=edge, width=2)
            c.create_rectangle(2, y + 2, 7, y + bh - 3, fill=edge, outline="")
            far = a.distance_text(self._pid())
            if a.kind == "near":
                mid = y + bh / 2
                self.text(c, PAD + 8, mid, self._title(a), text, bold, anchor="w")
                if far:
                    self.text(c, w - PAD, mid, far[0], far[1], bold, anchor="e")
                y += bh + GAP
                continue
            ty = y + PAD + big.metrics("linespace") / 2
            self.text(c, PAD + 8, ty, self.fit(self._title(a), big, w - 2 * PAD - 70), text, big, anchor="w")
            left = a.left(now)
            if left is not None:
                self.text(c, w - PAD, ty, "NOW" if left <= 0 else f"{left:.1f}s", edge, big, anchor="e")
            ly = ty + big.metrics("linespace") / 2 + 2 + small.metrics("linespace") / 2
            far_w = bold.measure(far[0]) + 16 if far else 0
            self.text(c, PAD + 8, ly, self.fit(a.line, small, w - 2 * PAD - 8 - far_w), text, small, anchor="w")
            if far:
                self.text(c, w - PAD, ly, far[0], far[1], bold, anchor="e")
            if a.expected is not None:
                by = y + bh - PAD - 4
                c.create_rectangle(PAD + 8, by, w - PAD, by + 5, fill=COLORS["bar_bg"], outline="")
                p = a.progress(now)
                if p is not None:
                    x1 = PAD + 8 + (w - 2 * PAD - 8) * (1 - p)
                    c.create_rectangle(PAD + 8, by, x1, by + 5, fill=edge, outline="")
            y += bh + GAP

    def paint_buttons(self, c, w):
        if self.overlay.unlocked:            # (its ⚙ only while the overlays are unlocked, to place it)
            super().paint_buttons(c, w)

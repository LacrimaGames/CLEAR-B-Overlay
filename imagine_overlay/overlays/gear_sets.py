"""The gear sets bar: one icon per gear set (equip.py) over the game; a click on one puts that set
on (the Gear sets tab's run, equip_page.GearPage.equip). Its ⚙ has the rest: Create quick set
(what you wear now), and for the picked set its name, its icon, Overwrite and Delete.

Like the other overlays it lets the mouse through to the game, except on its buttons (the sets
and the ⚙), and is dragged while the overlays are unlocked. The header names the set under the
pointer, how a run goes, and what it did.
"""
import time

from .. import equip as E
from .floating import COLORS, GEAR, HEAD_H, Floating

PAD, GAP = 5, 6
SAY_FOR = 6.0             # seconds a run's result stays in the header


class GearSetsBar(Floating):
    title = "CLEAR-B Overlay: gear sets"
    position_key = "gear_sets_position"
    anchor = (0.5, 1.0)          # bottom centre, above the teleport hotbar
    default = (0, -440)
    kind = "gear_sets"

    def __init__(self, overlay):
        super().__init__(overlay)
        self.said = None         # (text, until, failed)
        self.picked = 0          # the set its ⚙ panel works on

    def sets(self):
        page = getattr(self.app, "gear", None)
        name = self.overlay.client.name
        return page.sets_of(name)[:E.MOST_ON_BAR] if page is not None and name else []

    def enabled(self):
        return self.settings()["gear_sets_enabled"]

    def has_content(self):
        return bool(self.sets())

    def _icon(self):
        return self.settings()["gear_sets_icon"]

    def size(self):
        icon = self._icon()
        n = max(len(self.sets()), 3)
        name_h = self.font(7).metrics("linespace") + 2
        return max(n * (icon + GAP) - GAP + 2 * PAD, 170), icon + name_h + 2 * PAD

    def spot_of(self, i):
        return PAD + i * (self._icon() + GAP), PAD

    def paint(self, c, w, h):
        icon = self._icon()
        small = self.font(7)
        running = self.running_here()
        for i, s in enumerate(self.sets()):
            x, y = self.spot_of(i)
            c.create_rectangle(x, y, x + icon, y + icon, fill=COLORS["bar_bg"], outline="")
            symbol, family, _ = E.ICONS.get(s.get("icon"), E.ICONS[E.DEFAULT_ICON])
            size = max(8, int(icon * (0.32 if len(symbol) > 1 and symbol.isascii() else 0.5)))
            # (while one is put on: it in blue, the others dimmed: they take no clicks until it's done;
            # one that can't be put on now: dimmed, its reason on hover)
            color = COLORS["text"] if not running else COLORS["ok"] if running == s.get("name") else COLORS["off"]
            if not running and self.why(s):
                color = COLORS["off"]
            self.text(c, x + icon / 2, y + icon / 2, symbol, color, self.font(size, True, family))
            self.text(c, x + icon / 2, y + icon + 1 + small.metrics("linespace") / 2,
                      self.fit(s["name"], small, icon + GAP - 2), COLORS["head"], small)

    def paint_buttons(self, c, w):
        super().paint_buttons(c, w)              # the ⚙
        icon = self._icon()
        for i, s in enumerate(self.sets()):
            x, y = self.spot_of(i)
            y += HEAD_H
            name = f"set:{i}"
            self.zones[name] = (x, y, x + icon, y + icon)
            running = self.running_here()
            lit = (self.hover == name and (not running or running == s.get("name"))) or                 (self.overlay.panel_is(self.kind) and i == self.picked)
            c.create_rectangle(x - 1, y - 1, x + icon, y + icon, width=2 if lit else 1,
                               outline=COLORS["ok"] if lit else COLORS["border"])
        text, color = self.header_text()
        self.header_cut = None
        if text:
            self.header_line(c, w, text, color)

    def note(self):
        """The full reason for a dimmed set under the pointer, or a message too long for the
        header (Open the Item Depository once ...), while the pointer is on the bar."""
        if not self.pointer_on_me():
            return None
        if self.hover and self.hover.startswith("set:") and not self.running_here():
            sets = self.sets()
            i = int(self.hover.split(":")[1])
            if i < len(sets):
                why = self.why(sets[i])
                if why:
                    return sets[i]["name"], why + ".", "Not ready yet"
        cut = getattr(self, "header_cut", None)
        if cut:
            return "Gear sets", cut, ""
        return None

    def why(self, s):
        """Why set `s` can't be put on now (dimmed, the reason on hover), or None."""
        page = getattr(self.app, "gear", None)
        if page is None or not hasattr(page, "why_not_equip"):
            return None
        try:
            return page.why_not_equip(self.overlay.client, s, bar=True)
        except Exception:
            return None

    def running_here(self):
        """The name of the set being put on this client, or None."""
        page = getattr(self.app, "gear", None)
        if page is None or page.running is not self.overlay.client:
            return None
        return getattr(page, "running_set", None)

    def header_text(self):
        """Instead of its name: how a run goes or its result (for a few seconds), or the set under
        the pointer."""
        if self.said and (self.running_here() or time.monotonic() < self.said[1]):
            return self.said[0], COLORS["glow"] if self.said[2] else COLORS["ok"]
        if self.hover and self.hover.startswith("set:"):
            sets = self.sets()
            i = int(self.hover.split(":")[1])
            if i < len(sets):
                running = self.running_here()
                if running == sets[i]["name"]:
                    return "Click again to cancel", COLORS["text"]
                why = None if running else self.why(sets[i])
                if why:
                    return why, COLORS["faint"]
                return f"{sets[i]['name']}  ·  {len(sets[i]['pieces'])} pieces", COLORS["text"]
        return "", None

    def say(self, text, failed=False):
        self.said = (text, time.monotonic() + SAY_FOR, failed)
        self.redraw()

    def equip(self, i):
        """Put set `i` on; while a set is being put on: the same one cancels it, the others do
        nothing until it's done (it finishes, times out, or is cancelled)."""
        sets = self.sets()
        page = getattr(self.app, "gear", None)
        if page is None or not 0 <= i < len(sets):
            return
        running = self.running_here()
        if running is not None:
            if running == sets[i]["name"]:
                page.cancel()
                self.say(f"Cancelling {running}…")
            return
        why = self.why(sets[i])
        if why:                                  # (greyed out: what to do instead)
            self.say(why, True)
            return
        self.say(f"Equipping {sets[i]['name']}…")
        page.equip(self.overlay.client, sets[i], notify=self.say)

    def pressed(self, name):
        if name.startswith("set:"):
            i = int(name.split(":")[1])
            if self.overlay.panel_is(self.kind):         # with its ⚙ open: picks the set to change
                if i != self.picked:
                    self.overlay.panel.said = None       # (the last result was about another set)
                self.picked = i
                self.overlay.panel.build()
                self.redraw()
                return
            self.equip(i)
            return
        super().pressed(name)

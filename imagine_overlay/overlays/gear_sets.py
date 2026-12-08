"""The gear sets bar: one icon per gear set (equip.py) over the game; a click on one puts that set
on (the Gear sets tab's run, equip_page.GearPage.equip). Its ⚙ has the rest: Create quick set
(what you wear now), and for the picked set its name, its icon, Overwrite and Delete.

Like the other overlays it lets the mouse through to the game, except on its buttons (the sets
and the ⚙), and is dragged while the overlays are unlocked. The header names the set under the
pointer. How a run (or the setup) goes and what it did shows in a status strip under the icons
(equip.Status): only while there is something to say, wrapped, never cut short; the bar keeps its
place and grows downward for it.
"""
import time

from .. import equip as E
from ..storage import asset
SETUP = E.SETUP
from .floating import COLORS, HEAD_H, Floating

PAD, GAP = 5, 6
SAY_FOR = 6.0             # seconds a result stays in the status strip (a failed run's: once hovered)
STRIP_W = 276             # the bar's width at least (always: it keeps its width when the strip shows)
STRIP_PAD = 6
PICTURE_GAP = 8           # between a status's picture (the ITEM button) and its words
DETAIL_LINES = 3          # a failed run's reasons shown at most (all of them on hover)
FINDING = "Finding your depository"
KIND_COLORS = {E.RUNNING: "ok", E.NEEDS: "low", E.WAITING: "head", E.DONE: "ready", E.FAILED: "glow"}
KIND_MARKS = {E.NEEDS: "⚠ ", E.WAITING: "⟳ ", E.DONE: "✓ ", E.FAILED: "✗ "}


def wrap(text, font, width):
    """`text` in lines that fit `width` pixels (at spaces; a word too long for a line is cut)."""
    lines, line = [], ""
    for word in text.split(" "):
        tried = f"{line} {word}" if line else word
        if font.measure(tried) <= width or not line:
            line = tried
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines
SETUP_TEXT = ("To use the Gear Swapper, the overlay needs to make a snapshot of your depository. For that, go to "
              "your Item Depository and don't use the mouse while the app clicks through the boxes (it opens "
              "each one once, and closes it again).")


class GearSetsBar(Floating):
    title = "CLEAR-B Overlay: gear sets"
    position_key = "gear_sets_position"
    anchor = (0.5, 1.0)          # bottom centre, above the teleport hotbar
    default = (0, -440)
    kind = "gear_sets"
    CLICKS_IN_WINE = True        # (a bar of buttons: they take clicks in Wine mode too)

    def __init__(self, overlay):
        super().__init__(overlay)
        self.said = None         # (equip.Status, until when it shows)
        self.aside = None        # a passing word while a run goes (Paused: you're using the mouse, ...)
        self.picked = 0          # the set its ⚙ panel works on
        self.below = 0           # the status strip's height (the bar grows downward for it)
        self.pictures = {}       # asset name -> tk.PhotoImage (None: it can't be read)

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

    def setup_shown(self):
        """Whether the Setup button shows: nothing of the depository remembered yet for this
        character, or the setup running."""
        page = getattr(self.app, "gear", None)
        if page is None or not hasattr(page, "needs_setup"):
            return False
        if self.running_here() == SETUP:
            return True
        try:
            return page.needs_setup(self.overlay.client)
        except Exception:
            return False

    def _icons_size(self):
        icon = self._icon()
        n = max(len(self.sets()) + (1 if self.setup_shown() else 0), 3)
        name_h = self.font(7).metrics("linespace") + 2
        return max(n * (icon + GAP) - GAP + 2 * PAD, STRIP_W), icon + name_h + 2 * PAD

    def size(self):
        w, h = self._icons_size()
        st = self.status()
        self.below = 0
        if st is not None:
            self.below = self._strip(st, w)[1]
        return w, h + self.below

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
        if self.setup_shown():
            x, y = self.spot_of(len(self.sets()))
            c.create_rectangle(x, y, x + icon, y + icon, fill=COLORS["bar_bg"], outline="")
            color = COLORS["ok"] if running == SETUP else COLORS["off"] if running else COLORS["glow"]
            self.text(c, x + icon / 2, y + icon / 2, "⟳", color, self.font(max(8, int(icon * 0.45)), True))
            self.text(c, x + icon / 2, y + icon + 1 + small.metrics("linespace") / 2, "Setup", COLORS["head"],
                      small)
        st = self.status()
        if st is not None:
            self._paint_strip(c, w, self._icons_size()[1], st)

    # ------------------------------------------------------------ the status strip

    def status(self):
        """What the status strip shows now (equip.Status), or None (no strip): how a run or the
        setup goes, its result for a while (a failed run's until the pointer was on the bar), or
        that the depository is being found again."""
        running = self.running_here()
        if self.said:
            st, until = self.said
            now = time.monotonic()
            if st.kind == E.FAILED and until == float("inf") and not running and self.pointer_on_me():
                self.said = (st, now + SAY_FOR)        # (seen: it goes a while after)
            if running or now < self.said[1]:
                return st
            self.said, self.aside = None, None
        if running:
            return None
        if any((self.why(s) or "").startswith(FINDING) for s in self.sets()):
            return E.Status(E.WAITING, FINDING, "Sets with pieces in boxes unlock once it's found.\n" + E.ITEM_HINT,
                            right="a few seconds", picture=E.ITEM_PICTURE)
        return None

    def _hint(self, st):
        """The strip's last line: (text, colour), or None."""
        running = self.running_here()
        target = "Setup" if running == SETUP else running
        if st.kind == E.RUNNING and running:
            if self.aside:
                return self.aside, COLORS["low"]
            return f"Hands off the mouse · click {target} to cancel", COLORS["faint"]
        if st.kind == E.NEEDS and running:
            return f"Click {target} to cancel", COLORS["faint"]
        return None

    def picture(self, name):
        """The asset `name` as a picture (kept), or None if it can't be read."""
        if name not in self.pictures:
            import tkinter as tk
            try:
                self.pictures[name] = tk.PhotoImage(master=self.app.root, file=asset(name))
            except Exception:
                self.pictures[name] = None
        return self.pictures[name]

    def _indent(self, st):
        """(room taken at the strip's left by status `st`'s picture, its height)."""
        image = self.picture(st.picture) if st.picture else None
        return (image.width() + PICTURE_GAP, image.height()) if image is not None else (0, 0)

    def _strip(self, st, w):
        """The strip's rows [(kind, ...)] and its height, for status `st` on a bar `w` wide."""
        bold, small = self.font(8, True), self.font(8)
        indent, picture_h = self._indent(st)
        room = w - 2 * STRIP_PAD - indent
        rows = []
        title = KIND_MARKS.get(st.kind, "") + st.title
        right = st.right or (f"step {st.step} of {st.steps}" if st.steps > 1 else "")
        title_room = room - (small.measure(right) + 8 if right else 0)
        for i, line in enumerate(wrap(title, bold, title_room)):
            rows.append(("text", line, COLORS[KIND_COLORS.get(st.kind, "text")], bold, right if i == 0 else "",
                         bold.metrics("linespace")))
        if st.total:
            rows.append(("bar", st.count / st.total, COLORS[KIND_COLORS.get(st.kind, "ok")], 9))
        details = [line for part in st.detail.split("\n") if part for line in wrap(part, small, room)]
        if st.kind == E.FAILED and len(details) > DETAIL_LINES:
            details = details[:DETAIL_LINES - 1] + ["Hover for the full list"]
        for line in details:
            color = COLORS["faint"] if line == "Hover for the full list" else COLORS["text"]
            rows.append(("text", line, color, small, "", small.metrics("linespace")))
        hint = self._hint(st)
        if hint:
            for line in wrap(hint[0], small, room):
                rows.append(("text", line, hint[1], small, "", small.metrics("linespace")))
        return rows, 2 * STRIP_PAD + max(sum(r[-1] for r in rows), picture_h)

    def _paint_strip(self, c, w, top, st):
        rows, h = self._strip(st, w)
        c.create_rectangle(0, top, w - 1, top + h - 1, fill=COLORS["bg"], outline=COLORS["border"])
        indent, _ = self._indent(st)
        if indent:
            c.create_image(STRIP_PAD, top + STRIP_PAD, image=self.picture(st.picture), anchor="nw")
        y = top + STRIP_PAD
        for row in rows:
            if row[0] == "bar":
                _, part, color, row_h = row
                x0, x1 = STRIP_PAD + indent, w - STRIP_PAD
                c.create_rectangle(x0, y + 3, x1, y + 6, fill=COLORS["bar_bg"], outline="")
                if part > 0:
                    c.create_rectangle(x0, y + 3, x0 + (x1 - x0) * min(1.0, part), y + 6, fill=color, outline="")
            else:
                _, line, color, font, right, row_h = row
                c.create_text(STRIP_PAD + indent, y + row_h / 2, text=line, fill=color, font=font, anchor="w")
                if right:
                    c.create_text(w - STRIP_PAD, y + row_h / 2, text=right, fill=COLORS["faint"], font=self.font(8),
                                  anchor="e")
            y += row_h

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
        if self.setup_shown():
            x, y = self.spot_of(len(self.sets()))
            y += HEAD_H
            self.zones["setup"] = (x, y, x + icon, y + icon)
            lit = self.hover == "setup" and self.running_here() in (None, SETUP)
            c.create_rectangle(x - 1, y - 1, x + icon, y + icon, width=2 if lit else 1,
                               outline=COLORS["ok"] if lit else COLORS["glow"])
        text, color = self.header_text()
        self.header_cut = None
        if text:
            self.header_line(c, w, text, color)

    def note(self):
        """The full reason for a dimmed set under the pointer, or a message too long for the
        header (Open the Item Depository once ...), while the pointer is on the bar."""
        if not self.pointer_on_me():
            return None
        if self.hover == "setup" and not self.running_here():
            return "Gear Swapper setup", SETUP_TEXT, "Hands off the mouse while it runs"
        if self.hover and self.hover.startswith("set:") and not self.running_here():
            sets = self.sets()
            i = int(self.hover.split(":")[1])
            if i < len(sets):
                why = self.why(sets[i])
                if why:
                    return sets[i]["name"], why + ".", "Not ready yet"
        st = self.said[0] if self.said else None
        if st is not None and st.kind == E.FAILED and st.detail:
            return st.title, st.detail.replace("\n", "\n• ").join(("• ", "")), ""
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
        """Instead of its name: about the set (or Setup) under the pointer. (How a run goes: the
        status strip.)"""
        if self.hover == "setup":
            if self.running_here() == SETUP:
                return "Click again to cancel the setup", COLORS["text"]
            return "Setup: a snapshot of your depository", COLORS["text"]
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
        """Show `text` in the status strip: an equip.Status, or words (while a run goes: a passing
        word under its progress; else a result, `failed` or not). A failed run's result stays until
        the pointer was on the bar."""
        if isinstance(text, E.Status):
            st = text
        elif self.running_here():
            self.aside = None if text.startswith("Going on") else text
            self.redraw()
            return
        else:
            st = E.Status(E.FAILED if failed else E.DONE, text)
        if st.kind in (E.RUNNING, E.NEEDS):
            self.aside = None
        persistent = isinstance(text, E.Status) and st.kind == E.FAILED
        self.said = (st, float("inf") if persistent else time.monotonic() + SAY_FOR)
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
                self.aside = f"Cancelling {running}…"
                self.redraw()
            return
        why = self.why(sets[i])
        if why:                                  # (greyed out: what to do instead)
            self.say(why, True)
            return
        self.say(E.Status(E.RUNNING, f"Equipping {sets[i]['name']}", "Starting…"))
        page.equip(self.overlay.client, sets[i], notify=self.say)

    def setup(self):
        """The Setup button: the depository setup started, or (while it runs) cancelled."""
        page = getattr(self.app, "gear", None)
        if page is None:
            return
        running = self.running_here()
        if running == SETUP:
            page.cancel()
            self.aside = "Cancelling the setup…"
            self.redraw()
        elif running is None:
            self.say(E.Status(E.RUNNING, "Setup", "Starting…"))
            page.setup_depository(self.overlay.client, notify=self.say)

    def pressed(self, name):
        if name == "setup":
            self.setup()
            return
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

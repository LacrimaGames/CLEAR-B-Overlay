"""The target frame and the party frames.

Target frame: like an MMO's target frame. Hovering an effect shows its name and what it does.
 The targeted enemy's (or player's) name, its HP as a
bar with numbers, and the status effects on it with their seconds left. The game doesn't say
who put an effect on, so all are shown; the ones this character watches on the target (its
classes' debuffs, or picked by hand) come first, outlined, and can show greyed while off.

Party frames: each other party member with an HP and MP bar and the buffs this character
watches on the party, each lit with its seconds left, or greyed while missing; their demons
too, if wanted. A member too far away for the client to see shows only its HP and MP.

Or, "With the game's party list" (the default): no names or bars of our own, but a strip under
each member's row in the game's own party list (party_list.py; beside the rows if they leave no
room under them), with the buffs watched on them and their demon's name, HP and buffs. Clicking
a name or demon picture there targets them, as the game does; the strips let the mouse through,
except on the gear. "Focus on HP" also covers each of the game's rows (but its demon picture)
with the member's HP in big numbers; clicks still go through to the row.
"""
import logging
import math
import struct
import time

from .. import affinities as AF, enemy_casts as E, plugins as PG, world
from ..party_list import PartyList
from .. import theme as T
from .floating import COLORS, Floating, shows_off, watched_states
from ..buffs.presets import BUNDLES

PAD = 6
STRIP_GAP = 2             # beside the game's party list: between its rows and our strip
DEMON_W = 70              # ... a demon's name and HP bar
GEAR_W = 26               # ... room for the gear at a strip's right end
PICTURE_W = 38            # a game row's demon picture, left uncovered by Focus on HP
DEMON_GAP = 4             # ... between a member's box and its demon's box
MIN_BOX = 60              # ... a member's box at its narrowest
log = logging.getLogger("overlay")
ME_EVERY = 3.0            # seconds between looks for your own entity record (for your HP)
DISTANCE_EVERY = 0.2      # seconds between reads of your distance to the target


def ground_distance(a, b):
    """The distance between two positions ({"x", "y", "z"}: x and y on the ground, z the height,
    as the bazaar's maps found) on the ground, or None."""
    if not a or not b:
        return None
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


HP_H = 12                 # the target's HP bar
CAST_H = 5                # its cast bar, under the cast's line
GEAR_ROOM = 24            # the gear at the right of the name's line
GEAR_SIZE = 18


class TargetFrame(Floating):
    """A slim bar: the name (with what it reflects, drains and is weak to) and its HP percent on
    one line, a wide HP bar with the numbers, the cast as a line of text over a thin bar that
    fills (with the seconds left), and the effects on it. No header: the gear sits at the right
    of the first line."""
    title = "CLEAR-B Overlay: target"
    position_key = "target_position"
    anchor = (0.5, 0.0)        # top centre
    default = (0, 90)
    kind = "target"
    header = False

    def __init__(self, overlay):
        super().__init__(overlay)
        self.unit = None
        self.cast = None          # enemy_casts.Cast the target is casting, to draw
        self.watch = None         # enemy_casts.Watch, made once the app's skill book is there
        self.me = (None, None, 0.0)   # (your entity number, its record, when looked up)

    def enabled(self):
        return self.settings()["target_enabled"]

    # ------------------------------------------------------------ what it's casting
    def _my_hp(self, client):
        eid, record, at = self.me
        now = time.monotonic()
        if record is None or now - at > ME_EVERY:
            try:
                eid = client.reads.me()
                record = client.reads.entity_records(eid)[0] or None
            except Exception:
                eid = record = None
            self.me = (eid, record, now)
        if record is None:
            return eid, None
        try:
            return eid, struct.unpack("<i", client.mem.read(record + world.HP_AT, 4))[0]
        except Exception:
            return eid, None

    def update_cast(self):
        """Several times a second: the target's action (one small read), and while it acts on
        you, your HP (for what its skill does to you)."""
        u, client = self.unit, self.overlay.client
        if not (u and u.record and self.settings()["target_casts"]):
            self.cast = None
            return
        casts = getattr(self.app, "casts", None)
        if casts is None:
            return
        if self.watch is None:
            self.watch = E.Watch(casts.book, casts.learned)
        casts.book.load(getattr(self.app.icons, "game_dir", None))
        action = E.read_action(client.mem, u.record)
        busy = (action and (action[0] in E.CASTING or action[0] == E.LANDING)) or self.watch.damage_until
        me, hp = self._my_hp(client) if busy else (self.me[0], None)
        self.cast = self.watch.update(time.monotonic(), action, me, hp, client.name or "")
        casts.learned.save()

    def show(self, fresh=True):
        """Draw it again; `fresh`: read its cast first (the fast cast loop has just read it)."""
        if fresh and PG.kind_on(self.app, self.kind):
            try:
                self.update_cast()
            except Exception:
                self.cast = None
        super().show()

    def has_content(self):
        return self.unit is not None

    def read(self):
        self.unit = world.target(self.overlay.client) if self.enabled() else None

    def _effects(self):
        """[(status ID, seconds left or None, watched, on)] on the target: watched ones first,
        and watched ones that are off where the settings want them shown."""
        s = self.settings()
        u = self.unit
        watch = s["buff_watch_target"]
        members = {}
        for sid in watch:
            for m in (BUNDLES[sid].members if sid in BUNDLES else (sid,)):
                members.setdefault(m, len(members))
        effects = [(sid, u.left.get(sid), sid in members, True) for sid in (u.effects or {})]
        for sid, left, on in watched_states(u.effects or {}, u.left, watch):
            if not on and shows_off(s, "target", sid):
                effects.append((sid, None, True, False))
                members.setdefault(sid, len(members))
        if not s.get("target_debuffs", True):           # (Show debuffs off: none at all, watched or not)
            effects = [e for e in effects if not self.app.is_debuff(e[0])]
        far = float("inf")
        effects.sort(key=lambda e: (not e[2], members.get(e[0], 0), e[1] if e[1] is not None else far))
        return effects

    def _dims(self):
        s = self.settings()
        return s["target_width"], s["target_icon"], self.font(s["target_text"] + 1, True), \
            self.font(s["target_text"]), self.font(max(6, s["target_text"] - 1), True)

    def _affinity_rows(self, width, font):
        """Rows of chips [(x, w, text, text colour, fill, outline)] for the target's affinities:
        everything it reflects (red) or drains (purple) first, wrapping onto more rows so none
        is ever left out, then its strongest weaknesses (green outline, with their damage) in
        what is left of the last row."""
        u = self.unit
        if not (u and u.demon_type is not None and self.settings()["target_affinities"]):
            return []
        found = self.found_affinities()
        if not found:
            return []
        turned, weak = AF.summary(found)
        turned.sort(key=lambda a: (a.kind != AF.REFLECT, a.slot))          # reflects, then drains
        pad, gap = 4, 4
        rows, row, x = [], [], 0

        def chip_w(text):
            return font.measure(text) + 2 * pad

        for a in turned:
            text = ("↩" if a.kind == AF.REFLECT else "♥") + a.short      # ↩ reflect, ♥ drain
            w = chip_w(text)
            if row and x + w > width:
                rows.append(row)
                row, x = [], 0
            fill = COLORS["reflect_bg"] if a.kind == AF.REFLECT else COLORS["drain_bg"]
            row.append((x, w, text, "#ffffff", fill, fill))
            x += w + gap
        for a in weak:
            for text in (f"{a.short} {a.damage}%", a.short):
                w = chip_w(text)
                if x + w <= width:
                    row.append((x, w, text, a.color, COLORS["bg"], COLORS["weak"]))
                    x += w + gap
                    break
            else:
                break
        if row:
            rows.append(row)
        return rows

    def distance(self):
        """Your distance to it on the ground, in the game's units (those of its skills' ranges), or
        None (off: target_distance; or not known). Read at most every DISTANCE_EVERY seconds."""
        u = self.unit
        if u is None or not self.settings().get("target_distance", True):
            return None
        now = time.monotonic()
        kept = getattr(self, "_distance", None)
        if kept is not None and kept[0] == u.eid and now - kept[1] < DISTANCE_EVERY:
            return kept[2]
        try:
            reads = self.overlay.client.reads
            d = ground_distance(reads.position(reads.me()), reads.position(u.eid))
        except Exception:
            d = None
        self._distance = (u.eid, now, d)
        return d

    def distance_text(self):
        """("↔ 38", colour) for the name's line, or None: red past target_range (if set), green
        within it, grey without one."""
        d = self.distance()
        if d is None:
            return None
        far = self.settings().get("target_range", 0) or 0
        color = (COLORS["blink"] if d > far else COLORS["ready"]) if far > 0 else COLORS["head"]
        return f"↔ {d:.0f}", color

    def found_affinities(self):
        return self.app.affinities.of(self.overlay.client, self.unit.demon_type)

    # ------------------------------------------------------------ layout: three styles
    #
    # "slim" (the default): the name with its affinities and its HP percent on one line, a wide
    #   HP bar with the numbers, the cast as a line over a thin bar, the effects.
    # "cast": the cast first, over a thicker bar; then the name, the HP bar, the affinities, the
    #   effects.
    # "minimal": a coloured edge on the left (red while a cast is aimed at you); the name, a thin
    #   HP bar without numbers, the cast, then the affinities and small effect icons.

    def style(self):
        return self.settings().get("target_style", "slim")

    def _chips(self, w, small, big):
        """(chips on the name's line, rows of chips under the HP bar): on the name's line if they
        all fit there (slim only), else in rows of their own."""
        u = self.unit
        if self.style() == "slim":
            name_w = big.measure(self.fit(u.name, big, w // 2))
            room = w - 2 * PAD - name_w - big.measure("100%") - GEAR_ROOM - 16
            if self.distance_text() is not None:
                room -= small.measure("↔ 0000") + 8
            rows = self._affinity_rows(max(room, 1), small)
            if len(rows) <= 1:
                return (rows[0] if rows else []), []
        return [], self._affinity_rows(w - 2 * PAD - self._edge(), small)

    def _edge(self):
        return 6 if self.style() == "minimal" else 0

    def _line1(self, big, small):
        return max(big.metrics("linespace"), small.metrics("linespace") + 2) + 4

    def _effect_icon(self, icon):
        return min(icon, 18) if self.style() == "minimal" else icon

    def _effects_h(self, effects, width, icon, small):
        if not effects:
            return 0
        icon = self._effect_icon(icon)
        if self.settings().get("target_names"):
            return 4 + len(effects) * (icon + 4)
        per_line = max(1, (width - 2 * PAD - self._edge()) // (icon + 6))
        return 4 + -(-len(effects) // per_line) * (icon + 6 + small.metrics("linespace") + 2)

    def _hp_h(self):
        return {"cast": 9, "minimal": 6}.get(self.style(), HP_H)

    def _cast_h(self, normal):
        bar = {"cast": 8, "minimal": 4}.get(self.style(), CAST_H)
        return normal.metrics("linespace") + 1 + bar + 2

    def size(self):
        width, icon, big, normal, small = self._dims()
        line1 = self._line1(big, small)
        if not self.unit:
            self.gear_y = PAD + (line1 - GEAR_SIZE) // 2
            return width, PAD + line1 + PAD
        h = PAD
        if self.cast and self.style() == "cast":
            h += self._cast_h(normal) + 4
        self.gear_y = h + (line1 - GEAR_SIZE) // 2
        h += line1 + self._hp_h() + 4
        _, below = self._chips(width, small, big)
        h += len(below) * (small.metrics("linespace") + 6)
        if self.cast and self.style() != "cast":
            h += 4 + self._cast_h(normal)
        h += self._effects_h(self._effects(), width, icon, small)
        return width, h + PAD

    # ------------------------------------------------------------ drawing

    def paint_buttons(self, c, w):
        """The gear, at the right of the name's line (wherever that is in the style)."""
        x, y = w - GEAR_SIZE - 3, getattr(self, "gear_y", 4)
        self.zones["gear"] = (x, y, x + GEAR_SIZE, y + GEAR_SIZE)
        c.create_rectangle(x, y, x + GEAR_SIZE - 1, y + GEAR_SIZE - 1, fill=COLORS["bg"], outline="")
        c.create_text(x + GEAR_SIZE // 2, y + GEAR_SIZE // 2, text="⚙", font=("Segoe UI Symbol", 11),
                      fill=T.ACCENT_HI if self.button_colors("gear", self.kind) else COLORS["head"])

    def _paint_chips(self, c, row, x0, y, small):
        chip_h = small.metrics("linespace") + 2
        for x, cw, text, fg, fill, outline in row:
            c.create_rectangle(x0 + x, y, x0 + x + cw, y + chip_h, fill=fill, outline=outline)
            c.create_text(x0 + x + cw / 2, y + chip_h / 2, text=text, fill=fg, font=small)

    def paint(self, c, w, h):
        if not self.unit:
            return
        width, icon, big, normal, small = self._dims()
        u, style = self.unit, self.style()
        c.create_rectangle(0, 0, w - 1, h - 1, fill=COLORS["bg"], outline=COLORS["border"])
        x0 = PAD + self._edge()
        if style == "minimal":            # the edge: red while a cast is aimed at you
            edge = COLORS["glow"] if self.cast and self.cast.at_me else COLORS["head"]
            c.create_rectangle(1, 1, 4, h - 2, fill=edge, outline="")
        y = PAD
        if self.cast and style == "cast":
            y = self._paint_cast(c, w, y, normal, small, x0) + 4
        line1 = self._line1(big, small)
        mid = y + line1 / 2
        pct = f"{u.hp_fraction * 100:.0f}%" if u.hp_fraction is not None else ""
        c.create_text(w - PAD - GEAR_ROOM, mid, text=pct, anchor="e", fill=COLORS["text"], font=big)
        far = self.distance_text()
        if far is not None:              # your distance to it, left of its HP percent
            c.create_text(w - PAD - GEAR_ROOM - big.measure(pct) - (8 if pct else 0), mid, text=far[0], anchor="e",
                          fill=far[1], font=normal)
        name = self.fit(u.name, big, w // 2)
        c.create_text(x0, mid, text=name, anchor="w", fill=COLORS["text"], font=big)
        inline, below = self._chips(w, small, big)
        if inline:
            self._paint_chips(c, inline, x0 + big.measure(name) + 10, mid - (small.metrics("linespace") + 2) / 2,
                              small)
        y += line1
        hp_h = self._hp_h()
        self.hp_bar(c, x0, y, w - x0 - PAD, hp_h, u.hp_fraction)
        if u.hp is not None and u.max_hp and style != "minimal":
            self.text(c, w - PAD - 4, y + hp_h / 2, f"{u.hp:,} / {u.max_hp:,}", COLORS["text"], small, anchor="e")
        y += hp_h + 4
        if self.cast and style == "minimal":
            y = self._paint_cast(c, w, y + 4, normal, small, x0)
        for row in below:
            self._paint_chips(c, row, x0, y, small)
            y += small.metrics("linespace") + 6
        if self.cast and style == "slim":
            y = self._paint_cast(c, w, y + 4, normal, small, x0)
        effects = self._effects()
        if not effects:
            return
        y += 4
        icon = self._effect_icon(icon)
        if self.settings().get("target_names"):
            for sid, left, mine, on in effects:
                if mine and on:
                    c.create_rectangle(x0 - 3, y - 2, w - PAD + 2, y + icon + 1, outline=COLORS["mine"], width=1)
                critical, warn, short = self.limits(sid)
                self.name_row(c, sid, x0, y, w - x0 - PAD, icon, left, on, normal, critical, warn, short)
                stacks = (u.effects or {}).get(sid, 1) if on else 1
                if stacks > 1:
                    self.text(c, x0 + icon - 1, y + icon, str(stacks), COLORS["text"], small, anchor="se")
                y += icon + 4
            return
        x = x0
        for sid, left, mine, on in effects:
            if x + icon > w - PAD:
                x, y = x0, y + icon + 6 + small.metrics("linespace") + 2
            if mine and on:
                c.create_rectangle(x - 3, y - 3, x + icon + 2, y + icon + 2, outline=COLORS["mine"], width=2)
            critical, warn, short = self.limits(sid)
            self.icon(c, sid, x, y, icon, left, on, small, glow_below=critical, warn_at=warn, short=short)
            stacks = (u.effects or {}).get(sid, 1) if on else 1
            if stacks > 1:           # the stack count, small, on the icon's lower right corner
                self.text(c, x + icon - 1, y + icon, str(stacks), COLORS["text"], small, anchor="se")
            x += icon + 6

    def cast_left(self, now=None):
        """Seconds until the cast lands, if its time is learned; 0 while it lands; else None."""
        cast = self.cast
        if cast is None:
            return None
        if cast.landing:
            return 0.0
        if not cast.expected:
            return None
        return max(0.0, cast.expected - ((time.monotonic() if now is None else now) - cast.started))

    def _paint_cast(self, c, w, y, normal, small, x0=PAD):
        """The cast: "▶ Bufudyne (Ice ×150) → you" with about what it did to you and its seconds
        left on the right, over a bar that fills until it lands (none while its time isn't
        learned yet; thicker in the "cast" style, thinner in "minimal"). Red when it's aimed at
        you."""
        cast = self.cast
        color = COLORS["glow"] if cast.at_me else COLORS["ok"]
        x1 = w - PAD
        bar = {"cast": 8, "minimal": 4}.get(self.style(), CAST_H)
        line = normal.metrics("linespace")
        what = [p for p in (cast.skill.element, f"×{cast.skill.modifier}" if cast.skill.modifier else None) if p]
        text = "▶ " + cast.skill.name + (f" ({' '.join(what)})" if what else "") + (" → you" if cast.at_me else "")
        left = self.cast_left()
        right = []
        if cast.at_me and cast.damage:
            right.append(f"~{cast.damage:,}")
        if left is not None:
            right.append("lands" if left <= 0 else f"{left:.1f}s")
        right_text = "   ".join(right)
        room = x1 - x0 - (normal.measure(right_text) + 12 if right_text else 0)
        self.text(c, x0, y + line / 2, self.fit(text, normal, room), color, normal, anchor="w")
        if right_text:
            self.text(c, x1, y + line / 2, right_text, COLORS["text"], normal, anchor="e")
        y += line + 1
        c.create_rectangle(x0, y, x1, y + bar, fill=COLORS["bar_bg"], outline="")
        progress = cast.progress(time.monotonic())
        if progress is not None:
            c.create_rectangle(x0, y, x0 + (x1 - x0) * progress, y + bar, fill=color, outline="")
        return y + bar + 2


class PartyFrames(Floating):
    title = "CLEAR-B Overlay: party"
    position_key = "party_position"
    anchor = (0.0, 0.5)        # left middle
    default = (16, 0)
    kind = "party"

    def __init__(self, overlay):
        super().__init__(overlay)
        self.members = []
        self.game_list = PartyList(overlay.client)
        self.rows = []             # beside the game's list: [(its Row, the member)], top to bottom

    def enabled(self):
        return self.settings()["party_enabled"]

    def beside(self):
        return bool(self.settings().get("party_beside"))

    @property
    def header(self):
        return not self.beside()

    @property
    def first_line(self):
        return self.rows[0][0].rect[3] if self.rows else 20

    def has_content(self):
        return bool(self.rows) if self.beside() else bool(self.members)

    def read(self):
        self.members = world.party(self.overlay.client) if self.enabled() else []
        down = getattr(self.overlay, "party_down", None)
        if down is not None and self.enabled():
            try:
                down.feed(self.members)      # (a member died: pulse, banner, ping; party_down.py)
            except Exception as e:
                log.debug("%s: party down check failed: %s", self.overlay.client.label(), e)
        self.rows = []
        if self.members and self.beside():
            try:
                rows = self.game_list.rows()
            except Exception as e:          # the list moving under us, a loading screen
                log.debug("%s: the game's party list can't be read: %s", self.overlay.client.label(), e)
                rows = []
            by_name = {m.name: m for m in self.members}
            self.rows = [(r, by_name[r.name]) for r in rows if r.name in by_name]

    def _units(self):
        demons = self.settings()["party_demons"]
        for m in self.members:
            yield m, False
            if demons and m.demon:
                yield m.demon, True

    def _dims(self):
        s = self.settings()
        return s["party_width"], s["party_icon"], self.font(s["party_text"], True), \
            self.font(max(6, s["party_text"] - 1), True)

    def _shown(self, unit):
        """[(status ID, seconds left, on)] of the party buffs to show on `unit`."""
        s = self.settings()
        return [(sid, left, on) for sid, left, on in watched_states(unit.effects or {}, unit.left,
                                                                    s["buff_watch_party"])
                if on or shows_off(s, "party", sid)]

    def _debuffs(self, unit):
        """[(status ID, seconds left, True)] of every debuff on `unit` that isn't watched, if the
        settings want them (Highlight debuffs on party members): drawn in a row of their own."""
        s = self.settings()
        if not (s["party_debuffs"] and unit.effects):
            return []
        watch = s["buff_watch_party"]
        watched = {m for sid in watch for m in (BUNDLES[sid].members if sid in BUNDLES else (sid,))}
        return [(sid, unit.left.get(sid), True) for sid in unit.effects
                if sid not in watched and self.app.is_debuff(sid)]

    def _grid_h(self, n):
        """The height of `n` icons in lines, with their seconds under them."""
        width, icon, _, small = self._dims()
        if not n:
            return 0
        per_line = max(1, (width - 2 * PAD) // (icon + 6))
        return 2 + -(-n // per_line) * (icon + 6 + small.metrics("linespace") + 2)

    def _grid(self, c, items, x0, y, w):
        """Draw `items` [(sid, left, on)] as icons in lines from (x0, y); the y under them."""
        _, icon, _, small = self._dims()
        x, y = x0, y + 2
        for sid, left, on in items:
            if x + icon > w - PAD:
                x, y = x0, y + icon + 6 + small.metrics("linespace") + 2
            critical, warn, short = self.limits(sid)
            self.icon(c, sid, x, y, icon, left, on, small, glow_below=critical, warn_at=warn, short=short)
            x += icon + 6
        return y + icon + 6 + small.metrics("linespace") + 2

    def _unit_h(self, unit, demon):
        width, icon, name, small = self._dims()
        h = name.metrics("linespace") + 2 + 6 + (0 if demon else 4)
        if unit.effects is None:
            h += small.metrics("linespace")
        else:
            h += self._grid_h(len(self._shown(unit))) + self._grid_h(len(self._debuffs(unit)))
        return h + 6

    def size(self):
        if self.beside():
            if not self.rows:
                return 160, 37
            places, width = self._places()
            return width, max(y + h for _, _, _, y, h in places)
        width = self._dims()[0]
        return width, PAD + sum(self._unit_h(u, d) for u, d in self._units()) + PAD if self.members else 50

    # ------------------------------------------------------------ with the game's party list

    def _strip_h(self):
        """A strip's height under a row: an icon with its seconds under it."""
        _, icon, _, small = self._dims()
        return icon + 9 + small.metrics("linespace")

    def _lines(self, member, under):
        """A strip's lines: the buffs, and the debuffs on a line of their own (under the rows)."""
        return 2 if under and self._debuffs(member) else 1

    def _places(self):
        """([(row, member, x, y, h)], window width): each member's strip in this window, whose
        corner is the game list's left at its first row's top. Under each row, where there is
        room before the next one (a line for its buffs, and one for its debuffs if it has some);
        else beside the rows, as high as one, the debuffs after the buffs."""
        rows = self.rows
        left, top = min(r.rect[0] for r, _ in rows), rows[0][0].rect[1]
        right = max(r.rect[0] + r.rect[2] for r, _ in rows)
        sh = self._strip_h()
        under = all(nxt.rect[1] - (r.rect[1] + r.rect[3]) >= sh * self._lines(m, True) + 2 * STRIP_GAP
                    for (r, m), (nxt, _) in zip(rows, rows[1:]))
        places = []
        for r, m in rows:
            if under:
                places.append((r, m, r.rect[0] - left, r.rect[1] + r.rect[3] + STRIP_GAP - top,
                               sh * self._lines(m, True)))
            else:
                places.append((r, m, right + STRIP_GAP - left, r.rect[1] - top, r.rect[3]))
        self.under = under
        row_w = right - left
        width = max(x + self._strip(None, m, h, extra=GEAR_W if i == 0 else 0, least=row_w if under else 0)
                    for i, (_, m, x, _, h) in enumerate(places))
        # never narrower than the game's rows: HP Focus covers them (and a strip under a row is as
        # wide as it, buffs or none)
        return places, max(width, row_w)

    def _items_w(self, items, icon):
        return max(0, len(items) * (icon + 6) - 6)

    def _strip_items(self, c, items, x, y0, icon, small):
        for sid, left, on in items:
            critical, warn, short = self.limits(sid)
            self.icon(c, sid, x, y0 + 3, icon, left, on, small, glow_below=critical, warn_at=warn, short=short)
            x += icon + 6

    def _strip(self, c, member, h, x0=0, y0=0, extra=0, least=0):
        """Draw (c None: only measure) one member's strip, `h` high, at (x0, y0): a box with the
        party buffs on them (and their debuffs: on a line under them, or after them in a strip
        one line high) and, with their demons, a box beside it with the demon's name, HP and
        buffs. `extra`: room at its right end (for the gear). Its width."""
        _, icon, _, small = self._dims()
        line_h = self._strip_h()
        lines = 2 if h >= 2 * line_h and self._debuffs(member) else 1
        icon = max(10, min(icon, h // lines - 7 - small.metrics("linespace")))
        demon = member.demon if self.settings()["party_demons"] else None
        buffs, debuffs = self._shown(member), self._debuffs(member)
        empty = member.effects is not None and not buffs and not debuffs
        note = "too far away" if member.effects is None else \
            ("no party buffs watched" if not self.settings()["buff_watch_party"] else "no party buffs on them") \
            if empty else None
        if note:
            inner = small.measure(note)
        elif lines == 2:
            inner = max(self._items_w(buffs, icon), self._items_w(debuffs, icon))
        else:
            inner = self._items_w(buffs, icon) + (12 + self._items_w(debuffs, icon) if debuffs else 0)
        box = max(MIN_BOX, PAD + inner + PAD) + (0 if demon else extra)
        if demon is None:
            box = max(box, least)
        if c is not None:
            c.create_rectangle(x0, y0, x0 + box - 1, y0 + h - 1, fill=COLORS["bg"], outline=COLORS["border"])
            if note:
                c.create_text(x0 + PAD, y0 + min(h, line_h) / 2, text=note, anchor="w", fill=COLORS["faint"],
                              font=small)
            elif lines == 2:
                self._strip_items(c, buffs, x0 + PAD, y0, icon, small)
                c.create_line(x0 + 4, y0 + h // 2, x0 + box - 4, y0 + h // 2, fill=COLORS["border"])
                self._strip_items(c, debuffs, x0 + PAD, y0 + h // 2, icon, small)
            else:
                self._strip_items(c, buffs, x0 + PAD, y0, icon, small)
                if debuffs:
                    dx = x0 + PAD + self._items_w(buffs, icon) + (12 if buffs else 0)
                    if buffs:
                        c.create_line(dx - 6, y0 + 4, dx - 6, y0 + h - 4, fill=COLORS["border"])
                    self._strip_items(c, debuffs, dx, y0, icon, small)
        x = x0 + box
        if demon is not None:
            x += DEMON_GAP
            items = self._shown(demon) if demon.effects is not None else []
            dbox = PAD + DEMON_W + (6 + self._items_w(items, icon) if items else 0) + PAD + extra
            if c is not None:
                c.create_rectangle(x, y0, x + dbox - 1, y0 + h - 1, fill=COLORS["bg"], outline=COLORS["border"])
                line = small.metrics("linespace")
                mid = y0 + min(h, line_h) / 2
                c.create_text(x + PAD, mid - 3, text=self.fit(demon.name or "", small, DEMON_W), anchor="w",
                              fill=COLORS["head"], font=small)
                self.hp_bar(c, x + PAD, mid + line / 2 - 2, DEMON_W, 4, demon.hp_fraction)
                if items:
                    self._strip_items(c, items, x + PAD + DEMON_W + 6, y0, icon, small)
            x += dbox
        return x - x0

    def _paint_beside(self, c, w, h):
        places, width = self._places()
        self.gear_spot = None
        for i, (_, member, x, y, sh) in enumerate(places):
            row_w = max(r.rect[0] + r.rect[2] for r, _ in self.rows) - min(r.rect[0] for r, _ in self.rows)
            sw = self._strip(c, member, sh, x, y, extra=GEAR_W if i == 0 else 0,
                             least=row_w if getattr(self, "under", False) else 0)
            if i == 0:
                self.gear_spot = (x + sw - GEAR_W + 3, y + (sh - 18) // 2)
        if self.settings().get("party_focus_hp"):
            left, top = min(r.rect[0] for r, _ in self.rows), self.rows[0][0].rect[1]
            for row, member in self.rows:
                self._big_hp(c, row, member, left, top)
        left, top = min(r.rect[0] for r, _ in self.rows), self.rows[0][0].rect[1]
        for row, member, x, y, sh in places:          # a member who died: their row and strip pulse
            if self._pulsing(member):
                rx, ry, rw, rh = row.rect
                x0, y0 = min(rx - left, x), min(ry - top, y)
                row_w = max(r.rect[0] + r.rect[2] for r, _ in self.rows) - left
                sw = self._strip(None, member, sh, x, y, least=row_w if getattr(self, "under", False) else 0)
                x1 = max(rx - left + rw, x + sw)
                y1 = max(ry - top + rh, y + sh)
                self._pulse(c, x0 + 1, y0 + 1, min(w - 2, max(x1, rx - left + rw)), min(h - 2, y1),
                            rx - left + 40, ry - top + 21, max(40, rw - 44))

    def _pulsing(self, unit):
        down = getattr(self.overlay, "party_down", None)
        return down is not None and down.pulsing(unit)

    def _pulse(self, c, x0, y0, x1, y1, tx, ty, tw):
        """A dead member's frame: a red edge, bright then dim, and DOWN over their HP."""
        from ..party_down import pulse_on
        bright = pulse_on()
        color = COLORS["blink"] if bright else "#7a2620"
        c.create_rectangle(x0, y0, x1, y1, outline=color, width=3 if bright else 2)
        font = self.font(8, True)
        self.text(c, tx + tw / 2, ty, "DOWN", color, font)

    def hp_text(self, member):
        return "?" if member.hp is None else f"{member.hp:,}"

    def _big_hp(self, c, row, member, left, top):
        """Focus on HP: the member's HP in big numbers over the game's row, right of its demon picture."""
        rx, ry, rw, rh = row.rect
        cover = (row.demon[0] + row.demon[2] if row.demon else rx + PICTURE_W) - rx
        x0, y0, x1, y1 = rx - left + cover, ry - top, rx - left + rw, ry - top + rh
        c.create_rectangle(x0, y0, x1 - 1, y1 - 1, fill=COLORS["bg"], outline=COLORS["border"])
        fraction = member.hp_fraction
        self.hp_bar(c, x0 + 3, y1 - 6, x1 - x0 - 6, 3, fraction)
        size = max(10, int((rh - 8) * 0.55))
        color = COLORS["hp_low"] if fraction is not None and fraction <= 0.3 else COLORS["text"]
        font = self.font(size, True)
        self.text(c, (x0 + x1) / 2, y0 + (rh - 6) / 2 + 1, self.fit(self.hp_text(member), font, x1 - x0 - 6),
                  color, font)

    def paint_buttons(self, c, w):
        spot = getattr(self, "gear_spot", None)
        if not (self.beside() and self.rows and spot):
            return super().paint_buttons(c, w)
        x, y = spot
        self.zones["gear"] = (x, y, x + 18, y + 18)
        c.create_rectangle(x, y, x + 17, y + 17, fill=COLORS["bg"], outline="")
        c.create_text(x + 9, y + 9, text="⚙", font=("Segoe UI Symbol", 11),
                      fill=T.ACCENT_HI if self.button_colors("gear", self.kind) else COLORS["head"])

    def _xy(self, w, h):
        if not (self.beside() and self.rows):
            return super()._xy(w, h)
        from ..winutil import client_origin_and_size
        ox, oy, _, _ = client_origin_and_size(self.overlay.client.hwnd)
        left = min(r.rect[0] for r, _ in self.rows)
        return int(ox + left), int(oy + self.rows[0][0].rect[1])

    def _drag_start(self, e):
        if not self.beside():           # with the game's list, it goes where that list is
            super()._drag_start(e)

    def paint(self, c, w, h):
        if self.beside():
            if self.rows:
                self._paint_beside(c, w, h)
            return
        if not self.members:
            return
        width, icon, name_font, small = self._dims()
        c.create_rectangle(0, 0, w - 1, h - 1, fill=COLORS["bg"], outline=COLORS["border"])
        y = PAD
        for unit, demon in self._units():
            x0 = PAD + (10 if demon else 0)
            top = y
            line = name_font.metrics("linespace")
            c.create_text(x0, y + line / 2, text=self.fit(unit.name, name_font, w - x0 - PAD),
                          anchor="w", fill=COLORS["head"] if demon else COLORS["text"], font=name_font)
            y += line + 2
            self.hp_bar(c, x0, y, w - x0 - PAD, 5, unit.hp_fraction)
            y += 6
            if not demon:
                if unit.max_mp:
                    self.hp_bar(c, x0, y, w - x0 - PAD, 3, unit.mp / unit.max_mp, COLORS["mp"])
                y += 4
            if unit.effects is None:
                c.create_text(x0, y + small.metrics("linespace") / 2, text="too far away", anchor="w",
                              fill=COLORS["faint"], font=small)
                y += small.metrics("linespace")
            else:
                for items in (self._shown(unit), self._debuffs(unit)):    # buffs, then a row of debuffs
                    if items:
                        y = self._grid(c, items, x0, y, w)
            if self._pulsing(unit):
                self._pulse(c, x0 - 3, top - 3, w - PAD + 3, y + 2, x0, top + line + 2, w - x0 - PAD)
            y += 6

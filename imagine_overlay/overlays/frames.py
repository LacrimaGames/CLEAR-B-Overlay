"""The target frame and the party frames.

Target frame: like an MMO's target frame. Hovering an effect shows its name and what it does.
 The targeted enemy's (or player's) name, its HP as a
bar with numbers, and the status effects on it with their seconds left. The game doesn't say
who put an effect on, so all are shown; the ones this character watches on the target (its
classes' debuffs, or picked by hand) come first, outlined, and can show greyed while off.

Party frames: each other party member with an HP and MP bar and the buffs this character
watches on the party, each lit with its seconds left, or greyed while missing; their demons
too, if wanted. A member too far away for the client to see shows only its HP and MP.
"""
import struct
import time

from .. import affinities as AF, enemy_casts as E, world
from .floating import COLORS, Floating, shows_off, watched_states
from ..buffs.presets import BUNDLES

PAD = 6
ME_EVERY = 3.0            # seconds between looks for your own entity record (for your HP)


class TargetFrame(Floating):
    title = "CLEAR-B Overlay: target"
    position_key = "target_position"
    anchor = (0.5, 0.0)        # top centre
    default = (0, 90)
    kind = "target"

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

    def show(self):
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
        found = self.app.affinities.of(self.overlay.client, u.demon_type)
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

    def size(self):
        width, icon, big, normal, small = self._dims()
        h = PAD + big.metrics("linespace") + 4 + normal.metrics("linespace") + 6
        if self.unit:
            h += len(self._affinity_rows(width - 2 * PAD, small)) * (small.metrics("linespace") + 6)
        if self.cast:
            h += normal.metrics("linespace") + 8
        effects = self._effects() if self.unit else []
        if effects:
            per_line = max(1, (width - 2 * PAD) // (icon + 6))
            lines = -(-len(effects) // per_line)
            h += lines * (icon + 6 + small.metrics("linespace") + 2)
        return width, h + PAD

    def paint(self, c, w, h):
        if not self.unit:
            return
        width, icon, big, normal, small = self._dims()
        u = self.unit
        c.create_rectangle(0, 0, w - 1, h - 1, fill=COLORS["bg"], outline=COLORS["border"])
        y = PAD
        line = big.metrics("linespace")
        pct = f"{u.hp_fraction * 100:.0f}%" if u.hp_fraction is not None else ""
        c.create_text(w - PAD, y + line / 2, text=pct, anchor="e", fill=COLORS["text"], font=big)
        c.create_text(PAD, y + line / 2, text=self.fit(u.name, big, w - 3 * PAD - big.measure("100%")),
                      anchor="w", fill=COLORS["text"], font=big)
        y += line + 4
        bar_h = normal.metrics("linespace")
        self.hp_bar(c, PAD, y, w - 2 * PAD, bar_h, u.hp_fraction)
        if u.hp is not None and u.max_hp:
            c.create_text(w / 2, y + bar_h / 2, text=f"{u.hp:,} / {u.max_hp:,}", fill=COLORS["text"], font=normal)
        y += bar_h + 6
        if self.cast:
            y = self._paint_cast(c, w, y, normal, small) + 4
        chip_h = small.metrics("linespace") + 2
        for row in self._affinity_rows(w - 2 * PAD, small):
            for x, cw, text, fg, fill, outline in row:
                c.create_rectangle(PAD + x, y, PAD + x + cw, y + chip_h, fill=fill, outline=outline)
                c.create_text(PAD + x + cw / 2, y + chip_h / 2, text=text, fill=fg, font=small)
            y += chip_h + 4
        x = PAD
        for sid, left, mine, on in self._effects():
            if x + icon > w - PAD:
                x, y = PAD, y + icon + 6 + small.metrics("linespace") + 2
            if mine and on:
                c.create_rectangle(x - 3, y - 3, x + icon + 2, y + icon + 2, outline=COLORS["mine"], width=2)
            self.icon(c, sid, x, y, icon, left, on, small)
            stacks = (u.effects or {}).get(sid, 1) if on else 1
            if stacks > 1:           # the stack count, small, on the icon's lower right corner
                self.text(c, x + icon - 1, y + icon, str(stacks), COLORS["text"], small, anchor="se")
            x += icon + 6


    def _paint_cast(self, c, w, y, normal, small):
        """The cast bar: the skill, its element and modifier, about what it did to you, and a
        fill that reaches the end as it lands (none while its time isn't learned yet)."""
        cast = self.cast
        h = normal.metrics("linespace") + 2
        x0, x1 = PAD, w - PAD
        color = COLORS["glow"] if cast.at_me else COLORS["ok"]
        c.create_rectangle(x0, y, x1, y + h, fill=COLORS["bar_bg"], outline=color)
        progress = cast.progress(time.monotonic())
        if progress is not None:
            c.create_rectangle(x0 + 1, y + 1, x0 + 1 + (x1 - x0 - 2) * progress, y + h - 1, fill=color, outline="")
        right = []
        if cast.at_me and cast.damage:
            right.append(f"~{cast.damage:,}")
        right_text = "  ".join(right) + (" → you" if cast.at_me else "")
        parts = [cast.skill.name]
        if cast.skill.element:
            parts.append(cast.skill.element)
        if cast.skill.modifier:
            parts.append(f"×{cast.skill.modifier}")
        room = x1 - x0 - 8 - (normal.measure(right_text) + 8 if right_text else 0)
        self.text(c, x0 + 4, y + h / 2, self.fit("  ·  ".join(parts), normal, room), COLORS["text"], normal,
                  anchor="w")
        if right_text:
            self.text(c, x1 - 4, y + h / 2, right_text, COLORS["text"], normal, anchor="e")
        return y + h


class PartyFrames(Floating):
    title = "CLEAR-B Overlay: party"
    position_key = "party_position"
    anchor = (0.0, 0.5)        # left middle
    default = (16, 0)
    kind = "party"

    def __init__(self, overlay):
        super().__init__(overlay)
        self.members = []

    def enabled(self):
        return self.settings()["party_enabled"]

    def has_content(self):
        return bool(self.members)

    def read(self):
        self.members = world.party(self.overlay.client) if self.enabled() else []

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
        """[(status ID, seconds left, on)] of the party buffs to show on `unit`, then (if the
        settings want them) every debuff on it."""
        s = self.settings()
        watch = s["buff_watch_party"]
        shown = [(sid, left, on) for sid, left, on in watched_states(unit.effects or {}, unit.left, watch)
                 if on or shows_off(s, "party", sid)]
        if s["party_debuffs"] and unit.effects:
            watched = {m for sid in watch for m in (BUNDLES[sid].members if sid in BUNDLES else (sid,))}
            shown += [(sid, unit.left.get(sid), True) for sid in unit.effects
                      if sid not in watched and self.app.is_debuff(sid)]
        return shown

    def _unit_h(self, unit, demon):
        width, icon, name, small = self._dims()
        h = name.metrics("linespace") + 2 + 6 + (0 if demon else 4)
        watch = self._shown(unit)
        if watch and unit.effects is not None:
            per_line = max(1, (width - 2 * PAD) // (icon + 6))
            h += -(-len(watch) // per_line) * (icon + 6 + small.metrics("linespace") + 2)
        elif unit.effects is None:
            h += small.metrics("linespace")
        return h + 6

    def size(self):
        width = self._dims()[0]
        return width, PAD + sum(self._unit_h(u, d) for u, d in self._units()) + PAD if self.members else 50

    def paint(self, c, w, h):
        if not self.members:
            return
        width, icon, name_font, small = self._dims()
        c.create_rectangle(0, 0, w - 1, h - 1, fill=COLORS["bg"], outline=COLORS["border"])
        y = PAD
        for unit, demon in self._units():
            x0 = PAD + (10 if demon else 0)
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
            elif self._shown(unit):
                x = x0
                y += 2
                for sid, left, on in self._shown(unit):
                    if x + icon > w - PAD:
                        x, y = x0, y + icon + 6 + small.metrics("linespace") + 2
                    self.icon(c, sid, x, y, icon, left, on, small, glow_below=10)
                    x += icon + 6
                y += icon + 4 + small.metrics("linespace")
            y += 6

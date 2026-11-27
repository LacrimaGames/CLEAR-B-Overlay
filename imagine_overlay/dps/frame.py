"""The DPS meter overlay: the current (or last) fight's DPS, its parts, a DPS curve, the targets
hit, and the best DPS on the main target. Off until switched on (Overlays tab or its gear).

Fights end on their timers (meter.py), on a zone change, once no enemy hit in the fight is
left alive nearby (checked every second, after a short pause in the damage: a boss's adds dying
don't end the boss fight, and a boss that vanishes the moment it dies still ends it), or from
the quick settings ("End fight"). The quick settings also list the last fights; one can be shown
until the next fight starts.

Inside a dungeon (on by default) the whole run is one fight instead: it goes on through the
dungeon's rooms, its clock stops when the boss boxes appear, and it ends on leaving the dungeon.
A boss rush's next room starts the clock again with its first hit. Its DPS is over its time in
combat; the header shows its run time and the dungeon's name (zones.py).
"""
import logging
import time

from .. import world, zones
from ..overlays.floating import COLORS, Floating
from . import ranking
from .history import fight_dps
from .log import DamageLog
from .records import encounter
from .meter import DEMON, HITS, MODE_NAMES, Meter, Parser, short

log = logging.getLogger("dps.frame")
PAD = 8
KILL_CHECK_EVERY = 1.0     # seconds between looks for enemies of the fight still alive
KILL_QUIET = 2.0           # and no hit for this long before "all dead" ends the fight
BOSS_BOXES = 2             # the loot type of the boxes a dungeon's boss leaves


def parse_of(f, at=None):
    """What ranking and the records need of a fight that may still be going on (like a
    history entry, without the parts and the curve)."""
    return {"seconds": f.duration(at, "act"), "elapsed": f.duration(at, "wow"), "total": f.total,
            "you": f.by_source.get("you", 0), "parts": {}, "run": f.run is not None, "place": f.place,
            "target": f.top_target(), "when": round(f.wall)}


def dungeon_of(zone, name=None, entered=None):
    """The dungeon a zone belongs to (all its rooms share it: the zone's area, e.g. 54 for
    Suginami Tunnels' 540101-540109, 109 for Ueno Mirage's floors), or None outside dungeons.
    A dungeon: a room named like one of zones.DUNGEONS (towns, fields and lobbies have lower
    numbers), or the area the game just said you entered (`entered`). While the zone's name
    isn't known yet, any area from zones.DUNGEON_FROM counts."""
    a = zones.area(zone)
    if a is None:
        return None
    if a == entered:
        return a
    if name is None:
        return a if a >= zones.DUNGEON_FROM else None
    return a if zones.is_dungeon(zone, name) else None
PART_COLORS = {HITS: "#5fb0e0", "Technical Attack": "#e2473c", "Pursuit": "#e39b2d", DEMON: "#3fbf6a"}
PART_ORDER = [HITS, "Technical Attack", "Pursuit"]     # left to right in the bar


def your_parts(f):
    """The parts of your own damage (not the demon's), in the bar's order."""
    mine = [p for p in f.parts if p != DEMON]
    return sorted(mine, key=lambda p: (PART_ORDER.index(p) if p in PART_ORDER else len(PART_ORDER), p))


class DpsFrame(Floating):
    title = "CLEAR-B Overlay: DPS meter"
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
        self.kill_fight = None     # the fight the kill check below is following
        self.seen_alive = False    # an enemy of that fight was seen alive (so names match)
        self.checked_at = 0.0
        self.ended_at = None       # when the last fight ended (for hiding after fights)
        self.room_boxes = None     # the boss boxes already in this room when first looked at
        self.entered = None        # (area, name) of the dungeon the game last said you entered
        self.entered_fresh = False # said since the last zone change
        self.boxes_at = 0.0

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
        s = self.settings()
        try:
            zone = client.reads.zone()
        except Exception:
            zone = self.zone
        lines = self.log.new_lines()
        if self.log.entered:                 # 'You have entered "Shibuya Quartz (!)".'
            self.entered = (zones.area(zone), self.log.entered[-1])
            self.entered_fresh = True
            self.log.entered.clear()
        if self.zone is not None and zone != self.zone and self.entered:
            if self.entered_fresh:           # said just before the zone changed: it meant this area
                self.entered = (zones.area(zone), self.entered[1])
            elif zones.area(zone) != self.entered[0]:
                self.entered = None          # left it
            self.entered_fresh = False
        name = self.app.zone_names.of(client.pid, zone)
        entered_area = self.entered[0] if self.entered else None
        run = dungeon_of(zone, name, entered_area) if s["dps_dungeon_runs"] else None
        hits = [h for line in lines for h in self.parser.hits(line)]
        if hits:
            if self.meter.current is None:
                self.viewing = None          # a new fight shows itself
            self.meter.add(hits, now, run)
        fight = self.meter.tick(now)
        if fight:
            self._ended(now, fight)
        f = self.meter.current
        if self.zone is not None and zone != self.zone:
            self.room_boxes = None
            # A run goes on through its dungeon's rooms and ends on leaving it; a plain fight
            # ends on any zone change, if the settings say so.
            if f is not None and (f.run != run if f.run is not None else s["dps_end_on_zone"]):
                self._ended(now, self.meter.end(now))
                f = None
        self.zone = zone
        if f is not None and f.run is not None:
            if not f.place.strip("? "):           # not known yet, or hidden ("???")
                said = self.entered[1] if self.entered and self.entered[0] == f.run else ""
                f.place = said or zones.place(zone, name)
            self._look_for_clear(now, f)
            return                           # a run doesn't end with its enemies
        if f is not None and f is not self.kill_fight:
            self.kill_fight, self.seen_alive = f, False
        # Looked at once a second, and only while it can tell something: until an enemy of the
        # fight was seen alive (so its names match), then only once the hits have stopped.
        if (s["dps_end_on_kill"] and f is not None and now - self.checked_at >= KILL_CHECK_EVERY
                and (not self.seen_alive or now - f.last >= KILL_QUIET)):
            self.checked_at = now
            alive = world.any_alive(client, set(f.targets))
            if alive:
                self.seen_alive = True
            elif alive is False and self.seen_alive:
                log.debug("no enemy of the fight left alive nearby (%s): fight over", ", ".join(f.targets))
                self._ended(now, self.meter.end())

    def _look_for_clear(self, now, f):
        """Once a second: boss boxes that weren't in this room when we first looked mean the
        dungeon (or a boss rush's room) is cleared, and the run's clock stops."""
        if f.cleared is not None or now - self.boxes_at < KILL_CHECK_EVERY:
            return
        self.boxes_at = now
        try:
            boxes = self.overlay.client.reads.loot_boxes() or []
        except Exception as e:
            log.debug("loot box read failed: %s", e)
            return
        ids = {b.get("entityID") for b in boxes if b.get("lootType") == BOSS_BOXES}
        if self.room_boxes is None:
            self.room_boxes = ids            # what was here already (a room cleared before)
        elif ids - self.room_boxes:
            log.debug("boss boxes appeared in zone %s: run cleared", self.zone)
            f.clear(now)

    def _ended(self, now, fight):
        self.ended_at = now
        self.app.save_settings()             # a new best DPS may have been noted
        if fight is not None:
            self.app.fight_ended(self.overlay.client.name, fight)

    def end_fight(self):
        fight = self.meter.end()
        if fight:
            self._ended(time.monotonic(), fight)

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
        _, included = self.meter.how()
        parts = your_parts(f)
        demon = f.by_source.get("demon", 0) > 0
        in_bar = parts + ([DEMON] if included and demon else [])
        if in_bar:
            out.append(("stack", in_bar))
            out += [("legend", part) for part in in_bar]
        if demon and not included:
            out.append(("demon", None))          # the demon on its own line, with its own DPS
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
                   "wait": line + 4, "stack": line + 8, "legend": small.metrics("linespace") + 2,
                   "demon": line + 6,
                   "curve": line * 2 + 10,
                   "target": small.metrics("linespace") + 2, "foot": small.metrics("linespace") + 6}
        return width, PAD * 2 + sum(heights[k] for k, _ in lines)

    def paint(self, c, w, h):
        width, big, normal, bold, small = self._dims()
        c.create_rectangle(0, 0, w - 1, h - 1, fill=COLORS["bg"], outline=COLORS["border"])
        f = self.fight()
        now = time.monotonic()
        live = f is not None and f is self.meter.current
        mode, included = self.meter.how()
        at = now if live else None
        y = PAD
        line = normal.metrics("linespace")
        for kind, data in self._lines(f):
            if kind == "head":
                lh = big.metrics("linespace")
                # Separate, and only the demon has done damage: its DPS is the one to show
                demon_only = f is not None and not included and not f.by_source.get("you") \
                    and f.by_source.get("demon", 0) > 0
                if f is None:
                    head, color = "– DPS", COLORS["text"]
                elif demon_only:
                    head = f"{short(f.by_source['demon'] / f.duration(at, mode))} DPS (demon)"
                    color = PART_COLORS[DEMON]
                else:
                    head, color = f"{short(f.dps(at, mode, included))} DPS", COLORS["text"]
                c.create_text(PAD, y + lh / 2, text=head, anchor="w", fill=color, font=big)
                if f:
                    run = f.run is not None
                    # a run: its time by the clock and the dungeon ("2:48 Shibuya (!) cleared")
                    secs = int(f.run_time(at) if run else f.duration(at, mode))
                    if live:
                        state = "" if not run else ("  cleared" if f.cleared is not None else "")
                    else:
                        state = "  shown" if f is self.viewing else ("  last run" if run else "  last fight")
                    how = (zones.short(f.place) or "Dungeon") if run else MODE_NAMES.get(mode, mode)
                    c.create_text(w - PAD, y + lh / 2,
                                  text=f"{secs // 60}:{secs % 60:02d} {how}{state}", anchor="e",
                                  fill=COLORS["ok"] if live and f.cleared is None else COLORS["head"], font=bold)
                else:
                    c.create_text(w - PAD, y + lh / 2, text=MODE_NAMES.get(mode, mode), anchor="e",
                                  fill=COLORS["head"], font=bold)
                y += lh + 2
            elif kind == "sub":
                lh = small.metrics("linespace")
                if f:
                    big_hit, part = f.biggest
                    if included or not f.by_source.get("demon"):
                        total = f"Total {short(f.damage(included))}"
                    else:
                        total = f"You {short(f.by_source.get('you', 0))}  ·  Demon {short(f.by_source['demon'])}"
                    text = f"{total}  ·  {f.hits} hits  ·  Max {short(big_hit)} ({part})"
                    if f.run is not None:            # the time its DPS is over
                        fought = int(f.duration(at, mode))
                        text = f"In combat {fought // 60}:{fought % 60:02d} {MODE_NAMES.get(mode, mode)}  ·  {text}"
                    c.create_text(PAD, y + lh / 2, text=self.fit(text, small, w - 2 * PAD), anchor="w",
                                  fill=COLORS["head"], font=small)
                y += lh + 4
            elif kind == "wait":
                c.create_text(PAD, y, text="Waiting for damage.",
                              anchor="nw", fill=COLORS["faint"], font=small, justify="left")
                y += line + 4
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
                who = "You + demon" if DEMON in data else "You"
                self.text(c, PAD + 4, y + line / 2 + 3, f"{who}  {short(mine)}", COLORS["text"], bold, anchor="w")
                y += line + 8
            elif kind == "legend":
                part = data
                amount = f.parts[part]
                lh = small.metrics("linespace")
                shown = f.damage(included) or 1
                share = amount / shown
                c.create_rectangle(PAD, y + lh / 2 - 4, PAD + 8, y + lh / 2 + 4,
                                   fill=PART_COLORS.get(part, COLORS["ok"]), outline="")
                c.create_text(PAD + 14, y + lh / 2, text=part, anchor="w", fill=COLORS["text"], font=small)
                c.create_text(w - PAD, y + lh / 2, text=f"{short(amount)}  {share * 100:.0f}%", anchor="e",
                              fill=COLORS["head"], font=small)
                y += lh + 2
            elif kind == "demon":
                amount = f.by_source.get("demon", 0)
                c.create_rectangle(PAD, y + line / 2 - 4, PAD + 8, y + line / 2 + 4, fill=PART_COLORS[DEMON],
                                   outline="")
                c.create_text(PAD + 14, y + line / 2, text="Demon", anchor="w", fill=COLORS["text"], font=bold)
                demon_dps = amount / f.duration(at, mode)
                c.create_text(w - PAD, y + line / 2, text=f"{short(amount)}  ·  {short(demon_dps)} DPS", anchor="e",
                              fill=COLORS["text"], font=bold)
                y += line + 6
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
                entry = parse_of(f, at)
                x = PAD
                r = ranking.rank(entry, mode, included)
                if r:                                # its rank against the shared parses, in its colour
                    text = f"Rank {ranking.label(r)}"
                    c.create_text(x, y + 4 + lh / 2, text=text, anchor="w", fill=r[1], font=bold)
                    x += bold.measure(text) + 8
                top = self.app.dps_records.top(self.overlay.client.name, encounter(entry), mode, included)
                best = fight_dps(top[0], mode, included) if top else None
                text = (f"Your best {short(best)}  ·  " if best else "") + \
                    f"Session {short(self.meter.session_dps(now))} DPS"
                c.create_text(x, y + 4 + lh / 2, text=self.fit(text, small, w - PAD - x), anchor="w",
                              fill=COLORS["faint"], font=small)
                y += lh + 6

    def _curve(self, c, f, x, y, w, h, font):
        """Damage per second over the fight: one line for you and your demon together (demon
        included), or one each (separate), each only when it isn't all 0."""
        c.create_rectangle(x, y, x + w, y + h, fill=COLORS["bar_bg"], outline="")
        _, included = self.meter.how()
        length = f.length()
        if included:
            lines = [(f.curve(until=length), PART_COLORS[HITS])]
        else:
            lines = [(f.curve(src, until=length), color)
                     for src, color in (("you", PART_COLORS[HITS]), ("demon", PART_COLORS[DEMON]))
                     if f.by_source.get(src, 0) > 0]
        lines = [(pts, color) for pts, color in lines if len(pts) >= 2 and max(pts) > 0]
        if not lines:
            return
        top = max(max(pts) for pts, _ in lines)
        most = max(int(w / 2), 2)            # a long dungeon run: no more points than the width shows
        for pts, color in lines:
            if len(pts) > most:
                k = len(pts) / most
                pts = [max(pts[int(i * k):int((i + 1) * k)] or [0]) for i in range(most)]
            step = w / (len(pts) - 1)
            coords = []
            for i, v in enumerate(pts):
                coords += [x + i * step, y + h - 2 - (h - 4) * v / top]
            c.create_line(*coords, fill=color, width=2, smooth=True)
        c.create_text(x + w - 3, y + 2, text=f"peak {short(top)}/s", anchor="ne", fill=COLORS["faint"], font=font)

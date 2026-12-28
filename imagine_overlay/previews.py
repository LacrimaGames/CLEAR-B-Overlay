"""The Overlays tab's previews: each overlay as it would look in the game with the settings shown.

Made-up buffs and enemies, drawn by the overlays' own code (BuffOverlay.draw, Floating.render),
so a preview is exactly what the game window would show. Every overlay shows an example of each
state: a buff running, one running low (orange), one about to end (red, blinking), one off that
is a reminder and one off that isn't (so each "that are off" setting shows its difference), and
one without a timer. The shown character's watched buffs are used, topped up with examples
where it watches fewer (from the Enhancement class's lists), on a copy of its settings that is
never saved. Also a target with affinities and a cast, two party members with demons, a bag filling
up, supplies running low and a death.
Timers run, so the blinking and the cast bar move as in the game; hovering over an icon shows
its tooltip. Nothing is read from the game, and nothing is learned from these numbers.
"""
import copy
import time
import types

from . import affinities as AF, enemy_casts as E
from .buffs import status as B
from .buffs.overlay import BuffOverlay, arrange, short_levels, shown_watch
from .buffs import presets as P
from .buffs.presets import BUNDLES
from .overlays.floating import COLORS
from . import death_recap as DR, game_clock as GC
from .overlays import bag_badge as BB, clock as CL
from .overlays.tooltip import Tooltip, describe, enabled as tooltips_on, hit_at
from .party_list import Row as GameRow
from .world import Unit

SCENE = "#1d2630"                  # the "game" behind a preview
EVERY_MS = 250                     # previews redraw this often while shown (blinking shows)
EXAMPLES = 8                       # watched entries a preview tops up to: one of each state
# The made-up states, by place in a watched list: running, running low (orange), about to end
# (red), off (a reminder), no timer, running, off (not a reminder), short (for the bar).
REMINDER_AT, NOT_REMINDER_AT = 3, 6
KINDS = ("list", "bar", "target", "party", "bag", "recap")
# Supplies running low, for a character with none listed: (item, name, wanted, in the bag)
SUPPLIES = ((339, "Repair Kit", 10, 3), (101, "Balm of Life", 20, 12), (105, "Revival Orb", 5, 1))
# The made-up target's affinities: reflects Ice, weak to Fire and Expel.
AFFINITIES = (AF.Affinity(7, 0, 1002), AF.Affinity(6, -50, 0), AF.Affinity(11, -25, 0))
OFF = {"list": "The Buff List is disabled. Enable My List of Buffs to show it.", "bar": "The Rotation Bar is disabled.",
       "target": "The Target overlay is disabled.", "party": ("The Party overlay is disabled. Enable Party Overlay to "
                                                         "show it."),
       "recap": "The Death Recap is disabled."}
EMPTY = {"list": "No buffs are being tracked. Select buffs under Overlays → Buffs → Choose Buffs.",
         "bar": "No buffs are assigned to the Rotation Bar. Short-duration buffs and buffs assigned to the bar "
                "under Where in Choose Buffs will appear here.",
         "target": "Nothing to show.", "party": ("No party buffs are being tracked. Select buffs under Party in "
                                                 "Choose Buffs.")}


class _Durations:
    """A buff's full duration for a preview: 30 minutes, so every made-up time fits in it.
    Learns nothing."""

    def __init__(self, real):
        self.real = real

    def observe(self, *args):
        pass

    def full(self, sid):
        return 1800


def _shown(s, who):
    """A watched list without the entries ticked off (only "you" and "partner" have those)."""
    hidden = s.get(f"buff_hidden_{who}", [])
    return [sid for sid in s[f"buff_watch_{who}"] if sid not in hidden]


def _effect_of(sid):
    """The status that stands for watched entry `sid` (a bundle's first member)."""
    return min(BUNDLES[sid].members) if sid in BUNDLES else sid


def made_up_times(watch, s, elapsed=0.0, critical=None):
    """({status: stacks}, {status: seconds left or None}) for watched entries `watch`, in a
    pattern that shows every state: running, running low, about to end, off, without a timer,
    short (for the rotation bar)."""
    warn = max(30, s["buff_warn_minutes"] * 60 - 20)
    critical = critical or max(1, s["buff_critical_seconds"] - 2)
    short = max(5, min(25, s.get("bar_max_seconds", 30) - 5))
    tick = elapsed % 20
    pattern = [1500, warn, critical, "off", None, 2400, "off", short]
    effects, left = {}, {}
    for i, sid in enumerate(watch):
        kind = pattern[i % len(pattern)]
        if kind == "off":
            continue
        member = _effect_of(sid)
        effects[member] = 1
        if kind is None:
            left[member] = None
        elif kind == critical:
            left[member] = max(0.5, kind - (elapsed % max(2, kind)))
        else:
            left[member] = max(1, kind - tick)
    return effects, left


class _At:
    """Canvas `c`, with everything drawn `y` lower: several overlays on one preview."""

    def __init__(self, c, y):
        self.c, self.y = c, y

    def __getattr__(self, name):
        real = getattr(self.c, name)
        if not name.startswith("create_"):
            return real
        return lambda *xy, **kw: real(*(v + self.y if i % 2 else v for i, v in enumerate(xy)), **kw)


class Previews:
    """One made-up client's overlays, drawn into the Overlays tab's preview canvases."""

    def __init__(self, app):
        self.app = app
        self.started = time.monotonic()
        self.client = types.SimpleNamespace(name=None, pid=0, hwnd=0, label=lambda: self.client.name or "Hero",
                                            status_table=lambda: self.app.status_table())
        self.overlay = None

    def _overlay(self):
        if self.overlay is None:            # a real BuffOverlay, never shown: only drawn from
            self.overlay = BuffOverlay(self.app, self.client)
            self.overlay.target.found_affinities = lambda: list(AFFINITIES)
            self.overlay.settings = lambda: self.shown_settings
            self.tooltip = Tooltip(self.app, "CLEAR-B Overlay: preview")
        self.client.name = self.app.current
        return self.overlay

    def settings_for(self, kind):
        """A copy of the shown character's settings (never saved) with examples of every state
        for preview `kind`."""
        s = copy.deepcopy(self.app.char_settings(self.app.current))
        examples = P.preset_watch(["enhancement"], [])
        place = s["buff_place"]
        for who in ("you", "partner", "party", "target"):
            watch = s[f"buff_watch_{who}"]
            for sid in examples.get(who, []) + examples["you"] + examples["party"]:
                if len(_shown(s, who)) >= EXAMPLES:
                    break
                if sid not in watch:
                    watch.append(sid)
            shown = _shown(s, who)
            if len(shown) > REMINDER_AT and shown[REMINDER_AT] not in s["buff_show_off"]:
                s["buff_show_off"].append(shown[REMINDER_AT])
            if len(shown) > NOT_REMINDER_AT and shown[NOT_REMINDER_AT] in s["buff_show_off"]:
                s["buff_show_off"].remove(shown[NOT_REMINDER_AT])
            if who in ("you", "partner"):       # the examples go where this preview shows them
                for sid in shown[:NOT_REMINDER_AT + 1]:
                    if kind == "bar" and sid != shown[4]:            # (no timer: not for the bar)
                        place[str(sid)] = "bar" if place.get(str(sid)) != "both" else "both"
                    elif kind == "list":
                        place[str(sid)] = "list" if place.get(str(sid)) != "both" else "both"
        return s

    def hover(self, kind, x, y):
        """The tooltip of what is under (x, y) in preview `kind`, or none."""
        if self.overlay is None or kind in ("clock", "bag", "recap") or not tooltips_on(self.app):
            return self.unhover()
        hits = self.overlay.hits if kind == "list" else \
            {"bar": self.overlay.bar, "target": self.overlay.target, "party": self.overlay.party}[kind].hits
        hit = hit_at(hits, x, y)
        if hit is None:
            return self.unhover()
        self.tooltip.show(describe(self.app, hit[4], hit[5]))

    def unhover(self):
        if self.overlay is not None:
            self.tooltip.hide()

    def _rows(self, s, key, elapsed, critical=None):
        watch = shown_watch(s, key)
        effects, left = made_up_times(watch, s, elapsed, critical)
        tracker = B.Tracker(_Durations(self.app.durations))
        rows, _ = tracker.update(effects, left, watch, self.app.status_table(),
                                 s["buff_warn_minutes"] * 60, s["buff_critical_seconds"], short_levels(s))
        return rows

    def _fill(self, ov, s, elapsed, kind=None):
        keyed = []
        last = 2.5 if kind == "bar" else None       # the bar blinks only in a buff's last seconds
        keyed.append(("you", self._rows(s, "you", elapsed, last)))
        if s["buffs_partner"] and shown_watch(s, "partner"):
            keyed.append(("partner", self._rows(s, "partner", elapsed, last)))
        ov.sections, ov.bar.rows = arrange(s, self.client.label(), keyed)
        ov.bar.skill_items = self._cooldowns(s, elapsed) if kind == "bar" else []
        ov.switches = self._switches() if s.get("list_switches", True) else []
        # the target: its watched effects on it (all but one), a few seconds into a cast at you
        effects, left = made_up_times(s["buff_watch_target"], s, elapsed)
        ov.target.unit = Unit(1, "Jack Frost", hp=3400, max_hp=5000, effects=effects,
                              left={sid: v for sid, v in left.items() if v is not None}, demon_type=0)
        cycle = 3.0
        ov.target.cast = E.Cast(E.Skill(1, "Bufudyne", "Ice", 150),
                                time.monotonic() - (elapsed % (cycle + 1)), cycle, False, True, 820) \
            if s["target_casts"] else None
        # the party: two members with demons, the party buffs on them (one missing on the second)
        watch = s["buff_watch_party"]
        first, left1 = made_up_times(watch, s, elapsed)
        second, left2 = made_up_times(watch[1:], s, elapsed)
        ally = Unit(2, "Ally", hp=3226, max_hp=3226, mp=808, max_mp=808, effects=first, left=left1,
                    demon=Unit(3, "Cerberus", hp=4100, max_hp=5200, **dict(zip(("effects", "left"), made_up_times(watch[2:], s, elapsed)))))
        friend = Unit(4, "Friend", hp=610, max_hp=2400, mp=300, max_mp=500, effects=second, left=left2,
                      demon=Unit(5, "Pixie", hp=900, max_hp=1000, **dict(zip(("effects", "left"), made_up_times(watch[3:], s, elapsed)))))
        debuffs = self._debuffs()          # (shown if Highlight debuffs on party members is on)
        for unit, some in ((ally, debuffs[:2]), (friend, debuffs[2:3])):
            for i, sid in enumerate(some):
                unit.effects[sid] = 1
                unit.left[sid] = max(1, 40 - i * 25 - elapsed % 20)
        ov.party.members = [ally, friend]
        strip = ov.party._strip_h() * (2 if ov.party._debuffs(ally) else 1)   # room for the debuffs' line
        ov.party.rows = [(GameRow("Ally", (0, 0, 162, 37), (0, 2, 37, 37)), ally),
                         (GameRow("Friend", (0, 37 + strip + 8, 162, 37), (0, 39 + strip + 8, 37, 37)), friend)]

    def _cooldowns(self, s, elapsed):
        """The skill row: the tracked skills (or examples), one ready, one cooling, one nearly done."""
        if not s.get("cooldown_enabled", True):
            return []
        names = getattr(getattr(self.app, "cooldowns", None), "names", {}) or {}
        tracked = [(n, *names.get(n, (f"Skill {n}", 0))) for n in (s.get("cooldown_skills") or [])]
        icons = sorted(getattr(getattr(self.app, "icons", None), "skill_files", {}) or {})[10:13] or [0, 0, 0]
        examples = tracked or [(i + 1, name, icon) for i, (name, icon) in
                               enumerate(zip(("Gambler's Ruin", "Tetrakarn", "Concentrate"), icons))]
        states = [(0.0, 90.0), (90.0 - elapsed % 60, 90.0), (max(0.1, 3.0 - elapsed % 3), 30.0)]
        return [(n, name, icon, *states[i % len(states)], ("Tracked skill: the countdown shows when it will be "
                                                           "ready again."))
                for i, (n, name, icon) in enumerate(examples[:6])]

    def _debuffs(self):
        """A few debuffs from the game's status table (Poison, Panic, ...), for the party."""
        try:
            table = self.app.status_table()
            return sorted(sid for sid in table if self.app.is_debuff(sid))[:3]
        except Exception:
            return []

    def _switches(self):
        """Made-up switch skills that are on: (number, name, about, icon)."""
        icons = sorted(getattr(getattr(self.app, "icons", None), "skill_files", {}) or {})[:3] or [0, 0, 0]
        names = ("Radiant Hands", "Lord of Armor", "Fire Bullet")
        return [(i + 1, name, "Switch skill: remains active until you switch it off.", icon)
                for i, (name, icon) in enumerate(zip(names, icons))]

    def _say(self, c, text):
        c.delete("all")
        c.configure(width=300, height=70)
        c.create_text(150, 35, text=text, width=280, fill=COLORS["head"], font=("Segoe UI", 9))
        c.finish()

    def draw(self, kind, c):
        """Draw overlay `kind` (KINDS, "clock") into canvas `c`."""
        c.delete("mock")
        if not self.app.current:
            return self._say(c, "Select a character on the left.")
        if kind == "clock":
            return self._clocks(c)
        ov = self._overlay()
        self.shown_settings = s = self.settings_for(kind)
        ov.unlocked = False
        if kind == "bag":
            return self._badges(c, ov, s)
        if kind == "recap":
            self.client.death_recorder = types.SimpleNamespace(recap=self._death())
            self._fit(s, "recap_width", "recap_text", getattr(c, "room", int)())
            return ov.recap.render(c) if ov.recap.enabled() else self._say(c, OFF[kind])
        self._fill(ov, s, time.monotonic() - self.started, kind)
        frame = {"bar": ov.bar, "target": ov.target, "party": ov.party}.get(kind)
        if kind == "list":
            if not s["list_enabled"]:
                return self._say(c, OFF[kind])
            if not any(rows for _, _, rows in ov.sections):
                return self._say(c, EMPTY[kind])
            ov.draw(c)
            return
        if not frame.enabled():
            return self._say(c, OFF[kind])
        if not frame.has_content():
            return self._say(c, EMPTY[kind])
        frame.render(c)
        if kind == "party" and frame.beside():
            self._game_rows(c, frame)

    @staticmethod
    def _fit(s, width, text, room):
        """In settings `s` (a preview's copy), an overlay wider than the `room` its card has: as wide as
        that, its text smaller to match."""
        if 100 < room < s[width]:
            s[text] = min(s[text], max(7, round(s[text] * room / s[width])))
            s[width] = room

    # ---- the bag space badge in its three states, and the supplies' badge

    def _badges(self, c, ov, s):
        size = s.get("bag_size") or BB.BAG_SLOTS
        warn = min(s["bag_warn"], size - 1)
        states = [("Enough space", max(warn + 1, size // 3))] + ([("Almost full", warn)] if warn else []) + \
            [("Full", 0)]
        c.delete("all")
        y, right = 0, 160

        def line(text, color="faint"):
            nonlocal y
            c.create_text(0, y + 8, text=text, anchor="w", fill=COLORS[color], font=("Segoe UI", 9))
            y += 20

        def badge(part):
            nonlocal y, right
            w, h = part.size()
            at = _At(c, y)
            part.paint(at, w, h)
            part.paint_buttons(at, w)
            y, right = y + h + 12, max(right, w)
        if s["bag_enabled"]:
            for text, free in states:
                ov.bag.used = size - free
                line(text)
                badge(ov.bag)
        else:
            line("The Bag Space badge is turned off.", "low")
        if s["supplies_badge"]:
            line("Supplies running low")
            mine = [(e, e["want"] // 3) for e in s["supplies"] if e.get("want")][:4]
            ov.supplies.short = mine or [({"item": item, "name": name, "want": want}, n)
                                         for item, name, want, n in SUPPLIES]
            badge(ov.supplies)
        else:
            line("The supplies badge is disabled.", "low")
        c.configure(width=max(right, 220) + 2, height=y)
        c.finish()

    @staticmethod
    def _death():
        """A made-up death (death_recap.Recap)."""
        at = time.monotonic()
        lines = [DR.Line(at - 4.6, "hit", 812, 2414, "Titania", "Bufudyne", "Ice"),
                 DR.Line(at - 3.1, "heal", 640, 3054),
                 DR.Line(at - 1.8, "hit", 1105, 1949, "Baphomet", "Mudoon", "Death"),
                 DR.Line(at, "hit", 2380, 0, "Baphomet", "Megidolaon", "Almighty")]
        return DR.Recap(at, lines, 3226, 640.0)

    # ---- the clock's three looks, each on a stand-in for the game's compass

    COMPASS, CLOCK_GAP = (156, 112), 14       # a stand-in's size (the game's is 156 x 175), and between two

    def clock_at(self, x, y):
        """The style at (x, y) of the clock's preview, or None."""
        for style, (left, top, right, bottom) in self.__dict__.get("clock_spots", {}).items():
            if left <= x < right and top <= y < bottom:
                return style
        return None

    def _clocks(self, c):
        s = self.settings_for("clock")
        now, font = GC.expected(), self._overlay().bar.font
        w, h = self.COMPASS
        sizes = {style: CL.size_of(style, s["clock_text"], w, font) for style in CL.STYLES}
        wide = max(w, *(cw for style, (cw, _) in sizes.items() if style != "title"))
        cell_w, y, self.clock_spots = wide + 16, 1, {}
        c.delete("all")
        for style in CL.STYLES:                    # (one under the other)
            x, (cw, ch) = 1, sizes[style]
            bottom = y + 10 + h + (0 if style == "title" else CL.GAP + ch) + 10
            on = s["clock_enabled"] and s["clock_style"] == style
            c.create_rectangle(x, y, x + cell_w, bottom, outline=COLORS["ok"] if on else COLORS["border"],
                               width=2 if on else 1)
            self.clock_spots[style] = (x, y, x + cell_w, bottom)
            left, top = x + 8 + wide - w, y + 10
            self._compass(c, left, top, now)
            if style == "title":
                CL.draw(c, style, now, cw, ch, s["clock_text"], font, left + CL.TITLE[0], top + CL.TITLE[1])
            else:
                CL.draw(c, style, now, cw, ch, s["clock_text"], font, x + 8 + wide - cw, top + h + CL.GAP)
            y = bottom + self.CLOCK_GAP
        right = max(r for _, _, r, _ in self.clock_spots.values())
        low = max(b for *_, b in self.clock_spots.values())
        if not s["clock_enabled"]:
            c.create_text(0, low + 14, text="The clock is disabled.", anchor="w", fill=COLORS["low"],
                          font=("Segoe UI", 9))
            low += 24
        c.configure(width=right + 2, height=low + 2)
        c.finish()

    def _compass(self, c, x, y, now):
        """A stand-in for the game's compass window: its title bar, and a round map."""
        w, h = self.COMPASS
        c.create_rectangle(x, y, x + w, y + h, fill="#22282c", outline="")
        c.create_rectangle(x, y, x + w, y + 17, fill="#1c4562", outline="")
        c.create_text(x + 8, y + 9, text=GC.short_phase(now.phase).upper() + " MOON", anchor="w", fill="#dff4f4",
                      font=("Segoe UI", 8))
        c.create_text(x + 122, y + 9, text=now.game_time(), fill="#dff4f4", font=("Segoe UI", 8))
        c.create_rectangle(x + 142, y + 3, x + 153, y + 14, fill="#12405f", outline="#c9d6dd")
        cx, cy, r = x + w / 2, y + 17 + (h - 17) / 2, (h - 17) / 2 - 5
        c.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#31424a", outline="#a9b8bd", width=2)
        c.create_polygon(cx, cy - 7, cx + 5, cy + 6, cx, cy + 3, cx - 5, cy + 6, fill="#5fd08a", outline="")
        c.create_text(cx, cy - r + 9, text="N", fill="#dff4f4", font=("Segoe UI", 7, "bold"))

    def _game_rows(self, c, frame):
        """Stand-ins for the game's own party list rows, under the strips (and Focus on HP)."""
        for row, member in frame.rows:
            x, y, w, h = row.rect
            t = ("mock",)
            c.create_rectangle(x, y, x + w - 1, y + h - 1, fill="#1b2a3a", outline="#4a6a8a", tags=t)
            c.create_rectangle(x + 2, y + 2, x + 34, y + 34, fill="#5a3040", outline="#2a4a9a", tags=t)
            c.create_text(x + 40, y + 8, text=member.name, anchor="w", fill="#ffffff", font=("Segoe UI", 8, "bold"),
                          tags=t)
            c.create_rectangle(x + 40, y + 17, x + w - 4, y + 25, fill="#7a9a10", outline="", tags=t)
            c.create_text(x + 100, y + 21, text=f"{member.hp}/{member.max_hp}", fill="#ffffff",
                          font=("Segoe UI", 6), tags=t)
            c.create_rectangle(x + 40, y + 27, x + w - 4, y + 34, fill="#1a9ac0", outline="", tags=t)
        c.tag_lower("mock")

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
import math
import time
import types

from . import affinities as AF, enemy_casts as E
from .buffs import status as B
from .buffs.overlay import BuffOverlay, arrange, short_levels, shown_watch
from .buffs import presets as P
from .buffs.presets import BUNDLES
from .overlays.floating import COLORS, HEAD_H
from . import death_recap as DR, elements as EL, game_clock as GC, plugins as PG, reach as RE, rooms as RM
from .guides import steps as ST
from .overlays import bag_badge as BB, clock as CL, marker as MK, skill_range as SR
from .overlays.tooltip import Tooltip, describe, enabled as tooltips_on, hit_at
from .party_list import Row as GameRow
from .storage import asset
from .world import Unit

SCENE = "#1d2630"                  # the "game" behind a preview
EVERY_MS = 250                     # previews redraw this often while shown (blinking shows)
EXAMPLES = 8                       # watched entries a preview tops up to: one of each state
# The made-up states, by place in a watched list: running, running low (orange), about to end
# (red), off (a reminder), no timer, running, off (not a reminder), short (for the bar).
REMINDER_AT, NOT_REMINDER_AT = 3, 6
KINDS = ("list", "bar", "target", "party", "enemies", "bag", "recap")
# The marker's: a painted crowd (assets/marker), with the sample target's feet, the top of its head and
# half its width there; and a place the target isn't in.
CROWD, AWAY = (300, 236), (300, 110)
SAMPLE = {"x": 150, "feet": 217, "top": 84, "half": 62, "deep": 16}
SAMPLE_INFO = MK.Info("Oni", 15500, 25000, "↔ 412")
# Skill Range's: sample skills' ranges, the distances the target goes through, and seconds at each
RANGES, DISTANCES, STAY = (35, 40, 50, 55, 60, 80, 110, 150), (420, 760, 1240), 4
# ... its demon's: how much closer it stands than you, and its skills' ranges (None: a passive skill)
DEMON_AHEAD, DEMON_SIZE, DEMON_RANGES = 220, 12, (50, 30, 40, 55, None, None, None, None)
# Skill Colours': how a target reacts, and what that means
REACTIONS = ((EL.WEAK, "Weak: the target takes more damage."), (None, "No colour: the target takes normal damage."),
             (EL.RESIST, "Resist: the target takes less damage."), (EL.NULL, "Null: the skill does no damage."),
             (EL.ABSORB, "Absorb: the skill heals the target."), (EL.REFLECT, "Reflect: the damage comes back to you."))
# The rows of skills at the sample target: (how much closer you have to be, how it reacts); and the ground under it
AT_THE_TARGET = (((None, EL.RESIST), (130, EL.RESIST), (30, EL.REFLECT), (None, None)), ((40, EL.WEAK), (240, None)))
GROUND = ("#454d64", "#404860", "#3b4359", "#363e53", "#32394d", "#2d3447", "#293041", "#252b3b")
# Supplies running low, for a character with none listed: (item, name, wanted, in the bag)
SUPPLIES = ((339, "Repair Kit", 10, 3), (101, "Balm of Life", 20, 12), (105, "Revival Orb", 5, 1))
# The made-up target's affinities: reflects Ice, weak to Fire and Expel.
AFFINITIES = (AF.Affinity(7, 0, 1002), AF.Affinity(6, -50, 0), AF.Affinity(11, -25, 0))
OFF = {"list": "The Buff List is turned off. Select Show my buffs to show it.", "bar": "The Rotation Bar is "
                                                                                        "turned off.",
       "target": "The Target Overlay is turned off.", "party": ("The Party Overlay is turned off. Select Enable "
                                                              "the Party Overlay to show it."),
       "recap": "The Death Recap is turned off."}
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
        if self.overlay is None or kind not in ("list", "bar", "target", "party") or not tooltips_on(self.app):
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
        """Draw overlay `kind` (KINDS, "clock", "marker", "enemies") into canvas `c`, as its settings are now:
        of a setting with several looks, the one in use."""
        c.delete("mock")
        if not self.app.current:
            return self._say(c, "Select a character on the left.")
        if kind == "clock":
            return self._clock(c)
        if kind == "marker":
            return self._marker(c)
        ov = self._overlay()
        self.shown_settings = s = self.settings_for(kind)
        ov.unlocked = False
        if kind == "enemies":
            return self._rooms(c, ov, s)
        if kind == "skill_range":
            return self._ranges(c, ov, s)
        if kind == "skill_colours":
            return self._colours(c, ov, s)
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

    # ---- the enemies left in a room: the count at different moments, the room's map, and the arrow

    @staticmethod
    def sample_room(waves, left, optional=False):
        """rooms.Here in a made-up fight in Home II's arena (its map and texts are the real ones): in its last
        wave of `waves`, with `left` enemies left; and its rooms.State."""
        guide = ST.guide("Home II Ichigaya Ruins Route")
        rooms = RM.Rooms(None)
        rooms.me, rooms.heading = (1235.0, 285.0), -0.5
        if guide is None:                        # (its files missing: a room without a map)
            rooms.me = (60.0, 40.0)
        else:
            rooms.guide, rooms.floor, rooms.way = guide, "hub", guide.ways[-1]
        x0, y0 = (1200.0, 260.0) if guide is not None else (0.0, 0.0)
        spots = [(x0 + 78 * math.cos(n * 2.4) * (0.4 + n / 30), y0 + 78 * math.sin(n * 2.4) * (0.4 + n / 30))
                 for n in range(20)]
        for wave in range(waves):
            foes = {}
            for n, (x, y) in enumerate(spots):
                foe = foes[wave * 100 + n] = RM.Foe("Slime", x, y, wave * 100 + n)
                foe.hp = foe.max_hp = 100
            rooms.feed({e: (f, False) for e, f in foes.items()}, wave * 10.0)
            for foe in list(foes.values())[:len(spots) - (left if wave == waves - 1 else 0)]:
                foe.hp = 0
            rooms.at = wave * 10.0 + 1
            rooms.feed({e: (f, False) for e, f in foes.items()}, rooms.at)
        state = rooms.state()
        if state is not None and optional:
            state.optional, state.foes = True, [(f, True) for f, _ in state.foes]
        return types.SimpleNamespace(rooms=rooms, state=state)

    @staticmethod
    def sample_run(waves=2, left=8):
        """rooms.Here in a made-up run of Home II (the real maps, steps and texts): in the arena, everything
        before it beaten. None without its files."""
        here = Previews.sample_room(waves, left)
        guide = here.rooms.guide
        if guide is None:
            return None
        run = here.follower = ST.Follower(guide, "Home II Ichigaya Ruins Route")
        run.floor = "hub"
        for step in run.way.steps[:next((i for i, s in enumerate(run.way.steps) if "hub_waves" in s.packs), 0)]:
            if not step.optional:
                run.beaten.update(step.packs)
        run.fought = run.beaten | {"hub_waves"}
        run.feed(*here.rooms.me, {k: True for k in run.beaten})
        return here

    def _rooms(self, c, ov, s):
        c.delete("all")
        y, right = 0, 220

        def line(text, color="faint"):
            nonlocal y
            c.create_text(0, y + 8, text=text, anchor="w", fill=COLORS[color], font=("Segoe UI", 9))
            y += 20

        def part(of, here):
            nonlocal y, right
            self.client._here = here
            w, h = of.size()
            head = _At(c, y)
            c.create_rectangle(0, y, w - 1, y + HEAD_H, fill=COLORS["bg"], outline=COLORS["border"])
            of.paint_head(head, w, False)
            of.zones = {}
            of.paint_buttons(head, w)
            of.paint(_At(c, y + HEAD_H), w, h)
            y, right = y + HEAD_H + h + 12, max(right, w)
        kept = self.__dict__.setdefault("rooms_shown", {})
        for key, sample in (("last", (4, 1)), ("wave", (2, 11)), ("optional", (4, 5, True)), ("clear", (4, 0))):
            if key not in kept:
                kept[key] = self.sample_room(*sample)
        ov.room_map.wait = True                  # (its picture now, not once it is drawn)
        if s["enemies_left_enabled"]:
            for text, key in (("One enemy left in the last wave", "last"), ("More waves to come", "wave"),
                              ("Optional enemies", "optional"), ("Room cleared", "clear")):
                line(text)
                part(ov.enemies_left, kept[key])
        else:
            line("The number of enemies left is turned off.", "low")
        if s["room_map_enabled"]:
            line("Room Map")
            self._fit(s, "room_map_width", "enemies_left_text", getattr(c, "room", int)())
            part(ov.room_map, kept["wave"])
        else:
            line("The Room Map is turned off.", "low")
        if s["room_arrow_enabled"]:
            line("Arrow to an enemy out of view")
            k, info = ov.room_arrow.scale(s), MK.Info("Slime", 100, 100, "↔ 3445")
            w, h = MK.draw_edge(c, "left", info, ov.bar.font, k, COLORS["blink"], 0, y)
            y, right = y + h + 12, max(right, w)
        else:
            line("The arrow is turned off.", "low")
        self.client._here = None
        c.configure(width=right + 2, height=y)
        c.finish()

    # ---- Skill Range: a stand-in for part of the game's skill bar, and the Rotation Bar's skill row

    def _skill_icons(self, count, first=10):
        """`count` numbers of the game's skill icons, for samples."""
        icons = sorted(getattr(getattr(self.app, "icons", None), "skill_files", {}) or {})[first:first + count]
        return icons + [0] * (count - len(icons))

    def _slots(self, c, y, icons, draw):
        """A stand-in for a part of the game's skill bar with `icons`, at height `y`; draw(i, x, y) draws on
        slot i. Its (width, height)."""
        w, h = 2 * RE.LEFT + RE.SLOT * len(icons), RE.SLOT + 2 * RE.TOP
        c.create_rectangle(0, y, w, y + h, fill="#16222b", outline="#4a5a66")
        for i, icon in enumerate(icons):
            x = RE.LEFT + RE.SLOT * i
            c.create_rectangle(x + 1, y + RE.TOP + 1, x + RE.SLOT - 2, y + RE.TOP + RE.SLOT - 2, fill="#0c1318",
                               outline="#33424d")
            c.create_image(x + 3, y + RE.TOP + 3, image=self.app.skill_icon(icon, 32), anchor="nw")
            draw(i, x, y + RE.TOP)
        return w, h

    def _ranges(self, c, ov, s):
        far = DISTANCES[int((time.monotonic() - self.started) / STAY) % len(DISTANCES)]
        icons = self._skill_icons(len(RANGES))
        size = 12                                # (most demons')

        def closer(far, range_, body=RE.YOUR_BODY):
            m = far - RE.limit(RE.Reach(range_, RE.ENEMY, 3), size, 0, body) if range_ else 0
            return RE.rounded(m) if m > 0 else None
        missing = [closer(far, r) for r in RANGES]
        c.delete("all")
        y, right = 0, 220

        def line(text, color="faint"):
            nonlocal y
            c.create_text(0, y + 8, text=text, anchor="w", fill=COLORS[color], font=("Segoe UI", 9))
            y += 20
        line(f"Distance to the target: {far}", "head")

        def slots(icons, missing):
            nonlocal y, right
            w, h = self._slots(c, y, icons, lambda i, x, top: SR.draw_skill(c, x, top, RE.SLOT, ov.bar.font, missing[i]))
            y, right = y + h + 14, max(right, w)
        if s["range_hotbar"]:
            line("Your skills on the game’s skill bar")
            slots(icons, missing)
        else:
            line("Your skills are not marked.", "low")
        if s["range_demon"]:
            near = far - DEMON_AHEAD
            line("Your demon’s skills, measured from your demon")
            slots(self._skill_icons(len(DEMON_RANGES), 30), [closer(near, r, DEMON_SIZE * RE.STEP) for r in DEMON_RANGES])
        else:
            line("Your demon’s skills are not marked.", "low")
        if s["range_bar"]:
            line("Tracked skills on the Rotation Bar")
            some = (0, 3, 5, 7)
            ov.bar.rows, ov.bar.hits = [], []
            ov.bar.skill_items = [(i + 1, "", icons[i], 0.0, None, "") for i in some]
            ov.bar.far, ov.bar.kinds = {i + 1: missing[i] for i in some if missing[i]}, None
            w, h = ov.bar.size()
            ov.bar.paint(_At(c, y), w, h)
            ov.bar.skill_items, ov.bar.far = [], {}
            y, right = y + h + 4, max(right, w)
        else:
            line("Skills on the Rotation Bar are not marked.", "low")
        c.configure(width=right + 2, height=y)
        c.finish()

    # ---- Skill Colours: how a target can react, in the style in use, and where the colours show

    def _colours(self, c, ov, s):
        icons, style = self._skill_icons(len(REACTIONS)), s["colours_style"]
        colour = lambda kind: kind and SR.colour_of(self.app, kind)
        kinds = [kind for kind, _ in REACTIONS]
        ranged = PG.on(self.app, "range")        # (with it: one of them too far as well)
        room = max(260, min(330, getattr(c, "room", lambda: 330)()))
        c.delete("all")
        y, right = 0, room

        def line(text, color="faint"):
            nonlocal y
            c.create_text(0, y + 8, text=text, anchor="w", fill=COLORS[color], font=("Segoe UI", 9))
            y += 20
        for icon, (kind, text) in zip(icons, REACTIONS):
            c.create_rectangle(1, y + 1, RE.SLOT - 2, y + RE.SLOT - 2, fill="#0c1318", outline="#33424d")
            c.create_image(3, y + 3, image=self.app.skill_icon(icon, 32), anchor="nw")
            SR.draw_skill(c, 0, y, RE.SLOT, ov.bar.font, None, kind, style, colour(kind))
            c.create_text(RE.SLOT + 12, y + RE.SLOT / 2, text=text, anchor="w", width=room - RE.SLOT - 12,
                          fill=COLORS["text"], font=("Segoe UI", 9))
            y += RE.SLOT + 6
        y += 6
        if s["colours_hotbar"] or s["colours_demon"]:
            line("The game’s skill bar, with Skill Range" if ranged else "The game’s skill bar")
            far = {2: 130, 5: 30} if ranged else {}
            w, h = self._slots(c, y, icons, lambda i, x, top: SR.draw_skill(
                c, x, top, RE.SLOT, ov.bar.font, far.get(i), kinds[i], style, colour(kinds[i])))
            y, right = y + h + 14, max(right, w)
        else:
            line("Skills on the game’s skill bar are not coloured.", "low")
        if s["colours_bar"]:
            line("Tracked skills on the Rotation Bar")
            ov.bar.rows, ov.bar.hits, ov.bar.far = [], [], {}
            ov.bar.skill_items = [(i, "", icons[i], 0.0 if i != 2 else 12.0, 30.0, "") for i in (0, 1, 2, 5)]
            ov.bar.kinds = {i: kinds[i] for i in (0, 2, 5)}
            w, h = ov.bar.size()
            ov.bar.paint(_At(c, y), w, h)
            ov.bar.skill_items, ov.bar.kinds = [], None
            y, right = y + h + 4, max(right, w)
        else:
            line("Skills on the Rotation Bar are not coloured.", "low")
        c.configure(width=right + 2, height=y)
        c.finish()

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
            line("The Supplies badge is turned off.", "low")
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

    # ---- the clock, on a stand-in for the game's compass

    COMPASS = (156, 112)                      # its size (the game's is 156 x 175)

    def _clock(self, c):
        s = self.settings_for("clock")
        now, font, style = GC.expected(), self._overlay().bar.font, s["clock_style"]
        w, h = self.COMPASS
        cw, ch = CL.size_of(style, s["clock_text"], w, font)
        inside = style == "title"
        wide, low = (w, h) if inside else (max(w, cw), h + CL.GAP + ch)
        c.delete("all")
        self._compass(c, wide - w, 0, now)
        x, y = (wide - w + CL.TITLE[0], CL.TITLE[1]) if inside else (wide - cw, h + CL.GAP)
        CL.draw(c, style, now, cw, ch, s["clock_text"], font, x, y)
        if not s["clock_enabled"]:
            low = self._off(c, "The Game Clock is turned off.", low)
        c.configure(width=max(wide, 160) + 1, height=low + 1)
        c.finish()

    @staticmethod
    def _off(c, text, y):
        """A line under a preview of what is turned off; the new lowest point."""
        c.create_text(0, y + 14, text=text, anchor="w", fill=COLORS["low"], font=("Segoe UI", 9))
        return y + 24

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

    # ---- the Target Marker on a sample target, and its arrow to one out of view

    def _scene(self, name):
        """A picture of assets/marker, kept (Tk lets go of one nobody holds)."""
        import tkinter as tk
        kept = self.__dict__.setdefault("scenes", {})
        if name not in kept:
            kept[name] = tk.PhotoImage(master=self.app.root, file=asset(f"marker/{name}.png"))
        return kept[name]

    def _marker(self, c):
        s = self.settings_for("marker")
        font, color = self._overlay().bar.font, self.app.settings.get("color_marker") or MK.COLOR
        k, (w, h) = s["marker_size"] / 100, CROWD
        c.delete("all")
        c.create_image(1, 1, image=self._scene("crowd"), anchor="nw")
        self._marked(c, s["marker_style"], font, k, color, 1, 1)
        high = h
        rows = self._rows_at_the_target(s)
        if rows:                                 # (under its feet: more ground than the picture has)
            size = min(s["marker_skills_size"] / 100, (w - 2 * MK.MARGIN) / MK.skills_size(rows, 1.0)[0])
            sw, sh = MK.skills_size(rows, size)
            top = SAMPLE["feet"] + SAMPLE["deep"] + MK.UNDER
            high = max(h, top + sh + 6)
            for i, shade in enumerate(GROUND):
                c.create_rectangle(1, h + (high - h) * i / len(GROUND), w + 1, high + 1, fill=shade, outline="")
            MK.draw_skills(c, rows, font, size, self.app.skill_icon, s["colours_style"],
                           lambda kind: SR.colour_of(self.app, kind), 1 + SAMPLE["x"] - sw / 2, 1 + top)
        c.create_rectangle(0, 0, w + 1, high + 1, outline=COLORS["border"])
        low = high + 2
        if s["marker_offscreen"]:                # (turned on: what shows while the target is out of view)
            c.create_text(0, low + 18, text="Target out of view", anchor="w", fill=COLORS["head"],
                          font=("Segoe UI", 9, "bold"))
            y = low + 30
            c.create_image(1, y, image=self._scene("away"), anchor="nw")
            k = min(k, (w - 2 * MK.MARGIN) / MK.edge_size("left", 1.0)[0])      # (as large as in the game, if it fits)
            side, ex, ey = MK.edge_spot(-1, 0, *AWAY, lambda side: MK.edge_size(side, k))
            MK.draw_edge(c, side, SAMPLE_INFO, font, k, color, 1 + ex, y + ey)
            low = y + AWAY[1] + 1
        if not s["marker_enabled"]:
            low = self._off(c, "The Target Marker is turned off.", low)
        c.configure(width=w + 2, height=low + 1)
        c.finish()

    def _rows_at_the_target(self, s):
        """Sample rows of skills for under the target, or (): none show with these settings."""
        ranged, coloured = PG.on(self.app, "range"), PG.on(self.app, "colours") and s["colours_marker"]
        if not s["marker_skills"] or not (ranged or coloured):
            return ()
        rows = {"player": AT_THE_TARGET[:1], "demon": AT_THE_TARGET[1:]}.get(s["marker_skills_of"], AT_THE_TARGET)
        icons = iter(self._skill_icons(sum(map(len, rows))))
        return tuple(tuple(SR.Shown(next(icons), far if ranged else None, kind if coloured else None) for far, kind in row)
                     for row in rows)

    @staticmethod
    def _marked(c, style, font, k, color, x, y):
        """The sample target with its marker in `style`, on the crowd's picture at (x, y): as the marker's
        own code places it (marker.TargetMarker._mark)."""
        w, h = CROWD
        if style == "plate":                     # (as large as in the game, if it fits)
            k = min(k, (w - 2 * MK.MARGIN) / 200)
        at, feet, top, half = (SAMPLE[key] for key in ("x", "feet", "top", "half"))
        above = top - MK.px(MK.GAP, k)
        if style == "ring":
            MK.draw_ring(c, x + at, y + feet, half, SAMPLE["deep"], k, color)
        elif style == "corners":
            pad = MK.corner_size(k)[1]
            y0, y1 = max(pad, top - MK.px(4, k)), min(h - pad, feet + MK.px(4, k))
            for sx, sy in MK.CORNERS:
                MK.draw_corner(c, x + at - sx * half, y + (y0 if sy > 0 else y1), sx, sy, k, color)
            above = y0 - MK.px(6, k)
        bw, bh = MK.head_size(style, SAMPLE_INFO, font, k)
        MK.draw_head(c, style, SAMPLE_INFO, font, k, color, x + MK.keep_in(at - bw / 2, bw, w),
                     y + MK.keep_in(above - bh, bh, h))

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

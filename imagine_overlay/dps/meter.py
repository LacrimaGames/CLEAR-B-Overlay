"""The DPS meter's arithmetic: damage log lines into hits, hits into fights.

The game's damage log (what the chat shows with "Show Damage Log") has only the character's own damage and
its demon's, never anyone else's:

    Hero dealt 47340 damage to Ichimokuren
    Also dealt 52085 damage with Technical Attack and 40577 damage with Pursuit
    Samael dealt 9293 damage to Ichimokuren
    Also dealt 7434 damage with Pursuit

An "Also dealt" line belongs to the line before it. A fight starts with the first damage. Like
ACT, two timers: after `pause` seconds without damage the fight clock stops (and goes on with the
next hit), after `new_fight` seconds the next damage starts a new fight. DPS is the damage over
the fight clock.

Inside a dungeon the whole run is one fight instead, from the first damage until the boss boxes
appear. Its DPS is over its time in combat (as ACT and WoW count a dungeon: the pulls, not the
walks between them); its run time, by the clock like the game's dungeon timer, is shown too.
"""
import re
import time
from dataclasses import dataclass, field

MAIN = re.compile(r"^(?P<who>.+?) dealt (?P<amount>\d+) damage to (?P<target>.+?)\s*$")
ALSO = re.compile(r"^Also dealt (?P<rest>.+?)\s*$")
EXTRA = re.compile(r"(\d+) damage with (.+?)(?= and \d+ damage with |$)")

HITS, DEMON = "Hits", "Demon"      # breakdown parts besides the extras' own names ("Pursuit", ...)


@dataclass
class Hit:
    source: str        # "you" or "demon"
    part: str          # "Hits", "Technical Attack", "Pursuit", ... ("Demon" for every demon hit)
    amount: int
    target: str


class Parser:
    """Damage log lines into Hits; remembers whose the last main line was, for "Also dealt"."""

    def __init__(self, me):
        self.me = me
        self.last = None           # (source, target) of the last main line

    def hits(self, line):
        m = MAIN.match(line)
        if m:
            source = "you" if m["who"] == self.me else "demon"
            self.last = (source, m["target"])
            part = HITS if source == "you" else DEMON
            return [Hit(source, part, int(m["amount"]), m["target"])]
        m = ALSO.match(line)
        if m and self.last:
            source, target = self.last
            return [Hit(source, name.strip() if source == "you" else DEMON, int(amount), target)
                    for amount, name in EXTRA.findall(m["rest"])]
        return []


def short(n):
    """12.4k, 1.2m, 950 (like the Repair All results)."""
    n = float(n)
    for size, unit in ((1e9, "b"), (1e6, "m"), (1e3, "k")):
        if abs(n) >= size:
            v = n / size
            return f"{v:.1f}{unit}" if v < 100 else f"{v:.0f}{unit}"
    return f"{n:.0f}"


ACT, WOW = "act", "wow"     # how fight time is counted (see Fight.duration)
MODE_NAMES = {ACT: "ACT", WOW: "WoW"}
CURVE_WINDOW = 5            # seconds averaged into each point of a DPS curve
CURVE_MOST = 3600           # seconds of a fight's curve the history keeps


def curve_of(per_second, window=CURVE_WINDOW, until=None):
    """Damage per second, one point per second (the average of the last `window` seconds),
    from {second: damage} or a list of damage per second."""
    if isinstance(per_second, (list, tuple)):
        per_second = dict(enumerate(per_second))
    end = until if until is not None else (max(per_second, default=-1) + 1)
    out = []
    for sec in range(end):
        lo = max(0, sec - window + 1)
        out.append(sum(per_second.get(i, 0) for i in range(lo, sec + 1)) / (sec - lo + 1))
    return out


@dataclass
class Fight:
    start: float
    pause: float
    last: float = 0.0
    clock: float = 0.0          # ACT's fight time up to `last` (gaps longer than `pause` cut)
    total: int = 0              # all damage, yours and your demon's
    by_source: dict = field(default_factory=dict)   # "you" | "demon" -> damage
    parts: dict = field(default_factory=dict)       # part -> damage
    targets: dict = field(default_factory=dict)     # target -> damage
    hits: int = 0
    biggest: tuple = (0, "")                        # (amount, part)
    seconds: dict = field(default_factory=dict)     # source -> {second since the start: damage}
    ended: bool = False
    wall: float = 0.0                               # when it started, as a date (time.time())
    # A dungeon run (see Meter.add): one fight from the first hit in a dungeon to its clear.
    # Its DPS is over its time in combat; its run time (the clock, walks included) is apart.
    run: object = None                              # the dungeon's key, or None for a plain fight
    place: str = ""                                 # the dungeon's name, once known
    gap: float = 30.0                               # WoW: a pause up to this long is still combat
    combat: float = 0.0                             # WoW's combat time up to `last` (longer pauses cut)
    cleared: float = None                           # when the run's boss boxes appeared
    held: float = 0.0                               # time from a clear to the next hit (not run time)
    until: float = None                             # when a run ended

    def __post_init__(self):
        self.last = self.start

    def clear(self, now):
        """The run's boss boxes appeared: its clock stops (and goes on if another hit comes, as
        in a boss rush's next room)."""
        if self.cleared is None:
            self.cleared = now

    def add(self, hit, now):
        if self.cleared is not None:
            self.held += max(now - self.cleared, 0.0)
            self.cleared = None
        gap = now - self.last
        self.clock += min(gap, self.pause) if gap > 0 else 0.0
        self.combat += gap if 0 < gap <= self.gap else 0.0
        self.last = max(self.last, now)
        self.total += hit.amount
        self.by_source[hit.source] = self.by_source.get(hit.source, 0) + hit.amount
        self.parts[hit.part] = self.parts.get(hit.part, 0) + hit.amount
        self.targets[hit.target] = self.targets.get(hit.target, 0) + hit.amount
        if hit.amount > 0:
            self.hits += 1
        if hit.amount > self.biggest[0]:
            self.biggest = (hit.amount, hit.part)
        per = self.seconds.setdefault(hit.source, {})
        second = int(now - self.start)
        per[second] = per.get(second, 0) + hit.amount

    def duration(self, now=None, mode=ACT):
        """The fight's time. ACT: a clock that runs while damage keeps coming, and stops after
        `pause` seconds without any. WoW (Details!' "effective time"): all of it, from the first
        damage to the last (to now, while the fight goes on). A dungeon run counts only its time
        in combat: ACT's clock, or for WoW every pause up to `gap` seconds (the new-fight time),
        as if each pull were a fight of its own; walks between pulls don't count."""
        live = not self.ended and now is not None
        if self.run is not None:
            end = self.cleared if self.cleared is not None else (now if live else None)
            extra = max(end - self.last, 0.0) if end is not None else 0.0
            if mode == WOW:
                return max(self.combat + (extra if extra <= self.gap else 0.0), 1.0)
            return max(self.clock + min(extra, self.pause), 1.0)
        if mode == WOW:
            return max((now if live else self.last) - self.start, 1.0)
        if not live:
            return max(self.clock, 1.0)
        return max(self.clock + min(max(now - self.last, 0.0), self.pause), 1.0)

    def run_time(self, now=None):
        """A run's time by the clock, like the game's dungeon timer: from the first damage to
        the clear (to now, while it goes on), walks included, the waits after a clear not."""
        live = not self.ended and now is not None
        end = self.cleared if self.cleared is not None else (
            now if live else (self.until if self.until is not None else self.last))
        return max(end - self.start - self.held, 1.0)

    def damage(self, include_demon=True):
        return self.total if include_demon else self.by_source.get("you", 0)

    def dps(self, now=None, mode=ACT, include_demon=True):
        return self.damage(include_demon) / self.duration(now, mode)

    def top_target(self):
        return max(self.targets, key=self.targets.get) if self.targets else ""

    def length(self):
        """Seconds from the first damage to the last one's second, inclusive."""
        return max((max(d) for d in self.seconds.values() if d), default=-1) + 1

    def curve(self, source=None, window=CURVE_WINDOW, until=None):
        """Damage per second over the fight, one point per second (the average of the last
        `window` seconds), for one source ("you", "demon") or both (None)."""
        sources = [source] if source else list(self.seconds)
        per = {}
        for src in sources:
            for sec, dmg in self.seconds.get(src, {}).items():
                per[sec] = per.get(sec, 0) + dmg
        return curve_of(per, window, until if until is not None else self.length())

    def per_second(self):
        """{source: [damage in second 0, 1, ...]} for the history (and its graph): at most the
        first CURVE_MOST seconds, so a very long fight doesn't bloat the history file."""
        n = min(self.length(), CURVE_MOST)
        return {src: [d.get(i, 0) for i in range(n)] for src, d in self.seconds.items() if d}


class Meter:
    """The fights of one character: the current one, the last few, and the session's total."""

    def __init__(self, settings):
        self.settings = settings     # a callable giving the character's settings
        self.current = None
        self.history = []            # ended fights, newest first (for the overlay)
        self.session = _totals()     # the fights ended since the app started, added up

    def _limits(self):
        s = self.settings()
        return s["dps_pause_seconds"], s["dps_new_fight_seconds"], s["dps_history"]

    def how(self):
        """(time mode, include the demon's damage) from the settings."""
        s = self.settings()
        return s["dps_mode"], s["dps_demon"] == "included"

    def add(self, hits, now, run=None):
        """Add hits made in dungeon `run` (its key), or outside any (None). A run's fight has no
        timers: it lasts until the run ends (see DpsFrame), however long the walks between pulls."""
        pause, new_fight, _ = self._limits()
        for hit in hits:
            if self.current and (self.current.run != run or
                                 (run is None and now - self.current.last > new_fight)):
                self.end(now)
            if self.current is None:
                self.current = Fight(now, pause, wall=time.time(), run=run, gap=new_fight)
            self.current.add(hit, now)

    def tick(self, now):
        """Ends the fight once no damage came for the new-fight time (never a dungeon run's);
        returns it, or None."""
        _, new_fight, _ = self._limits()
        if self.current and self.current.run is None and now - self.current.last > new_fight:
            return self.end(now)
        return None

    def end(self, now=None):
        """The current fight ends now (a timer, a zone change, the target dying, the button,
        leaving a dungeon); returns it, or None."""
        fight, self.current = self.current, None
        if fight is None:
            return None
        fight.ended = True
        if fight.run is not None and fight.until is None:
            fight.until = now if now is not None else time.monotonic()
        _, _, keep = self._limits()
        self.history.insert(0, fight)
        del self.history[keep:]
        for key, value in _totals(fight).items():
            self.session[key] += value
        mode, demon = self.how()
        best = self.settings()["dps_best"]
        target = fight.top_target()
        dps = fight.dps(mode=mode, include_demon=demon)
        if target and fight.run is None and dps > best.get(target, 0):    # a run's DPS isn't one enemy's
            best[target] = round(dps)
        return fight

    def reset(self):
        self.current = None
        self.history = []
        self.session = _totals()

    def session_dps(self, now):
        mode, demon = self.how()
        t = dict(self.session)
        if self.current:
            for key, value in _totals(self.current, now).items():
                t[key] += value
        time_ = t[mode]
        return t["all" if demon else "you"] / time_ if time_ else 0.0


def _totals(fight=None, now=None):
    """What the session's DPS needs of a fight (or zeros): its damage, with and without the
    demon, and its time both ways."""
    if fight is None:
        return {"all": 0, "you": 0, ACT: 0.0, WOW: 0.0}
    return {"all": fight.damage(True), "you": fight.damage(False),
            ACT: fight.duration(now, ACT), WOW: fight.duration(now, WOW)}

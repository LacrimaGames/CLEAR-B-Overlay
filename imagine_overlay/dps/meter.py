"""The DPS meter's arithmetic: damage log lines into hits, hits into fights.

The game's damage log (chat option "Show Damage Log") has only the character's own damage and
its demon's, never anyone else's:

    Hero dealt 47340 damage to Ichimokuren
    Also dealt 52085 damage with Technical Attack and 40577 damage with Pursuit
    Samael dealt 9293 damage to Ichimokuren
    Also dealt 7434 damage with Pursuit

An "Also dealt" line belongs to the line before it. A fight starts with the first damage. Like
ACT, two timers: after `pause` seconds without damage the fight clock stops (and goes on with the
next hit), after `new_fight` seconds the next damage starts a new fight. DPS is the damage over
the fight clock.
"""
import re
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


@dataclass
class Fight:
    start: float
    pause: float
    last: float = 0.0
    clock: float = 0.0          # seconds of fight time up to `last` (gaps longer than `pause` cut)
    total: int = 0
    parts: dict = field(default_factory=dict)       # part -> damage
    targets: dict = field(default_factory=dict)     # target -> damage
    hits: int = 0
    biggest: tuple = (0, "")                        # (amount, part)
    seconds: dict = field(default_factory=dict)     # whole second of fight time -> damage
    ended: bool = False

    def __post_init__(self):
        self.last = self.start

    def add(self, hit, now):
        gap = now - self.last
        self.clock += min(gap, self.pause) if gap > 0 else 0.0
        self.last = max(self.last, now)
        self.total += hit.amount
        self.parts[hit.part] = self.parts.get(hit.part, 0) + hit.amount
        self.targets[hit.target] = self.targets.get(hit.target, 0) + hit.amount
        if hit.amount > 0:
            self.hits += 1
        if hit.amount > self.biggest[0]:
            self.biggest = (hit.amount, hit.part)
        second = int(self.clock)
        self.seconds[second] = self.seconds.get(second, 0) + hit.amount

    def duration(self, now=None):
        """The fight clock: running on while damage came within `pause` seconds."""
        if self.ended or now is None:
            return max(self.clock, 1.0)
        return max(self.clock + min(max(now - self.last, 0.0), self.pause), 1.0)

    def dps(self, now=None):
        return self.total / self.duration(now)

    def top_target(self):
        return max(self.targets, key=self.targets.get) if self.targets else ""

    def curve(self, window=5):
        """DPS over the fight, one point per second: the average of the last `window` seconds."""
        if not self.seconds:
            return []
        end = max(self.seconds) + 1
        out = []
        for s in range(end):
            lo = max(0, s - window + 1)
            out.append(sum(self.seconds.get(i, 0) for i in range(lo, s + 1)) / (s - lo + 1))
        return out


class Meter:
    """The fights of one character: the current one, the last few, and the session's total."""

    def __init__(self, settings):
        self.settings = settings     # a callable giving the character's settings
        self.current = None
        self.history = []            # ended fights, newest first
        self.session = 0
        self.session_time = 0.0

    def _limits(self):
        s = self.settings()
        return s["dps_pause_seconds"], s["dps_new_fight_seconds"], s["dps_history"]

    def add(self, hits, now):
        pause, new_fight, _ = self._limits()
        for hit in hits:
            if self.current and now - self.current.last > new_fight:
                self.end()
            if self.current is None:
                self.current = Fight(now, pause)
            self.current.add(hit, now)

    def tick(self, now):
        """Ends the fight once no damage came for the new-fight time. True if one ended."""
        _, new_fight, _ = self._limits()
        if self.current and now - self.current.last > new_fight:
            self.end()
            return True
        return False

    def end(self):
        """The current fight ends now (a timer, a zone change, the target dying, the button);
        returns it, or None."""
        fight, self.current = self.current, None
        if fight is None:
            return None
        fight.ended = True
        _, _, keep = self._limits()
        self.history.insert(0, fight)
        del self.history[keep:]
        self.session += fight.total
        self.session_time += fight.duration()
        best = self.settings()["dps_best"]
        target = fight.top_target()
        if target and fight.dps() > best.get(target, 0):
            best[target] = round(fight.dps())
        return fight

    def reset(self):
        self.current = None
        self.history = []
        self.session, self.session_time = 0, 0.0

    def session_dps(self, now):
        time = self.session_time + (self.current.duration(now) if self.current else 0.0)
        total = self.session + (self.current.total if self.current else 0)
        return total / time if time else 0.0

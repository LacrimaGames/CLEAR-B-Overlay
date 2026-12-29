"""Callouts (Tools, Callouts): like FFXIV's Cactbot, a sound and a big banner over the game when
an enemy begins a dangerous cast, when an enemy you wait for appears, or while you stand too close
to one.

Read only, a few times a second (App._enemies_tick), for each active client in the game:

- the enemies around you (Reads.enemies: entity number and demon type, named from the game's
  demon list, which is read once in the background: it takes about 80 ms) and each one's current
  action (enemy_casts.read_action on its entity record: phase, skill number, game clock), the
  same read as the target frame's cast bar: read once for the callouts and the death recap
  (enemies.py), and
- where you and some of them are (Reads.position, about 2 ms each): only for a "too close"
  callout's enemies, and for the caster of a cast that is being called out (its banner says how
  far you are from it).

A callout is for one dungeon or zone ("where": the built-in ones for Inside Abaddon), or for
anywhere (""). Where none is for the place you're in, nothing but the place is read, once a second.

A cast callout fires once, when a watched skill's cast begins (or, if its start was missed, when
it lands); it can be about one caster only ("by"). An appear callout fires once per enemy: the
first time an enemy whose name has the callout's words is seen there (again only after a change
of zone). A "too close" callout fires when you come within its range of such an enemy, and its
banner stays (smaller) while you are. Abaddon's flies (IGNORED) are never looked at. Two clients
seeing the same cast or enemy call it out once.

Every cast seen is also kept for the Callouts page ("Seen lately"), so a skill can be picked from
what the enemies really cast, with its number.

Ranges and distances are in the game's own units (the ones its tooltips use: Sol Niger's 120),
measured on the ground (x and z).
"""
import logging
import math
import re
import threading
import time
from dataclasses import dataclass, field

from . import enemies as EN, enemy_casts as EC, world, zones as ZN

log = logging.getLogger("callouts")

WHEN = {"cast": "A cast begins", "spawn": "An enemy appears", "near": "You're close to"}
SOUNDS = {"alarm": "Alarm", "spawn": "Chime", "low": "Two tones", "ended": "Falling tones", "": "No sound"}
# banner colours: (fill, edge, text)
COLORS = {"red": ("#7a1410", "#ff4b3e", "#ffffff"), "amber": ("#6b4208", "#f0a040", "#ffffff"),
          "blue": ("#0f3550", "#5fb0e0", "#ffffff"), "purple": ("#3d1a63", "#b07cff", "#ffffff")}
COLOR_NAMES = {"red": "Red", "amber": "Amber", "blue": "Blue", "purple": "Purple"}
SAFE, DANGER = "#5fd08a", "#ff6a5e"    # a distance out of range / in range
IGNORED = EN.IGNORED            # Abaddon's flies: never looked at
# seconds a cast takes, until it's learned (seen in Inside Abaddon: Sol Niger, Black Sun, ...)
KNOWN_CAST = {713: 4.4, 8158: 4.4, 1136: 4.5, 5039: 4.4, 390: 3.5}
SPAWN_SHOW = 5.0                # seconds an appear banner shows
CAST_SHOW = 6.0                 # ... a cast's, while its time isn't known
AFTER_LAND = 1.0                # ... and after a cast's time has run out
NEAR_HOLD = 0.8                 # a "too close" banner stays this long after the last look that saw you close
SAME_WITHIN = 3.0               # the same callout from another client within this: not again
SEEN_MOST = 40                  # casts kept for "Seen lately"
MOST_RULES = 60
RECORDS_PER_LOOK = EN.RECORDS_PER_LOOK
ABADDON = "Inside Abaddon"      # where the built-in ones are for
ANYWHERE = "Anywhere"           # what the page shows for a callout with no place
PLACE_EVERY = 1.0               # seconds between looks at where you are, while no callout is for there
MOST_RANGE = 3000


def _rule(when, what, label, note="", sound="alarm", color="red", by="", range_=0, where=ABADDON):
    return {"on": True, "when": when, "what": what, "by": by, "where": where, "range": range_, "label": label,
            "note": note, "sound": sound, "file": "", "color": color}


def _appears(name, note=""):
    return _rule("spawn", name, f"{name} appeared", note, "spawn", "amber")


# The callouts the app comes with, by a key of their own (Inside Abaddon's, from recorded runs)
BUILT_IN = [
    ("sol_niger", _rule("cast", "713", "Sol Niger", "HP to 1 within 120: get away", by="Alciel", range_=120)),
    ("belphegor", _appears("Belphegor")),
    ("mot", _appears("Mot")),
    ("baphomet", _appears("Baphomet")),
    ("beelzebub", _appears("Beelzebub")),       # (whole words: "Beelzebub (Fly)" too)
    ("alciel", _appears("Alciel", "Sol Niger and Black Sun: 4 second casts")),
    ("black_sun", _rule("cast", "8158", "Black Sun", "Move out of range or knock Alciel back.", by="Alciel")),
    ("mamudoon", _rule("cast", "5039", "Mamudoon", "Death spell", by="Baphomet")),
    ("evil_judgement", _rule("cast", "390", "Evil Judgement", "Up to 11,000", color="amber", by="Beelzebub")),
    ("megidolaon", _rule("cast", "1136", "Piercing Megidolaon", "Can be knocked back", color="amber", by="Alciel")),
    ("abaddon_near", _rule("near", "Abaddon", "You are too close to Abaddon.",
                           "At this distance, its 侵蝕の大口 can drain all of your HP.", "low", "red", range_=120)),
]
# The built-in ones settings had before the rest came (give_new adds those once)
GIVEN_BEFORE = ["sol_niger", "belphegor", "mot"]


def default_rules():
    return [dict(rule) for _, rule in BUILT_IN]


def give_new(rules, given):
    """(rules, given): `rules` with each built-in callout not in `given` yet added at the end (unless
    one about the same thing is there), and `given` with every built-in one. One taken out stays out."""
    rules, given = list(rules), list(given)
    for key, rule in BUILT_IN:
        if key in given:
            continue
        given.append(key)
        if not any(r["when"] == rule["when"] and r["what"].lower() == rule["what"].lower() for r in rules):
            rules.append(dict(rule))
    return rules[:MOST_RULES], given


def place_built_in(rules):
    """`rules` with the built-in callouts among them (from before callouts had a place: up to 1.22.0) for
    Inside Abaddon only; everything else about them, and every other callout, stays as it is."""
    known = {(r["when"], r["what"].lower(), r["by"].lower()): r["where"] for _, r in BUILT_IN}
    return [{**r, "where": r.get("where") or known.get((r["when"], r["what"].lower(), (r.get("by") or "").lower()), "")}
            for r in rules]


def clean_rule(r):
    """A rule with every field well typed, or None."""
    if not isinstance(r, dict):
        return None
    what = str(r.get("what", "")).strip()[:60]
    if r.get("when") not in WHEN or not what:
        return None
    try:
        range_ = max(0, min(MOST_RANGE, int(r.get("range", 0) or 0)))
    except (TypeError, ValueError):
        range_ = 0
    if r["when"] == "near" and not range_:
        range_ = 120
    return {"on": bool(r.get("on", True)), "when": r["when"], "what": what,
            "by": str(r.get("by", "") or "").strip()[:60] if r["when"] == "cast" else "",
            "where": str(r.get("where", "") or "").strip()[:60],
            "range": range_ if r["when"] in ("cast", "near") else 0,
            "label": str(r.get("label", "") or "")[:60], "note": str(r.get("note", "") or "")[:120],
            "sound": r.get("sound") if r.get("sound") in SOUNDS else "alarm",
            "file": str(r.get("file", "") or "")[:300],
            "color": r.get("color") if r.get("color") in COLORS else "red"}


def clean(value):
    if not isinstance(value, list):
        return default_rules()
    return [r for r in (clean_rule(v) for v in value) if r][:MOST_RULES]


def title_of(rule):
    """What the banner says in big letters."""
    if rule["label"]:
        return rule["label"]
    return {"cast": f"Skill {rule['what']}", "spawn": f"{rule['what']} appeared",
            "near": f"You are too close to {rule['what']}."}[rule["when"]]


def skill_matches(rule, number, name, caster=""):
    """Whether cast rule `rule` is about skill `number` (its name as the app knows it: `name`) cast
    by `caster`: by number, or by name (any case); and the caster's name, if the rule has one."""
    what = rule["what"]
    if what.isdigit():
        same = int(what) == number
    else:
        same = bool(name) and what.lower() == name.lower()
    return same and (not rule.get("by") or _words_in(rule["by"], caster))


def for_here(rules, zone, names=None, pid=None):
    """`rules` as they are for zone number `zone`: one that is on but for another place, off here (the
    places in the list stay the same). `names`: zones.Names. While a dungeon's name isn't known
    yet, its callouts count (better one too many than none in Abaddon)."""
    if not any(r["on"] and r.get("where") for r in rules):
        return rules
    dungeon = (ZN.area(zone) or 0) >= ZN.DUNGEON_FROM
    name = None
    if names is not None and (dungeon or any(r["on"] and r.get("where") and r["where"] not in ZN.PICK for r in rules)):
        name = ZN.room_name(names, pid, zone)

    def here(r):
        where = r.get("where")
        return not where or (dungeon if name is None else ZN.in_place(zone, name, where))
    return [r if not r["on"] or here(r) else {**r, "on": False} for r in rules]


def _words_in(words, name):
    return re.search(r"(?<!\w)" + re.escape(words) + r"(?!\w)", name or "", re.I) is not None


def name_matches(rule, enemy):
    """Whether appear (or "too close") rule `rule` is about an enemy named `enemy`: its words as
    whole words, so "Mot" is "Mot" and "Lazy Mot", but not "Mothman"."""
    return _words_in(rule["what"], enemy)


def ground_distance(a, b):
    """The distance between two positions ({"x", "y", "z"}) on the ground, or None: x and y are
    the ground (as the zone maps' stalls), z the height (10 almost everywhere, more up a raised
    spot), left out."""
    if not a or not b:
        return None
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


@dataclass
class Alert:
    """One callout to show (and hear)."""
    rule: dict
    title: str
    line: str                    # under it: who casts it, the note
    started: float               # time.monotonic()
    expected: float | None       # seconds until the cast lands (None: not known; an appear: None)
    until: float                 # when it goes
    key: tuple = ()              # the same thing seen by two clients: one callout
    client: object = None        # the client that saw it
    caster: int | None = None    # a cast's caster (its entity number): your distance to it is shown
    dist: dict = field(default_factory=dict)    # client pid: your distance to the caster / the enemy

    @property
    def kind(self):
        return self.rule.get("when", "cast")

    def left(self, now):
        """Seconds until the cast lands (0 once it has), or None if not known."""
        if self.expected is None:
            return None
        return max(0.0, self.expected - (now - self.started))

    def progress(self, now):
        if not self.expected:
            return None
        return max(0.0, min(1.0, (now - self.started) / self.expected))

    def distance_text(self, pid):
        """(text, colour) about your distance for client `pid`, or None: "you: 387 away – safe"
        (out of the callout's range), "IN RANGE: 85 away" (in it), "you: 387 away" (no range)."""
        d = self.dist.get(pid)
        if d is None:
            return None
        r = self.rule.get("range") or 0
        if not r:
            return f"You: {d:.0f} away", "#ffffff"
        if d <= r:
            return f"IN RANGE · {d:.0f} away", DANGER
        return f"YOU · {d:.0f} away · SAFE", SAFE


@dataclass
class Enemy:
    name: str
    ignored: bool
    dtype: int | None = None
    last: tuple | None = None    # (phase, skill, clock) last seen
    start_clock: int | None = None


@dataclass
class Seen:
    caster: str
    number: int
    skill: str
    count: int = 1
    at: float = field(default_factory=time.time)


class Watcher:
    """One client's view of the enemies around it, for the callouts."""

    def __init__(self):
        self.enemies = {}          # entity number: Enemy
        self.seen_here = set()     # entity numbers already called out (appear) in this zone
        self.zone = None
        self.near = {}             # index of a "too close" rule: its Alert while you are close

    def look(self, client, rules, book, learned, seen, now=None, zone=None):
        """One look: [Alert] for what has begun since the last one. `seen`: {(caster, number): Seen}
        to add every cast to (for the page). Reads only."""
        now = time.monotonic() if now is None else now
        zone = client.reads.zone() if zone is None else zone
        if zone != self.zone:
            self.zone, self.enemies, self.seen_here, self.near = zone, {}, set(), {}
        around = EN.nearby(client).look(client, now)
        casts = [r for r in rules if r["on"] and r["when"] == "cast"]
        spawns = [r for r in rules if r["on"] and r["when"] == "spawn"]
        alerts = []
        for eid, e in around.items():
            enemy = self.enemies.get(eid)
            if enemy is None or enemy.dtype != e.dtype:
                enemy = self.enemies[eid] = Enemy(e.name, e.ignored, e.dtype)
                if not enemy.ignored and eid not in self.seen_here:
                    self.seen_here.add(eid)
                    for r in spawns:
                        if name_matches(r, e.name):
                            alerts.append(Alert(r, title_of(r), r["note"] or f"{e.name} is here", now, None,
                                                now + SPAWN_SHOW, ("spawn", e.name, eid), client))
            if e.action is not None:            # (None: ignored, or its record not known yet)
                alerts += self._cast(client, eid, enemy, e.action, casts, book, learned, seen, now)
        for eid in list(self.enemies):
            if eid not in around:
                del self.enemies[eid]
        alerts += self._near(client, rules, now)
        return alerts

    def _near(self, client, rules, now):
        """The "too close" callouts: a new Alert when you come within range of such an enemy; while
        you stay there, the one showing stays (with your distance)."""
        out = []
        near_rules = [(i, r) for i, r in enumerate(rules) if r["on"] and r["when"] == "near"]
        if not near_rules:
            return out
        targets = {i: [eid for eid, e in self.enemies.items() if not e.ignored and name_matches(r, e.name)]
                   for i, r in near_rules}
        if not any(targets.values()):
            self.near = {}
            return out
        reads = client.reads
        me = reads.position(reads.me())
        where = {}
        for i, r in near_rules:
            ds = []
            for eid in targets[i]:
                if eid not in where:
                    where[eid] = ground_distance(me, reads.position(eid))
                if where[eid] is not None:
                    ds.append(where[eid])
            d = min(ds) if ds else None
            if d is None or d > r["range"]:
                self.near.pop(i, None)
                continue
            alert = self.near.get(i)
            if alert is None or alert.until < now:
                alert = Alert(r, title_of(r), r["note"], now, None, now + NEAR_HOLD,
                              ("near", r["what"], client.pid), client)
                self.near[i] = alert
                out.append(alert)
            alert.until = now + NEAR_HOLD
            alert.dist[client.pid] = d
        return out

    def _cast(self, client, eid, enemy, action, rules, book, learned, seen, now):
        phase, number, clock, _ = action
        last = enemy.last
        enemy.last = (phase, number, clock)
        if not number:
            return []
        was = last is not None and last[1] == number and (last[0] in EC.CASTING or last[0] == EC.LANDING)
        begins = phase in EC.CASTING and not (was and last[0] in EC.CASTING)
        lands_unseen = phase == EC.LANDING and not was
        if phase == EC.LANDING and was and last[0] in EC.CASTING and enemy.start_clock is not None:
            try:
                learned.saw_cast(number, (clock - enemy.start_clock) & 0xFFFFFFFF)
            except Exception:
                pass
            enemy.start_clock = None
        if not (begins or lands_unseen):
            return []
        if begins:
            enemy.start_clock = clock
        skill = book.get(number) if book is not None else None
        name = skill.name if skill is not None else ""
        key = (enemy.name, number)
        s = seen.get(key)
        if s is None:
            seen[key] = Seen(enemy.name, number, name or f"Skill {number}")
            if len(seen) > SEEN_MOST:
                del seen[min(seen, key=lambda k: seen[k].at)]
        else:
            s.count, s.at = s.count + 1, time.time()
        out = []
        for r in rules:
            if not skill_matches(r, number, name, enemy.name):
                continue
            if lands_unseen:
                expected, until = 0.0, now + AFTER_LAND + 1.0
            else:
                ms = learned.cast_ms.get(number) if learned is not None else None
                expected = ms / 1000 if ms else KNOWN_CAST.get(number)
                until = now + (expected + AFTER_LAND if expected else CAST_SHOW)
            line = f"Cast by {enemy.name}" + (f"  ·  {r['note']}" if r["note"] else "")
            out.append(Alert(r, title_of(r), line, now, expected, until, ("cast", enemy.name, number), client,
                             caster=eid))
        return out


class Callouts:
    """Every client's watcher, the callouts showing, and the casts seen lately (App.callouts)."""

    def __init__(self):
        self.watchers = {}         # client pid: Watcher
        self.fired = {}            # Alert.key: when it last fired
        self.seen = {}             # (caster, skill number): Seen
        self.casting = []          # cast Alerts still showing: your distance to their casters
        self.loading = set()       # client pids whose demon list is being read in the background
        self.failed = set()        # ... and those where that failed (read in a look instead)
        self.idle = {}             # client pid: until when nothing is looked at (no callout is for there)
        self.cost = 0.0            # seconds the last look took (every client)

    def names_ready(self, client):
        """Whether `client`'s demon list (for the enemies' names) is there; if not, it is read in
        the background (about 80 ms: not in a look)."""
        if getattr(client, "_demons", True) is not None or client.pid in self.failed:
            return True                              # (a stand-in without one: ready)
        if client.pid not in self.loading:
            self.loading.add(client.pid)
            threading.Thread(target=self._load_names, args=(client,), daemon=True, name="callout names").start()
        return False

    def _load_names(self, client):
        try:
            from . import safety as S
            from .bundle import game as G
            with S.ReadOnlyGame(G.Game(client.pid)) as game:
                client._demons = game.demons()
        except Exception as e:
            log.debug("%s: demon list not read in the background (%s): read in a look",
                      getattr(client, "name", client.pid), e)
            self.failed.add(client.pid)              # (the app's own way then, in a look)

    def look(self, clients, rules, book, learned, now=None, names=None, all_casts=False):
        """A look on each of `clients`: the new Alerts (one per key, whichever client saw it first).
        Where no callout is for the place a client is in (for_here; `names`: zones.Names), only the
        place is read, once every PLACE_EVERY, unless `all_casts` (Seen lately is being looked at)."""
        now = time.monotonic() if now is None else now
        started = time.perf_counter()
        new = []
        live = set()
        for client in clients:
            live.add(client.pid)
            if not all_casts and now < self.idle.get(client.pid, now):
                continue
            try:
                zone = client.reads.zone()
                here = for_here(rules, zone, names, client.pid)
                if not all_casts and not any(r["on"] for r in here):
                    self.idle[client.pid] = now + PLACE_EVERY
                    self.watchers.pop(client.pid, None)
                    continue
                self.idle.pop(client.pid, None)
                if not self.names_ready(client):
                    continue
                w = self.watchers.setdefault(client.pid, Watcher())
                found = w.look(client, here, book, learned, self.seen, now, zone)
            except Exception as e:
                log.debug("%s: callouts look failed: %s", getattr(client, "name", client.pid), e)
                continue
            for a in found:
                if now - self.fired.get(a.key, -1e9) < SAME_WITHIN:
                    continue
                self.fired[a.key] = now
                new.append(a)
                if a.caster is not None:
                    self.casting.append(a)
        for pid in list(self.watchers):
            if pid not in live:
                del self.watchers[pid]
        self.idle = {pid: until for pid, until in self.idle.items() if pid in live}
        self.casting = [a for a in self.casting if a.until > now]
        for a in self.casting:
            self._distances(a, clients)
        if len(self.fired) > 500:
            self.fired = {k: t for k, t in self.fired.items() if now - t < 60}
        self.cost = time.perf_counter() - started
        return new

    @staticmethod
    def _distances(alert, clients):
        """Each client's distance to a called-out cast's caster (those that see it)."""
        for client in clients:
            try:
                reads = client.reads
                d = ground_distance(reads.position(reads.me()), reads.position(alert.caster))
            except Exception:
                d = None
            if d is not None:
                alert.dist[client.pid] = d

    def seen_lately(self):
        """[Seen], the latest first."""
        return sorted(self.seen.values(), key=lambda s: -s.at)

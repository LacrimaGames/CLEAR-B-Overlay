"""Store in tank: the bag's stacks the Material Tank takes, stored by a double click each.

A double click on a storable item in the bag stores the whole stack in the Material Tank (the
tank window needn't be open): the character casts the storing, and the stack leaves the bag once
it's done. When the tank holds the most of that item, the character casts all the same, the game
says so in the chat, and the stack stays. So, stack by stack: double-click it (safety.TankGame:
only a bag slot holding an item of tank_items.storable), wait until it has left the bag, and go
on; a stack still there once its cast is over (FULL_GRACE later) is skipped (a full tank, or the
cast was interrupted), with the other stacks of that item. Escape stops it after the stack under
way.

Its pace (measured, 2026-12-03: about 0.45 s from the double click to the stack gone, the cast
ending about 0.17 s later): the next stack is double-clicked as soon as your character's action
(enemy_casts.read_action: its phase) is idle again, not after a fixed pause. A double click that
starts no cast within CAST_START_WAIT is given once more (the game was still busy, say). Without
a readable action, a fixed GAP between stacks instead, and a stack still there after STORE_WAIT
is skipped.

Watched, 2026-12-04, a full item: the cast ran its whole way (phases 7, 1, 2, 5, then idle 0,
0.63 s after the double click) and the stack stayed; the stored ones left the bag 0.04 to 0.15 s
before their cast's end.

The run has no window: store_button.py shows the button, the list to tick, and how it went.
"""
import ctypes
import logging
import time

from . import enemy_casts as E, safety as S, tank_items as TI
from .bundle import game as G
from .repair import kits as KITS

log = logging.getLogger("tank_store")

STORE_WAIT = 5.0             # seconds for a stack to leave the bag after its double click (the most)
FULL_GRACE = 0.3             # seconds a stack may still leave the bag after its cast is over
GAP = 0.3                    # seconds between one stack gone and the next, without a readable action
CAST_START_WAIT = 1.0        # seconds for the store cast to start after a double click (else once more)
IDLE_WAIT = 1.5              # seconds for the cast to end once the stack is gone (then on anyway)
BAG_UNREADABLE = 5.0         # seconds the bag may fail to read (the game changing it mid-read) before it stops
JUST_READ = 0.25             # seconds a read of the bag may be old to pick the next stack from (TankGame's double
#                              click reads the slot again, right before it, and uses no other)
IDLE = 0                     # the action's phase while your character does nothing
POLL = 0.02
VK_ESCAPE = 0x1B


class Times:
    """How long the parts of a run take, for the log: what makes a stack slow."""

    def __init__(self):
        self.parts, self.at, self.began = {}, time.monotonic(), time.monotonic()

    def start(self):
        self.at = time.monotonic()

    def done(self, part):
        now = time.monotonic()
        self.add(part, now - self.at)
        self.at = now

    def add(self, part, seconds):
        self.parts[part] = self.parts.get(part, 0.0) + seconds

    def line(self, stacks):
        """"10 stacks in 24.1 s, 2.41 s each: double click 1.32, bag read 0.41, ..." (the slowest first)."""
        n, total = max(1, stacks), time.monotonic() - self.began
        each = ", ".join(f"{part} {took / n:.2f}" for part, took in sorted(self.parts.items(), key=lambda p: -p[1])
                         if took / n >= 0.005)
        return f"{stacks} stacks in {total:.1f} s, {total / n:.2f} s each: {each}"


class Cancelled(S.Cancelled):
    """Escape was pressed: stopped after the stack under way."""


def escape_pressed():
    """True if Escape went down since the last call (anywhere: the game has the focus)."""
    return bool(ctypes.windll.user32.GetAsyncKeyState(VK_ESCAPE) & 0x8001)


class Line:
    """One line of the list: an item, the bag slots holding it, and how many in all."""

    def __init__(self, item, name):
        self.item, self.name = item, name
        self.slots, self.count = [], 0

    def __repr__(self):
        return f"Line({self.item}, {self.name!r}, x{self.count}, slots {self.slots})"


def lines(inventory, storable, name_of=lambda item: None):
    """[Line] of the bag's stacks the tank takes (from the inventory {slot: (item, count)}), one
    per item, in bag order."""
    out = {}
    for slot, (item, count) in sorted(inventory.items()):
        if not isinstance(slot, int) or not 0 <= slot < S.BAG_SLOTS or item not in storable or count <= 0:
            continue
        line = out.get(item)
        if line is None:
            line = out[item] = Line(item, name_of(item) or f"Item {item}")
        line.slots.append(slot)
        line.count += count
    return list(out.values())


def wait(check, seconds, stop=lambda: False):
    end = time.monotonic() + seconds
    while True:
        if check():
            return True
        if time.monotonic() >= end or stop():
            return False
        time.sleep(POLL)


def action_phase(g):
    """A function giving your character's action phase now (None when it can't be read), or None
    if your character's record can't be found."""
    try:
        record = g.reads.entity_records(g.reads.me())[0]
    except Exception:
        record = None
    if not record:
        return None

    def phase():
        action = E.read_action(g.m, record)
        return action[0] if action else None
    return phase


def store(g, items, progress=None, stop=lambda: False, name_of=lambda item: None,
          store_wait=STORE_WAIT, gap=GAP, phase=None, cast_start_wait=CAST_START_WAIT, idle_wait=IDLE_WAIT,
          full_grace=FULL_GRACE, bag_unreadable=BAG_UNREADABLE):
    """Store every stack in the bag of the items `items` (in that order) with the TankGame `g`;
    return (stacks stored, [names of the items skipped]). `progress(done, total, name)` before
    each stack. Cancelled if `stop()`. `phase()`: your character's action phase (action_phase),
    for the pace; None: a fixed `gap` between stacks.

    A read of the bag that fails (the game changed it while it was read: no two reads agreed) is
    tried again; while waiting on a stack the last good read stands in meanwhile. Only a bag that
    can't be read for `bag_unreadable` seconds stops the run (S.Stop), never one failed read."""
    last = {"bag": None, "failing": None, "at": -JUST_READ}
    times = Times()

    def bag(fresh=False):
        """The bag's slots {slot: (item, count)}. `fresh`: a read made now (the stack to
        double-click next is picked from it), never the last good one."""
        while True:
            try:
                now = {s: v for s, v in (g.reads.inventory() or {}).items()
                       if isinstance(s, int) and 0 <= s < S.BAG_SLOTS}
            except Exception as e:
                t = time.monotonic()
                if last["failing"] is None:
                    last["failing"] = t
                    log.debug("the bag didn't read (%s): trying again", e)
                if t - last["failing"] >= bag_unreadable:
                    raise S.Stop(f"your inventory could not be read ({e})") from e
                if not fresh and last["bag"] is not None:
                    return last["bag"]
                time.sleep(POLL)
                continue
            last["bag"], last["failing"], last["at"] = now, None, time.monotonic()
            return now

    def next_bag():
        """The bag to pick the next stack from: the read that saw the last one leave, if just made."""
        return last["bag"] if time.monotonic() - last["at"] < JUST_READ else bag(fresh=True)

    def double_click(slot):
        try:
            g._double_click_item(slot)
        finally:
            took = g.__dict__.get("took") if hasattr(g, "__dict__") else None
            for part, seconds in (took or {}).items():
                times.add(part, seconds)
            times.start()

    def idle():
        return phase() in (IDLE, None)

    def over():
        return phase() == IDLE

    def stored(slot, item, name):
        """After the double click on `slot`, paced by the cast: True once the stack has left the
        bag, False once the cast is over with it still there (full_grace later), or when no cast
        started even after a second double click."""
        gone = lambda: (bag().get(slot) or (None,))[0] != item
        if not wait(lambda: not idle() or gone(), cast_start_wait, stop):
            if stop():
                return wait(gone, store_wait)            # (Escape: the stack under way finishes)
            log.info("%s: no store cast started in bag slot %s: double-clicked once more", name, slot + 1)
            double_click(slot)
            if not wait(lambda: not idle() or gone(), cast_start_wait, stop):
                return gone() or (stop() and wait(gone, store_wait))
        times.done("cast starts")
        wait(lambda: gone() or over(), store_wait)
        return gone() or wait(gone, full_grace)

    total = sum(1 for item, n in bag(fresh=True).values() if item in items and n > 0)
    done, skipped = 0, []
    if not total:
        return done, skipped
    KITS.open_inventory(g)
    for item in items:
        name = name_of(item) or f"Item {item}"
        while True:
            if stop():
                raise Cancelled("stopped (Escape)")
            times.start()
            slot = next((s for s, (it, n) in sorted(next_bag().items()) if it == item and n > 0), None)
            times.done("bag read")
            if slot is None:
                break
            if progress:
                progress(done, max(total, done + 1), name)
            if phase is not None:
                wait(idle, idle_wait, stop)              # (the last cast over; the first stack: whatever ran)
                times.done("cast ends")
            double_click(slot)
            if phase is None:
                ok = wait(lambda: (bag().get(slot) or (None,))[0] != item, store_wait)
            else:
                ok = stored(slot, item, name)
            times.done("stack gone")
            if not ok:
                log.info("%s stayed in bag slot %s: skipped (tank full, or the cast was interrupted)",
                         name, slot + 1)
                skipped.append(name)
                break
            done += 1
            if phase is None:
                time.sleep(gap)
    if done:
        log.info("Store in Tank: %s", times.line(done))
    return done, skipped


def run(pid, items, storable, progress=None, stop=lambda: False, notify=None, name_of=lambda item: None):
    """Store in tank on client `pid` (in its own thread): (stacks stored, [items skipped])."""
    with S.TankGame(G.Game(pid)) as g:
        g.begin_command()
        g.allow_items(storable)
        g.pause_with(notify, stop)
        phase = action_phase(g)
        if phase is None:
            log.info("your character's action can't be read: a fixed %.1fs between stacks", GAP)
        return store(g, items, progress, stop, name_of, phase=phase)


def summary(done, skipped):
    """What the button says when a run ends."""
    text = (f"Stored {done} stacks" if done != 1 else
            f"Stored {done} stack") if done else "Nothing was stored"
    if skipped:
        text += f". Skipped {', '.join(skipped[:2])}{'…' if len(skipped) > 2 else ''} (tank full?)"
    return text


def learn(app, tree_items):
    """New storable items from the tank list `tree_items` (the Material Tank's, read while it's
    open): kept in the settings for all characters. True if any were new."""
    learned = app.settings.get("tank_items_learned") or []
    new = TI.learn(tree_items, learned)
    if not new:
        return False
    app.settings["tank_items_learned"] = sorted({int(i) for i in learned} | new)
    app.save_settings()
    log.info("the Material Tank takes %s more item(s) now: %s", len(new), sorted(new))
    return True


def storable(app):
    return TI.storable(app.settings.get("tank_items_learned") or [])

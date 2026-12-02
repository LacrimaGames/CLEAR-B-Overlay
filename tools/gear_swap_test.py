"""The gear-swap test: a live test of quick equip (safety.EquipGame / EquipInput, equip.run) in a
running game, for debugging. It switches one character between two of its gear sets, over and
over, with the app's own code, and after every switch checks that no item is gone or changed and
that no item outside the two sets has moved at all; on anything like that it stops at once.

Before you start:
  - CLEAR-B Overlay closed (the test does the equipping itself);
  - the character logged in, standing next to the Item Depository's NPC (Terminelle: the test
    talks to her and picks her first option, the depository, each time it needs the boxes);
  - two gear sets saved for the character in the app (the first two are used); best with one set
    worn and the other's pieces in depository boxes, so every switch goes through the boxes;
  - hands off the mouse and keyboard (moving the mouse pauses quick equip; F12 stops the test).

Run it (Python 3.14, from the project folder):
  py -3.14 tools/gear_swap_test.py --character "Name" threshold            # the fastest safe pace
  py -3.14 tools/gear_swap_test.py --character "Name" endurance --runs 1000

  threshold: one run per pace, faster each time (--paces), then halving the gap between the
             fastest pace that worked and the slowest that failed, for --runs runs (default 10).
  endurance: --runs runs (default 1000), --every runs per pace, the paces getting faster; a pace
             failing more than once: back one step, and no faster again.
  (a pace scales quick equip's fixed pauses: safety.PACE["factor"]; the app uses 0.35)

Its log and a JSON summary go to %LOCALAPPDATA%\\CLEAR-B Overlay\\gear_swap_test\\ (outside the
project: they hold your item numbers). The program's own log lines are in it too ("[app]").
"""
import argparse
import ctypes
import json
import logging
import math
import os
import struct
import subprocess
import sys
import time
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from imagine_overlay import bazaar as BZ, equip as E, safety as S, storage  # noqa: E402
from imagine_overlay.bundle import game as G, input_ as I, memory as M, reads as RD  # noqa: E402
from imagine_overlay.repair import kits as KITS  # noqa: E402

DEPOSITORY_NPC, DEPOSITORY_OPTION = 213, (0, 86)    # Terminelle; her first option: the depository
NPC_REACH = 600                  # how near the depository's NPC must be
RUN_MOST = 240.0                 # seconds a switch may take before it is cancelled
FAIL_SHARE = 0.02                # endurance: a pace with more failed runs than this: no faster
STUCK = 3                        # failed runs in a row: the test stops
SHIPPED_PACE = S.PACE["factor"]
THRESHOLD_PACES = [1.0, 0.7, 0.5, 0.35, 0.25, 0.18, 0.12, 0.08, 0.05, 0.03]
OUT = os.path.join(storage.DATA_DIR, "gear_swap_test")
user32 = ctypes.windll.user32


class Abort(Exception):
    pass


# ---------------------------------------------------------------- the log

class Log:
    def __init__(self, folder):
        os.makedirs(folder, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        self.path = os.path.join(folder, f"gear_swap_test-{stamp}.log")
        self.summary = os.path.join(folder, f"gear_swap_test-{stamp}.json")
        handler = logging.FileHandler(self.path, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s   [app] %(levelname)s %(message)s", "%H:%M:%S"))
        logging.getLogger("equip").addHandler(handler)
        logging.getLogger("equip").setLevel(logging.INFO)

    def __call__(self, *parts):
        line = time.strftime("%H:%M:%S ") + " ".join(str(p) for p in parts)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        print(line, flush=True)

    def save(self, results):
        with open(self.summary, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=1)


def f12():
    return bool(user32.GetAsyncKeyState(0x7B) & 0x8000)


# ---------------------------------------------------------------- reading (read-only)

def game_pids():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq ImagineClient.exe", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True).stdout
    return [int(line.split('","')[1]) for line in out.splitlines() if line.startswith('"')]


def find_client(character):
    """The game client the character is logged in on."""
    for pid in game_pids():
        try:
            mem = M.Memory(pid)
            try:
                if RD.Reads(mem).character_name() == character:
                    return pid
            finally:
                mem.close()
        except Exception:
            continue
    raise Abort(f"{character} isn't logged in on any game client")


def gear_sets(settings, character):
    with open(settings, encoding="utf-8") as f:
        s = json.load(f)
    sets = E.clean_sets(s.get("characters", {}).get(character, {}).get("gear_sets", []))
    if len(sets) < 2:
        raise Abort(f"{character} has {len(sets)} gear set(s) in {settings}: two are needed")
    return sets[:2]


class Reader:
    """Everything the test reads: bag, worn gear, boxes, posted items, where each item is."""

    def __init__(self, pid):
        self.pid = pid
        self.mem = M.Memory(pid)
        self.reads = RD.Reads(self.mem)
        self.own = M.Memory(pid)
        self.own_reads = RD.Reads(self.own)
        self.head = None
        self._looked = time.monotonic()
        self._find_head()                    # (nothing worn: found once something is)
        holders = BZ.find_post(pid, self.mem)
        best, self.holder = None, None
        for h in holders:
            try:
                got = BZ.read_boxes(self.mem, h, full=True)
            except Exception:
                got = None
            if got is not None and (best is None or sum(map(len, got)) > sum(map(len, best))):
                best, self.holder = got, h
        if self.holder is None:
            raise Abort("the depository's data wasn't found")
        self.holders = holders

    def bag(self):
        return E.read_bag(self.own_reads, self.own)

    def _find_head(self):
        self.head = E.find_worn_head(self.pid, self.mem, {p.instance for p in self.bag().values()})

    def worn(self):
        if self.head is None:
            # (nothing worn: the search, which needs a worn piece, at most every 10 s)
            if time.monotonic() - self._looked < 10:
                return {}
            self._looked = time.monotonic()
            self._find_head()
            if self.head is None:
                return {}
        return E.walk_worn(self.mem, self.head) or {}

    def boxes(self, full=True):
        return BZ.read_boxes(self.mem, self.holder, full)

    def box_instances(self):
        """{(box, slot): (item, instance, count)} of every box."""
        out = {}
        at = self.holder - BZ.BOXES_BEFORE_POST
        for b in range(BZ.BOXES):
            head, _ = struct.unpack("<2I", self.mem.read(at + BZ.BOX_ENTRY * b, 8))
            todo, seen = [struct.unpack("<I", self.mem.read(head + 4, 4))[0]], {head}
            while todo:
                n = todo.pop()
                if n in seen or not n:
                    continue
                seen.add(n)
                raw = self.mem.read(n, BZ.RECORD_AT + 28)
                left, _, right = struct.unpack_from("<3I", raw)
                slot, _, _, item, instance = struct.unpack_from("<5I", raw, BZ.RECORD_AT)
                cnt = struct.unpack_from("<H", raw, BZ.RECORD_AT + BZ.COUNT_AT)[0]
                out[(b, slot)] = (item, instance, cnt or 1)
                todo += [left, right]
        return out

    def posted(self):
        items, _ = BZ.posted_items(self.mem, self.holders)
        return items

    def snapshot(self):
        """{instance: (item, count)} of every item in the bag (worn gear included) and the boxes."""
        out = {p.instance: (p.item, p.count) for p in self.bag().values()}
        for (item, instance, cnt) in self.box_instances().values():
            out[instance] = (item, cnt)
        return out

    def places(self):
        """{instance: ("bag", slot) or ("box", box, slot)}."""
        out = {p.instance: ("bag", slot) for slot, p in self.bag().items()}
        for (b, slot), (item, instance, cnt) in self.box_instances().items():
            out[instance] = ("box", b, slot)
        return out

    def nearest_npc(self):
        at = self.reads.position(self.reads.me())
        best = None
        for n in self.reads.npcs():
            d = math.hypot(n["currentX"] - at["x"], n["currentY"] - at["y"])
            if best is None or d < best[0]:
                best = (d, n)
        return best


def compare(before, after):
    """[(what, instance, ...)]: items gone, or changed (another item, another count)."""
    problems = []
    for inst, v in before.items():
        if inst not in after:
            problems.append(("gone", inst, v))
        elif after[inst] != v:
            problems.append(("changed", inst, v, after[inst]))
    return problems


# ---------------------------------------------------------------- the depository

def depository_open(g):
    m = types.SimpleNamespace(reads=g.reads, m=object.__getattribute__(g, "_game").m)
    return S.EquipInput(m, None, None, gui=I.Gui(m.m)).depository_open()


def open_depository(raw, reader):
    """Talk to the depository's NPC (the nearest NPC) and choose its first option, checked to be
    the depository's. Anything else: Abort."""
    d, npc = reader.nearest_npc()
    if npc["npcID"] != DEPOSITORY_NPC or d > NPC_REACH:
        raise Abort(f"the nearest NPC isn't the depository's (npc {npc['npcID']}, {d:.0f} away)")
    entity = npc["entityID"]
    raw.begin_command()
    raw.talk(entity)
    end = time.monotonic() + 15
    while time.monotonic() < end:
        dlg = raw.reads.dialogue()
        if not dlg or dlg.get("entity") != entity:
            time.sleep(0.2)
            continue
        if dlg.get("choices"):
            if tuple(dlg["choices"][0]) != DEPOSITORY_OPTION:
                raise Abort(f"the NPC's first option isn't the depository: {dlg['choices'][:2]}")
            raw._answer_menu(dlg, 0)
            return
        raw._answer_bubble(dlg, 5)
        time.sleep(0.3)
    raise Abort("the NPC's options didn't come")


# ---------------------------------------------------------------- one switch

class Test:
    def __init__(self, character, settings, log):
        self.log = log
        self.pid = find_client(character)
        self.sets = gear_sets(settings, character)
        self.reader = Reader(self.pid)
        self.baseline = E._fresh(self.reader.snapshot, 15)
        pieces = {p[2] for s in self.sets for p in s["pieces"]}
        self.others = {i: w for i, w in E._fresh(self.reader.places, 15).items() if i not in pieces}
        self.results = []
        log(f"{character}: sets {[s['name'] for s in self.sets]}, {len(self.baseline)} items tracked, "
            f"{len(self.others)} not in a set (none of them may move)")

    def switch(self, n, pace):
        """One switch, to the set not fully worn, at `pace`: its result (logged); Abort if an item
        is gone or changed, or one not in a set moved."""
        S.PACE["factor"] = pace
        r = self.reader
        worn, bag = E._fresh(r.worn, 15), E._fresh(r.bag, 15)
        target = next((s for s in self.sets if not {p[2] for p in s["pieces"]} <= set(worn.values())),
                      self.sets[n % 2])
        planned = E.plan(target["pieces"], worn, bag, E._fresh(r.boxes, 15), E._fresh(r.posted, 15))
        from_boxes = sum(1 for p in planned if p.status == E.BOX)
        started = time.monotonic()
        stop = lambda: f12() or time.monotonic() > started + RUN_MOST
        report, error = [], None
        try:
            with S.EquipGame(G.Game(self.pid)) as g:
                raw = object.__getattribute__(g, "_game")
                if from_boxes and not depository_open(g):
                    open_depository(raw, r)

                def box_item(box, slot):
                    got = r.boxes(full=False)
                    return next((item for s_, item, _ in got[box] if s_ == slot), None) if got else None
                g.begin_command()
                inp = S.equip_input(g, box_item)
                report = E.run(g, inp, planned, r.worn, r.bag, [], progress=lambda t: self.log("  ", t),
                               open_inventory=lambda: KITS.open_inventory(g), stop=stop)
        except Abort:
            raise
        except Exception as e:
            error = f"{type(e).__name__}: {e}"
        took = time.monotonic() - started
        problems = compare(self.baseline, E._fresh(r.snapshot, 15))
        now = E._fresh(r.places, 15)
        problems += [("an item not in a set moved", i, w, now.get(i)) for i, w in self.others.items()
                     if now.get(i) != w]
        if problems:
            self.results.append({"run": n + 1, "pace": pace, "took": round(took, 2), "problems": str(problems)})
            raise Abort(f"!!! items gone, changed or moved: {problems}")
        worn_now = set(E._fresh(r.worn, 15).values())
        ok = all(p[2] in worn_now for p in target["pieces"]) and not error
        failed = [why for _, why in report if why]
        result = {"run": n + 1, "pace": pace, "took": round(took, 2), "ok": ok, "set": target["name"],
                  "from_boxes": from_boxes, "failed": failed, "error": error}
        self.results.append(result)
        self.log(f"run {n + 1}: {target['name']} ({from_boxes} from boxes) at pace {pace}: "
                 f"{'OK' if ok else 'FAILED'} in {took:.1f} s", failed or "", error or "")
        self.log.save(self.results)
        return result


# ---------------------------------------------------------------- the two tests

def threshold(test, runs, paces):
    """The fastest pace that works: one run per pace, faster each time; after a failure, halving
    the gap between the fastest that worked and the slowest that failed."""
    worked, failed = None, None
    queue = list(paces)
    for n in range(runs):
        if f12():
            test.log("F12: stopped")
            break
        if failed is None and queue:
            pace = queue.pop(0)
        elif failed is not None and worked is not None:
            pace = round((worked + failed) / 2, 3)
            if abs(worked - failed) < 0.02:
                pace = worked                 # (close enough: the rest confirm it)
        else:
            pace = worked or paces[-1]
        ok = test.switch(n, pace)["ok"]
        if ok and (worked is None or pace < worked):
            worked = pace
        if not ok and (failed is None or pace > failed):
            failed = pace
        if failed is not None and worked is not None and failed >= worked:
            worked = None                    # (failing at a pace that worked, or slower: not safe)
            for r in test.results:
                if r.get("ok") and r["pace"] > failed and (worked is None or r["pace"] < worked):
                    worked = r["pace"]
    by_pace = {}
    for r in test.results:
        by_pace.setdefault(r["pace"], []).append(r)
    clean = [p for p, rs in by_pace.items() if all(r.get("ok") for r in rs)]
    bad = [p for p, rs in by_pace.items() if not all(r.get("ok") for r in rs)]
    # (the threshold: the fastest pace with every run OK and no failure at it or any slower pace)
    safe = [p for p in clean if not any(b >= p for b in bad)]
    test.log("threshold: fastest pace with no failure at it or slower:", min(safe) if safe else None,
             "| slowest pace that failed:", max(bad) if bad else None)
    for p, rs in sorted(by_pace.items(), reverse=True):
        test.log(f"  pace {p}: {sum(1 for r in rs if r.get('ok'))}/{len(rs)} OK, "
                 f"{sum(r['took'] for r in rs) / len(rs):.1f} s per switch")


def endurance(test, runs, every):
    paces = [round(1 - 0.05 * i, 2) for i in range(20)]
    pace_i, floor_i, in_row = 0, len(paces) - 1, 0
    for n in range(runs):
        if f12():
            test.log("F12: stopped")
            break
        if n and n % every == 0 and pace_i < floor_i:
            pace_i += 1
        ok = test.switch(n, paces[pace_i])["ok"]
        in_row = 0 if ok else in_row + 1
        at_pace = [r for r in test.results if r.get("pace") == paces[pace_i]]
        if pace_i > 0 and sum(1 for r in at_pace if not r.get("ok")) > max(1, FAIL_SHARE * len(at_pace)):
            floor_i = pace_i = pace_i - 1
            test.log(f"failures at pace {paces[pace_i + 1]}: back to {paces[pace_i]}, and no faster")
        if in_row >= STUCK:
            test.log(f"{STUCK} failed runs in a row: stopping")
            break


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["threshold", "endurance"])
    ap.add_argument("--character", required=True)
    ap.add_argument("--settings", default=os.path.join(storage.DATA_DIR, "settings.json"))
    ap.add_argument("--runs", type=int)
    ap.add_argument("--every", type=int, default=10, help="endurance: runs per pace")
    ap.add_argument("--paces", type=lambda s: [float(x) for x in s.split(",")], default=THRESHOLD_PACES,
                    help="threshold: the paces tried first, slowest first (comma-separated)")
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args()
    log = Log(a.out)
    log(f"gear swap test, {a.mode}; log: {log.path}")
    try:
        test = Test(a.character, a.settings, log)
        if a.mode == "threshold":
            threshold(test, a.runs or 10, a.paces)
        else:
            endurance(test, a.runs or 1000, a.every)
        ok = sum(1 for r in test.results if r.get("ok"))
        log(f"done: {len(test.results)} runs, {ok} OK")
    except Abort as e:
        log("ABORTED:", e)
        return 1
    except Exception as e:
        log("CRASHED:", type(e).__name__, e)
        raise
    finally:
        S.PACE["factor"] = SHIPPED_PACE
    return 0


if __name__ == "__main__":
    sys.exit(main())

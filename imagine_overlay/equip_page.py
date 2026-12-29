"""The Gear sets tab: quick equip's sets per character (equip.py), and the run that puts one on.

Left: the character's sets, Save current gear (with a name), each set to pick. Right: the picked
set's pieces, each with where it is now (worn, in the bag, in which depository box, in your
bazaar, not found), read every 2 seconds while the tab shows; Equip set; Rename; Delete; and,
after a run, what was equipped and what wasn't, and why.
"""
import logging
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk

from . import ready as R
from . import depot_memory as DM, enchants, equip as E, problems as P, safety as S, theme as T
from .gear import _known_names

log = logging.getLogger("equip")
POLL_MS = 150
READ_EVERY = 2.0
READY_EVERY = 2.0                   # seconds a read for the greyed-out buttons is kept
STATUS = {E.WORN: ("worn", T.GREEN), E.BAG: ("in your inventory", T.MUTED), E.BOX: ("box: {box}", T.ACCENT_HI),
          E.POSTED: ("in your bazaar", T.PINK), E.MISSING: ("not found", T.RED)}


SETUP = E.SETUP                     # running_set while the depository setup runs
FINDING_DEPOSITORY = "Reading your depository from the game…"


def item_name(item):
    return _known_names().get(str(item), f"Item {item}")


def result(name, report):
    """A run's result for the gear sets bar (equip.Status): DONE, or FAILED with each piece that
    wasn't put on and why (a line per reason)."""
    lines, failed = summary(report)
    tried = [p for p, why in report if p.status != E.WORN]
    if not failed:
        return E.Status(E.DONE, f"{name} equipped", lines[0], count=1, total=1)
    return E.Status(E.FAILED, f"{name}: {len(failed)} of {len(tried) or len(failed)} items could not be "
                                  "equipped",
                    "\n".join(line.lstrip("✗ ") for line in lines[1:]))


def summary(report):
    """(lines, failed) of a run's report: what was equipped, then each piece that wasn't, and why."""
    on = [p for p, why in report if why is None and p.status == E.WORN]
    done = [p for p, why in report if why is None and p.status != E.WORN]
    failed = [(p, why) for p, why in report if why]
    first = (f"Equipped {len(done)}" if done else "No items were equipped" if failed else "Nothing to equip") + \
        (f" · {len(on)} already equipped" if on else "") + "."
    by_why = {}                              # (pieces with the same reason: one line, the reason once)
    for p, why in failed:
        by_why.setdefault(why, []).append(item_name(p.item))
    return [first] + [f"✗ {', '.join(names)}: {why}" for why, names in by_why.items()], failed


class GearPage:
    def __init__(self, app, parent):
        self.app = app
        self.q = queue.Queue()
        self.running = None                  # the client while a run is under way
        self.worn = {}                       # {pid: equip.Worn}
        self.mems = {}                       # {pid: (Memory, Reads)}: the bag's own reading
        self.picked = 0
        self.renaming = None                 # the name field while a set is renamed
        self.planned = None
        self.read_at = 0.0
        self.report = None
        self.notify = None                   # while a run started from the gear sets bar: its say()
        self.running_set = None              # the name of the set being put on
        self.stopping = threading.Event()    # set: the run is cancelled (the same set clicked again)

        self.frame, content = T.scrolled(parent)
        row = tk.Frame(content, bg=T.BG)
        row.pack(fill="both", expand=True)
        row.columnconfigure(0, weight=2, uniform="g")
        row.columnconfigure(1, weight=3, uniform="g")
        left, right = tk.Frame(row, bg=T.BG), tk.Frame(row, bg=T.BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        body = app._section(left, "Gear Swapper", "Save your current gear as a set and equip it again with one "
                                                  "click. Items in your inventory are equipped directly. Items "
                                                  "in depository boxes are withdrawn first (the replaced items "
                                                  "are stored in the box). Missing items are skipped. Keep your "
                                                  "hands off the mouse while the swap runs.")
        # (the gear sets bar's own ⚙ switches it off, and then isn't there to switch it on again:
        # reported. Here it can always be switched on, for the picked character)
        self.v_bar = tk.BooleanVar(value=True)
        ttk.Checkbutton(body, text="Show the gear sets bar in-game", style="Card.TCheckbutton",
                        variable=self.v_bar, command=self.save_bar).grid(row=2, column=0, columnspan=4,
                                                                          sticky="w", pady=3)
        names = tk.Frame(body, bg=T.CARD)
        names.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(6, 4))
        self.v_name = tk.StringVar()
        field = ttk.Entry(names, textvariable=self.v_name, width=18)
        save = ttk.Button(names, text="Save Current Gear", style="Accent.TButton", command=self.save_current)
        save.pack(side="right", padx=(6, 0))              # (first: in a narrow window the field gives way)
        field.pack(side="left", fill="x", expand=True)
        T.guard(save, lambda: self.why_not_save(self.client()))
        self.sets_box = tk.Frame(body, bg=T.CARD)
        self.sets_box.grid(row=4, column=0, columnspan=4, sticky="ew", pady=(4, 0))
        self.note = T.paragraph(body, "", fg=T.FAINT, font=T.FONT_SMALL)
        self.note.grid(row=5, column=0, columnspan=4, sticky="ew", pady=(6, 0))
        body.columnconfigure(0, weight=1)

        self.detail = app._section(left, "Set", None)
        from . import tool_previews as TP        # (here: it imports the overlays, which import this)
        self.preview = TP.GearPreview(app, right)
        head = tk.Frame(self.detail, bg=T.CARD)
        head.grid(row=0, column=0, columnspan=4, sticky="ew")
        for w in self.detail.grid_slaves(row=0):
            if w is not head:
                w.destroy()
        self.title = T.label(head, "", font=T.FONT_HEAD)
        ttk.Button(head, text="Delete", style="Small.TButton", command=self.delete).pack(side="right")
        ttk.Button(head, text="Rename", style="Small.TButton", command=self.rename).pack(side="right", padx=(0, 6))
        self.title.pack(side="left")                      # (last: a long name gives way, not the buttons)
        self.rows = tk.Frame(self.detail, bg=T.CARD)
        self.rows.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(8, 0))
        self.hint = T.paragraph(self.detail, "", fg=T.FAINT, font=T.FONT_SMALL)
        self.hint.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(8, 0))
        buttons = tk.Frame(self.detail, bg=T.CARD)
        buttons.grid(row=4, column=0, columnspan=4, sticky="e", pady=(8, 0))
        self.equip_button = ttk.Button(buttons, text="Equip Set", style="Accent.TButton", command=self.equip)
        self.equip_button.pack(side="right")
        T.guard(self.equip_button, lambda: self.why_not_equip(self.client(), self.current_set()))
        self.result = T.paragraph(self.detail, "", font=T.FONT_SMALL)
        self.result.grid(row=5, column=0, columnspan=4, sticky="ew", pady=(8, 0))
        self.detail.columnconfigure(0, weight=1)
        self.frame.after(POLL_MS, self.poll)

    # ------------------------------------------------------------ the character's sets

    def settings(self):
        name = self.app.current
        return self.app.char_settings(name) if name else {}

    def sets(self):
        return self.sets_of(self.app.current)

    def sets_of(self, name):
        """The sets of character `name`: the very list kept in its settings, the same dicts every
        time (so a change made through one, the gear sets bar's ⚙ say, is kept). Checked once."""
        if not name:
            return []
        s = self.app.char_settings(name)
        sets = s.get("gear_sets", [])
        checked = self.__dict__.setdefault("checked_sets", {})
        if checked.get(name) is not sets:
            sets = s["gear_sets"] = E.clean_sets(sets)
            checked[name] = sets
        return sets

    def save_worn(self, client, name=None, icon=E.DEFAULT_ICON, index=None):
        """Save what `client`'s character wears now as a new set (`index` None) or into set
        `index` (Overwrite). Returns what to say."""
        try:
            worn, bag, _, _ = self._read(client)
        except Exception as e:
            return f"Could not read your gear: {e}"
        reader = self.worn.get(getattr(client, "pid", None))
        if worn is None and reader is not None and reader.none_found():
            worn = {}                     # (nothing worn to find the worn gear by)
        if worn is None:
            return ("Reading your equipped gear from the game. The first scan may take a moment; try again in a "
                    "few seconds.")
        if not worn:
            return "You have no gear equipped to save. Equip the set in-game first."
        sets = self.sets_of(client.name)
        if index is None:
            if len(sets) >= E.MOST_SETS:
                return f"You can save up to {E.MOST_SETS} sets. Delete one first."
            name = E.unique_name(name, sets) if name else E.next_set_name(sets)
            sets.append(E.set_from_worn(name, worn, bag, icon))
            said = f"Saved {name}: {len(sets[-1]['pieces'])} items."
        else:
            if not 0 <= index < len(sets):
                return "That set no longer exists."
            old = sets[index]
            sets[index] = E.set_from_worn(old["name"], worn, bag, old.get("icon", icon))
            said = f"{old['name']} was updated with your current gear: {len(sets[index]['pieces'])} items."
        self.app.save_settings()
        if client.name == self.app.current:
            self.planned, self.report, self.read_at = None, None, 0.0
            self.show_sets()
            self.show_set()
        return said

    # ------------------------------------------------------------ ready or not (greyed out)

    def state_of(self, client):
        """(worn, bag, boxes, posted) of `client`, read at most every READY_EVERY seconds (for
        the greyed-out buttons), or None if it can't be read."""
        cache = self.__dict__.setdefault("ready_cache", {})
        pid = getattr(client, "pid", None)
        got = cache.get(pid)
        if got is not None and time.monotonic() - got[0] < READY_EVERY:
            return got[1]
        try:
            data = self._read(client)
        except Exception as e:
            log.debug("gear sets: can't read for the buttons: %s", e)
            data = None
        cache[pid] = (time.monotonic(), data)
        return data

    def _worn_now(self, client, data):
        """What's worn ({} if nothing), or a reason it isn't known yet."""
        worn = data[0]
        if worn is None:
            reader = self.worn.get(getattr(client, "pid", None))
            if reader is not None and reader.none_found():
                return {}
            return "Reading your gear from the game…"
        return worn

    def why_not_equip(self, client, s, bar=False):
        """Why set `s` can't be put on for `client` now (greyed out), or None. `bar`: for the gear
        sets bar, where the set being put on stays clickable (to cancel it)."""
        why = R.logged_in(client)
        if why:
            return why
        if s is None:
            return "Select a set first"
        if self.running is not None and not bar:
            return "A gear set is being equipped. Wait for it to finish, or select it on the bar again to cancel"
        why = R.busy(self.app, "gear")
        if why:
            return why
        data = self.state_of(client)
        if data is None:
            return "Could not read your gear. Try again in a moment"
        worn = self._worn_now(client, data)
        if isinstance(worn, str):
            return worn
        _, _, boxes, _ = data
        planned = self._plan_shown(client, s, worn, data)
        if planned and all(p.status == E.WORN for p in planned):
            return "Already equipped"
        boxes_known = bool(boxes) and any(boxes)
        if not boxes_known and any(p.status == E.MISSING for p in planned):
            return ("Open the Item Depository by speaking to its NPC or using the Remote Item Depository skill. "
                    "This lets the app locate items in your boxes.")
        if not any(p.status in (E.BAG, E.BOX) for p in planned):
            return "None of the items are available. They are listed in your bazaar or could not be found"
        if any(p.status == E.BOX for p in planned) and self.finding_depository(client):
            return FINDING_DEPOSITORY
        return None

    def _plan_shown(self, client, s, worn, data):
        """Where set `s`'s pieces are by the read `data` (state_of), for the greyed-out buttons: worked
        out once for each read. The gear sets bar asks for every set several times each time it is
        drawn, and one look through all boxes takes about a millisecond. (Equipping plans anew, from
        a read of its own: equip().)"""
        plans = self.__dict__.setdefault("plans_shown", {})
        pid = getattr(client, "pid", None)
        got = plans.get(pid)
        if got is None or got[0] is not data or got[1] != worn:
            got = plans[pid] = (data, dict(worn), {})
        pieces = tuple(map(tuple, s["pieces"]))
        if pieces not in got[2]:
            _, bag, boxes, posted = data
            got[2][pieces] = E.plan(s["pieces"], worn, bag, boxes, posted)
        return got[2][pieces]

    def finding_depository(self, client):
        """Whether `client`'s depository isn't found in the game's memory (yet, or again after
        re-entering the game): only the game's empty look-alike, never yours, would be read."""
        post = getattr(getattr(client, "prices", None), "post", None)
        return post is not None and not post.found_yours()

    def why_not_save(self, client):
        """Why what `client` wears can't be saved as a set now (Save, Create quick set, Overwrite)."""
        why = R.logged_in(client) or R.busy(self.app)
        if why:
            return why
        data = self.state_of(client)
        if data is None:
            return "Could not read your gear. Try again in a moment"
        worn = self._worn_now(client, data)
        if isinstance(worn, str):
            return worn
        if not worn:
            return "You have no gear equipped to save. Equip the set in-game first."
        return None

    def delete_set(self, name, index):
        sets = self.sets_of(name)
        if not 0 <= index < len(sets):
            return ""
        gone = sets.pop(index)
        self.app.save_settings()
        if name == self.app.current:
            self.picked = min(self.picked, max(0, len(sets) - 1))
            self.load()
        return f"Deleted {gone['name']}."

    def client(self):
        return next((c for c in list(self.app.clients.values()) if c.name and c.name == self.app.current), None)

    def load(self):
        """Another character picked (or its settings loaded): show its sets."""
        self.picked, self.planned, self.report, self.read_at = 0, None, None, 0.0
        self.sync_bar()
        self.show_sets()
        self.show_set()

    def sync_bar(self):
        """The "Show the gear sets bar" tick as the picked character has it (its ⚙ may have changed it)."""
        s = self.settings()
        on = bool(s.get("gear_sets_enabled", True)) if s else True
        if self.v_bar.get() != on:
            self.v_bar.set(on)

    def save_bar(self):
        """The tick: the picked character's gear sets bar shown over the game, or not."""
        s = self.settings()
        if not s:
            return
        s["gear_sets_enabled"] = bool(self.v_bar.get())
        self.app.save_settings()
        log.info("gear sets bar %s for the picked character", "shown" if s["gear_sets_enabled"] else "hidden")

    def show_sets(self):
        for w in self.sets_box.winfo_children():
            w.destroy()
        sets = self.sets()
        if not sets:
            T.label(self.sets_box, "No sets yet. Equip your gear in the game, enter a name above, and select "
                                   "Save Current Gear.",
                    fg=T.FAINT, wraplength=260, justify="left").pack(anchor="w")
        for i, s in enumerate(sets):
            row = T.label(self.sets_box, f"{s['name']}  ·  {len(s['pieces'])} items", anchor="w", cursor="hand2",
                          bg=T.CARD_HI if i == self.picked else T.CARD, padx=8, pady=5)
            row.pack(fill="x", pady=1)
            row.bind("<Button-1>", lambda e, k=i: self.pick(k))

    def pick(self, i):
        self.picked, self.planned, self.report, self.read_at = i, None, None, 0.0
        self.show_sets()
        self.show_set()

    def current_set(self):
        sets = self.sets()
        return sets[self.picked] if 0 <= self.picked < len(sets) else None

    def _read(self, client):
        """(worn, bag, boxes, posted) of `client` now; worn None while it's being found."""
        from .bundle import memory as M, reads as RD
        if client.pid not in self.mems:
            mem = M.Memory(client.pid)
            self.mems[client.pid] = (mem, RD.Reads(mem))
        mem, reads = self.mems[client.pid]
        bag = E.read_bag(reads, mem)
        worn_reader = self.worn.setdefault(client.pid, E.Worn(client))
        worn = worn_reader.read({p.instance for p in bag.values()}, E.marked(bag))
        prices = getattr(client, "prices", None)
        post = getattr(prices, "post", None)
        live, loaded = post.boxes_state(full=True) if post else (None, None)   # (None until yours is found)
        boxes = self._remembered(client, live, loaded)
        posted = (post.items() or []) if post else []
        return worn, bag, boxes, posted

    def _remembered(self, client, live, loaded):
        """The boxes: as the game has them where it has them (opened since the game started),
        else as they were last seen (depot_memory, kept per character); None if neither."""
        s = self.app.char_settings(client.name) if client.name else None
        boxes, seen, kept, changed = DM.merge(live, loaded, (s or {}).get("depository_seen") or [])
        if changed and s is not None:
            s["depository_seen"] = kept
            self.app.save_settings()
        self.__dict__.setdefault("box_seen", {})[client.pid] = seen
        return boxes if live is not None or any(boxes) else None

    def last_seen(self, client, box):
        """When box `box` was last seen, for a box the game doesn't have yet (None: it has it)."""
        seen = self.__dict__.get("box_seen", {}).get(getattr(client, "pid", None)) or ()
        return seen[box] if box is not None and box < len(seen) else None

    def save_current(self):
        client = self.client()
        if client is None:
            return self._say("Log in with this character first.")
        before = len(self.sets())
        said = self.save_worn(client, self.v_name.get().strip() or None)
        if len(self.sets()) > before:
            self.v_name.set("")
            self.pick(len(self.sets()) - 1)
        self._say(said)

    def rename(self):
        """The set's title becomes a name field: Enter keeps the new name, Escape the old one."""
        s = self.current_set()
        if s is None or self.renaming is not None:
            return
        var = tk.StringVar(value=s["name"])
        field = ttk.Entry(self.title.master, textvariable=var, width=24)
        self.title.pack_forget()
        field.pack(side="left")
        field.focus_set()
        field.select_range(0, "end")
        self.renaming = field

        def done(keep):
            if self.renaming is not field:
                return
            name = var.get().strip()[:40]
            self.renaming = None
            field.destroy()
            self.title.pack(side="left")
            if keep and name:
                self.current_set()["name"] = name
                self.app.save_settings()
                self.show_sets()
            self.show_set()
        field.bind("<Return>", lambda e: done(True))
        field.bind("<KP_Enter>", lambda e: done(True))
        field.bind("<Escape>", lambda e: done(False))
        field.bind("<FocusOut>", lambda e: done(True))

    def delete(self):
        said = self.delete_set(self.app.current, self.picked)
        if said:
            self._say(said)

    def _say(self, text):
        self.note.configure(text=str(text))

    # ------------------------------------------------------------ the picked set

    def box_name(self, box, name=None):
        settings = self.app.char_settings(name) if name else self.settings()
        names = settings.get("depository_boxes") or []
        return names[box] if box < len(names) else f"Box {box + 1}"

    def show_set(self):
        for w in self.rows.winfo_children():
            w.destroy()
        s = self.current_set()
        self.title.configure(text=s["name"] if s else "No set selected")
        if s is None:
            self.hint.configure(text="")
            return
        planned = {p.gear_slot: p for p in self.planned or ()}
        for r, (gear_slot, item, instance, tarot, soul) in enumerate(sorted(s["pieces"])):
            T.label(self.rows, E.GEAR_SLOTS[gear_slot], fg=T.MUTED).grid(row=r, column=0, sticky="nw", pady=1)
            T.label(self.rows, enchants.full_name(item_name(item), tarot, soul), anchor="w", justify="left",
                    wraplength=260).grid(row=r, column=1, sticky="w", padx=(10, 0))
            p = planned.get(gear_slot)
            if p is None:
                text, color = ("…", T.FAINT)
            else:
                text, color = STATUS[p.status]
                text = text.format(box=self.box_name(p.box) if p.box is not None else "")
                at = self.last_seen(self.client(), p.box) if p.status == E.BOX else None
                if at is not None:
                    text += f" (last seen {DM.age(at)})"
                if p.note and p.status in (E.BAG, E.BOX):
                    text, color = text + " (other tarot/soul stone)", T.PINK
            T.label(self.rows, text, fg=color).grid(row=r, column=2, sticky="ne", padx=(10, 0))
        self.rows.columnconfigure(1, weight=1)
        self.hint.configure(text=self._hint())
        self._show_report()

    def _hint(self):
        if self.planned is None:
            client = self.client()
            return ("Log in with this character to see where each item is." if client is None else
                    "Reading your gear…")
        boxed = [p for p in self.planned if p.status == E.BOX]
        cant = [p for p in self.planned if p.status in (E.POSTED, E.MISSING)]
        todo = [p for p in self.planned if p.status in (E.BAG, E.BOX)]
        parts = []
        if not todo:
            parts.append("Everything is already equipped." if not cant else "Nothing here to put on.")
        if boxed:
            parts.append(f"{len(boxed)} from the depository: keep it open (and its Item Depository List).")
        if cant:
            parts.append(f"{len(cant)} cannot be equipped. The rest will be.")
        if any(self.last_seen(self.client(), p.box) is not None for p in boxed):
            parts.append("Boxes that have not been opened during this game session show their contents from the "
                         "last time they were opened. Their current contents are read when you open them again.")
        else:
            parts.append("The app learns each depository box when you open it. You only need to open each box "
                         "once; its contents are remembered.")
        return " ".join(parts)

    def _show_report(self):
        if not self.report:
            self.result.configure(text="")
            return
        lines, failed = summary(self.report)
        self.result.configure(text="\n".join(lines), fg=T.RED if failed else T.GREEN)

    # ------------------------------------------------------------ equipping

    def equip(self, client=None, s=None, notify=None):
        """Put set `s` on `client`'s character (by default: the tab's character and picked set).
        `notify(text, failed)` (the gear sets bar's) hears how it goes, and the result."""
        if client is None:
            client, s = self.client(), self.current_set()
        say = notify or (lambda text, failed=False: self._say(text))
        if client is None or s is None:
            return say("Log in with this character and select a set.", True)
        if self.running is not None:
            return say("A gear set is already being equipped", True)
        why = R.busy(self.app, "gear")           # (every other tool that uses the mouse in a game)
        if why:
            return say(why, True)
        try:
            worn, bag, boxes, posted = self._read(client)
        except Exception as e:
            return say(f"Could not read your gear: {e}", True)
        if worn is None and self.worn[client.pid].none_found():
            worn = {}                    # (nothing worn to find the list by: so nothing is worn)
            log.info("quick equip: no worn gear found: equipping as if nothing is worn")
        if worn is None:
            return say("Reading your equipped gear from the game. The first scan may take a moment; try again in "
                       "a few seconds.", True)
        planned = E.plan(s["pieces"], worn, bag, boxes, posted)
        if self.finding_depository(client) and any(p.status == E.BOX for p in planned):
            return say(FINDING_DEPOSITORY + " Try again in a few seconds.", True)
        post = getattr(getattr(client, "prices", None), "post", None)
        if not any(p.status in (E.BAG, E.BOX) for p in planned):
            if client.name == self.app.current and s is self.current_set():
                self.planned = planned
                self.show_set()
            cant = [p for p in planned if p.status in (E.POSTED, E.MISSING)]
            return say(f"{s['name']}: {len(cant)} item(s) not available" if cant else f"{s['name']} is already "
                                                                                      "equipped",
                       bool(cant))
        self.running = client
        self.stopping = stop = threading.Event()
        self.running_set = s["name"]
        self.notify = notify
        self.run_args = (client, s, notify)      # (the popup's Scan depository puts it on again)
        self.equip_button.state(["disabled"])
        names = [self.box_name(b, client.name) for b in range(10)]
        q, pid, worn_reader = self.q, client.pid, self.worn[client.pid]
        # (the game took the Gear Swapper's double clicks the last time on this PC, or didn't: equip.run)
        clicks_ok = {"yes": True, "no": False}.get(self.app.settings.get("gear_double_clicks", ""))
        heads = {"head": worn_reader.head}

        def holders():
            # (yours only, never the look-alike; read each time: a search that ends during the run
            # counts at once)
            return post.yours() if post is not None else []

        def work():
            from .bundle import game as G, memory as M, reads as RD
            from .bazaar import read_boxes
            from .repair import kits as KITS
            own = M.Memory(pid)
            own_reads = RD.Reads(own)

            from .bazaar import loaded_boxes

            def box_now(box):
                """The box's items as the game has them now (None while it isn't loaded)."""
                for h in holders():
                    try:
                        got, flags = read_boxes(own, h, full=True), loaded_boxes(own, h)
                    except Exception:
                        continue
                    if got is not None and flags and flags[box]:
                        return got[box]
                return None

            def box_item(box, slot):
                for h in holders():
                    try:
                        got = read_boxes(own, h)
                    except Exception:
                        got = None
                    if got and any(got):
                        return next((item for s_, item, _ in got[box] if s_ == slot), None)
                return None
            try:
                with S.EquipGame(G.Game(pid)) as g:
                    g.begin_command()
                    # (the inventory is opened by the run, once out of the depository: while
                    # it is open, its own Inventory window shows instead)
                    inp = S.equip_input(g, box_item)
                    def worn_read():
                        # (nothing was worn: the list is found once the first piece is on)
                        if heads["head"] is None:
                            bag_now = E.read_bag(own_reads, own)
                            heads["head"] = E.find_worn_head(pid, own, {p.instance for p in bag_now.values()},
                                                             set(worn_reader.stale), E.marked(bag_now))
                            if heads["head"] is None:
                                return {}
                            worn_reader.head = heads["head"]
                        return E.walk_worn(own, heads["head"]) or {}
                    report = E.run(g, inp, planned, worn_read,
                                   lambda: E.read_bag(own_reads, own), names,
                                   progress=lambda text: q.put(("say", text)),
                                   open_inventory=lambda: KITS.open_inventory(g), stop=stop.is_set,
                                   box_now=box_now, clicks_ok=clicks_ok,
                                   clicks_seen=lambda ok: q.put(("clicks", ok)))
            except Exception as e:
                log.exception("quick equip stopped")
                report = [(p, f"stopped: {e}") for p in planned if p.status in (E.BAG, E.BOX)]
            finally:
                try:
                    own.close()
                except Exception:
                    pass
            q.put(("done", report))

        self._say("Equipping… Do not move the mouse.")
        threading.Thread(target=work, name="quick equip", daemon=True).start()

    # ------------------------------------------------------------ the depository setup

    def needs_setup(self, client):
        """Whether a depository box of `client`'s character has never been seen (nothing of it
        remembered yet: the gear sets bar's Setup button, which opens every box once)."""
        if client is None or not getattr(client, "name", None):
            return False
        saved = self.app.char_settings(client.name).get("depository_seen")
        # (looked through once for each time it is saved, a new list then: the bar asks with every draw)
        checked = self.__dict__.setdefault("setup_checked", {})
        shape = [b is None for b in saved] if isinstance(saved, list) else None
        got = checked.get(client.name)
        if got is None or got[0] is not saved or got[1] != shape:
            kept = DM.clean(saved)
            got = checked[client.name] = (saved, shape, len(kept) < DM.BOXES or any(b is None for b in kept))
        return got[2]

    def setup_depository(self, client, notify):
        """The gear sets bar's Setup: every box the game hasn't loaded opened once, in the
        background (equip.setup), so what's in it is remembered. `notify(text, failed)`."""
        if self.running is not None:
            return notify("A gear set is already being equipped", True)
        why = R.busy(self.app, "gear")
        if why:
            return notify(why, True)
        post = getattr(getattr(client, "prices", None), "post", None)
        if post is not None:
            post.check_reentry()                 # (back in the game: not the old boxes)
        holders = post.yours() if post is not None else []     # (never the look-alike)
        if not holders:
            if post is not None:
                post.look_again()                # (starts the search)
            return notify(E.Status(E.WAITING, "Still finding your depository",
                                   E.ITEM_HINT + " Then select Setup again.", picture=E.ITEM_PICTURE))
        self.running, self.running_set, self.notify = client, SETUP, notify
        self.stopping = stop = threading.Event()
        self.equip_button.state(["disabled"])
        q, pid = self.q, client.pid

        def work():
            from .bundle import game as G, memory as M
            from .bazaar import loaded_boxes
            own = M.Memory(pid)

            def loaded():
                best = None
                for h in holders:
                    try:
                        flags = loaded_boxes(own, h)
                    except Exception:
                        flags = None
                    if flags is not None and (best is None or sum(flags) > sum(best)):
                        best = flags
                return best

            def progress(text):
                q.put(("say", text))
            try:
                with S.EquipGame(G.Game(pid)) as g:
                    g.begin_command()
                    inp = S.equip_input(g, lambda box, slot: None)
                    inp.notify, inp.stop = progress, stop.is_set
                    g.pause_with(progress, stop.is_set)
                    result = E.setup(inp, loaded, progress, stop.is_set)
            except Exception as e:
                log.exception("depository setup stopped")
                result = (0, [(None, f"stopped: {e}")])
            finally:
                try:
                    own.close()
                except Exception:
                    pass
            q.put(("setup_done", client, result))

        log.info("%s: depository setup", client.label())
        threading.Thread(target=work, name="depository setup", daemon=True).start()

    def can_scan(self, client):
        """Whether the depository setup can show more of `client`'s boxes: one the game hasn't
        loaded this session (where a moved piece may be), or it can't tell."""
        post = getattr(getattr(client, "prices", None), "post", None)
        if post is None:
            return False
        try:
            _, loaded = post.boxes_state()
        except Exception:
            return True
        return loaded is None or not all(loaded)

    def scan_then_equip(self, client, s, notify=None):
        """The problem popup's Scan depository: the depository setup (every box the game hasn't
        loaded opened once), then set `s` put on again with where its pieces are now."""
        notify = notify or (lambda text, failed=False: self._say(text))
        self.setup_depository(client, notify)
        if self.running is client and self.running_set == SETUP:          # (started)
            self.then_equip = (client, s, notify)

    def _setup_done(self, client, result):
        then = self.__dict__.pop("then_equip", None)
        self.running, self.running_set = None, None
        self.equip_button.state(["!disabled"])
        self.__dict__.get("ready_cache", {}).pop(getattr(client, "pid", None), None)
        try:
            self._read(client)                   # (what's in the boxes now: kept)
        except Exception as e:
            log.debug("depository setup: can't read the boxes: %s", e)
        count, failed = result
        if not failed:
            status = E.Status(E.DONE, f"Depository scanned · {count} boxes", count=1, total=1)
        elif failed[0][0] is None:
            status = E.Status(E.FAILED, "Setup stopped", failed[0][1])
        else:
            status = E.Status(E.FAILED, f"Setup incomplete: {count} of 10 boxes",
                              "\n".join(f"Box {box + 1}: {why}" for box, why in failed))
        self._say(status)
        if self.notify:
            self.notify(status, bool(failed))
            self.notify = None
        self._problems("setup", client, None, [(box, why) for box, why in failed])
        if then is not None and not failed and then[0] is client:
            log.info("%s: the boxes scanned: %s put on again", client.label(), then[1]["name"])
            self.equip(*then)

    def _problems(self, feature, client, name, report, again=None):
        """A popup over the game for what a run couldn't do (each reason once, with its fix);
        none for pieces you cancelled. `again`: (client, set, notify) of the run, for the popup's
        Scan depository (offered while a box the game hasn't loaded may hold a moved piece)."""
        reasons = [(self._named(feature, client, x), why) for x, why in report if why and why != "cancelled"]
        if not reasons:
            return
        headline = ""
        if feature == "gear":
            on = sum(1 for _, why in report if not why)
            title = name or "The set"
            headline = f"{title}: {on} of {len(report)} items equipped" if on else f"{title} was not equipped"
        elif feature == "setup":
            stopped = any(x is None for x, _ in report)
            boxes = (f"{len(reasons)} boxes" if len(reasons) != 1 else
                     f"{len(reasons)} box")
            headline = "The depository scan was interrupted" if stopped else f"The depository scan: {boxes} not opened"
        problems = getattr(self.app, "problems", None)
        if problems is None:
            return
        if again is not None and self.can_scan(client):
            problems.show(feature, client, reasons, headline, actions={P.SCAN: lambda: self.scan_then_equip(*again)})
        else:
            problems.show(feature, client, reasons, headline)

    def _named(self, feature, client, what):
        """The name the popup gives a run's failed piece (gear: the Planned piece) or box (setup:
        its number), "" if none."""
        if feature == "setup" and isinstance(what, int):
            who = getattr(client, "name", None)
            return self.box_name(what, who) if who else f"Box {what + 1}"
        item = getattr(what, "item", None)
        return item_name(item) if item else ""

    def cancel(self):
        """Cancel the run under way: it stops before its next step (a drag under way still lets go
        where it's safe)."""
        if self.running is not None:
            self.stopping.set()

    def poll(self):
        try:
            self._poll()
        except Exception:
            log.exception("gear sets: the page's update failed")   # (logged; it keeps updating)
        finally:
            try:
                self.frame.after(POLL_MS, self.poll)
            except tk.TclError:
                pass                                 # (the app is closing)

    def _poll(self):
        try:
            while True:
                kind, *data = self.q.get_nowait()
                if kind == "say":
                    self._say(data[0])
                    if self.notify:
                        self.notify(data[0], False)
                elif kind == "setup_done":
                    self._setup_done(*data)
                elif kind == "clicks":               # (the game took the double clicks, or didn't)
                    seen = "yes" if data[0] else "no"
                    if self.app.settings.get("gear_double_clicks") != seen:
                        self.app.settings["gear_double_clicks"] = seen
                        self.app.save_settings()
                elif kind == "done":
                    client, name = self.running, self.running_set
                    self.running, self.running_set = None, None
                    self.equip_button.state(["!disabled"])
                    self.report = data[0] if client is not None and client.name == self.app.current else None
                    self._say("")
                    self.read_at = 0.0
                    if self.notify:
                        status = result(name or "The set", data[0])
                        self.notify(status, status.kind == E.FAILED)
                        self.notify = None
                    self._problems("gear", client, name, data[0], self.__dict__.pop("run_args", None))
        except queue.Empty:
            pass
        if self.app.tab == "gear":
            self.sync_bar()
        if self.app.tab == "gear" and self.running is None and self.renaming is None and \
                time.monotonic() - self.read_at >= READ_EVERY:
            self.read_at = time.monotonic()
            client, s = self.client(), self.current_set()
            if client is not None and s is not None:
                try:
                    worn, bag, boxes, posted = self._read(client)
                    self.planned = E.plan(s["pieces"], worn, bag, boxes, posted) if worn is not None else None
                except Exception as e:
                    log.debug("gear sets: can't read: %s", e)
                    self.planned = None
            self.show_set()

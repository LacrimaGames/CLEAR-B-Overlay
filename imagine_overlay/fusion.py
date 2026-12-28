"""Fusion Helper (Tools, Fusion; and over the game with its hotkey): search a demon and see every
pair that fuses into it, your own pairs highlighted, or every fusion your own demons make.

The rules are BABEL's (MegaTen Player Tools by Rubito, MIT: assets/megaten/fusion.json, from its
Fusion Planner's fusion-data.json): the demons, races and special fusions are the IMAGINE
client's; the race chart and the rules are the comp_hack server's, which BABEL follows step by
step. IMAGINE may differ here and there. Ported here: two-demon fusion (the race chart, then the
race's first demon at the fusion level or above), two of a race making an elemental, an elemental
moving a demon one rank, two elementals making a Mitama, a Mitama fused into a demon, and the
special fusions (two or three demons, some needing a plugin). Tri-fusions aren't.

Your demons: the ones in your COMP (Reads.comp: their type and level), read when asked. A
recipe is worked out at the demons' base levels; your own pairs at their levels now. It only
reads: the fusing is yours, at the Cathedral of Shadows.
"""
import json
import logging
import os
import threading
import tkinter as tk
from tkinter import ttk

from . import theme as T
from .storage import asset

log = logging.getLogger("fusion")

PATH = asset(os.path.join("megaten", "fusion.json"))
ELEMENTAL, MITAMA = 55, 57
MITAMA_FUSED = 8            # a demon's flag: a Mitama is fused into it (the game won't fuse it)
FOUND = 8                   # search results shown
SHOWN = 40                  # recipes shown at most
GREEN_BG, AMBER_BG = "#123a24", "#3a2e10"
AMBER = "#e39b2d"


class Demon:
    __slots__ = ("id", "name", "race", "fam", "lvl", "lnc", "base", "opt", "mit", "race_name")

    def __init__(self, row, races):
        self.id, self.name, self.race, self.fam, self.lvl, self.lnc, base, self.opt, self.mit = row
        self.base = base or self.id
        self.race_name = races.get(str(self.race), "")

    @property
    def mitama_fused(self):
        return bool(self.opt & MITAMA_FUSED)

    def __repr__(self):
        return f"Demon({self.id}, {self.name})"


class Engine:
    """The fusion rules over the data: fuse(), and every recipe for a demon."""

    def __init__(self, data):
        self.data = data
        races = data["races"]
        self.races = races
        self.by_id = {}
        for row in data["demons"]:
            d = Demon(row, races)
            self.by_id[d.id] = d
        self.demons = list(self.by_id.values())
        self.race_idx = {r: i for i, r in enumerate(data["raceOrder"])}
        self.elem_idx = {d: i for i, d in enumerate(data["elementals"])}
        self.mitama_idx = {d: i for i, d in enumerate(data["mitamas"])}
        rng = data["rangeFlag"]
        self.ranges = {}
        for d in sorted((d for d in self.demons if d.opt & rng), key=lambda d: (d.lvl, d.id)):
            self.ranges.setdefault(d.race, []).append(d)
        self.pool = [d for d in self.demons if d.opt & rng and not d.mitama_fused]
        self.plugins = data.get("plugins") or {}
        self.specials = data["specials"]
        self.specials_by_src, self.specials_for = {}, {}
        for sp in self.specials:
            for sid, _ in sp["src"]:
                self.specials_by_src.setdefault(sid, [])
                if sp not in self.specials_by_src[sid]:
                    self.specials_by_src[sid].append(sp)
            self.specials_for.setdefault(sp["result"], []).append(sp)
        self._two = None
        self._lock = threading.Lock()

    def race_name(self, race):
        return self.races.get(str(race), "an unknown race")

    def map_race(self, a, b):
        i, j = self.race_idx.get(a), self.race_idx.get(b)
        return None if i is None or j is None else self.data["raceMap"][i][j]

    def pick(self, race, level):
        """The race's demon for a fusion level: the first at that level or above, else its highest."""
        found = None
        for d in self.ranges.get(race) or ():
            found = d
            if d.lvl >= level:
                break
        return found

    def _rank(self, race, demon_id, up):
        ranked = self.ranges.get(race) or []
        i = next((k for k, d in enumerate(ranked) if d.id == demon_id), None)
        if i is None:
            return demon_id
        if up:
            return ranked[i + 1].id if i + 1 < len(ranked) else demon_id
        return ranked[i - 1].id if i > 0 else demon_id

    def _elemental(self, elem_id, race, demon_id):
        ri, ei = self.race_idx.get(race), self.elem_idx.get(elem_id)
        if ri is None or ei is None:
            return 0, 0
        way = self.data["elemAdjust"][ri][ei]
        return (self._rank(race, demon_id, way == 1), way) if way else (0, 0)

    def special(self, demons, plugins=True):
        """The special fusion these demons make (any order), or None."""
        three, seen = len(demons) == 3, []
        for x in demons:
            for sp in self.specials_by_src.get(x.id, ()):
                if sp in seen or (len(sp["src"]) == 3) != three:
                    continue
                seen.append(sp)
                if sp["plugin"] and not plugins:
                    continue
                match = []
                for sid, variant in sp["src"]:
                    sd = self.by_id.get(sid)
                    match.append([i for i, x2 in enumerate(demons)
                                  if ((sd is not None and x2.base == sd.base) if variant else x2.id == sid)])

                def ok(k, used):
                    return k == len(match) or any(i not in used and ok(k + 1, used | {i}) for i in match[k])
                if ok(0, frozenset()):
                    return sp
        return None

    def fuse(self, a, b, la=None, lb=None, plugins=True):
        """What two demons make at levels la, lb (their base levels if not given): (Demon or None,
        how: "special", "elemental", "mitama", "rank up", "rank down" or "")."""
        la = a.lvl if la is None else la
        lb = b.lvl if lb is None else lb
        if a.mitama_fused or b.mitama_fused:
            return None, ""
        sp = self.special([a, b], plugins)
        if sp:
            return self.by_id.get(sp["result"]), "special"
        if MITAMA in (a.race, b.race):
            if a.race == b.race:
                return None, ""
            m, other = (a, b) if a.race == MITAMA else (b, a)
            if m.base not in self.mitama_idx or not other.mit:
                return None, ""
            return self.by_id.get(other.mit), "mitama"
        if ELEMENTAL in (a.race, b.race):
            if a.race == b.race:
                i, j = self.elem_idx.get(a.base), self.elem_idx.get(b.base)
                k = -1 if i is None or j is None else self.data["elemMitama"][i][j]
                return (self.by_id.get(self.data["mitamas"][k]), "mitama") if k >= 0 else (None, "")
            e, other = (a, b) if a.race == ELEMENTAL else (b, a)
            result, way = self._elemental(e.base, other.race, other.base)
            return (self.by_id.get(result), "rank up" if way > 0 else "rank down") if result else (None, "")
        race = self.map_race(a.race, b.race)
        if not race:
            return None, ""
        if a.race == b.race:
            return self.by_id.get(self.data["elementals"][race - 1]), "elemental"
        return self.pick(race, int((la + lb) / 2 + 1)), ""

    def _build(self):
        with self._lock:
            if self._two is not None:
                return
            two = {}
            pool = self.pool
            for i, a in enumerate(pool):
                for b in pool[i:]:
                    result, how = self.fuse(a, b, plugins=False)
                    if result is not None and how != "special":
                        two.setdefault(result.id, []).append((a, b))
            for pairs in two.values():
                pairs.sort(key=lambda p: p[0].lvl + p[1].lvl)
            self._two = two

    def recipes(self, target):
        """{"special": [special fusions], "two": [(a, b)] at their base levels, cheapest first}."""
        self._build()
        return {"special": self.specials_for.get(target.id, []), "two": self._two.get(target.id, [])}

    def makeable(self):
        """The demons some fusion makes (the search offers these first)."""
        self._build()
        return set(self._two) | {sp["result"] for sp in self.specials}

    def search(self, text, most=FOUND):
        """[Demon] whose name has every word of `text`: names starting with it first, then the
        shortest; demons a fusion makes before the others."""
        words = text.casefold().split()
        if not words:
            return []
        first = text.casefold().strip()
        makeable = self.makeable()
        found = [d for d in self.demons if not d.mitama_fused and all(w in d.name.casefold() for w in words)]
        found.sort(key=lambda d: (d.id not in makeable, not d.name.casefold().startswith(first), len(d.name), d.lvl))
        out, names = [], set()
        for d in found:                         # (one per name: a demon's variants share it)
            if d.name not in names:
                names.add(d.name)
                out.append(d)
        return out[:most]

    def yours(self, owned, target=None):
        """Every pair of your demons [(Demon, level)] and what it makes at their levels now:
        [(a, la, b, lb, result, how)], only those making `target` if given."""
        out = []
        for i, (a, la) in enumerate(owned):
            for b, lb in owned[i + 1:]:
                result, how = self.fuse(a, b, la, lb)
                if result is not None and (target is None or result.id == target.id):
                    out.append((a, la, b, lb, result, how))
        out.sort(key=lambda r: -r[4].lvl)
        return out

    def plugin_name(self, sp):
        return self.plugins.get(str(sp.get("plugin")), "") if sp.get("plugin") else ""


_engine = []


def engine():
    """The rules, read once (None if the data can't be read)."""
    if not _engine:
        try:
            with open(PATH, encoding="utf-8") as f:
                _engine.append(Engine(json.load(f)))
        except Exception as e:
            log.warning("fusion data can't be read: %s", e)
            _engine.append(None)
    return _engine[0]


def owned_demons(client, eng):
    """[(Demon, level)] in the client's COMP (none if it can't be read)."""
    if client is None or eng is None:
        return []
    try:
        comp = client.reads.comp() or {}
    except Exception as e:
        log.debug("%s: COMP not read: %s", getattr(client, "label", lambda: "?")(), e)
        return []
    out = []
    for slot in sorted(comp):
        entry = comp[slot] or {}
        d = eng.by_id.get(entry.get("type"))
        if d is not None:
            out.append((d, int(entry.get("level") or d.lvl)))
    return out


def character_level(client):
    if client is None:
        return None
    try:
        from . import world
        return world.level(client)
    except Exception:
        return None


# ---------------------------------------------------------------- the view (app page and panel)

class FusionView:
    """Search, then a demon's fusions (your pairs highlighted), or "What can I fuse?"."""

    def __init__(self, parent, client_of, compact=False, on_field=None):
        self.client_of = client_of            # () -> the client whose demons count, or None
        self.compact = compact
        self.eng = engine()
        self.frame = tk.Frame(parent, bg=T.CARD)
        f = self.frame
        if self.eng is None:
            T.label(f, "The fusion data is missing. Reinstall CLEAR-B Overlay.", fg=T.RED).pack(anchor="w")
            return
        modes = tk.Frame(f, bg=T.CARD)
        modes.pack(fill="x")
        self.mode = "find"
        self.mode_labels = {}
        for key, text in (("find", "Find a Demon’s Fusions"), ("mine", "What Can I Fuse?")):
            label = tk.Label(modes, text=text, bg=T.CARD, fg=T.MUTED, font=T.FONT_BOLD, padx=10, pady=3,
                             cursor="hand2")
            label.pack(side="left", padx=(0, 6))
            label.bind("<Button-1>", lambda e, k=key: self.show_mode(k))
            self.mode_labels[key] = label
        row = tk.Frame(f, bg=T.CARD)
        row.pack(fill="x", pady=(8, 0))
        self.text = tk.StringVar()
        self.field = tk.Entry(row, textvariable=self.text, bg=T.CARD_HI, fg=T.TEXT, insertbackground=T.TEXT,
                              relief="flat", font=T.FONT, highlightthickness=1, highlightbackground=T.BORDER,
                              highlightcolor=T.ACCENT, width=24 if compact else 34)
        self.field.pack(side="left", ipady=3, fill="x", expand=compact)
        self.field.bind("<Return>", lambda e: self._pick_first())
        if on_field is not None:
            on_field(self.field)
        self.text.trace_add("write", lambda *_: self._typed())
        self.typing = None
        self.only_mine = tk.BooleanVar(value=False)
        self.up_to_level = tk.BooleanVar(value=not compact)
        if not compact:                   # (on a line of their own: the page is half the window wide)
            filters = tk.Frame(f, bg=T.CARD)
            filters.pack(fill="x", pady=(6, 0))
            ttk.Checkbutton(filters, text="Only pairs I can make now", style="Card.TCheckbutton",
                            variable=self.only_mine, command=self.redraw).pack(side="left")
            ttk.Checkbutton(filters, text="Only demons up to my level", style="Card.TCheckbutton",
                            variable=self.up_to_level,
                            command=self.redraw).pack(side="left", padx=(14, 0))
        self.found_box = tk.Frame(f, bg=T.CARD_HI, highlightthickness=1, highlightbackground=T.BORDER)
        self.found = []
        if compact:                       # (over the game: as tall as it needs, up to a limit, then it scrolls)
            self.scroller, self.body = T.scrolled(f, bg=T.CARD, max_height=460)
        else:
            self.scroller = self.body = tk.Frame(f, bg=T.CARD)
        self.scroller.pack(fill="both", expand=True, pady=(8, 0))
        self.target = None
        self.show_mode("find")

    # ------------------------------------------------------------ searching

    def _typed(self):
        if self.typing is not None:
            self.frame.after_cancel(self.typing)
        self.typing = self.frame.after(200, self._show_found)

    def _show_found(self):
        self.typing = None
        for w in self.found_box.winfo_children():
            w.destroy()
        text = self.text.get()
        self.found = self.eng.search(text) if text.strip() else []
        if not self.found:
            self.found_box.pack_forget()
            return
        self.found_box.pack(fill="x", before=self.scroller)
        for i, d in enumerate(self.found):
            bg = T.ACCENT_SOFT if i == 0 else T.CARD_HI
            row = tk.Frame(self.found_box, bg=bg, cursor="hand2")
            row.pack(fill="x")
            T.label(row, d.name, bg=bg, font=T.FONT_BOLD).pack(side="left", padx=8, pady=2)
            T.label(row, f"{d.race_name} · Lv {d.lvl}", bg=bg, fg=T.MUTED, font=T.FONT_SMALL).pack(side="left")
            for w in (row, *row.winfo_children()):
                w.bind("<Button-1>", lambda e, dd=d: self.show_demon(dd))

    def _pick_first(self):
        if self.typing is not None:
            self.frame.after_cancel(self.typing)
            self._show_found()
        if self.found:
            self.show_demon(self.found[0])
        return "break"

    # ------------------------------------------------------------ showing

    def show_mode(self, key):
        self.mode = key
        for k, label in self.mode_labels.items():
            label.configure(bg=T.ACCENT_SOFT if k == key else T.CARD, fg=T.TEXT if k == key else T.MUTED)
        self.redraw()

    def show_demon(self, demon):
        self.target = demon
        self.text.set("")
        if self.typing is not None:
            self.frame.after_cancel(self.typing)
            self.typing = None
        self.found_box.pack_forget()
        self.show_mode("find")

    def redraw(self):
        for w in self.body.winfo_children():
            w.destroy()
        client = self.client_of()
        owned = owned_demons(client, self.eng)
        if self.mode == "mine":
            self._draw_mine(owned, client)
        elif self.target is None:
            T.label(self.body, "Enter a demon’s name above.", fg=T.MUTED).pack(anchor="w")
        else:
            self._draw_target(owned, client)

    def _name(self, parent, d, bg, have=False, level=None):
        f = tk.Frame(parent, bg=bg)
        name = T.label(f, d.name, bg=bg, font=T.FONT_BOLD, cursor="hand2")
        name.pack(side="left", padx=(8, 0), pady=4)
        name.bind("<Button-1>", lambda e: self.show_demon(d))
        T.label(f, f"{d.race_name} · Lv {d.lvl if level is None else level}", bg=bg, fg=T.MUTED,
                font=T.FONT_SMALL).pack(side="left", padx=(6, 0))
        if have:
            T.label(f, "✔", bg=bg, fg=T.GREEN, font=T.FONT_BOLD).pack(side="left", padx=(6, 0))
        return f

    def _draw_target(self, owned, client):
        d = self.target
        rec = self.eng.recipes(d)
        have = {o.id for o, _ in owned}
        mine = self.eng.yours(owned, d)
        head = tk.Frame(self.body, bg=T.CARD_HI, highlightthickness=1, highlightbackground=T.BORDER)
        head.pack(fill="x")
        inner = tk.Frame(head, bg=T.CARD_HI, padx=10, pady=6)
        inner.pack(fill="x")
        T.label(inner, d.name, bg=T.CARD_HI, font=T.FONT_HEAD if self.compact else T.FONT_TITLE).pack(side="left")
        T.label(inner, f"{d.race_name} · Lv {d.lvl}", bg=T.CARD_HI, fg=T.MUTED).pack(side="left", padx=(10, 0))
        both = sum(1 for a, b in rec["two"] if a.id in have and b.id in have)
        count = len(rec["two"]) + len(rec["special"])
        T.label(inner, (f"{count} fusions" if count != 1 else
                        f"{count} fusion") + (f" · {len(mine)} with your demons now"
                                                                         if mine else ""),
                bg=T.CARD_HI, fg=T.GREEN if mine else T.MUTED, font=T.FONT_BOLD).pack(side="right")
        if mine:
            T.label(self.body, "WITH YOUR DEMONS AT THEIR CURRENT LEVELS", fg=T.FAINT, font=T.FONT_LABEL).pack(
                anchor="w", pady=(8, 2))
            for a, la, b, lb, result, how in mine[:6]:
                self._pair_row(a, b, "both", la, lb, how)
        if rec["special"]:
            T.label(self.body, "SPECIAL FUSION", fg=T.FAINT, font=T.FONT_LABEL).pack(anchor="w", pady=(8, 2))
            for sp in rec["special"]:
                names = [self.eng.by_id.get(sid) for sid, _ in sp["src"]]
                line = " + ".join(n.name for n in names if n is not None)
                plugin = self.eng.plugin_name(sp)
                kind = "both" if all(n is not None and n.id in have for n in names) else \
                    "one" if any(n is not None and n.id in have for n in names) else "none"
                bg = {"both": GREEN_BG, "one": AMBER_BG, "none": T.CARD}[kind]
                row = tk.Frame(self.body, bg=bg)
                row.pack(fill="x", pady=1)
                T.label(row, line, bg=bg, font=T.FONT_BOLD).pack(side="left", padx=8, pady=4)
                if plugin:
                    T.label(row, f"needs {plugin}", bg=bg, fg=AMBER, font=T.FONT_SMALL).pack(side="right", padx=8)
        pairs = rec["two"]
        level = character_level(client) if self.up_to_level.get() else None
        if level:
            pairs = [(a, b) for a, b in pairs if a.lvl <= level and b.lvl <= level]
        def kind_of(a, b):
            n = (a.id in have) + (b.id in have)
            return "both" if n == 2 else "one" if n == 1 else "none"
        if self.only_mine.get():
            pairs = [(a, b) for a, b in pairs if kind_of(a, b) == "both"]
        pairs = sorted(pairs, key=lambda p: ({"both": 0, "one": 1, "none": 2}[kind_of(*p)], p[0].lvl + p[1].lvl))
        T.label(self.body, "ALL PAIRS AT THEIR BASE LEVELS" + (f" · UP TO LV {level}" if level else ""), fg=T.FAINT,
                font=T.FONT_LABEL).pack(anchor="w", pady=(8, 2))
        if not pairs:
            T.label(self.body, "No fusion pairs found" + (" with these filters." if
                                                          (level or self.only_mine.get()) else "."),
                    fg=T.MUTED).pack(anchor="w")
        for a, b in pairs[:SHOWN if not self.compact else 12]:
            self._pair_row(a, b, kind_of(a, b), have=have)
        rest = len(pairs) - (SHOWN if not self.compact else 12)
        if rest > 0:
            T.label(self.body, f"… and {rest} more", fg=T.MUTED, font=T.FONT_SMALL).pack(anchor="w", pady=(4, 0))
        T.label(self.body, "Fusion results use BABEL’s comp_hack server data. Results may differ from IMAGINE in "
                           "some cases. “Your demons” refers to the demons currently in your COMP.", fg=T.FAINT, font=T.FONT_SMALL,
                wraplength=380 if self.compact else 900, justify="left").pack(anchor="w", pady=(8, 0))

    def _pair_row(self, a, b, kind, la=None, lb=None, how="", have=()):
        bg = {"both": GREEN_BG, "one": AMBER_BG, "none": T.CARD}[kind]
        row = tk.Frame(self.body, bg=bg)
        row.pack(fill="x", pady=1)
        self._name(row, a, bg, have=a.id in have or la is not None, level=la).pack(side="left")
        T.label(row, "×", bg=bg, fg=T.MUTED, font=T.FONT_BOLD).pack(side="left", padx=6)
        self._name(row, b, bg, have=b.id in have or lb is not None, level=lb).pack(side="left")
        if not self.compact:
            text, fg = {"both": ("you have both", T.GREEN), "one": ("1 of 2", AMBER), "none": ("", T.FAINT)}[kind]
            if how:
                text = how
            T.label(row, text, bg=bg, fg=fg, font=T.FONT_BOLD if kind == "both" else T.FONT_SMALL).pack(
                side="right", padx=8)

    def _draw_mine(self, owned, client):
        if client is None:
            T.label(self.body, "Log in with this character to read the demons in your COMP from the game.",
                    fg=T.MUTED).pack(anchor="w")
            return
        if not owned:
            T.label(self.body, "The demons in your COMP could not be read. Try again in a moment.",
                    fg=T.MUTED).pack(anchor="w")
            return
        names = ", ".join(f"{d.name} ({lv})" + (" (Mitama)" if d.mitama_fused else "") for d, lv in owned)
        T.label(self.body, f"YOUR COMP: {names}", fg=T.MUTED, font=T.FONT_SMALL,
                wraplength=380 if self.compact else 900, justify="left").pack(anchor="w")
        if any(d.mitama_fused for d, _ in owned):
            T.label(self.body, ("A demon that has a Mitama fused into it cannot be fused again; the game will "
                                "reject the fusion."),
                    fg=T.FAINT, font=T.FONT_SMALL, wraplength=380 if self.compact else 900,
                    justify="left").pack(anchor="w")
        results = self.eng.yours(owned)
        T.label(self.body, "RESULTS AT THEIR CURRENT LEVELS, HIGHEST FIRST", fg=T.FAINT, font=T.FONT_LABEL).pack(
            anchor="w", pady=(8, 2))
        if not results:
            T.label(self.body, "No fusion results are available for this pair.", fg=T.MUTED).pack(anchor="w")
        for a, la, b, lb, result, how in results[:SHOWN if not self.compact else 14]:
            row = tk.Frame(self.body, bg=T.CARD)
            row.pack(fill="x", pady=1)
            self._name(row, a, T.CARD, level=la).pack(side="left")
            T.label(row, "×", fg=T.MUTED, font=T.FONT_BOLD).pack(side="left", padx=6)
            self._name(row, b, T.CARD, level=lb).pack(side="left")
            T.label(row, "→", fg=T.MUTED, font=T.FONT_BOLD).pack(side="left", padx=6)
            out = self._name(row, result, T.CARD)
            out.pack(side="left")
            if how and not self.compact:
                T.label(row, how, fg=AMBER, font=T.FONT_SMALL).pack(side="right", padx=8)


class FusionPage:
    """Tools, Fusion."""

    def __init__(self, app, parent):
        self.app = app
        self.frame, outer = T.scrolled(parent)
        outer.columnconfigure(0, weight=1, uniform="c")
        outer.columnconfigure(1, weight=1, uniform="c")
        inner, right = tk.Frame(outer, bg=T.BG), tk.Frame(outer, bg=T.BG)
        inner.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        from . import tool_previews as TP
        self.preview = TP.FusionPreview(app, right)
        body = app._section(inner, "Fusion Helper", "Search for a demon to see every pair that can fuse into it, "
                                                    "ranked by which pairs you can make. Green means you have "
                                                    "both demons; amber means you have one. You can also open "
                                                    "the Fusion Helper in-game using its hotkey (Hotkeys tab).")
        body.columnconfigure(0, weight=1)
        self.card = body.master                  # (the "This is new:" tour frames it)
        self.view = FusionView(body, lambda: app._client_of(app.current) if app.current else None)
        self.view.frame.grid(row=2, column=0, columnspan=4, sticky="nsew")

    def refresh(self):
        if getattr(self.view, "eng", None) is not None:
            self.view.redraw()


# ---------------------------------------------------------------- over the game

def _game_panel():
    from .tank import GamePanel
    return GamePanel


class FusionPanel(_game_panel()):
    """The Fusion Helper over the game (its hotkey opens and closes it), on the game window's left."""

    title = "CLEAR-B Overlay: fusion"
    setting = "fusion_panel"
    WIDTH = 440

    def __init__(self, app, client):
        super().__init__(app, client)
        self.opened = False
        self.view = None

    def toggle(self):
        self.opened = not self.opened
        if self.opened and self.view is not None:
            self.view.redraw()

    def wanted(self):
        return self.opened

    def find(self):
        return self.client.hwnd if self.opened else None

    def read(self):
        pass

    def build(self, body):
        head = tk.Frame(body, bg=T.CARD)
        head.pack(fill="x")
        T.label(head, "Fusion Helper", font=T.FONT_HEAD).pack(side="left")
        shut = T.label(head, "×", fg=T.MUTED, font=("Segoe UI", 12), cursor="hand2")
        shut.pack(side="right")
        shut.bind("<Button-1>", lambda e: self.toggle())

        def keyboard(field):
            field.var = getattr(field, "var", None) or tk.StringVar()
            field.bind("<Button-1>", lambda e: self._take_focus(field))
            field.bind("<Escape>", lambda e: self._give_back(field))
        self.view = FusionView(body, lambda: self.client, compact=True, on_field=keyboard)
        self.view.field.var = self.view.text
        self.view.frame.pack(fill="both", expand=True, pady=(6, 0))
        self.field = self.view.field

    def refresh(self):
        from .winutil import client_origin_and_size
        try:
            ox, oy, cw, ch = client_origin_and_size(self.client.hwnd)
        except Exception:
            return
        self.put(self.WIDTH, ox + 20, oy + 110)

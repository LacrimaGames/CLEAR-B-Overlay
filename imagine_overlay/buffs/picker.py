"""The buff picker: choose which buffs one character's overlay watches, for the character and
for its partner.

Every status effect of the game, grouped by what it does, with the ones active on any open
client in an "Active now" group at the top. Click the You or Partner column to watch a buff
there. A buff's full duration (for its bar) is learned the next time it is put on, and shown
here. Durations are shared by all characters. The Where
column sends a buff to the rotation bar or the list by hand ("auto": short buffs go to the bar).
"""
import tkinter as tk
from tkinter import ttk

from . import presets as P, status as B
from .. import popups, theme as T

ON, OFF, NONE = "☑", "☐", "–"
ACTIVE = "Active and selected"
# The order of the groups in the list; a group not named here goes just before "Other".
GROUP_ORDER = [
    ACTIVE, "HP / MP", "Regeneration and skill costs", "Resistances", "Barriers", "Food and fortune",
    "Damage dealt", "Damage taken", "Limit Break", "Stats", "Digitalize", "Kaja buffs", "Critical",
    "Demon and partner", "Imbuements and incense", "Stealth", "Event boosts", "Event chances",
    "Experience", "Expertise", "Special buffs", "Movement speed", "Memberships and mounts",
    "Cameos and disguises", "Permits and cards", "Ailments and debuffs", "Enemy only", "Other",
]


class BuffPicker:
    def __init__(self, app, name, on_change=None):
        self.app, self.name, self.on_change = app, name, on_change
        self.settings = app.char_settings(name)
        self.table = app.status_table()
        self.active = app.active_effects()

        self.top = tk.Toplevel(app.root, bg=T.BG)
        self.top.title(f"Choose buffs for {name}")
        self.top.geometry("940x600")
        self.top.minsize(540, 420)
        T.dark_title_bar(self.top)
        # Not tied to the main window, so it also shows when opened from the overlay's quick
        # panel while the main window is minimized.
        self.top.lift()
        self.top.focus_force()
        frame = tk.Frame(self.top, bg=T.BG, padx=14, pady=12)
        frame.pack(fill="both", expand=True)

        T.label(frame, f"Buffs for {name}", bg=T.BG, font=T.FONT_TITLE).pack(anchor="w")
        T.paragraph(frame, "Select You, Partner, Party, or Target to track a buff in that context. Under Where, "
                           "choose the Rotation Bar, the Buff List, or both. Auto assigns rotation buffs and "
                           "short-duration buffs to the bar. Remind keeps the buff visible in a dimmed state "
                           "while inactive, even when an overlay is set to “Only reminders” (Overlays tab). "
                           "Active and Selected shows buffs currently active on your open clients, along with "
                           "the buffs already tracked by this character.",
                    bg=T.BG).pack(fill="x", pady=(0, 8))
        self.query = tk.StringVar()
        entry = ttk.Entry(frame, textvariable=self.query)
        entry.pack(fill="x")
        self.query.trace_add("write", lambda *_: self.fill())
        entry.focus_set()

        body = T.card(frame, fill="both", expand=True, pady=8)
        self.tree = ttk.Treeview(body, columns=("you", "partner", "party", "target", "duration", "place", "off"),
                                 selectmode="browse")
        self.tree.heading("#0", text="BUFF", anchor="w")
        self.tree.heading("you", text="YOU")
        self.tree.heading("partner", text="PARTNER")
        self.tree.heading("party", text="PARTY")
        self.tree.heading("target", text="TARGET")
        self.tree.heading("off", text="REMIND")
        self.tree.heading("duration", text="FULL DURATION", anchor="w")
        self.tree.heading("place", text="WHERE")
        self.tree.column("#0", width=330)
        self.tree.column("you", width=50, anchor="center", stretch=False)
        self.tree.column("partner", width=66, anchor="center", stretch=False)
        self.tree.column("party", width=54, anchor="center", stretch=False)
        self.tree.column("target", width=58, anchor="center", stretch=False)
        self.tree.column("off", width=60, anchor="center", stretch=False)
        self.tree.column("duration", width=150, stretch=False)
        self.tree.column("place", width=56, anchor="center", stretch=False)
        self.tree.tag_configure("group", foreground=T.MUTED, font=T.FONT_BOLD)
        self.tree.tag_configure("watched", foreground=T.TEXT)
        self.tree.tag_configure("plain", foreground="#c9c9d4")
        scroll = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Button-1>", self._click)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._show_selected())

        self.info = T.paragraph(frame, " ", bg=T.BG)
        self.info.pack(fill="x")
        row = tk.Frame(frame, bg=T.BG)
        row.pack(fill="x", pady=(8, 0))
        ttk.Button(row, text="Done", style="Accent.TButton", command=self.top.destroy).pack(side="right")
        self.fill()
        popups.dress(self.top, app)

    # ------------------------------------------------------------ the list

    def _groups(self):
        q = self.query.get().strip().lower()
        groups = {}
        for status in self.table.values():
            if status.id in P.MERGED:          # one of several same-name versions: its bundle shows
                continue
            if q and q not in status.name.lower():
                continue
            groups.setdefault(status.group, []).append(status)
            # what's on right now, and what this character already watches (enemy-only effects
            # stay in their own group: they are only ever on an enemy)
            if (status.id in self.active or self._any(status.id)) and status.group != B.ENEMY_ONLY:
                groups.setdefault(ACTIVE, []).append(status)
        position = {g: i for i, g in enumerate(GROUP_ORDER)}
        order = sorted(groups, key=lambda g: position.get(g, position["Other"] - 0.5))
        return [(g, sorted(groups[g], key=lambda s: (s.sort or 1_000_000, s.name))) for g in order]

    def fill(self):
        self.tree.delete(*self.tree.get_children())
        searching = bool(self.query.get().strip())
        for group, statuses in self._groups():
            watched = sum(1 for s in statuses if self._any(s.id))
            label = f"{group}  ·  {len(statuses)}{f'  ·  {watched} watched' if watched else ''}"
            icon = (self.app.icons.dot(T.GREEN) if group == ACTIVE
                    else self.app.icons.for_group(group, self.table))
            parent = self.tree.insert("", "end", iid=f"g:{group}", text="  " + label, image=icon,
                                      tags=("group",), open=searching or group == ACTIVE)
            for s in statuses:
                self.tree.insert(parent, "end", iid=f"{group}:{s.id}", text="  " + s.name,
                                 image=self.app.icons.for_status(s), values=self._values(s.id),
                                 tags=(self._tag(s.id),))

    def _watched(self, sid, who):
        return sid in self.settings[f"buff_watch_{who}"]

    def _any(self, sid):
        return any(self._watched(sid, who) for who in ("you", "partner", "party", "target"))

    def _tag(self, sid):
        return "watched" if self._any(sid) else "plain"

    def _enemy_only(self, sid):
        status = self.table.get(sid)
        return status is not None and status.group == B.ENEMY_ONLY

    def _values(self, sid):
        mark = lambda who: ON if self._watched(sid, who) else OFF
        if self._enemy_only(sid):        # only ever on an enemy: only the target column applies
            return (NONE, NONE, NONE, mark("target"), self._duration_text(sid), NONE,
                    ON if sid in self.settings["buff_show_off"] else OFF)
        return (mark("you"), mark("partner"), mark("party"), mark("target"),
                self._duration_text(sid), self.settings["buff_place"].get(str(sid), "auto"),
                ON if sid in self.settings["buff_show_off"] else OFF)

    def _duration_text(self, sid):
        learned = self.app.durations.full(sid)
        return f"{B.time_text(learned)}  (learned)" if learned else "not learned yet"

    def _refresh(self, sid):
        for group in self.tree.get_children():
            iid = f"{group[2:]}:{sid}"
            if self.tree.exists(iid):
                self.tree.item(iid, values=self._values(sid), tags=(self._tag(sid),))

    # ------------------------------------------------------------ clicks

    def _click(self, e):
        iid = self.tree.identify_row(e.y)
        column = self.tree.identify_column(e.x)
        if not iid or iid.startswith("g:") or column not in ("#1", "#2", "#3", "#4", "#6", "#7"):
            return
        sid = int(iid.rsplit(":", 1)[1])
        if self._enemy_only(sid) and column in ("#1", "#2", "#3", "#6"):
            return                       # not for you, your partner or the party
        if column == "#7":           # shown while off, where a part shows "only chosen" ones
            chosen = self.settings["buff_show_off"]
            chosen.remove(sid) if sid in chosen else chosen.append(sid)
            self._changed()
            self._refresh(sid)
            return
        if column == "#6":           # auto -> bar -> list -> auto
            place = self.settings["buff_place"]
            nxt = {"auto": "bar", "bar": "list", "list": "both", "both": "auto"}[place.get(str(sid), "auto")]
            if nxt == "auto":
                place.pop(str(sid), None)
            else:
                place[str(sid)] = nxt
            self._changed()
            self._refresh(sid)
            return
        who = {"#1": "you", "#2": "partner", "#3": "party", "#4": "target"}[column]
        watch = self.settings[f"buff_watch_{who}"]
        if sid in watch:
            watch.remove(sid)
        else:
            watch.append(sid)
        self._changed()
        self._refresh(sid)

    def _changed(self):
        self.app.save_settings()
        if self.on_change:
            self.on_change()

    def _selected(self):
        sel = self.tree.selection()
        if not sel or sel[0].startswith("g:"):
            return None
        return int(sel[0].rsplit(":", 1)[1])

    def _show_selected(self):
        sid = self._selected()
        if sid is None:
            return
        s = self.table.get(sid)
        self.info.configure(text=f"{s.name}  ·  ID {sid}  ·  {s.description}" if s else f"ID {sid}")

"""The buff picker: choose which buffs the overlay watches, for you and for your partner.

Every status effect of the game, grouped by what it does, with the ones active on any open
client in an "Active now" group at the top. Click the You or Partner column to watch a buff
there. A selected buff's full duration (for its bar) can be set by hand here; otherwise it is
learned the next time the buff is put on.
"""
import tkinter as tk
from tkinter import ttk

import buffs as B

ON, OFF = "☑", "☐"
ACTIVE = "Active now"


class BuffPicker:
    def __init__(self, app):
        self.app = app
        self.table = app.status_table()
        self.active = app.active_effects()

        self.top = tk.Toplevel(app.root)
        self.top.title("Choose buffs")
        self.top.geometry("640x560")
        self.top.minsize(520, 400)
        self.top.transient(app.root)
        frame = ttk.Frame(self.top, padding=8)
        frame.pack(fill="both", expand=True)

        search = ttk.Frame(frame)
        search.pack(fill="x")
        ttk.Label(search, text="Search").pack(side="left")
        self.query = tk.StringVar()
        entry = ttk.Entry(search, textvariable=self.query)
        entry.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.query.trace_add("write", lambda *_: self.fill())
        entry.focus_set()

        body = ttk.Frame(frame)
        body.pack(fill="both", expand=True, pady=6)
        self.tree = ttk.Treeview(body, columns=("you", "partner", "duration"), selectmode="browse")
        self.tree.heading("#0", text="Buff")
        self.tree.heading("you", text="You")
        self.tree.heading("partner", text="Partner")
        self.tree.heading("duration", text="Full duration")
        self.tree.column("#0", width=330)
        self.tree.column("you", width=50, anchor="center", stretch=False)
        self.tree.column("partner", width=60, anchor="center", stretch=False)
        self.tree.column("duration", width=150, stretch=False)
        scroll = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Button-1>", self._click)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._show_selected())

        self.info = ttk.Label(frame, text="Click You or Partner to watch a buff.", wraplength=600, justify="left")
        self.info.pack(fill="x")
        row = ttk.Frame(frame)
        row.pack(fill="x", pady=(6, 0))
        ttk.Label(row, text="Full duration of the selected buff:").pack(side="left")
        self.minutes = tk.StringVar()
        ttk.Entry(row, textvariable=self.minutes, width=8, justify="right").pack(side="left", padx=4)
        ttk.Label(row, text="minutes").pack(side="left")
        ttk.Button(row, text="Set", command=self._set_duration).pack(side="left", padx=(8, 0))
        ttk.Button(row, text="Use learned", command=self._clear_duration).pack(side="left", padx=4)
        ttk.Button(row, text="Close", command=self.top.destroy).pack(side="right")
        self.fill()

    # ------------------------------------------------------------ the list

    def _groups(self):
        q = self.query.get().strip().lower()
        groups = {}
        for status in self.table.values():
            if q and q not in status.name.lower():
                continue
            groups.setdefault(status.group, []).append(status)
            if status.id in self.active:
                groups.setdefault(ACTIVE, []).append(status)
        order = sorted(groups, key=lambda g: (g != ACTIVE, g == "Other", g))
        return [(g, sorted(groups[g], key=lambda s: (s.sort or 1_000_000, s.name))) for g in order]

    def fill(self):
        self.tree.delete(*self.tree.get_children())
        searching = bool(self.query.get().strip())
        for group, statuses in self._groups():
            watched = sum(1 for s in statuses if self._watched(s.id, "you") or self._watched(s.id, "partner"))
            label = f"{group}  ({len(statuses)}{f', {watched} watched' if watched else ''})"
            parent = self.tree.insert("", "end", iid=f"g:{group}", text=label,
                                      open=searching or group == ACTIVE)
            for s in statuses:
                self.tree.insert(parent, "end", iid=f"{group}:{s.id}", text=s.name, values=self._values(s.id))

    def _watched(self, sid, who):
        return sid in self.app.settings[f"buff_watch_{who}"]

    def _values(self, sid):
        return (ON if self._watched(sid, "you") else OFF, ON if self._watched(sid, "partner") else OFF,
                self._duration_text(sid))

    def _duration_text(self, sid):
        override = self.app.settings["buff_durations"].get(str(sid))
        if override:
            return f"{B.time_text(override)} (set)"
        learned = self.app.durations.learned.get(sid)
        return f"{B.time_text(learned)} (learned)" if learned else "not learned yet"

    def _refresh(self, sid):
        for group in self.tree.get_children():
            iid = f"{group[2:]}:{sid}"
            if self.tree.exists(iid):
                self.tree.item(iid, values=self._values(sid))

    # ------------------------------------------------------------ clicks

    def _click(self, e):
        iid = self.tree.identify_row(e.y)
        column = self.tree.identify_column(e.x)
        if not iid or iid.startswith("g:") or column not in ("#1", "#2"):
            return
        sid = int(iid.rsplit(":", 1)[1])
        who = "you" if column == "#1" else "partner"
        watch = self.app.settings[f"buff_watch_{who}"]
        if sid in watch:
            watch.remove(sid)
        else:
            watch.append(sid)
        self.app.save_settings()
        self._refresh(sid)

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
        self.info.configure(text=f"{s.name} (ID {sid}): {s.description}" if s else f"ID {sid}")
        override = self.app.settings["buff_durations"].get(str(sid))
        self.minutes.set(f"{override / 60:g}" if override else "")

    def _set_duration(self):
        sid = self._selected()
        try:
            minutes = float(self.minutes.get().replace(",", "."))
        except ValueError:
            return
        if sid is None or minutes <= 0:
            return
        self.app.settings["buff_durations"][str(sid)] = round(minutes * 60)
        self.app.save_settings()
        self._refresh(sid)

    def _clear_duration(self):
        sid = self._selected()
        if sid is None:
            return
        self.app.settings["buff_durations"].pop(str(sid), None)
        self.minutes.set("")
        self.app.save_settings()
        self._refresh(sid)

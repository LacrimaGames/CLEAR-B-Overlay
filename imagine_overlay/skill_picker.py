"""Pick the skills whose cooldowns the rotation bar shows (Rotation bar tab: Add skills).

The list comes from the character's client: its active skills (cooldowns.active: not passive
ones, emotes or items), the ones used since it logged in first. Items have skills too (Muscle Drink,
Hustle Drink...) with cooldowns of their own: with "Also items" ticked, a search finds them as
well. Names and icons are the client's own, read a few hundred at a time, and kept
(cooldowns.json) so the tab can list tracked skills while the character is offline.
"""
import tkinter as tk
from tkinter import messagebox, ttk

from . import cooldowns as CD, popups, theme as T

THUMB = 20
SHOWN = 120                  # search results listed at most
CHUNK = 250                  # names read per step


class SkillPicker:
    def __init__(self, app, client):
        self.app, self.client = app, client
        self.name = app.current
        top = self.top = tk.Toplevel(app.root)
        top.title(f"Select skills for {self.name}")
        top.configure(bg=T.BG)
        top.geometry("420x520")
        body = tk.Frame(top, bg=T.BG, padx=14, pady=12)
        body.pack(fill="both", expand=True)
        T.label(body, "Skill cooldowns on the rotation bar", bg=T.BG, font=T.FONT_HEAD).pack(anchor="w")
        T.label(body, "Double-click a skill, or select it and then select Add. The list shows your active "
                      "skills, starting with those you have used since logging in. Type to search.", bg=T.BG,
                fg=T.MUTED, wraplength=380, justify="left").pack(
            anchor="w", pady=(2, 8))
        self.v_search = tk.StringVar()
        entry = ttk.Entry(body, textvariable=self.v_search)
        entry.pack(fill="x")
        self.v_search.trace_add("write", lambda *a: self.fill())
        self.v_items = tk.BooleanVar(value=False)
        ttk.Checkbutton(body, text="Also show items (Muscle Drink, Hustle Drink…)", variable=self.v_items,
                        command=self.fill).pack(anchor="w", pady=(4, 0))
        style = ttk.Style(top)
        style.configure("Skills.Treeview", rowheight=THUMB + 6)
        self.tree = ttk.Treeview(body, show="tree", selectmode="browse", style="Skills.Treeview")
        self.tree.pack(fill="both", expand=True, pady=(8, 0))
        self.tree.bind("<Double-1>", lambda e: self.add())
        buttons = tk.Frame(body, bg=T.BG)
        buttons.pack(fill="x", pady=(10, 0))
        self.status = T.label(buttons, "", bg=T.BG, fg=T.MUTED, font=T.FONT_SMALL)
        self.status.pack(side="left")
        ttk.Button(buttons, text="Close", style="Ghost.TButton", command=top.destroy).pack(side="right")
        ttk.Button(buttons, text="Add", style="Accent.TButton", command=self.add).pack(side="right", padx=(0, 6))
        self.images = {}
        self.blank = tk.PhotoImage(master=top, width=THUMB, height=THUMB)
        self.addresses = CD.addresses(client.switches)
        self.own = set(CD.active(client))
        self.todo = [n for n in self.addresses if n not in self.own]     # the items' names: later
        self.names = {}               # skill -> name, as read so far
        self.used = CD.used(client)
        for n in set(self.used) | self.own:
            self.names[n] = CD.name_of(app, client, n)
        popups.dress(top, app)
        entry.focus_set()
        self.fill()
        top.after(30, self._read_names)

    def _read_names(self):
        """A few hundred names at a time, so the window stays responsive."""
        if not self.top.winfo_exists():
            return
        for n in self.todo[:CHUNK]:
            try:
                self.names.setdefault(n, CD.name_of(self.app, self.client, n))
            except Exception:
                pass
        self.todo = self.todo[CHUNK:]
        if self.todo:
            self.status.configure(text=f"Loading skill names… {len(self.names)} of {len(self.addresses)}")
            self.top.after(15, self._read_names)
        else:
            self.status.configure(text="")
            if self.v_search.get().strip():
                self.fill()

    def _image(self, n):
        if n not in self.images:
            try:
                self.images[n] = self.app.skill_icon(CD.icon_of(self.client, n), THUMB)
            except Exception:
                self.images[n] = self.blank
        return self.images[n]

    def fill(self):
        self.tree.delete(*self.tree.get_children())
        tracked = set(self.app.char_settings(self.name).get("cooldown_skills") or [])
        text = self.v_search.get().strip().lower()
        items = self.v_items.get()
        mine = lambda n: n in self.own or items
        if not text:
            used = [n for n in self.used if mine(n)]
            group = self.tree.insert("", "end", text="  Used since you logged in", open=True)
            for n in sorted(used, key=lambda k: self.names.get(k, "")):
                self._row(group, n, tracked)
            if not used:
                self.tree.insert(group, "end", text="  (none yet)")
            group = self.tree.insert("", "end", text="  Your active skills", open=True)
            for n in sorted((n for n in self.own if n not in used), key=lambda k: self.names.get(k, "")):
                if not self.names.get(n, "").startswith("Skill "):
                    self._row(group, n, tracked)
            return
        found = sorted((name, n) for n, name in self.names.items()
                       if mine(n) and text in name.lower() and not name.startswith("Skill "))
        for name, n in found[:SHOWN]:
            self._row("", n, tracked)
        if len(found) > SHOWN:
            self.tree.insert("", "end", text=f"  … {len(found) - SHOWN} more. Type more of the name to narrow "
                                             "the list.")
        if not found:
            self.tree.insert("", "end", text="  No matching skills found" +
                             (" yet (still reading names)" if self.todo else ""))

    def _row(self, parent, n, tracked):
        mark = "  ✓ " if n in tracked else "  "
        self.tree.insert(parent, "end", iid=f"s{n}", text=mark + self.names.get(n, f"Skill {n}"),
                         image=self._image(n))

    def add(self):
        pick = [i for i in self.tree.selection() if i.startswith("s")]
        if not pick:
            return
        n = int(pick[0][1:])
        s = self.app.char_settings(self.name)
        skills = s.setdefault("cooldown_skills", [])
        if n in skills:
            self.status.configure(text="Already on the rotation bar.")
            return
        if len(skills) >= CD.MOST_TRACKED:
            messagebox.showinfo("Skill cooldowns", f"You can track up to {CD.MOST_TRACKED} skills. Remove one first.",
                                parent=self.top)
            return
        skills.append(n)
        self.app.cooldowns.names[n] = [self.names.get(n, f"Skill {n}"), CD.icon_of(self.client, n)]
        self.app.cooldowns.dirty = True
        self.app.cooldowns.save(force=True)
        self.app.save_settings()
        self.app.cooldowns_changed()
        self.status.configure(text=f"Added {self.names.get(n, f'Skill {n}')}.")
        self.fill()


def open_picker(app):
    client = app._client_of(app.current) if app.current else None
    if client is None or getattr(client, "switches", None) is None:
        messagebox.showinfo("Skill cooldowns", f"Log in with {app.current} first. The skill list is read from "
                                               "the game.", parent=app.root)
        return None
    if not CD.addresses(client.switches):
        messagebox.showinfo("Skill cooldowns", "The skill list is still loading. Try again in a few seconds.",
                            parent=app.root)
        return None
    return SkillPicker(app, client)

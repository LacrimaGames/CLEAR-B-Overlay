"""The class picker: a character's classes choose which buffs its overlay watches.

Shown to every character that has no class yet, and again from "Classes" in the app. A
character must have at least one class (the dashboard shows it), so while it
has none the picker can't be skipped or closed. Every class lists the buffs it adds; applying a
new choice swaps the old classes' buffs for the new ones and keeps buffs picked by hand.
"""
import tkinter as tk
from tkinter import messagebox, ttk

from . import presets as P
from .. import popups, theme as T


class ClassPicker:
    def __init__(self, app, name, on_done=None):
        self.app, self.name, self.on_done = app, name, on_done
        self.settings = app.char_settings(name)
        self.table = app.status_table()
        chosen, demon = set(self.settings["classes"]), set(self.settings["classes_demon"])

        self.top = tk.Toplevel(app.root, bg=T.BG)
        self.top.title(f"Classes of {name}")
        height = min(900, self.top.winfo_screenheight() - 120)      # fits the screen; scrolls inside
        self.top.geometry(f"860x{height}")
        self.top.minsize(700, 420)
        self.required = not self.settings["classes"]       # none yet: one must be picked
        self.top.protocol("WM_DELETE_WINDOW", self.skip)
        if self.required:
            self.top.transient(app.root)       # stays above the app window, which waits for it
        T.dark_title_bar(self.top)
        self.top.lift()
        self.top.focus_force()
        frame = tk.Frame(self.top, bg=T.BG, padx=16, pady=12)
        frame.pack(fill="both", expand=True)

        T.label(frame, f"Which classes does {name} play?", bg=T.BG, font=T.FONT_TITLE).pack(anchor="w")
        T.paragraph(frame, "Select every class you play (at least one). Their buffs will be added to the "
                           "overlay’s watched buffs. You can change your selections at any time under Classes or "
                           "Choose Buffs. Your selections are also shown on the Dashboard. New to CLEAR-B? "
                           "Select Guide in the bottom-left corner for an explanation of every setting.",
                    bg=T.BG).pack(fill="x", pady=(0, 8))

        buttons = tk.Frame(frame, bg=T.BG)
        buttons.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Button(buttons, text="Apply", style="Accent.TButton", command=self.apply).pack(side="right")
        if not self.required:
            ttk.Button(buttons, text="Cancel", style="Ghost.TButton", command=self.skip).pack(side="right", padx=8)

        area, grid = T.scrolled(frame)
        area.pack(fill="both", expand=True)
        grid.columnconfigure(0, weight=1, uniform="c")
        grid.columnconfigure(1, weight=1, uniform="c")
        self.picked, self.demon = {}, {}
        for i, c in enumerate(P.CLASSES):
            card = T.card(grid)
            card.grid(row=i // 2, column=i % 2, sticky="nsew", padx=4, pady=4)
            body = tk.Frame(card, bg=T.CARD, padx=10, pady=6)
            body.pack(fill="both", expand=True)
            self.picked[c.key] = tk.BooleanVar(value=c.key in chosen)
            ttk.Checkbutton(body, text=c.name, style="Card.TCheckbutton", variable=self.picked[c.key],
                            command=self._sync).pack(anchor="w")
            text = self._buff_text(c)
            if text:                      # (a class with no buffs has only its note)
                T.paragraph(body, text, fg=T.FAINT, font=T.FONT_SMALL).pack(fill="x")
            if c.demon_option:
                self.demon[c.key] = tk.BooleanVar(value=c.key in demon)
                box = ttk.Checkbutton(body, text="Also track these buffs on my demon", style="Card.TCheckbutton",
                                      variable=self.demon[c.key])
                box.pack(anchor="w", pady=(2, 0))
                self.demon[c.key].box = box
            if c.note:
                T.paragraph(body, c.note, fg=T.MUTED, font=T.FONT_SMALL).pack(fill="x", pady=(2, 0))
        self._sync()
        popups.dress(self.top, app)

    def _name(self, sid):
        status = self.table.get(sid)
        return status.name if status else f"Status {sid}"

    def _buff_text(self, c):
        parts = []
        for label, entries in (("", c.you), ("Demon: ", c.partner), ("Party: ", c.party), ("Target: ", c.target)):
            names = []
            for entry in entries:
                sid, needs = entry if isinstance(entry, tuple) else (entry, None)
                names.append(self._name(sid) + (f" (with {P.BY_KEY[needs].name})" if needs else ""))
            if names:
                parts.append(label + ", ".join(names))
        return "\n".join(parts)

    def _sync(self):
        """The demon box only counts, and only works, for a ticked class."""
        for key, var in self.demon.items():
            var.box.state(["!disabled"] if self.picked[key].get() else ["disabled"])

    def apply(self):
        classes = [k for k, v in self.picked.items() if v.get()]
        if not classes:
            messagebox.showinfo(f"Classes of {self.name}", "Select at least one class.", parent=self.top)
            return
        demon = [k for k, v in self.demon.items() if v.get() and k in classes]
        P.apply_classes(self.settings, classes, demon)
        self._close()

    def skip(self):
        if self.required:                  # no class yet: it must be picked
            messagebox.showinfo(f"Classes of {self.name}", f"Select at least one class for {self.name}, then "
                                                           "select Apply.", parent=self.top)
            return
        self._close()

    def _close(self):
        self.app.save_settings()
        self.top.destroy()
        if self.on_done:
            self.on_done()

"""Tools, Dungeon Guide: the pop-up's switch, the dungeons hidden from it, and the guides (the
app's and yours): New guide and Edit open the guide maker (maker.py); Import and Export move a
guide as one file, to send or to take in; where the dungeon and quest data comes from (BABEL, by
Rubito). Tools, Quest Tracker (QuestsPage): the quest tracker's switch and hidden quests (per
character)."""
import logging
import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .. import theme as T
from . import data as D
from .popup import OPENS

log = logging.getLogger("guides")


class GuidesPage:
    def __init__(self, app, parent):
        self.app = app
        self.maker = None                 # the open guide maker, if any
        self.frame, inner = T.scrolled(parent)
        inner.columnconfigure(0, weight=1, uniform="c")
        inner.columnconfigure(1, weight=1, uniform="c")
        left, right = tk.Frame(inner, bg=T.BG), tk.Frame(inner, bg=T.BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        body = app._section(left, "Dungeon Guide",
                            "Opens in-game when you enter a dungeon and closes when you leave it. The map "
                            "shows the floor, your position, and the enemies that are still alive. In 85 "
                            "dungeons, a list of steps follows you automatically. Most other dungeons have a "
                            "text guide next to the map. The other tabs list enemies with their weaknesses, "
                            "drops, routes made by players, and your own notes. In the header, select the four "
                            "arrows for the large guide, the small screen for the small guide, or – for the "
                            "header only. Select ⚙ to change the width and text size. Applies to all "
                            "characters.")
        self.v_on = tk.BooleanVar(value=app.settings.get("dungeon_guide", True))
        ttk.Checkbutton(body, text="Automatically show the Dungeon Guide when entering a dungeon", style="Card.TCheckbutton",
                        variable=self.v_on, command=self.toggle).grid(row=2, column=0, sticky="w", pady=(4, 0))
        T.label(body, "Open the guide as").grid(row=3, column=0, sticky="w", pady=(8, 0))
        self.v_opens = tk.StringVar(value=next(iter(OPENS)))
        line = tk.Frame(body, bg=T.CARD)
        line.grid(row=4, column=0, sticky="ew", pady=(2, 0))
        T.flow(line, [ttk.Radiobutton(line, text=text, value=value, variable=self.v_opens, style="Card.TRadiobutton",
                                      command=self.toggle) for value, text in OPENS.items()])
        self.opens_line = line
        hidden = tk.Frame(body, bg=T.CARD)
        hidden.grid(row=5, column=0, sticky="w", pady=(8, 0))
        self.hidden_note = T.label(hidden, "", fg=T.MUTED)
        self.hidden_note.pack(side="left")
        self.unhide = ttk.Button(hidden, text="Show All Again", style="Small.TButton", command=self.show_hidden)
        self.unhide.pack(side="left", padx=(8, 0))
        body.columnconfigure(0, weight=1)

        body = app._section(left, "Your guides",
                            "Create your own dungeon guide with routes, maps, boss notes, and loot information "
                            "for each floor, or import a guide shared by another player. Your custom content "
                            "appears alongside BABEL data in the Dungeon Guide.")
        tree_box = tk.Frame(body, bg=T.CARD)
        tree_box.grid(row=2, column=0, sticky="ew", pady=(4, 0))
        self.tree = ttk.Treeview(tree_box, columns=("floors", "from"), show="tree headings", height=8,
                                 selectmode="browse")
        self.tree.heading("#0", text="Dungeon", anchor="w")
        self.tree.heading("floors", text="Floors", anchor="w")
        self.tree.heading("from", text="From", anchor="w")
        self.tree.column("#0", width=200, stretch=True)
        self.tree.column("floors", width=50, stretch=False)
        self.tree.column("from", width=70, stretch=False)
        self.tree.pack(fill="x")
        self.tree.bind("<Double-1>", lambda e: self.edit())
        buttons = tk.Frame(body, bg=T.CARD)
        buttons.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        T.flow(buttons, [
            ttk.Button(buttons, text=text, style="Accent.TButton" if text == "New Guide" else "Small.TButton",
                       command=command)
            for text, command in (("New Guide", self.new), ("Edit", self.edit), ("Import", self.import_file),
                                  ("Export", self.export), ("Delete", self.delete))])
        self.status = T.paragraph(body, "", fg=T.MUTED)
        self.status.grid(row=4, column=0, sticky="ew", pady=(8, 0))
        body.columnconfigure(0, weight=1)

        from .. import tool_previews as TP       # (here: it imports the overlays, which import this)
        self.preview = TP.GuidePreview(app, right)
        data_source(app, right)
        self.refresh()
        self.load()

    # ------------------------------------------------------------ the switch and the hidden ones

    def load(self):
        """The Dungeon Guide's switch and how it opens (a ⚙ may have changed them)."""
        self.v_on.set(bool(self.app.settings.get("dungeon_guide", True)))
        opens = self.app.settings.get("guide_open_as")
        self.v_opens.set(opens if opens in OPENS else next(iter(OPENS)))

    def toggle(self):
        self.app.settings["dungeon_guide"] = bool(self.v_on.get())
        self.app.settings["guide_open_as"] = self.v_opens.get()
        self.app.save_settings()

    def show_hidden(self):
        self.app.settings["guide_hidden"] = []
        self.app.save_settings()
        self.refresh()
        self.say("Show the guides for all hidden dungeons again.")

    # ------------------------------------------------------------ the list

    def refresh(self):
        files = getattr(self.app, "guide_files", {}) or {}
        picked = self.picked()
        self.tree.delete(*self.tree.get_children())
        for k, (guide, source) in sorted(files.items(), key=lambda kv: kv[1][0]["dungeon"].lower()):
            self.tree.insert("", "end", iid=k, text=guide["dungeon"],
                             values=(len(guide["floors"]), "Yours" if source == "yours" else "The app"))
        if picked and self.tree.exists(picked):
            self.tree.selection_set(picked)
        hidden = self.app.settings.get("guide_hidden") or []
        self.hidden_note.configure(text=(f"Hidden: {len(hidden)} dungeons" if len(hidden) != 1 else
                                         f"Hidden: {len(hidden)} dungeon")
                                   if hidden else "No dungeons are hidden.")
        if hidden:
            self.unhide.pack(side="left", padx=(8, 0))
        else:
            self.unhide.pack_forget()

    def picked(self):
        sel = self.tree.selection()
        return sel[0] if sel else None

    def picked_guide(self):
        k = self.picked()
        files = getattr(self.app, "guide_files", {}) or {}
        return files.get(k) if k else None

    def say(self, text, color=None):
        self.status.configure(text=text, fg=color or T.MUTED)

    # ------------------------------------------------------------ the buttons

    def open_maker(self, guide, source):
        from .maker import GuideMaker
        if self.maker is not None:
            try:
                self.maker.win.lift()
                self.say("Close the open Guide Editor first (select Save or Cancel).")
                return
            except tk.TclError:
                self.maker = None
        self.maker = GuideMaker(self, guide, source)

    def new(self):
        self.open_maker(None, None)

    def edit(self):
        found = self.picked_guide()
        if found is None:
            self.say("Select a guide from the list first.")
            return
        self.open_maker(*found)

    def import_file(self):
        path = filedialog.askopenfilename(parent=self.frame, title="A dungeon guide to take in",
                                          filetypes=[("Dungeon guides", "*.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            guide = D.read_file(path)
        except ValueError as e:
            self.say(f"Could not import the guide: {e}.", T.RED)
            return
        files = getattr(self.app, "guide_files", {}) or {}
        mine = files.get(D.key(guide["dungeon"]))
        if mine and mine[1] == "yours" and not messagebox.askyesno(
                "Replace your guide?", f"A guide for {guide['dungeon']} already exists. Replace it?",
                parent=self.frame):
            return
        D.save(guide)
        self.app.reload_guides()
        self.refresh()
        if self.tree.exists(D.key(guide["dungeon"])):
            self.tree.selection_set(D.key(guide["dungeon"]))
        self.say((f"Imported the guide for {guide['dungeon']} ({len(guide['floors'])} floors)." if len(guide['floors']) != 1 else
                  f"Imported the guide for {guide['dungeon']} ({len(guide['floors'])} floor)."), T.GREEN)

    def export(self):
        found = self.picked_guide()
        if found is None:
            self.say("Select a guide from the list first.")
            return
        guide = found[0]
        path = filedialog.asksaveasfilename(parent=self.frame, title="Save the guide as a file",
                                            initialfile=D.file_name(guide["dungeon"]), defaultextension=".json",
                                            filetypes=[("Dungeon guides", "*.json")])
        if not path:
            return
        try:
            D.export(guide, path)
        except OSError as e:
            self.say(f"Could not save the guide: {e}", T.RED)
            return
        self.say(f"Saved as {os.path.basename(path)}. Share this file with others; they can load it using Import.",
                 T.GREEN)

    def delete(self):
        found = self.picked_guide()
        if found is None:
            self.say("Select a guide from the list first.")
            return
        guide, source = found
        if source != "yours":
            self.say(("This guide is included with the app and cannot be deleted. Edit it to create your own "
                      "version."))
            return
        if not messagebox.askyesno("Delete the guide?", f"Delete your guide for {guide['dungeon']}? This cannot "
                                                        "be undone.",
                                   parent=self.frame):
            return
        D.delete(guide["dungeon"])
        self.app.reload_guides()
        self.refresh()
        self.say(f"Your guide for {guide['dungeon']} has been deleted.")


def data_source(app, parent):
    """Where the dungeon and quest data comes from (the Dungeon Guide's and Quest Tracker's pages)."""
    body = app._section(parent, "Data sources",
                        "Dungeon maps, steps, enemies, affinities, drops, and quest steps are sourced with "
                        "permission from BABEL (MegaTen Player Tools) by Rubito under the MIT license. The "
                        "data comes from the public server’s scripts, not NewMoon’s live server, so some "
                        "details may differ from the live game. Maps that BABEL does not have are made from "
                        "the game’s own map files.")
    body.columnconfigure(0, weight=1)


class QuestsPage:
    """Tools, Quest Tracker: its switch and hidden quests (per character), and a preview."""

    def __init__(self, app, parent):
        self.app = app
        self.frame, inner = T.scrolled(parent)
        inner.columnconfigure(0, weight=1, uniform="c")
        inner.columnconfigure(1, weight=1, uniform="c")
        left, right = tk.Frame(inner, bg=T.BG), tk.Frame(inner, bg=T.BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        body = app._section(left, "Quest Tracker",
                            "Displays your active quests in-game and refreshes their status every few seconds "
                            "(read-only). Quests with objectives in your current area appear first and are "
                            "marked “Here.” Select a quest to view its current step, including kill counts, "
                            "NPCs and locations, and dialogue choices. Select Hide This Quest to move it to "
                            "Hidden. Use ⚙ to adjust the tracker width, text size, and visibility.")
        self.v_quests = tk.BooleanVar(value=True)
        ttk.Checkbutton(body, text="Show the Quest Tracker for this character", style="Card.TCheckbutton",
                        variable=self.v_quests, command=self.toggle_quests).grid(row=2, column=0, sticky="w",
                                                                                  pady=(4, 0))
        row = tk.Frame(body, bg=T.CARD)
        row.grid(row=3, column=0, sticky="w", pady=(8, 0))
        self.quests_note = T.label(row, "", fg=T.MUTED)
        self.quests_note.pack(side="left")
        self.unhide_quests = ttk.Button(row, text="Show All Again", style="Small.TButton", command=self.show_quests)
        self.unhide_quests.pack(side="left", padx=(8, 0))
        body.columnconfigure(0, weight=1)

        data_source(app, left)
        from .. import tool_previews as TP
        self.preview = TP.QuestPreview(app, right)
        self.load()

    # ------------------------------------------------------------ the quest tracker (per character)

    def char(self):
        name = getattr(self.app, "current", None)
        return self.app.char_settings(name) if name and hasattr(self.app, "char_settings") else None

    def load(self):
        """The character shown: its quest tracker switch and hidden quests."""
        s = self.char()
        self.v_quests.set(bool(s.get("quest_tracker", True)) if s else True)
        hidden = (s or {}).get("quests_hidden") or []
        self.quests_note.configure(text=(f"Hidden: {len(hidden)} quests" if len(hidden) != 1 else
                                         f"Hidden: {len(hidden)} quest")
                                   if hidden else "No quests are hidden.")
        if hidden:
            self.unhide_quests.pack(side="left", padx=(8, 0))
        else:
            self.unhide_quests.pack_forget()

    def toggle_quests(self):
        s = self.char()
        if s is not None:
            s["quest_tracker"] = bool(self.v_quests.get())
            self.app.save_settings()

    def show_quests(self):
        s = self.char()
        if s is not None:
            s["quests_hidden"] = []
            self.app.save_settings()
        self.load()

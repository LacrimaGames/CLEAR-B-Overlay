"""The guide maker (Tools, Dungeon Guide, New guide / Edit): a dungeon's guide, floor by floor.

The dungeon (from the list, or typed), its level and party; then its floors, in order. "The floor
I'm on" reads which room your character is in (reading only), so the guide knows the floor when
you're there. Each floor has four parts, each behind its tick:

  There's a route to follow   paste the steps: 1. / 1) / A) / a. / Step 1: / - ... a line
                              without a number joins the step above (the preview shows how it
                              was read)
  Map picture                 Add image (PNG or GIF), Screenshot (Windows' snip) or Paste (a
                              picture you copied); click on it to put step 1, 2, ... on it
  Boss on this floor          its name, what it's weak to, what to watch out for; more than one
  Loot table                  the entries divided by ";"

Save keeps it as yours (data.save); Show the pop-up shows it over the game now, as it will look.
"""
import base64
import copy
import logging
import os
import tempfile
import time
import tkinter as tk
from tkinter import filedialog, ttk

from .. import popups, theme as T, zones as Z
from ..teleport import own_pictures as OWN
from . import data as D
from .popup import map_scale

log = logging.getLogger("guides")

MAP_MOST = 1000            # a map's longest side when kept, in pixels (a bigger one is thinned)
PREVIEW_W, PREVIEW_H = 420, 300
SNIP_EVERY_MS = 300
WEAK_PER_ROW = 6
EDITOR_H = 520             # the floor editor's height at most (it scrolls beyond)


def text_box(parent, height, width=52):
    return tk.Text(parent, height=height, width=width, wrap="word", bg=T.CARD_HI, fg=T.TEXT, insertbackground=T.TEXT,
                   relief="flat", font=T.FONT, highlightthickness=1, highlightbackground=T.BORDER,
                   highlightcolor=T.ACCENT, padx=6, pady=4, undo=True)


def entry(parent, var, width):
    return tk.Entry(parent, textvariable=var, bg=T.CARD_HI, fg=T.TEXT, insertbackground=T.TEXT, relief="flat",
                    font=T.FONT, highlightthickness=1, highlightbackground=T.BORDER, highlightcolor=T.ACCENT,
                    width=width)


def image_to_map(root, image):
    """A Tk image as a guide's map {"png", "w", "h", "marks"}: thinned to MAP_MOST at most."""
    w, h = image.width(), image.height()
    if w <= 0 or h <= 0:
        raise ValueError("an empty picture")
    k = max(1, -(-max(w, h) // MAP_MOST))
    if k > 1:
        small = tk.PhotoImage(master=root)
        small.tk.call(small, "copy", image, "-subsample", k, k)
        image = small
    fd, path = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        image.write(path, format="png")
        with open(path, "rb") as f:
            data = f.read()
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    return {"png": base64.b64encode(data).decode("ascii"), "w": image.width(), "h": image.height(), "marks": []}


class BossBlock:
    """One boss in the editor: name, weaknesses, what to watch out for."""

    def __init__(self, maker, parent, boss):
        self.maker = maker
        self.frame = tk.Frame(parent, bg=T.CARD_HI, padx=8, pady=6)
        self.frame.pack(fill="x", pady=(4, 0))
        top = tk.Frame(self.frame, bg=T.CARD_HI)
        top.pack(fill="x")
        T.label(top, "Name", bg=T.CARD_HI, fg=T.MUTED).pack(side="left")
        self.v_name = tk.StringVar(value=boss.get("name", ""))
        entry(top, self.v_name, 28).pack(side="left", padx=(6, 0))
        ttk.Button(top, text="Remove Boss", style="Small.TButton", command=self.remove).pack(side="right")
        T.label(self.frame, "Weak to", bg=T.CARD_HI, fg=T.MUTED).pack(anchor="w", pady=(6, 0))
        grid = tk.Frame(self.frame, bg=T.CARD_HI)
        grid.pack(anchor="w")
        self.v_weak = {}
        for i, element in enumerate(D.ELEMENTS):
            v = tk.BooleanVar(value=element in boss.get("weak", ()))
            self.v_weak[element] = v
            tk.Checkbutton(grid, text=element, variable=v, bg=T.CARD_HI, fg=T.TEXT, selectcolor=T.CARD,
                           activebackground=T.CARD_HI, activeforeground=T.TEXT, font=T.FONT, bd=0,
                           highlightthickness=0).grid(row=i // WEAK_PER_ROW, column=i % WEAK_PER_ROW, sticky="w",
                                                      padx=(0, 8))
        T.label(self.frame, "Watch out for", bg=T.CARD_HI, fg=T.MUTED).pack(anchor="w", pady=(6, 0))
        self.watch = text_box(self.frame, 2, 46)
        self.watch.configure(bg=T.CARD)
        self.watch.insert("1.0", boss.get("watch", ""))
        self.watch.pack(fill="x")

    def value(self):
        return {"name": self.v_name.get().strip(), "weak": [e for e, v in self.v_weak.items() if v.get()],
                "watch": self.watch.get("1.0", "end").strip()}

    def remove(self):
        self.maker.bosses.remove(self)
        self.frame.destroy()
        self.maker.fit()


class GuideMaker:
    def __init__(self, page, guide, source):
        self.page, self.app = page, page.app
        self.source = source
        self.guide = copy.deepcopy(guide) if guide else D.new_guide()
        self.old_dungeon = guide["dungeon"] if guide and source == "yours" else None
        self.cur = 0
        self.bosses = []
        self.snip = None
        self.preview_image = None
        win = self.win = tk.Toplevel(self.app.root)
        win.title("Dungeon guide maker")
        win.configure(bg=T.CARD)
        T.dark_title_bar(win)
        body = tk.Frame(win, bg=T.CARD, padx=14, pady=12)
        body.pack(fill="both", expand=True)

        head = tk.Frame(body, bg=T.CARD)
        head.pack(fill="x")
        T.label(head, "Dungeon", font=T.FONT_BOLD).pack(side="left")
        self.v_dungeon = tk.StringVar(value=self.guide["dungeon"])
        ttk.Combobox(head, textvariable=self.v_dungeon, values=Z.PICK, width=30).pack(side="left", padx=(6, 14))
        T.label(head, "Level", font=T.FONT_BOLD).pack(side="left")
        self.v_level = tk.StringVar(value=self.guide["level"])
        entry(head, self.v_level, 6).pack(side="left", padx=(6, 14))
        T.label(head, "Party", font=T.FONT_BOLD).pack(side="left")
        self.v_party = tk.StringVar(value=self.guide["party"])
        entry(head, self.v_party, 6).pack(side="left", padx=(6, 0))

        main = tk.Frame(body, bg=T.CARD)
        main.pack(fill="both", expand=True, pady=(12, 0))
        self._build_floors(main)
        self._build_editor(main)

        self.status = T.label(body, "", fg=T.MUTED, wraplength=760, justify="left")
        self.status.pack(fill="x", pady=(8, 0))
        bottom = tk.Frame(body, bg=T.CARD)
        bottom.pack(fill="x", pady=(8, 0))
        ttk.Button(bottom, text="Preview Guide", style="Small.TButton", command=self.show_popup).pack(side="left")
        ttk.Button(bottom, text="Export Guide File", style="Small.TButton", command=self.export).pack(
            side="left", padx=(6, 0))
        ttk.Button(bottom, text="Cancel", style="Ghost.TButton", command=self.close).pack(side="right")
        ttk.Button(bottom, text="Save", style="Accent.TButton", command=self.save).pack(side="right", padx=(0, 6))
        win.protocol("WM_DELETE_WINDOW", self.close)
        popups.dress(win, self.app)
        self.fill_floors()
        self.load_floor(0)
        win.update_idletasks()
        frame = page.frame
        x = frame.winfo_rootx() + max(0, (frame.winfo_width() - win.winfo_reqwidth()) // 2)
        win.geometry(f"+{max(0, x)}+{max(0, frame.winfo_rooty() - 40)}")

    # ------------------------------------------------------------ the floors

    def _build_floors(self, main):
        side = tk.Frame(main, bg=T.CARD)
        side.pack(side="left", fill="y", padx=(0, 12))
        T.label(side, "Floors", font=T.FONT_BOLD).pack(anchor="w")
        self.floor_list = tk.Listbox(side, height=10, width=24, bg=T.CARD_HI, fg=T.TEXT, selectbackground=T.ACCENT_SOFT,
                                     selectforeground=T.TEXT, relief="flat", highlightthickness=1,
                                     highlightbackground=T.BORDER, activestyle="none", exportselection=False,
                                     font=T.FONT)
        self.floor_list.pack(fill="y", pady=(4, 0))
        self.floor_list.bind("<<ListboxSelect>>", lambda e: self.pick_floor())
        row = tk.Frame(side, bg=T.CARD)
        row.pack(fill="x", pady=(6, 0))
        ttk.Button(row, text="+ Add Floor", style="Small.TButton", command=self.add_floor).pack(side="left")
        ttk.Button(row, text="Remove", style="Small.TButton", command=self.remove_floor).pack(side="left", padx=(4, 0))
        row = tk.Frame(side, bg=T.CARD)
        row.pack(fill="x", pady=(4, 0))
        ttk.Button(row, text="▲", width=3, style="Small.TButton", command=lambda: self.move_floor(-1)).pack(side="left")
        ttk.Button(row, text="▼", width=3, style="Small.TButton", command=lambda: self.move_floor(1)).pack(
            side="left", padx=(4, 0))
        T.label(side, "Floor name", fg=T.MUTED).pack(anchor="w", pady=(10, 0))
        self.v_floor_name = tk.StringVar()
        name = entry(side, self.v_floor_name, 24)
        name.pack(anchor="w", pady=(2, 0))
        name.bind("<KeyRelease>", lambda e: self.rename_floor())
        ttk.Button(side, text="The Floor I’m On", style="Small.TButton", command=self.floor_here).pack(
            anchor="w", pady=(10, 0))
        self.zones_note = T.label(side, "", fg=T.FAINT, font=T.FONT_SMALL, wraplength=170, justify="left")
        self.zones_note.pack(anchor="w", pady=(4, 0))
        self.clear_zones = ttk.Button(side, text="Clear Detected Rooms", style="Small.TButton",
                                      command=self.forget_zones)

    def fill_floors(self):
        self.floor_list.delete(0, "end")
        for i, floor in enumerate(self.guide["floors"], 1):
            self.floor_list.insert("end", f"{i}. {floor['name']}")
        self.floor_list.selection_clear(0, "end")
        self.floor_list.selection_set(self.cur)

    def pick_floor(self):
        sel = self.floor_list.curselection()
        if not sel or sel[0] == self.cur:
            return
        self.store_floor()
        self.load_floor(sel[0])

    def add_floor(self):
        if len(self.guide["floors"]) >= D.MOST_FLOORS:
            self.say(f"A guide can contain up to {D.MOST_FLOORS} floors.")
            return
        self.store_floor()
        self.guide["floors"].append(D.new_floor(f"Floor {len(self.guide['floors']) + 1}"))
        self.load_floor(len(self.guide["floors"]) - 1)

    def remove_floor(self):
        if len(self.guide["floors"]) <= 1:
            self.say("A guide must contain at least one floor.")
            return
        del self.guide["floors"][self.cur]
        self.load_floor(min(self.cur, len(self.guide["floors"]) - 1), store=False)

    def move_floor(self, step):
        to = self.cur + step
        floors = self.guide["floors"]
        if not 0 <= to < len(floors):
            return
        self.store_floor()
        floors[self.cur], floors[to] = floors[to], floors[self.cur]
        self.cur = to
        self.fill_floors()

    def rename_floor(self):
        self.guide["floors"][self.cur]["name"] = self.v_floor_name.get().strip()[:D.MOST_NAME]
        self.floor_list.delete(self.cur)
        self.floor_list.insert(self.cur, f"{self.cur + 1}. {self.guide['floors'][self.cur]['name']}")
        self.floor_list.selection_set(self.cur)

    def client(self):
        """The client of the character picked in the app (else any), or None."""
        app = self.app
        client = app._client_of(app.current) if getattr(app, "current", None) else None
        return client or next((c for c in app.clients.values() if c.name), None)

    def floor_here(self):
        """The room your character is in is (part of) this floor."""
        client = self.client()
        if client is None:
            self.say("Log in to the game first. The current floor is detected from your character’s location.", T.RED)
            return
        try:
            zone = int(client.reads.zone())
        except Exception as e:
            log.debug("guide maker: zone read failed: %s", e)
            self.say("Could not determine your character’s location. You may be on a loading screen; try again.", T.RED)
            return
        name = self.app.zone_names.of(client.pid, zone)
        floor = self.guide["floors"][self.cur]
        if zone not in floor["zones"]:
            floor["zones"].append(zone)
        if name and (not floor["name"] or floor["name"].startswith("Floor ") and floor["name"][6:].isdigit()):
            floor["name"] = name[:D.MOST_NAME]
            self.v_floor_name.set(floor["name"])
            self.rename_floor()
        dungeon = Z.dungeon_of(zone, name) if name else None
        if dungeon and not self.v_dungeon.get().strip():
            self.v_dungeon.set(dungeon)
        self.show_zones()
        self.say(f"This floor is now linked to {client.name}’s location" + (f": {name}." if name else
                 ". Its name will appear the next time you enter."), T.GREEN)

    def forget_zones(self):
        self.guide["floors"][self.cur]["zones"] = []
        self.show_zones()

    def show_zones(self):
        zones = self.guide["floors"][self.cur]["zones"]
        if zones:
            self.zones_note.configure(text=(f"Show this guide when you enter the dungeon ({len(zones)} rooms "
                                            "detected)." if len(zones) != 1 else
                                            f"Show this guide when you enter the dungeon ({len(zones)} room "
                                            "detected)."))
            self.clear_zones.pack(anchor="w", pady=(4, 0))
        else:
            self.zones_note.configure(text="This floor has not been detected yet. Stand on it in-game and select "
                                           "The Floor I’m On. Until then, the guide opens on the first floor.")
            self.clear_zones.pack_forget()

    # ------------------------------------------------------------ one floor's parts

    def _build_editor(self, main):
        outer, inner = T.scrolled(main, bg=T.CARD, max_height=EDITOR_H)
        outer.pack(side="left", fill="both", expand=True)
        self.scroller = outer
        inner.configure(padx=2)
        self.v_route_on, self.v_map_on = tk.BooleanVar(), tk.BooleanVar()
        self.v_boss_on, self.v_loot_on = tk.BooleanVar(), tk.BooleanVar()

        def part(var, text):
            ttk.Checkbutton(inner, text=text, style="Card.TCheckbutton", variable=var,
                            command=self.show_parts).pack(anchor="w", pady=(10, 0))
            frame = tk.Frame(inner, bg=T.CARD)
            return frame

        self.route_part = part(self.v_route_on, "This floor has a route")
        T.label(self.route_part, "Paste your route steps. Supported formats include 1., 1), A), a., Step 1:, and "
                                 "-. Unnumbered lines are appended to the step above.", fg=T.FAINT, font=T.FONT_SMALL, wraplength=520,
                justify="left").pack(anchor="w")
        self.route = text_box(self.route_part, 6)
        self.route.pack(fill="x", pady=(2, 0))
        self.route.bind("<KeyRelease>", lambda e: self.show_steps())
        self.route.bind("<<Paste>>", lambda e: self.win.after(10, self.show_steps))
        self.steps_note = T.label(self.route_part, "", fg=T.MUTED, wraplength=520, justify="left")
        self.steps_note.pack(anchor="w", pady=(2, 0))
        self.route_after = self.route_part     # (where the map part goes: after this one)

        self.map_part = part(self.v_map_on, "This floor has a map")
        row = tk.Frame(self.map_part, bg=T.CARD)
        row.pack(anchor="w")
        for text, command in (("Add Image", self.add_image), ("Screenshot", self.screenshot), ("Paste", self.paste),
                              ("Remove", self.remove_map)):
            ttk.Button(row, text=text, style="Small.TButton", command=command).pack(side="left", padx=(0, 6))
        self.map_canvas = tk.Canvas(self.map_part, width=PREVIEW_W, height=60, bg=T.CARD_HI, highlightthickness=0,
                                    cursor="crosshair")
        self.map_canvas.pack(anchor="w", pady=(6, 0))
        self.map_canvas.bind("<Button-1>", self.put_mark)
        self.map_canvas.bind("<Button-3>", self.take_mark)
        T.label(self.map_part, "Click the map to place route markers in order (1, 2, 3, …). Right-click to "
                               "remove the last marker.", fg=T.FAINT, font=T.FONT_SMALL, wraplength=520,
                justify="left").pack(anchor="w", pady=(2, 0))

        self.boss_part = part(self.v_boss_on, "This floor has a boss")
        self.boss_box = tk.Frame(self.boss_part, bg=T.CARD)
        self.boss_box.pack(fill="x")
        ttk.Button(self.boss_part, text="+ Add Boss", style="Small.TButton", command=self.add_boss).pack(
            anchor="w", pady=(6, 0))

        self.loot_part = part(self.v_loot_on, "This floor has a loot table")
        T.label(self.loot_part, "Separate entries with semicolons (;).", fg=T.FAINT, font=T.FONT_SMALL).pack(anchor="w")
        self.loot = text_box(self.loot_part, 3)
        self.loot.pack(fill="x", pady=(2, 0))
        self.loot.bind("<KeyRelease>", lambda e: self.show_loot())
        self.loot.bind("<<Paste>>", lambda e: self.win.after(10, self.show_loot))
        self.loot_note = T.label(self.loot_part, "", fg=T.MUTED, wraplength=520, justify="left")
        self.loot_note.pack(anchor="w", pady=(2, 0))
        self.parts = [(self.v_route_on, self.route_part), (self.v_map_on, self.map_part),
                      (self.v_boss_on, self.boss_part), (self.v_loot_on, self.loot_part)]

    def show_parts(self):
        """Each ticked part's box shows under its tick."""
        for var, frame in self.parts:
            if var.get():
                if not frame.winfo_ismapped():
                    ticks = [w for w in frame.master.winfo_children() if isinstance(w, ttk.Checkbutton)]
                    tick = ticks[[f for _, f in self.parts].index(frame)]
                    frame.pack(anchor="w", fill="x", after=tick, padx=(22, 0))
            else:
                frame.pack_forget()
        if self.v_boss_on.get() and not self.bosses:
            self.add_boss()
        self.fit()

    def fit(self):
        try:
            self.win.update_idletasks()
            self.scroller.fit()
        except tk.TclError:
            pass

    def load_floor(self, i, store=True):
        if store:
            self.store_floor()
        self.cur = i
        floor = self.guide["floors"][i]
        self.fill_floors()
        self.v_floor_name.set(floor["name"])
        self.route.delete("1.0", "end")
        self.route.insert("1.0", D.join_steps(floor["route"]))
        self.loot.delete("1.0", "end")
        self.loot.insert("1.0", D.join_loot(floor["loot"]))
        for block in self.bosses:
            block.frame.destroy()
        self.bosses = []
        for boss in floor["bosses"]:
            self.bosses.append(BossBlock(self, self.boss_box, boss))
        self.v_route_on.set(bool(floor["route"]))
        self.v_map_on.set(bool(floor["map"]))
        self.v_boss_on.set(bool(floor["bosses"]))
        self.v_loot_on.set(bool(floor["loot"]))
        self.show_steps()
        self.show_loot()
        self.draw_map()
        self.show_zones()
        self.show_parts()

    def store_floor(self):
        """The editor's boxes into the floor shown (an unticked part: emptied)."""
        floor = self.guide["floors"][self.cur]
        floor["name"] = self.v_floor_name.get().strip()[:D.MOST_NAME] or f"Floor {self.cur + 1}"
        floor["route"] = D.split_steps(self.route.get("1.0", "end")) if self.v_route_on.get() else []
        floor["loot"] = D.split_loot(self.loot.get("1.0", "end")) if self.v_loot_on.get() else []
        floor["bosses"] = [b for b in (blk.value() for blk in self.bosses)
                           if b["name"] or b["weak"] or b["watch"]] if self.v_boss_on.get() else []
        if not self.v_map_on.get():
            floor["map"] = None

    def show_steps(self):
        steps = D.split_steps(self.route.get("1.0", "end"))
        self.steps_note.configure(text=((f"Read as {len(steps)} steps:\n" if len(steps) != 1 else
                                         f"Read as {len(steps)} step:\n") +
                                        "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))) if steps else "")
        self.fit()

    def show_loot(self):
        items = D.split_loot(self.loot.get("1.0", "end"))
        self.loot_note.configure(text=(f"{len(items)} entries: " if len(items) != 1 else
                                       f"{len(items)} entry: ") + "  ·  ".join(items)
                                 if items else "")
        self.fit()

    def add_boss(self):
        if len(self.bosses) >= D.MOST_BOSSES:
            self.say(f"A floor can contain up to {D.MOST_BOSSES} bosses.")
            return
        self.bosses.append(BossBlock(self, self.boss_box, {}))
        self.fit()

    # ------------------------------------------------------------ the map

    def set_map(self, image):
        try:
            self.guide["floors"][self.cur]["map"] = image_to_map(self.win, image)
        except (tk.TclError, OSError, ValueError) as e:
            log.warning("guide map not usable: %s", e)
            self.say("This image cannot be used. Try a different image.", T.RED)
            return
        self.v_map_on.set(True)
        self.draw_map()
        self.show_parts()
        m = self.guide["floors"][self.cur]["map"]
        self.say(f"Map added ({m['w']} × {m['h']}). Select a spot on the map to place the step numbers.", T.GREEN)

    def add_image(self):
        path = filedialog.askopenfilename(parent=self.win, title="A map picture",
                                          filetypes=[("Pictures", "*.png *.gif"), ("All files", "*.*")])
        if not path:
            return
        try:
            image = OWN.from_file(self.win, path)
        except tk.TclError:
            self.say(("Could not read this image. PNG and GIF files are supported. For a JPG, open the image, "
                      "copy it, and paste it here."),
                     T.RED)
            return
        self.set_map(image)

    def paste(self):
        try:
            image = OWN.clipboard_picture(self.win)
        except (tk.TclError, OSError) as e:
            log.debug("clipboard picture: %s", e)
            image = None
        if image is None:
            self.say(("The clipboard does not contain an image. Copy an image first (right-click it and select "
                      "Copy Image)."),
                     T.RED)
            return
        self.set_map(image)

    def screenshot(self):
        try:
            OWN.start_snip()
        except OSError as e:
            log.warning("can't open the screen snip: %s", e)
            self.say(("Windows Snipping Tool did not open. You can also press Windows + Shift + S, then paste the "
                      "screenshot here."), T.RED)
            return
        self.snip = (OWN.clipboard_number(), time.monotonic() + OWN.WAIT_FOR_SNIP)
        self.say("Draw a box around the map...")
        self.win.after(SNIP_EVERY_MS, self.watch_snip)

    def watch_snip(self):
        if self.snip is None:
            return
        number, until = self.snip
        try:
            if not self.win.winfo_exists():
                return
        except tk.TclError:
            return
        if time.monotonic() > until:
            self.snip = None
            self.say("No screenshot was captured. Select Screenshot to try again.")
            return
        if OWN.clipboard_number() == number:
            self.win.after(SNIP_EVERY_MS, self.watch_snip)
            return
        self.snip = None
        self.paste()

    def remove_map(self):
        self.guide["floors"][self.cur]["map"] = None
        self.v_map_on.set(False)
        self.draw_map()
        self.show_parts()

    def preview_scale(self):
        m = self.guide["floors"][self.cur]["map"]
        return map_scale(m["w"], m["h"], PREVIEW_W, PREVIEW_H) if m else 1

    def draw_map(self):
        c = self.map_canvas
        c.delete("all")
        m = self.guide["floors"][self.cur]["map"]
        if not m:
            c.configure(height=40)
            c.create_text(PREVIEW_W // 2, 20, text="No map added yet. Select Add Image, Screenshot, or Paste.", fill=T.FAINT,
                          font=T.FONT)
            return
        k = self.preview_scale()
        try:
            image = tk.PhotoImage(master=self.win, data=m["png"], format="png")
            if k > 1:
                small = tk.PhotoImage(master=self.win)
                small.tk.call(small, "copy", image, "-subsample", k, k)
                image = small
        except tk.TclError:
            c.configure(height=40)
            c.create_text(PREVIEW_W // 2, 20, text="This map cannot be displayed.", fill=T.RED, font=T.FONT)
            return
        self.preview_image = image
        c.configure(width=max(PREVIEW_W, image.width()), height=image.height())
        c.create_image(0, 0, image=image, anchor="nw")
        for n, (x, y) in enumerate(m["marks"], 1):
            cx, cy, r = x // k, y // k, 8
            c.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#c9a24a", outline="#000000")
            c.create_text(cx, cy, text=str(n), fill="#000000", font=("Segoe UI", 8, "bold"))

    def put_mark(self, e):
        m = self.guide["floors"][self.cur]["map"]
        if not m:
            return
        k = self.preview_scale()
        x, y = e.x * k, e.y * k
        if not (0 <= x < m["w"] and 0 <= y < m["h"]) or len(m["marks"]) >= D.MOST_MARKS:
            return
        m["marks"].append([int(x), int(y)])
        self.draw_map()

    def take_mark(self, e):
        m = self.guide["floors"][self.cur]["map"]
        if m and m["marks"]:
            m["marks"].pop()
            self.draw_map()

    # ------------------------------------------------------------ the whole guide

    def say(self, text, color=None):
        try:
            self.status.configure(text=text, fg=color or T.MUTED)
        except tk.TclError:
            pass

    def built(self):
        """The guide as it stands in the window (cleaned), or None without a dungeon."""
        self.store_floor()
        self.guide.update(dungeon=self.v_dungeon.get().strip(), level=self.v_level.get().strip(),
                          party=self.v_party.get().strip())
        return D.clean(self.guide)

    def show_popup(self):
        guide = self.built()
        if guide is None:
            self.say("Enter the name of the dungeon first.", T.RED)
            return
        client = self.client()
        if client is None or getattr(client, "buffs", None) is None:
            self.say("Log in to the game first. The guide is displayed over the game window.", T.RED)
            return
        client.buffs.dungeon_guide.open(guide, self.cur)
        self.say(f"Showing the guide over {client.name} at this floor. Switch to the game to view it.", T.GREEN)

    def export(self):
        guide = self.built()
        if guide is None:
            self.say("Enter the name of the dungeon first.", T.RED)
            return
        path = filedialog.asksaveasfilename(parent=self.win, title="Save the guide as a file",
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

    def save(self):
        guide = self.built()
        if guide is None:
            self.say("Select or enter the dungeon name before saving the guide.", T.RED)
            return
        try:
            if self.old_dungeon and D.key(self.old_dungeon) != D.key(guide["dungeon"]):
                D.delete(self.old_dungeon)          # (renamed: the old one goes)
            D.save(guide)
        except (OSError, ValueError) as e:
            self.say(f"Could not save the guide: {e}", T.RED)
            return
        self.app.reload_guides()
        self.page.refresh()
        if self.page.tree.exists(D.key(guide["dungeon"])):
            self.page.tree.selection_set(D.key(guide["dungeon"]))
        self.page.say(f"Saved your guide for {guide['dungeon']}.", T.GREEN)
        self.close()

    def close(self):
        self.snip = None
        if self.page.maker is self:
            self.page.maker = None
        try:
            self.win.destroy()
        except tk.TclError:
            pass

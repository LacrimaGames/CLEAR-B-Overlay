"""Tools, Callouts: the casts and enemies that get a sound and a banner over the game
(callouts.py), for every character. A list of callouts, a form to change the one picked (or make
a new one), Test, and "Seen lately": the casts the enemies around you began, with their skill
numbers, to make a callout from."""
import logging
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import APP_NAME, callouts as CO, problems, theme as T, zones as ZN
from .buffs import sounds

log = logging.getLogger("callouts")
SEEN_EVERY_MS = 2000


class CalloutsPage:
    def __init__(self, app, parent):
        self.app = app
        self.picked = None                     # the index of the callout in the form (None: a new one)
        self.frame, inner = T.scrolled(parent)
        inner.columnconfigure(0, weight=1, uniform="c")
        inner.columnconfigure(1, weight=1, uniform="c")
        left, right = tk.Frame(inner, bg=T.BG), tk.Frame(inner, bg=T.BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        body = app._section(left, "Callouts",
                            "Plays an alert and displays a prominent in-game banner when an enemy starts a "
                            "dangerous cast, a tracked enemy appears, or you get too close to a threat. Similar "
                            "to Cactbot for FFXIV. CLEAR-B checks nearby enemies several times per second and "
                            "only reads game data. Applies to all characters. Unlock the overlays to move the "
                            "banner.")
        ticks = tk.Frame(body, bg=T.CARD)
        ticks.grid(row=2, column=0, sticky="w", pady=(2, 6))
        self.v_on = tk.BooleanVar(value=bool(app.settings.get("callouts_on", True)))
        ttk.Checkbutton(ticks, text="Enable callouts", style="Card.TCheckbutton", variable=self.v_on,
                        command=self._toggle).pack(side="left")
        self.v_sounds = tk.BooleanVar(value=bool(app.settings.get("callout_sounds", True)))
        ttk.Checkbutton(ticks, text="Play callout sounds even when the app is muted", style="Card.TCheckbutton",
                        variable=self.v_sounds, command=self._toggle).pack(side="left", padx=(16, 0))
        box = tk.Frame(body, bg=T.CARD)
        box.grid(row=3, column=0, sticky="ew")
        self.tree = ttk.Treeview(box, columns=("on", "when", "what", "sound", "color"), show="headings",
                                 height=12, selectmode="browse")
        for col, text, width, stretch in (("on", "On", 34, False), ("when", "When", 110, False),
                                          ("what", "What", 160, True), ("sound", "Sound", 80, False),
                                          ("color", "Banner", 60, False)):
            self.tree.heading(col, text=text, anchor="w")
            self.tree.column(col, width=width, stretch=stretch)
        self.tree.pack(fill="x")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._pick())
        buttons = tk.Frame(body, bg=T.CARD)
        buttons.grid(row=4, column=0, sticky="w", pady=(8, 0))
        for text, command, style in (("New Callout", self.new, "Accent.TButton"), ("Remove", self.remove,
                                                                                   "Small.TButton"),
                                     ("Test", self.test, "Small.TButton")):
            ttk.Button(buttons, text=text, style=style, command=command).pack(side="left", padx=(0, 6))
        body.columnconfigure(0, weight=1)

        body = app._section(left, "Selected callout",
                            "Cast: enter the skill ID (see Seen Lately) or the name shown on the cast bar. "
                            "Cast by: restrict the callout to a specific enemy, or leave blank for any enemy. "
                            "Range: the banner indicates whether you are within range. Enemy: enter the full "
                            "enemy name; matching uses whole words, so “Mot” will not match “Mothman.” Only "
                            "in: limit the callout to one dungeon or zone, or choose Anywhere. You’re close "
                            "to: trigger the callout when you enter the specified range of that enemy (using "
                            "game units; Sol Niger’s range is 120).")
        form = tk.Frame(body, bg=T.CARD)
        form.grid(row=2, column=0, sticky="ew")
        self.v = {k: tk.StringVar() for k in ("when", "what", "by", "where", "range", "label", "note", "sound", "file",
                                              "color")}
        self.v_rule_on = tk.BooleanVar(value=True)
        rows = (("When", ttk.Combobox(form, textvariable=self.v["when"], values=list(CO.WHEN.values()),
                                       state="readonly", width=22)),
                ("What", ttk.Entry(form, textvariable=self.v["what"], width=26)),
                ("Cast by", ttk.Entry(form, textvariable=self.v["by"], width=26)),
                ("Only in", self._place_row(form)),
                ("Range", ttk.Entry(form, textvariable=self.v["range"], width=8)),
                ("Banner text", ttk.Entry(form, textvariable=self.v["label"], width=26)),
                ("Second line", ttk.Entry(form, textvariable=self.v["note"], width=26)),
                ("Sound", ttk.Combobox(form, textvariable=self.v["sound"], values=list(CO.SOUNDS.values()),
                                       state="readonly", width=22)),
                ("Banner colour", ttk.Combobox(form, textvariable=self.v["color"],
                                               values=list(CO.COLOR_NAMES.values()), state="readonly", width=22)))
        for i, (text, widget) in enumerate(rows):
            T.label(form, text).grid(row=i, column=0, sticky="w", pady=2, padx=(0, 10))
            widget.grid(row=i, column=1, sticky="ew", pady=2)
        file_row = tk.Frame(form, bg=T.CARD)
        file_row.grid(row=len(rows), column=1, sticky="ew", pady=2)
        T.label(form, "Custom sound").grid(row=len(rows), column=0, sticky="w", pady=2, padx=(0, 10))
        field = ttk.Entry(file_row, textvariable=self.v["file"], width=18)
        ttk.Button(file_row, text="Browse…", style="Small.TButton", command=self._choose_file).pack(side="right",
                                                                                                padx=(6, 0))
        field.pack(side="left", fill="x", expand=True)
        form.columnconfigure(1, weight=1)
        ttk.Checkbutton(body, text="Enable this callout", style="Card.TCheckbutton", variable=self.v_rule_on).grid(
            row=3, column=0, sticky="w", pady=(6, 0))
        buttons = tk.Frame(body, bg=T.CARD)
        buttons.grid(row=4, column=0, sticky="w", pady=(8, 0))
        ttk.Button(buttons, text="Save", style="Accent.TButton", command=self.save).pack(side="left")
        self.status = T.paragraph(body, "", fg=T.MUTED)
        self.status.grid(row=5, column=0, sticky="ew", pady=(8, 0))
        body.columnconfigure(0, weight=1)

        from . import tool_previews as TP
        self.preview = TP.CalloutPreview(app, right)
        body = app._section(left, "Seen Lately",
                            "Shows casts started by nearby enemies while this page is open or a callout is active "
                            "in your location, with the most recent first (flying enemies are excluded). Select a "
                            "cast and choose Make a Callout.")
        box = tk.Frame(body, bg=T.CARD)
        box.grid(row=2, column=0, sticky="ew")
        self.seen = ttk.Treeview(box, columns=("caster", "skill", "number", "times"), show="headings", height=14,
                                 selectmode="browse")
        for col, text, width, stretch in (("caster", "Enemy", 120, False), ("skill", "Skill", 160, True),
                                          ("number", "No.", 60, False), ("times", "Times", 50, False)):
            self.seen.heading(col, text=text, anchor="w")
            self.seen.column(col, width=width, stretch=stretch)
        self.seen.pack(fill="x")
        ttk.Button(body, text="Make a Callout", style="Small.TButton", command=self.from_seen).grid(
            row=3, column=0, sticky="w", pady=(8, 0))
        body.columnconfigure(0, weight=1)
        self.show_rules()
        self.new()
        self.frame.after(SEEN_EVERY_MS, self._seen_tick)

    # ------------------------------------------------------------ the callout's place

    def _place_row(self, form):
        """Only in: Anywhere, a dungeon from the list, or a zone's name typed in; and the button that
        fills in where the character is now."""
        row = self.place_row = tk.Frame(form, bg=T.CARD)
        ttk.Button(row, text="Where I Am Now", style="Small.TButton", command=self.place_now).pack(side="right",
                                                                                                   padx=(6, 0))
        ttk.Combobox(row, textvariable=self.v["where"], values=[CO.ANYWHERE, *ZN.PICK], width=18).pack(
            side="left", fill="x", expand=True)
        return row

    def place_now(self):
        app = self.app
        client = app._client_of(app.current) if getattr(app, "current", None) else None
        client = client or next((c for c in app.clients.values() if c.name), None)
        if client is None:
            self.status.configure(text="Log in to the game first. Your location is detected from your character.")
            return
        try:
            zone = int(client.reads.zone())
        except Exception as e:                  # (a loading screen)
            log.debug("where I am now: %s", e)
            zone = None
        place = ZN.own_place(zone, ZN.room_name(app.zone_names, client.pid, zone)) if zone is not None else None
        if not place:
            self.status.configure(text="Your location’s name could not be determined yet. Try again in a few "
                                       "seconds, or type it in.")
            return
        self.v["where"].set(place)
        self.status.configure(text=f"{client.name} is in {place}. Select Save to keep it.")

    # ------------------------------------------------------------ the list

    def rules(self):
        return self.app.settings.setdefault("callouts", CO.default_rules())

    def show_rules(self, pick=None):
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(self.rules()):
            what = r["label"] or r["what"]
            if r["when"] == "cast" and r["what"].isdigit():
                what += f" ({r['what']})"
            if r.get("by"):
                what += f" by {r['by']}"
            if r["when"] == "near":
                what = f"{r['what']} within {r['range']}"
            sound = CO.SOUNDS.get(r["sound"], "") if not r["file"] else "own file"
            self.tree.insert("", "end", iid=str(i), values=("✓" if r["on"] else "", CO.WHEN[r["when"]], what, sound,
                                                            CO.COLOR_NAMES.get(r["color"], "")))
        if pick is not None and self.tree.exists(str(pick)):
            self.tree.selection_set(str(pick))

    def _toggle(self):
        self.app.settings["callouts_on"] = bool(self.v_on.get())
        self.app.settings["callout_sounds"] = bool(self.v_sounds.get())
        self.app.save_settings()

    def _pick(self):
        sel = self.tree.selection()
        if not sel:
            return
        self.picked = int(sel[0])
        self._fill(self.rules()[self.picked])

    def _fill(self, r):
        self.v["when"].set(CO.WHEN[r["when"]])
        for k in ("what", "label", "note", "file"):
            self.v[k].set(r[k])
        self.v["by"].set(r.get("by", ""))
        self.v["where"].set(r.get("where") or CO.ANYWHERE)
        self.v["range"].set(str(r.get("range") or ""))
        self.v["sound"].set(CO.SOUNDS.get(r["sound"], CO.SOUNDS["alarm"]))
        self.v["color"].set(CO.COLOR_NAMES.get(r["color"], "Red"))
        self.v_rule_on.set(r["on"])

    def new(self):
        self.picked = None
        self.tree.selection_remove(*self.tree.selection())
        self._fill({"on": True, "when": "cast", "what": "", "by": "", "range": 0, "label": "", "note": "",
                    "sound": "alarm", "file": "", "color": "red"})
        self.status.configure(text="Configure the new callout, then select Save.")

    def _form_rule(self):
        def key_of(table, shown, default):
            return next((k for k, v in table.items() if v == shown), default)
        where = self.v["where"].get().strip()
        where = "" if where.lower() == CO.ANYWHERE.lower() else next(
            (d for d in ZN.PICK if d.lower() == where.lower()), where)
        return CO.clean_rule({"on": self.v_rule_on.get(), "when": key_of(CO.WHEN, self.v["when"].get(), "cast"),
                              "what": self.v["what"].get(), "by": self.v["by"].get(), "where": where,
                              "range": self.v["range"].get().strip() or 0, "label": self.v["label"].get(),
                              "note": self.v["note"].get(), "sound": key_of(CO.SOUNDS, self.v["sound"].get(), "alarm"),
                              "file": self.v["file"].get().strip(),
                              "color": key_of(CO.COLOR_NAMES, self.v["color"].get(), "red")})

    def save(self):
        typed = self.v["range"].get().strip()
        if typed and not typed.isdigit():
            self.status.configure(text="Range must be a whole number of game units (empty or 0: any distance).")
            return
        rule = self._form_rule()
        if rule is None:
            self.status.configure(text=("Enter a skill ID or name, or an enemy name, to define the callout "
                                        "trigger."))
            return
        if rule["file"]:
            problem = sounds.check(rule["file"])
            if problem:
                self.status.configure(text=f"Could not use your custom sound: {problem}.")
                return
        rules = self.rules()
        if self.picked is None or self.picked >= len(rules):
            if len(rules) >= CO.MOST_RULES:
                self.status.configure(text=f"You can create up to {CO.MOST_RULES} callouts. Remove one first.")
                return
            rules.append(rule)
            self.picked = len(rules) - 1
        else:
            rules[self.picked] = rule
        self.app.save_settings()
        self.show_rules(self.picked)
        self.status.configure(text="Saved.")

    def remove(self):
        if self.picked is None:
            return
        rules = self.rules()
        r = rules[self.picked]
        if not messagebox.askyesno(APP_NAME, f"Remove the callout \"{CO.title_of(r)}\"?", parent=self.app.root):
            return
        del rules[self.picked]
        self.app.save_settings()
        self.show_rules()
        self.new()

    def _choose_file(self):
        path = filedialog.askopenfilename(parent=self.app.root, title="A sound for this callout",
                                          filetypes=[("WAV sound", "*.wav")])
        if not path:
            return
        problem = sounds.check(path)
        if problem:
            problems.bad_sound(self.app, problem)
            return
        self.v["file"].set(path)

    def test(self):
        """The callout in the form, as it would come: its sound, and its banner over the game."""
        rule = self._form_rule()
        if rule is None:
            self.status.configure(text="Fill in the What field first.")
            return
        now = time.monotonic()
        expected = CO.KNOWN_CAST.get(int(rule["what"])) if rule["what"].isdigit() else None
        if rule["when"] == "cast" and expected is None:
            expected = 4.0
        line = ("An enemy casts it" + (f"  ·  {rule['note']}" if rule["note"] else "")) if rule["when"] == "cast" \
            else (rule["note"] or f"{rule['what']} is here")
        if rule["when"] == "near":
            expected = None
        alert = CO.Alert(rule, CO.title_of(rule), line, now, expected,
                         now + (expected + CO.AFTER_LAND if expected else CO.SPAWN_SHOW), ("test", now))
        shown = self.app.fire_callout(alert)
        self.status.configure(text="Test alert played. The banner appears while the game is in the foreground." if shown else
                              "Test alert played. Log in and bring the game to the foreground to see the banner.")

    # ------------------------------------------------------------ seen lately

    def _seen_tick(self):
        try:
            if self.frame.winfo_ismapped():
                self.show_seen()
        except Exception as e:
            log.debug("seen lately: %s", e)
        self.frame.after(SEEN_EVERY_MS, self._seen_tick)

    def show_seen(self):
        callouts = getattr(self.app, "callouts", None)
        if callouts is None:
            return
        picked = self.seen.selection()
        self.seen.delete(*self.seen.get_children())
        for s in callouts.seen_lately():
            iid = f"{s.caster}|{s.number}"
            self.seen.insert("", "end", iid=iid, values=(s.caster, s.skill, s.number, s.count))
        if picked and self.seen.exists(picked[0]):
            self.seen.selection_set(picked[0])

    def from_seen(self):
        sel = self.seen.selection()
        if not sel:
            self.status.configure(text="Select a cast under Seen Lately first.")
            return
        caster, skill, number, _ = self.seen.item(sel[0], "values")
        self.new()
        self._fill({"on": True, "when": "cast", "what": str(number), "by": caster, "range": 0, "label": skill,
                    "note": "", "sound": "alarm", "file": "", "color": "red"})
        self.status.configure(text=f"{skill} cast by {caster}. Adjust the callout settings, then select Save.")

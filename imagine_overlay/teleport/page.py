"""The Teleport tab: the hotbar's places and how the destination list opens, per character; and
the warps themselves (go), one at a time, in the background.

A warp that can't happen (no Ariadne's Thread, an expired one, a place this character's list
doesn't have, Repair All or Auto mixing running) plays the "failed" sound and says why in the
hotbar's header and the tab.
"""
import logging
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk

from .. import ready as R
from .. import safety as S
from .. import theme as T
from ..buffs import sounds
from . import core
from . import groups as GR
from . import own_pictures as OWN
from . import places as P
from .hotbar import Pictures

log = logging.getLogger("teleport")

POLL_MS = 100
MOST_PLACES = 20
THUMB = 28                    # the pictures in the hotbar's list, in pixels


GROUP_ROW = "group:"            # a group's heading row in the list: "group:" + its id ("group:": no group)


class ChosenList(ttk.Treeview):
    """The places on the hotbar, each with its picture (a Treeview: a Listbox can't show
    pictures); with groups on, under their groups' headings. A place's row is its key."""

    def __init__(self, master, **kw):
        style = ttk.Style(master)
        style.configure("Places.Treeview", rowheight=THUMB + 6)
        super().__init__(master, show="tree", selectmode="browse", style="Places.Treeview", **kw)
        self.blank = tk.PhotoImage(master=master, width=THUMB, height=THUMB)
        self.images = []              # kept, or Tk drops them

    def fill(self, rows):
        """`rows`: [(row id, text, image or None, parent row id or "")]."""
        self.delete(*self.get_children())
        self.images = []
        for iid, text, image, parent in rows:
            self.images.append(image)
            self.insert(parent, "end", iid=iid, text="  " + text, image=image or ("" if parent == "" and
                        iid.startswith(GROUP_ROW) else self.blank), open=True)

    def picked(self):
        sel = self.selection()
        return sel[0] if sel else None

    def pick(self, iid):
        if iid and self.exists(iid):
            self.selection_set(iid)
            self.see(iid)
KEY_NAMES = {k: k.upper() for k in S.SKILL_KEYS}
NO_PAGE = "Don't switch"
PAGES = [NO_PAGE] + [str(n) for n in range(1, S.HOTBAR_PAGES + 1)]    # the hotbar page choices
MODIFIERS = {"Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Win_L", "Win_R", "Caps_Lock"}


SYMBOLS = {"equal": "=", "minus": "-", "plus": "+", "comma": ",", "period": ".", "slash": "/",
           "backslash": "\\", "semicolon": ";", "apostrophe": "'", "quoteright": "'", "grave": "`",
           "quoteleft": "`", "bracketleft": "[", "bracketright": "]", "space": "Space", "Prior": "Page Up",
           "Next": "Page Down", "Insert": "Insert", "Delete": "Delete", "Home": "Home", "End": "End"}


def key_of(keysym, keycode=None):
    """The name the app keeps for the key Tk calls `keysym` (Windows key code `keycode`): the
    bundle's ("4", "f2", "q") for a digit, a letter or F1-F12, else "vk:N"; None for a key the
    Ariadne skill may not sit on (safety.skill_key_ok: Enter, Escape, Tab, modifiers...)."""
    key = str(keysym).lower()
    if key in S.SKILL_KEYS:
        return key
    if keycode:
        key = f"vk:{int(keycode)}"
        return key if S.skill_key_ok(key) else None
    return None


def key_label(keysym):
    """How a key is shown: "=", "Num 1", "Page Up", "F13"."""
    if keysym.startswith("KP_"):
        rest = keysym[3:]
        return "Num " + {"Add": "+", "Subtract": "-", "Multiply": "*", "Divide": "/", "Decimal": "."}.get(rest, rest)
    return SYMBOLS.get(keysym, keysym if len(keysym) > 1 else keysym.upper())


def shown_key(s):
    """The key as the tab shows it."""
    key = s.get("teleport_key") or ""
    return s.get("teleport_key_name") or KEY_NAMES.get(key, "") if key.startswith("vk:") else KEY_NAMES.get(key, "")


def entries_of(settings):
    """The character's own destination list, as last seen in the game, or the whole known list."""
    saved = [(str(n), bool(h)) for n, h in settings.get("teleport_list") or ()]
    return saved or list(P.KNOWN)


class TeleportPage:
    def __init__(self, app, parent):
        self.app = app
        self.running = None              # (client, place) while a warp is under way
        self.games = {}                  # {pid: the client's TeleportGame}: kept between warps
        self.listening = None            # the binding while Set key waits for a key
        self.q = queue.Queue()
        self.pictures = Pictures(app.root)
        self.loading = False

        self.frame, content = T.scrolled(parent)
        body = app._section(content, "Teleport hotbar",
                            "Adds in-game buttons for your most-used destinations. Selecting a button opens the "
                            "Ariadne’s Thread destination list, chooses the location, and presses Warp. The "
                            "automation only clicks inside the Choose Destination window and, if configured, the "
                            "skill hotbar arrows (▲ ▼). It only uses an Ariadne’s Thread and only presses the "
                            "key you configure below. Keep your hands off the mouse while it runs.")
        self.v_enabled = tk.BooleanVar()
        ttk.Checkbutton(body, text="Enable teleport hotbar", style="Card.TCheckbutton", variable=self.v_enabled,
                        command=self.save).grid(row=2, column=0, columnspan=4, sticky="w", pady=3)
        top_body = body
        self.v_skill = tk.BooleanVar()
        ttk.Checkbutton(body, text="I have the Ariadne skill (from Diaspora)", style="Card.TCheckbutton",
                        variable=self.v_skill, command=self.save).grid(row=3, column=0, columnspan=2, sticky="w",
                                                                         pady=3)
        keys = tk.Frame(body, bg=T.CARD)
        keys.grid(row=3, column=2, columnspan=2, sticky="w", padx=(12, 0))
        T.label(keys, "Its key").pack(side="left")
        self.v_key = tk.StringVar()
        self.key_label = T.label(keys, "", font=T.FONT_BOLD, width=6)
        self.key_label.pack(side="left", padx=(6, 0))
        self.key_button = ttk.Button(keys, text="Set key", style="Small.TButton", command=self.listen)
        self.key_button.pack(side="left", padx=(6, 0))
        T.label(keys, "on hotbar page").pack(side="left", padx=(12, 0))
        self.v_page = tk.StringVar(value=NO_PAGE)
        self.page_box = ttk.Combobox(keys, textvariable=self.v_page, values=PAGES, state="readonly", width=11)
        self.page_box.pack(side="left", padx=(6, 0))
        self.page_box.bind("<<ComboboxSelected>>", lambda e: self.save())
        self.how = T.paragraph(body, "", fg=T.FAINT, font=T.FONT_SMALL)
        self.how.grid(row=4, column=0, columnspan=4, sticky="ew", pady=(4, 0))
        self.status = T.paragraph(body, "", fg=T.TEXT)
        self.status.grid(row=5, column=0, columnspan=4, sticky="ew", pady=(6, 0))
        body.columnconfigure(3, weight=1)

        groups_body = app._section(content, "Teleport groups",
                                   "Organize destinations into groups. Each group gets its own in-game bar, with "
                                   "a custom name and/or icon in the header instead of TELEPORT. Destination "
                                   "icons can be arranged in a row or column. Ungrouped destinations remain on "
                                   "the Teleport bar. Applies to this character.")
        self.v_grouped = tk.BooleanVar()
        ttk.Checkbutton(groups_body, text="Group my places", style="Card.TCheckbutton", variable=self.v_grouped,
                        command=self.toggle_groups).grid(row=2, column=0, sticky="w", pady=3)
        buttons = tk.Frame(groups_body, bg=T.CARD)
        buttons.grid(row=3, column=0, sticky="w", pady=(2, 0))
        self.group_buttons = []
        for text, command in (("New group", self.new_group), ("Edit group", self.edit_group),
                              ("Delete group", self.delete_group)):
            b = ttk.Button(buttons, text=text, style="Small.TButton", command=command)
            b.pack(side="left", padx=(0, 6))
            self.group_buttons.append(b)
        T.paragraph(groups_body, "Edit Group and Delete Group apply to the group selected in the list below, or "
                                 "to the group containing the selected destination. Drag a destination onto a "
                                 "group (or onto “Teleport (no group)”) to move it.", fg=T.FAINT,
                    font=T.FONT_SMALL).grid(row=4, column=0, sticky="ew", pady=(4, 0))
        groups_body.columnconfigure(0, weight=1)

        body = app._section(content, "Places on the hotbar",
                            "Select a destination on the left and choose Add, or double-click it. Destinations "
                            "appear on the hotbar in this order, using default icons for popular locations. Once "
                            "this character opens an Ariadne’s Thread with the app, the list is limited to "
                            "destinations unlocked by this character; until then, the full destination list is "
                            "shown.")
        left = tk.Frame(body, bg=T.CARD)
        left.grid(row=2, column=0, sticky="nsew")
        self.source = T.label(left, "", fg=T.MUTED, font=T.FONT_SMALL)
        self.source.pack(anchor="w")
        self.tree = ttk.Treeview(left, show="tree", height=16, selectmode="browse")
        self.tree.pack(side="left", fill="both", expand=True)
        bar = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        bar.pack(side="left", fill="y")
        self.tree.configure(yscrollcommand=bar.set)
        self.tree.bind("<Double-1>", lambda e: self.add())
        mid = tk.Frame(body, bg=T.CARD)
        mid.grid(row=2, column=1, sticky="n", padx=10, pady=(20, 0))
        for text, command in (("Add  ›", self.add), ("Remove", self.remove), ("Up", lambda: self.move(-1)),
                              ("Down", lambda: self.move(1))):
            ttk.Button(mid, text=text, style="Small.TButton", command=command, width=9).pack(pady=2)
        T.label(mid, "Picture", fg=T.MUTED, font=T.FONT_SMALL).pack(pady=(14, 2))
        for text, command in (("Add image", self.add_image), ("Screenshot", self.take_screenshot),
                              ("Default", self.default_picture)):
            ttk.Button(mid, text=text, style="Small.TButton", command=command, width=11).pack(pady=2)
        self.snip = None                 # (place, clipboard number, until) while a screenshot is awaited
        right = tk.Frame(body, bg=T.CARD)
        right.grid(row=2, column=2, columnspan=2, sticky="nsew")
        T.label(right, "On the hotbar", fg=T.MUTED, font=T.FONT_SMALL).pack(anchor="w")
        self.chosen = ChosenList(right, height=10)
        self.chosen.pack(fill="both", expand=True)
        self.chosen.bind("<Double-1>", lambda e: self.remove())
        self.chosen.bind("<<TreeviewSelect>>", lambda e: self.show_group_of_pick())
        self.chosen.bind("<ButtonPress-1>", self._drag_press, add="+")
        self.chosen.bind("<B1-Motion>", self._drag_motion, add="+")
        self.chosen.bind("<ButtonRelease-1>", self._drag_release, add="+")
        self.chosen.tag_configure("drop", background=T.ACCENT_SOFT)
        self.dragging = None             # (place key, press y, dragging yet) while a place is pressed
        grouping = tk.Frame(right, bg=T.CARD)
        grouping.pack(fill="x", pady=(6, 0))
        T.label(grouping, "Group", fg=T.MUTED, font=T.FONT_SMALL).grid(row=0, column=0, sticky="w")
        self.v_group = tk.StringVar()
        self.group_box = ttk.Combobox(grouping, textvariable=self.v_group, state="readonly", width=18)
        self.group_box.grid(row=0, column=1, sticky="ew", padx=(6, 0))
        self.group_box.bind("<<ComboboxSelected>>", lambda e: self.put_in_group())
        grouping.columnconfigure(1, weight=1)
        self.grouping = grouping
        self.editor = None               # the open Edit group window
        body.columnconfigure(0, weight=1, uniform="p")
        body.columnconfigure(2, weight=1, uniform="p")
        # what "Enable teleport hotbar" greys out while it is off
        self.depends = [w for w in top_body.grid_slaves() if int(w.grid_info()["row"]) > 2
                        and w is not self.status] + [groups_body, body]
        self.frame.after(POLL_MS, self.poll)

    # ---------------------------------------------------------------- the character's settings
    def settings(self):
        return self.app.char_settings(self.app.current) if self.app.current else None

    def load(self):
        """Show the picked character's settings."""
        s = self.settings()
        if s is None:
            return
        self.loading = True
        self.v_enabled.set(s["teleport_enabled"])
        self.v_skill.set(s["teleport_skill"])
        self.v_page.set(str(s["teleport_page"]) if s["teleport_page"] else NO_PAGE)
        self.stop_listening()
        self.v_key.set(shown_key(s))
        self.key_label.configure(text=self.v_key.get() or "none")
        self.v_grouped.set(bool(s.get("teleport_grouped")))
        self.loading = False
        self.fill_tree(s)
        self.fill_chosen(s)
        self.show_how(s)

    def save(self):
        s = self.settings()
        if s is None or self.loading:
            return
        s["teleport_enabled"] = bool(self.v_enabled.get())
        s["teleport_skill"] = bool(self.v_skill.get())
        page = self.v_page.get()
        s["teleport_page"] = int(page) if page.isdigit() else 0
        self.app.save_settings()
        self.show_how(s)

    # ---------------------------------------------------------------- Set key: press it
    def listen(self):
        """Wait for the next key pressed in the app: that is the Ariadne skill's key."""
        if self.listening is not None:
            return self.stop_listening()
        self.key_button.configure(text="Cancel")
        self.key_label.configure(text="press it…")
        self.status.configure(text="Press the key assigned to your Ariadne skill (Esc to cancel).", fg=T.TEXT)
        stop_other = getattr(self.app, "_stop_hotkey_listening", None)
        if stop_other is not None:
            stop_other()                          # (the Hotkeys tab's Set: the same binding, one at a time)
        self.listening = self.app.root.bind_all("<KeyPress>", self._pressed, add="+")
        # Tk has its own F10 binding (Windows' menu key), which would win over <KeyPress>: F10
        # comes here too while listening, and gets Tk's back afterwards
        self.old_f10 = self.app.root.bind_all("<Key-F10>")
        self.app.root.bind_all("<Key-F10>", self._pressed)

    def stop_listening(self):
        if self.listening is not None:
            self.app.root.unbind_all("<KeyPress>")
            self.app.root.unbind_all("<Key-F10>")
            if getattr(self, "old_f10", None):
                self.app.root.tk.call("bind", "all", "<Key-F10>", self.old_f10)
            self.listening = None
        self.key_button.configure(text="Set key")
        self.key_label.configure(text=self.v_key.get() or "none")

    def _pressed(self, e):
        if e.keysym in MODIFIERS:
            return "break"                        # wait for the key itself
        if e.keysym == "Escape":
            self.stop_listening()
            self.status.configure(text="")
            return "break"
        system_key = e.keysym == "F10"      # (Windows reports F10 as a system key, like Alt+something)
        if not system_key and (e.state & 0x0001 and not e.keysym.isalpha() or e.state & 0x0004
                               or e.state & 0x20000):
            self.status.configure(text="The app can only send single key presses, not Shift, Ctrl, or Alt "
                                       "combinations. Assign the skill to a key by itself.", fg=T.RED)
            return "break"
        key = key_of(e.keysym, getattr(e, "keycode", None))
        if key is None:
            self.status.configure(text=f"{key_label(e.keysym)} can't be used (Enter, Escape, Tab and Shift, Ctrl "
                                       "or Alt alone can't): put the skill on another key.", fg=T.RED)
            return "break"
        name = KEY_NAMES.get(key) or key_label(e.keysym)
        s = self.settings()
        if s is not None:
            s["teleport_key"], s["teleport_key_name"] = key, name
        self.v_key.set(name)
        self.stop_listening()
        self.status.configure(text=f"The Ariadne skill's key: {name}", fg=T.TEXT)
        self.save()
        return "break"

    def show_how(self, s):
        T.set_enabled(self.depends, s["teleport_enabled"])
        self.show_groups(s)                # (the group buttons stay off while groups are off)
        self.key_button.configure(state="normal" if s["teleport_skill"] and s["teleport_enabled"] else "disabled")
        self.page_box.configure(state="readonly" if s["teleport_skill"] and s["teleport_enabled"] else "disabled")
        if s["teleport_skill"] and not s["teleport_key"]:
            text = "Select Set Key, then press the key assigned to your Ariadne skill."
        elif s["teleport_skill"]:
            text = (f"The app presses {shown_key(s)} to open the destination list. Keep the Ariadne skill "
                    "assigned to this key.")
            if s["teleport_page"]:
                text += (f" First, it switches the skill hotbar to page {s['teleport_page']} using ▲ ▼ if needed, "
                         "then switches back after the warp.")
            else:
                text += (" The skill hotbar page will not be switched automatically. The Ariadne skill must be on "
                         "the currently visible page.")
        else:
            text = ("Uses an Ariadne’s Thread from your inventory. If you do not have one, or it has expired, "
                    "the app plays an error sound and displays a warning.")
        self.how.configure(text=text)

    def fill_tree(self, s):
        self.tree.delete(*self.tree.get_children())
        group_id = ""
        for name, heading in entries_of(s):
            if heading:
                group_id = self.tree.insert("", "end", text=name, open=False)
                group = name
            elif group_id:
                self.tree.insert(group_id, "end", text=name.replace("　", " "),
                                 values=(P.key((group, name)),))
        own = bool(s.get("teleport_list"))
        self.source.configure(text=f"{self.app.current}'s destinations" if own else
                              "All destinations (until this character opens an Ariadne’s Thread using the app)")

    def chosen_rows(self, s):
        """The chosen list's rows: the places, or with groups on, each group's under its heading
        and the ones in no group last."""
        def row(k, parent):
            place = P.from_key(k)
            return (k, P.label(place), self.pictures.get(place, THUMB), parent) if place else None
        if not s.get("teleport_grouped"):
            rows = [row(k, "") for k in s["teleport_places"]]
        else:
            rows = []
            for g in GR.groups(s):
                head = GROUP_ROW + g["id"]
                rows.append((head, f"{GR.label(g)}  ({'vertical' if g['layout'] == 'vertical' else 'horizontal'})",
                             None, ""))
                rows += [row(k, head) for k in GR.places_in(s, g["id"])]
            rows.append((GROUP_ROW, "Teleport (no group)", None, ""))
            rows += [row(k, GROUP_ROW) for k in GR.places_in(s, None)]
        return [r for r in rows if r]

    def fill_chosen(self, s, pick=None):
        picked = pick if pick is not None else self.chosen.picked()
        self.chosen.fill(self.chosen_rows(s))
        self.chosen.pick(picked)
        self.show_groups(s)

    def picked_key(self):
        """The place picked in the chosen list (its key), or None (nothing, or a group's heading)."""
        s, iid = self.settings(), self.chosen.picked()
        return iid if s is not None and iid in s["teleport_places"] else None

    def add(self):
        s = self.settings()
        item = self.tree.focus()
        values = self.tree.item(item, "values") if item else ()
        if s is None or not values:
            return
        k = values[0]
        if k not in s["teleport_places"] and len(s["teleport_places"]) < MOST_PLACES:
            s["teleport_places"].append(k)
            gid = self.picked_group()                 # (with groups on: into the group picked)
            if s.get("teleport_grouped") and gid:
                GR.put(s, k, gid)
            self.app.save_settings()
            self.fill_chosen(s, pick=k)

    def remove(self):
        s, k = self.settings(), self.picked_key()
        if s is None or k is None:
            return
        same = GR.places_in(s, GR.group_of(s, k)) if s.get("teleport_grouped") else list(s["teleport_places"])
        i = same.index(k)
        s["teleport_places"].remove(k)
        GR.forget_place(s, k)
        self.app.save_settings()
        rest = [x for x in same if x != k]
        self.fill_chosen(s, pick=rest[min(i, len(rest) - 1)] if rest else "")

    def move(self, step):
        """The picked place one up or down: within its group, with groups on."""
        s, k = self.settings(), self.picked_key()
        if s is None or k is None:
            return
        places = s["teleport_places"]
        if s.get("teleport_grouped"):
            other = GR.neighbour(s, k, step)
        else:
            j = places.index(k) + step
            other = places[j] if 0 <= j < len(places) else None
        if other is None:
            return
        i, j = places.index(k), places.index(other)
        places[i], places[j] = places[j], places[i]
        self.app.save_settings()
        self.fill_chosen(s, pick=k)

    # ---------------------------------------------------------------- groups
    def picked_group(self):
        """The group the picked row is in (or is the heading of), or None."""
        s, iid = self.settings(), self.chosen.picked()
        if s is None or not iid:
            return None
        if iid.startswith(GROUP_ROW):
            gid = iid[len(GROUP_ROW):]
            return gid if GR.find(s, gid) else None
        return GR.group_of(s, iid)

    def show_groups(self, s):
        """The group controls: shown working only with groups on (and the hotbar on)."""
        if not hasattr(self, "grouping"):
            return
        on = bool(s.get("teleport_grouped")) and bool(s.get("teleport_enabled", True))
        names = ["No group"] + [GR.label(g) for g in GR.groups(s)]
        self.group_box.configure(values=names, state="readonly" if on else "disabled")
        for b in self.group_buttons:
            b.configure(state="normal" if on else "disabled")
        self.show_group_of_pick()

    # ---------------------------------------------------------------- dragging a place
    def drop_target(self, s, row):
        """(group id or None, place key to go before or None) for a place let go on list row
        `row` ("": below the last row), or None where nothing would change."""
        if not s.get("teleport_grouped"):
            if row in s["teleport_places"]:
                return None, row                      # (groups off: just the order)
            return (None, None) if row == "" else None
        if row.startswith(GROUP_ROW):
            gid = row[len(GROUP_ROW):]
            return (gid if GR.find(s, gid) else None), None
        if row in s["teleport_places"]:
            return GR.group_of(s, row), row
        return (None, None) if row == "" else None

    def drop_place(self, key, row):
        """Place `key` let go on row `row`: into that group (before that place), and kept."""
        s = self.settings()
        if s is None or key not in s["teleport_places"]:
            return False
        target = self.drop_target(s, row)
        if target is None or target[1] == key:
            return False
        gid, before = target
        if not s.get("teleport_grouped"):
            places = s["teleport_places"]
            places.remove(key)
            places.insert(places.index(before) if before in places else len(places), key)
        else:
            GR.move_to(s, key, gid, before)
        self.app.save_settings()
        self.fill_chosen(s, pick=key)
        g = GR.find(s, gid) if gid else None
        if s.get("teleport_grouped"):
            self.status.configure(text=f"{P.label(P.from_key(key))} is in {GR.label(g)} now." if g else
                                  f"{P.label(P.from_key(key))} is on the Teleport bar now.", fg=T.TEXT)
        return True

    def _drag_press(self, e):
        s = self.settings()
        row = self.chosen.identify_row(e.y)
        self.dragging = (row, e.y, False) if s is not None and row in s["teleport_places"] else None

    def _drag_motion(self, e):
        if self.dragging is None:
            return
        key, y0, moving = self.dragging
        if not moving and abs(e.y - y0) < 6:
            return
        self.dragging = (key, y0, True)
        self.chosen.configure(cursor="fleur")
        row = self.chosen.identify_row(e.y)
        for iid in self.chosen.tag_has("drop"):
            self.chosen.item(iid, tags=())
        if row and row != key:
            self.chosen.item(row, tags=("drop",))
        return "break"

    def _drag_release(self, e):
        dragged, self.dragging = self.dragging, None
        self.chosen.configure(cursor="")
        for iid in self.chosen.tag_has("drop"):
            self.chosen.item(iid, tags=())
        if dragged is None or not dragged[2]:
            return
        self.drop_place(dragged[0], self.chosen.identify_row(e.y))
        return "break"

    def show_group_of_pick(self):
        s = self.settings()
        if s is None or not hasattr(self, "v_group"):
            return
        k = self.picked_key()
        g = GR.find(s, GR.group_of(s, k)) if k else GR.find(s, self.picked_group() or "")
        self.v_group.set(GR.label(g) if g else ("No group" if k else ""))

    def toggle_groups(self):
        s = self.settings()
        if s is None or self.loading:
            return
        s["teleport_grouped"] = bool(self.v_grouped.get())
        if s["teleport_grouped"] and not GR.groups(s):
            GR.new_group(s, "Group 1")                 # (one to start with)
        self.app.save_settings()
        self.fill_chosen(s)
        self.status.configure(text="Each group appears as a separate in-game bar. Unlock the overlays to "
                                   "reposition the bars. Destinations without a group remain on the Teleport bar." if s["teleport_grouped"]
                              else "All destinations have been moved back to the Teleport bar.", fg=T.TEXT)

    def put_in_group(self):
        s, k = self.settings(), self.picked_key()
        if s is None:
            return
        if k is None:
            self.status.configure(text="Select a destination on the right to assign it to a group.", fg=T.RED)
            self.show_group_of_pick()
            return
        i = self.group_box.current()
        groups = GR.groups(s)
        GR.put(s, k, groups[i - 1]["id"] if 0 < i <= len(groups) else None)
        self.app.save_settings()
        self.fill_chosen(s, pick=k)

    def new_group(self):
        s = self.settings()
        if s is None:
            return
        gid = GR.new_group(s, f"Group {len(GR.groups(s)) + 1}")
        if gid is None:
            self.status.configure(text=f"{GR.MOST_GROUPS} groups at most.", fg=T.RED)
            return
        k = self.picked_key()
        if k is not None and GR.group_of(s, k) is None:      # (the place picked goes in at once)
            GR.put(s, k, gid)
        self.app.save_settings()
        self.fill_chosen(s, pick=GROUP_ROW + gid)
        self.edit_group(gid)

    def edit_group(self, gid=None):
        s = self.settings()
        gid = gid or self.picked_group()
        if s is None or not gid or not GR.find(s, gid):
            self.status.configure(text="Select a group, or a destination within it, on the right first.", fg=T.RED)
            return
        if self.editor is not None:
            self.editor.close()
        from .group_editor import GroupEditor
        self.editor = GroupEditor(self, s, gid)

    def delete_group(self):
        s, gid = self.settings(), self.picked_group()
        if s is None or not gid:
            self.status.configure(text="Select a group, or a destination within it, on the right first.", fg=T.RED)
            return
        g = GR.find(s, gid)
        GR.delete(s, gid)
        OWN.forget(GR.picture_place(gid))
        self.app.save_settings()
        self.fill_chosen(s, pick=GROUP_ROW)
        self.status.configure(text=f"{GR.label(g)} deleted: its places are on the Teleport bar again.", fg=T.TEXT)

    # ---------------------------------------------------------------- own pictures
    def picked_place(self):
        k = self.picked_key()
        if k is None:
            self.status.configure(text="Select a destination on the hotbar (right) first.", fg=T.RED)
            return None
        return P.from_key(k)

    def _picture_done(self, place, text):
        s = self.settings()
        if tuple(place)[0] == GR.picture_place("")[0]:          # a group's picture (Edit group)
            if self.editor is not None:
                self.editor.picture_came()
        else:
            self.fill_chosen(s, pick=P.key(place))
        self.status.configure(text=text, fg=T.TEXT)       # (the hotbars show it at their next draw)

    def add_image(self, place=None, name=None):
        """A picture file for the picked place (or `place`: a group's), PNG or GIF: its middle
        square, made 96 pixels."""
        from tkinter import filedialog
        place = place or self.picked_place()
        if place is None:
            return
        name = name or P.label(place)
        path = filedialog.askopenfilename(parent=self.frame, title=f"A picture for {name}",
                                          filetypes=[("Pictures (PNG, GIF)", "*.png *.gif")])
        if not path:
            return
        try:
            OWN.save(self.frame, place, OWN.from_file(self.frame, path))
        except (tk.TclError, OSError, ValueError) as e:
            log.warning("can't use that picture: %s", e)
            self.status.configure(text="Can't read that picture: use a PNG or GIF (or Screenshot).", fg=T.RED)
            return
        self._picture_done(place, f"New picture for {name}.")

    def take_screenshot(self, place=None, name=None):
        """Windows' screen snip for the picked place (or `place`: a group's): draw a box, and the
        snip is its picture."""
        place = place or self.picked_place()
        if place is None:
            return
        self.snip_name = name or P.label(place)
        try:
            OWN.start_snip()
        except OSError as e:
            log.warning("can't open the screen snip: %s", e)
            self.status.configure(text="Windows Snipping Tool did not open. You can also press Windows + Shift + "
                                       "S, then return here.", fg=T.RED)
        self.snip = (place, OWN.clipboard_number(), time.monotonic() + OWN.WAIT_FOR_SNIP)
        self.status.configure(text=f"Draw a box around the picture for {self.snip_name}...", fg=T.TEXT)

    def _watch_snip(self):
        """While a screenshot is awaited: a new picture on the clipboard is it."""
        place, number, until = self.snip
        if time.monotonic() > until:
            self.snip = None
            self.status.configure(text="No screenshot was captured. Select Screenshot to try again.", fg=T.MUTED)
            return
        if OWN.clipboard_number() == number:
            return
        self.snip = None
        try:
            image = OWN.clipboard_picture(self.frame)
            if image is None:
                self.status.configure(text=("The clipboard content is not an image. Select Screenshot to try "
                                            "again."),
                                      fg=T.RED)
                return
            OWN.save(self.frame, place, image)
        except (tk.TclError, OSError, ValueError) as e:
            log.warning("can't use the screenshot: %s", e)
            self.status.configure(text="Can't use that screenshot: try again.", fg=T.RED)
            return
        self._picture_done(place, f"Updated the image for {getattr(self, 'snip_name', None) or P.label(place)} "
                                  "using your screenshot.")

    def default_picture(self):
        place = self.picked_place()
        if place is None:
            return
        if OWN.forget(place):
            self._picture_done(place, f"{P.label(place)} has the app's picture again" +
                               ("." if P.icon_path(place) else " (none)."))
        else:
            self.status.configure(text=f"{P.label(place)} has no picture of yours.", fg=T.MUTED)

    # ---------------------------------------------------------------- warping
    def busy(self):
        return self.running is not None

    def going(self, client):
        """The place `client` is warping to now, or None."""
        return self.running[1] if self.running and self.running[0] is client else None

    def fail(self, client, why):
        log.info("%s: teleport refused: %s", client.label(), why)
        sounds.play("failed")
        self.tell(client, f"Failed: {why}", True)
        self._problem(client, why)

    def _problem(self, client, why):
        """What went wrong and how to fix it, in a popup over the game."""
        problems = getattr(self.app, "problems", None)
        if problems is not None:
            problems.show("teleport", client, [why])

    def tell(self, client, text, failed=False):
        if client.name == self.app.current:
            self.status.configure(text=text, fg=T.RED if failed else T.TEXT)
        try:
            client.buffs.hotbar.say(text, failed)
        except Exception:
            pass

    def game(self, client):
        """The client's TeleportGame, attached the first time and kept (attaching takes a while)."""
        for pid in [p for p in self.games if p not in getattr(self.app, "clients", {})]:
            self.drop(pid)                       # clients that closed
        g = self.games.get(client.pid)
        if g is None:
            g = self.games[client.pid] = core.attach(client.pid)
        return g

    def drop(self, pid):
        g = self.games.pop(pid, None)
        if g is not None:
            try:
                g.__exit__(None, None, None)
            except Exception:
                pass

    def why_not(self, client):
        """Why `client` can't warp now (the hotbar greyed out), or None."""
        why = R.logged_in(client)
        if why:
            return why
        if self.busy():
            return "Wait for the warp under way to finish"
        why = R.busy(self.app, "teleport")
        if why:
            return why
        s = self.app.char_settings(client.name)
        if s["teleport_skill"] and not s["teleport_key"]:
            return "Set the key your Ariadne skill is on: Tools, Teleporter"
        return None

    def go(self, client, place):
        """Warp `client`'s character to `place`, in the background."""
        why = self.why_not(client)
        if why:
            return self.fail(client, why[0].lower() + why[1:])
        s = self.app.char_settings(client.name)
        key = s["teleport_key"] if s["teleport_skill"] else ""
        page = s["teleport_page"] if key else 0
        self.running = (client, place)
        log.info("%s: warping to %s", client.label(), P.label(place))
        q, pid = self.q, client.pid

        def work():
            try:
                result = core.run(self.game(client), place, key, pid=pid,
                                  double=self.app.settings.get("teleport_double_click", True),
                                  page=page)
            except Exception as e:
                log.exception("teleport crashed")
                result = (False, f"{type(e).__name__}: {e}")
            if not result[0]:
                self.drop(pid)                   # attach afresh next time
            q.put(("done", client, place, result))

        threading.Thread(target=work, name="teleport", daemon=True).start()

    def done(self, client, place, result):
        self.running = None
        ok, data = result
        if not ok and data == core.NO_DOUBLE_CLICK:       # this PC: one click and Warp from now on
            self.app.settings["teleport_double_click"] = False
            self.app.save_settings()
            data = ("Windows did not register the double-click on this PC. The hotbar will select the "
                    "destination and press Warp instead. Select the destination again.")
        if ok:
            s = self.app.char_settings(client.name)
            seen = [[n, h] for n, h in data]
            if s.get("teleport_list") != seen:          # this character's own list, for the tab
                s["teleport_list"] = seen
                self.app.save_settings()
                if client.name == self.app.current:
                    self.fill_tree(s)
            self.tell(client, f"Warped to {P.label(place)}")
        else:
            sounds.play("failed")
            self.tell(client, f"Failed: {data}", True)
            self._problem(client, data)

    def poll(self):
        try:
            while True:
                kind, *data = self.q.get_nowait()
                if kind == "done":
                    self.done(*data)
        except queue.Empty:
            pass
        except Exception:
            log.exception("teleport page update failed")
        if self.snip is not None:
            try:
                self._watch_snip()
            except Exception:
                self.snip = None
                log.exception("watching for the screenshot failed")
        self.frame.after(POLL_MS, self.poll)

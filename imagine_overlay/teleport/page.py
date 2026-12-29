"""The Teleporter tab: the teleport window's look, the Ariadne skill's key and the favourites, per
character; and the warps themselves (go), one at a time, in the background.

A warp that can't happen (no Ariadne's Thread, an expired one, a place this character's list
doesn't have, Repair All or Auto mixing running) plays the "failed" sound and says why in a
popup over the game, the teleport window (while it is open) and the tab.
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
from . import own_pictures as OWN
from . import places as P
from . import window as W
from .pictures import Pictures

log = logging.getLogger("teleport")

POLL_MS = 100
THUMB = 28                    # the pictures in the favourites' list, in pixels


TAKEN = "{key} is used by another program"      # a favourite's hotkey that Windows refused


class ChosenList(ttk.Treeview):
    """The favourites, each with its picture (a Treeview: a Listbox can't show pictures) and its
    hotkey under its name. A place's row is its key."""

    def __init__(self, master, **kw):
        style = ttk.Style(master)
        style.configure("Places.Treeview", rowheight=max(THUMB, 2 * T.Font(font=T.FONT).metrics("linespace")) + 6)
        super().__init__(master, show="tree", selectmode="browse", style="Places.Treeview", **kw)
        self.blank = tk.PhotoImage(master=master, width=THUMB, height=THUMB)
        self.images = []              # kept, or Tk drops them
        self.tag_configure("taken", foreground=T.ORANGE)

    def fill(self, rows):
        """`rows`: [(row id, text, image or None, its hotkey (App.favourite_hotkey) or None)]."""
        self.delete(*self.get_children())
        self.images = []
        for iid, text, image, hotkey in rows:
            self.images.append(image)
            line = "" if not hotkey else "\n  " + (TAKEN.format(key=hotkey[0]) if hotkey[1] else hotkey[0])
            self.insert("", "end", iid=iid, text="  " + text + line, image=image or self.blank,
                        tags=("taken",) if hotkey and hotkey[1] else ())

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
        self._build_window_card(app, content)

        body = app._section(content, "Ariadne skill and hotkeys",
                            "When you select a destination in the teleport window, the app uses the "
                            "destination list you already have open. The hotkeys for your favourites (Ctrl+F1 "
                            "to Ctrl+F12) open the list for you with your Ariadne’s Thread or the key you set "
                            "here. The app only clicks inside the Choose Destination window and, if needed, "
                            "the skill hotbar arrows (▲ ▼). Do not move the mouse while it runs.")
        self.v_skill = tk.BooleanVar()
        ttk.Checkbutton(body, text="I have the Ariadne skill (from Diaspora)", style="Card.TCheckbutton",
                        variable=self.v_skill, command=self.save).grid(row=3, column=0, columnspan=2, sticky="w",
                                                                         pady=3)
        keys = tk.Frame(body, bg=T.CARD)
        keys.grid(row=3, column=2, columnspan=2, sticky="w", padx=(12, 0))
        T.label(keys, "Key").pack(side="left")
        self.v_key = tk.StringVar()
        self.key_label = T.label(keys, "", font=T.FONT_BOLD, width=6)
        self.key_label.pack(side="left", padx=(6, 0))
        self.key_button = ttk.Button(keys, text="Set Key", style="Small.TButton", command=self.listen)
        self.key_button.pack(side="left", padx=(6, 0))
        T.label(keys, "Hotbar page").pack(side="left", padx=(12, 0))
        self.v_page = tk.StringVar(value=NO_PAGE)
        self.page_box = ttk.Combobox(keys, textvariable=self.v_page, values=PAGES, state="readonly", width=11)
        self.page_box.pack(side="left", padx=(6, 0))
        self.page_box.bind("<<ComboboxSelected>>", lambda e: self.save())
        self.how = T.paragraph(body, "", fg=T.FAINT, font=T.FONT_SMALL)
        self.how.grid(row=4, column=0, columnspan=4, sticky="ew", pady=(4, 0))
        self.status = T.paragraph(body, "", fg=T.TEXT)
        self.status.grid(row=5, column=0, columnspan=4, sticky="ew", pady=(6, 0))
        body.columnconfigure(3, weight=1)

        body = app._section(content, "Favourites",
                            "Select a destination on the left, then select Add, or double-click it. You can "
                            "also select ★ on a destination in the teleport window. Ctrl+F1 to Ctrl+F12 warp "
                            "to your first 12 favourites, in this order. All destinations are listed until "
                            "this character opens an Ariadne’s Thread while the app is running. After that, "
                            "only unlocked destinations are listed.")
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
        for text, command in (("Add Image", self.add_image), ("Screenshot", self.take_screenshot),
                              ("Default", self.default_picture)):
            ttk.Button(mid, text=text, style="Small.TButton", command=command, width=11).pack(pady=2)
        self.snip = None                 # (place, clipboard number, until) while a screenshot is awaited
        right = tk.Frame(body, bg=T.CARD)
        right.grid(row=2, column=2, columnspan=2, sticky="nsew")
        T.label(right, "Your favourites", fg=T.MUTED, font=T.FONT_SMALL).pack(anchor="w")
        self.chosen = ChosenList(right, height=10)
        self.chosen.pack(fill="both", expand=True)
        self.chosen.bind("<Double-1>", lambda e: self.remove())
        self.chosen.bind("<ButtonPress-1>", self._drag_press, add="+")
        self.chosen.bind("<B1-Motion>", self._drag_motion, add="+")
        self.chosen.bind("<ButtonRelease-1>", self._drag_release, add="+")
        self.chosen.tag_configure("drop", background=T.ACCENT_SOFT)
        self.dragging = None             # (place key, press y, dragging yet) while a place is pressed
        body.columnconfigure(0, weight=1, uniform="p")
        body.columnconfigure(2, weight=1, uniform="p")
        self.frame.after(POLL_MS, self.poll)

    # ---------------------------------------------------------------- the teleport window (window.py)
    def _build_window_card(self, app, content):
        """The window: on or off, its look and size, and a preview of it."""
        from ..app import CHOICES
        body = app._section(content, "Teleport Window",
                            "Shows every destination in one large window. It opens together with the game’s "
                            "destination list when you use your Ariadne’s Thread or Ariadne skill. Select a "
                            "destination to warp there, or select ★ to add it to your favourites. Applies to "
                            "this character.")
        self.window_card = body.master
        self.v_enabled = tk.BooleanVar()
        ttk.Checkbutton(body, text="Enable the teleport window", style="Card.TCheckbutton", variable=self.v_enabled,
                        command=self.save).grid(row=2, column=0, sticky="w", pady=3)
        self.v_style = tk.StringVar(value=W.STYLES[0])
        line = tk.Frame(body, bg=T.CARD)
        line.grid(row=3, column=0, sticky="w", pady=3)
        T.label(line, "Window style", width=13, anchor="w").pack(side="left")
        for value, text in CHOICES["teleport_style"].items():
            ttk.Radiobutton(line, text=text, value=value, variable=self.v_style, style="Card.TRadiobutton",
                            command=self.save).pack(side="left", padx=(0, 14))
        line = tk.Frame(body, bg=T.CARD)
        line.grid(row=4, column=0, sticky="w", pady=3)
        T.label(line, "Window size", width=13, anchor="w").pack(side="left")
        self.v_size = tk.StringVar(value="100")
        self.size_box = ttk.Spinbox(line, from_=60, to=150, increment=5, width=5, textvariable=self.v_size,
                                    state="readonly", command=self.save)
        self.size_box.pack(side="left")
        T.label(line, "% (never larger than the game window)", fg=T.MUTED).pack(side="left", padx=(6, 0))
        T.label(body, "Preview (your destinations)", fg=T.MUTED, font=T.FONT_SMALL).grid(
            row=5, column=0, sticky="w", pady=(8, 2))
        self.preview = T.ReusingCanvas(body, bd=0, highlightthickness=0, bg=T.CARD, width=10, height=10)
        self.preview.grid(row=6, column=0, sticky="ew")
        self.preview_width, self.preview_job, self.preview_fonts = 0, None, {}
        self.preview_due = False         # (asked for while the page was hidden: poll() draws it once it shows)
        self.preview.bind("<Configure>", self._preview_resized)
        self.preview.bind("<Map>", lambda e: self.preview_soon())
        body.columnconfigure(0, weight=1)
        # what "Enable the teleport window" greys out while it is off
        self.depends = [w for w in body.grid_slaves() if int(w.grid_info()["row"]) in (3, 4)]

    def _preview_resized(self, e):
        if e.width != self.preview_width:
            self.preview_width = e.width
            self.preview_soon()

    def preview_soon(self, ms=60):
        if self.preview_job is None:
            self.preview_job = self.preview.after(ms, self.draw_preview)

    def preview_font(self, px, bold=False, family="Segoe UI"):
        key = (px, bold, family)
        if key not in self.preview_fonts:
            self.preview_fonts[key] = T.Font(family=family, size=px, weight="bold" if bold else "normal")
        return self.preview_fonts[key]

    def draw_preview(self):
        """The window as it will look, as large as the card has room for (at most its real size)."""
        self.preview_job = None
        s = self.settings()
        self.preview_due = self.preview_width < 100 or not self.preview.winfo_viewable()
        if s is None or self.preview_due:
            return
        groups = W.grouped(entries_of(s))
        kept = [p for p in (P.from_key(k) for k in s["teleport_places"]) if p]
        if not kept:                               # (none yet: an example of each group's first)
            kept = [places[0] for _, places in groups[:6]]
        style = s["teleport_style"]
        most = max(groups, key=lambda g: sum(P.icon_path(p) is not None for p in g[1]))[0] if groups else None
        look = W.Shown(groups, kept, most if style == "groups" else None)
        k = min(1.0, self.preview_width / W.size_of(style, groups)[0])
        images, c = W.images_of(self, self.app.root), self.preview
        images.begin()
        c.delete("all")
        _, h = W.Drawing(c, k, images.get, self.preview_font).draw(style, look)
        c.finish()
        if h != self.__dict__.get("preview_height"):
            self.preview_height = h
            c.configure(height=h)
        if images.waiting:                         # (more of its pictures, a few at a time)
            self.preview_soon(20)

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
        self.v_style.set(s["teleport_style"])
        self.v_size.set(str(s["teleport_window_size"]))
        self.v_skill.set(s["teleport_skill"])
        self.v_page.set(str(s["teleport_page"]) if s["teleport_page"] else NO_PAGE)
        self.stop_listening()
        self.v_key.set(shown_key(s))
        self.key_label.configure(text=self.v_key.get() or "Not set")
        self.loading = False
        self.fill_tree(s)
        self.fill_chosen(s)
        self.show_how(s)

    def save(self):
        s = self.settings()
        if s is None or self.loading:
            return
        s["teleport_enabled"] = bool(self.v_enabled.get())
        s["teleport_style"] = self.v_style.get()
        s["teleport_window_size"] = int(self.v_size.get())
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
        self.key_label.configure(text="Press a key…")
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
        self.key_button.configure(text="Set Key")
        self.key_label.configure(text=self.v_key.get() or "Not set")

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
            self.status.configure(text=f"{key_label(e.keysym)} cannot be used. Enter, Escape, Tab, and Shift, "
                                       "Ctrl, or Alt on their own are not allowed. Put the skill on a "
                                       "different key.", fg=T.RED)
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
        self.preview_soon()
        self.key_button.configure(state="normal" if s["teleport_skill"] else "disabled")
        self.page_box.configure(state="readonly" if s["teleport_skill"] else "disabled")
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

    def fill_chosen(self, s, pick=None):
        picked = pick if pick is not None else self.chosen.picked()
        places = [(k, P.from_key(k)) for k in s["teleport_places"]]
        self.shown_hotkeys = self.hotkeys_of(s)
        self.chosen.fill([(k, P.label(p), self.pictures.get(p, THUMB), self.shown_hotkeys.get(k))
                          for k, p in places if p])
        self.chosen.pick(picked)
        self.preview_soon()

    def hotkeys_of(self, s):
        """{place key: (its hotkey as shown, whether another program has it)} of the favourites."""
        find = getattr(self.app, "favourite_hotkey", None)
        if find is None:
            return {}
        return {k: key for k, key in ((k, find(i)) for i, k in enumerate(s["teleport_places"])) if key}

    def hotkeys_changed(self):
        """The hotkeys were changed, or registered again (App._apply_hotkeys): the list says so."""
        s = self.settings()
        if s is not None and self.dragging is None and self.hotkeys_of(s) != self.__dict__.get("shown_hotkeys"):
            self.fill_chosen(s)

    def picked_key(self):
        """The favourite picked in the list (its key), or None."""
        s, iid = self.settings(), self.chosen.picked()
        return iid if s is not None and iid in s["teleport_places"] else None

    def add(self):
        s = self.settings()
        item = self.tree.focus()
        values = self.tree.item(item, "values") if item else ()
        if s is None or not values:
            return
        k = values[0]
        if k not in s["teleport_places"] and len(s["teleport_places"]) < W.MOST_FAVOURITES:
            s["teleport_places"].append(k)
            self.app.save_settings()
            self.fill_chosen(s, pick=k)

    def remove(self):
        s, k = self.settings(), self.picked_key()
        if s is None or k is None:
            return
        rest = s["teleport_places"]
        i = rest.index(k)
        rest.remove(k)
        self.app.save_settings()
        self.fill_chosen(s, pick=rest[min(i, len(rest) - 1)] if rest else "")

    def move(self, step):
        """The picked place one up or down."""
        s, k = self.settings(), self.picked_key()
        if s is None or k is None:
            return
        places = s["teleport_places"]
        i = places.index(k)
        j = i + step
        if 0 <= j < len(places):
            places[i], places[j] = places[j], places[i]
            self.app.save_settings()
            self.fill_chosen(s, pick=k)

    # ---------------------------------------------------------------- dragging a place
    def drop_place(self, key, row):
        """Place `key` let go on list row `row`: it goes before that place ("": below the last row,
        so to the end)."""
        s = self.settings()
        if s is None or key not in s["teleport_places"] or key == row:
            return False
        places = s["teleport_places"]
        places.remove(key)
        places.insert(places.index(row) if row in places else len(places), key)
        self.app.save_settings()
        self.fill_chosen(s, pick=key)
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
        self._no_drop_row()
        if row and row != key:
            self.chosen.item(row, tags=("drop", *(self.chosen.item(row, "tags") or ())))
        return "break"

    def _no_drop_row(self):
        for iid in self.chosen.tag_has("drop"):
            self.chosen.item(iid, tags=[t for t in self.chosen.item(iid, "tags") if t != "drop"])

    def _drag_release(self, e):
        dragged, self.dragging = self.dragging, None
        self.chosen.configure(cursor="")
        self._no_drop_row()
        if dragged is None or not dragged[2]:
            return
        self.drop_place(dragged[0], self.chosen.identify_row(e.y))
        return "break"

    # ---------------------------------------------------------------- own pictures
    def picked_place(self):
        k = self.picked_key()
        if k is None:
            self.status.configure(text="Select one of your favourites on the right first.", fg=T.RED)
            return None
        return P.from_key(k)

    def _picture_done(self, place, text):
        s = self.settings()
        self.fill_chosen(s, pick=P.key(place))
        self.status.configure(text=text, fg=T.TEXT)       # (the window shows it at its next draw)

    def add_image(self):
        """A picture file for the picked place, PNG or GIF: its middle square, made 96 pixels."""
        from tkinter import filedialog
        place = self.picked_place()
        if place is None:
            return
        name = P.label(place)
        path = filedialog.askopenfilename(parent=self.frame, title=f"A picture for {name}",
                                          filetypes=[("Pictures (PNG, GIF)", "*.png *.gif")])
        if not path:
            return
        try:
            OWN.save(self.frame, place, OWN.from_file(self.frame, path))
        except (tk.TclError, OSError, ValueError) as e:
            log.warning("can't use that picture: %s", e)
            self.status.configure(text="This picture cannot be used. Select a PNG or GIF file, or use "
                                       "Screenshot.", fg=T.RED)
            return
        self._picture_done(place, f"The picture for {name} has been updated.")

    def take_screenshot(self):
        """Windows' screen snip for the picked place: draw a box, and the snip is its picture."""
        place = self.picked_place()
        if place is None:
            return
        try:
            OWN.start_snip()
        except OSError as e:
            log.warning("can't open the screen snip: %s", e)
            self.status.configure(text="Windows Snipping Tool did not open. You can also press Windows + Shift + "
                                       "S, then return here.", fg=T.RED)
        self.snip = (place, OWN.clipboard_number(), time.monotonic() + OWN.WAIT_FOR_SNIP)
        self.status.configure(text=f"Draw a box around the picture for {P.label(place)}...", fg=T.TEXT)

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
            self.status.configure(text="This screenshot cannot be used. Try again.", fg=T.RED)
            return
        self._picture_done(place, f"Updated the image for {P.label(place)} "
                                  "using your screenshot.")

    def default_picture(self):
        place = self.picked_place()
        if place is None:
            return
        if OWN.forget(place):
            self._picture_done(place, f"The default picture for {P.label(place)} has been restored."
                               if P.icon_path(place) else f"The picture for {P.label(place)} has been removed.")
        else:
            self.status.configure(text=f"{P.label(place)} has no custom picture.", fg=T.MUTED)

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
            client.buffs.teleport_window.say(text, failed)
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
        """Why `client` can't warp now (the window's places dimmed), or None."""
        why = R.logged_in(client)
        if why:
            return why
        if self.busy():
            return "Wait for the current warp to finish"
        why = R.busy(self.app, "teleport")
        if why:
            return why
        s = self.app.char_settings(client.name)
        if s["teleport_skill"] and not s["teleport_key"]:
            return "Configure the hotkey for your Ariadne skill under Tools → Teleporter"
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
            data = ("Windows did not register the double-click on this PC. The app will select the "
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
        if self.preview_due and self.preview.winfo_viewable():
            self.preview_soon()
        if self.snip is not None:
            try:
                self._watch_snip()
            except Exception:
                self.snip = None
                log.exception("watching for the screenshot failed")
        self.frame.after(POLL_MS, self.poll)

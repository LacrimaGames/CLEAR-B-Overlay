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
from . import own_pictures as OWN
from . import places as P
from .hotbar import Pictures

log = logging.getLogger("teleport")

POLL_MS = 100
MOST_PLACES = 20
THUMB = 28                    # the pictures in the hotbar's list, in pixels


class ChosenList(ttk.Treeview):
    """The places on the hotbar, each with its picture: a Treeview (a Listbox can't show pictures)
    that answers like the Listbox it replaced (insert, delete, curselection, selection_set)."""

    def __init__(self, master, **kw):
        style = ttk.Style(master)
        style.configure("Places.Treeview", rowheight=THUMB + 6)
        super().__init__(master, show="tree", selectmode="browse", style="Places.Treeview", **kw)
        self.blank = tk.PhotoImage(master=master, width=THUMB, height=THUMB)
        self.images = []              # kept, or Tk drops them

    def delete(self, *args):
        if args == (0, "end"):
            super().delete(*self.get_children())
            self.images = []
        else:
            super().delete(*args)

    def insert(self, where, text, image=None):
        self.images.append(image)
        return super().insert("", "end", text="  " + text, image=image or self.blank)

    def curselection(self):
        items = self.get_children()
        return tuple(items.index(i) for i in self.selection() if i in items)

    def selection_set(self, index):
        items = self.get_children()
        if not items:
            return
        item = items[-1] if index == "end" else items[min(int(index), len(items) - 1)]
        super().selection_set(item)
        self.see(item)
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
                            "Buttons over the game for the places you warp to most. A click opens the Ariadne's "
                            "Thread's destination list, picks the place and presses Warp. It only clicks inside "
                            "the Choose Destination window (and the skill hotbar's ▲ ▼, if you name the page "
                            "below), the only item it ever uses is an Ariadne's Thread, "
                            "and the only key it presses is the one you name below. Hands off for the second it "
                            "takes.")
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

        body = app._section(content, "Places on the hotbar",
                            "Pick a place on the left and Add it (or double-click it). The hotbar shows them in "
                            "this order, with a picture for the places most people go to. The list on the left "
                            "is this character's own once it has opened the Ariadne's Thread with the app; "
                            "before that, the whole list.")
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
        body.columnconfigure(0, weight=1, uniform="p")
        body.columnconfigure(2, weight=1, uniform="p")
        # what "Enable teleport hotbar" greys out while it is off
        self.depends = [w for w in top_body.grid_slaves() if int(w.grid_info()["row"]) > 2
                        and w is not self.status] + [body]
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
        self.status.configure(text="Press the key your Ariadne skill is on (Escape: cancel).", fg=T.TEXT)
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
            self.status.configure(text="The app can only press single keys, not combinations with Shift, Ctrl "
                                       "or Alt: put the skill on a key of its own.", fg=T.RED)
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
        self.key_button.configure(state="normal" if s["teleport_skill"] and s["teleport_enabled"] else "disabled")
        self.page_box.configure(state="readonly" if s["teleport_skill"] and s["teleport_enabled"] else "disabled")
        if s["teleport_skill"] and not s["teleport_key"]:
            text = "Click Set key, then press the key your Ariadne skill is on."
        elif s["teleport_skill"]:
            text = (f"It presses {shown_key(s)} to open the destination list: keep the Ariadne skill "
                    "there.")
            if s["teleport_page"]:
                text += (f" First it turns the skill hotbar to page {s['teleport_page']} with its ▲ ▼ if "
                         "it's on another, and back to that one after the warp.")
            else:
                text += " The hotbar page isn't switched: the skill must be on the page that is showing."
        else:
            text = ("It uses an Ariadne's Thread from your inventory. Without one, or if yours has expired, it "
                    "plays a failed sound and says so.")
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
                              "Every destination (until this character opens the Thread with the app)")

    def fill_chosen(self, s):
        self.chosen.delete(0, "end")
        for k in s["teleport_places"]:
            place = P.from_key(k)
            if place:
                self.chosen.insert("end", P.label(place), image=self.pictures.get(place, THUMB))

    def add(self):
        s = self.settings()
        item = self.tree.focus()
        values = self.tree.item(item, "values") if item else ()
        if s is None or not values:
            return
        k = values[0]
        if k not in s["teleport_places"] and len(s["teleport_places"]) < MOST_PLACES:
            s["teleport_places"].append(k)
            self.app.save_settings()
            self.fill_chosen(s)
            self.chosen.selection_set("end")

    def remove(self):
        s = self.settings()
        pick = self.chosen.curselection()
        if s is None or not pick:
            return
        del s["teleport_places"][pick[0]]
        self.app.save_settings()
        self.fill_chosen(s)
        if s["teleport_places"]:
            self.chosen.selection_set(min(pick[0], len(s["teleport_places"]) - 1))

    def move(self, step):
        s = self.settings()
        pick = self.chosen.curselection()
        if s is None or not pick:
            return
        i, j = pick[0], pick[0] + step
        places = s["teleport_places"]
        if 0 <= j < len(places):
            places[i], places[j] = places[j], places[i]
            self.app.save_settings()
            self.fill_chosen(s)
            self.chosen.selection_set(j)

    # ---------------------------------------------------------------- own pictures
    def picked_place(self):
        s = self.settings()
        pick = self.chosen.curselection()
        if s is None or not pick:
            self.status.configure(text="Pick a place on the hotbar (right) first.", fg=T.RED)
            return None
        return P.from_key(s["teleport_places"][pick[0]])

    def _picture_done(self, place, text):
        self.fill_chosen(self.settings())
        s = self.settings()
        keys = s["teleport_places"]
        if P.key(place) in keys:
            self.chosen.selection_set(keys.index(P.key(place)))
        self.status.configure(text=text, fg=T.TEXT)       # (the hotbars show it at their next draw)

    def add_image(self):
        """A picture file for the picked place (PNG or GIF): its middle square, made 96 pixels."""
        from tkinter import filedialog
        place = self.picked_place()
        if place is None:
            return
        path = filedialog.askopenfilename(parent=self.frame, title=f"A picture for {P.label(place)}",
                                          filetypes=[("Pictures (PNG, GIF)", "*.png *.gif")])
        if not path:
            return
        try:
            OWN.save(self.frame, place, OWN.from_file(self.frame, path))
        except (tk.TclError, OSError, ValueError) as e:
            log.warning("can't use that picture: %s", e)
            self.status.configure(text="Can't read that picture: use a PNG or GIF (or Screenshot).", fg=T.RED)
            return
        self._picture_done(place, f"New picture for {P.label(place)}.")

    def take_screenshot(self):
        """Windows' screen snip for the picked place: draw a box, and the snip is its picture."""
        place = self.picked_place()
        if place is None:
            return
        try:
            OWN.start_snip()
        except OSError as e:
            log.warning("can't open the screen snip: %s", e)
            self.status.configure(text="Windows' screen snip didn't open (Windows key + Shift + S works "
                                       "too: then come back here).", fg=T.RED)
        self.snip = (place, OWN.clipboard_number(), time.monotonic() + OWN.WAIT_FOR_SNIP)
        self.status.configure(text=f"Draw a box around the picture for {P.label(place)}...", fg=T.TEXT)

    def _watch_snip(self):
        """While a screenshot is awaited: a new picture on the clipboard is it."""
        place, number, until = self.snip
        if time.monotonic() > until:
            self.snip = None
            self.status.configure(text="No screenshot came: click Screenshot to try again.", fg=T.MUTED)
            return
        if OWN.clipboard_number() == number:
            return
        self.snip = None
        try:
            image = OWN.clipboard_picture(self.frame)
            if image is None:
                self.status.configure(text="What was copied isn't a picture: click Screenshot to try again.",
                                      fg=T.RED)
                return
            OWN.save(self.frame, place, image)
        except (tk.TclError, OSError, ValueError) as e:
            log.warning("can't use the screenshot: %s", e)
            self.status.configure(text="Can't use that screenshot: try again.", fg=T.RED)
            return
        self._picture_done(place, f"New picture for {P.label(place)}, from your screenshot.")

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
            data = ("Windows didn't take the double click on this PC: from now on the hotbar picks the place "
                    "and presses Warp. Click the place again")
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

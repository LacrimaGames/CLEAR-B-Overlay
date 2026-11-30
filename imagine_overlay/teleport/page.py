"""The Teleport tab: the hotbar's places and how the destination list opens, per character; and
the warps themselves (go), one at a time, in the background.

A warp that can't happen (no Ariadne's Thread, an expired one, a place this character's list
doesn't have, Repair All or Auto mixing running) plays the "failed" sound and says why in the
hotbar's header and the tab.
"""
import logging
import queue
import threading
import tkinter as tk
from tkinter import ttk

from .. import safety as S
from .. import theme as T
from ..buffs import sounds
from . import core
from . import places as P
from .hotbar import Pictures

log = logging.getLogger("teleport")

POLL_MS = 100
MOST_PLACES = 20
KEY_NAMES = {k: k.upper() for k in S.SKILL_KEYS}
MODIFIERS = {"Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Win_L", "Win_R", "Caps_Lock"}


def key_of(keysym):
    """The bundle's name for the key Tk calls `keysym` ("4", "F2", "q", "Q"), if it is one the
    Ariadne skill may sit on (safety.SKILL_KEYS), else None."""
    key = str(keysym).lower()
    return key if key in S.SKILL_KEYS else None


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
                            "the Choose Destination window, the only item it ever uses is an Ariadne's Thread, "
                            "and the only key it presses is the one you name below. Hands off for the second it "
                            "takes.")
        self.v_enabled = tk.BooleanVar()
        ttk.Checkbutton(body, text="Show the teleport hotbar", style="Card.TCheckbutton", variable=self.v_enabled,
                        command=self.save).grid(row=2, column=0, columnspan=4, sticky="w", pady=3)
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
        right = tk.Frame(body, bg=T.CARD)
        right.grid(row=2, column=2, columnspan=2, sticky="nsew")
        T.label(right, "On the hotbar (● with a picture)", fg=T.MUTED, font=T.FONT_SMALL).pack(anchor="w")
        self.chosen = tk.Listbox(right, height=16, bg=T.CARD_HI, fg=T.TEXT, relief="flat", highlightthickness=0,
                                 selectbackground=T.ACCENT_SOFT, selectforeground=T.TEXT, activestyle="none",
                                 font=T.FONT)
        self.chosen.pack(fill="both", expand=True)
        self.chosen.bind("<Double-1>", lambda e: self.remove())
        body.columnconfigure(0, weight=1, uniform="p")
        body.columnconfigure(2, weight=1, uniform="p")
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
        self.stop_listening()
        self.v_key.set(KEY_NAMES.get(s["teleport_key"], ""))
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
        key = self.v_key.get().lower()
        s["teleport_key"] = key if key in S.SKILL_KEYS else ""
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

    def stop_listening(self):
        if self.listening is not None:
            self.app.root.unbind_all("<KeyPress>")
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
        if e.state & 0x0001 and not e.keysym.isalpha() or e.state & 0x0004 or e.state & 0x20000:
            self.status.configure(text="The app can only press single keys, not combinations with Shift, Ctrl "
                                       "or Alt: put the skill on a key of its own.", fg=T.RED)
            return "break"
        key = key_of(e.keysym)
        if key is None:
            self.status.configure(text=f"{e.keysym} can't be used: pick a letter, a digit or F1 to F12.",
                                  fg=T.RED)
            return "break"
        self.v_key.set(KEY_NAMES[key])
        self.stop_listening()
        self.status.configure(text=f"The Ariadne skill's key: {KEY_NAMES[key]}", fg=T.TEXT)
        self.save()
        return "break"

    def show_how(self, s):
        self.key_button.configure(state="normal" if s["teleport_skill"] else "disabled")
        if s["teleport_skill"] and not s["teleport_key"]:
            text = "Click Set key, then press the key your Ariadne skill is on."
        elif s["teleport_skill"]:
            text = (f"It presses {s['teleport_key'].upper()} to open the destination list: keep the Ariadne skill "
                    "there.")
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
                self.chosen.insert("end", ("● " if P.icon_path(place) else "   ") + P.label(place))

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

    def go(self, client, place):
        """Warp `client`'s character to `place`, in the background."""
        if self.busy():
            return self.fail(client, "another warp is under way")
        if getattr(self.app, "busy", None) is not None:
            return self.fail(client, "Repair All is running")
        mixer = getattr(self.app, "mixer", None)
        if mixer is not None and mixer.busy():
            return self.fail(client, "Auto mixing is running")
        s = self.app.char_settings(client.name)
        key = s["teleport_key"] if s["teleport_skill"] else ""
        if s["teleport_skill"] and not key:
            return self.fail(client, "set the key your Ariadne skill is on (Teleport tab)")
        self.running = (client, place)
        log.info("%s: warping to %s", client.label(), P.label(place))
        q, pid = self.q, client.pid

        def work():
            try:
                result = core.run(self.game(client), place, key, pid=pid)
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
        self.frame.after(POLL_MS, self.poll)

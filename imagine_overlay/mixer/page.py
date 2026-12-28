"""The Auto mixing tab: pick a recipe, Start, and the character in the list on the left mixes it
until the ingredients run out. While it mixes, a small click-through bar over the game shows how
far it is, and Escape (pressed anywhere: the game has the focus) stops it after the current mix.

The + window learns a new recipe from ONE test mix of inventory slots 1 and 2.
"""
import ctypes
import logging
import os
import queue
import threading
import tkinter as tk
from tkinter import ttk

from .. import popups, ready as R, theme as T
from ..storage import DATA_DIR, atomic_write
from ..winutil import client_origin_and_size, move_window, not_closable, overlay_style
from . import core

log = logging.getLogger("mixer")

RECIPES_PATH = os.path.join(DATA_DIR, "mixer_recipes.json")
VK_ESCAPE = 0x1B
POLL_MS = 100
INVENTORY_MS = 1500           # how often the "enough for" line re-reads the inventory

HINTS = {
    "Orb of Swiftness": "Requires 4 + 4 Orb of Rapidity. One stack is enough: the app splits it into two equal "
                        "stacks, using your first free inventory slot.",
    "Hustle Drink": "Requires 7 Orb of Swiftness + 20 Taurine Drink.",
    "Hyper Gemstone": "Requires 7 Orb of Swiftness + 3 Precious Egg. Precious Eggs cost MF, and the app never "
                      "buys them. Place the Precious Eggs and the Orbs of Swiftness in the first two inventory "
                      "slots (top-left).",
}


def escape_pressed():
    """True if Escape went down since the last call (anywhere: the game has the focus)."""
    return bool(ctypes.windll.user32.GetAsyncKeyState(VK_ESCAPE) & 0x8001)


def hint_for(name):
    if name in HINTS:
        return HINTS[name]
    (a, na), (b, nb) = core.RECIPES[name][0]
    if a == b:
        return (f"Requires {na} + {nb} {core.item_name(a)} (learned recipe). One stack is enough: the app "
                "splits it in two, using your first free inventory slot.")
    return (f"Requires {na} {core.item_name(a)} + {nb} {core.item_name(b)} (learned recipe). Place them in the "
            "first two inventory slots (top-left).")


class ProgressBar(tk.Toplevel):
    """A small bar floating over the top of the game window while it mixes: always on top,
    never takes the focus, and clicks go through it to the game."""
    WIDTH = 300

    def __init__(self, master, hwnd, title):
        super().__init__(master)
        self.hwnd = hwnd
        self.overrideredirect(True)
        not_closable(self)
        self.configure(bg=T.CARD, highlightthickness=1, highlightbackground=T.BORDER)
        self.attributes("-alpha", 0.9)
        self.title_label = tk.Label(self, text=title, fg=T.TEXT, bg=T.CARD, font=T.FONT_BOLD)
        self.title_label.pack(fill="x", padx=8, pady=(5, 2))
        self.canvas = tk.Canvas(self, height=8, bg=T.CARD_HI, highlightthickness=0)
        self.canvas.pack(fill="x", padx=8)
        self.fill = self.canvas.create_rectangle(0, 0, 0, 8, fill=T.ACCENT_HI, width=0)
        tk.Label(self, text="Press Escape to stop after this mix", fg=T.MUTED, bg=T.CARD,
                 font=T.FONT_SMALL).pack(fill="x", padx=8, pady=(2, 4))
        self.attributes("-topmost", True)
        self.update_idletasks()             # as tall as its lines need (fonts differ between PCs)
        x, y = self.where()
        self.geometry(f"{self.WIDTH}x{self.winfo_reqheight()}+{x}+{y}")
        self.update_idletasks()
        overlay_style(self, click_through=True)
        self.deiconify()
        self.lift()
        self.follow()

    def where(self):
        """Centred over the top of the game window (or the screen, if it can't be found)."""
        try:
            x, y, w, _ = client_origin_and_size(self.hwnd)
            if w > 0:
                return x + (w - self.WIDTH) // 2, y + 40
        except Exception:
            pass
        return (self.winfo_screenwidth() - self.WIDTH) // 2, 40

    def follow(self):
        try:
            move_window(self, *self.where())
        except Exception:
            pass
        self._timer = self.after(1000, self.follow)       # the game window may move, or cover it

    def destroy(self):
        try:
            self.after_cancel(self._timer)                # no update left waiting once it's gone
        except (AttributeError, tk.TclError, ValueError):
            pass
        super().destroy()

    def set(self, fraction, text):
        fraction = max(0.0, min(1.0, fraction))
        self.title_label.configure(text=text)
        self.canvas.coords(self.fill, 0, 0, int(self.canvas.winfo_width() * fraction), 8)


class _QueueHandler(logging.Handler):
    def __init__(self, q):
        super().__init__()
        self.q = q

    def emit(self, record):
        self.q.put(("log", self.format(record)))


class MixerPage:
    """The Auto mixing tab of the app's window (app.App)."""

    def __init__(self, app, parent):
        self.app = app
        self.running = None           # the Client mixing now
        self.stop = None
        self.bar = None
        self.first_left = None
        self.q = queue.Queue()
        self.learned = core.load_recipes(RECIPES_PATH)
        handler = _QueueHandler(self.q)
        handler.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%H:%M:%S"))
        logging.getLogger("mixer").addHandler(handler)
        logging.getLogger("mixer").setLevel(logging.INFO)

        s = app.settings
        self.frame, content = T.scrolled(parent)
        body = app._section(content, "Auto Mixing",
                            "Repeats an Item Mix recipe for this character until the ingredients run out, at "
                            "roughly one mix per second. It opens Item Mix (from the inventory or PC → Item "
                            "Mix), inserts the ingredients, performs the mix, and repeats. The automation "
                            "controls your in-game mouse, so do not use the mouse while it is running. It only "
                            "clicks the Item Mix window, the PC menu, the Taurine Drink vendor windows, and the "
                            "Item Mix and Split controls in your inventory, plus the stack being split. "
                            "It never drags items.")
        T.label(body, "Recipe").grid(row=2, column=0, sticky="w", pady=3)
        self.v_recipe = tk.StringVar()
        self.recipe_box = ttk.Combobox(body, textvariable=self.v_recipe, state="readonly", width=30)
        self.recipe_box.grid(row=2, column=1, sticky="w", pady=3)
        self.recipe_box.bind("<<ComboboxSelected>>", lambda e: self.recipe_changed())
        buttons = tk.Frame(body, bg=T.CARD)
        buttons.grid(row=2, column=2, sticky="w", padx=(6, 0))
        ttk.Button(buttons, text="+ Learn a Recipe", style="Small.TButton", command=self.add_recipe).pack(side="left")
        self.forget_button = ttk.Button(buttons, text="Delete Recipe", style="Small.TButton", command=self.forget)
        self.forget_button.pack(side="left", padx=(4, 0))
        T.label(body, "Number of mixes (0 = until ingredients run out)").grid(row=3, column=0, sticky="w", pady=3,
                                                                              padx=(0, 12))
        self.v_mixes = tk.StringVar(value=str(s.get("mix_count", 0)))
        entry = ttk.Entry(body, textvariable=self.v_mixes, width=8, justify="right")
        entry.grid(row=3, column=1, sticky="w", pady=3)
        entry.bind("<FocusOut>", lambda _: self.save())
        entry.bind("<Return>", lambda _: self.save())
        self.v_buy = tk.BooleanVar(value=s.get("mix_buy_taurine", True))
        self.buy_box = ttk.Checkbutton(body, text="Buy the required Taurine Drinks first. Stand next to the "
                                                  "Taurine Drink vendor.", style="Card.TCheckbutton",
                                       variable=self.v_buy, command=self.save)
        self.buy_box.grid(row=4, column=0, columnspan=4, sticky="w", pady=3)
        self.hint = T.paragraph(body, "", fg=T.FAINT, font=T.FONT_SMALL)
        self.hint.grid(row=5, column=0, columnspan=4, sticky="ew", pady=(4, 0))
        self.need = T.paragraph(body, "", fg=T.TEXT)
        self.need.grid(row=6, column=0, columnspan=4, sticky="ew", pady=(6, 0))
        row = tk.Frame(body, bg=T.CARD)
        row.grid(row=7, column=0, columnspan=4, sticky="ew", pady=(10, 0))
        self.start_button = ttk.Button(row, text="Start", style="Accent.TButton", command=self.start)
        self.start_button.pack(side="left")
        self.can = None                          # mixes the inventory allows (show_needed), None: unknown
        T.guard(self.start_button, self.why_not_start)
        self.stop_button = ttk.Button(row, text="Stop", style="Ghost.TButton", command=self.request_stop,
                                      state="disabled")
        self.stop_button.pack(side="left", padx=6)
        self.status = T.label(row, "", fg=T.MUTED)
        self.status.pack(side="left", padx=8)
        self.progress = tk.Canvas(body, height=6, bg=T.CARD_HI, highlightthickness=0)
        self.progress.grid(row=8, column=0, columnspan=4, sticky="ew", pady=(10, 0))
        self.progress_fill = self.progress.create_rectangle(0, 0, 0, 6, fill=T.ACCENT_HI, width=0)
        body.columnconfigure(3, weight=1)

        body = app._section(content, "Log")
        self.log = tk.Text(body, height=12, wrap="word", state="disabled", bg=T.CARD_HI, fg=T.TEXT,
                           relief="flat", font=("Consolas", 9), padx=8, pady=6, highlightthickness=0)
        self.log.grid(row=1, column=0, sticky="nsew")
        body.columnconfigure(0, weight=1)

        self.fill_recipes(s.get("mix_recipe"))
        self.frame.after(POLL_MS, self.poll)
        self.frame.after(INVENTORY_MS, self.watch_inventory)

    # ---------------------------------------------------------------- helpers
    def client(self):
        """The character picked on the left, if its game client is open."""
        return self.app._client_of(self.app.current) if self.app.current else None

    def busy(self):
        return self.running is not None

    def why_not_start(self):
        """Why Start is greyed out now, or None."""
        if self.busy():
            return "Mixing is in progress. Select Stop to end it"
        why = R.logged_in(self.client()) or R.busy(self.app, "mixing")
        if why:
            return why
        recipe = self.v_recipe.get()
        if self.can == 0 and recipe in core.RECIPES:
            buying = bool(self.v_buy.get()) and core.RECIPES[recipe] == core.BUILT_IN["Hustle Drink"]
            if not buying:
                return f"Not enough ingredients for one {recipe} mix"
        return None

    def write(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        lines = int(self.log.index("end-1c").split(".")[0])
        if lines > 500:
            self.log.delete("1.0", f"{lines - 500}.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def mixes(self):
        try:
            return max(0, int(self.v_mixes.get().replace(",", "").strip() or 0))
        except ValueError:
            return 0

    def save(self):
        s = self.app.settings
        s["mix_recipe"], s["mix_count"], s["mix_buy_taurine"] = self.v_recipe.get(), self.mixes(), bool(self.v_buy.get())
        self.v_mixes.set(str(s["mix_count"]))
        self.app.save_settings()
        self.show_needed()

    def fill_recipes(self, pick=None):
        names = list(core.RECIPES)
        self.recipe_box.configure(values=names)
        self.v_recipe.set(pick if pick in core.RECIPES else names[0])
        self.recipe_changed(save=False)

    def recipe_changed(self, save=True):
        name = self.v_recipe.get()
        self.hint.configure(text=hint_for(name))
        if core.RECIPES[name] == core.BUILT_IN["Hustle Drink"]:
            self.buy_box.grid()
        else:
            self.buy_box.grid_remove()
        self.forget_button.configure(state="disabled" if name in core.BUILT_IN else "normal")
        if save:
            self.save()
        else:
            self.show_needed()

    def inventory(self, client):
        """{slot: (item, count)} of the client's inventory (reading only)."""
        return client.reads.inventory() or {}

    def show_needed(self):
        """How many mixes the inventory allows; for Hyper Gemstone, how many Precious Eggs to buy."""
        client = self.client()
        if not client or not client.name:
            self.need.configure(text="Log in with this character to start mixing." if self.app.current else "")
            self.can = None
            return
        try:
            slots = self.inventory(client)
        except Exception as e:
            self.need.configure(text=f"Could not read your inventory: {e}")
            return
        name, mixes = self.v_recipe.get(), self.mixes()
        can = self.can = core.possible(slots, name)
        lines = [(f"You have enough ingredients for {can:,} mixes." if can != 1 else
                  f"Enough for {can:,} mix.") if can else "You do not have enough ingredients for one mix."]
        if core.RECIPES[name] == core.BUILT_IN["Hyper Gemstone"]:
            short = core.missing(slots, name, mixes)
            if short.get(core.PRECIOUS_EGG):
                lines.append(f"You need {short[core.PRECIOUS_EGG]:,} more Precious Eggs (MF) for "
                             f"{mixes or 'all these'} mixes.")
            if short.get(core.SWIFTNESS):
                lines.append(f"You need {short[core.SWIFTNESS]:,} more Orbs of Swiftness for {mixes} mixes.")
        self.need.configure(text=" ".join(lines))

    def watch_inventory(self):
        try:
            if self.app.tab == "mixing" and not self.busy():
                self.show_needed()
        except Exception:
            log.debug("inventory check failed", exc_info=True)
        self.frame.after(INVENTORY_MS, self.watch_inventory)

    # ---------------------------------------------------------------- learned recipes
    def add_recipe(self):
        client = self.client()
        why = R.busy(self.app, "mixing")
        if self.busy():
            self.write("Wait for Auto Mixing to finish first.")
        elif why:
            self.write(f"{why} first.")
        elif not client or not client.name:
            self.write("Log in with this character first.")
        else:
            LearnWindow(self, client)

    def learned_recipe(self, info):
        """The + window's test mix worked: add (or replace) the recipe and pick it."""
        name = info["name"]
        if name in core.BUILT_IN:
            name = f"{name} (learned)"
        try:
            core.save_recipe(RECIPES_PATH, name, info["a"], info["na"], info["b"], info["nb"], info["result"],
                             atomic_write)
        except OSError as e:
            self.write(f"Could not save the recipe: {e}")
            core.RECIPES[name] = (((info["a"], info["na"]), (info["b"], info["nb"])), info["result"])
        self.fill_recipes(name)
        self.save()
        self.write(f"New recipe saved: {name} = {info['na']} {core.item_name(info['a'])} + {info['nb']} "
                   f"{core.item_name(info['b'])} (test result: {info['made']}).")

    def forget(self):
        name = self.v_recipe.get()
        if name in core.BUILT_IN or self.busy():
            return
        try:
            core.forget_recipe(RECIPES_PATH, name, atomic_write)
        except OSError as e:
            self.write(f"Could not delete the recipe: {e}")
            return
        self.write(f"Deleted the recipe {name}.")
        self.fill_recipes()
        self.save()

    # ---------------------------------------------------------------- running
    def per_mix(self):
        (a, na), (b, nb) = core.RECIPES[self.v_recipe.get()][0]
        return na * (2 if a == b else 1)

    def start(self):
        client = self.client()
        if self.busy():
            return
        if not client or not client.name:
            self.write("Log in with this character first.")
            return
        why = R.busy(self.app, "mixing")
        if why:
            self.write(why + " first.")
            return
        self.save()
        recipe, mixes = self.v_recipe.get(), self.mixes()
        buy = bool(self.v_buy.get()) and core.RECIPES[recipe] == core.BUILT_IN["Hustle Drink"]
        self.running, self.stop, self.first_left = client, threading.Event(), None
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.status.configure(text=f"Mixing {recipe}… Do not move the mouse.")
        self.set_progress(0)
        escape_pressed()                    # forget an Escape pressed before the start
        self.show_bar(client, f"{recipe}: buying Taurine Drinks..." if buy else f"{recipe}: starting...")
        self.write(f"Start: {recipe}, {mixes or 'until it runs out'}{' mixes' if mixes else ''}.")
        q, stop, pid = self.q, self.stop, client.pid

        def work():
            g = None
            try:
                g = core.attach(pid)
                done, why = core.run(g, recipe, mixes, stop=stop, buy=buy,
                                     progress=lambda *p: q.put(("progress", p)),
                                     notify=lambda text: q.put(("log", text)))
                q.put(("done", (done, why)))
            except core.Stop as e:
                q.put(("done", (0, str(e))))
            except Exception as e:
                log.exception("auto mixing crashed")
                q.put(("done", (None, f"{type(e).__name__}: {e}")))
            finally:
                if g is not None:
                    try:
                        g.__exit__(None, None, None)
                    except Exception:
                        pass

        threading.Thread(target=work, name="mixer", daemon=True).start()

    def request_stop(self):
        if self.stop and not self.stop.is_set():
            self.stop.set()
            self.stop_button.configure(state="disabled")
            self.status.configure(text="Stopping after this mix...")
            if self.bar:
                self.bar.title_label.configure(text="Stopping after this mix...")

    def set_progress(self, fraction):
        self.progress.update_idletasks()
        self.progress.coords(self.progress_fill, 0, 0, int(self.progress.winfo_width() * max(0, min(1, fraction))), 6)

    def on_progress(self, done, left, made):
        if self.first_left is None:             # what the first ingredient was before mix 1
            self.first_left = left + self.per_mix() * done
        total = max(self.mixes() or self.first_left // max(self.per_mix(), 1), done, 1)
        recipe = self.v_recipe.get()
        (a, _), _ = core.RECIPES[recipe][0]
        self.status.configure(text=f"Mix {done:,} of {total:,} · {left:,} {core.item_name(a)} left. Do not move "
                                   "the mouse.")
        self.set_progress(done / total)
        if self.bar:
            self.bar.set(done / total, f"{recipe}: mix {done:,} of {total:,}")

    def on_done(self, done, why):
        client = self.running
        self.running = self.stop = None
        if done is None or isinstance(why, core.Stopped):          # (not the normal end)
            problems = getattr(self.app, "problems", None)
            if problems is not None:
                problems.show("mixing", client, [why],
                              (f"Auto Mixing stopped after {done:,} mixes" if done != 1 else
                               f"Auto Mixing stopped after {done:,} mix") if done else "")
        self.stop_button.configure(state="disabled")
        self.close_bar()
        if done is None:
            self.status.configure(text=f"Stopped: {why}")
        else:
            self.status.configure(text=(f"{done:,} mixes: {why}" if done != 1 else
                                        f"{done:,} mix: {why}"))
        self.show_needed()

    def show_bar(self, client, text):
        """The progress bar over the game window."""
        self.close_bar()
        try:
            self.bar = ProgressBar(self.app.root, client.hwnd, text)
            popups.dress(self.bar, self.app)
        except Exception:
            log.debug("no progress bar", exc_info=True)
            self.bar = None

    def close_bar(self):
        if self.bar:
            try:
                self.bar.destroy()
            except tk.TclError:
                pass
            self.bar = None

    def poll(self):
        """Every 100 ms: log lines and progress from the mixing, and Escape."""
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "log":
                    self.write(data)
                elif kind == "progress":
                    self.on_progress(*data)
                elif kind == "done":
                    self.on_done(*data)
        except queue.Empty:
            pass
        except Exception:
            log.exception("mixing page update failed")
        if escape_pressed() and self.busy():
            self.write("Escape was pressed. Stopping after this mix.")
            self.request_stop()
        self.frame.after(POLL_MS, self.poll)


INVENTORY_SLOTS, COLUMNS = 50, 10


def learn_plan(inv, same, na, nb, slots=INVENTORY_SLOTS):
    """What each inventory slot does in a test mix (core.learn), for the picture:
    {slot: (role, ok)} with role "first" (slot 1), "second" (slot 2, or the other stack of the same
    item), "split" (the first free slot: the split stack lands there), "result" (the free slot the
    new item lands in), and a list of [(ok, text)] lines saying what's right and what isn't."""
    plan, lines = {}, []
    reserved = {0} if same else {0, 1}           # slot 1 (and 2): to be filled, even while empty
    free = [i for i in range(slots) if i not in inv and i not in reserved]
    first = inv.get(0)
    if same:
        enough = bool(first) and first[1] >= na
        others = sorted(i for i, (it, n) in inv.items() if first and i != 0 and it == first[0] and n >= nb)
        if first and not others:
            enough = first[1] >= na + nb
        plan[0] = ("first", enough)
        if not first:
            lines.append((False, "Slot 1 is empty. Place the stack to mix there."))
        else:
            name = core.item_name(first[0])
            lines.append((enough, f"Slot 1: {first[1]:,} {name}" + ("" if enough else
                          f". Not enough: {na + nb if not others else na} required.")))
        if others:
            plan[others[0]] = ("second", True)
            lines.append((True, f"Slot {others[0] + 1} contains more {core.item_name(first[0])}. No split is "
                                "needed."))
        elif free:
            plan[free.pop(0)] = ("split", bool(first) and enough)
            lines.append((True, "S marks the first free slot. The split stack will appear there."))
    else:
        second = inv.get(1)
        plan[0] = ("first", bool(first) and first[1] >= na)
        plan[1] = ("second", bool(second) and second[1] >= nb)
        for i, (held, need) in enumerate(((first, na), (second, nb))):
            if not held:
                lines.append((False, f"Slot {i + 1} is empty. Place the {'first' if i == 0 else 'second'} item there."))
            else:
                ok = held[1] >= need
                lines.append((ok, f"Slot {i + 1}: {held[1]:,} {core.item_name(held[0])}" +
                              ("" if ok else f". Not enough: {need} required.")))
    if free:
        plan[free[0]] = ("result", True)
        lines.append((True, "+ marks a free slot. The new item will appear there, so keep it free."))
    else:
        lines.append((False, "No free slot. Free up one slot for the new item" +
                      (" and one for the split stack." if same else ".")))
    return plan, lines


class InventoryPicture(tk.Canvas):
    """The game's inventory panel, drawn: which slots the test mix uses (learn_plan)."""
    CELL, GAP, PAD, HEAD = 26, 3, 10, 30
    BG, CELL_BG, CELL_LINE, HEAD_BG = "#0e1c2b", "#16293d", "#2c4862", "#1a3550"
    TAKEN, AMBER = "#3a5470", "#f0b429"

    def __init__(self, parent, icon=None):
        self.icon = icon or (lambda item, size: None)    # item ID -> a Tk image (app.item_icon)
        w = self.PAD * 2 + COLUMNS * self.CELL + (COLUMNS - 1) * self.GAP
        h = self.HEAD + self.PAD * 2 + 5 * self.CELL + 4 * self.GAP
        super().__init__(parent, width=w, height=h, bg=self.BG, highlightthickness=1,
                         highlightbackground=self.CELL_LINE)
        self.w = w

    def draw(self, inv, plan):
        self.delete("all")
        self.create_rectangle(0, 0, self.w, self.HEAD, fill=self.HEAD_BG, outline="")
        self.create_text(self.PAD, self.HEAD // 2, text="Inventory", anchor="w", fill="#ffffff",
                         font=("Segoe UI Semibold", 10))
        self.create_text(self.w - self.PAD, self.HEAD // 2, text=f"{len(inv)}/{INVENTORY_SLOTS}", anchor="e",
                         fill="#c9d6e3", font=("Segoe UI", 9))
        for slot in range(INVENTORY_SLOTS):
            x = self.PAD + (slot % COLUMNS) * (self.CELL + self.GAP)
            y = self.HEAD + self.PAD + (slot // COLUMNS) * (self.CELL + self.GAP)
            role, ok = plan.get(slot, (None, True))
            fill = self.TAKEN if slot in inv else self.CELL_BG
            line, width, dash, mark = self.CELL_LINE, 1, None, ""
            if role in ("first", "second"):
                line, width, mark = (T.GREEN if ok else T.RED), 2, "1" if role == "first" else "2"
            elif role in ("split", "result"):
                line, width, dash, mark = self.AMBER, 2, (3, 2), "S" if role == "split" else "+"
            self.create_rectangle(x, y, x + self.CELL, y + self.CELL, fill=fill, outline=line, width=width, dash=dash)
            shown = inv.get(slot) or (inv.get(0) if role == "split" else None)
            image = self.icon(shown[0], self.CELL - 4) if shown and role in ("first", "second", "split") else None
            if image is not None:
                self.create_image(x + 2, y + 2, image=image, anchor="nw")
                self.create_text(x + 4, y + self.CELL - 2, text=mark, anchor="sw", fill="#ffffff",
                                 font=("Segoe UI Semibold", 8))
                continue
            if slot in inv and not mark:
                self.create_oval(x + 10, y + 10, x + 16, y + 16, fill="#7d93aa", outline="")
            if mark:
                self.create_text(x + self.CELL / 2, y + self.CELL / 2, text=mark, fill="#ffffff",
                                 font=("Segoe UI Semibold", 10))


class LearnWindow(tk.Toplevel):
    """The + window: learn a recipe from ONE test mix of inventory slots 1 and 2."""

    def __init__(self, page, client):
        super().__init__(page.app.root)
        self.page, self.client = page, client
        self.title("Learn a Recipe")
        self.configure(bg=T.CARD)
        self.resizable(False, False)
        self.transient(page.app.root)
        T.dark_title_bar(self)
        f = tk.Frame(self, bg=T.CARD, padx=16, pady=14)
        f.pack(fill="both", expand=True)
        T.label(f, "Learn a Recipe", font=T.FONT_HEAD).grid(row=0, column=0, columnspan=2, sticky="w")
        self.steps = T.paragraph(f, "", wraplength=380)
        self.steps.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 10))
        self.na, self.nb = tk.StringVar(value="1"), tk.StringVar(value="1")
        for row, (text, var) in enumerate((("Quantity from slot 1", self.na), ("Quantity from slot 2", self.nb)),
                                          start=2):
            T.label(f, text).grid(row=row, column=0, sticky="w", pady=3)
            ttk.Entry(f, textvariable=var, width=8, justify="right").grid(row=row, column=1, sticky="e", pady=3)
        self.same = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text="Both are the same item (one stack in slot 1 is enough)",
                        style="Card.TCheckbutton", variable=self.same, command=self.show_slots_now).grid(
            row=4, column=0, columnspan=2, sticky="w", pady=(4, 0))
        shown = tk.Frame(f, bg=T.CARD)
        shown.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        T.label(shown, f"{client.label()}’s inventory", font=T.FONT_LABEL, fg=T.MUTED).pack(anchor="w")
        self.picture = InventoryPicture(shown, getattr(page.app, "item_icon", None))
        self.picture.pack(anchor="w", pady=(4, 6))
        self.slots = tk.Frame(shown, bg=T.CARD)
        self.slots.pack(fill="x")
        self.show_steps()
        for var in (self.na, self.nb):
            var.trace_add("write", lambda *_: self.show_slots_now())
        self.status = T.paragraph(f, "", fg=T.TEXT, wraplength=380)
        self.status.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        b = tk.Frame(f, bg=T.CARD)
        b.grid(row=7, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(b, text="Cancel", style="Ghost.TButton", command=self.destroy).pack(side="right")
        self.ok = ttk.Button(b, text="OK", style="Accent.TButton", command=self.go)
        self.ok.pack(side="right", padx=6)
        f.columnconfigure(0, weight=1)
        popups.dress(self, page.app)
        self.show_slots()

    def show_slots(self):
        if not self.winfo_exists():
            return
        self.show_slots_now()
        self._timer = self.after(1000, self.show_slots)

    def destroy(self):
        try:
            self.after_cancel(self._timer)                # no update left waiting once it's gone
        except (AttributeError, tk.TclError, ValueError):
            pass
        super().destroy()

    def show_steps(self):
        if self.same.get():
            first = (f"1. On {self.client.label()}, place the stack to be mixed in inventory slot 1 (top-left). "
                     "Leave two free slots: one for the split stack and one for the result.")
        else:
            first = (f"1. On {self.client.label()}, place the two ingredients in inventory slots 1 and 2 (the "
                     "top-left slots). Leave one free slot for the result.")
        self.steps.configure(text=first + "\n2. Enter the quantity of each ingredient required for one mix.\n3. "
                                          "Select OK to perform ONE test mix. If it succeeds, the recipe is "
                                          "added to the list. The image shows your current inventory.")

    def amounts(self):
        try:
            return max(1, int(self.na.get())), max(1, int(self.nb.get()))
        except ValueError:
            return 1, 1

    def show_slots_now(self):
        """The picture and its lines, from the inventory as it is now."""
        self.show_steps()
        try:
            inv = self.page.inventory(self.client)
        except Exception as e:
            inv, lines = {}, [(False, f"Could not read your inventory: {e}")]
        else:
            plan, lines = learn_plan(inv, bool(self.same.get()), *self.amounts())
            self.picture.draw(inv, plan)
        if (lines, inv.get(0), inv.get(1)) == getattr(self, "_lines", None):
            return
        self._lines = (lines, inv.get(0), inv.get(1))
        for w in self.slots.winfo_children():
            w.destroy()
        icons = {0: inv.get(0), 1: inv.get(1)}
        item_icon = getattr(self.page.app, "item_icon", None)
        for ok, text in lines:
            row = tk.Frame(self.slots, bg=T.CARD)
            row.pack(fill="x", pady=1)
            T.label(row, "✓" if ok else "✗", fg=T.GREEN if ok else T.RED, font=T.FONT_BOLD, width=2).pack(side="left")
            held = next((icons[i] for i in (0, 1) if text.startswith(f"Slot {i + 1}: ") and icons[i]), None)
            if held and item_icon:
                image = item_icon(held[0], 20)
                if image is not None:
                    T.label(row, image=image).pack(side="left", padx=(0, 4))
            T.paragraph(row, text, fg=T.TEXT if ok else T.RED, font=T.FONT_SMALL).pack(side="left", fill="x",
                                                                                       expand=True)

    def go(self):
        try:
            na, nb = int(self.na.get()), int(self.nb.get())
        except ValueError:
            self.status.configure(text="Enter whole numbers.", fg=T.RED)
            return
        if na < 1 or nb < 1:
            self.status.configure(text="Each quantity must be at least 1.", fg=T.RED)
            return
        why = R.busy(self.page.app, "mixing")
        if self.page.busy() or why:
            self.status.configure(text=f"{why or 'Wait for the mixing to finish'} first.", fg=T.RED)
            return
        self.ok.configure(state="disabled")
        self.status.configure(text="Running the test mix… Do not move the mouse.", fg=popups.color(self, T.TEXT))
        self.page.running = self.client            # nothing else starts meanwhile (and the overlays hide)
        self.page.stop = stop = threading.Event()  # (Escape: the split before it stops)
        self.page.start_button.configure(state="disabled")
        self.page.show_bar(self.client, "Test mix… Do not move the mouse.")
        done, pid, same = queue.Queue(), self.client.pid, bool(self.same.get())

        def work():
            g = None
            try:
                g = core.attach(pid)
                done.put(("ok", core.learn(g, na, nb, same=same, stop=stop)))
            except Exception as e:
                log.warning("the test mix stopped: %s", str(e) or type(e).__name__)
                done.put(("error", str(e) or type(e).__name__))
            finally:
                if g is not None:
                    try:
                        g.__exit__(None, None, None)
                    except Exception:
                        pass

        threading.Thread(target=work, name="mixer test", daemon=True).start()

        def wait():
            try:
                kind, data = done.get_nowait()
            except queue.Empty:
                self.page.frame.after(100, wait)
                return
            self.page.running = self.page.stop = None
            self.page.close_bar()
            self.page.show_needed()
            if kind == "ok":
                self.page.learned_recipe(data)
                if self.winfo_exists():
                    self.destroy()
            elif self.winfo_exists():
                self.status.configure(text=f"Test mix failed: {data}", fg=T.RED)
                self.ok.configure(state="normal")
            else:
                self.page.write(f"Test mix failed: {data}")
            if kind != "ok" and data != "stopped by you" and getattr(self.page.app, "problems", None) is not None:
                self.page.app.problems.show("recipe", self.client, [data])

        self.page.frame.after(100, wait)

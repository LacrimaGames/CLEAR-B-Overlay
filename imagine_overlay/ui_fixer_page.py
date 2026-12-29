"""Tools, UI Fixer: ten rows, one per Item Depository box (top to bottom), each a name and an
R, G, B color; Read from the game fills them in, Fix names and colors puts them back in the game
(ui_fixer.py). Per character."""
import logging
import queue
import threading
import tkinter as tk
from tkinter import ttk

from . import ready as RD, safety as S, theme as T, ui_fixer as UF

log = logging.getLogger("ui fixer")
POLL_MS = 150


class UiFixerPage:
    def __init__(self, app, parent):
        self.app = app
        self.q = queue.Queue()
        self.running = None              # the client a fix runs on
        self.stopping = threading.Event()
        self.frame, outer = T.scrolled(parent)
        outer.columnconfigure(0, weight=1, uniform="c")
        outer.columnconfigure(1, weight=1, uniform="c")
        inner, right = tk.Frame(outer, bg=T.BG), tk.Frame(outer, bg=T.BG)
        inner.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        from . import tool_previews as TP
        self.preview = TP.FixerPreview(app, right)
        body = app._section(inner, "Item Depository names and colours",
                            "A game client crash can reset the names and window colours of your depository "
                            "boxes. Enter them here once (Box 1 is the top row in the Item Depository List), or "
                            "open the list and select Read From Game. After a reset, open the Item Depository "
                            "List and select Fix Names and Colours. The tool opens each box that has a saved "
                            "name, opens its Settings window, restores the name and colour if needed, and saves "
                            "the changes. Boxes without a saved name are skipped. Leave R, G, and B empty to "
                            "keep the current colour. Do not move the mouse while this runs. Items are never "
                            "moved or changed. Applies to this character.")
        grid = tk.Frame(body, bg=T.CARD)
        grid.grid(row=2, column=0, sticky="w", pady=(4, 0))
        for col, text in ((1, "Name"), (3, "R"), (4, "G"), (5, "B")):
            T.label(grid, text, fg=T.MUTED).grid(row=0, column=col, sticky="w", padx=(0, 6))
        self.v_names, self.v_rgb, self.swatches = [], [], []
        for i in range(UF.BOXES):
            T.label(grid, f"Box {i + 1}", fg=T.MUTED).grid(row=i + 1, column=0, sticky="w", padx=(0, 10), pady=2)
            name = tk.StringVar()
            e = ttk.Entry(grid, textvariable=name, width=13)
            e.grid(row=i + 1, column=1, sticky="w", padx=(0, 8), pady=2)
            e.bind("<FocusOut>", lambda _: self.save())
            swatch = tk.Label(grid, text="", width=2, bg=T.CARD, relief="solid", bd=1)
            swatch.grid(row=i + 1, column=2, padx=(0, 8))
            rgb = []
            for c in range(3):
                v = tk.StringVar()
                e = ttk.Entry(grid, textvariable=v, width=4, justify="right")
                e.grid(row=i + 1, column=3 + c, sticky="w", padx=(0, 6), pady=2)
                e.bind("<FocusOut>", lambda _: self.save())
                v.trace_add("write", lambda *_, k=i: self._show_swatch(k))
                rgb.append(v)
            self.v_names.append(name)
            self.v_rgb.append(rgb)
            self.swatches.append(swatch)
        buttons = tk.Frame(body, bg=T.CARD)
        buttons.grid(row=3, column=0, sticky="w", pady=(10, 0))
        self.read_button = ttk.Button(buttons, text="Read From Game", style="Small.TButton", command=self.read)
        self.read_button.pack(side="left", padx=(0, 6))
        self.fix_button = ttk.Button(buttons, text="Fix Names and Colours", style="Accent.TButton", command=self.fix)
        self.fix_button.pack(side="left")
        self.status = T.paragraph(body, "", fg=T.MUTED)
        self.status.grid(row=4, column=0, sticky="ew", pady=(8, 0))
        body.columnconfigure(0, weight=1)
        self.load()
        self.frame.after(POLL_MS, self.poll)

    # ------------------------------------------------------------ the rows

    def char(self):
        name = getattr(self.app, "current", None)
        return self.app.char_settings(name) if name and hasattr(self.app, "char_settings") else None

    def client(self):
        return next((c for c in list(self.app.clients.values()) if c.name and c.name == self.app.current), None)

    def load(self):
        """The character shown: its rows."""
        self.show(UF.clean((self.char() or {}).get("ui_fixer_boxes")))

    def show(self, rows):
        for i, row in enumerate(rows):
            self.v_names[i].set(row["name"])
            for c in range(3):
                self.v_rgb[i][c].set("" if row["color"] is None else str(row["color"][c]))

    def rows(self):
        """The rows as written ([{"name", "color"}]), and what's wrong with them ([] if nothing)."""
        rows, wrong = [], []
        for i in range(UF.BOXES):
            name = self.v_names[i].get().strip()
            texts = [v.get().strip() for v in self.v_rgb[i]]
            color = None
            if any(texts):
                color = UF.clean_color(texts) if all(t.isdigit() for t in texts) else None
                if color is None:
                    wrong.append(f"Box {i + 1}: enter R, G, and B values from 0 to 255, or leave all three "
                                 "empty")
            why = UF.name_problem(name) if name else None
            if why:
                wrong.append(f"Box {i + 1}: {why}")
            rows.append({"name": name, "color": color})
        return rows, wrong

    def _show_swatch(self, i):
        color = UF.clean_color([v.get().strip() for v in self.v_rgb[i]])
        self.swatches[i].configure(bg="#%02x%02x%02x" % tuple(color) if color else T.CARD)

    def save(self):
        s = self.char()
        if s is None:
            return
        rows, _ = self.rows()
        if s.get("ui_fixer_boxes") != rows:
            s["ui_fixer_boxes"] = rows
            self.app.save_settings()

    def say(self, text, color=None):
        self.status.configure(text=text, fg=color or T.MUTED)

    # ------------------------------------------------------------ the buttons

    def read(self):
        client = self.client()
        why = RD.logged_in(client)
        if why:
            return self.say(why + ".", T.RED)
        pid = client.pid

        def work():
            from .bundle import game as G
            try:
                with S.FixerGame(G.Game(pid)) as g:
                    self.q.put(("read", UF.read_game(S.FixerReader(g))))
            except Exception as e:
                log.exception("UI Fixer: reading failed")
                self.q.put(("said", (f"Could not read the game: {e}", True)))
        self.say("Reading…")
        threading.Thread(target=work, name="ui fixer read", daemon=True).start()

    def fix(self):
        if self.running is not None:
            self.stopping.set()
            return self.say("Stopping after this step…")
        client = self.client()
        why = RD.logged_in(client) or RD.busy(self.app, "fixer")
        if why:
            return self.say(why + ".", T.RED)
        rows, wrong = self.rows()
        if wrong:
            return self.say(". ".join(wrong) + ".", T.RED)
        if not any(r["name"] for r in rows):
            return self.say("Enter a name for at least one box first, or select Read From Game.", T.RED)
        self.save()
        self.running, self.stopping = client, threading.Event()
        stop, pid = self.stopping, client.pid
        self.fix_button.configure(text="Stop")
        log.info("%s: UI Fixer: fixing the depository boxes", client.label())

        def progress(text):
            self.q.put(("said", (text, False)))

        def work():
            from .bundle import game as G
            try:
                with S.FixerGame(G.Game(pid)) as g:
                    g.begin_command()
                    inp = S.fixer_input(g, progress)
                    inp.notify, inp.stop = progress, stop.is_set
                    report = UF.fix(inp, rows, progress, stop.is_set)
            except S.Stop as e:
                log.warning("UI Fixer: %s", e)
                report = [(None, str(e))]
            except Exception as e:
                log.exception("UI Fixer stopped")
                report = [(None, str(e))]
            self.q.put(("done", report))
        self.say("Restoring names and colours… Do not move the mouse.")
        threading.Thread(target=work, name="ui fixer", daemon=True).start()

    def poll(self):
        try:
            self._poll()
        except Exception:
            log.exception("UI Fixer: the page's update failed")    # (logged; it keeps updating)
        finally:
            try:
                self.frame.after(POLL_MS, self.poll)
            except tk.TclError:
                pass                                 # (the app is closing)

    def _poll(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "said":
                    self.say(data[0], T.RED if data[1] else None)
                elif kind == "read":
                    names, shown = data
                    if not names and shown is None:
                        self.say("Open the Item Depository List or a depository box’s Settings window first.", T.RED)
                        continue
                    rows, note = UF.merge_read(self.rows()[0], names, shown)
                    self.show(rows)
                    self.save()
                    self.say(note[:1].upper() + note[1:] + ".", T.GREEN)
                elif kind == "done":
                    client, self.running = self.running, None
                    self.fix_button.configure(text="Fix Names and Colours")
                    text, failed = UF.summary(data)
                    self.say(text, T.RED if failed else T.GREEN)
                    # (what went wrong and how to fix it, over the game: each box's reason, and the
                    # run's own stop; none when you stopped it)
                    reasons = [why if i is None else (f"Box {i + 1}", why) for i, why in data
                               if why and not why.endswith("fixed") and why != "already right"
                               and why != "stopped" and S.STOPPED_TEXT not in why]
                    if reasons and getattr(self.app, "problems", None) is not None:
                        self.app.problems.show("fixer", client, reasons)
        except queue.Empty:
            pass

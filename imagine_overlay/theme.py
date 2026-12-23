"""The app window's look: a dark theme with a purple accent, cards with thin borders, pills."""
import tkinter as tk
from tkinter import font as tkfont, ttk

from . import i18n

BG = "#0e0e13"          # window
SIDEBAR = "#131319"
CARD = "#17171f"
CARD_HI = "#1e1e28"     # hovered list rows, fields
BORDER = "#2a2a36"
TEXT = "#ececf2"
MUTED = "#9b9bab"
FAINT = "#6b6b7a"
ACCENT = "#6d3fe0"      # buttons, selection
ACCENT_HI = "#8152f0"
ACCENT_SOFT = "#251c3d" # selected sidebar row
PINK = "#e0457b"
GREEN = "#28c76f"
RED = "#e2473c"
DISCORD = "#5865f2"     # Discord's blurple: "Found issues?" and the Discord button
DISCORD_HI = "#7983f5"

FONT = ("Segoe UI", 9)
FONT_BOLD = ("Segoe UI Semibold", 9)
FONT_SMALL = ("Segoe UI", 8)
FONT_HEAD = ("Segoe UI Semibold", 10)
FONT_TITLE = ("Segoe UI Semibold", 15)
FONT_LABEL = ("Segoe UI Semibold", 8)


def mix(a, b, share):
    """Colour `a` moved `share` (0 to 1) of the way to `b` (both "#rrggbb"; a colour by name can't
    be faded: the nearer of the two)."""
    try:
        x = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
        y = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    except (TypeError, ValueError):
        return b if share >= 0.5 else a
    return "#%02x%02x%02x" % tuple(round(p + (q - p) * share) for p, q in zip(x, y))


class Font(tkfont.Font):
    """A Tk font that remembers its metrics and text widths (each is a call into Tk, and the
    overlays ask for them many times a second). A font is never changed once made."""

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self._metrics, self._widths = {}, {}

    def metrics(self, *options, **kw):
        key = (options, tuple(sorted(kw.items())))
        if key not in self._metrics:
            self._metrics[key] = super().metrics(*options, **kw)
        return self._metrics[key]

    def measure(self, text, displayof=None):
        if displayof is not None:
            return super().measure(text, displayof)
        width = self._widths.get(text)
        if width is None:
            if len(self._widths) > 2000:          # timers and names come and go
                self._widths.clear()
            width = self._widths[text] = super().measure(text)
        return width


class ReusingCanvas(tk.Canvas):
    """A canvas for drawings that are redrawn many times a second (the overlays).

    Tk keeps about 80 bytes of every canvas item it ever deletes, so a drawing made anew with
    delete("all") ten times a second grows the program by megabytes an hour. Here, delete("all")
    starts a new drawing, and each create_*() takes an item an earlier drawing made of the same kind
    with the same options, only changing its coordinates and options. Which one doesn't matter, so
    a line that blinks leaves everything under it as it is (they were matched by their place in the
    drawing until 1.22.0: a blinking buff or durability warning made all that followed it anew,
    tens of thousands of items an hour). Items the new drawing doesn't need are hidden by finish(),
    and kept for later: none is ever deleted. Drawing outside delete("all") ... finish() works as
    usual, but for the parts with one of REUSED_TAGS (the previews' moving parts): delete(tag) puts
    them away, and what is drawn with that tag next takes them again, on top like a new item."""

    REUSED_TAGS = ("dyn", "cursor", "mock")

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self._pool = {}            # {(kind, option signature): [item id]}, in the order made
        self._taken = {}           # {the same: how many of them the drawing in progress uses}
        self._now, self._order = [], []    # the items of this drawing, and of the last one, in order
        self._hidden = set()       # those of the pool that are hidden
        self._drawing = False
        self._tagged = {}          # {tag: [(signature, item id)]} shown now
        self._spare = {}           # {signature: [item id]} put away by delete(tag)

    def delete(self, *args):
        if args == ("all",):
            self.finish()
            self._taken, self._now, self._drawing = {}, [], True
            return
        if len(args) == 1 and args[0] in self.REUSED_TAGS:
            for signature, item in self._tagged.pop(args[0], ()):
                self.itemconfigure(item, state="hidden", tags="")
                self._spare.setdefault(signature, []).append(item)
            return
        super().delete(*args)

    @staticmethod
    def _signature(kind, kw):
        # None options are left out by tkinter, so they are part of the signature: an option
        # given before and None now must not keep its old value.
        return kind, tuple(sorted((k, v is None) for k, v in kw.items()))

    def _create(self, kind, args, kw):
        if not self._drawing:
            return self._create_tagged(kind, args, kw)
        signature = self._signature(kind, kw)
        made = self._pool.setdefault(signature, [])
        n = self._taken.get(signature, 0)
        self._taken[signature] = n + 1
        if n < len(made):
            item = made[n]
            self.coords(item, *args)
            self.itemconfigure(item, state="normal", **kw)
            self._hidden -= {item}
        else:
            item = super()._create(kind, args, kw)
            made.append(item)
        self._now.append(item)
        return item

    def _create_tagged(self, kind, args, kw):
        tag = kw.get("tags")
        if isinstance(tag, (tuple, list)) and len(tag) == 1:
            tag = tag[0]
        if not isinstance(tag, str) or tag not in self.REUSED_TAGS:
            return super()._create(kind, args, kw)
        signature = self._signature(kind, kw)
        spare = self._spare.get(signature)
        if spare:
            item = spare.pop()
            self.coords(item, *args)
            self.itemconfigure(item, state="normal", **kw)
            self.tag_raise(item)
        else:
            item = super()._create(kind, args, kw)
        self._tagged.setdefault(tag, []).append((signature, item))
        return item

    def finish(self):
        """End the drawing: hide the items it didn't use, and stack the rest in drawing order."""
        if not self._drawing:
            return
        self._drawing = False
        for signature, made in self._pool.items():
            for item in made[self._taken.get(signature, 0):]:
                if item not in self._hidden:
                    self.itemconfigure(item, state="hidden")
                    self._hidden.add(item)
        if self._now != self._order:
            for item in self._now:
                self.tag_raise(item)
            self._order = self._now


TICK_WRAP = 380      # (translated: a tick's text wraps at this width, setup())


def setup(root):
    root.configure(bg=BG)
    # The wheel over a drop-down or number box scrolls the page instead of changing the value.
    for cls in ("TCombobox", "TSpinbox"):
        root.unbind_class(cls, "<MouseWheel>")
    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(".", background=BG, foreground=TEXT, font=FONT, bordercolor=BORDER,
                lightcolor=BORDER, darkcolor=BORDER, troughcolor=CARD, focuscolor=ACCENT)
    s.configure("TFrame", background=BG)
    s.configure("Card.TFrame", background=CARD)
    s.configure("TLabel", background=BG, foreground=TEXT)
    for name, bg in (("Card", CARD), ("Side", SIDEBAR)):
        s.configure(f"{name}.TLabel", background=bg, foreground=TEXT)
        s.configure(f"{name}Muted.TLabel", background=bg, foreground=MUTED)
        s.configure(f"{name}Head.TLabel", background=bg, foreground=TEXT, font=FONT_HEAD)
        s.configure(f"{name}Small.TLabel", background=bg, foreground=FAINT, font=FONT_SMALL)
        s.configure(f"{name}.TCheckbutton", background=bg, foreground=TEXT, indicatorbackground=CARD_HI,
                    indicatorforeground="#ffffff", indicatormargin=(0, 0, 6, 0),
                    upperbordercolor=BORDER, lowerbordercolor=BORDER)
        s.map(f"{name}.TCheckbutton", background=[("active", bg)], foreground=[("disabled", FAINT)],
              indicatorbackground=[("disabled", bg), ("selected", ACCENT), ("pressed", ACCENT_HI)],
              upperbordercolor=[("selected", ACCENT)], lowerbordercolor=[("selected", ACCENT)])
        s.configure(f"{name}.TRadiobutton", background=bg, foreground=TEXT, indicatorbackground=CARD_HI,
                    indicatorforeground="#ffffff", indicatormargin=(0, 0, 6, 0),
                    upperbordercolor=BORDER, lowerbordercolor=BORDER)
        s.map(f"{name}.TRadiobutton", background=[("active", bg)], foreground=[("disabled", FAINT)],
              indicatorbackground=[("disabled", bg), ("selected", ACCENT), ("pressed", ACCENT_HI)],
              upperbordercolor=[("selected", ACCENT)], lowerbordercolor=[("selected", ACCENT)])
        if i18n.current() != i18n.DEFAULT:
            # A tick's text never wraps by itself; translated, often longer, it would widen its card past
            # the window. It wraps at this width instead (English stays on one line, as it was).
            for kind in ("TCheckbutton", "TRadiobutton"):
                s.configure(f"{name}.{kind}", wraplength=TICK_WRAP)
    s.configure("TEntry", fieldbackground=CARD_HI, foreground=TEXT, insertcolor=TEXT,
                bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER, padding=(6, 3))
    s.map("TEntry", bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)],
          foreground=[("disabled", FAINT)], fieldbackground=[("disabled", CARD)])
    s.configure("Wrong.TEntry", fieldbackground=CARD_HI, foreground=TEXT, insertcolor=TEXT,
                bordercolor=RED, lightcolor=RED, darkcolor=RED, padding=(6, 3))
    s.configure("Wrong.TSpinbox", bordercolor=RED, lightcolor=RED, darkcolor=RED)
    s.configure("Accent.TButton", background=ACCENT, foreground="#ffffff", font=FONT_BOLD,
                bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT, padding=(12, 5))
    s.map("Accent.TButton", background=[("active", ACCENT_HI), ("pressed", ACCENT)])
    s.configure("Discord.TButton", background=DISCORD, foreground="#ffffff", font=FONT_BOLD,
                bordercolor=DISCORD, lightcolor=DISCORD, darkcolor=DISCORD, padding=(12, 5))
    s.map("Discord.TButton", background=[("active", DISCORD_HI), ("pressed", DISCORD)])
    s.configure("Ghost.TButton", background=CARD, foreground=TEXT, bordercolor=BORDER,
                lightcolor=CARD, darkcolor=CARD, padding=(10, 4))
    s.map("Ghost.TButton", background=[("active", CARD_HI)], foreground=[("disabled", FAINT)])
    s.configure("Small.TButton", background=CARD, foreground=TEXT, bordercolor=BORDER,
                lightcolor=CARD, darkcolor=CARD, padding=(6, 1), font=FONT_SMALL, width=0)
    s.map("Small.TButton", background=[("active", CARD_HI)], foreground=[("disabled", FAINT)])
    s.configure("Pulse.Small.TButton", foreground="#ffffff")       # Check now, when an update is out
    s.map("Pulse.Small.TButton", background=[("active", ACCENT_HI)])
    s.configure("TCombobox", fieldbackground=CARD_HI, foreground=TEXT, background=CARD, arrowcolor=MUTED,
                bordercolor=BORDER, lightcolor=CARD_HI, darkcolor=CARD_HI, padding=(6, 2))
    s.map("TCombobox", fieldbackground=[("disabled", CARD), ("readonly", CARD_HI)],
          foreground=[("disabled", FAINT), ("readonly", TEXT)],
          selectbackground=[("readonly", CARD_HI)], selectforeground=[("readonly", TEXT)])
    root.option_add("*TCombobox*Listbox.background", CARD_HI)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
    root.option_add("*TCombobox*Listbox.font", FONT)
    s.configure("TSpinbox", fieldbackground=CARD_HI, foreground=TEXT, background=CARD, arrowcolor=MUTED,
                bordercolor=BORDER, lightcolor=CARD_HI, darkcolor=CARD_HI, arrowsize=10, padding=(4, 1))
    s.map("TSpinbox", fieldbackground=[("readonly", CARD_HI)], foreground=[("readonly", TEXT)],
          selectbackground=[("readonly", CARD_HI)], selectforeground=[("readonly", TEXT)])
    s.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=TEXT, rowheight=22,
                bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)
    s.map("Treeview", background=[("selected", ACCENT_SOFT)], foreground=[("selected", TEXT)])
    s.configure("Treeview.Heading", background=SIDEBAR, foreground=MUTED, font=FONT_LABEL,
                bordercolor=BORDER, lightcolor=SIDEBAR, darkcolor=SIDEBAR, relief="flat")
    s.map("Treeview.Heading", background=[("active", CARD_HI)])
    s.configure("Vertical.TScrollbar", background=CARD_HI, troughcolor=CARD, bordercolor=CARD,
                arrowcolor=MUTED, lightcolor=CARD_HI, darkcolor=CARD_HI)


def dark_title_bar(window):
    """Ask Windows (10 1809 and later) for a dark title bar on `window`."""
    import ctypes
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id()) or window.winfo_id()
        on = ctypes.c_int(1)
        for attribute in (20, 19):   # DWMWA_USE_IMMERSIVE_DARK_MODE, and its pre-20H1 number
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(on),
                                                         ctypes.sizeof(on)) == 0:
                # Windows 10 only repaints an existing title bar when the window is shown anew.
                window.withdraw()
                window.deiconify()
                break
    except Exception:
        pass    # an older Windows keeps its light title bar


def card(parent, **pack):
    """A panel with a thin border, like the cards in the screenshot."""
    frame = tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=BORDER, bd=0)
    if pack:
        frame.pack(**pack)
    return frame


def pill(parent, text, color=ACCENT_HI, bg=CARD):
    """A small rounded-looking tag with a coloured outline, like "Summoned" or "30% stats"."""
    return tk.Label(parent, text=text, bg=bg, fg=color, font=FONT_SMALL, padx=7, pady=1,
                    highlightthickness=1, highlightbackground=color, bd=0)


def set_enabled(widgets, on):
    """Grey out (`on` False) the widgets and everything in them, so they can't be used, or bring
    them back: what an "Enable ..." tick does to the options under it."""
    stack = list(widgets)
    while stack:
        w = stack.pop()
        stack.extend(w.winfo_children())
        try:
            if isinstance(w, ttk.Combobox):
                w.configure(state="readonly" if on else "disabled")
            elif isinstance(w, (ttk.Checkbutton, ttk.Button, ttk.Entry, ttk.Spinbox, ttk.Treeview)):
                w.state(["!disabled"] if on else ["disabled"])
            elif isinstance(w, tk.Label) and not w.cget("image"):
                if not hasattr(w, "live_fg"):
                    w.live_fg = w.cget("fg")
                w.configure(fg=w.live_fg if on else FAINT)
            w.greyed = not on
        except tk.TclError:
            pass


class Hint:
    """A small note by the pointer while it rests on `widget` (greyed out or not): `text`, or
    what text() gives (nothing: no note)."""

    DELAY_MS = 350

    def __init__(self, widget, text):
        self.widget, self.text = widget, text
        self.top, self.pending = None, None
        widget.bind("<Enter>", self._enter, add="+")
        widget.bind("<Leave>", self._leave, add="+")
        widget.bind("<ButtonPress>", self._leave, add="+")

    def _enter(self, _=None):
        self._cancel()
        self.pending = self.widget.after(self.DELAY_MS, self._show)

    def _cancel(self):
        if self.pending is not None:
            try:
                self.widget.after_cancel(self.pending)
            except tk.TclError:
                pass
            self.pending = None

    def _show(self):
        self.pending = None
        try:
            text = self.text() if callable(self.text) else self.text
        except Exception:
            text = None
        if not text:
            return
        top = self.top = tk.Toplevel(self.widget)
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        tk.Label(top, text=text, bg=CARD_HI, fg=TEXT, font=FONT_SMALL, wraplength=280, justify="left",
                 padx=8, pady=5, bd=1, relief="solid").pack()
        x, y = self.widget.winfo_pointerxy()
        top.geometry(f"+{x + 14}+{y + 16}")

    def _leave(self, _=None):
        self._cancel()
        if self.top is not None:
            try:
                self.top.destroy()
            except tk.TclError:
                pass
            self.top = None


_GUARDS = []        # [(widget, why)]: the buttons greyed out while why() gives a reason


def guard(widget, why):
    """Grey `widget` (a ttk button or tick) out while why() says why it can't be used yet, and
    show that reason when the pointer rests on it (update_guards keeps it current)."""
    Hint(widget, why)
    _GUARDS.append((widget, why))
    _apply_guard(widget, why)


def _apply_guard(widget, why):
    try:
        reason = why()
    except Exception:
        reason = None
    unchanged = hasattr(widget, "guarded") and widget.guarded == reason
    if unchanged and (reason is None) != widget.instate(["disabled"]):
        return                     # (the widget is left alone, so a click on it isn't disturbed)
    widget.state(["disabled"] if reason else ["!disabled"])
    widget.guarded = reason


def update_guards():
    """Every guarded widget greyed out or not, as its reason says now; gone ones forgotten."""
    for item in list(_GUARDS):
        widget, why = item
        try:
            if not widget.winfo_exists():
                raise tk.TclError
            _apply_guard(widget, why)
        except tk.TclError:
            _GUARDS.remove(item)


def label(parent, text="", bg=CARD, fg=TEXT, font=FONT, **kw):
    return tk.Label(parent, text=text, bg=bg, fg=fg, font=font, bd=0, **kw)


START_WRAP = 200   # a page's paragraph wraps at this width until it's laid out (then: its width)


def _on_page(widget):
    """Whether `widget` is on a page as wide as its window (scrolled() without max_height)."""
    while widget is not None:
        if getattr(widget, "fills_width", False):
            return True
        widget = getattr(widget, "master", None)
    return False


def paragraph(parent, text="", bg=CARD, fg=MUTED, font=FONT, **kw):
    """A label whose text wraps to the width it is given, however wide its card turns out.

    On a page (scrolled(), as wide as its window) it starts wrapped at START_WRAP: unwrapped,
    its one long line made the page's columns wide, and each re-wrap narrowed them only a
    little, so the window was laid out about 180 times at start (12 s). It ends at the same
    width either way. In a window that takes the size of its content, it starts as before."""
    if "wraplength" not in kw and _on_page(parent):
        kw["wraplength"] = START_WRAP
    lbl = tk.Label(parent, text=text, bg=bg, fg=fg, font=font, bd=0, justify="left", anchor="w", **kw)
    lbl.bind("<Configure>", lambda e: lbl.configure(wraplength=max(50, e.width - 4)))
    return lbl


# Widgets that scroll themselves with the wheel; a scrolled page under them doesn't move too.
SCROLLS_ITSELF = {"Treeview", "Listbox", "Text"}


def scrolled(parent, bg=BG, max_height=None):
    """(outer, inner): a frame that scrolls up and down when `inner` is taller than `outer`, with
    the mouse wheel too. The scrollbar only shows when there is something to scroll.

    With `max_height`, the frame instead takes the size of what is in it, up to that height, and
    scrolls beyond it (for small windows that grow with their content)."""
    outer = tk.Frame(parent, bg=bg)
    canvas = tk.Canvas(outer, bg=bg, highlightthickness=0, bd=0)
    bar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=bar.set)
    canvas.pack(side="left", fill="both", expand=True)
    inner = tk.Frame(canvas, bg=bg)
    window = canvas.create_window((0, 0), window=inner, anchor="nw")

    def keep_width():
        # Tk leaves a page taller than its window as wide as its content asks (the item's width set,
        # but not applied): its right side was cut off. Placing it again (where it is), once Tk is
        # done laying it out, applies it.
        if max_height is None and not getattr(canvas, "width_due", False):
            canvas.width_due = True
            canvas.after_idle(apply_width)

    def apply_width():
        canvas.width_due = False
        try:
            width = canvas.winfo_width()
            if width > 1 and inner.winfo_width() != width:
                canvas.coords(window, 0, 0)
        except tk.TclError:
            pass                            # (closed meanwhile)

    def fit(_=None):
        if not bar.winfo_exists():          # its window is closing
            return
        keep_width()
        canvas.configure(scrollregion=(0, 0, inner.winfo_reqwidth(), inner.winfo_reqheight()))
        if max_height is not None:
            canvas.configure(width=inner.winfo_reqwidth(), height=min(inner.winfo_reqheight(), max_height))
            if inner.winfo_reqheight() > max_height:
                if not bar.winfo_ismapped():
                    bar.pack(side="right", fill="y")
            elif bar.winfo_ismapped():
                bar.pack_forget()
                canvas.yview_moveto(0)
            return
        if inner.winfo_reqheight() > canvas.winfo_height() > 1:
            if not bar.winfo_ismapped():
                bar.pack(side="right", fill="y")
        elif bar.winfo_ismapped():
            bar.pack_forget()
            canvas.yview_moveto(0)

    inner.bind("<Configure>", fit)
    outer.fit = fit                          # for content that changes its own height
    # Shown again (another tab or character before): its content may have changed meanwhile,
    # when the sizes it is checked against weren't real yet.
    outer.bind("<Map>", lambda e: (outer.after_idle(fit), keep_width()))
    if max_height is None:
        inner.fills_width = True             # (as wide as its window: paragraph() starts wrapped)
        canvas.bind("<Configure>", lambda e: (canvas.itemconfigure(window, width=e.width), fit(), keep_width()))
    def wheel(e):
        # A list or text box under the cursor scrolls itself; the page stays where it is.
        w = e.widget
        while isinstance(w, tk.Misc) and w is not canvas:
            if w.winfo_class() in SCROLLS_ITSELF:
                return
            w = w.master
        if bar.winfo_exists() and bar.winfo_ismapped():
            canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")
    outer.bind("<Enter>", lambda e: outer.bind_all("<MouseWheel>", wheel))
    outer.bind("<Leave>", lambda e: outer.unbind_all("<MouseWheel>"))
    return outer, inner


WRONG_MS = 1500                 # how long a refused value's box stays framed red


def show_wrong(field, ms=WRONG_MS):
    """A value typed into `field` (a ttk.Entry) wasn't taken (it went back to what it was): its
    frame red for a moment, so it doesn't look as if it was saved."""
    try:
        before = field.cget("style")
        field.configure(style=f"Wrong.{field.winfo_class()}")      # (TEntry, TSpinbox)
        field.after(ms, lambda: field.winfo_exists() and field.configure(style=before))
    except tk.TclError:
        pass

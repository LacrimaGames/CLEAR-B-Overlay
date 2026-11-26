"""The app window's look: a dark theme with a purple accent, cards with thin borders, pills."""
import tkinter as tk
from tkinter import ttk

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
ORANGE = "#e39b2d"
RED = "#e2473c"

FONT = ("Segoe UI", 9)
FONT_BOLD = ("Segoe UI Semibold", 9)
FONT_SMALL = ("Segoe UI", 8)
FONT_HEAD = ("Segoe UI Semibold", 10)
FONT_TITLE = ("Segoe UI Semibold", 15)
FONT_LABEL = ("Segoe UI Semibold", 8)


def setup(root):
    root.configure(bg=BG)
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
        s.map(f"{name}.TCheckbutton", background=[("active", bg)],
              indicatorbackground=[("selected", ACCENT), ("pressed", ACCENT_HI)],
              upperbordercolor=[("selected", ACCENT)], lowerbordercolor=[("selected", ACCENT)])
    s.configure("TEntry", fieldbackground=CARD_HI, foreground=TEXT, insertcolor=TEXT,
                bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER, padding=(6, 3))
    s.map("TEntry", bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)])
    s.configure("Accent.TButton", background=ACCENT, foreground="#ffffff", font=FONT_BOLD,
                bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT, padding=(12, 5))
    s.map("Accent.TButton", background=[("active", ACCENT_HI), ("pressed", ACCENT)])
    s.configure("Ghost.TButton", background=CARD, foreground=TEXT, bordercolor=BORDER,
                lightcolor=CARD, darkcolor=CARD, padding=(10, 4))
    s.map("Ghost.TButton", background=[("active", CARD_HI)])
    s.configure("Small.TButton", background=CARD, foreground=TEXT, bordercolor=BORDER,
                lightcolor=CARD, darkcolor=CARD, padding=(6, 1), font=FONT_SMALL, width=0)
    s.map("Small.TButton", background=[("active", CARD_HI)])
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


def label(parent, text="", bg=CARD, fg=TEXT, font=FONT, **kw):
    return tk.Label(parent, text=text, bg=bg, fg=fg, font=font, bd=0, **kw)


def paragraph(parent, text="", bg=CARD, fg=MUTED, font=FONT, **kw):
    """A label whose text wraps to the width it is given, however wide its card turns out."""
    lbl = tk.Label(parent, text=text, bg=bg, fg=fg, font=font, bd=0, justify="left", anchor="w", **kw)
    lbl.bind("<Configure>", lambda e: lbl.configure(wraplength=max(50, e.width - 4)))
    return lbl

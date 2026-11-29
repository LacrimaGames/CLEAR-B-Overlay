"""Pop-up windows in the Dashboard theme's colours (Settings tab: Dashboard theme).

The app's windows are built in its own palette (theme.py). dress(window, app) turns a pop-up
(the buff and class pickers, quick settings, Learn a recipe, the mixing bar, the repair-kit and
follow questions, the update, feedback and debug-dump windows) into the theme's: every colour
of the app's palette becomes the theme's counterpart, buttons, boxes and lists get a copy of
their style in the theme's colours, and headings its font. What a colour means stays (green, red,
the inventory picture's game colours), like on the overlays (overlays/look.py).

Widgets a pop-up adds later are dressed as they appear (Tk's <Map>, which every widget in a
window passes to the window). With the Clean CLEAR-B theme, the app's own palette, nothing
changes. Windows' own message boxes can't be dressed.
"""
import tkinter as tk
from tkinter import ttk

from . import theme as T

OPTIONS = ("background", "foreground", "activebackground", "activeforeground", "highlightbackground",
           "highlightcolor", "selectbackground", "selectforeground", "insertbackground",
           "disabledforeground", "troughcolor", "readonlybackground")
STYLE_COLORS = ("background", "foreground", "fieldbackground", "bordercolor", "lightcolor", "darkcolor",
                "troughcolor", "arrowcolor", "focuscolor", "indicatorbackground", "indicatorforeground",
                "upperbordercolor", "lowerbordercolor", "selectbackground", "selectforeground", "insertcolor")
HEAD_FONTS = {T.FONT_HEAD, T.FONT_TITLE}
_made = set()                      # themed ttk styles made so far


def _mix(a, b, share):
    x = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    y = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(p + (q - p) * share) for p, q in zip(x, y))


def _light(color):
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return 0.299 * r + 0.587 * g + 0.114 * b > 150


def current(app):
    """The Dashboard theme set (a dashboard.Theme), or None for the app's own palette."""
    from . import dashboard as DB          # (dashboard imports half the app)
    key = (getattr(app, "settings", None) or {}).get("dashboard_theme", DB.DEFAULT_THEME)
    theme = DB.THEMES.get(key)
    return None if theme is None or theme.style == "clean" else theme


def palette(theme):
    """{app colour: the theme's}, and the text colour on its accent."""
    pal = {T.BG: theme.bg, T.SIDEBAR: theme.banner, T.CARD: theme.panel,
           T.CARD_HI: _mix(theme.panel, theme.text, 0.08), T.BORDER: theme.line, T.TEXT: theme.text,
           T.MUTED: theme.muted, T.FAINT: _mix(theme.muted, theme.panel, 0.35), T.ACCENT: theme.accent,
           T.ACCENT_HI: _mix(theme.accent, "#ffffff", 0.2), T.ACCENT_SOFT: theme.pill}
    return {k.lower(): v for k, v in pal.items()}, (theme.bg if _light(theme.accent) else "#ffffff")


def _swap(value, pal):
    return pal.get(str(value).lower(), value) if isinstance(value, str) else value


def _style(style, cls, theme, pal, on_accent):
    """The theme's copy of ttk style `style` (a widget of class `cls`)."""
    name = f"{theme.style}.{style}"
    if name in _made:
        return name
    s = ttk.Style()
    chain = [".", cls] + ([style] if style != cls else [])
    options, maps = {}, {}
    for base in chain:
        options.update({k: v for k, v in (s.configure(base) or {}).items() if k in STYLE_COLORS})
        maps.update({k: v for k, v in (s.map(base) or {}).items() if k in STYLE_COLORS})
    options = {k: _swap(v, pal) for k, v in options.items()}
    if style.startswith("Accent."):
        options["foreground"] = on_accent
    s.configure(name, **options)
    if maps:
        s.map(name, **{k: [(*spec[:-1], _swap(spec[-1], pal)) for spec in v] for k, v in maps.items()})
    if cls == "TScrollbar":      # Tk's own light grey while there's nothing to scroll, or hovered
        s.map(name, background=[("disabled", pal[T.CARD.lower()]), ("active", pal[T.BORDER.lower()])],
              arrowcolor=[("disabled", pal[T.FAINT.lower()])])
    _made.add(name)
    return name


def _font(widget, theme):
    try:
        font = widget.cget("font")
    except tk.TclError:
        return
    for head in HEAD_FONTS:
        if str(font) in (str(head), " ".join(f"{{{p}}}" if " " in str(p) else str(p) for p in head)):
            widget.configure(font=(theme.head_font, head[1]))
            return


def _recolor(widget, theme, pal, on_accent):
    try:
        if not widget.winfo_exists() or getattr(widget, "_dressed", None) == theme.style:
            return
        if isinstance(widget, ttk.Widget):
            cls = widget.winfo_class()
            style = str(widget.cget("style") or "")
            if not style:                  # its class's style; a scroll bar's says which way it goes
                style = f"{str(widget.cget('orient')).capitalize()}.{cls}" if cls == "TScrollbar" else cls
            if not style.startswith(theme.style + "."):
                widget.configure(style=_style(style, cls, theme, pal, on_accent))
            if cls == "Treeview":
                for tag in widget.tk.splitlist(widget.tk.call(widget, "tag", "names")):
                    for opt in ("foreground", "background"):
                        value = widget.tag_configure(tag, opt)
                        if value and str(value).lower() in pal:
                            widget.tag_configure(tag, **{opt: pal[str(value).lower()]})
        else:
            for opt in OPTIONS:
                try:
                    value = str(widget.cget(opt)).lower()
                except tk.TclError:
                    continue
                if value in pal:
                    widget.configure(**{opt: pal[value]})
            _font(widget, theme)
            if isinstance(widget, tk.Canvas):
                for item in widget.find_all():
                    for opt in ("fill", "outline"):
                        try:
                            value = str(widget.itemcget(item, opt)).lower()
                        except tk.TclError:
                            continue
                        if value in pal:
                            widget.itemconfigure(item, **{opt: pal[value]})
        widget._dressed = theme.style
    except tk.TclError:
        pass                              # closed meanwhile


def dress(window, app):
    """`window` (a pop-up's Toplevel) and everything in it, in the Dashboard theme's colours,
    now and as widgets are added."""
    theme = current(app)
    if theme is None:
        return
    pal, on_accent = palette(theme)

    def walk(w):
        _recolor(w, theme, pal, on_accent)
        for child in w.winfo_children():
            walk(child)

    walk(window)
    window._palette = pal
    window.bind("<Map>", lambda e: _recolor(e.widget, theme, pal, on_accent) if isinstance(e.widget, tk.Misc) else None,
                add="+")


def color(widget, value):
    """`value` (an app colour) as the pop-up `widget` sits in shows it."""
    try:
        pal = getattr(widget.winfo_toplevel(), "_palette", None)
    except tk.TclError:
        return value
    return pal.get(str(value).lower(), value) if pal else value

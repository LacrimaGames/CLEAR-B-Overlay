"""Edit group (Teleporter tab): a teleport group's name, its icon (none, one of the built-in ones,
or a picture of your own: Add image or Screenshot, like a place's) and its layout (horizontal:
one row; vertical: one column). Save keeps it; the group's bar over the game shows it at its
next draw."""
import tkinter as tk
from tkinter import ttk

from .. import popups, theme as T
from . import groups as GR
from . import own_pictures as OWN

PREVIEW = 22                     # the built-in icons' pictures in this window, in pixels


class GroupEditor:
    def __init__(self, page, s, gid):
        self.page, self.s, self.gid = page, s, gid
        g = GR.find(s, gid)
        app = page.app
        win = self.win = tk.Toplevel(app.root)
        win.title("Edit group")
        win.configure(bg=T.CARD)
        win.resizable(False, False)
        win.attributes("-topmost", True)
        T.dark_title_bar(win)
        body = tk.Frame(win, bg=T.CARD, padx=16, pady=12)
        body.pack(fill="both", expand=True)

        T.label(body, "Name", font=T.FONT_BOLD).grid(row=0, column=0, sticky="w")
        self.v_name = tk.StringVar(value=g["name"])
        name = tk.Entry(body, textvariable=self.v_name, bg=T.CARD_HI, fg=T.TEXT, insertbackground=T.TEXT,
                        relief="flat", font=T.FONT, highlightthickness=1, highlightbackground=T.BORDER,
                        highlightcolor=T.ACCENT, width=28)
        name.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(2, 0), ipady=3)
        T.label(body, "Shown in the bar header instead of TELEPORT, along with the group icon if one is set.",
                fg=T.FAINT, font=T.FONT_SMALL).grid(row=2, column=0, columnspan=2, sticky="w")

        T.label(body, "Icon", font=T.FONT_BOLD).grid(row=3, column=0, sticky="w", pady=(10, 0))
        self.v_icon = tk.StringVar(value="picture" if g["picture"] else (g["symbol"] or "none"))
        icons = tk.Frame(body, bg=T.CARD)
        icons.grid(row=4, column=0, columnspan=2, sticky="w", pady=(2, 0))
        ttk.Radiobutton(icons, text="None", value="none", variable=self.v_icon, style="Card.TRadiobutton").grid(
            row=0, column=0, sticky="w", padx=(0, 10))
        for i, symbol in enumerate(GR.SYMBOLS):
            cell = tk.Frame(icons, bg=T.CARD)
            cell.grid(row=0, column=i + 1, padx=(0, 8))
            c = tk.Canvas(cell, width=PREVIEW, height=PREVIEW, bg=T.CARD, highlightthickness=0)
            GR.draw_symbol(c, symbol, 1, 1, PREVIEW - 2, T.TEXT, hole=T.CARD)
            c.pack(side="left")
            c.bind("<Button-1>", lambda e, v=symbol: self.v_icon.set(v))
            ttk.Radiobutton(cell, value=symbol, variable=self.v_icon, style="Card.TRadiobutton").pack(side="left")
        own = tk.Frame(body, bg=T.CARD)
        own.grid(row=5, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Radiobutton(own, text="My own picture", value="picture", variable=self.v_icon,
                        style="Card.TRadiobutton").pack(side="left")
        ttk.Button(own, text="Add image", style="Small.TButton", command=self.add_image).pack(side="left", padx=(10, 0))
        ttk.Button(own, text="Screenshot", style="Small.TButton", command=self.screenshot).pack(side="left", padx=(6, 0))
        self.picture_note = T.label(body, "", fg=T.FAINT, font=T.FONT_SMALL)
        self.picture_note.grid(row=6, column=0, columnspan=2, sticky="w")
        self.show_picture_note()

        T.label(body, "Layout", font=T.FONT_BOLD).grid(row=7, column=0, sticky="w", pady=(10, 0))
        self.v_layout = tk.StringVar(value=g["layout"])
        layout = tk.Frame(body, bg=T.CARD)
        layout.grid(row=8, column=0, columnspan=2, sticky="w", pady=(2, 0))
        for value, text in (("horizontal", "Horizontal (one row)"), ("vertical", "Vertical (one column)")):
            ttk.Radiobutton(layout, text=text, value=value, variable=self.v_layout,
                            style="Card.TRadiobutton").pack(side="left", padx=(0, 12))

        self.error = T.label(body, "", fg=T.RED, font=T.FONT_SMALL)
        self.error.grid(row=9, column=0, columnspan=2, sticky="w", pady=(8, 0))
        buttons = tk.Frame(body, bg=T.CARD)
        buttons.grid(row=10, column=0, columnspan=2, sticky="e", pady=(6, 0))
        ttk.Button(buttons, text="Cancel", style="Ghost.TButton", command=self.close).pack(side="right")
        ttk.Button(buttons, text="Save", style="Accent.TButton", command=self.save).pack(side="right", padx=(0, 6))
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda e: self.close())
        win.bind("<Return>", lambda e: self.save())
        popups.dress(win, app)
        win.update_idletasks()
        x = page.frame.winfo_rootx() + max(0, (page.frame.winfo_width() - win.winfo_reqwidth()) // 2)
        y = page.frame.winfo_rooty() + 60
        win.geometry(f"+{x}+{y}")
        name.focus_set()

    def has_picture(self):
        return OWN.existing(GR.picture_place(self.gid)) is not None

    def show_picture_note(self):
        self.picture_note.configure(text="Your picture is set." if self.has_picture() else
                                    "No image selected. Choose Add Image (PNG or GIF) or Screenshot.")

    def add_image(self):
        self.page.add_image(GR.picture_place(self.gid), name=self.v_name.get().strip() or "this group")

    def screenshot(self):
        self.page.take_screenshot(GR.picture_place(self.gid), name=self.v_name.get().strip() or "this group")

    def picture_came(self):
        """A picture of its own arrived (Add image or Screenshot): it's the icon now."""
        try:
            self.v_icon.set("picture")
            self.show_picture_note()
        except tk.TclError:
            pass

    def save(self):
        g = GR.find(self.s, self.gid)
        if g is None:
            return self.close()
        icon = self.v_icon.get()
        name = self.v_name.get().strip()[:GR.MOST_NAME]
        if icon == "picture" and not self.has_picture():
            self.error.configure(text=("Add an image first using Add Image or Screenshot, or select a different "
                                       "icon."))
            return
        if not name and icon == "none":
            self.error.configure(text="Enter a group name or select an icon.")
            return
        g.update(name=name, symbol=icon if icon in GR.SYMBOLS else "", picture=icon == "picture",
                 layout=self.v_layout.get() if self.v_layout.get() in GR.LAYOUTS else "horizontal")
        self.page.app.save_settings()
        self.page.fill_chosen(self.s)
        self.close()

    def close(self):
        if self.page.editor is self:
            self.page.editor = None
        try:
            self.win.destroy()
        except tk.TclError:
            pass

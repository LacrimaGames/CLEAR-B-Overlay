"""Send suggestions or feedback (Settings tab): a small window asks whether the user has GitHub,
and opens either a new GitHub issue (filled in) or Lacrima's Discord profile.

Nothing is sent by the app: it opens pages in the browser (or the Discord app) for the user.
Discord has no link that opens a chat with someone directly: its profile link (by user ID)
shows "Message", which works when the two share a server or are friends. So the username is
With Discord installed, the profile opens in it (a discord: link); without, on discord.com in
the browser.
"""
import os
import re
import tkinter as tk
import urllib.parse
import webbrowser
from tkinter import ttk

from . import REPO, __version__
from . import popups, theme as T

DISCORD_NAME = ".lacrima"
DISCORD_ID = "319877841883889672"     # Lacrima's Discord user ID: the button opens this profile


def suggestion_url():
    """A new GitHub issue for a suggestion, with the layout filled in."""
    body = ("**Suggestion or feedback**\n\n(Write it here: what you'd like, or what you think.)\n\n"
            f"**Version:** {__version__}\n\n_Everything in this issue is public._\n")
    return (f"https://github.com/{REPO}/issues/new?"
            + urllib.parse.urlencode({"title": "Suggestion: ", "body": body, "labels": "enhancement"},
                                     quote_via=urllib.parse.quote))


def problem_url():
    """A new GitHub issue for a problem, with its layout filled in (no debug dump: that is
    "Create debug dump and send it")."""
    import platform
    body = ("**What went wrong**\n\n(What you did, what you expected, and what happened instead.)\n\n"
            f"**Version:** {__version__}  \n**Windows:** {platform.platform()}\n\n"
            "_A debug dump helps a lot: Settings tab, Create debug dump and send it._  \n"
            "_Everything in this issue is public._\n")
    return (f"https://github.com/{REPO}/issues/new?"
            + urllib.parse.urlencode({"title": "Problem: ", "body": body, "labels": "bug"},
                                     quote_via=urllib.parse.quote))


def discord_installed():
    """Whether the Discord app is installed: it registers discord: links, and the program they
    open is there (not left behind by an uninstall)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"discord\shell\open\command") as key:
            command = winreg.QueryValueEx(key, "")[0]
    except Exception:
        return False
    m = re.match(r'\s*"([^"]+)"|\s*(\S+)', command or "")
    program = m and (m.group(1) or m.group(2))
    return bool(program) and os.path.isfile(os.path.expandvars(program))


def discord_url(installed=None):
    """Lacrima's profile: in the Discord app if it is installed, else on discord.com."""
    if installed is None:
        installed = discord_installed()
    if installed:
        return f"discord://-/users/{DISCORD_ID}" if DISCORD_ID else "discord://-/channels/@me"
    return f"https://discord.com/users/{DISCORD_ID}" if DISCORD_ID else "https://discord.com/app"


def open_link(url):
    """Open `url` the way Windows does (a discord: link in the Discord app). True if it opened."""
    try:
        os.startfile(url)
        return True
    except OSError:
        return bool(webbrowser.open(url))


class FeedbackWindow:
    def __init__(self, app, opened=open_link):
        self.app, self.opened = app, opened
        self.top = tk.Toplevel(app.root, bg=T.BG)
        self.top.title("Send suggestions or feedback")
        self.top.resizable(False, False)
        self.top.transient(app.root)
        self.top.protocol("WM_DELETE_WINDOW", self.close)        # the X
        self.top.bind("<Escape>", lambda e: self.close())
        T.dark_title_bar(self.top)
        body = tk.Frame(self.top, bg=T.BG, padx=20, pady=16)
        body.pack(fill="both", expand=True)
        T.label(body, "Do you have GitHub?", bg=T.BG, font=T.FONT_TITLE).pack(anchor="w")
        T.paragraph(body, "With a GitHub account, post it on the project's GitHub page: a new issue opens "
                          "with the layout filled in (everything there is public). Without one, write to "
                          "Lacrima on Discord.", bg=T.BG).pack(fill="x", pady=(6, 14))
        row = tk.Frame(body, bg=T.BG)
        row.pack(fill="x")
        ttk.Button(row, text="Report on GitHub", style="Accent.TButton", command=self.github).pack(side="left")
        ttk.Button(row, text="Contact Lacrima directly on Discord", style="Discord.TButton",
                   command=self.discord).pack(side="left", padx=8)
        ttk.Button(row, text="Cancel", style="Ghost.TButton", command=self.close).pack(side="right")
        self.top.update_idletasks()
        x = app.root.winfo_rootx() + (app.root.winfo_width() - self.top.winfo_width()) // 2
        y = app.root.winfo_rooty() + (app.root.winfo_height() - self.top.winfo_height()) // 3
        self.top.geometry(f"+{max(0, x)}+{max(0, y)}")
        popups.dress(self.top, app)
        self.top.lift()
        self.top.focus_force()

    def github(self):
        self.opened(suggestion_url())
        self.close()

    def discord(self):
        """Lacrima's profile (Message is there)."""
        url = discord_url()
        if self.opened(url) is False and url.startswith("discord:"):    # the app didn't open: the web
            self.opened(discord_url(installed=False))
        self.close()

    def close(self):
        if self.top.winfo_exists():
            self.top.destroy()
        self.app.feedback_window = None

"""Debug reports: one zip a user can send in when something is wrong or missing.

"Create debug report" (Settings tab; debug_wizard.py) and the offer made when the app stops with an
error write CLEAR-B-Overlay-debug-<date>-<time>.zip to the Desktop. It holds:

  problem.txt    the user's description of the problem, and which character it is about
  report.txt     the version, Windows, IMAGINATION, and a snapshot of what the app sees right
                 now in each open client: every effect on you, your partner, party members and
                 the target (ID and name), whether it is watched, and why it shows or not
  overlay.log*   the logs (detailed while the debug log was being made)
  settings.json  the settings (watched buffs, classes, overlay options)

Nothing is sent anywhere: the user sends the zip themselves (on Discord, or attached to a GitHub
issue, which is public). So it is anonymized: every character name (the user's, from the settings
and the logs, and party members') becomes "Character 1", "Party member 1"..., the same in every
file, so it still reads as a whole; entity numbers become "E1"...; macca amounts and the Windows
user name are taken out. It is checked for any name left before it is saved.
"""
import ctypes
import datetime
import io
import logging
import os
import re
import sys
import json
import traceback
import urllib.parse
import webbrowser
import zipfile

from .winutil import system_name
from . import APP_NAME, __version__
from .storage import DATA_DIR

log = logging.getLogger("debug")
LOG_NAMES = ("overlay.log", "overlay.log.1", "overlay.log.2")
CRASH_NAMES = ("crash.log", "crash.log.1")      # (crashes.py: this run, the run before)
USER_PATH = re.compile(r"(?i)([\\/](?:Users|Documents and Settings)[\\/]+)[^\\/\"'\s:*?<>|]+")


def scrub(text):
    """`text` with the Windows user name taken out of every path in it."""
    text = USER_PATH.sub(r"\1<user>", text)
    for name in {os.environ.get("USERNAME", ""), os.path.basename(os.path.expanduser("~"))}:
        if len(name) >= 3:
            text = re.sub(rf"(?i)(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", "<user>", text)
    return text


# Log lines that start with a character's name: "... INFO    buffs.overlay: Name: ..."
NAMED_LINE = re.compile(r"(?m)^[\d-]+ [\d:,]+ +[A-Z]+ +(?:overlay\.app|buffs\.overlay|portrait): ([^\s:]{2,24}): ")
ENTITY = re.compile(r"(?<![A-Za-z0-9])(entity )(\d+)")
MACCA = re.compile(r"(?<![A-Za-z0-9])\d[\d,.]*( macca)")
ISSUE_BODY_MOST = 3000           # characters of the description put in a GitHub issue link


class NameLeft(Exception):
    """A name is still in the anonymized report: it is not saved."""


class Anonymizer:
    """Names to aliases, the same in every file of one report."""

    def __init__(self, own, others=()):
        self.aliases = {}
        for name in own:
            if self._usable(name) and name not in self.aliases:
                self.aliases[name] = f"Character {sum(a.startswith('Character') for a in self.aliases.values()) + 1}"
        n = 0
        for name in others:
            if self._usable(name) and name not in self.aliases:
                n += 1
                self.aliases[name] = f"Party member {n}"
        forms = {}
        for name, alias in self.aliases.items():
            forms[name] = alias
            escaped = json.dumps(name)[1:-1]            # as a JSON file may write it (\u2605)
            if escaped != name:
                forms[escaped] = alias
        self.forms = forms
        # longest first: "Hero\u2605Mixer" before "Hero" (a name inside a longer word, "Heroes", is
        # taken out too, by __call__: a little less readable, but no name gets through)
        self.pattern = re.compile("(?<![A-Za-z0-9_])(" + "|".join(
            re.escape(f) for f in sorted(forms, key=len, reverse=True)) + ")(?![A-Za-z0-9_])", re.I) \
            if forms else None
        self.entities = {}
        self.leftover = set()       # names still found after anonymizing (none, normally)

    @staticmethod
    def _usable(name):
        return isinstance(name, str) and len(name.strip()) >= 2

    def _form_of(self, found):
        return next(f for f in self.forms if f.lower() == found.lower())

    def __call__(self, text):
        """`text` anonymized. Names go to markers first, and to their aliases only at the end, so
        an alias can't be taken for a name ("Char" in "Character 1")."""
        marks = {f: f"\x00{i}\x00" for i, f in enumerate(self.forms)}
        if self.pattern:
            text = self.pattern.sub(lambda m: marks[self._form_of(m.group(1))], text)
            for form in self.forms:                     # a name inside a longer word: taken out too
                if len(form) >= 3:
                    text = re.sub(re.escape(form), marks[form], text, flags=re.I)
        self.leftover |= {n for n in self.forms if len(n) >= 3 and n.lower() in text.lower()}
        for form, mark in marks.items():
            text = text.replace(mark, self.forms[form])
        text = ENTITY.sub(self._entity, text)
        return MACCA.sub(r"<amount>\1", text)

    def _entity(self, m):
        number = m.group(2)
        if number not in self.entities:
            self.entities[number] = f"E{len(self.entities) + 1}"
        return m.group(1) + self.entities[number]


def names_known(app=None, logs=()):
    """(the user's characters, other people) whose names a report must not show."""
    own = []
    if app is not None:
        own += list(app.settings.get("characters", {}))
        own += [c.name for c in app.clients.values() if c.name]
    try:
        with io.open(os.path.join(DATA_DIR, "settings.json"), encoding="utf-8") as f:
            own += list((json.load(f).get("characters") or {}))
    except Exception:
        pass
    for text in logs:                         # characters deleted since, still in the logs
        own += NAMED_LINE.findall(text)
    return list(dict.fromkeys(own)), []


def desktop():
    """The user's Desktop folder (wherever Windows keeps it, OneDrive included)."""
    buf = ctypes.create_unicode_buffer(260)
    try:
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0 and buf.value:
            return buf.value                       # CSIDL_DESKTOPDIRECTORY
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


def _section(lines, title, make):
    """Add a section to the report; a failure is written into it instead of stopping it."""
    lines.append("")
    lines.append(f"== {title}")
    try:
        lines.extend(make())
    except Exception:
        lines.append("  (failed) " + traceback.format_exc().strip().replace("\n", "\n  "))


def _about():
    from . import updater
    out = [f"{APP_NAME} {__version__}", f"built program: {updater.frozen()}",
           f"Windows: {system_name()}", f"Python: {sys.version.split()[0]}",
           f"time: {datetime.datetime.now().isoformat(timespec='seconds')}"]
    try:
        from . import bundle
        out.append(f"IMAGINATION bundle: loaded (API {bundle.bundle.API_VERSION})")
    except Exception as e:
        out.append(f"IMAGINATION bundle: NOT loaded: {e}")
    return out


def _name(app, sid):
    s = app.status_table().get(sid)
    return s.name if s else f"Status {sid}"


def _effect_lines(app, effects, left, watch, show_off=None):
    """One line per effect on a unit: ID, name, time left, watched or not."""
    from .buffs.presets import BUNDLES
    covered = {}
    for w in watch:
        for m in (BUNDLES[w].members if w in BUNDLES else (w,)):
            covered[m] = w
    out = []
    for sid in sorted(effects):
        t = left.get(sid)
        how = f"watched (as {covered[sid]} {_name(app, covered[sid])})" if sid in covered else "NOT watched"
        out.append(f"    {sid:>7}  {_name(app, sid):<36} "
                   f"{'no timer' if t is None else f'{t:.0f}s left':>10}  "
                   f"{'debuff  ' if app.is_debuff(sid) else ''}{how}")
    for w in watch:
        members = BUNDLES[w].members if w in BUNDLES else {w}
        if not members & set(effects):
            off = "" if show_off is None else ("  (shown greyed out)" if show_off(w) else "  (hidden while off)")
            out.append(f"    {w:>7}  {_name(app, w):<36} {'off':>10}  watched{off}")
    return out or ["    (no effects)"]


def _program(pid):
    """The client's program: size, date and SHA-256 (to tell game builds apart)."""
    import hashlib
    from .winutil import process_path
    path = process_path(pid)
    if not path:
        return "unknown"
    with open(path, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()[:16]
    st = os.stat(path)
    when = datetime.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="minutes")
    return f"{os.path.basename(path)}, {st.st_size:,} bytes, {when}, sha256 {digest}..."


def _client(app, client, people=None):
    from .buffs.bar import on_bar
    from .overlays.floating import shows_off
    from .winutil import in_front
    from . import world
    s = app.char_settings(client.name) if client.name else {}
    o = client.buffs
    out = [f"  pid {client.pid}, character {client.name!r}, game window {bool(client.hwnd)}"]
    out.append(f"  game program: {_program(client.pid)}")
    out.append("  status table: " + (f"NOT readable ({client.table_error}); using the saved copy"
                                     if getattr(client, "table_error", None) else "read from this client"))
    if o is not None:
        try:
            front = in_front(client.hwnd)
        except Exception:
            front = "?"
        out.append(f"  overlays: game in front {front}, unlocked {o.unlocked}, talking to an NPC or trading "
                   f"{getattr(o, 'talking', '?')}, buff list visible {o.visible}")
    if not client.name:
        return out + ["  (no character logged in)"]
    for key in ("list_enabled", "buffs_you", "buffs_partner", "bar_enabled", "bar_max_seconds", "target_enabled",
                "marker_enabled", "marker_style", "marker_size", "marker_offscreen", "marker_skills",
                "marker_skills_of", "marker_skills_size", "range_hotbar", "range_demon",
                "range_bar", "range_running", "colours_hotbar", "colours_demon", "colours_bar", "colours_marker",
                "colours_style",
                "party_enabled", "party_demons", "party_debuffs", "party_beside", "party_focus_hp", "party_names", "target_names",
                "off_you", "off_partner", "off_bar", "off_party", "off_target"):
        out.append(f"  {key} = {s.get(key)!r}")

    fx = client.game.character_effects()
    out.append("  YOU (watched: %s, ticked off in the quick settings: %s)"
               % (s["buff_watch_you"], s["buff_hidden_you"]))
    out += _effect_lines(app, {int(k): v for k, v in fx.get("effects", {}).items()},
                         {int(k): v for k, v in fx.get("effectsLeft", {}).items()}, s["buff_watch_you"],
                         lambda w: shows_off(s, "you", w))
    if client.game.partner:
        p = client.game.partner_data()
        out.append("  PARTNER (watched: %s)" % s["buff_watch_partner"])
        out += _effect_lines(app, {int(k): v for k, v in p.get("effects", {}).items()},
                             {int(k): v for k, v in p.get("effectsLeft", {}).items()}, s["buff_watch_partner"],
                             lambda w: shows_off(s, "partner", w))
    else:
        out.append("  PARTNER: none summoned")
    if o is not None:
        for key, rows in (o.rows or {}).items():
            out.append(f"  {key.upper()} rows the overlay made:")
            for r in rows:
                place = "rotation bar" if on_bar(r, s) else "buff list"
                out.append(f"    {r.sid:>7}  {r.name:<36} state {r.state:<8} left {r.left} full {r.full} -> {place}")
    t = world.target(client)
    out.append("  TARGET: none" if t is None else
               f"  TARGET {t.name!r} HP {t.hp}/{t.max_hp} demon type {t.demon_type} "
               f"(watched: {s['buff_watch_target']})")
    if t is not None and t.demon_type is not None:
        out.append(f"    affinities: {app.affinities.of(client, t.demon_type)}")
    if t is not None:
        out += _effect_lines(app, t.effects or {}, t.left, s["buff_watch_target"])
    members = world.party(client)
    if people is not None:
        people.extend(m.name for m in members if getattr(m, "name", None))
    out.append(f"  PARTY: {len(members)} other member(s) (watched: {s['buff_watch_party']})")
    for m in members:
        for unit, label in ((m, "member"), (m.demon, "their demon")):
            if unit is None:
                continue
            out.append(f"   {label} {unit.name!r} HP {unit.hp}/{unit.max_hp}"
                       + ("  (too far away: effects unknown)" if unit.effects is None else ""))
            if unit.effects is not None:
                out += _effect_lines(app, unit.effects, unit.left, s["buff_watch_party"])
    return out


def report_text(app=None, error=None, character=None, people=None):
    lines = [f"{APP_NAME} debug report"]
    if character:
        lines.append(f"About the character: {character}")
    if error:
        _section(lines, "The error", lambda: error.splitlines())
    _section(lines, "About", _about)
    from . import pointer
    _section(lines, "Mouse", pointer.report_lines)
    if app is not None:
        _section(lines, "Settings for every character", lambda: [
            f"  {name}: classes {s.get('classes')} (demon {s.get('classes_demon')})"
            for name, s in app.settings.get("characters", {}).items()])
        if not app.clients:
            lines += ["", "== Clients", "  no game client open"]
        for client in list(app.clients.values()):
            _section(lines, f"Client {client.label()}", lambda c=client: _client(app, c, people))
    return scrub("\n".join(lines) + "\n")


def without_box_contents(text):
    """settings.json's text without what each character's depository boxes hold (depot_memory's
    "depository_seen": only whether each box was seen is left). Unreadable: left as it is."""
    import json
    try:
        data = json.loads(text)
        for s in (data.get("characters") or {}).values():
            if isinstance(s, dict) and isinstance(s.get("depository_seen"), list):
                s["depository_seen"] = ["seen (left out)" if isinstance(b, dict) else None
                                        for b in s["depository_seen"]]
        return json.dumps(data, indent=1, ensure_ascii=False)
    except Exception:
        return text


def make_report(app=None, error=None, folder=None, description=None, character=None):
    """Write the anonymized debug zip (to the Desktop unless `folder` is given). Returns
    (its path, {"character": the character's alias, "description": the description as in it}).
    Raises NameLeft (and writes nothing) if a known name would still be in it."""
    folder = folder or desktop()
    people = []
    files = {"report.txt": report_text(app, error, character, people)}
    if description is not None or character:
        files["problem.txt"] = scrub(f"Character: {character or '(not picked)'}\nVersion: {__version__}\n\n"
                                     f"{(description or '').strip()}\n")
    for name in LOG_NAMES + CRASH_NAMES + ("settings.json",):
        src = os.path.join(DATA_DIR, name)
        if os.path.isfile(src):
            with io.open(src, encoding="utf-8", errors="replace") as f:
                text = f.read()
            files[name] = scrub(without_box_contents(text) if name == "settings.json" else text)
    own, _ = names_known(app, [t for n, t in files.items() if n.startswith("overlay.log")])
    if character and character not in own:
        own.insert(0, character)
    anon = Anonymizer(own, people)
    files = {n: anon(t) for n, t in files.items()}
    if anon.leftover:
        raise NameLeft(f"{len(anon.leftover)} name(s) could not be taken out")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, datetime.datetime.now().strftime("CLEAR-B-Overlay-debug-%Y%m%d-%H%M%S.zip"))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(name, text)
    log.info("debug report saved: %s", os.path.basename(path))
    about = {"character": anon.aliases.get(character, "") if character else "",
             "description": anon(scrub((description or "").strip()))}
    return path, about


def save_report(app=None, error=None, folder=None, description=None, character=None):
    """make_report(), returning just the zip's path."""
    return make_report(app, error, folder, description, character)[0]


def issue_url(about, zip_path):
    """A GitHub "new issue" page with the problem filled in (anonymized, like the zip); the user
    attaches the zip there and submits it. Nothing is sent by the app."""
    from . import REPO
    text = about.get("description", "").strip()
    if len(text) > ISSUE_BODY_MOST:
        text = text[:ISSUE_BODY_MOST].rstrip() + " ..."
    first = text.splitlines()[0] if text else "a problem"
    title = "Problem: " + (first if len(first) <= 70 else first[:67].rstrip() + "...")
    body = (f"**What went wrong**\n\n{text}\n\n"
            f"**Character:** {about.get('character') or '(not picked)'}  \n"
            f"**Version:** {__version__}  \n**Windows:** {system_name()}\n\n"
            f"**Debug log:** drag `{os.path.basename(zip_path)}` from your Desktop into this box.\n\n"
            "_Names in the debug log are replaced (Character 1, Party member 1, ...). "
            "Everything in this issue is public._\n")
    return (f"https://github.com/{REPO}/issues/new?"
            + urllib.parse.urlencode({"title": title, "body": body}, quote_via=urllib.parse.quote))


def open_issue(about, zip_path):
    webbrowser.open(issue_url(about, zip_path))


def show_in_folder(path):
    try:
        import subprocess
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    except Exception:
        pass


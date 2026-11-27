"""Debug reports: one zip a user can send in when something is wrong or missing.

"Create debug log" (Settings tab; debug_wizard.py) and the offer made when the app stops with an
error write CLEAR-B-Overlay-debug-<date>-<time>.zip to the Desktop. It holds:

  problem.txt    the user's description of the problem, and which character it is about
  report.txt     the version, Windows, IMAGINATION, and a snapshot of what the app sees right
                 now in each open client: every effect on you, your partner, party members and
                 the target (ID and name), whether it is watched, and why it shows or not
  overlay.log*   the logs (detailed while the debug log was being made)
  settings.json  the settings (watched buffs, classes, overlay options)

Nothing is sent anywhere: the user sends the zip themselves. Character names stay in it (the
settings are kept per character); the Windows user name is taken out of every path.
"""
import ctypes
import datetime
import io
import logging
import os
import platform
import re
import sys
import traceback
import zipfile

from . import APP_NAME, __version__
from .storage import DATA_DIR

log = logging.getLogger("debug")
LOG_NAMES = ("overlay.log", "overlay.log.1", "overlay.log.2")
USER_PATH = re.compile(r"(?i)([\\/](?:Users|Documents and Settings)[\\/]+)[^\\/\"'\s:*?<>|]+")


def scrub(text):
    """`text` with the Windows user name taken out of every path in it."""
    text = USER_PATH.sub(r"\1<user>", text)
    for name in {os.environ.get("USERNAME", ""), os.path.basename(os.path.expanduser("~"))}:
        if len(name) >= 3:
            text = re.sub(rf"(?i)(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", "<user>", text)
    return text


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
           f"Windows: {platform.platform()}", f"Python: {sys.version.split()[0]}",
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


def _client(app, client):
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
                "party_enabled", "party_demons", "party_debuffs", "dps_enabled",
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


def report_text(app=None, error=None, character=None):
    lines = [f"{APP_NAME} debug report"]
    if character:
        lines.append(f"About the character: {character}")
    if error:
        _section(lines, "The error", lambda: error.splitlines())
    _section(lines, "About", _about)
    if app is not None:
        _section(lines, "Settings for every character", lambda: [
            f"  {name}: classes {s.get('classes')} (demon {s.get('classes_demon')})"
            for name, s in app.settings.get("characters", {}).items()])
        if not app.clients:
            lines += ["", "== Clients", "  no game client open"]
        for client in list(app.clients.values()):
            _section(lines, f"Client {client.label()}", lambda c=client: _client(app, c))
    return scrub("\n".join(lines) + "\n")


def save_report(app=None, error=None, folder=None, description=None, character=None):
    """Write the debug zip (to the Desktop unless `folder` is given); return its path. With a
    `description` of the problem (and the `character` it is about), it goes in as problem.txt."""
    folder = folder or desktop()
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, datetime.datetime.now().strftime("CLEAR-B-Overlay-debug-%Y%m%d-%H%M%S.zip"))
    text = report_text(app, error, character)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("report.txt", text)
        if description is not None or character:
            problem = (f"Character: {character or '(not picked)'}\nVersion: {__version__}\n\n"
                       f"{(description or '').strip()}\n")
            z.writestr("problem.txt", scrub(problem))
        for name in LOG_NAMES + ("settings.json",):
            src = os.path.join(DATA_DIR, name)
            if os.path.isfile(src):
                with io.open(src, encoding="utf-8", errors="replace") as f:
                    z.writestr(name, scrub(f.read()))
    log.info("debug report saved: %s", scrub(path))
    return path


def show_in_folder(path):
    try:
        import subprocess
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    except Exception:
        pass


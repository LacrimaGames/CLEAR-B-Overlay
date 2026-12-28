"""Tools, UI Fixer: the Item Depository boxes' names and window colors put back (a client crash can
reset them). What each box should be is kept per character ("ui_fixer_boxes": ten rows, top to
bottom, each {"name", "color": [r, g, b] or None}); Fix names and colors opens each box whose row
has a name, its Settings window, changes what differs, and saves (safety.FixerInput: only those
buttons, the name box and the color sliders; never an item).
"""
import logging
import time

from . import safety as S

log = logging.getLogger("ui fixer")

BOXES = S.DEPOSITORY_BOXES


def clean_color(color):
    """[r, g, b] (each 0 to 255), or None (leave the color as it is)."""
    try:
        rgb = [int(v) for v in color]
    except (TypeError, ValueError):
        return None
    return rgb if len(rgb) == 3 and all(0 <= v <= 255 for v in rgb) else None


def clean(rows):
    """Ten rows {"name": str, "color": [r, g, b] or None}, from what the settings hold."""
    out = []
    for i in range(BOXES):
        row = rows[i] if isinstance(rows, list) and i < len(rows) and isinstance(rows[i], dict) else {}
        name = str(row.get("name") or "").strip()[:S.NAME_MOST]
        out.append({"name": name, "color": clean_color(row.get("color"))})
    return out


def name_problem(name):
    """Why `name` can't be typed into the game, or None."""
    if len(name) > S.NAME_MOST:
        return f"at most {S.NAME_MOST} letters"
    if not name.isprintable():
        return "letters only (no tabs or line breaks)"
    return None


def same_color(a, b):
    return a is not None and b is not None and all(abs(x - y) <= S.COLOR_SLACK for x, y in zip(a, b))


def changes(row, name_now, rgb_now):
    """(name to type or None, color to set or None) for a box that shows `name_now` and `rgb_now`."""
    name = row["name"] if row["name"] and row["name"] != name_now else None
    color = row["color"] if row["color"] is not None and not same_color(row["color"], rgb_now) else None
    return name, color


def _finish(inp, settings, window):
    """The Settings window and the box closed (the box by its own ×), whatever happened."""
    try:
        if settings is not None:
            inp.close_settings(settings)
    finally:
        if window is not None and not inp.close_box_window(window):
            raise S.Stop("the box's window didn't close")


def fix(inp, rows, progress=lambda text: None, stop=lambda: False):
    """Each box whose row has a name: opened, its Settings window opened, its name and color
    changed where they differ, saved, closed. [(box index, what happened)]; a run that can't go on
    ends with (None, why)."""
    rows = clean(rows)
    names = inp.row_names()
    if not names:
        raise S.Stop("open the Item Depository List first (all its boxes showing)")
    report = []
    try:
        old = inp.settings_window()
        if old is not None and not inp.close_settings(old):
            raise S.Stop("a Settings window that was open didn't close")
        if not inp.close_boxes():                    # (by their own ×, the list stays: one box at a time)
            raise S.Stop("the boxes that were open didn't close")
    except S.Stop as e:
        return [(None, str(e))]
    for i, row in enumerate(rows):
        if stop():
            report.append((None, "stopped"))
            break
        if not row["name"]:
            continue
        if not inp.row_names():                      # (the list closed: no box can be opened)
            report.append((None, "the Item Depository List closed"))
            break
        if names[i] == row["name"] and row["color"] is None:
            report.append((i, "already right"))
            continue
        progress(f"Box {i + 1}: {row['name']}…")
        settings = window = None
        started = time.monotonic()
        try:
            window = inp.open_box(names[i], i)
            settings = inp.open_settings(window)
            name_now, rgb_now = inp.read_settings(settings)
            name, color = changes(row, name_now, rgb_now)
            if name is None and color is None:
                report.append((i, "already right"))
            else:
                if name is not None:
                    inp.set_name(settings, name)
                if color is not None:
                    got = inp.set_color(settings, color)
                    if not same_color(got, color):
                        raise S.Stop(f"the color sliders stopped at {got}, not {color}: not saved")
                inp.press_settings_button(settings, "Save")
                done = [w for w, did in (("name", name is not None), ("color", color is not None)) if did]
                log.info("box %s: %s saved (%.1f s)", i + 1, " and ".join(done), time.monotonic() - started)
                report.append((i, " and ".join(done) + " fixed"))
        except (S.Forbidden, S.PointerHeld, S.UserMoved) as e:
            log.warning("box %s: %s", i + 1, e)
            report.append((i, f"stopped: {e}"))
            report.append((None, str(e)))
            try:
                _finish(inp, settings, window)
            except Exception:
                pass
            return report
        except S.Stop as e:
            log.warning("box %s: %s", i + 1, e)
            report.append((i, f"not fixed: {e}"))
        try:
            _finish(inp, settings, window)
        except S.Stop as e:
            report.append((None, f"box {i + 1} didn't close: {e}"))
            return report
        after = inp.row_names()
        if after and row["name"] and after[i] != row["name"] and report[-1][1].endswith("fixed") \
                and "name" in report[-1][1]:
            report[-1] = (i, f"saved, but the list still says {after[i]!r}")
        names = after or names
    return report


def summary(report):
    """(one line for the page, failed?)"""
    if not report:
        return "Nothing to fix. Enter a name for at least one box first.", False
    ended = next((why for i, why in report if i is None), None)
    fixed = sum(1 for i, why in report if i is not None and why.endswith("fixed"))
    right = sum(1 for i, why in report if i is not None and why == "already right")
    failed = [(i, why) for i, why in report if i is not None and not why.endswith("fixed") and why != "already right"]
    parts = []
    if fixed:
        parts.append((f"Fixed {fixed} boxes" if fixed != 1 else
                      f"Fixed {fixed} box"))
    if right:
        parts.append(f"{right} already correct")
    text = ". ".join(parts) or "Nothing was changed"
    if failed:
        text += ". " + "; ".join(f"Box {i + 1}: {why}" for i, why in failed)
    if ended:
        text += f". Stopped: {ended}"
    return text + ("" if text.endswith(".") else "."), bool(failed or ended)


def read_game(reader):
    """What the game shows now, for Read from the game: (the list's names or [], (name, [r, g, b])
    of an open Settings window or None)."""
    names = reader.row_names()
    settings = reader.settings_window()
    return names, (reader.read_settings(settings) if settings is not None else None)


def merge_read(rows, names, shown):
    """`rows` with what was read: the list's names; an open Settings window's color on the one row
    named as that window's box (if exactly one is). (rows, note)."""
    rows = clean(rows)
    notes = []
    if names:
        for i, name in enumerate(names[:BOXES]):
            rows[i]["name"] = name[:S.NAME_MOST]
        notes.append("names read from the Item Depository List")
    if shown is not None:
        name, rgb = shown
        hits = [i for i, n in enumerate(names or [r["name"] for r in rows]) if n == name]
        if len(hits) == 1:
            rows[hits[0]]["color"] = list(rgb)
            notes.append(f"box {hits[0] + 1}'s color read from its Settings window")
        else:
            notes.append(f"the open Settings window ({name}) matches {len(hits)} boxes, so its colour was not saved")
    return rows, "; ".join(notes)

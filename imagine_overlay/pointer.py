"""When the mouse pointer won't go where the app puts it.

Gear swaps, the repair kits and Repair All move the pointer onto the game's buttons (and click
only once the game itself reports the pointer there). On a few PCs something else keeps setting
the pointer: reported 2026-12-02, every move landed back where the player's hand was, so the
game never saw the pointer arrive and nothing could be clicked. That is a drawing tablet or pen,
a controller-to-mouse program, remote play, mouse sharing between PCs, or a cursor locker.

Then the run stops at once and says so (held_text), naming such programs that are running
(suspects), and the debug report has a Mouse section (report_lines). Nothing here clicks.
"""
import ctypes
import ctypes.wintypes as W
import os
import time

SLACK = 2                      # pixels the pointer may be off from where it was put
SETTLE = 0.15                  # seconds given to whatever moves it back

# Programs known to set the pointer themselves, by their program file's name (lower case): what
# to call them. A prefix ends in "*".
SUSPECTS = {
    "ds4windows.exe": "DS4Windows", "rewasd*": "reWASD", "joytokey.exe": "JoyToKey",
    "antimicrox.exe": "AntiMicroX", "inputmapper.exe": "InputMapper", "dsx.exe": "DSX",
    "parsecd.exe": "Parsec", "sunshine.exe": "Sunshine (Moonlight)", "anydesk.exe": "AnyDesk",
    "teamviewer.exe": "TeamViewer", "rustdesk.exe": "RustDesk", "nvstreamer.exe": "NVIDIA GameStream",
    "wtabletservicepro.exe": "Wacom tablet", "wacom_tablet.exe": "Wacom tablet", "pen_tablet.exe": "Wacom tablet",
    "pentablet.exe": "XP-Pen tablet", "huiontablet.exe": "Huion tablet", "opentabletdriver*": "OpenTabletDriver",
    "mousewithoutborders*": "Mouse without Borders", "powertoys.mousewithoutborders*": "Mouse without Borders",
    "barrier*": "Barrier", "input-leap*": "Input Leap", "synergy*": "Synergy", "cursorlock*": "Cursor Lock",
    "dualmonitortools*": "Dual Monitor Tools", "displayfusion*": "DisplayFusion", "autohotkey*": "AutoHotkey",
}


def held_text(found=None):
    """Why nothing could be clicked, for the player; with the suspects running now, if any."""
    found = suspects() if found is None else found
    text = ("The mouse pointer keeps moving away from the position set by the app, so the game never receives "
            "the click. This is commonly caused by a graphics tablet or pen, controller-to-mouse software "
            "(DS4Windows, reWASD, Steam Input), remote-play software (Parsec, Moonlight, Steam Remote Play), or "
            "a cursor-locking utility")
    if found:
        text += f". Running now: {', '.join(found)}"
    return text + ". Close the conflicting software (or switch the tablet to mouse mode), then try again."


HELD_SIGNS = ("holds it there", "keeps moving it back",     # in the game input's own CantClick,
              "keeps moving away from the position")       # ... and ours (held_text)


def held(error):
    """Whether `error` (a click given up on) was the pointer being held by something else."""
    return any(sign in str(error) for sign in HELD_SIGNS)


def _cursor():
    point = W.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def stays(x, y, settle=SETTLE):
    """Put the pointer on screen point (x, y): whether it is still there `settle` seconds later
    (nothing moved it back). Moves the pointer only; nothing is clicked."""
    ctypes.windll.user32.SetCursorPos(int(x), int(y))
    time.sleep(settle)
    cx, cy = _cursor()
    return abs(cx - x) <= SLACK and abs(cy - y) <= SLACK


def _process_names():
    """The program file names of the running processes, lower case."""
    TH32CS_SNAPPROCESS = 0x2

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", W.DWORD), ("cntUsage", W.DWORD), ("th32ProcessID", W.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", W.DWORD),
                    ("cntThreads", W.DWORD), ("th32ParentProcessID", W.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", W.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    kernel32 = ctypes.windll.kernel32
    kernel32.CreateToolhelp32Snapshot.restype = W.HANDLE
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == W.HANDLE(-1).value:
        return []
    names = []
    try:
        entry = Entry()
        entry.dwSize = ctypes.sizeof(Entry)
        ok = kernel32.Process32FirstW(W.HANDLE(snap), ctypes.byref(entry))
        while ok:
            names.append(entry.szExeFile.lower())
            ok = kernel32.Process32NextW(W.HANDLE(snap), ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(W.HANDLE(snap))
    return names


def suspects(names=None):
    """The programs running now that can set the pointer themselves (SUSPECTS), by name."""
    try:
        names = _process_names() if names is None else names
    except Exception:
        return []
    found = []
    for pattern, title in SUSPECTS.items():
        hit = any(n.startswith(pattern[:-1]) for n in names) if pattern.endswith("*") else pattern in names
        if hit and title not in found:
            found.append(title)
    return found


def clip():
    """(left, top, right, bottom) the pointer is confined to, or None if it can go anywhere on
    the screens."""
    u = ctypes.windll.user32
    rect = W.RECT()
    if not u.GetClipCursor(ctypes.byref(rect)):
        return None
    x, y = u.GetSystemMetrics(76), u.GetSystemMetrics(77)         # the whole desktop, every monitor
    w, h = u.GetSystemMetrics(78), u.GetSystemMetrics(79)
    whole = (x, y, x + w, y + h)
    got = (rect.left, rect.top, rect.right, rect.bottom)
    return None if got == whole else got


def elevated():
    """Whether this app runs as administrator."""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def report_lines():
    """The debug report's Mouse section."""
    confined = clip()
    found = suspects()
    return [f"  pointer confined to: {confined}" if confined else "  pointer confined: no",
            f"  programs that can move the pointer: {', '.join(found) if found else 'none found'}",
            f"  this app runs as administrator: {elevated()}",
            f"  screens: {ctypes.windll.user32.GetSystemMetrics(80)}" if os.name == "nt" else "  screens: ?"]

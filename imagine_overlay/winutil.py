"""Windows helpers shared by the overlays: the game's window, and overlay window styles."""
import ctypes
import ctypes.wintypes as W
import logging

log = logging.getLogger(__name__)
user32 = ctypes.windll.user32
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x8
WS_EX_TOOLWINDOW = 0x80
WS_EX_NOACTIVATE = 0x08000000  # clicking it never takes focus from the game
WS_EX_TRANSPARENT = 0x20        # the mouse goes through it
WS_EX_LAYERED = 0x80000


class _GuiThreadInfo(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint32), ("flags", ctypes.c_uint32), ("hwndActive", ctypes.c_void_p),
                ("hwndFocus", ctypes.c_void_p), ("hwndCapture", ctypes.c_void_p),
                ("hwndMenuOwner", ctypes.c_void_p), ("hwndMoveSize", ctypes.c_void_p),
                ("hwndCaret", ctypes.c_void_p), ("rcCaret", ctypes.c_long * 4)]


GUI_INMENUMODE, WM_CANCELMODE = 0x4, 0x001F


def leave_menu_mode():
    """F10 is Windows' menu key: pressed in a window with a title bar, Windows puts it in menu mode,
    which swallows the next click. If the window in front is in menu mode, end it (WM_CANCELMODE,
    the message that cancels it; nothing is pressed or clicked). True if it was."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return False
    info = _GuiThreadInfo(cbSize=ctypes.sizeof(_GuiThreadInfo))
    thread = user32.GetWindowThreadProcessId(hwnd, None)
    if not user32.GetGUIThreadInfo(thread, ctypes.byref(info)) or not info.flags & GUI_INMENUMODE:
        return False
    user32.PostMessageW(ctypes.c_void_p(info.hwndMenuOwner or hwnd), WM_CANCELMODE, 0, 0)
    return True


def game_window(pid):
    """The visible IMAGINE window of process `pid`, or None."""
    found = []

    @ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def visit(hwnd, _):
        owner = W.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            title = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, title, n + 1)
            if title.value.startswith("IMAGINE"):
                found.append(hwnd)
        return True

    user32.EnumWindows(visit, 0)
    return found[0] if found else None


def process_path(pid):
    """The full path of process `pid`'s program, or None."""
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        size = W.DWORD(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value
        return None
    finally:
        kernel32.CloseHandle(handle)


def client_origin_and_size(hwnd):
    """Screen position and size of the game window's client area."""
    rect = W.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    origin = W.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(origin))
    return origin.x, origin.y, rect.right, rect.bottom


def in_front(hwnd):
    return bool(hwnd) and user32.GetForegroundWindow() == hwnd and not user32.IsIconic(hwnd)


def on_screen(hwnd):
    """Whether the window is shown (not hidden, not minimized), in front or not."""
    return bool(hwnd) and bool(user32.IsWindowVisible(hwnd)) and not user32.IsIconic(hwnd)


GW_HWNDPREV = 3                     # the next window above, in the z-order
DWMWA_EXTENDED_FRAME_BOUNDS, DWMWA_CLOAKED = 9, 14
COVER_GRID = (24, 14)               # points checked across the game's client area


def _frame(hwnd):
    """(left, top, right, bottom) of a window as drawn (without Windows 10's invisible borders)."""
    rect = W.RECT()
    try:
        if ctypes.windll.dwmapi.DwmGetWindowAttribute(W.HWND(hwnd), DWMWA_EXTENDED_FRAME_BOUNDS,
                                                       ctypes.byref(rect), ctypes.sizeof(rect)) == 0:
            return rect.left, rect.top, rect.right, rect.bottom
    except OSError:
        pass
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


def _cloaked(hwnd):
    """Windows 10 keeps some apps' windows "visible" but cloaked: not drawn at all."""
    value = ctypes.c_int(0)
    try:
        ctypes.windll.dwmapi.DwmGetWindowAttribute(W.HWND(hwnd), DWMWA_CLOAKED, ctypes.byref(value),
                                                   ctypes.sizeof(value))
    except OSError:
        return False
    return value.value != 0


def windows_above(hwnd, own_pid):
    """The frames (l, t, r, b) of the ordinary windows above `hwnd` that are drawn: not
    minimized, hidden, cloaked or always-on-top (the taskbar, tooltips, overlays), and not this
    program's own."""
    out = []
    h = user32.GetWindow(hwnd, GW_HWNDPREV)
    for _ in range(2000):                       # (a z-order changing meanwhile can't loop forever)
        if not h:
            break
        if user32.IsWindowVisible(h) and not user32.IsIconic(h) and not _cloaked(h):
            style = user32.GetWindowLongW(h, GWL_EXSTYLE)
            pid = W.DWORD()
            user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if not style & WS_EX_TOPMOST and pid.value != own_pid:
                out.append(_frame(h))
        h = user32.GetWindow(h, GW_HWNDPREV)
    return out


def covered_share(area, covers, grid=COVER_GRID):
    """The share (0 to 1) of `area` (x, y, width, height) under the rectangles `covers`."""
    x, y, w, h = area
    if w <= 0 or h <= 0:
        return 0.0
    cols, rows = grid
    hit = 0
    for i in range(cols):
        px = x + (i + 0.5) * w / cols
        for j in range(rows):
            py = y + (j + 0.5) * h / rows
            if any(l <= px < r and t <= py < b for l, t, r, b in covers):
                hit += 1
    return hit / (cols * rows)


def covered(hwnd, own_pid):
    """The share of the game window's picture other windows cover (0 to 1)."""
    return covered_share(client_origin_and_size(hwnd), windows_above(hwnd, own_pid))


def toplevel_hwnd(toplevel):
    """The Windows handle of a Tk toplevel's frame window."""
    return user32.GetParent(toplevel.winfo_id()) or toplevel.winfo_id()


def set_activatable(toplevel, on):
    """Let the window become the active (focused) window, or not."""
    hwnd = toplevel_hwnd(toplevel)
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    style = style & ~WS_EX_NOACTIVATE if on else style | WS_EX_NOACTIVATE
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)


def force_foreground(hwnd):
    """Make `hwnd` the active window. Windows only lets the active app hand focus over, so this
    briefly attaches to the active window's input, the usual way to do it."""
    kernel32 = ctypes.windll.kernel32
    current = user32.GetForegroundWindow()
    if current == hwnd:
        return True
    theirs = user32.GetWindowThreadProcessId(current, None) if current else 0
    mine = kernel32.GetCurrentThreadId()
    attached = bool(theirs) and theirs != mine and user32.AttachThreadInput(mine, theirs, True)
    try:
        user32.BringWindowToTop(hwnd)
        return bool(user32.SetForegroundWindow(hwnd))
    finally:
        if attached:
            user32.AttachThreadInput(mine, theirs, False)


def bring_to_front(toplevel):
    """Show a Tk toplevel in front of everything and give it the focus (from a quick panel the
    app itself isn't the active program, so Tk's own focus_force isn't enough)."""
    toplevel.update_idletasks()
    toplevel.deiconify()
    toplevel.lift()
    toplevel.attributes("-topmost", True)
    toplevel.after(300, lambda: toplevel.winfo_exists() and toplevel.attributes("-topmost", False))
    force_foreground(toplevel_hwnd(toplevel))
    toplevel.focus_force()


def move_window(toplevel, x, y, on_top=True):
    """Move a Tk toplevel to screen (x, y), on top (or, not `on_top`, where it is in the
    order of windows), without activating it."""
    hwnd = user32.GetParent(toplevel.winfo_id()) or toplevel.winfo_id()
    HWND_TOPMOST, SWP_NOSIZE, SWP_NOZORDER, SWP_NOACTIVATE = -1, 0x1, 0x4, 0x10
    user32.SetWindowPos(hwnd, HWND_TOPMOST, int(x), int(y), 0, 0,
                        SWP_NOSIZE | SWP_NOACTIVATE | (0 if on_top else SWP_NOZORDER))


def keep_on_top(toplevel):
    """Put a Tk toplevel back on top of the other windows, without moving or activating it.
    Through Wine, a window that was dragged or clicked active can lose its place above the
    game once the game is active again; this puts it back."""
    hwnd = user32.GetParent(toplevel.winfo_id()) or toplevel.winfo_id()
    HWND_TOPMOST, SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = -1, 0x1, 0x2, 0x10
    user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)


def overlay_style(toplevel, click_through=False):
    """Make a Tk toplevel an overlay: always on top, no taskbar entry, and never taking focus
    from the game. Normally it takes mouse clicks, so they never reach the game (where a click
    on the ground moves the character); `click_through` lets the mouse go through it instead."""
    hwnd = user32.GetParent(toplevel.winfo_id()) or toplevel.winfo_id()
    hidden = getattr(toplevel, "wine_hidden", None)
    style = hidden[0] if hidden else user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    style |= WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
    style = style | WS_EX_TRANSPARENT | WS_EX_LAYERED if click_through else style & ~WS_EX_TRANSPARENT
    if hidden:      # hidden through Wine (hide_overlay): kept for show_overlay; it stays click-through
        toplevel.wine_hidden = (style, hidden[1])
        return
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)


LWA_COLORKEY, LWA_ALPHA = 0x1, 0x2
_SEE_THROUGH = {"used": False}          # whether hide_overlay has hidden a window see-through yet


def hide_overlay(toplevel, what):
    """Hide an overlay window. Through Wine (Wine mode) a shown one is made fully see-through and
    click-through instead of withdrawn: a withdraw asks X to unmap the window, and on a player's
    Linux desktop (Arch, GNOME; 2026-12) Wine closed the app over an X error on such an unmap
    (BadWindow, X_UnmapWindow). Each change is logged there, the last line before a crash
    saying what the overlays did last. `what` names the window for that log."""
    if getattr(toplevel, "wine_hidden", None) is not None:
        return                          # hidden already
    if not (WINE["mode"] and toplevel.winfo_ismapped()):
        if WINE["mode"] and toplevel.state() != "withdrawn":
            log.info("Wine: withdraw %s (not shown yet)", what)
        toplevel.withdraw()
        return
    hwnd = toplevel_hwnd(toplevel)
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    key, alpha, flags = W.DWORD(), ctypes.c_ubyte(), W.DWORD()
    layered = None
    if style & WS_EX_LAYERED and user32.GetLayeredWindowAttributes(
            hwnd, ctypes.byref(key), ctypes.byref(alpha), ctypes.byref(flags)):
        layered = (key.value, alpha.value, flags.value)
    log.info("Wine: hide %s", what)
    _SEE_THROUGH["used"] = True
    toplevel.wine_hidden = (style, layered)
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED | WS_EX_TRANSPARENT)
    user32.SetLayeredWindowAttributes(hwnd, 0, 0, LWA_ALPHA)


def show_overlay(toplevel, what):
    """Show an overlay window hidden by hide_overlay (or not shown yet) again, as it was."""
    hidden = getattr(toplevel, "wine_hidden", None)
    if WINE["mode"] or hidden is not None:
        log.info("Wine: show %s", what)
    if hidden is not None:
        toplevel.wine_hidden = None
        style, layered = hidden
        hwnd = toplevel_hwnd(toplevel)
        # (a window made layered anew has no see-through settings: as it had, or none)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style & ~WS_EX_LAYERED)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
        if layered is not None:
            user32.SetLayeredWindowAttributes(hwnd, *layered)
        if toplevel.state() != "withdrawn":
            return
    toplevel.deiconify()


def overlay_shown(widget):
    """Whether a widget is on screen: shown, and its window not hidden by hide_overlay (which
    keeps it mapped through Wine)."""
    if not widget.winfo_viewable():
        return False
    if not _SEE_THROUGH["used"]:        # (never on Windows: as winfo_viewable says)
        return True
    return getattr(widget.winfo_toplevel(), "wine_hidden", None) is None


_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateMutexW.restype = W.HANDLE
_kernel32.CreateMutexW.argtypes = [W.LPVOID, W.BOOL, W.LPCWSTR]
ERROR_ALREADY_EXISTS = 183


def single_instance(name):
    """Own the named mutex `name` for as long as this process runs, and return its handle; or
    None if another running copy owns it already."""
    handle = _kernel32.CreateMutexW(None, False, name)
    if not handle or ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        if handle:
            _kernel32.CloseHandle(W.HANDLE(handle))
        return None
    return handle


def wine_version():
    """Wine's version when the app runs through Wine (Linux, macOS; Proton too), else None."""
    try:
        get = ctypes.windll.ntdll.wine_get_version
    except (AttributeError, OSError):
        return None
    get.restype = ctypes.c_char_p
    try:
        return (get() or b"").decode("ascii", "replace") or "?"
    except Exception:
        return "?"


def system_name():
    """What the report calls the system: Windows' own name, or Linux through Wine."""
    import platform
    wine = wine_version()
    return f"Linux or macOS through Wine {wine} (reported as {platform.platform()})" if wine else platform.platform()


# Wine mode (on by itself when the app runs through Wine; Overlays, General, Linux (Wine) turns it
# off): what Wine does differently from Windows - depending on the Linux desktop - is left alone.
# The overlays always let the mouse through (their gears take clicks while unlocked), and the app
# never moves the focus between the game and its own windows: a click does.
WINE = {"mode": False}


def wine_mode():
    return WINE["mode"]


def app_in_front():
    """Whether the active window is one of this app's (a panel, a button, the app's window)."""
    import os
    fg = user32.GetForegroundWindow()
    if not fg:
        return False
    pid = W.DWORD()
    user32.GetWindowThreadProcessId(fg, ctypes.byref(pid))
    return pid.value == os.getpid()

"""Windows helpers shared by the overlays: the game's window, and overlay window styles."""
import ctypes
import ctypes.wintypes as W

user32 = ctypes.windll.user32
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x8
WS_EX_TOOLWINDOW = 0x80
WS_EX_NOACTIVATE = 0x08000000  # clicking it never takes focus from the game
WS_EX_TRANSPARENT = 0x20        # the mouse goes through it
WS_EX_LAYERED = 0x80000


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


def move_window(toplevel, x, y):
    """Move a Tk toplevel to screen (x, y), on top, without activating it."""
    hwnd = user32.GetParent(toplevel.winfo_id()) or toplevel.winfo_id()
    HWND_TOPMOST, SWP_NOSIZE, SWP_NOACTIVATE = -1, 0x1, 0x10
    user32.SetWindowPos(hwnd, HWND_TOPMOST, int(x), int(y), 0, 0, SWP_NOSIZE | SWP_NOACTIVATE)


def overlay_style(toplevel, click_through=False):
    """Make a Tk toplevel an overlay: always on top, no taskbar entry, and never taking focus
    from the game. Normally it takes mouse clicks, so they never reach the game (where a click
    on the ground moves the character); `click_through` lets the mouse go through it instead."""
    hwnd = user32.GetParent(toplevel.winfo_id()) or toplevel.winfo_id()
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE) | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
    style = style | WS_EX_TRANSPARENT | WS_EX_LAYERED if click_through else style & ~WS_EX_TRANSPARENT
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)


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

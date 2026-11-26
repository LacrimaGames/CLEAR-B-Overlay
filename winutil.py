"""Windows helpers shared by the overlays: the game's window, and overlay window styles."""
import ctypes
import ctypes.wintypes as W

user32 = ctypes.windll.user32
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x8
WS_EX_TRANSPARENT = 0x20       # with WS_EX_LAYERED: clicks go through to the window below
WS_EX_TOOLWINDOW = 0x80
WS_EX_LAYERED = 0x80000
WS_EX_NOACTIVATE = 0x08000000  # clicking it never takes focus from the game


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


def move_window(toplevel, x, y):
    """Move a Tk toplevel to screen (x, y), on top, without activating it."""
    hwnd = user32.GetParent(toplevel.winfo_id()) or toplevel.winfo_id()
    HWND_TOPMOST, SWP_NOSIZE, SWP_NOACTIVATE = -1, 0x1, 0x10
    user32.SetWindowPos(hwnd, HWND_TOPMOST, int(x), int(y), 0, 0, SWP_NOSIZE | SWP_NOACTIVATE)


def overlay_style(toplevel, click_through=False):
    """Make a Tk toplevel an overlay: always on top, no taskbar entry, never takes focus, and
    with `click_through`, invisible to the mouse."""
    hwnd = user32.GetParent(toplevel.winfo_id()) or toplevel.winfo_id()
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE) | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
    if click_through:
        style |= WS_EX_LAYERED | WS_EX_TRANSPARENT
    else:
        style &= ~WS_EX_TRANSPARENT
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)

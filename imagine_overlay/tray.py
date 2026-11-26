"""A notification-area (tray) icon for the app, with Windows' own API (no extra packages).

Left-click the icon to show or hide the window; right-click for a menu with Open and Quit.
The icon is a small purple diamond, written once as an .ico file in the app's data folder.

The icon lives in a thread of its own, with its own hidden window and message loop: Windows
calls back into Python for every message, and doing that inside Tk's event loop crashes
Python (Tk releases the interpreter lock while it waits). Clicks are put in `events`, which
the app reads from its own loop: "open", "quit" or "toggle".
"""
import ctypes
import ctypes.wintypes as W
import logging
import os
import queue
import struct
import threading

from .storage import DATA_DIR

log = logging.getLogger("tray")

user32, shell32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("shell32"), ctypes.WinDLL("kernel32")
# Own DLL objects, so these declarations don't change ctypes.windll.user32 used elsewhere.
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
user32.DefWindowProcW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
user32.DefWindowProcW.restype = LRESULT
kernel32.GetModuleHandleW.restype = W.HMODULE
user32.CreateWindowExW.restype = W.HWND
user32.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID]
user32.LoadImageW.restype = W.HANDLE
user32.LoadImageW.argtypes = [W.HINSTANCE, W.LPCWSTR, W.UINT, ctypes.c_int, ctypes.c_int, W.UINT]
user32.CreatePopupMenu.restype = W.HMENU
user32.AppendMenuW.argtypes = [W.HMENU, W.UINT, ctypes.c_size_t, W.LPCWSTR]
user32.TrackPopupMenu.argtypes = [W.HMENU, W.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.HWND, W.LPVOID]
user32.DestroyMenu.argtypes = [W.HMENU]
user32.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
user32.SetForegroundWindow.argtypes = [W.HWND]
user32.GetMessageW.argtypes = [ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT]
user32.TranslateMessage.argtypes = [ctypes.POINTER(W.MSG)]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(W.MSG)]
user32.DestroyWindow.argtypes = [W.HWND]
user32.FindWindowW.restype = W.HWND
user32.FindWindowW.argtypes = [W.LPCWSTR, W.LPCWSTR]

WM_APP, WM_NULL, WM_CLOSE, WM_DESTROY = 0x8000, 0x0000, 0x0010, 0x0002
WM_LBUTTONUP, WM_RBUTTONUP = 0x0202, 0x0205
NIM_ADD, NIM_DELETE = 0, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP = 1, 2, 4
MF_STRING, MF_SEPARATOR = 0x0, 0x800
TPM_RIGHTBUTTON, TPM_RETURNCMD, TPM_NONOTIFY = 0x2, 0x100, 0x80
IMAGE_ICON, LR_LOADFROMFILE = 1, 0x10
CALLBACK = WM_APP + 1
SHOW = WM_APP + 2          # from a second copy of the app: show this copy's window instead
OPEN, QUIT = 1, 2
CLASS_NAME = "IMAGINEOverlayTray"

ICON_PATH = os.path.join(DATA_DIR, "icon.ico")
PURPLE = (0x81, 0x52, 0xF0)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", W.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", W.HINSTANCE), ("hIcon", W.HICON),
                ("hCursor", W.HANDLE), ("hbrBackground", W.HBRUSH), ("lpszMenuName", W.LPCWSTR),
                ("lpszClassName", W.LPCWSTR)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("hWnd", W.HWND), ("uID", W.UINT), ("uFlags", W.UINT),
                ("uCallbackMessage", W.UINT), ("hIcon", W.HICON), ("szTip", W.WCHAR * 128),
                ("dwState", W.DWORD), ("dwStateMask", W.DWORD), ("szInfo", W.WCHAR * 256),
                ("uVersion", W.UINT), ("szInfoTitle", W.WCHAR * 64), ("dwInfoFlags", W.DWORD),
                ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", W.HICON)]


def _diamond(size):
    """BGRA rows, bottom row first (as .ico bitmaps store them), of a soft-edged purple diamond."""
    rows = []
    c = (size - 1) / 2
    for y in range(size - 1, -1, -1):
        row = bytearray()
        for x in range(size):
            a = max(0.0, min(1.0, size * 0.46 - (abs(x - c) + abs(y - c))))
            row += bytes((PURPLE[2], PURPLE[1], PURPLE[0], round(a * 255)))
        rows.append(bytes(row))
    return b"".join(rows)


def write_icon(path=ICON_PATH):
    """An .ico with 16, 32 and 48 px images of the app's diamond."""
    sizes = (16, 32, 48)
    images = []
    for s in sizes:
        header = struct.pack("<IiiHHIIiiII", 40, s, s * 2, 1, 32, 0, 0, 0, 0, 0, 0)
        mask = b"\0" * (((s + 31) // 32) * 4 * s)                 # all opaque; alpha does the rest
        images.append(header + _diamond(s) + mask)
    out = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    for s, img in zip(sizes, images):
        out += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(img), offset)
        offset += len(img)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(out + b"".join(images))
    return path


def show_running_copy():
    """Ask the copy of the app that is already running to show its window; True if one was found."""
    hwnd = user32.FindWindowW(CLASS_NAME, None)
    return bool(hwnd) and bool(user32.PostMessageW(hwnd, SHOW, 0, 0))


class Tray:
    def __init__(self, tooltip):
        self.tooltip = tooltip
        self.icon_path = write_icon()
        self.events = queue.Queue()          # "open", "quit", "toggle"
        self.hwnd = None
        self.shown = False
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="tray", daemon=True)
        self._thread.start()
        self._ready.wait(5)

    # ------------------------------------------------------------ the tray thread

    def _run(self):
        try:
            self._proc = WNDPROC(self._wndproc)          # kept alive as long as the window
            self.taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")
            hinst = kernel32.GetModuleHandleW(None)
            cls = WNDCLASSW(lpfnWndProc=self._proc, hInstance=hinst, lpszClassName=CLASS_NAME)
            user32.RegisterClassW(ctypes.byref(cls))
            self.hwnd = user32.CreateWindowExW(0, CLASS_NAME, "IMAGINE Overlay tray", 0,
                                               0, 0, 0, 0, None, None, hinst, None)
            hicon = user32.LoadImageW(None, self.icon_path, IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
            self.data = NOTIFYICONDATAW(cbSize=ctypes.sizeof(NOTIFYICONDATAW), hWnd=self.hwnd, uID=1,
                                        uFlags=NIF_MESSAGE | NIF_ICON | NIF_TIP,
                                        uCallbackMessage=CALLBACK, hIcon=hicon, szTip=self.tooltip[:127])
            self._add()
        except Exception:
            log.exception("can't create the tray icon")
        finally:
            self._ready.set()
        msg = W.MSG()
        while self.hwnd and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def _add(self):
        self.shown = bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(self.data)))
        if not self.shown:
            log.warning("can't add the tray icon")

    def _wndproc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == CALLBACK:
                event = lparam & 0xFFFF
                if event == WM_LBUTTONUP:
                    self.events.put("toggle")
                elif event == WM_RBUTTONUP:
                    self._menu()
                return 0
            if msg == SHOW:
                self.events.put("open")
                return 0
            if msg == getattr(self, "taskbar_created", None):  # Explorer restarted: add it again
                self._add()
                return 0
            if msg == WM_CLOSE:
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self.data))
                self.shown = False
                user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
        except Exception:
            log.exception("tray message %s failed", msg)
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _menu(self):
        menu = user32.CreatePopupMenu()
        user32.AppendMenuW(menu, MF_STRING, OPEN, "Open IMAGINE Overlay")
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(menu, MF_STRING, QUIT, "Quit")
        point = W.POINT()
        user32.GetCursorPos(ctypes.byref(point))
        user32.SetForegroundWindow(self.hwnd)               # so the menu closes on a click elsewhere
        choice = user32.TrackPopupMenu(menu, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY,
                                       point.x, point.y, 0, self.hwnd, None)
        user32.PostMessageW(self.hwnd, WM_NULL, 0, 0)
        user32.DestroyMenu(menu)
        if choice == OPEN:
            self.events.put("open")
        elif choice == QUIT:
            self.events.put("quit")

    # ------------------------------------------------------------ from the app

    def remove(self):
        """Take the icon out of the tray and end its thread."""
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)
            self._thread.join(2)

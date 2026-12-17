"""Imported first by every test file: the tests stay out of sight and out of the way.

- their windows go to a desktop of their own, never shown (CreateDesktop + SetThreadDesktop): no
  window flashes on the screen or takes the focus, while the tests still get real, mapped windows
  to measure;
- no sound plays (winsound's PlaySound and MessageBeep do nothing);
- the app's data folder is a temporary one (storage.DATA_DIR, set before the app's other modules
  are imported): the tests never read or write the player's own settings, chimes or logs.

Set CLEARB_TESTS_ON_SCREEN=1 to see the windows (and hear the sounds) while debugging a test.
"""
import os
import sys
import tempfile

ON_SCREEN = os.environ.get("CLEARB_TESTS_ON_SCREEN") == "1"

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if "imagine_overlay.storage" not in sys.modules:  # (before the app's other modules read it)
    from imagine_overlay import storage
    REAL_DATA_DIR = storage.DATA_DIR              # (only ever read: the game's status table cached there)
    _data = tempfile.mkdtemp(prefix="clearb-tests-")
    storage.DATA_DIR = os.path.join(_data, "CLEAR-B Overlay")
    storage.OLD_DATA_DIR = os.path.join(_data, "IMAGINE Overlay")

DESKTOP = None
if sys.platform == "win32" and not ON_SCREEN:
    import ctypes
    import ctypes.wintypes as W
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _user32.CreateDesktopW.restype = W.HANDLE
    _user32.CreateDesktopW.argtypes = [W.LPCWSTR, W.LPCWSTR, ctypes.c_void_p, W.DWORD, W.DWORD, ctypes.c_void_p]
    _user32.SetThreadDesktop.argtypes = [W.HANDLE]
    DESKTOP = _user32.CreateDesktopW(f"clearb_tests_{os.getpid()}", None, None, 0, 0x10000000, None)
    if not DESKTOP or not _user32.SetThreadDesktop(DESKTOP):
        DESKTOP = None                            # (this thread has a window already: tests still run)

if not ON_SCREEN:
    try:
        import winsound
        winsound.PlaySound = lambda sound, flags: None
        winsound.MessageBeep = lambda *args: None
    except ImportError:
        pass

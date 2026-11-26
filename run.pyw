#! python3.14
"""Start IMAGINE Overlay: double-click this file (or the shortcut tools/make_shortcut.py makes),
or run: py -3.14 run.pyw"""
import ctypes
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from imagine_overlay.app import main
except Exception as e:      # no IMAGINATION bundle, the wrong Python, a checksum mismatch, ...
    # pythonw has no console: say it in a message box
    ctypes.windll.user32.MessageBoxW(None, f"IMAGINE Overlay can't start:\n\n{e}", "IMAGINE Overlay", 0x10)
    sys.exit(1)

sys.exit(main())

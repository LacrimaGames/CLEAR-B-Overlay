#! python3.14
"""Start CLEAR-B Overlay: double-click this file (or the shortcut tools/make_shortcut.py makes),
or run: py -3.14 run.pyw"""
import ctypes
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from imagine_overlay.app import main
except Exception as e:      # no IMAGINATION bundle, the wrong Python, a checksum mismatch, ...
    # pythonw has no console: say it in a message box
    text = f"CLEAR-B Overlay can't start:\n\n{e}"
    if "run IMAGINATION once" in str(e):
        text += ("\n\nCLEAR-B Overlay reads the game through IMAGINATION's bot bundle, which "
                 "IMAGINATION downloads when it starts.\n\n1. Install IMAGINATION: "
                 "github.com/tcadamson/IMAGINATION\n2. Start it once (it can be closed again).\n"
                 "3. Start CLEAR-B Overlay again.")
    ctypes.windll.user32.MessageBoxW(None, text, "CLEAR-B Overlay", 0x10)
    sys.exit(1)

sys.exit(main())

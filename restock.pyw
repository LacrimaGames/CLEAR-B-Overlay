#! python3.14
"""Start CLEAR-B Restock (a separate program): double-click this file, or run: py -3.14 restock.pyw"""
import ctypes
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from imagine_overlay.restock.window import main
except Exception as e:      # no IMAGINATION bundle, the wrong Python, ...
    ctypes.windll.user32.MessageBoxW(None, f"CLEAR-B Restock can't start:\n\n{e}", "CLEAR-B Restock", 0x10)
    sys.exit(1)

sys.exit(main())

"""Under Wine (Wine mode on): where a Gear Swapper swap is, in the log, while it runs.

A swap that froze the game and the app said nothing in the log, and the hang dump (crashes.py)
gets stuck under Wine. So, in Wine mode only: step() writes a line before each start step of
the swap, and watch() writes one line every few seconds while the swap runs: where its thread
is in the code (file:line function, innermost first) and where the app's main loop is. Only file
names, lines and function names: no characters, no items. Outside Wine mode both do nothing.

And the end of the app under Wine: a CLEAR-B that was quit but whose process lived on (it kept
its hotkeys, and the game crashed on those keys until the next log-in) is ended for good:
quitting() gives the quit EXIT_WAIT seconds, then ends the process; end_process() ends it at
once after a normal quit. Both write which of the app's threads were still running."""

import ctypes
import ctypes.wintypes as W
import logging
import os
import sys
import threading
import time

from .winutil import WINE

log = logging.getLogger("hang watch")

EVERY = 5.0                      # seconds between two lines while the swap runs
EXIT_WAIT = 5.0                  # seconds a quit may take (Wine mode) before the process is ended
DEPTH = 6                        # frames shown per thread


def step(logger, text):
    """`text` in the log (Wine mode only), before the step it names."""
    if WINE["mode"]:
        logger.info(text)


def where(frame, depth=DEPTH):
    """`frame` and its callers, innermost first: "file.py:line function < ..."."""
    parts = []
    while frame is not None and len(parts) < depth:
        code = frame.f_code
        parts.append(f"{os.path.basename(code.co_filename)}:{frame.f_lineno} {code.co_name}")
        frame = frame.f_back
    return " < ".join(parts) or "nowhere (no Python frame)"


def watch(thread, what, every=EVERY):
    """While `thread` (started) runs: a line every `every` seconds on where it and the main loop
    are; one more once it ends (Wine mode only)."""
    if not WINE["mode"]:
        return
    main = threading.main_thread()

    def run():
        started = time.monotonic()
        while True:
            thread.join(every)
            took = time.monotonic() - started
            if not thread.is_alive():
                log.info("%s: ended after %.0f s", what, took)
                return
            try:
                frames = sys._current_frames()
                log.info("%s: %.0f s in; it is at %s; the main loop is at %s", what, took,
                         where(frames.get(thread.ident)), where(frames.get(main.ident)))
            except Exception as e:
                log.info("%s: %.0f s in; can't tell where (%s)", what, took, e)
            finally:
                frames = None            # (no frames kept alive between two lines)

    threading.Thread(target=run, name=f"{what} watch", daemon=True).start()


def _others():
    """The app's other threads still running (their names)."""
    me = threading.current_thread()
    return ", ".join(t.name for t in threading.enumerate() if t is not me and t.is_alive()) or "none"


def _end(why):
    """Write `why` and the threads still running, then end this process at once (Wine mode):
    nothing after this (a stuck thread, the DLLs' own ending) can keep it alive."""
    log.info("Wine: %s; still running: %s: ending the process", why, _others())
    for handler in logging.getLogger().handlers:
        try:
            handler.flush()
        except Exception:
            pass
    kernel32 = ctypes.WinDLL("kernel32")         # (its own: typed for the 64-bit handle)
    kernel32.GetCurrentProcess.restype = W.HANDLE
    kernel32.TerminateProcess.argtypes = [W.HANDLE, W.UINT]
    kernel32.TerminateProcess(kernel32.GetCurrentProcess(), 0)


def quitting(finish):
    """The app is quitting (Wine mode only): if it hasn't ended EXIT_WAIT seconds from now,
    `finish()` (crashes.finish: it was quit, not a crash) and the process is ended."""
    if not WINE["mode"]:
        return

    def run():
        time.sleep(EXIT_WAIT)
        try:
            finish()
        finally:
            _end(f"still running {EXIT_WAIT:.0f} s after Quit")

    threading.Thread(target=run, name="exit watch", daemon=True).start()


def end_process():
    """After a normal quit (Wine mode only): the process ends now."""
    if WINE["mode"]:
        _end("quit")

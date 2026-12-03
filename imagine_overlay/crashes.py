"""Crashes, the app's own and the game's, written down where they can't be lost.

Reported 2026-12-03 (Linux, Wine): first the game crashed, then the app, and nothing was left to
send: the app went before its debug window could save anything. Now:

- crash.log (in the app's data folder) is kept open all run. Python writes into it what every
  thread was doing if the app dies hard (an access violation in Tk or Wine, an abort), or if
  the app hangs longer than HANG seconds; errors nothing else caught go there too, and so does a
  game client ending by a crash (its exit code says so, e.g. 0xC0000005, an access violation).
  The run before's is kept as crash.log.1. The debug report has both, anonymized.
- running.txt says a run is going; a normal quit takes it away. If it is still there at the next
  start, that run didn't end normally (a crash, ended while frozen, or the PC turned off), and
  the app offers to save a debug report with that run's log (previous()).

Nothing here touches the game: a game client is only asked, by Windows, how it ended.
"""
import ctypes
import ctypes.wintypes as W
import datetime
import faulthandler
import logging
import os
import sys
import threading
import time

from . import __version__

log = logging.getLogger("crashes")

CRASH_NAME = "crash.log"
OLD_NAME = "crash.log.1"
MARK_NAME = "running.txt"
HANG = 60                  # seconds the app may stay stuck before what it is doing is written down
REARM_EVERY = 5            # (seconds between re-arming that watch: re-arming starts a thread)
TAIL = 6000                # characters of the last run's crash.log shown with the report

# Exit codes of a process that crashed (Windows' NTSTATUS values; through Wine too).
CRASH_CODES = {
    0xC0000005: "an access violation", 0xC0000409: "a stack buffer overrun", 0xC00000FD: "a stack overflow",
    0xC0000374: "heap corruption", 0xC000001D: "an illegal instruction", 0xC0000094: "a division by zero",
    0xC0000096: "a privileged instruction", 0xC0000017: "running out of memory", 0xC0000142: "a DLL failing to start",
    0xE06D7363: "an unhandled C++ exception", 0x80000003: "a breakpoint", 0xC0000602: "a fail-fast exception",
}
STILL_ACTIVE = 259

_state = {"file": None, "folder": None, "armed_at": 0.0, "previous": None}


def _now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def note(text):
    """Add a line to this run's crash.log (and the log), flushed at once."""
    f = _state["file"]
    if f is None:
        return
    try:
        f.write(f"{_now()} {text}\n")
        f.flush()
    except (OSError, ValueError):
        pass


def start(folder, wine=None):
    """At the start of a run (one app at a time): read how the run before ended, keep its crash
    log as crash.log.1, and watch this one. Returns previous()."""
    os.makedirs(folder, exist_ok=True)
    crash, old, mark = (os.path.join(folder, n) for n in (CRASH_NAME, OLD_NAME, MARK_NAME))
    before = None
    if os.path.isfile(mark):
        try:
            with open(mark, encoding="utf-8", errors="replace") as f:
                about = f.read().strip()
        except OSError:
            about = ""
        before = {"about": about, "crash_log": _tail(crash)}
    try:
        if os.path.isfile(crash):
            os.replace(crash, old)
    except OSError:
        pass
    _state.update(folder=folder, previous=before, armed_at=0.0)
    try:
        _state["file"] = open(crash, "w", encoding="utf-8", errors="replace")
        faulthandler.enable(file=_state["file"], all_threads=True)
    except (OSError, RuntimeError, ValueError) as e:
        log.warning("no crash log: %s", e)
        _state["file"] = None
    note(f"CLEAR-B Overlay {__version__} started" + (f" (through Wine {wine})" if wine else ""))
    try:
        with open(mark, "w", encoding="utf-8") as f:
            f.write(f"version {__version__}, started {_now()}, pid {os.getpid()}\n")
    except OSError:
        pass
    sys.excepthook = _uncaught
    threading.excepthook = lambda a: _uncaught(a.exc_type, a.exc_value, a.exc_traceback, a.thread)
    if before:
        log.warning("the run before didn't end normally (%s): a crash, ended while frozen, or the PC "
                    "turned off%s", before["about"] or "?",
                    "; its crash.log: " + before["crash_log"][-1500:] if before["crash_log"].strip() else "")
    return before


def previous():
    """How the run before ended, if not normally: {"about": its version and start time,
    "crash_log": the end of its crash.log}; None if it quit normally (or this is the first)."""
    return _state["previous"]


def forget_previous():
    _state["previous"] = None


def finish():
    """A normal end: the next start doesn't ask about this run."""
    note("quit normally")
    try:
        faulthandler.cancel_dump_traceback_later()
    except Exception:
        pass
    if _state["folder"]:
        try:
            os.remove(os.path.join(_state["folder"], MARK_NAME))
        except OSError:
            pass


def still_alive():
    """Called from the app's main loop: if it stops being called for HANG seconds (a freeze),
    what every thread is doing goes into crash.log."""
    if _state["file"] is None or time.monotonic() - _state["armed_at"] < REARM_EVERY:
        return
    _state["armed_at"] = time.monotonic()
    try:
        faulthandler.dump_traceback_later(HANG, repeat=False, file=_state["file"])
    except (RuntimeError, ValueError, OSError):
        pass


def _uncaught(kind, value, tb, thread=None):
    """An error nothing else caught (sys.excepthook, threading.excepthook)."""
    if kind is SystemExit or (kind is not None and issubclass(kind, KeyboardInterrupt)):
        return
    where = f" in thread {thread.name}" if thread is not None else ""
    log.critical("uncaught error%s", where, exc_info=(kind, value, tb))
    import traceback
    note(f"uncaught error{where}:\n" + "".join(traceback.format_exception(kind, value, tb)).rstrip())


def _tail(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return ""
    return text[-TAIL:]


# ------------------------------------------------------------ game clients

def open_process(pid):
    """A handle that can ask how process `pid` ended (kept until close_process), or None."""
    try:
        k32 = ctypes.windll.kernel32
        k32.OpenProcess.restype = W.HANDLE
        k32.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
        h = k32.OpenProcess(0x1000 | 0x00100000, False, pid)    # QUERY_LIMITED_INFORMATION | SYNCHRONIZE
        return h or None
    except Exception:
        return None


def close_process(handle):
    if handle:
        try:
            ctypes.windll.kernel32.CloseHandle(W.HANDLE(handle))
        except Exception:
            pass


def exit_code(handle, wait_ms=300):
    """Process `handle`'s exit code, or None (still running, or unknown). Waits up to `wait_ms`
    for a process that is still ending (its window gone first)."""
    if not handle:
        return None
    code = W.DWORD()
    try:
        k32 = ctypes.windll.kernel32
        k32.WaitForSingleObject(W.HANDLE(handle), W.DWORD(wait_ms))
        if not k32.GetExitCodeProcess(W.HANDLE(handle), ctypes.byref(code)):
            return None
    except Exception:
        return None
    return None if code.value == STILL_ACTIVE else code.value


def how_it_ended(code):
    """(crashed, words) for a game client's exit code."""
    if code is None:
        return False, "closed"
    if code in CRASH_CODES:
        return True, f"crashed: {CRASH_CODES[code]} (exit code 0x{code:08X})"
    if code >= 0x80000000:
        return True, f"crashed (exit code 0x{code:08X})"
    return False, "closed" if code == 0 else f"closed (exit code {code})"
